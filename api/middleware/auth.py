"""API-key auth: validate the X-API-Key header against GATEWAY_API_KEYS."""
from __future__ import annotations

from fastapi import Header, HTTPException

from ..config import get_settings


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> str:
    settings = get_settings()
    if not x_api_key or x_api_key not in settings.api_keys:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    return x_api_key
