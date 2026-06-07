"""Aggregation queries that power the dashboard (GET /api/metrics)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import db
from .config import get_registry

WINDOW_DAYS = 30


def _day_labels(days: int = WINDOW_DAYS) -> list[str]:
    today = date.today()
    return [(today - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]


async def dashboard() -> dict[str, Any]:
    labels = _day_labels()
    label_index = {d: i for i, d in enumerate(labels)}
    registry = get_registry()
    known_providers = list(registry.providers.keys())

    # --- Per-day, per-provider rollup (cost, tokens, counts, errors) ---
    per_day = await db.fetch_all(
        """
        SELECT date_trunc('day', created_at)::date AS day,
               provider,
               SUM(cost_usd)     AS cost,
               SUM(total_tokens) AS tokens,
               COUNT(*)          AS calls,
               COUNT(*) FILTER (WHERE status >= 400) AS errors
        FROM requests
        WHERE created_at >= NOW() - make_interval(days => $1)
        GROUP BY day, provider
        """,
        WINDOW_DAYS,
    )

    providers_seen: list[str] = []
    cost: dict[str, list[float]] = {}
    tokens: dict[str, list[int]] = {}
    err_calls: dict[str, list[int]] = {}
    err_total: dict[str, list[int]] = {}

    def _ensure(provider: str) -> None:
        if provider not in cost:
            providers_seen.append(provider)
            cost[provider] = [0.0] * len(labels)
            tokens[provider] = [0] * len(labels)
            err_calls[provider] = [0] * len(labels)
            err_total[provider] = [0] * len(labels)

    for row in per_day:
        day = row["day"].isoformat()
        idx = label_index.get(day)
        if idx is None:
            continue
        provider = row["provider"] or "unknown"
        _ensure(provider)
        cost[provider][idx] = round(float(row["cost"] or 0), 6)
        tokens[provider][idx] = int(row["tokens"] or 0)
        err_total[provider][idx] = int(row["calls"] or 0)
        err_calls[provider][idx] = int(row["errors"] or 0)

    error_rate = {
        p: [
            round(err_calls[p][i] / err_total[p][i] * 100, 2) if err_total[p][i] else 0
            for i in range(len(labels))
        ]
        for p in providers_seen
    }

    # --- Per-day latency percentiles (overall) ---
    lat_rows = await db.fetch_all(
        """
        SELECT date_trunc('day', created_at)::date AS day,
               percentile_cont(0.50) WITHIN GROUP (ORDER BY latency_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
               percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms) AS p99
        FROM requests
        WHERE created_at >= NOW() - make_interval(days => $1)
          AND latency_ms IS NOT NULL
        GROUP BY day
        """,
        WINDOW_DAYS,
    )
    p50 = [0] * len(labels)
    p95 = [0] * len(labels)
    p99 = [0] * len(labels)
    for row in lat_rows:
        idx = label_index.get(row["day"].isoformat())
        if idx is None:
            continue
        p50[idx] = round(float(row["p50"] or 0))
        p95[idx] = round(float(row["p95"] or 0))
        p99[idx] = round(float(row["p99"] or 0))

    # --- Totals ---
    totals_row = (
        await db.fetch_all(
            """
            SELECT COUNT(*)                                   AS requests,
                   COALESCE(SUM(cost_usd), 0)                 AS cost,
                   COALESCE(AVG(latency_ms), 0)               AS avg_latency,
                   COUNT(*) FILTER (WHERE status >= 400)      AS errors
            FROM requests
            """
        )
    )[0]
    total_requests = int(totals_row["requests"] or 0)
    totals = {
        "requests": total_requests,
        "cost_usd": round(float(totals_row["cost"] or 0), 4),
        "avg_latency_ms": round(float(totals_row["avg_latency"] or 0)),
        "error_rate": round(
            (int(totals_row["errors"] or 0) / total_requests * 100) if total_requests else 0,
            2,
        ),
    }

    # --- Model comparison table ---
    model_rows = await db.fetch_all(
        """
        SELECT model,
               COUNT(*)            AS calls,
               COALESCE(AVG(cost_usd), 0)     AS avg_cost,
               COALESCE(AVG(latency_ms), 0)   AS avg_latency,
               COALESCE(AVG(total_tokens), 0) AS avg_tokens
        FROM requests
        GROUP BY model
        ORDER BY calls DESC
        """
    )
    model_table = [
        {
            "model": r["model"],
            "calls": int(r["calls"]),
            "avg_cost": round(float(r["avg_cost"] or 0), 6),
            "avg_latency": round(float(r["avg_latency"] or 0)),
            "avg_tokens": round(float(r["avg_tokens"] or 0)),
        }
        for r in model_rows
    ]

    # Order providers by the registry for stable chart colors.
    ordered = [p for p in known_providers if p in providers_seen]
    ordered += [p for p in providers_seen if p not in ordered]

    return {
        "labels": labels,
        "providers": ordered,
        "totals": totals,
        "daily_cost": {p: cost[p] for p in ordered},
        "tokens": {p: tokens[p] for p in ordered},
        "error_rate": {p: error_rate[p] for p in ordered},
        "latency": {"p50": p50, "p95": p95, "p99": p99},
        "model_table": model_table,
    }
