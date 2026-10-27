"""One-time Alza sign-in as a web page: /alza/login?token=<SETUP_TOKEN>.

The page asks the running Alza server for a sign-in link (`auth_start`), you
sign in to Alza in the browser, and paste back the `alza://identity?code=…`
address the sign-in ends on; the page hands it to `auth_exchange`. The Alza
server keeps the PKCE verifier in memory between the two steps, which works
here because it is one long-lived process, and exchanges the code over the
same transport as all its account requests. With ALZA_PERSIST_SIGNIN=1 it
writes the tokens to its store, so the sign-in survives restarts.

Agents never reach these two tools: they are called on the gateway's own
backend session, and policy.ALLOWED_TOOLS does not list them. The route sits
outside the MCP OAuth layer, so it is guarded by SETUP_TOKEN instead.
"""

from __future__ import annotations

import hmac
import logging
from html import escape

from fastmcp import Client, FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from .settings import Settings

logger = logging.getLogger(__name__)


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title)}</title>"
        f"<body style='font-family:system-ui;max-width:40em;margin:3em auto;padding:0 1em;line-height:1.5'>"
        f"<h1>{escape(title)}</h1>{body}</body>",
        status_code=status,
        headers={"cache-control": "no-store", "referrer-policy": "no-referrer"},
    )


def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


def register(mcp: FastMCP, alza: Client, settings: Settings) -> None:
    def authorised(token: str) -> bool:
        # An unset SETUP_TOKEN disables the page rather than opening it.
        return bool(settings.setup_token) and hmac.compare_digest(token, settings.setup_token)

    @mcp.custom_route("/alza/login", methods=["GET"])
    async def login_start(request: Request) -> Response:
        token = request.query_params.get("token", "")
        if not authorised(token):
            return _page("Forbidden", "<p>Invalid or missing setup token.</p>", 403)

        result = await alza.call_tool("auth_start", {}, raise_on_error=False)
        if result.is_error:
            logger.error("auth_start failed: %s", _text(result))
            return _page("Sign-in could not start", f"<pre>{escape(_text(result))}</pre>", 502)
        start = result.structured_content or {}
        url, state = start.get("authorizationUrl"), start.get("state")
        if not url or not state:
            return _page("Sign-in could not start", "<p>The Alza server returned no sign-in link.</p>", 502)

        return _page(
            "Přihlášení k Alze",
            f"""
<ol>
<li>Otevři vývojářské nástroje (Chrome: ⌥⌘I → <b>Network</b>, zaškrtni <b>Preserve log</b>).</li>
<li><a href="{escape(url)}" target="_blank" rel="noopener noreferrer"><b>Přihlas se k Alze</b></a> (otevře se v novém panelu).</li>
<li>Po přihlášení se prohlížeč pokusí otevřít <code>alza://identity?code=…</code> a selže, to je v pořádku.
Tu adresu najdeš v Console (chyba o <code>alza://</code>) nebo v Network u posledního přesměrování v hlavičce <code>Location</code>.</li>
<li>Vlož ji sem. Kód platí jen pár minut.</li>
</ol>
<form method=post action="/alza/login">
<input type=hidden name=token value="{escape(token)}">
<input type=hidden name=state value="{escape(state)}">
<textarea name=redirect rows=4 style="width:100%" placeholder="alza://identity?code=…" required></textarea>
<p><button type=submit>Dokončit přihlášení</button></p>
</form>
<p><small>Heslo zadáváš jen Alze; sem jde jen jednorázový kód. Nový pokus = načti tuhle stránku znovu.</small></p>
""",
        )

    @mcp.custom_route("/alza/login", methods=["POST"])
    async def login_finish(request: Request) -> Response:
        form = await request.form()
        if not authorised(str(form.get("token", ""))):
            return _page("Forbidden", "<p>Invalid or missing setup token.</p>", 403)
        redirect = str(form.get("redirect", "")).strip()
        state = str(form.get("state", ""))
        if not redirect:
            return _page("Chybí adresa", "<p>Vlož adresu <code>alza://identity?code=…</code>.</p>", 400)

        result = await alza.call_tool("auth_exchange", {"code": redirect, "state": state}, raise_on_error=False)
        if result.is_error:
            logger.error("auth_exchange failed: %s", _text(result))
            return _page(
                "Přihlášení se nepovedlo",
                f"<pre style='white-space:pre-wrap'>{escape(_text(result))}</pre>"
                "<p>Načti přihlašovací stránku znovu a zkus to s novým kódem.</p>",
                502,
            )
        logger.info("Alza sign-in completed")
        return _page(
            "Přihlášeno",
            "<p>Alza server je přihlášený a tokeny jsou uložené. Tuhle stránku můžeš zavřít; "
            "znovu ji budeš potřebovat jen po odhlášení nebo zneplatnění přístupu.</p>",
        )
