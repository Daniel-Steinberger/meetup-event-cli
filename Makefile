#
# Makefile for meetup-event-cli
#

PKG = src/meetup_event_cli

.PHONY: all check test lint format typecheck audit schemacheck browser record

all:
	@echo "Targets: test, check, lint, format, typecheck, audit, schemacheck, browser, record"

test:
	uv run pytest

lint:
	uv run ruff check .

# Checks only (like the pre-commit hook); to apply: uv run ruff format .
format:
	uv run ruff format --check .

# ty instead of mypy: same ruff toolchain, no stub packages needed.
typecheck:
	uv run ty check $(PKG)

# Security audit of the dependencies; needs network access.
audit:
	uvx pip-audit

# Detects drift in the undocumented browser interface. Needs network access,
# no credentials. Deliberately not part of 'check', which runs in the
# pre-commit hook and must not depend on a third party being reachable.
schemacheck:
	uv run python tools/check_live_schema.py

# Chrome with a debugging port and a throwaway profile, kept separate from the
# everyday profile so that only the Meetup login is exposed to the recorder.
browser:
	google-chrome \
	  --remote-debugging-port=9222 \
	  --user-data-dir=$(HOME)/.cache/meetup-event-cli/chrome-profile \
	  https://www.meetup.com/pycologne/events/

# Capture the GraphQL requests the frontend sends. Secrets are redacted.
record:
	uv run python tools/record_requests.py

check: lint format typecheck test audit
