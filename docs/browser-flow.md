# Browser flow protocol

Replaying what the Meetup web frontend does, because the public API is closed
to us (see `CLAUDE.md`: creating an OAuth client requires a paid Pro
subscription). The browser reaches the same data with a session cookie and an
organizer role, both of which we have.

This is an undocumented interface. It will change without notice. This file is
the record of what was observed, so that a future breakage can be located and
repaired instead of re-investigated from scratch.

## How to use this file

1. When something breaks, run `make schemacheck` first. It compares the live
   schema against the expectations recorded below and needs no credentials.
2. If the schema is intact, the breakage is in authentication or headers.
   Re-record the request as described under "Re-recording" and diff it against
   the table in "Observed requests".
3. Update this file in the same commit as the fix, including the date.

## Observed facts

Verified 2026-08-12 from this machine, unauthenticated, with `curl`.

| Fact | Observation |
| --- | --- |
| `https://www.meetup.com/gql2` | HTTP 200, accepts queries |
| `https://api.meetup.com/gql-ext` | HTTP 200, accepts queries |
| `https://www.meetup.com/gql` | HTTP 404 |
| `https://api.meetup.com/gql` | HTTP 404 |
| User-Agent | Irrelevant. An empty UA returns 200, same as a Chrome UA. |
| Introspection | Allowed without authentication on `gql2`, but rate-shaped: asking for `__Type.fields` more than once per document is refused with "not asking for introspection in good faith". Split it across requests. |
| Unauthenticated `editEvent` | HTTP 200 with `errors[0].code == "authentication_error"` |

Two conclusions follow. There is no bot filter in front of these endpoints that
a User-Agent would satisfy, so nothing needs to be disguised. And the failure
mode for missing authorization is a normal GraphQL error payload, not an HTTP
status, which is what `api.py` already handles.

## Schema expectations

`EditEventInput` carries these fields, among others:

| Field | Type | Relevance |
| --- | --- | --- |
| `eventId` | `ID!` | required |
| `description` | `String` | the only field we write |
| `applyToSeries` | `Boolean` | see below |

`applyToSeries` is the important discovery. `CLAUDE.md` argues that editing a
single occurrence leaves the series template alone, which was an assumption
about default behaviour. The schema exposes it as an explicit flag, so we can
state the intent rather than rely on a default: send `applyToSeries: false`.

Query fields relevant to us: `event`, `events`, `eventSearch`.

## Observed in the live frontend

Verified 2026-08-12 through the Chrome extension, on
`https://www.meetup.com/pycologne/events/`, logged out.

- The frontend posts to **`https://www.meetup.com/gql2`**, not to
  `api.meetup.com/gql-ext`. Two POSTs on a plain page load.
- `document.cookie` exposes only `MEETUP_BROWSER_ID`,
  `MEETUP_MEMBER_LOCATION`, `COOKIE_ID_PICOX_ID`, `OptanonConsent`,
  `__stripe_mid` and `g_state`. **No session cookie is visible to JavaScript**,
  so the session is carried by an HttpOnly cookie.

The HttpOnly part decides how the CLI can get a session, and rules out the
easy route. Reading it requires either Chrome's cookie store on disk (SQLite,
encrypted with a key from the system keyring) or a manual copy out of DevTools,
where HttpOnly cookies are visible. Plan for the manual copy first: it is
honest about what it is, and it does not silently break when Chrome changes its
encryption.

## Confirmed with an organizer session

Verified 2026-08-12, logged in as the group organizer, by issuing the request
from the page context.

- A `query` against `/gql2` with `credentials: "include"` and nothing but
  `content-type: application/json` returns the event including its
  `description`. **No CSRF header, no Apollo header, no Authorization header.**
  The session cookie alone carries the authorization.
- Saving through the UI produces POSTs to `/gql2`, so the frontend uses the
  same endpoint we would.
- Patching `window.fetch` after page load captures nothing: the app has already
  bound its own reference to `fetch`. Do not bother with an interceptor, issue
  the request directly instead.
- **`editEvent` succeeds with cookie authentication.** Verified 2026-08-12 by
  writing the unchanged description back to event 315381993: HTTP 200, no
  `errors` in the payload, no `editEvent.errors`, the event returned. The
  same request shape `api.py` already builds, authorized by the session cookie
  instead of a bearer token.
- `applyToSeries: false` is accepted by the mutation.

### The description is Markdown, and the keyword is bold

The live description of event 315381993 reads:

    **Topic** this event: Yours? Bring Topics and Questions.

This broke `topic.py`, which matched a plain `Topic this event:` and therefore
prepended a second topic line instead of replacing the existing one. Fixed on
2026-08-12: the pattern now tolerates Markdown emphasis and preserves whatever
the description already uses. The test fixture is the verbatim live text, not a
hand-written approximation, which is how the mismatch survived so long.

## Unknown until a session is recorded

- **Which HttpOnly cookie carries the session.** Read it from DevTools under
  Application, Cookies. Chrome's cookie database on disk is not an option for
  the agent: reading it is blocked by the harness, and rightly so, it is a
  credential store.
- How long a session stays valid, and what the CLI should print when it expires.
  The read path returns public data even when logged out, so a successful query
  is not proof of a valid session. Check authorization against the mutation or
  against a field only an organizer can see.

## Only one cookie authenticates, and it lives an hour

Measured 2026-08-12 with `tools/probe_session_auth.py` over all 23 cookies:

| Cookie | `self` query says |
| --- | --- |
| `__meetup_auth_access_token` | authenticated |
| `MEETUP_SESSION` | anonymous |
| `memberId`, `MEETUP_CSRF`, `__Host-NEXT_MEETUP_CSRF`, the rest | anonymous |
| no cookies at all | anonymous (the control) |

So the long-lived `MEETUP_SESSION`, which looks like the session, carries
nothing. The credential is `__meetup_auth_access_token`, a JWT with a **one
hour** expiry. A cookie file therefore goes stale within the hour, which is the
central operational fact about this whole approach.

The CLI handles it: `session.py` reads the `exp` claim without verifying the
signature, and when the file's token is spent it refreshes from the browser and
rewrites the file. The browser keeps its own copy current for as long as the
login lasts, so in practice this is invisible until the browser login itself
expires. There is also a `__meetup_auth_refresh_token`, unused here: the
endpoint that redeems it is not known.

## Installing a session cookie

Two routes, and the CLI prefers the file over the browser:

    meetup-event import-cookie --from-browser   # read Chrome's cookie store
    wl-paste | meetup-event import-cookie       # DevTools "Copy as cURL"

Both write `~/.config/meetup-event-cli/cookie` with mode 0600 and print back
only the cookie names, never a value. Without a file, the CLI falls back to
reading Chrome directly and says so on stderr.

The file is the primary route on purpose. Reading the browser store depends on
Chrome's on-disk format and on an unlocked system keyring, and both change
without notice; a file does not. `browser_cookie3` carries that fragility for
us instead of hand-rolled AES.

`tools/probe_session_auth.py` then reports which of those cookies actually
carry the session, using `self` queries that change nothing.

## Re-recording

Recording is scripted, so that the next person does not have to remember the
DevTools steps:

1. `make browser` starts Chrome with a debugging port on 9222 and a **separate
   profile** under `~/.cache/meetup-event-cli/chrome-profile`. The everyday
   profile stays out of this, so only the Meetup login is exposed.
2. Log in and open the event edit page.
3. `make record` attaches over the DevTools protocol and watches for requests
   whose URL contains `gql`.
4. Change the description and save. The request lands in `docs/recordings/`.
   Ctrl-C to stop.

Cookie and authorization values are redacted on write; for cookies the names
are kept, since the open question is which cookie carries the session. The
redaction is a fixed list of header names, so a header introduced later would
slip through. `docs/recordings/` is gitignored for that reason. Read a
recording before committing it with `git add -f`.

To see what changed after a breakage, diff the newest recording against the
last committed one.
