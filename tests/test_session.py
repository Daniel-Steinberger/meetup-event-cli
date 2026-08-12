"""Tests for loading the browser session cookie."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from meetup_event_cli.cli import _extract_cookie
from meetup_event_cli.session import (
    AUTH_COOKIE,
    SessionError,
    _pick_freshest,
    check_permissions,
    cookie_names,
    expires_at,
    is_usable,
    load_cookie,
    resolve_cookie,
    write_cookie,
)

COOKIE = "MEETUP_SESSION=abc; memberId=42; MEETUP_LANGUAGE=language=en"


def test_reads_and_normalises_the_cookie(tmp_path):
    path = tmp_path / "cookie"
    # Copying out of DevTools tends to bring along newlines and stray spaces.
    path.write_text(f"  {COOKIE}\n\n", encoding="utf-8")

    assert load_cookie(path) == COOKIE


def test_missing_file_explains_the_setup(tmp_path):
    with pytest.raises(SessionError) as error:
        load_cookie(tmp_path / "absent")

    message = str(error.value)
    assert "No session cookie" in message
    assert "DevTools" in message


def test_rejects_empty_and_malformed_files(tmp_path):
    empty = tmp_path / "empty"
    empty.write_text("\n  \n", encoding="utf-8")
    with pytest.raises(SessionError, match="empty"):
        load_cookie(empty)

    junk = tmp_path / "junk"
    junk.write_text("this is not a cookie", encoding="utf-8")
    with pytest.raises(SessionError, match="does not look like a cookie"):
        load_cookie(junk)


def test_warns_only_about_group_or_world_readable_files(tmp_path):
    path = tmp_path / "cookie"
    path.write_text(COOKIE, encoding="utf-8")

    path.chmod(0o600)
    assert check_permissions(path) is None

    path.chmod(0o644)
    assert "chmod 600" in check_permissions(path)


def test_file_is_preferred_over_the_browser(tmp_path):
    path = tmp_path / "cookie"
    path.write_text(COOKIE, encoding="utf-8")

    cookie, source = resolve_cookie(path)

    assert cookie == COOKIE
    assert str(path) in source
    # The browser is not consulted at all when a file exists, so a locked
    # keyring or a closed browser cannot break the normal path.
    assert "Chrome" not in source


def test_resolve_without_browser_fallback_explains_the_setup(tmp_path):
    with pytest.raises(SessionError) as error:
        resolve_cookie(tmp_path / "absent", allow_browser=False)

    assert "DevTools" in str(error.value)


def test_write_cookie_is_private_from_the_start(tmp_path):
    path = write_cookie(f"  {COOKIE}  ", tmp_path / "cookie")

    assert path.read_text(encoding="utf-8") == COOKIE + "\n"
    assert path.stat().st_mode & 0o777 == 0o600


def test_extracts_the_cookie_from_a_curl_paste():
    curl = (
        "curl 'https://www.meetup.com/gql2' -H 'content-type: application/json' "
        f"-H 'cookie: {COOKIE}' --data-raw '{{}}'"
    )

    assert _extract_cookie(curl) == COOKIE
    assert _extract_cookie(f"curl https://x -b '{COOKIE}'") == COOKIE
    # A bare header, pasted without the surrounding command.
    assert _extract_cookie(f"  {COOKIE}\n") == COOKIE


def test_extract_rejects_input_without_a_cookie():
    with pytest.raises(SessionError, match="No cookie found"):
        _extract_cookie("curl https://www.meetup.com/gql2")


def _cookie_expiring_in(minutes: int) -> str:
    """A cookie header whose auth token expires in `minutes`."""
    expiry = datetime.now(tz=UTC) + timedelta(minutes=minutes)
    # The signature is never checked, but a short key makes PyJWT warn.
    token = jwt.encode({"sub": "1", "exp": int(expiry.timestamp())}, "x" * 32)
    return f"MEETUP_SESSION=x; {AUTH_COOKIE}={token}; memberId=42"


def test_reads_the_expiry_without_verifying_the_signature():
    # We are not the audience of this token, so only the claims matter.
    expiry = expires_at(_cookie_expiring_in(30))

    assert expiry is not None
    assert 25 < (expiry - datetime.now(tz=UTC)).total_seconds() / 60 < 35


def test_a_cookie_without_the_auth_token_has_no_expiry():
    assert expires_at(COOKIE) is None
    # Unknown rather than expired: let the API decide instead of guessing.
    assert is_usable(COOKIE)


def test_usability_respects_the_safety_margin():
    assert is_usable(_cookie_expiring_in(30))
    assert not is_usable(_cookie_expiring_in(-5))
    # Inside the margin the token still lives, but not long enough to rely on.
    assert not is_usable(_cookie_expiring_in(1))


def test_picks_the_browser_with_the_longest_lived_token():
    candidates = {
        "firefox": _cookie_expiring_in(-1000),
        "chrome": _cookie_expiring_in(45),
    }

    _, name = _pick_freshest(candidates)

    assert name == "chrome"


def test_falls_back_to_an_expired_token_when_nothing_is_usable():
    # Better to hand over a dead token and let the API say so than to crash
    # with "no browser found" when a browser plainly had cookies.
    candidates = {"firefox": _cookie_expiring_in(-500), "chrome": _cookie_expiring_in(-100)}

    _, name = _pick_freshest(candidates)

    assert name == "chrome"


def test_cookie_names_never_expose_values():
    names = cookie_names(COOKIE)

    assert names == ["MEETUP_SESSION", "memberId", "MEETUP_LANGUAGE"]
    assert not any("abc" in name for name in names)
