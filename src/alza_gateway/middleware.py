"""Inbound authorisation and the tool policy, as FastMCP middleware."""

from __future__ import annotations

import logging

from fastmcp.exceptions import AuthorizationError, ToolError
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import Middleware, MiddlewareContext

from . import policy

logger = logging.getLogger(__name__)


class GitHubAllowlistMiddleware(Middleware):
    """Reject every message from a GitHub login outside the allowlist.

    FastMCP's GitHubProvider proves *that* a caller holds a valid GitHub
    identity, not that it is one we want. Without this check, anyone with a
    GitHub account could fill the owner's basket.
    """

    def __init__(self, allowed_logins: list[str]) -> None:
        # GitHub logins are case-preserving but case-insensitive.
        self._allowed = {login.casefold() for login in allowed_logins}

    async def on_message(self, context: MiddlewareContext, call_next):
        token = get_access_token()
        if token is None:
            raise AuthorizationError("Not authenticated.")

        login = (token.claims or {}).get("login")
        if not login or login.casefold() not in self._allowed:
            logger.warning("Denied GitHub login: %r", login)
            raise AuthorizationError("This account is not allowed to use this server.")

        return await call_next(context)


class ToolPolicyMiddleware(Middleware):
    """Show and run only the tools and mutation actions in `policy`."""

    async def on_list_tools(self, context: MiddlewareContext, call_next):
        tools = await call_next(context)
        return [t for t in tools if t.name in policy.ALLOWED_TOOLS]

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        reason = policy.check_call(context.message.name, context.message.arguments)
        if reason:
            logger.warning("Refused %s: %s", context.message.name, reason)
            raise ToolError(reason)
        return await call_next(context)
