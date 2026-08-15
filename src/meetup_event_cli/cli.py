"""Command line interface."""

from __future__ import annotations

import difflib
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import click

from .api import ApiError, Event, MeetupClient, Venue
from .auth import AuthError, get_access_token
from .config import ConfigError, load_config
from .session import (
    AUTH_COOKIE,
    BROWSERS,
    COOKIE_PATH,
    DEFAULT_FIREFOX_LINK,
    SessionError,
    check_permissions,
    cookie_from_browser,
    cookie_names,
    expires_at,
    find_relinkable_firefox_profile,
    relink_firefox_profile,
    resolve_cookie,
    write_cookie,
)
from .topic import get_topic, set_topic
from .website_link import format_website_line, get_website_link, set_website_link


def _client(force_refresh: bool = False) -> MeetupClient:
    """Prefer the session cookie, fall back to the OAuth path.

    The cookie is the only route that currently works, since creating an OAuth
    client requires a paid Meetup Pro subscription. The bearer path is kept
    because it is the documented one and would be preferable if PyCologne ever
    gets a client.
    """
    if COOKIE_PATH.exists() or _browser_available():
        cookie, source = resolve_cookie()
        warning = check_permissions()
        if warning:
            click.secho(f"Warning: {warning}", fg="yellow", err=True)
        if not COOKIE_PATH.exists():
            click.secho(f"Using cookies read from {source}.", fg="yellow", err=True)
        return MeetupClient.with_session_cookie(cookie)

    config = load_config()
    return MeetupClient.with_bearer_token(get_access_token(config, force_refresh=force_refresh))


# Website base for the reciprocal link, see website_link.py.
WEBSITE_EVENTS_URL = "https://www.pycologne.de/events"


def _event_website_url(event: Event) -> str | None:
    """The pycologne.de page matching this event's date, if the date is known."""
    if not event.date_time:
        return None
    date = event.date_time[:10]  # "2026-09-09T19:00:00+02:00" -> "2026-09-09"
    return f"{WEBSITE_EVENTS_URL}/{date}"


def _browser_available() -> bool:
    """Whether falling back to a browser is worth attempting at all."""
    home = Path.home()
    return any(
        (home / candidate).exists()
        for candidate in (".config/google-chrome", ".mozilla/firefox", "snap/firefox")
    )


def _show_diff(before: str, after: str) -> None:
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
    )
    for line in diff:
        if line.startswith("+") and not line.startswith("+++"):
            click.secho(line, fg="green")
        elif line.startswith("-") and not line.startswith("---"):
            click.secho(line, fg="red")
        elif line.startswith("@@"):
            click.secho(line, fg="cyan")
        else:
            click.echo(line)


def _apply(event_id: str, new_description: str, *, dry_run: bool, yes: bool) -> None:
    """Shared path for all writing commands: load, diff, confirm, send."""
    client = _client()
    event = client.get_event(event_id)

    if event.description == new_description:
        click.echo("Description is already up to date, nothing to do.")
        return

    click.echo(f"Event: {event.title} ({event.event_url})\n")
    _show_diff(event.description, new_description)
    click.echo()

    if dry_run:
        click.secho("Dry run, nothing was changed.", fg="yellow")
        return

    if not yes and not click.confirm("Send this change to Meetup?", default=False):
        click.echo("Aborted.")
        raise SystemExit(1)

    updated = client.set_description(event_id, new_description)
    click.secho(f"Description updated: {updated.event_url}", fg="green")


def _apply_venue(event_id: str, venue: Venue, *, dry_run: bool, yes: bool) -> None:
    """Shared path for set-venue: load, show the change, confirm, send.

    Separate from `_apply`: that one diffs description text, this one has
    nothing to diff, just an old and a new venue to name.
    """
    client = _client()
    event = client.get_event(event_id)

    if event.venue is not None and event.venue.id == venue.id:
        click.echo(f"Venue is already {venue}, nothing to do.")
        return

    click.echo(f"Event: {event.title} ({event.event_url})\n")
    current = str(event.venue) if event.venue is not None else "(no venue set)"
    click.secho(f"- {current}", fg="red")
    click.secho(f"+ {venue}", fg="green")
    click.echo()

    if dry_run:
        click.secho("Dry run, nothing was changed.", fg="yellow")
        return

    if not yes and not click.confirm("Send this change to Meetup?", default=False):
        click.echo("Aborted.")
        raise SystemExit(1)

    updated = client.set_venue(event_id, venue.id)
    click.secho(f"Venue updated: {updated.event_url}", fg="green")


def _print_event(event: Event) -> None:
    click.secho(event.title, bold=True)
    click.echo(f"ID:     {event.id}")
    if event.group_name:
        click.echo(f"Group:  {event.group_name}")
    if event.date_time:
        click.echo(f"When:   {event.date_time}")
    if event.status:
        click.echo(f"Status: {event.status}")
    click.echo(f"URL:    {event.event_url}")
    click.echo(f"Venue:  {event.venue if event.venue else '(none set)'}")
    click.echo(f"Find us: {event.how_to_find_us or '(none set)'}")

    topic = get_topic(event.description)
    click.echo(f"Topic:  {topic if topic else '(no topic line present)'}")
    website = get_website_link(event.description)
    click.echo(f"Website: {website if website else '(no website line present)'}")
    click.echo("\n--- description ---")
    click.echo(event.description)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="meetup-event-cli")
def main() -> None:
    """Read and edit the description of existing Meetup events."""


@main.command()
@click.argument("event_id")
@click.option(
    "--description-only",
    is_flag=True,
    help="Print only the raw description, for piping into other tools.",
)
def get(event_id: str, description_only: bool) -> None:
    """Show an event."""
    event = _client().get_event(event_id)
    if description_only:
        click.echo(event.description)
    else:
        _print_event(event)


@main.command("set-topic")
@click.argument("event_id")
@click.argument("topic")
@click.option("--dry-run", is_flag=True, help="Only show the diff, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def set_topic_command(event_id: str, topic: str, dry_run: bool, yes: bool) -> None:
    """Set the topic line of an event, keeping the rest of the description.

    This is the PyCologne use case: the series carries a generic text in which
    only the line "Topic this event: ..." changes per meeting. Also ensures the
    reciprocal "Website: ..." backlink to the matching pycologne.de page while
    at it, so editing an event always keeps both links in sync, not just the
    topic. The website's own [Meetup](...) link is a separate, manual edit in
    pycologne-app, this only covers the Meetup -> website direction.
    """
    client = _client()
    event = client.get_event(event_id)
    description = set_topic(event.description, topic)
    website_url = _event_website_url(event)
    if website_url is not None:
        description = set_website_link(description, website_url)
    _apply(event_id, description, dry_run=dry_run, yes=yes)


def _apply_comment(
    event_id: str,
    event_title: str,
    event_url: str,
    text: str,
    *,
    is_private: bool = False,
    dry_run: bool,
    yes: bool,
) -> None:
    """Shared path for posting a comment: show it, confirm, send.

    Mirrors _apply_venue's shape (nothing to diff, just show what is new),
    for the same reason: comments have no "before" to compare against.
    """
    click.echo(f"Event: {event_title} ({event_url})\n")
    click.secho(f"+ {text}", fg="green")
    click.echo()

    if dry_run:
        click.secho("Dry run, nothing was changed.", fg="yellow")
        return

    if not yes and not click.confirm("Post this comment on Meetup?", default=False):
        click.echo("Aborted.")
        raise SystemExit(1)

    _client().add_comment(event_id, text, is_private=is_private)
    click.secho(f"Comment posted: {event_url}", fg="green")


@main.command("set-website-link")
@click.argument("event_id")
@click.option("--url", help="Override the auto-computed pycologne.de URL.")
@click.option("--dry-run", is_flag=True, help="Only show the change, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def set_website_link_command(event_id: str, url: str | None, dry_run: bool, yes: bool) -> None:
    """Ensure the description links back to the matching pycologne.de page.

    set-topic does this automatically already; use this on its own to add or
    refresh just the backlink, e.g. for events whose topic was set before this
    existed. Past events (status PAST) cannot have their description edited
    at all, see README's "Known limitations", so the link is posted as a
    comment there instead of failing outright.
    """
    client = _client()
    event = client.get_event(event_id)
    website_url = url or _event_website_url(event)
    if website_url is None:
        raise click.UsageError(
            "Could not determine the event date from the API response, pass --url explicitly."
        )

    if event.status == "PAST":
        click.secho(
            "Event has already happened, Meetup refuses to edit its description. "
            "Posting the link as a comment instead.",
            fg="yellow",
        )
        _apply_comment(
            event_id,
            event.title,
            event.event_url,
            format_website_line(website_url),
            dry_run=dry_run,
            yes=yes,
        )
        return

    _apply(event_id, set_website_link(event.description, website_url), dry_run=dry_run, yes=yes)


@main.command("comment")
@click.argument("event_id")
@click.argument("text")
@click.option(
    "--private", "is_private", is_flag=True, help="Post as a private comment, organizers only."
)
@click.option("--dry-run", is_flag=True, help="Only show the comment, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def comment_command(event_id: str, text: str, is_private: bool, dry_run: bool, yes: bool) -> None:
    """Post a comment on an event, public by default.

    The one write path that also works on past events, see set-website-link.
    """
    event = _client().get_event(event_id)
    _apply_comment(
        event_id,
        event.title,
        event.event_url,
        text,
        is_private=is_private,
        dry_run=dry_run,
        yes=yes,
    )


@main.command("set-description")
@click.argument("event_id")
@click.option(
    "--file",
    "-f",
    "file_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="File holding the new description. Omit to read from stdin.",
)
@click.option("--dry-run", is_flag=True, help="Only show the diff, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def set_description_command(
    event_id: str, file_path: Path | None, dry_run: bool, yes: bool
) -> None:
    """Replace the entire description of an event."""
    if file_path is not None:
        new_description = file_path.read_text(encoding="utf-8")
    else:
        if sys.stdin.isatty():
            raise click.UsageError("No input: pass --file or pipe text via stdin.")
        new_description = sys.stdin.read()

    _apply(event_id, new_description.strip("\n"), dry_run=dry_run, yes=yes)


# The only group this tool is used for; see README.
DEFAULT_GROUP_URLNAME = "pycologne"


@main.command("list-venues")
@click.argument("group_urlname", default=DEFAULT_GROUP_URLNAME)
def list_venues_command(group_urlname: str) -> None:
    """List the group's saved venues, with the IDs set-venue needs."""
    venues = _client().list_venues(group_urlname)
    if not venues:
        click.echo(f"No saved venues for {group_urlname}.")
        return
    for venue in venues:
        click.echo(f"{venue.id}\t{venue}")


@main.command("set-venue")
@click.argument("event_id")
@click.argument("venue_id")
@click.option("--dry-run", is_flag=True, help="Only show the change, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def set_venue_command(event_id: str, venue_id: str, dry_run: bool, yes: bool) -> None:
    """Move a single occurrence to one of the group's already-saved venues.

    This is the PyCologne exception case: an occasional meeting elsewhere,
    e.g. Cologne Game Lab instead of the usual DVS AG, without moving the
    whole series. Find VENUE_ID with: meetup-event list-venues
    """
    client = _client()
    event = client.get_event(event_id)
    venues = {v.id: v for v in client.list_venues(event.group_urlname or DEFAULT_GROUP_URLNAME)}
    venue = venues.get(venue_id)
    if venue is None:
        known = ", ".join(sorted(venues)) or "(none)"
        raise click.UsageError(f"No saved venue with id {venue_id}. Known ids: {known}")
    _apply_venue(event_id, venue, dry_run=dry_run, yes=yes)


@main.command("set-how-to-find-us")
@click.argument("event_id")
@click.argument("text")
@click.option("--dry-run", is_flag=True, help="Only show the change, send nothing.")
@click.option("--yes", "-y", is_flag=True, help="Send without asking for confirmation.")
def set_how_to_find_us_command(event_id: str, text: str, dry_run: bool, yes: bool) -> None:
    """Set the venue-finding note, e.g. doorbell instructions.

    This is per event, not per venue, so it does not follow along on its own
    when set-venue moves an occurrence elsewhere: the usual DVS AG doorbell
    note ("Find the digital doorbell...") stays put unless explicitly
    changed, which is wrong at any other venue. Pass "" to clear it.
    """
    client = _client()
    event = client.get_event(event_id)
    current = event.how_to_find_us or ""

    if current == text:
        click.echo("Already set to that text, nothing to do.")
        return

    click.echo(f"Event: {event.title} ({event.event_url})\n")
    click.secho(f"- {current or '(none set)'}", fg="red")
    click.secho(f"+ {text or '(none set)'}", fg="green")
    click.echo()

    if dry_run:
        click.secho("Dry run, nothing was changed.", fg="yellow")
        return

    if not yes and not click.confirm("Send this change to Meetup?", default=False):
        click.echo("Aborted.")
        raise SystemExit(1)

    updated = client.set_how_to_find_us(event_id, text)
    click.secho(f"How-to-find-us updated: {updated.event_url}", fg="green")


@main.command("import-cookie")
@click.option(
    "--from-browser",
    is_flag=True,
    help="Read from a local browser instead of stdin. Needs an unlocked keyring.",
)
@click.option(
    "--browser",
    type=click.Choice(["auto", *BROWSERS]),
    default="auto",
    show_default=True,
    help="Which browser to read. 'auto' picks the one with the freshest token.",
)
def import_cookie_command(from_browser: bool, browser: str) -> None:
    """Store a session cookie, from Chrome or from a pasted 'Copy as cURL'.

    Pasting is the more predictable route: it works regardless of how the
    browser stores its cookies, and it does not touch the system keyring.
    """
    if from_browser:
        cookie, source = cookie_from_browser(browser=browser)
    else:
        if sys.stdin.isatty():
            click.echo("Paste the 'Copy as cURL' output, then press Ctrl-D:", err=True)
        cookie = _extract_cookie(sys.stdin.read())
        source = "stdin"

    path = write_cookie(cookie)
    names = cookie_names(cookie)
    click.secho(f"Stored {len(names)} cookies from {source} in {path} (mode 0600)", fg="green")

    expiry = expires_at(cookie)
    if expiry is None:
        click.secho(
            f"Warning: no {AUTH_COOKIE} found. This cookie will probably not authenticate.",
            fg="yellow",
        )
    else:
        minutes = int((expiry - datetime.now(tz=UTC)).total_seconds() // 60)
        click.echo(f"Token valid for another {minutes} minutes.")

    click.echo("\nNext: meetup-event check-auth")


@main.command("fix-firefox-profile")
def fix_firefox_profile_command() -> None:
    """Symlink a non-standard Firefox profile to where browser-cookie3 expects it.

    Some Firefox builds keep their profile somewhere browser-cookie3 does not
    know to look, e.g. ~/.config/mozilla/firefox instead of ~/.mozilla/firefox.
    This finds such a profile and, with confirmation, creates the symlink that
    makes --from-browser work.
    """
    target = find_relinkable_firefox_profile()
    if target is None:
        click.echo("Nothing to fix: either a standard Firefox profile path already works, ")
        click.echo("or no profile was found in the known alternate locations either.")
        return

    click.echo(f"Found a Firefox profile at {target}.")
    click.echo(f"The usual path {DEFAULT_FIREFOX_LINK} does not exist yet.")
    if not click.confirm(f"Create {DEFAULT_FIREFOX_LINK} -> {target} now?"):
        raise click.Abort()

    link = relink_firefox_profile(target)
    click.secho(f"Linked {link} -> {target}", fg="green")
    click.echo("\nNext: meetup-event check-auth")


def _extract_cookie(text: str) -> str:
    """Pull the cookie header out of a cURL command, or accept a bare header."""
    for pattern in (
        re.compile(r"""-H\s+['"]cookie:\s*(?P<value>[^'"]+)['"]""", re.IGNORECASE),
        re.compile(r"""-b\s+['"](?P<value>[^'"]+)['"]"""),
    ):
        match = pattern.search(text)
        if match:
            return match.group("value").strip()

    candidate = " ".join(text.split()).strip()
    if candidate and "=" in candidate:
        return candidate
    raise SessionError(
        "No cookie found in the input. Expected a curl command containing "
        "-H 'cookie: ...', or the bare cookie header itself."
    )


@main.command("check-auth")
def check_auth_command() -> None:
    """Verify the credentials against the API, without changing anything."""
    if COOKIE_PATH.exists() or _browser_available():
        cookie, source = resolve_cookie()
        click.echo(f"Cookie source: {source}")
        warning = check_permissions()
        if warning:
            click.secho(f"Warning: {warning}", fg="yellow", err=True)

        click.echo(
            f"Cookies sent: {len(cookie_names(cookie))}, of which {AUTH_COOKIE} authenticates"
        )

        expiry = expires_at(cookie)
        if expiry is not None:
            remaining = expiry - datetime.now(tz=UTC)
            minutes = int(remaining.total_seconds() // 60)
            colour = "green" if minutes > 10 else "yellow"
            click.secho(f"Token valid for another {minutes} minutes.", fg=colour)

        member = MeetupClient.with_session_cookie(cookie).whoami()
        if member is None:
            raise SessionError(
                "The cookie carries no session. It has probably expired: log in "
                "again and copy a fresh one."
            )
        click.secho("Authentication succeeded.", fg="green")
        click.echo(f"Logged in as: {member.get('name')} (id {member.get('id')})")
        return

    config = load_config()
    token = get_access_token(config, force_refresh=True)
    click.secho("Authentication succeeded.", fg="green")
    click.echo(f"Client key: {config.client_key}")
    click.echo(f"Member id:  {config.member_id}")
    click.echo(f"Token:      {token[:12]}... ({len(token)} characters)")


def run() -> None:
    """Entry point: turn our exceptions into clean CLI error messages."""
    try:
        main(standalone_mode=False)
    except (ConfigError, AuthError, ApiError, SessionError) as exc:
        click.secho(f"Error: {exc}", fg="red", err=True)
        raise SystemExit(1) from exc
    except click.ClickException as exc:
        exc.show()
        raise SystemExit(exc.exit_code) from exc
    except click.Abort:
        click.echo("Aborted.", err=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    run()
