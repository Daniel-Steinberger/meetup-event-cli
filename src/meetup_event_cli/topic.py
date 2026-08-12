"""Replacing the topic line inside an existing event description.

The PyCologne events are a Meetup series: every occurrence inherits the same
generic description text, in which one line carries the actual topic
("Topic this event: ..."). When adding the program of a single meeting, exactly
that line should be swapped and the rest left untouched, hence a targeted
replacement instead of overwriting the whole description.
"""

from __future__ import annotations

import re

TOPIC_PREFIX = "Topic this event:"

# Tolerates leading whitespace and differences in casing, but only at the start
# of a line. "Topic this event" in the middle of a sentence is not a match.
_TOPIC_LINE = re.compile(rf"^[ \t]*{re.escape(TOPIC_PREFIX)}.*$", re.IGNORECASE | re.MULTILINE)


def format_topic_line(topic: str) -> str:
    return f"{TOPIC_PREFIX} {topic.strip()}"


def has_topic_line(description: str) -> bool:
    return _TOPIC_LINE.search(description) is not None


def set_topic(description: str, topic: str) -> str:
    """Replace the topic line, prepending it if the description has none.

    Only the *first* match is replaced, since multiple topic lines are a data
    error we do not want to silently multiply.
    """
    new_line = format_topic_line(topic)

    if has_topic_line(description):
        return _TOPIC_LINE.sub(lambda _: new_line, description, count=1)

    if not description.strip():
        return new_line
    return f"{new_line}\n\n{description.lstrip()}"


def get_topic(description: str) -> str | None:
    """Return the topic currently set, without the prefix."""
    match = _TOPIC_LINE.search(description)
    if match is None:
        return None
    return match.group(0).strip()[len(TOPIC_PREFIX) :].strip()
