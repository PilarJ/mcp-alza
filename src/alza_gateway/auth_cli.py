"""`mcp-alza-auth`: one-time Alza sign-in, run by a human in the container.

Wraps alza-mcp-community's own login script: it prints an Alza sign-in link,
you sign in in your browser and paste back the `alza://identity?code=...`
address the page ends on. Your password never reaches this server. The
tokens land where the gateway's Alza server reads them; restart the
container afterwards so it picks them up.
"""

from __future__ import annotations

import os

from .settings import load_settings


def main() -> None:
    settings = load_settings()
    settings.token_path.parent.mkdir(parents=True, exist_ok=True)
    os.environ["ALZA_TOKEN_FILE"] = str(settings.token_path)
    script = os.path.join(os.path.dirname(settings.alza_entrypoint), "..", "scripts", "alza-auth-login.mjs")
    os.execvp(settings.alza_command, [settings.alza_command, os.path.normpath(script)])
