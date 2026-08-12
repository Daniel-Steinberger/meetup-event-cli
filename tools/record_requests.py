"""Record Meetup GraphQL requests from a running Chrome via the DevTools protocol.

The public API is closed to this project (see docs/browser-flow.md), so the
plan is to replay what the browser does. This script captures the shape of
those requests so they can be reproduced and, later, diffed when Meetup
changes something.

Known secrets are never written to disk: cookie and authorization values are
replaced by a placeholder that keeps only the name and the length, which is
what matters for reproducing the request. The redaction works from a list of
header names, so a header Meetup introduces later would pass through unredacted.
docs/recordings/ is therefore gitignored; read a recording before adding it
with 'git add -f'.

Usage:

    1. Start Chrome with a debugging port and a throwaway profile:

           make browser

    2. Log in to meetup.com in that window and open the event edit page.
    3. Run this script:

           make record

    4. Change the description and save. The request is captured, then press
       Ctrl-C.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import websockets

DEBUG_HOST = "http://127.0.0.1:9222"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "recordings"
INTERESTING = "gql"
SENSITIVE_HEADERS = {"cookie", "authorization", "x-csrf-token", "set-cookie"}


def redact(name: str, value: str) -> str:
    """Keep the structure of a secret header, drop the secret itself."""
    if name.lower() != "cookie":
        return f"<redacted, {len(value)} chars>"
    # For cookies the names are the useful part: they tell us which ones carry
    # the session. The values are live credentials and must not be stored.
    names = [part.split("=", 1)[0].strip() for part in value.split(";") if "=" in part]
    return "; ".join(f"{n}=<redacted>" for n in names)


def clean_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        name: redact(name, value) if name.lower() in SENSITIVE_HEADERS else value
        for name, value in headers.items()
    }


def summarize_body(post_data: str | None) -> Any:
    if not post_data:
        return None
    try:
        parsed = json.loads(post_data)
    except ValueError:
        return {"raw": post_data[:500]}
    if isinstance(parsed, dict):
        return {
            "operationName": parsed.get("operationName"),
            "query": parsed.get("query"),
            "variableKeys": sorted(parsed.get("variables", {})),
        }
    return {"raw": post_data[:500]}


def targets() -> list[dict[str, Any]]:
    with urlopen(f"{DEBUG_HOST}/json/list", timeout=5) as response:  # noqa: S310
        return [t for t in json.load(response) if t.get("type") == "page"]


def write(record: dict[str, Any]) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S")
    name = record["body"].get("operationName") if record.get("body") else None
    path = OUTPUT_DIR / f"{stamp}-{name or 'request'}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


async def watch(target: dict[str, Any]) -> None:
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as socket:
        await socket.send(json.dumps({"id": 1, "method": "Network.enable"}))
        while True:
            message = json.loads(await socket.recv())
            if message.get("method") != "Network.requestWillBeSent":
                continue
            request = message["params"]["request"]
            if INTERESTING not in request["url"]:
                continue
            record = {
                "url": request["url"],
                "method": request["method"],
                "headers": clean_headers(request.get("headers", {})),
                "body": summarize_body(request.get("postData")),
                "recordedFrom": target.get("url"),
            }
            path = write(record)
            operation = (record["body"] or {}).get("operationName") or "?"
            print(f"captured {operation} -> {path.relative_to(Path.cwd())}")


async def main() -> int:
    try:
        pages = targets()
    except OSError as exc:
        print(f"Cannot reach Chrome at {DEBUG_HOST}: {exc}", file=sys.stderr)
        print("Start it with 'make browser' first.", file=sys.stderr)
        return 2

    if not pages:
        print("Chrome is running but has no open page. Open meetup.com first.", file=sys.stderr)
        return 2

    print(f"Watching {len(pages)} tab(s) for '{INTERESTING}' requests. Ctrl-C to stop.")
    await asyncio.gather(*(watch(page) for page in pages))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nstopped")
