"""CricketData (CricAPI) provider integration.

Only current-match summaries and match-info scores are exposed here.
Detailed ball-by-ball feeds require separate provider access and are not
fabricated from the summary score endpoint.
"""
import httpx
from fastapi import HTTPException
from app.config import get_settings

BASE_URL = "https://api.cricapi.com/v1"
settings = get_settings()


async def _get(endpoint: str, **params):
    if not settings.cricket_api_key:
        raise HTTPException(status_code=503, detail="Cricket data provider is not configured")
    query = {"apikey": settings.cricket_api_key, **params}
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.get(f"{BASE_URL}/{endpoint}", params=query)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Cricket data provider is temporarily unavailable")
    if payload.get("status") != "success":
        raise HTTPException(status_code=502, detail="Cricket data provider rejected the request")
    return payload


async def current_matches():
    payload = await _get("currentMatches", offset=0)
    return payload.get("data") or []


async def match_info(match_id: str):
    payload = await _get("match_info", id=match_id, offset=0)
    return payload.get("data") or {}
