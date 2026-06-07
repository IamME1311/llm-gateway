"""PostgreSQL access via an asyncpg pool. One table: `requests`."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import asyncpg

from .config import get_settings

SCHEMA_SQL = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text(encoding="utf-8")

_pool: asyncpg.Pool | None = None


async def init_db() -> None:
    """Create the connection pool and apply the schema (idempotent)."""
    global _pool
    settings = get_settings()
    _pool = await asyncpg.create_pool(dsn=settings.database_url, min_size=1, max_size=10)
    async with _pool.acquire() as conn:
        await conn.execute(SCHEMA_SQL)


async def close_db() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialized — call init_db() first.")
    return _pool


async def ping() -> bool:
    try:
        async with get_pool().acquire() as conn:
            await conn.fetchval("SELECT 1")
        return True
    except Exception:
        return False


_INSERT = """
INSERT INTO requests
    (api_key, provider, model, prompt_tokens, completion_tokens, total_tokens,
     latency_ms, cost_usd, status, cached, is_mock, error_message)
VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
RETURNING id
"""


async def log_request(record: dict[str, Any]) -> int:
    """Insert one observability row. Returns the new row id."""
    async with get_pool().acquire() as conn:
        return await conn.fetchval(
            _INSERT,
            record.get("api_key"),
            record.get("provider"),
            record.get("model"),
            record.get("prompt_tokens", 0),
            record.get("completion_tokens", 0),
            record.get("total_tokens", 0),
            record.get("latency_ms"),
            record.get("cost_usd", 0),
            record.get("status"),
            record.get("cached", False),
            record.get("is_mock", False),
            record.get("error_message"),
        )


async def fetch_raw(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM requests ORDER BY created_at DESC LIMIT $1 OFFSET $2",
            limit,
            offset,
        )
    return [dict(r) for r in rows]


async def fetch_all(query: str, *args: Any) -> list[dict[str, Any]]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(query, *args)
    return [dict(r) for r in rows]
