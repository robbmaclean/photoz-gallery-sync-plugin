"""Small helpers shared by the version-independent core."""

from __future__ import annotations

import mimetypes
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("image/gif", ".gif")


def normalize_uuid(value: UUID | str) -> str:
    """Canonical lowercase, hyphenated UUID string used everywhere in plugin state and the API."""
    return str(value if isinstance(value, UUID) else UUID(str(value)))


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_iso(value: datetime) -> str:
    """ISO 8601 in UTC. Naive datetimes are assumed to be UTC (photobooth-app stores SQLite CURRENT_TIMESTAMP)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def content_type_for(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def same_path(a: Path | str, b: Path | str | None) -> bool:
    if b is None:
        return False
    pa, pb = Path(a), Path(b)
    if pa == pb:
        return True
    try:
        return pa.resolve() == pb.resolve()
    except OSError:
        return False
