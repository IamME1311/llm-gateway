"""Populate the `requests` table with ~30 days of realistic demo traffic.

Usage:
    py scripts/seed.py            # truncate + reseed (default, demo-friendly)
    py scripts/seed.py --keep     # append without clearing existing rows
"""
from __future__ import annotations

import asyncio
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

# Make the `api` package importable when run as `py scripts/seed.py`.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api.config import get_settings  # noqa: E402
from api.db import SCHEMA_SQL  # noqa: E402

# model -> (provider, avg_in_tokens, avg_out_tokens, in_$/1k, out_$/1k, base_latency_ms)
PROFILES = {
    "gpt-4o":              ("openai",    900, 500, 0.005,   0.015,  1800),
    "gpt-4o-mini":         ("openai",    800, 450, 0.00015, 0.0006, 700),
    "claude-sonnet-4-6":   ("anthropic", 950, 600, 0.003,   0.015,  2200),
    "claude-haiku-4-5":    ("anthropic", 700, 400, 0.0008,  0.004,  600),
    "gemini/gemini-1.5-pro":   ("gemini", 900, 520, 0.00125, 0.005,  1500),
    "gemini/gemini-1.5-flash": ("gemini", 650, 380, 0.000075, 0.0003, 500),
    "mock-fast":           ("mock",      600, 350, 0.0001,  0.0003, 300),
    "mock-smart":          ("mock",      800, 500, 0.001,   0.003,  900),
}

# Relative popularity weights (some models get more traffic).
WEIGHTS = [6, 9, 7, 8, 4, 7, 5, 3]
ERROR_STATUSES = [429, 500, 502, 503]
DAYS = 30


def _rand_tokens(avg: int) -> int:
    return max(1, int(random.gauss(avg, avg * 0.3)))


def make_row(day_start: datetime) -> tuple:
    model = random.choices(list(PROFILES), weights=WEIGHTS, k=1)[0]
    provider, ain, aout, ip, op, base_lat = PROFILES[model]

    is_mock = provider == "mock"
    is_error = random.random() < 0.03
    is_cached = (not is_error) and random.random() < 0.10

    prompt_tokens = _rand_tokens(ain)
    completion_tokens = 0 if is_error else _rand_tokens(aout)
    total_tokens = prompt_tokens + completion_tokens

    if is_error:
        cost = 0.0
        latency = random.randint(50, 400)
        status = random.choice(ERROR_STATUSES)
        err = "simulated upstream error"
    elif is_cached:
        cost = 0.0
        latency = random.randint(2, 15)  # cache hits are fast
        status = 200
        err = None
    else:
        cost = round((prompt_tokens / 1000) * ip + (completion_tokens / 1000) * op, 6)
        latency = max(40, int(random.gauss(base_lat, base_lat * 0.25)))
        status = 200
        err = None

    created = day_start + timedelta(
        seconds=random.randint(0, 86399), microseconds=random.randint(0, 999999)
    )
    return (
        "demo-key-123", provider, model, prompt_tokens, completion_tokens, total_tokens,
        latency, cost, status, is_cached, is_mock, err, created,
    )


async def main(keep: bool) -> None:
    load_dotenv(ROOT / ".env")
    settings = get_settings()
    conn = await asyncpg.connect(dsn=settings.database_url)
    try:
        await conn.execute(SCHEMA_SQL)
        if not keep:
            await conn.execute("TRUNCATE requests RESTART IDENTITY")

        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        rows = []
        for d in range(DAYS):
            day_start = today - timedelta(days=DAYS - 1 - d)
            for _ in range(random.randint(20, 60)):
                rows.append(make_row(day_start))

        await conn.executemany(
            """
            INSERT INTO requests
                (api_key, provider, model, prompt_tokens, completion_tokens, total_tokens,
                 latency_ms, cost_usd, status, cached, is_mock, error_message, created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
            """,
            rows,
        )
        total = await conn.fetchval("SELECT COUNT(*) FROM requests")
        spend = await conn.fetchval("SELECT ROUND(SUM(cost_usd), 4) FROM requests")
        print(f"Seeded {len(rows)} rows over {DAYS} days. Table now has {total} rows, ${spend} total spend.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main(keep="--keep" in sys.argv))
