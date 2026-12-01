"""Generate UTC timestamp strings consistent with the stub's seed data."""

from datetime import datetime, timezone


def utc_timestamp() -> str:
    """Capture the current timezone-aware UTC time in the datastore's format.

    Returns:
        An ISO 8601 UTC timestamp with fixed microsecond precision and a Z suffix.
    """
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
