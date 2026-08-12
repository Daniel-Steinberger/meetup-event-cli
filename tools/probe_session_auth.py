"""Find out which cookies actually carry the Meetup session.

The CLI sends the whole cookie header, which is robust but opaque: when Meetup
changes its authentication, this tells you what still works and what does not.
Part of the protocol described in docs/browser-flow.md.

Reads the cookie from ~/.config/meetup-event-cli/cookie, so no credential is
ever written into this file or onto the command line.

    uv run python tools/probe_session_auth.py
    uv run python tools/probe_session_auth.py --write 315381993

Without --write it only runs `self` queries, which prove authentication and
change nothing. With --write it additionally writes an event description back
unchanged, which is the only way to prove the mutation is allowed too.
"""

from __future__ import annotations

import argparse
import sys

import httpx

sys.path.insert(0, "src")

from meetup_event_cli.api import EDIT_EVENT_MUTATION, EVENT_QUERY, SELF_QUERY  # noqa: E402
from meetup_event_cli.config import BROWSER_GRAPHQL_URL  # noqa: E402
from meetup_event_cli.session import SessionError, load_cookie  # noqa: E402

TIMEOUT = 30.0

# Cookies that clearly cannot carry a session. Skipping them keeps the output
# readable; everything else is probed one by one.
NOISE = {
    "OptanonConsent",
    "OptanonAlertBoxClosed",
    "eupubconsent-v2",
    "__stripe_mid",
    "g_state",
    "COOKIE_ID_PICOX_ID",
    "MEETUP_BROWSER_LOCATION_COORDS",
    "MEETUP_MEMBER_LOCATION",
    "MEETUP_LANGUAGE",
    "isSpooner",
}


def post(query: str, variables: dict, cookie: str | None) -> dict:
    response = httpx.post(
        BROWSER_GRAPHQL_URL,
        json={"query": query, "variables": variables},
        headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def identifies(cookie: str | None) -> str:
    """Report who Meetup thinks we are with this credential."""
    try:
        payload = post(SELF_QUERY, {}, cookie)
    except httpx.HTTPError as exc:
        return f"transport error: {exc}"
    if payload.get("errors"):
        return "error: " + "; ".join(e.get("message", "?") for e in payload["errors"])
    member = (payload.get("data") or {}).get("self")
    if not member or not member.get("id"):
        return "anonymous"
    return f"authenticated as {member.get('name')} (id {member.get('id')})"


def split(cookie: str) -> list[tuple[str, str]]:
    pairs = []
    for part in cookie.split(";"):
        if "=" in part:
            name, value = part.split("=", 1)
            pairs.append((name.strip(), value.strip()))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        metavar="EVENT_ID",
        help="Also prove the mutation by writing the description back unchanged.",
    )
    args = parser.parse_args()

    try:
        cookie = load_cookie()
    except SessionError as exc:
        print(exc, file=sys.stderr)
        return 2

    pairs = split(cookie)
    print(f"cookie header carries {len(pairs)} cookies\n")

    print(f"{'no cookies at all':44} -> {identifies(None)}")
    print(f"{'the full header':44} -> {identifies(cookie)}\n")

    carriers = []
    for name, value in pairs:
        if name in NOISE:
            continue
        result = identifies(f"{name}={value}")
        print(f"{name:44} -> {result}")
        if result.startswith("authenticated"):
            carriers.append(name)

    print()
    if carriers:
        print(f"sufficient on their own: {', '.join(carriers)}")
    else:
        print("no single cookie was sufficient, the session needs a combination")

    if args.write:
        print(f"\nproving the mutation on event {args.write}, writing it back unchanged")
        event = (post(EVENT_QUERY, {"eventId": args.write}, cookie).get("data") or {}).get("event")
        if not event:
            print("could not read the event", file=sys.stderr)
            return 1
        payload = post(
            EDIT_EVENT_MUTATION,
            {
                "input": {
                    "eventId": args.write,
                    "description": event["description"],
                    "applyToSeries": False,
                }
            },
            cookie,
        )
        result = (payload.get("data") or {}).get("editEvent") or {}
        if payload.get("errors") or result.get("errors"):
            problems = payload.get("errors") or result.get("errors")
            print("write refused: " + "; ".join(e.get("message", "?") for e in problems))
            return 1
        print("write accepted, description unchanged")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
