"""Version-independent data types exchanged between the core and the photobooth-app adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Media types whose single item represents a whole capture job (deleting it deletes the job).
COMPOSITE_MEDIA_TYPES = frozenset({"collage", "animation", "multicamera"})


@dataclass(frozen=True)
class MediaRecord:
    """Snapshot of one photobooth-app media item, normalized by an adapter."""

    identifier: str  # canonical UUID string
    job_identifier: str  # canonical UUID string
    revision: int
    media_type: str
    show_in_gallery: bool
    created_at: datetime | None
    processed: Path
    captured_original: Path | None
    sequence: int  # upstream insertion order (rowid); used for deterministic component ordering

    @property
    def is_composite(self) -> bool:
        return self.media_type in COMPOSITE_MEDIA_TYPES
