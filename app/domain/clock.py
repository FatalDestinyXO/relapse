from datetime import datetime, timezone


def utcnow() -> datetime:
    """All timestamps in Relapse are naive UTC (SQLite drops tzinfo, so we are consistent everywhere)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
