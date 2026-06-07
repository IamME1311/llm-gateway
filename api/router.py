"""Routing layer: send a request to LiteLLM, or to the cost-free mock provider."""
from __future__ import annotations

import asyncio
import random
import time
from typing import Any

import litellm

from .config import ModelRegistry, Settings
from .models import ChatCompletionRequest

# Synthetic per-1K-token pricing for the mock provider (input, output) in USD.
MOCK_PRICING: dict[str, tuple[float, float]] = {
    "mock-fast": (0.0001, 0.0003),
    "mock-smart": (0.001, 0.003),
}


def _estimate_tokens(text: str) -> int:
    # Rough heuristic ~4 chars/token; good enough for demo accounting.
    return max(1, len(text) // 4)


def _messages_text(req: ChatCompletionRequest) -> str:
    parts = []
    for m in req.messages:
        parts.append(m.content if isinstance(m.content, str) else str(m.content))
    return "\n".join(parts)


async def _route_mock(req: ChatCompletionRequest) -> dict[str, Any]:
    # Simulate realistic latency so the latency charts look alive.
    await asyncio.sleep(random.uniform(0.1, 0.6))

    last_user = next(
        (m.content for m in reversed(req.messages) if m.role == "user"),
        "your message",
    )
    text = (
        f"[{req.model}] This is a simulated response from the LLM Gateway mock "
        f"provider — no external API was called and no money was spent. "
        f'You said: "{last_user}".'
    )

    prompt_tokens = _estimate_tokens(_messages_text(req))
    completion_tokens = _estimate_tokens(text)
    total_tokens = prompt_tokens + completion_tokens

    in_price, out_price = MOCK_PRICING.get(req.model, (0.0001, 0.0003))
    cost = (prompt_tokens / 1000) * in_price + (completion_tokens / 1000) * out_price

    body = {
        "id": f"chatcmpl-mock-{int(time.time()*1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": req.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        },
    }
    return {
        "body": body,
        "provider": "mock",
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_usd": round(cost, 6),
        "is_mock": True,
    }


async def _route_live(req: ChatCompletionRequest, provider: str) -> dict[str, Any]:
    resp = await litellm.acompletion(**req.to_litellm_kwargs())
    data = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)

    usage = data.get("usage") or {}
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    total_tokens = usage.get("total_tokens", prompt_tokens + completion_tokens)

    cost = 0.0
    try:
        cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
    except Exception:
        hidden = getattr(resp, "_hidden_params", {}) or {}
        cost = float(hidden.get("response_cost") or 0.0)

    return {
        "body": data,
        "provider": provider,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_usd": round(cost, 6),
        "is_mock": False,
    }


async def route(
    req: ChatCompletionRequest,
    settings: Settings,
    registry: ModelRegistry,
) -> dict[str, Any]:
    """Dispatch to mock or live provider. Raises on unknown/unconfigured models."""
    provider = registry.provider_for(req.model)
    if provider is None:
        raise ValueError(f"Unknown model '{req.model}'. See GET /v1/models.")

    if settings.mock_mode or provider == "mock":
        return await _route_mock(req)

    env_key = registry.env_key_for(provider)
    if not settings.key_for_env(env_key):
        raise PermissionError(
            f"Provider '{provider}' is not configured: set {env_key}. "
            f"Use a mock-* model or MOCK_MODE=true for a key-free demo."
        )

    return await _route_live(req, provider)
