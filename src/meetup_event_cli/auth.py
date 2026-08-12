"""Meetup authentication via the JWT bearer grant.

The authorization code flow is a poor fit for a CLI: Meetup's refresh tokens are
single use only, every use returns a new one and reusing one invalidates the
session. The JWT bearer grant needs no persistent state. We sign a fresh,
short-lived JWT with the private RSA key whenever a token is needed and exchange
it for an access token (valid for 3600 seconds).

The access token is cached locally so that not every CLI invocation triggers a
token roundtrip.
"""

from __future__ import annotations

import json
import os
import time

import httpx
import jwt

from .config import ACCESS_TOKEN_URL, JWT_AUDIENCE, TOKEN_CACHE_PATH, Config

JWT_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:jwt-bearer"

# The signed JWT is only the ticket for the token exchange, so keep it short-lived.
ASSERTION_LIFETIME = 120

# Safety margin so a token cannot expire in the middle of a request.
EXPIRY_SKEW = 60


class AuthError(RuntimeError):
    """Could not obtain an access token."""


def _build_assertion(config: Config) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": config.member_id,
            "iss": config.client_key,
            "aud": JWT_AUDIENCE,
            "exp": now + ASSERTION_LIFETIME,
        },
        config.private_key,
        algorithm="RS256",
        headers={"kid": config.signing_key_id},
    )


def _read_cached_token() -> str | None:
    try:
        cached = json.loads(TOKEN_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    token = cached.get("access_token")
    expires_at = cached.get("expires_at", 0)
    if token and isinstance(expires_at, (int, float)) and expires_at - EXPIRY_SKEW > time.time():
        return token
    return None


def _write_cached_token(token: str, expires_in: int) -> None:
    TOKEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"access_token": token, "expires_at": time.time() + expires_in}
    # Create with mode 0600 first, then write, so the token is never briefly
    # world-readable on disk.
    fd = os.open(TOKEN_CACHE_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)


def fetch_access_token(config: Config) -> str:
    """Exchange a freshly signed JWT for an access token."""
    response = httpx.post(
        ACCESS_TOKEN_URL,
        data={"grant_type": JWT_GRANT_TYPE, "assertion": _build_assertion(config)},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )

    if response.status_code != 200:
        raise AuthError(
            f"Token endpoint returned HTTP {response.status_code}: {response.text.strip()}"
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise AuthError(f"Token endpoint did not return JSON: {response.text.strip()}") from exc

    token = payload.get("access_token")
    if not token:
        raise AuthError(f"Response contains no access_token: {payload}")

    _write_cached_token(token, int(payload.get("expires_in", 3600)))
    return token


def get_access_token(config: Config, *, force_refresh: bool = False) -> str:
    """Return a valid access token, preferring the local cache."""
    if not force_refresh:
        cached = _read_cached_token()
        if cached:
            return cached
    return fetch_access_token(config)
