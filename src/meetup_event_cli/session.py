"""Session cookie taken from a logged-in browser.

Meetup only hands out OAuth clients to paying Pro subscribers, which PyCologne
is not (see CLAUDE.md). The browser reaches the same GraphQL endpoint with a
session cookie and an organizer role, and that path is verified to accept
`editEvent`, see docs/browser-flow.md.

The cookie is a live credential for the whole account, so it is kept in a file
with mode 0600 rather than in an environment variable, where it would leak into
process listings and shell history.
"""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser()
COOKIE_PATH = CONFIG_DIR / "meetup-event-cli" / "cookie"

SETUP_HINT = f"""How to set it up:

  1. Log in to meetup.com in your browser.
  2. Open DevTools, Application, Cookies, https://www.meetup.com.
  3. Copy the whole cookie header. In the Network tab, right click any request
     to /gql2, "Copy as cURL", and take the value after -H 'cookie: '.
  4. Write it into {COOKIE_PATH} and run: chmod 600 {COOKIE_PATH}

The cookie belongs to your whole Meetup account, not just to one group. Treat
it like a password, and log out once to invalidate it if it ever leaks."""


COOKIE_DOMAIN = "meetup.com"

# The only cookie that actually authenticates. Verified with
# tools/probe_session_auth.py: every other cookie in the header, MEETUP_SESSION
# included, identifies as anonymous on its own. It is a JWT valid for one hour,
# which is why the cookie file goes stale so quickly and why the browser has to
# be consulted again afterwards.
AUTH_COOKIE = "__meetup_auth_access_token"

# Refresh a little before the token actually dies, so a slow command does not
# expire halfway through.
EXPIRY_MARGIN = timedelta(minutes=2)


class SessionError(RuntimeError):
    """The session cookie is missing, unreadable or obviously not a cookie."""


BROWSERS = ("chrome", "firefox")


def _read_browser(name: str, domain: str) -> str | None:
    """The cookie header from one browser, or None if it has nothing for us."""
    try:
        import browser_cookie3
    except ImportError as exc:  # pragma: no cover, the dependency is declared
        raise SessionError(f"browser-cookie3 is not installed: {exc}") from exc

    reader = getattr(browser_cookie3, name, None)
    if reader is None:
        raise SessionError(f"browser-cookie3 cannot read {name}.")

    try:
        jar = reader(domain_name=domain)
    except Exception:
        # A browser that is not installed, a locked keyring, a changed format:
        # all of these are reasons to try the next browser, not to give up.
        return None

    pairs = [f"{cookie.name}={cookie.value}" for cookie in jar]
    return "; ".join(pairs) if pairs else None


def _pick_freshest(candidates: dict[str, str]) -> tuple[str, str]:
    """Choose the browser whose token lives longest, so the file lasts longer."""
    usable = {name: cookie for name, cookie in candidates.items() if is_usable(cookie)}
    pool = usable or candidates
    name = max(pool, key=lambda key: expires_at(pool[key]) or datetime.min.replace(tzinfo=UTC))
    return pool[name], name


def cookie_from_browser(domain: str = COOKIE_DOMAIN, browser: str = "auto") -> tuple[str, str]:
    """Read the cookie out of a local browser, returning it and its source.

    Convenient, but fragile by nature: it depends on the browser's on-disk
    format and on the system keyring holding the decryption key, both of which
    change without warning. The file remains the primary route precisely
    because it does not depend on either.

    With "auto" every supported browser is tried and the one holding the
    longest lived token wins, which matters because that token expires after an
    hour and only the browser you actually use keeps it fresh.
    """
    names = BROWSERS if browser == "auto" else (browser,)

    candidates = {}
    for name in names:
        cookie = _read_browser(name, domain)
        if cookie:
            candidates[name] = cookie

    if not candidates:
        tried = ", ".join(names)
        message = (
            f"No cookies for {domain} found in: {tried}.\n\n"
            "Log in to meetup.com in one of them, and make sure the system "
            f"keyring is unlocked. Otherwise use the file:\n\n{SETUP_HINT}"
        )
        relinkable = find_relinkable_firefox_profile()
        if "firefox" in names and relinkable is not None:
            message += f"\n\n{firefox_relink_hint(relinkable)}"
        raise SessionError(message)

    return _pick_freshest(candidates)


# The two locations browser_cookie3 hardcodes and actually knows how to read,
# relative to the home directory.
STANDARD_FIREFOX_PATHS = (
    "snap/firefox/common/.mozilla/firefox",
    ".mozilla/firefox",
)

# Non-standard locations seen in the wild, where a profile exists but
# browser_cookie3 has no way to find it on its own.
ALTERNATE_FIREFOX_PATHS = (
    # An XDG-relocated build, observed 2026-08-15: a Firefox install that
    # keeps its profile here instead of ~/.mozilla/firefox, for reasons
    # unrelated to this project.
    ".config/mozilla/firefox",
    ".var/app/org.mozilla.firefox/.mozilla/firefox",  # flatpak
)

DEFAULT_FIREFOX_LINK = Path.home() / ".mozilla/firefox"


def find_relinkable_firefox_profile(*, home: Path | None = None) -> Path | None:
    """An alternate Firefox profile root that a symlink could expose.

    Only returns something when none of the standard paths already work --
    there is nothing to fix otherwise -- and when a real profile (a
    `profiles.ini`) is actually found at one of the known alternate
    locations. `_read_browser` swallows the underlying error to keep trying
    other browsers, which is correct for that purpose but would otherwise
    hide a one-time, fixable setup problem from the user completely.
    """
    home = home or Path.home()
    if any((home / relative).is_dir() for relative in STANDARD_FIREFOX_PATHS):
        return None
    for relative in ALTERNATE_FIREFOX_PATHS:
        candidate = home / relative
        if (candidate / "profiles.ini").is_file():
            return candidate
    return None


def firefox_relink_hint(target: Path, *, link_path: Path | None = None) -> str:
    """Explain the fix for a relinkable profile, in prose."""
    link = link_path or DEFAULT_FIREFOX_LINK
    return (
        f"Found a Firefox profile at {target}, but the usual path {link} does not "
        "exist, so the browser-cookie library cannot find it on its own. Fix it "
        f"with:\n\n  ln -s {target} {link}\n\n"
        "Or let this tool create that symlink for you: "
        "meetup-event fix-firefox-profile"
    )


def relink_firefox_profile(target: Path, *, link_path: Path | None = None) -> Path:
    """Point the standard Firefox path at the real profile directory.

    Idempotent: does nothing if the link already points at `target`. Refuses
    to touch `link_path` if something else is already there, rather than
    silently replacing a real directory or a symlink to somewhere else.
    """
    link = link_path or DEFAULT_FIREFOX_LINK
    if link.is_symlink() and link.resolve() == target.resolve():
        return link
    if link.exists() or link.is_symlink():
        raise SessionError(
            f"{link} already exists and is not a symlink to {target}. "
            "Not touching it; remove or fix it by hand."
        )
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    return link


def load_cookie(path: Path | None = None) -> str:
    """Read the cookie header, complaining in a way that says what to do next."""
    cookie_path = path or COOKIE_PATH

    try:
        raw = cookie_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SessionError(f"No session cookie at {cookie_path}.\n\n{SETUP_HINT}") from exc
    except OSError as exc:
        raise SessionError(f"Cannot read {cookie_path}: {exc}") from exc

    cookie = " ".join(raw.split()).strip()
    if not cookie:
        raise SessionError(f"{cookie_path} is empty.\n\n{SETUP_HINT}")
    if "=" not in cookie:
        raise SessionError(
            f"{cookie_path} does not look like a cookie header. "
            f"Expected 'name=value; name=value'.\n\n{SETUP_HINT}"
        )

    return cookie


def write_cookie(cookie: str, path: Path | None = None) -> Path:
    """Store the cookie, created with 0600 so it is never briefly world readable."""
    cookie_path = path or COOKIE_PATH
    cookie_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(cookie_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(cookie.strip() + "\n")
    return cookie_path


def check_permissions(path: Path | None = None) -> str | None:
    """Return a warning if the cookie file is readable by others, else None."""
    cookie_path = path or COOKIE_PATH
    try:
        mode = cookie_path.stat().st_mode
    except OSError:
        return None
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        return f"{cookie_path} is readable by other users. Run: chmod 600 {cookie_path}"
    return None


def expires_at(cookie: str) -> datetime | None:
    """When the authenticating token runs out, or None if it cannot be read.

    The claims are read without verifying the signature: we are not the
    audience of this token and only need its expiry.
    """
    import jwt

    for part in cookie.split(";"):
        name, _, value = part.strip().partition("=")
        if name != AUTH_COOKIE or not value:
            continue
        try:
            claims = jwt.decode(value, options={"verify_signature": False})
        except jwt.PyJWTError:
            return None
        exp = claims.get("exp")
        return datetime.fromtimestamp(exp, tz=UTC) if exp else None
    return None


def has_auth_cookie(cookie: str) -> bool:
    """Whether the header contains the one cookie that actually authenticates."""
    for part in cookie.split(";"):
        name, _, value = part.strip().partition("=")
        if name == AUTH_COOKIE and value:
            return True
    return False


def is_usable(cookie: str) -> bool:
    """Whether the cookie is worth sending, as far as we can tell locally.

    Only checks whether the auth cookie is present, not its embedded `exp`
    claim: confirmed 2026-08-15 that a browser-session request (including
    `editEvent`) succeeds days after that claim's expiry, so it is not
    authoritative for this endpoint and must not be used to prefer one
    browser's cookie jar over another's. A jar without the auth cookie at
    all, e.g. a browser nobody is logged in with, can never authenticate and
    must never outrank one that has it, however stale that one's claim looks.
    The API remains the real judge of validity either way.
    """
    return has_auth_cookie(cookie)


def resolve_cookie(path: Path | None = None, *, allow_browser: bool = True) -> tuple[str, str]:
    """The cookie plus where it came from, preferring the file.

    The file wins because it is explicit and stable. But the token inside it
    only lives an hour, so a stale file is refreshed from the browser, which
    keeps its own copy current for as long as the login lasts.
    """
    cookie_path = path or COOKIE_PATH

    if cookie_path.exists():
        cookie = load_cookie(cookie_path)
        if is_usable(cookie):
            return cookie, f"file {cookie_path}"
        if not allow_browser:
            raise SessionError(
                f"The token in {cookie_path} has expired.\n\n"
                "Refresh it with: meetup-event import-cookie --from-browser"
            )
        fresh, browser = cookie_from_browser()
        if not is_usable(fresh):
            message = (
                f"The token in {browser} has expired too. Open meetup.com there, "
                "make sure you are logged in, then run: "
                "meetup-event import-cookie --from-browser"
            )
            relinkable = find_relinkable_firefox_profile()
            if relinkable is not None:
                message += f"\n\n{firefox_relink_hint(relinkable)}"
            raise SessionError(message)
        write_cookie(fresh, cookie_path)
        return fresh, f"{browser}, refreshed {cookie_path}"

    if not allow_browser:
        raise SessionError(f"No session cookie at {cookie_path}.\n\n{SETUP_HINT}")

    cookie, browser = cookie_from_browser()
    return cookie, browser


def cookie_names(cookie: str) -> list[str]:
    """The names in a cookie header, for diagnostics that must not print values."""
    return [part.split("=", 1)[0].strip() for part in cookie.split(";") if "=" in part]
