from datetime import datetime, timezone


def utc(dt: datetime) -> datetime:
    """Return an aware UTC datetime (SQLite hands back naive values)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
