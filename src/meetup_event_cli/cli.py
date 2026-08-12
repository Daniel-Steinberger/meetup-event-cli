"""Command line interface."""

from __future__ import annotations

import difflib
import sys
from pathlib import Path

import click

from .api import ApiError, Event, MeetupClient
from .auth import AuthError, get_access_token
from .config import ConfigError, load_config
from .topic import get_topic, set_topic


def _client(force_refresh: bool = False) -> MeetupClient:
    config = load_config()
    return MeetupClient(get_access_token(config, force_refresh=force_refresh))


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

    topic = get_topic(event.description)
    click.echo(f"Topic:  {topic if topic else '(no topic line present)'}")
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
    only the line "Topic this event: ..." changes per meeting.
    """
    client = _client()
    event = client.get_event(event_id)
    _apply(event_id, set_topic(event.description, topic), dry_run=dry_run, yes=yes)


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


@main.command("check-auth")
def check_auth_command() -> None:
    """Verify the credentials by signing a JWT and fetching an access token."""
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
    except (ConfigError, AuthError, ApiError) as exc:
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
