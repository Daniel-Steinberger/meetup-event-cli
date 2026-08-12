"""Access to the Meetup GraphQL API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from .config import GRAPHQL_URL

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
    }
    errors {
      message
      code
      field
    }
  }
}
"""


class ApiError(RuntimeError):
    """Transport, GraphQL or domain-level error from the Meetup API."""


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    description: str
    event_url: str
    date_time: str | None = None
    status: str | None = None
    group_name: str | None = None

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> Event:
        group = data.get("group") or {}
        return cls(
            id=data["id"],
            title=data.get("title", ""),
            description=data.get("description") or "",
            event_url=data.get("eventUrl", ""),
            date_time=data.get("dateTime"),
            status=data.get("status"),
            group_name=group.get("name"),
        )


class MeetupClient:
    def __init__(self, access_token: str, *, timeout: float = 30.0) -> None:
        self._token = access_token
        self._timeout = timeout

    def _execute(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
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

    def get_event(self, event_id: str) -> Event:
        data = self._execute(EVENT_QUERY, {"eventId": event_id})
        event = data.get("event")
        if event is None:
            raise ApiError(f"No event found with id {event_id}.")
        return Event.from_payload(event)

    def set_description(self, event_id: str, description: str) -> Event:
        data = self._execute(
            EDIT_EVENT_MUTATION,
            {"input": {"eventId": event_id, "description": description}},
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
