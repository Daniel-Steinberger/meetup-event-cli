"""Tests for the website backlink replacement, mirroring test_topic.py."""

from meetup_event_cli.website_link import (
    format_website_line,
    get_website_link,
    has_website_line,
    set_website_link,
)

SERIES_DESCRIPTION = (
    "For many years we have been organizing a Python discussion group that deals with "
    "all kinds of Python related topics. Occasionally we also have talks, but most "
    "meetings are open discussions. The topics come from those present and there is an "
    "informal atmosphere.\n"
    "\n"
    "**Topic** this event: Yours? Bring Topics and Questions.\n"
    "\n"
    "These meetings are held in German, so you should at least know the basics, "
    "although we can certainly answer specific questions in English."
)

URL = "https://www.pycologne.de/events/2026-09-09"


def test_inserts_right_after_the_topic_line():
    result = set_website_link(SERIES_DESCRIPTION, URL)

    assert f"**Topic** this event: Yours? Bring Topics and Questions.\n**Website**: {URL}" in result
    # Rest of the description stays untouched.
    assert result.startswith("For many years")
    assert result.endswith("specific questions in English.")


def test_replaces_existing_website_line():
    with_link = set_website_link(SERIES_DESCRIPTION, URL)
    other_url = "https://www.pycologne.de/events/2026-10-14"

    result = set_website_link(with_link, other_url)

    assert get_website_link(result) == other_url
    assert URL not in result
    assert result.count("Website") == 1


def test_keeps_the_emphasis_the_description_uses():
    assert set_website_link("**Website** : old", "new").startswith("**Website**")
    assert set_website_link("__Website__: old", "new") == "__Website__: new"
    assert set_website_link("Website: old", "new") == "Website: new"


def test_prepends_when_no_topic_and_no_website_line_exist():
    result = set_website_link("Just some text.", URL)

    assert result == f"**Website**: {URL}\n\nJust some text."


def test_handles_empty_description():
    assert set_website_link("", URL) == f"**Website**: {URL}"


def test_get_website_link_roundtrip():
    assert get_website_link(set_website_link(SERIES_DESCRIPTION, URL)) == URL
    assert get_website_link("No website line here.") is None


def test_has_website_line():
    assert not has_website_line(SERIES_DESCRIPTION)
    assert has_website_line(set_website_link(SERIES_DESCRIPTION, URL))


def test_format_website_line():
    assert format_website_line(f"  {URL}  ") == f"**Website**: {URL}"
