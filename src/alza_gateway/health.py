"""GET /health/auth: is the Alza session still alive?

For an external monitor (header `X-Health-Token` = HEALTH_TOKEN). The Alza
server refreshes the session by itself and records the outcome in tokens.json
(`expires_at`, `last_refresh_error`); this reads that file and never calls
Alza, so the endpoint cannot be used to hammer the upstream. The answer is
cached for CACHE_SECONDS anyway.

  200 {"status": "auth_ok"}       the session is valid
  503 {"status": "auth_expired"}  signed out, or Alza rejected the refresh token
  503 {"status": "auth_error"}    anything else (refresh failing, not refreshing, no HEALTH_TOKEN)
  401                             missing or wrong X-Health-Token

The body never carries tokens, account names or upstream error text.
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .settings import Settings

logger = logging.getLogger(__name__)

CACHE_SECONDS = 60
AUTH_OK, AUTH_EXPIRED, AUTH_ERROR = "auth_ok", "auth_expired", "auth_error"


def _parse_time(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _access_expiry(tokens: dict) -> float | None:
    expires_at = _parse_time(tokens.get("expires_at"))
    if expires_at is not None:
        return expires_at
    # Stores written before expires_at existed.
    obtained, lifetime = _parse_time(tokens.get("obtained_at")), tokens.get("expires_in")
    if obtained is not None and isinstance(lifetime, (int, float)):
        return obtained + lifetime
    return None


def auth_state(token_path: Path, now: float | None = None) -> str:
    """Session state from the token store alone."""
    now = time.time() if now is None else now
    try:
        tokens = json.loads(token_path.read_text("utf-8"))
    except FileNotFoundError:
        return AUTH_EXPIRED  # never signed in
    except (OSError, ValueError):
        logger.error("health: token store unreadable")
        return AUTH_ERROR
    if not isinstance(tokens, dict) or not tokens.get("refresh_token"):
        return AUTH_EXPIRED

    failure = tokens.get("last_refresh_error")
    if isinstance(failure, dict):
        return AUTH_EXPIRED if failure.get("kind") == "rejected" else AUTH_ERROR

    # The Alza server refreshes at ~80 % of the lifetime; an access token that
    # is already past its expiry means that is not happening.
    expiry = _access_expiry(tokens)
    if expiry is not None and now >= expiry:
        return AUTH_ERROR
    return AUTH_OK


def register(mcp: FastMCP, settings: Settings) -> None:
    cache: dict[str, object] = {"at": None, "state": None}

    def current_state() -> str:
        at = cache["at"]
        if isinstance(at, float) and time.monotonic() - at < CACHE_SECONDS:
            return str(cache["state"])
        state = auth_state(settings.token_path)
        cache.update(at=time.monotonic(), state=state)
        if state != AUTH_OK:
            logger.error("health: Alza session is %s", state)
        return state

    @mcp.custom_route("/health/auth", methods=["GET"])
    async def health_auth(request: Request) -> Response:
        headers = {"cache-control": "no-store"}
        # An unset HEALTH_TOKEN never opens the endpoint.
        if not settings.health_token:
            return JSONResponse({"status": AUTH_ERROR}, status_code=503, headers=headers)
        supplied = request.headers.get("x-health-token", "")
        if not hmac.compare_digest(supplied.encode(), settings.health_token.encode()):
            return Response(status_code=401, headers=headers)
        state = current_state()
        return JSONResponse({"status": state}, status_code=200 if state == AUTH_OK else 503, headers=headers)
