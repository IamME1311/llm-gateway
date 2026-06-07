"""Response cache with a Redis backend and an in-memory fallback (no Redis needed)."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import redis.asyncio as aioredis


def cache_key(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return "cache:" + hashlib.sha256(raw.encode()).hexdigest()


class MemoryCache:
    """Process-local TTL cache. Resets on restart; fine for single-instance dev."""

    backend = "memory"

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}

    async def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at < time.time():
            self._store.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self._store[key] = (time.time() + ttl, value)

    async def ping(self) -> bool:
        return True


class RedisCache:
    backend = "redis"

    def __init__(self, client: aioredis.Redis) -> None:
        self.client = client

    async def get(self, key: str) -> Any | None:
        raw = await self.client.get(key)
        return json.loads(raw) if raw else None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        await self.client.set(key, json.dumps(value, default=str), ex=ttl)

    async def ping(self) -> bool:
        try:
            return bool(await self.client.ping())
        except Exception:
            return False


async def connect_redis(url: str) -> aioredis.Redis | None:
    """Return a connected client, or None if url is blank/unreachable."""
    if not url:
        return None
    try:
        client = aioredis.from_url(url, decode_responses=True)
        await client.ping()
        return client
    except Exception:
        return None
