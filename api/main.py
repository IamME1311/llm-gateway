"""FastAPI app: OpenAI-compatible gateway + observability API + dashboard."""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, metrics
from .cache import MemoryCache, RedisCache, cache_key, connect_redis
from .config import get_registry, get_settings
from .middleware.auth import require_api_key
from .middleware.logging import cached_record, error_record, success_record
from .models import ChatCompletionRequest
from .ratelimit import MemoryLimiter, RedisLimiter
from .router import route

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


def _export_provider_keys() -> None:
    """LiteLLM reads provider keys from os.environ — mirror them from settings."""
    settings = get_settings()
    registry = get_registry()
    for provider, cfg in registry.providers.items():
        env_key = (cfg or {}).get("env_key")
        value = settings.key_for_env(env_key)
        if env_key and value:
            os.environ[env_key] = value


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(BASE_DIR / ".env")
    _export_provider_keys()
    await db.init_db()

    redis_client = await connect_redis(get_settings().redis_url)
    if redis_client is not None:
        app.state.cache = RedisCache(redis_client)
        app.state.limiter = RedisLimiter(redis_client)
    else:
        app.state.cache = MemoryCache()
        app.state.limiter = MemoryLimiter()
    yield
    await db.close_db()


app = FastAPI(title="LLM Gateway", version="1.0.0", lifespan=lifespan)


@app.post("/v1/chat/completions")
async def chat_completions(
    req: ChatCompletionRequest,
    request: Request,
    api_key: str = Depends(require_api_key),
):
    settings = get_settings()
    registry = get_registry()
    provider = registry.provider_for(req.model)

    # Rate limit
    if not await request.app.state.limiter.allow(api_key, settings.rate_limit_per_min):
        await db.log_request(
            error_record(api_key, req.model, provider, 0, 429, "Rate limit exceeded")
        )
        raise HTTPException(status_code=429, detail="Rate limit exceeded")

    # Cache lookup
    key = cache_key(req.to_litellm_kwargs())
    start = time.perf_counter()
    cached = await request.app.state.cache.get(key)
    if cached is not None:
        latency = int((time.perf_counter() - start) * 1000)
        await db.log_request(cached_record(api_key, cached, latency, registry))
        return JSONResponse(cached)

    # Route to provider / mock
    try:
        result = await route(req, settings, registry)
    except ValueError as exc:  # unknown model
        await db.log_request(error_record(api_key, req.model, provider, 0, 400, str(exc)))
        raise HTTPException(status_code=400, detail=str(exc))
    except PermissionError as exc:  # provider not configured
        await db.log_request(error_record(api_key, req.model, provider, 0, 400, str(exc)))
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # upstream provider error
        latency = int((time.perf_counter() - start) * 1000)
        status = getattr(exc, "status_code", 502) or 502
        if not (400 <= int(status) < 600):
            status = 502
        await db.log_request(
            error_record(api_key, req.model, provider, latency, int(status), str(exc))
        )
        raise HTTPException(status_code=int(status), detail=str(exc))

    latency = int((time.perf_counter() - start) * 1000)
    await request.app.state.cache.set(key, result["body"], settings.cache_ttl_seconds)
    await db.log_request(success_record(api_key, result, latency))
    return JSONResponse(result["body"])


@app.get("/v1/models")
async def list_models():
    registry = get_registry()
    return {
        "object": "list",
        "data": [
            {"id": m, "object": "model", "owned_by": registry.provider_for(m)}
            for m in registry.all_models()
        ],
    }


@app.get("/api/metrics")
async def api_metrics():
    return await metrics.dashboard()


@app.get("/api/metrics/raw")
async def api_metrics_raw(limit: int = 100, offset: int = 0):
    limit = max(1, min(limit, 1000))
    return {"rows": await db.fetch_raw(limit, offset), "limit": limit, "offset": offset}


@app.get("/health")
async def health(request: Request):
    settings = get_settings()
    registry = get_registry()
    return {
        "status": "ok",
        "providers": registry.live_providers(settings),
        "redis": getattr(request.app.state.cache, "backend", "memory") == "redis",
        "db": await db.ping(),
    }


@app.get("/")
async def dashboard():
    return FileResponse(FRONTEND_DIR / "dashboard.html")


# Static assets (css/js) served from the frontend dir.
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
