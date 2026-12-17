"""Small shared helpers."""

from __future__ import annotations

from datetime import datetime
from typing import NoReturn

from passplan.earth import UTC


def assert_never(value: object) -> NoReturn:
    """Fail when a union gains a variant that a match statement does not handle."""
    raise RuntimeError(f"unhandled value: {value!r}")


def isoformat_z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value: str) -> datetime:
    """Parse a UTC date or timestamp.

    A date alone is 00:00 UTC. Search windows are half-open: the end instant
    is not included.
    """
    text = value.strip()
    if not text:
        raise ValueError("empty timestamp")
    if len(text) == 10:
        parsed = datetime.strptime(text, "%Y-%m-%d")
        return parsed.replace(tzinfo=UTC)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
