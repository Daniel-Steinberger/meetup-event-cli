"""Keeping the backlink to the corresponding pycologne.de event page in sync.

The website links forward to Meetup already (the "[Meetup](...)" line each
event page carries, see pycologne-app). This module closes the loop the other
way: a "**Website:**" line inside the Meetup description, pointing back at
the matching pycologne.de/events/YYYY-MM-DD page. Mirrors topic.py's
targeted-replacement approach for the same reason, only one line should
change, the rest of the series description stays untouched.
"""

from __future__ import annotations

import re

from .topic import _TOPIC_LINE

WEBSITE_KEYWORD = "Website"

# Markdown emphasis around the keyword, as used for the topic line.
DEFAULT_EMPHASIS = "**"

# Mirrors topic.py's _TOPIC_LINE: tolerates leading whitespace, casing and
# emphasis differences, but only at the start of a line.
_WEBSITE_LINE = re.compile(
    r"^[ \t]*(?P<open>\*\*|__|\*|_)?"
    r"Website"
    r"(?P<close>\*\*|__|\*|_)?"
    r":[ \t]+"
    r"(?P<rest>\S+)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _emphasis_of(match: re.Match[str]) -> str:
    """The emphasis to reuse, but only when the line is marked up symmetrically."""
    opening, closing = match.group("open"), match.group("close")
    if opening and opening == closing:
        return opening
    return ""


def format_website_line(url: str, emphasis: str = DEFAULT_EMPHASIS) -> str:
    return f"{emphasis}{WEBSITE_KEYWORD}{emphasis}: {url.strip()}"


def has_website_line(description: str) -> bool:
    return _WEBSITE_LINE.search(description) is not None


def get_website_link(description: str) -> str | None:
    """Return the website URL currently set, without the prefix or emphasis."""
    match = _WEBSITE_LINE.search(description)
    if match is None:
        return None
    return match.group("rest").strip()


def set_website_link(description: str, url: str) -> str:
    """Replace the website line, inserting one if the description has none.

    A fresh line is placed right after the topic line when one exists, since
    the two belong together (what happens plus where to read more about it).
    Without a topic line, it is prepended like topic.py does for its own line.
    Only the *first* match is replaced, for the same reason topic.py gives:
    multiple website lines would be a data error, not something to multiply.
    """
    match = _WEBSITE_LINE.search(description)

    if match is not None:
        replacement = format_website_line(url, _emphasis_of(match))
        return description[: match.start()] + replacement + description[match.end() :]

    new_line = format_website_line(url)

    topic_match = _TOPIC_LINE.search(description)
    if topic_match is not None:
        return description[: topic_match.end()] + "\n" + new_line + description[topic_match.end() :]

    if not description.strip():
        return new_line
    return f"{new_line}\n\n{description.lstrip()}"
