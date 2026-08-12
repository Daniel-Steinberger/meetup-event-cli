"""Tests for the topic replacement, the only logic testable without network access."""

from meetup_event_cli.topic import format_topic_line, get_topic, has_topic_line, set_topic

# The real description of event 315381993, read from the live API on 2026-08-12.
# Note the Markdown emphasis around the keyword: earlier versions of this test
# used a hand-written variant without it, which is why the mismatch with the
# real data went unnoticed. Keep this verbatim.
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


def test_recognises_the_real_series_description():
    assert has_topic_line(SERIES_DESCRIPTION)
    assert get_topic(SERIES_DESCRIPTION) == "Yours? Bring Topics and Questions."


def test_replaces_existing_topic_line():
    result = set_topic(SERIES_DESCRIPTION, "Quines")

    assert "**Topic** this event: Quines" in result
    assert "Yours? Bring Topics and Questions." not in result
    # The rest of the description stays untouched.
    assert result.startswith("For many years")
    assert result.endswith("specific questions in English.")
    # Exactly one topic line, no accidental second one.
    assert result.count("this event:") == 1


def test_keeps_the_emphasis_the_description_uses():
    assert set_topic("**Topic** this event: old", "new") == "**Topic** this event: new"
    assert set_topic("__Topic__ this event: old", "new") == "__Topic__ this event: new"
    assert set_topic("*Topic* this event: old", "new") == "*Topic* this event: new"
    assert set_topic("Topic this event: old", "new") == "Topic this event: new"


def test_ignores_asymmetric_emphasis():
    # Broken markup is not carried over, the canonical form wins.
    assert set_topic("**Topic this event: old", "new") == "Topic this event: new"


def test_replaces_only_the_first_occurrence():
    doubled = "**Topic** this event: A\n\nText\n\n**Topic** this event: B"

    result = set_topic(doubled, "New")

    assert result == "**Topic** this event: New\n\nText\n\n**Topic** this event: B"


def test_prepends_when_no_topic_line_exists():
    result = set_topic("Just some text.", "Quines")

    assert result == "**Topic** this event: Quines\n\nJust some text."


def test_handles_empty_description():
    assert set_topic("", "Quines") == "**Topic** this event: Quines"
    assert set_topic("   \n\n", "Quines") == "**Topic** this event: Quines"


def test_matches_case_insensitively_and_ignores_leading_whitespace():
    assert has_topic_line("  topic THIS event: something")
    assert set_topic("  topic THIS event: old", "new") == "Topic this event: new"


def test_does_not_match_mid_sentence():
    text = "We will discuss the Topic this event: later in the text."

    assert not has_topic_line(text)
    assert set_topic(text, "Quines").startswith("**Topic** this event: Quines\n\n")


def test_get_topic_roundtrip():
    assert get_topic(set_topic(SERIES_DESCRIPTION, "Quines")) == "Quines"
    assert get_topic("No topic here.") is None


def test_topic_is_trimmed():
    assert format_topic_line("  Quines  ") == "**Topic** this event: Quines"
