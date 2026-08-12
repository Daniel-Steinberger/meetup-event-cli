"""Replacing the topic line inside an existing event description.

The PyCologne events are a Meetup series: every occurrence inherits the same
generic description text, in which one line carries the actual topic
("Topic this event: ..."). When adding the program of a single meeting, exactly
that line should be swapped and the rest left untouched, hence a targeted
replacement instead of overwriting the whole description.

Descriptions are Markdown, and the live series writes the keyword in bold:

    **Topic** this event: Yours? Bring Topics and Questions.

That was verified against the real event on 2026-08-12, see
docs/browser-flow.md. An earlier version of this module matched a plain
"Topic this event:" only, did not recognise the real line, and prepended a
second topic line instead of replacing the existing one. The emphasis markers
are therefore part of the pattern, and the ones already present are preserved
so that a synced topic keeps the formatting the series uses.
"""

from __future__ import annotations

import re

TOPIC_KEYWORD = "Topic"
TOPIC_INFIX = "this event:"
TOPIC_PREFIX = f"{TOPIC_KEYWORD} {TOPIC_INFIX}"

# Markdown emphasis around the keyword, as used by the live series.
DEFAULT_EMPHASIS = "**"

# Tolerates leading whitespace, differences in casing and Markdown emphasis
# around the keyword, but only at the start of a line. "Topic this event" in
# the middle of a sentence is not a match.
_TOPIC_LINE = re.compile(
    r"^[ \t]*(?P<open>\*\*|__|\*|_)?"
    r"Topic"
    r"(?P<close>\*\*|__|\*|_)?"
    r"[ \t]+this[ \t]+event:"
    r"(?P<rest>.*)$",
    re.IGNORECASE | re.MULTILINE,
)


def _emphasis_of(match: re.Match[str]) -> str:
    """The emphasis to reuse, but only when the line is marked up symmetrically."""
    opening, closing = match.group("open"), match.group("close")
    if opening and opening == closing:
        return opening
    return ""


def format_topic_line(topic: str, emphasis: str = DEFAULT_EMPHASIS) -> str:
    return f"{emphasis}{TOPIC_KEYWORD}{emphasis} {TOPIC_INFIX} {topic.strip()}"


def has_topic_line(description: str) -> bool:
    return _TOPIC_LINE.search(description) is not None


def set_topic(description: str, topic: str) -> str:
    """Replace the topic line, prepending it if the description has none.

    Only the *first* match is replaced, since multiple topic lines are a data
    error we do not want to silently multiply.
    """
    match = _TOPIC_LINE.search(description)

    if match is not None:
        replacement = format_topic_line(topic, _emphasis_of(match))
        return description[: match.start()] + replacement + description[match.end() :]

    new_line = format_topic_line(topic)
    if not description.strip():
        return new_line
    return f"{new_line}\n\n{description.lstrip()}"


def get_topic(description: str) -> str | None:
    """Return the topic currently set, without the prefix or any emphasis."""
    match = _TOPIC_LINE.search(description)
    if match is None:
        return None
    return match.group("rest").strip()
