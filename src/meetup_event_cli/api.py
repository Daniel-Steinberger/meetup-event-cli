"""Access to the Meetup GraphQL API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from .config import BROWSER_GRAPHQL_URL, GRAPHQL_URL

SELF_QUERY = """
query Self {
  self {
    id
    name
  }
}
"""

EVENT_QUERY = """
query Event($eventId: ID!) {
  event(id: $eventId) {
    id
    title
    description
    eventUrl
    dateTime
    status
    group { name urlname }
    venue { id name address city }
    howToFindUs
  }
}
"""

EDIT_EVENT_MUTATION = """
mutation EditEvent($input: EditEventInput!) {
  editEvent(input: $input) {
    event {
      id
      title
      description
      eventUrl
      venue { id name address city }
      howToFindUs
    }
    errors {
      message
      code
      field
    }
  }
}
"""

ADD_COMMENT_MUTATION = """
mutation AddComment($input: AddCommentInput!) {
  addComment(input: $input) {
    errors {
      message
      code
      field
    }
  }
}
"""

# Group.venues is a connection (see docs/browser-flow.md), hence edges/node
# rather than a plain list.
GROUP_VENUES_QUERY = """
query GroupVenues($urlname: String!) {
  groupByUrlname(urlname: $urlname) {
    id
    name
    venues {
      totalCount
      edges { node { id name address city } }
    }
  }
}
"""


class ApiError(RuntimeError):
    """Transport, GraphQL or domain-level error from the Meetup API."""


@dataclass(frozen=True)
class Venue:
    id: str
    name: str
    address: str | None = None
    city: str | None = None

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> Venue:
        return cls(
            id=data["id"],
            name=data.get("name", ""),
            address=data.get("address"),
            city=data.get("city"),
        )

    def __str__(self) -> str:
        place = ", ".join(part for part in (self.address, self.city) if part)
        return f"{self.name} ({place})" if place else self.name


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    description: str
    event_url: str
    date_time: str | None = None
    status: str | None = None
    group_name: str | None = None
    group_urlname: str | None = None
    venue: Venue | None = None
    how_to_find_us: str | None = None

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> Event:
        group = data.get("group") or {}
        venue = data.get("venue")
        return cls(
            id=data["id"],
            title=data.get("title", ""),
            description=data.get("description") or "",
            event_url=data.get("eventUrl", ""),
            date_time=data.get("dateTime"),
            status=data.get("status"),
            group_name=group.get("name"),
            group_urlname=group.get("urlname"),
            venue=Venue.from_payload(venue) if venue else None,
            how_to_find_us=data.get("howToFindUs"),
        )


class MeetupClient:
    """GraphQL client for one of the two ways into the same API.

    Both authenticate a single header and otherwise send identical requests, so
    the difference is confined to the constructors.
    """

    def __init__(self, url: str, auth_headers: dict[str, str], *, timeout: float = 30.0) -> None:
        self._url = url
        self._auth_headers = auth_headers
        self._timeout = timeout

    @classmethod
    def with_bearer_token(cls, access_token: str, **kwargs: Any) -> MeetupClient:
        """The documented path. Needs an OAuth client, which needs Meetup Pro."""
        return cls(GRAPHQL_URL, {"Authorization": f"Bearer {access_token}"}, **kwargs)

    @classmethod
    def with_session_cookie(cls, cookie: str, **kwargs: Any) -> MeetupClient:
        """The browser path. Needs a session cookie from a logged-in browser."""
        return cls(BROWSER_GRAPHQL_URL, {"Cookie": cookie}, **kwargs)

    def _execute(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            self._url,
            json={"query": query, "variables": variables},
            headers={**self._auth_headers, "Content-Type": "application/json"},
            timeout=self._timeout,
        )

        if response.status_code == 401:
            raise ApiError("Unauthorized (HTTP 401), access token expired or invalid.")
        if response.status_code == 429:
            raise ApiError("Rate limit reached (HTTP 429), wait a moment and retry.")
        if response.status_code >= 400:
            raise ApiError(f"HTTP {response.status_code}: {response.text.strip()}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise ApiError(f"Response was not JSON: {response.text.strip()}") from exc

        # GraphQL reports errors with HTTP 200 in the "errors" field.
        if payload.get("errors"):
            messages = "; ".join(error.get("message", str(error)) for error in payload["errors"])
            raise ApiError(f"GraphQL error: {messages}")

        data = payload.get("data")
        if data is None:
            raise ApiError(f"Response without data field: {payload}")
        return data

    def whoami(self) -> dict[str, Any] | None:
        """The logged-in member, or None when the credentials carry no session.

        Reading an event proves nothing: public events are readable without any
        credentials at all. This is the check that actually distinguishes an
        authenticated caller from an anonymous one.
        """
        data = self._execute(SELF_QUERY, {})
        return data.get("self")

    def get_event(self, event_id: str) -> Event:
        data = self._execute(EVENT_QUERY, {"eventId": event_id})
        event = data.get("event")
        if event is None:
            raise ApiError(f"No event found with id {event_id}.")
        return Event.from_payload(event)

    def _edit_event(self, event_id: str, fields: dict[str, Any]) -> Event:
        # applyToSeries is sent explicitly rather than relying on the default:
        # editing one occurrence must never rewrite the series template, which
        # is what keeps the generic text (or venue) on all future meetings.
        data = self._execute(
            EDIT_EVENT_MUTATION,
            {"input": {"eventId": event_id, "applyToSeries": False, **fields}},
        )
        result = data.get("editEvent") or {}

        # editEvent reports domain-level errors not as GraphQL errors but in its
        # own errors field, alongside an empty event.
        if result.get("errors"):
            messages = "; ".join(
                f"{error.get('field') or 'general'}: {error.get('message', error)}"
                for error in result["errors"]
            )
            raise ApiError(f"Could not edit event: {messages}")

        event = result.get("event")
        if event is None:
            raise ApiError(f"Unexpected response to editEvent: {data}")
        return Event.from_payload(event)

    def set_description(self, event_id: str, description: str) -> Event:
        return self._edit_event(event_id, {"description": description})

    def set_venue(self, event_id: str, venue_id: str) -> Event:
        """Move a single occurrence to an already-saved venue of the group.

        Only an existing venue can be targeted this way: `venueId` picks one
        the group has used before (see `list_venues`), it cannot create a new
        one. That matches the PyCologne use case, an occasional exception
        like Cologne Game Lab, not a one-off address nobody will reuse.
        """
        return self._edit_event(event_id, {"venueId": venue_id})

    def set_how_to_find_us(self, event_id: str, text: str) -> Event:
        """Set the venue-finding note, e.g. the DVS AG doorbell instructions.

        This is per-event, not per-venue: moving away from the usual venue
        (see `set_venue`) leaves a stale note behind unless this is updated
        too, since Meetup does not clear or swap it automatically.
        """
        return self._edit_event(event_id, {"howToFindUs": text})

    def add_comment(self, event_id: str, text: str, *, is_private: bool = False) -> None:
        """Post a comment on an event.

        The one write path left for events whose status is PAST: editEvent
        (used by set_description/set_topic/etc.) refuses those outright, see
        README's "Known limitations". Comments have no such restriction, which
        is why the website backlink falls back to a comment there instead.
        """
        data = self._execute(
            ADD_COMMENT_MUTATION,
            {"input": {"eventId": event_id, "text": text, "isPrivate": is_private}},
        )
        result = data.get("addComment") or {}
        if result.get("errors"):
            messages = "; ".join(
                f"{error.get('field') or 'general'}: {error.get('message', error)}"
                for error in result["errors"]
            )
            raise ApiError(f"Could not add comment: {messages}")

    def list_venues(self, group_urlname: str) -> list[Venue]:
        data = self._execute(GROUP_VENUES_QUERY, {"urlname": group_urlname})
        group = data.get("groupByUrlname")
        if group is None:
            raise ApiError(f"No group found with urlname {group_urlname}.")
        edges = (group.get("venues") or {}).get("edges") or []
        return [Venue.from_payload(edge["node"]) for edge in edges]
