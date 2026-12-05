"""GET /health/auth: states, token guard, 60 s cache. No Alza server needed."""

import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastmcp import FastMCP

from alza_gateway import health
from alza_gateway.settings import Settings

HEALTH_TOKEN = "h" * 32
SECRET = "super-secret-refresh-token"


def iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat()


def write_tokens(path, **overrides):
    tokens = {"access_token": "at-secret", "refresh_token": SECRET, "expires_at": iso(timedelta(hours=1))}
    tokens.update(overrides)
    path.write_text(json.dumps({k: v for k, v in tokens.items() if v is not None}))


def make_client(tmp_path, health_token=HEALTH_TOKEN):
    settings = Settings(
        BASE_URL="http://localhost", GITHUB_CLIENT_ID="x", GITHUB_CLIENT_SECRET="x",
        DATA_DIR=tmp_path, HEALTH_TOKEN=health_token,
    )
    mcp = FastMCP("t")
    health.register(mcp, settings)
    transport = httpx.ASGITransport(app=mcp.http_app())
    return httpx.AsyncClient(transport=transport, base_url="http://localhost")


@pytest.fixture
async def client(tmp_path):
    async with make_client(tmp_path) as c:
        yield c


AUTH = {"x-health-token": HEALTH_TOKEN}


async def test_200_auth_ok_with_a_valid_session(client, tmp_path):
    write_tokens(tmp_path / "tokens.json")
    res = await client.get("/health/auth", headers=AUTH)
    assert res.status_code == 200
    assert "auth_ok" in res.text


async def test_503_auth_expired_when_alza_rejected_the_refresh_token(client, tmp_path):
    write_tokens(tmp_path / "tokens.json", last_refresh_error={"at": iso(timedelta()), "kind": "rejected", "status": 400})
    res = await client.get("/health/auth", headers=AUTH)
    assert res.status_code == 503
    assert "auth_expired" in res.text


@pytest.mark.parametrize("contents", [None, "{}", '{"access_token": "a"}'])
async def test_503_auth_expired_when_never_signed_in(client, tmp_path, contents):
    if contents is not None:
        (tmp_path / "tokens.json").write_text(contents)
    res = await client.get("/health/auth", headers=AUTH)
    assert (res.status_code, res.json()["status"]) == (503, "auth_expired")


@pytest.mark.parametrize("overrides", [
    {"last_refresh_error": {"at": "x", "kind": "error", "status": 403}},  # refresh failing (Cloudflare 403)
    {"expires_at": iso(-timedelta(minutes=5))},                           # past expiry: not refreshing
    {"expires_at": None, "obtained_at": iso(-timedelta(hours=3)), "expires_in": 5400},
])
async def test_503_auth_error_when_the_session_is_not_being_kept_alive(client, tmp_path, overrides):
    write_tokens(tmp_path / "tokens.json", **overrides)
    res = await client.get("/health/auth", headers=AUTH)
    assert (res.status_code, res.json()["status"]) == (503, "auth_error")


async def test_503_auth_error_when_the_store_is_unreadable(client, tmp_path):
    (tmp_path / "tokens.json").write_text("{not json")
    res = await client.get("/health/auth", headers=AUTH)
    assert (res.status_code, res.json()["status"]) == (503, "auth_error")


@pytest.mark.parametrize("headers", [{}, {"x-health-token": ""}, {"x-health-token": "wrong"}, {"x-health-token": HEALTH_TOKEN + "x"}])
async def test_401_without_or_with_a_wrong_token(client, tmp_path, headers):
    write_tokens(tmp_path / "tokens.json")
    res = await client.get("/health/auth", headers=headers)
    assert res.status_code == 401
    assert res.text == ""


@pytest.mark.parametrize("headers", [{}, {"x-health-token": ""}, AUTH])
async def test_unset_health_token_never_opens_the_endpoint(tmp_path, headers):
    write_tokens(tmp_path / "tokens.json")
    async with make_client(tmp_path, health_token="") as c:
        res = await c.get("/health/auth", headers=headers)
    assert (res.status_code, res.json()["status"]) == (503, "auth_error")


@pytest.mark.parametrize("overrides", [{}, {"last_refresh_error": {"at": "x", "kind": "rejected", "status": 400}}])
async def test_responses_never_contain_tokens(client, tmp_path, overrides):
    write_tokens(tmp_path / "tokens.json", **overrides)
    res = await client.get("/health/auth", headers=AUTH)
    assert SECRET not in res.text and "at-secret" not in res.text
    assert set(res.json()) == {"status"}


async def test_state_is_cached_for_60_seconds(client, tmp_path, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(health.time, "monotonic", lambda: now[0])
    path = tmp_path / "tokens.json"
    write_tokens(path)
    assert (await client.get("/health/auth", headers=AUTH)).status_code == 200

    path.unlink()  # the session dies, but the answer is cached
    now[0] += health.CACHE_SECONDS - 1
    assert (await client.get("/health/auth", headers=AUTH)).status_code == 200
    now[0] += 2
    assert (await client.get("/health/auth", headers=AUTH)).status_code == 503
