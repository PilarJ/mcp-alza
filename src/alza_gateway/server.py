"""Remote MCP connector for Alza.cz: GitHub OAuth in front, alza-mcp-community behind."""

from __future__ import annotations

import logging
import os

import httpx
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from fastmcp.server import create_proxy
from fastmcp.server.auth.providers.github import GitHubProvider

from . import external_auth, health, login, policy
from .middleware import GitHubAllowlistMiddleware, ToolPolicyMiddleware
from .settings import Settings, load_settings

logger = logging.getLogger(__name__)

# Passed through to the Alza server; the stdio transport otherwise hands the
# child only a minimal default environment.
PASSTHROUGH_ENV = (
    "PATH", "HOME", "LANG", "TZ", "PLAYWRIGHT_BROWSERS_PATH",
    "ALZA_CF_PYTHON", "ALZA_LOG_LEVEL", "ALZA_PROXY_URL", "ALZA_OAUTH_AUTHORITY",
)


def alza_env(settings: Settings) -> dict[str, str]:
    env = {k: os.environ[k] for k in PASSTHROUGH_ENV if k in os.environ}
    env.update(
        ALZA_BASE_URL=settings.alza_base_url,
        ALZA_TOKEN_FILE=str(settings.token_path),
        ALZA_TOOLS_ALLOW=",".join(sorted(policy.ALLOWED_TOOLS | policy.GATEWAY_ONLY_TOOLS)),
        ALZA_MUTATION_ACTIONS_ALLOW=",".join(sorted(policy.ALLOWED_MUTATION_ACTIONS)),
        # A sign-in at /alza/login is written to the token store.
        ALZA_PERSIST_SIGNIN="1",
        ALZA_MCP_SKIP_INSTALL="1",
    )
    return env


async def connect_alza(settings: Settings) -> Client:
    """Start the Alza server and keep one session open for the gateway's lifetime.

    A proxy normally opens a fresh backend session per request. Here that
    would restart the Alza server every time and lose what it keeps in
    memory: the signed-in user and the one-time tokens `prepare_mutation`
    issues for the next call. A connected client is reused instead.
    """
    transport = StdioTransport(
        command=settings.alza_command,
        args=[settings.alza_entrypoint],
        env=alza_env(settings),
        keep_alive=True,
    )
    client = Client(transport)
    await client.__aenter__()
    return client


def build_server(
    settings: Settings, alza: Client, http_client: httpx.AsyncClient | None = None
):
    if settings.auth_mode == "external":
        auth = external_auth.build_auth(
            settings.auth_issuer, settings.base_url, "alza", http_client
        )
        allowlist = external_auth.SubjectAllowlistMiddleware(settings.allowed_subjects)
    else:
        auth = GitHubProvider(
            client_id=settings.github_client_id,
            client_secret=settings.github_client_secret,
            base_url=settings.base_url,
            # Without a stable key, restarting the container invalidates every
            # token FastMCP has issued and all clients must sign in again.
            jwt_signing_key=settings.jwt_signing_key,
        )
        allowlist = GitHubAllowlistMiddleware(settings.allowed_github_logins)
    mcp = create_proxy(alza, name="alza", auth=auth)
    mcp.add_middleware(allowlist)
    mcp.add_middleware(ToolPolicyMiddleware())
    login.register(mcp, alza, settings)
    health.register(mcp, settings)
    return mcp


async def serve(settings: Settings) -> None:
    alza = await connect_alza(settings)
    try:
        mcp = build_server(settings, alza)
        logger.info("Serving MCP at %s/mcp", settings.base_url)
        await mcp.run_async(transport="http", host=settings.host, port=settings.port)
    finally:
        await alza.__aexit__(None, None, None)


def main() -> None:
    import asyncio

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()

    if settings.auth_mode == "proxy" and not settings.allowed_github_logins:
        # Fail loudly rather than hand the Alza account to any GitHub account.
        raise SystemExit(
            "ALLOWED_GITHUB_LOGINS is empty. Set it to the GitHub logins that may "
            "use this server; otherwise it would deny everyone."
        )
    if not settings.token_path.exists():
        logger.warning(
            "No Alza sign-in at %s: catalog tools work, the basket and orders do not. Sign in at %s/alza/login?token=<SETUP_TOKEN>.",
            settings.token_path,
            settings.base_url,
        )

    asyncio.run(serve(settings))


if __name__ == "__main__":
    main()
