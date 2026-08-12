#
# Makefile for meetup-event-cli
#

PKG = src/meetup_event_cli

.PHONY: all check test lint format typecheck audit

all:
	@echo "Targets: test, check, lint, format, typecheck, audit"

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

check: lint format typecheck test audit
