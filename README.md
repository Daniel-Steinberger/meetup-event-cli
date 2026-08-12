# meetup-event-cli

A small CLI for reading and editing the description of existing Meetup events,
built for the PyCologne use case: the program of a meeting lives as Markdown in the
[`pycologne-app`](https://github.com/Daniel-Steinberger/pycologne-app) repository and
therefore on pycologne.de, but it never travels from there to Meetup. Without this tool
the generic series text "Topic this event: Yours? Bring Topics and Questions." stays in
place on Meetup.

## Installation

```bash
uv sync
uv run meetup-event --help
```

Or install it globally:

```bash
uv tool install --editable .
```

## Setting up credentials

The tool uses Meetup's **JWT bearer grant**. The authorization code flow would be the
worse choice for a CLI: according to the
[auth docs](https://www.meetup.com/graphql/authentication/) Meetup's refresh tokens are
*single use only*, every use returns a new one and reusing one invalidates the session.
The JWT grant needs no persistent state. A fresh, short-lived JWT is signed with the
private RSA key whenever a token is needed and exchanged for an access token valid for
one hour. The access token is then cached in `~/.cache/meetup-event-cli/`.

One-time setup:

1. Create an **OAuth client** at <https://www.meetup.com/api/oauth/list/>. The redirect
   URI is a required field but is not used by the JWT grant, so `http://localhost` will
   do.
2. Generate an **RSA signing key** for that client and download the private key.
3. Store the private key safely:
   ```bash
   mkdir -p ~/.config/meetup-event-cli
   mv ~/Downloads/<key>.pem ~/.config/meetup-event-cli/private.pem
   chmod 600 ~/.config/meetup-event-cli/private.pem
   ```
4. Copy `.env.example` to `.env` and fill it in. Alternatively put it in
   `~/.config/meetup-event-cli/.env`, which works regardless of the current directory.

   | Variable | Meaning | JWT |
   |---|---|---|
   | `MEETUP_CLIENT_KEY` | client key of the OAuth client | claim `iss` |
   | `MEETUP_SIGNING_KEY_ID` | id of the signing key | header `kid` |
   | `MEETUP_MEMBER_ID` | your own Meetup member id | claim `sub` |
   | `MEETUP_PRIVATE_KEY_PATH` | path to the private RSA key | (local only) |

   The member id must belong to the **owner of the OAuth client**, which is a hard
   restriction of Meetup's JWT grant.

5. Verify:
   ```bash
   uv run meetup-event check-auth
   ```

## Usage

The event id is the number in the event URL
(`meetup.com/pycologne/events/315381993` gives `315381993`).

```bash
# show an event, including the topic currently set
uv run meetup-event get 315381993

# set only the topic line, keeping the rest of the description
uv run meetup-event set-topic 315381993 "Quines: programs that reproduce themselves"

# see what would happen first
uv run meetup-event set-topic 315381993 "..." --dry-run

# replace the whole description
uv run meetup-event set-description 315381993 --file description.md
uv run meetup-event get 315381993 --description-only | ... | uv run meetup-event set-description 315381993
```

Every writing command shows a coloured diff and asks for confirmation before sending.
`--yes` skips the prompt for scripted use, and `--dry-run` never sends anything.

### Why `set-topic` instead of simply overwriting?

The PyCologne meetings are a Meetup **series**. All occurrences share one description
text in which a single line carries the actual topic. `set-topic` swaps exactly that
line by regex (first match, case-insensitive, only at the start of a line) and leaves
everything else alone. If the line is missing, it is prepended.

## Development

```bash
uv run pytest
uv run ruff format .
uv run ruff check .
```

Formatting and linting are also enforced by a pre-commit hook
(`.githooks/pre-commit`), which runs `ruff format --check` and `ruff check` on staged
Python files and rejects the commit on failure. Enable it once per clone:

```bash
git config core.hooksPath .githooks
```

The topic replacement in `topic.py` is the only piece with real domain logic and is
covered by tests accordingly. `api.py` and `auth.py` are thin wrappers around HTTP calls.

## Conventions

- This repository is written in English throughout, including comments, commit messages
  and documentation.
- No em dashes in prose. Use commas or separate sentences.

## Known limitations

- **Rate limit**: 500 points per 60 seconds. Irrelevant for individual use.
- For an event series, `editEvent` only changes the **single** occurrence, not the series
  template. That is exactly what we want here, so future meetings keep the generic text.
- No creating or deleting events, no image upload. Deliberately out of scope. If you need
  that, [dirien/pulumi-events](https://github.com/dirien/pulumi-events) is an MCP server
  with the full feature set.

## License

MIT
