"""Helpers that build the `requests` observability row for each outcome."""
from __future__ import annotations

from typing import Any

from ..config import ModelRegistry


def success_record(api_key: str, result: dict[str, Any], latency_ms: int) -> dict[str, Any]:
    return {
        "api_key": api_key,
        "provider": result["provider"],
        "model": result["body"].get("model"),
        "prompt_tokens": result["prompt_tokens"],
        "completion_tokens": result["completion_tokens"],
        "total_tokens": result["total_tokens"],
        "latency_ms": latency_ms,
        "cost_usd": result["cost_usd"],
        "status": 200,
        "cached": False,
        "is_mock": result["is_mock"],
        "error_message": None,
    }


def cached_record(
    api_key: str, body: dict[str, Any], latency_ms: int, registry: ModelRegistry
) -> dict[str, Any]:
    usage = body.get("usage") or {}
    model = body.get("model")
    return {
        "api_key": api_key,
        "provider": registry.provider_for(model) or "unknown",
        "model": model,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
        "latency_ms": latency_ms,
        "cost_usd": 0,  # cache hits are free
        "status": 200,
        "cached": True,
        "is_mock": False,
        "error_message": None,
    }


def error_record(
    api_key: str,
    model: str | None,
    provider: str | None,
    latency_ms: int,
    status: int,
    message: str,
) -> dict[str, Any]:
    return {
        "api_key": api_key,
        "provider": provider or "unknown",
        "model": model,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "latency_ms": latency_ms,
        "cost_usd": 0,
        "status": status,
        "cached": False,
        "is_mock": False,
        "error_message": message[:500],
    }
