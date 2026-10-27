"""End-to-end through the real Alza server (no network needed: no tool here
reaches Alza). Needs a built alza-mcp-community; set ALZA_ENTRYPOINT to its
dist/index.js, otherwise the test is skipped."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from fastmcp.server import create_proxy

from alza_gateway import policy
from alza_gateway.middleware import ToolPolicyMiddleware
from alza_gateway.server import connect_alza
from alza_gateway.settings import Settings

ENTRYPOINT = os.environ.get("ALZA_ENTRYPOINT", "/opt/alza/dist/index.js")
pytestmark = pytest.mark.skipif(not Path(ENTRYPOINT).exists(), reason="alza-mcp-community not built")


@pytest.fixture
async def gateway(tmp_path):
    settings = Settings(
        BASE_URL="http://localhost", GITHUB_CLIENT_ID="x", GITHUB_CLIENT_SECRET="x",
        ALZA_ENTRYPOINT=ENTRYPOINT, DATA_DIR=tmp_path,
    )
    alza = await connect_alza(settings)
    # Same proxy as build_server, minus GitHub OAuth (covered by FastMCP).
    mcp = create_proxy(alza, name="alza")
    mcp.add_middleware(ToolPolicyMiddleware())
    async with Client(mcp) as client:
        yield client
    await alza.__aexit__(None, None, None)


async def test_lists_exactly_the_allowed_tools(gateway):
    names = {t.name for t in await gateway.list_tools()}
    assert names == policy.ALLOWED_TOOLS


async def test_backend_narrows_action_enums_too(gateway):
    tools = {t.name: t for t in await gateway.list_tools()}
    enum = set(tools["prepare_mutation"].inputSchema["properties"]["action"]["enum"])
    assert enum == policy.ALLOWED_MUTATION_ACTIONS


@pytest.mark.parametrize("name", ["web_place_order", "place_order", "delete_account", "set_toolset", "mobile_read", "auth_exchange"])
async def test_refuses_tools_outside_the_policy(gateway, name):
    with pytest.raises(ToolError, match="not available"):
        await gateway.call_tool(name, {})


@pytest.mark.parametrize("action", ["submit_discussion", "send_feedback", "web_place_order", "delete_account", None])
async def test_refuses_actions_outside_the_policy(gateway, action):
    with pytest.raises(ToolError, match="not available"):
        await gateway.call_tool("prepare_mutation", {"action": action, "payload": {}})


async def test_one_backend_session_keeps_tokens_between_calls(gateway):
    prepared = await gateway.call_tool("prepare_mutation", {"action": "coupon_add", "payload": {"coupon": "A"}})
    token = prepared.structured_content["confirmationToken"]
    # A different payload is refused before anything is sent to Alza. The
    # refusal says the payload differs, so the backend knew the token: a fresh
    # backend session would answer "Invalid or expired" instead.
    with pytest.raises(ToolError, match="differ from the payload"):
        await gateway.call_tool("mutate_list", {"action": "coupon_add", "confirmation_token": token, "payload": {"coupon": "B"}})
