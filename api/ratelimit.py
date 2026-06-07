"""Sliding-window rate limiting: Redis sorted-set backend + in-memory fallback."""
from __future__ import annotations

import time
from uuid import uuid4

import redis.asyncio as aioredis


class MemoryLimiter:
    backend = "memory"

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}

    async def allow(self, key: str, limit: int, window: int = 60) -> bool:
        now = time.time()
        hits = [t for t in self._hits.get(key, []) if t > now - window]
        if len(hits) >= limit:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True


class RedisLimiter:
    backend = "redis"

    def __init__(self, client: aioredis.Redis) -> None:
        self.client = client

    async def allow(self, key: str, limit: int, window: int = 60) -> bool:
        now = time.time()
        rkey = f"rl:{key}"
        member = f"{now}:{uuid4().hex}"
        async with self.client.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(rkey, 0, now - window)
            pipe.zadd(rkey, {member: now})
            pipe.zcard(rkey)
            pipe.expire(rkey, window)
            results = await pipe.execute()
        count = results[2]
        return count <= limit
