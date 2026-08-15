"""Check the live Meetup GraphQL schema against what this project expects.

The browser flow described in docs/browser-flow.md replays an undocumented
interface. Introspection happens to be open without authentication, so schema
drift can be detected cheaply and without credentials. Run this when something
breaks, or periodically:

    make schemacheck

Exits non-zero and names the missing pieces if the schema moved. It cannot
detect changes in authentication or required headers, only in the schema.
"""

from __future__ import annotations

import sys

import httpx

ENDPOINT = "https://www.meetup.com/gql2"
TIMEOUT = 30.0

# Recorded in docs/browser-flow.md. Keep both in sync.
EXPECTED_INPUT_FIELDS = {"eventId", "description", "applyToSeries", "venueId", "howToFindUs"}
EXPECTED_ADD_COMMENT_INPUT_FIELDS = {"eventId", "text", "isPrivate"}
EXPECTED_QUERY_FIELDS = {"event"}
EXPECTED_GROUP_FIELDS = {"venues"}
EXPECTED_CONNECTION_FIELDS = {"edges", "totalCount"}

INTROSPECTION = """
query EditEventInputFields {
  editEventInput: __type(name: "EditEventInput") {
    inputFields { name }
  }
}
"""

ADD_COMMENT_INTROSPECTION = """
query AddCommentInputFields {
  addCommentInput: __type(name: "AddCommentInput") {
    inputFields { name }
  }
}
"""

# Meetup's "not asking in good faith" guard triggers on more than one __type
# per document too, not just __Type.fields, hence three separate documents.
GROUP_FIELDS = """
query GroupFields {
  group: __type(name: "Group") {
    fields { name }
  }
}
"""

VENUE_CONNECTION_FIELDS = """
query VenueConnectionFields {
  venueConnection: __type(name: "GroupVenueConnection") {
    fields { name }
  }
}
"""

# Meetup rejects introspection that asks for __Type.fields more than once per
# document ("not asking for introspection in good faith"), so the query and
# mutation field lists have to be fetched separately rather than in one go.
QUERY_FIELDS = """
query QueryFields {
  __schema { queryType { fields { name } } }
}
"""

MUTATION_FIELDS = """
query MutationFields {
  __schema { mutationType { fields { name } } }
}
"""


def fetch(query: str) -> dict:
    response = httpx.post(
        ENDPOINT,
        json={"query": query},
        headers={"Content-Type": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        messages = "; ".join(error.get("message", str(error)) for error in payload["errors"])
        raise RuntimeError(f"Introspection rejected: {messages}")
    return payload["data"]


def main() -> int:
    try:
        data = fetch(INTROSPECTION)
        add_comment_data = fetch(ADD_COMMENT_INTROSPECTION)
        group_data = fetch(GROUP_FIELDS)
        venue_connection_data = fetch(VENUE_CONNECTION_FIELDS)
        query_data = fetch(QUERY_FIELDS)
        mutation_data = fetch(MUTATION_FIELDS)
    except (httpx.HTTPError, RuntimeError) as exc:
        print(f"FAIL  could not introspect {ENDPOINT}: {exc}", file=sys.stderr)
        print(
            "      Introspection may have been closed. See docs/browser-flow.md.", file=sys.stderr
        )
        return 2

    problems: list[str] = []

    edit_input = data.get("editEventInput")
    if edit_input is None:
        problems.append("type EditEventInput is gone")
    else:
        present = {field["name"] for field in edit_input["inputFields"]}
        for missing in sorted(EXPECTED_INPUT_FIELDS - present):
            problems.append(f"EditEventInput.{missing} is gone")

    add_comment_input = add_comment_data.get("addCommentInput")
    if add_comment_input is None:
        problems.append("type AddCommentInput is gone")
    else:
        present = {field["name"] for field in add_comment_input["inputFields"]}
        for missing in sorted(EXPECTED_ADD_COMMENT_INPUT_FIELDS - present):
            problems.append(f"AddCommentInput.{missing} is gone")

    group = group_data.get("group")
    if group is None:
        problems.append("type Group is gone")
    else:
        present = {field["name"] for field in group["fields"]}
        for missing in sorted(EXPECTED_GROUP_FIELDS - present):
            problems.append(f"Group.{missing} is gone")

    venue_connection = venue_connection_data.get("venueConnection")
    if venue_connection is None:
        problems.append("type GroupVenueConnection is gone")
    else:
        present = {field["name"] for field in venue_connection["fields"]}
        for missing in sorted(EXPECTED_CONNECTION_FIELDS - present):
            problems.append(f"GroupVenueConnection.{missing} is gone")

    query_type = (query_data.get("__schema") or {}).get("queryType") or {}
    mutation_type = (mutation_data.get("__schema") or {}).get("mutationType") or {}
    queries = {field["name"] for field in query_type.get("fields", [])}
    mutations = {field["name"] for field in mutation_type.get("fields", [])}

    for missing in sorted(EXPECTED_QUERY_FIELDS - queries):
        problems.append(f"Query.{missing} is gone")
    if "editEvent" not in mutations:
        problems.append("Mutation.editEvent is gone")
    if "addComment" not in mutations:
        problems.append("Mutation.addComment is gone")

    if problems:
        print(
            f"FAIL  the live schema no longer matches expectations ({ENDPOINT}):", file=sys.stderr
        )
        for problem in problems:
            print(f"      - {problem}", file=sys.stderr)
        print("      Update docs/browser-flow.md and this file together.", file=sys.stderr)
        return 1

    print(f"OK    live schema matches expectations ({ENDPOINT})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
