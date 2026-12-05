"""Configuration loaded from environment variables or a .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ACCESS_TOKEN_URL = "https://secure.meetup.com/oauth2/access"
JWT_AUDIENCE = "api.meetup.com"

# The documented endpoint, reachable with an OAuth bearer token.
GRAPHQL_URL = "https://api.meetup.com/gql-ext"

# Where requests with a session cookie go. Until late 2026 this was /gql2, the
# endpoint the web frontend itself posts to. Since then that answers every
# request with HTTP 403, logged in or not, while the documented endpoint
# accepts the same session cookie. See docs/browser-flow.md.
BROWSER_GRAPHQL_URL = GRAPHQL_URL

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / "meetup-event-cli"
TOKEN_CACHE_PATH = CACHE_DIR / "access-token.json"


class ConfigError(RuntimeError):
    """Credentials are missing or unusable."""


@dataclass(frozen=True)
class Config:
    client_key: str
    signing_key_id: str
    member_id: str
    private_key_path: Path

    @property
    def private_key(self) -> str:
        try:
            return self.private_key_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(f"Cannot read private key: {self.private_key_path} ({exc})") from exc


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(
            f"Environment variable {name} is not set. See .env.example or the README for setup."
        )
    return value


def load_config() -> Config:
    """Load .env from the project directory and from ~/.config, then build the config."""
    load_dotenv()
    load_dotenv(Path("~/.config/meetup-event-cli/.env").expanduser(), override=False)

    key_path = Path(_require("MEETUP_PRIVATE_KEY_PATH")).expanduser()
    if not key_path.is_file():
        raise ConfigError(f"Private key not found: {key_path}")

    return Config(
        client_key=_require("MEETUP_CLIENT_KEY"),
        signing_key_id=_require("MEETUP_SIGNING_KEY_ID"),
        member_id=_require("MEETUP_MEMBER_ID"),
        private_key_path=key_path,
    )
