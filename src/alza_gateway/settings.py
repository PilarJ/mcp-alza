"""Configuration, loaded from environment / .env."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .external_auth import parse_subjects


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Public URL this server is reachable at (no trailing slash). ---
    base_url: str = Field(alias="BASE_URL")

    # --- Inbound auth: GitHub OAuth app used to authenticate MCP clients. ---
    github_client_id: str = Field(default="", alias="GITHUB_CLIENT_ID")
    github_client_secret: str = Field(default="", alias="GITHUB_CLIENT_SECRET")
    # proxy: this server runs its own GitHub login (GITHUB_*, ALLOWED_GITHUB_LOGINS).
    # external: tokens come from the authorization server at AUTH_ISSUER, and only
    # ALLOWED_SUBJECTS decides who gets in; the GitHub settings above are ignored.
    auth_mode: Literal["proxy", "external"] = Field(default="proxy", alias="AUTH_MODE")
    auth_issuer: str = Field(default="", alias="AUTH_ISSUER")
    allowed_subjects_raw: str = Field(default="", alias="ALLOWED_SUBJECTS")

    # Only these GitHub logins may use the server. Empty means nobody, on
    # purpose: an unset allowlist must fail closed, never open.
    # Kept as a raw string because pydantic-settings JSON-decodes list fields
    # straight out of the environment, which a comma-separated value fails.
    allowed_github_logins_raw: str = Field(default="", alias="ALLOWED_GITHUB_LOGINS")

    # Stable signing key for the tokens FastMCP issues to clients. Without it
    # a fresh key is generated per process, so every restart silently logs
    # every client out.
    jwt_signing_key: str | None = Field(default=None, alias="JWT_SIGNING_KEY")

    # Guards the one-time /alza/login sign-in page. Empty disables the page.
    setup_token: str = Field(default="", alias="SETUP_TOKEN")

    # Header token (X-Health-Token) for GET /health/auth. Empty: the endpoint answers 503.
    health_token: str = Field(default="", alias="HEALTH_TOKEN")

    # --- The Alza MCP server, run as a child process over stdio. ---
    alza_command: str = Field(default="node", alias="ALZA_COMMAND")
    alza_entrypoint: str = Field(default="/opt/alza/dist/index.js", alias="ALZA_ENTRYPOINT")
    # Storefront: https://www.alza.cz, .sk, ...
    alza_base_url: str = Field(default="https://www.alza.cz", alias="ALZA_BASE_URL")

    data_dir: Path = Field(default=Path("/data"), alias="DATA_DIR")
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8000, alias="PORT")

    @field_validator("base_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @model_validator(mode="after")
    def _check_auth_mode(self) -> "Settings":
        if self.auth_mode == "proxy":
            if not (self.github_client_id and self.github_client_secret):
                raise ValueError("GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET are required.")
        else:
            self.auth_issuer = self.auth_issuer.rstrip("/")
            if not self.auth_issuer.startswith("https://"):
                raise ValueError("AUTH_MODE=external needs AUTH_ISSUER, an https URL.")
            _ = self.allowed_subjects  # malformed or empty: stop the start
        return self

    @property
    def allowed_subjects(self) -> frozenset[str]:
        return parse_subjects(self.allowed_subjects_raw)

    @property
    def allowed_github_logins(self) -> list[str]:
        return [item.strip() for item in self.allowed_github_logins_raw.split(",") if item.strip()]

    @property
    def token_path(self) -> Path:
        """Alza OAuth tokens, written at /alza/login and refreshed by the server."""
        return self.data_dir / "tokens.json"


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
