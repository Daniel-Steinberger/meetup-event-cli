# meetup-event-cli

A small CLI for reading and editing the description of existing Meetup events,
built for the PyCologne use case: the program of a meeting lives as Markdown in the
[`pycologne-app`](https://github.com/Daniel-Steinberger/pycologne-app) repository and
therefore on pycologne.de, but it never travels from there to Meetup. Without this tool
the generic series text "**Topic** this event: Yours? Bring Topics and Questions." stays
in place on Meetup.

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

Meetup's documented API needs an OAuth client, and **creating one requires a paid Meetup
Pro subscription**. Being an organizer is not enough, and neither is membership in
someone else's Pro network: PyCologne belongs to the PSF Meetup Pro Network, but the
subscription and the network admin rights belong to the PSF. The API door is therefore
shut for this project.

The browser is not affected by that. Logged in as an organizer you may edit your own
events, and the web frontend does it through a GraphQL endpoint that accepts a session
cookie. This CLI takes the same route. The restriction is on the channel, not on the
event: Meetup sells programmatic access as a product, it does not dispute your right to
change the description.

### Import a session cookie

```bash
# from a local browser, Chrome or Firefox
uv run meetup-event import-cookie --from-browser

# or from a DevTools "Copy as cURL" paste, if the keyring is locked
wl-paste | uv run meetup-event import-cookie
```

The cookie is stored in `~/.config/meetup-event-cli/cookie` with mode 0600. Only cookie
names are ever printed, never values.

Verify:

```bash
uv run meetup-event check-auth
```

### What actually authenticates, and for how long

Of the couple of dozen cookies Meetup sets, exactly one authenticates:
`__meetup_auth_access_token`, a **JWT that expires after one hour**. Everything else,
including the year-long `MEETUP_SESSION`, identifies as anonymous on its own.

The CLI handles the expiry: it reads the token's `exp` claim and, once the stored token
is spent, silently refreshes from the browser and rewrites the file. Your browser keeps
its own copy current for as long as you stay logged in, so this stays invisible until
that login itself ends. When it does, run `import-cookie --from-browser` again.

The cookie authorizes your **whole Meetup account**, not just one group. Treat it like a
password. If it leaks, log out once in the browser: that invalidates it.

### The OAuth path

`auth.py` still implements Meetup's JWT bearer grant, and `MeetupClient.with_bearer_token()`
still speaks to the documented endpoint. Nothing uses it, since no OAuth client exists,
but it is the better route should PyCologne ever get a Pro subscription. Fill in
`.env.example` and the CLI prefers it as soon as no cookie file is present.

## Usage

The event id is the number in the event URL
(`meetup.com/pycologne/events/315381993` gives `315381993`).

```bash
# show an event, including the topic currently set
uv run meetup-event get 315381993

# set only the topic line, keeping the rest of the description
# also adds/refreshes the "Website: ..." backlink to the matching pycologne.de
# page, so both directions of the link stay in sync in one step
uv run meetup-event set-topic 315381993 "Quines: programs that reproduce themselves"

# see what would happen first
uv run meetup-event set-topic 315381993 "..." --dry-run

# add or refresh only the website backlink, without touching the topic
uv run meetup-event set-website-link 315381993

# replace the whole description
uv run meetup-event set-description 315381993 --file description.md
uv run meetup-event get 315381993 --description-only | ... | uv run meetup-event set-description 315381993
```

Every writing command shows a coloured diff and asks for confirmation before sending.
`--yes` skips the prompt for scripted use, and `--dry-run` never sends anything.

### Why `set-topic` instead of simply overwriting?

The PyCologne meetings are a Meetup **series**. All occurrences share one description
text in which a single line carries the actual topic. `set-topic` swaps exactly that
line and leaves everything else alone. If the line is missing, it is prepended.

The line is Markdown and the keyword is bold, so the match tolerates emphasis and keeps
whichever style the description already uses. Matching is case-insensitive and anchored
to the start of a line, so "Topic this event" mid-sentence is not touched.

Edits are sent with `applyToSeries: false`, which keeps the series template generic for
all future meetings.

### The website backlink

pycologne-app already links forward from each event page to Meetup (its "[Meetup](...)"
line). `website_link.py` closes the loop the other way with a "Website: ..." line in the
Meetup description, pointing at the matching `pycologne.de/events/YYYY-MM-DD` page. The
URL is derived from the event's own date, no separate input needed.

`set-topic` maintains this automatically, so the two links stay in sync whenever a
meeting is edited through this tool, not just when someone remembers to run a second
command. Use `set-website-link` directly only when the topic itself does not need
touching.

## Development

```bash
make check        # lint, format, typecheck, test, audit
make schemacheck  # compare the live GraphQL schema against our expectations
```

`make check` also runs in the pre-commit hook (`.githooks/pre-commit`), which rejects a
commit on failure. Enable it once per clone:

```bash
git config core.hooksPath .githooks
```

`make schemacheck` is deliberately not part of `make check`: the hook must not depend on
a third party being reachable. Since the browser flow replays an undocumented interface,
`docs/browser-flow.md` records what was measured and when, and `tools/` holds the scripts
that keep it honest.

The topic replacement in `topic.py` is the only piece with real domain logic and is
covered by tests accordingly. `api.py`, `auth.py` and `session.py` are thin wrappers
around HTTP and credential handling.

## Conventions

- This repository is written in English throughout, including comments, commit messages
  and documentation.
- No em dashes in prose. Use commas or separate sentences.

## Known limitations

- **Past events cannot be edited.** Once an event's `Status` (shown by `get`) is `PAST`,
  every writing command fails with `Could not edit event: event: The id provided does
  not correspond to an event that can be edited`. Confirmed 2026-08-16 against four
  occurred PyCologne events, an upcoming one on the same day worked fine. This is a
  Meetup-side restriction, not an auth or tool problem, so retroactively backfilling the
  website backlink (or the topic) on old events is not possible through this CLI.
- The browser flow depends on an interface Meetup does not document and may change at
  any time. `make schemacheck` detects schema drift; authentication changes surface as a
  failing `check-auth`.
- Reading a browser's cookie store depends on its on-disk format and an unlocked system
  keyring. The paste route works when that fails.
- **Rate limit**: 500 points per 60 seconds. Irrelevant for individual use.
- No creating or deleting events, no image upload. Deliberately out of scope. If you need
  that, [dirien/pulumi-events](https://github.com/dirien/pulumi-events) is an MCP server
  with the full feature set, though it needs the same Pro subscription.

## License

MIT
