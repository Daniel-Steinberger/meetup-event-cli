"""Tests for the topic replacement, the only logic testable without network access."""

from meetup_event_cli.topic import format_topic_line, get_topic, has_topic_line, set_topic

# The real PyCologne series description, abbreviated.
SERIES_DESCRIPTION = """We have been organizing a python discussion group for years now.

Topic this event: Yours? Bring Topics and Questions.

The meetings are in German. Registration is free."""


def test_replaces_existing_topic_line():
    result = set_topic(SERIES_DESCRIPTION, "Quines")

    assert "Topic this event: Quines" in result
    assert "Yours? Bring Topics and Questions." not in result
    # The rest of the description stays untouched.
    assert result.startswith("We have been organizing")
    assert result.endswith("Registration is free.")


def test_replaces_only_the_first_occurrence():
    doubled = "Topic this event: A\n\nText\n\nTopic this event: B"

    result = set_topic(doubled, "New")

    assert result == "Topic this event: New\n\nText\n\nTopic this event: B"


def test_prepends_when_no_topic_line_exists():
    result = set_topic("Just some text.", "Quines")

    assert result == "Topic this event: Quines\n\nJust some text."


def test_handles_empty_description():
    assert set_topic("", "Quines") == "Topic this event: Quines"
    assert set_topic("   \n\n", "Quines") == "Topic this event: Quines"


def test_matches_case_insensitively_and_ignores_leading_whitespace():
    assert has_topic_line("  topic THIS event: something")
    assert set_topic("  topic THIS event: old", "new") == "Topic this event: new"


def test_does_not_match_mid_sentence():
    text = "We will discuss the Topic this event: later in the text."

    assert not has_topic_line(text)
    assert set_topic(text, "Quines").startswith("Topic this event: Quines\n\n")


def test_get_topic_roundtrip():
    assert get_topic(SERIES_DESCRIPTION) == "Yours? Bring Topics and Questions."
    assert get_topic(set_topic(SERIES_DESCRIPTION, "Quines")) == "Quines"
    assert get_topic("No topic here.") is None


def test_topic_is_trimmed():
    assert format_topic_line("  Quines  ") == "Topic this event: Quines"
