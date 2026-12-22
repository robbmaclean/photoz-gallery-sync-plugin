"""Immutable snapshots of media files owned by the plugin.

Protocol (crash safe):
1. write ``<name>.partial`` (copy or hard link) and fsync, computing SHA-256
2. record the upload task in the store pointing to ``<name>``
3. rename ``<name>.partial`` -> ``<name>``

A ``.partial`` file without a store row is always disposable. A ``.partial`` file whose final name is
referenced by the store is a completed snapshot interrupted before step 3 and is finished on startup.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

PARTIAL_SUFFIX = ".partial"
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class PendingSnapshot:
    partial_path: Path
    final_path: Path
    sha256: str
    byte_size: int


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_file(path: Path) -> None:
    with open(path, "r+b") as fh:
        os.fsync(fh.fileno())


def _fsync_dir(path: Path) -> None:
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class SnapshotDir:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def prepare(self, source: Path, *, link: bool) -> PendingSnapshot:
        """Preserve ``source`` as a pending snapshot. Hard links are used for files never rewritten in place."""
        final = self.root / f"{uuid.uuid4().hex}{source.suffix.lower()}"
        partial = final.with_name(final.name + PARTIAL_SUFFIX)
        linked = False
        if link:
            try:
                os.link(source, partial)
                linked = True
            except OSError:
                linked = False
        if not linked:
            shutil.copyfile(source, partial)
        # content (also of a fresh hard-linked original) and directory entry must be durable before the store references it
        _fsync_file(partial)
        _fsync_dir(self.root)
        return PendingSnapshot(partial, final, sha256_file(partial), partial.stat().st_size)

    def commit(self, pending: PendingSnapshot) -> None:
        os.replace(pending.partial_path, pending.final_path)
        _fsync_dir(self.root)

    @staticmethod
    def discard(pending: PendingSnapshot) -> None:
        pending.partial_path.unlink(missing_ok=True)

    @staticmethod
    def remove(path: Path | str | None) -> None:
        if path:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass  # e.g. open for upload on Windows; reported later as an unreferenced snapshot

    def recover(self, referenced: set[str]) -> tuple[int, int]:
        """Finish interrupted commits and remove unreferenced partial files. Returns (finished, removed)."""
        finished = removed = 0
        for partial in self.root.glob(f"*{PARTIAL_SUFFIX}"):
            final = partial.with_name(partial.name[: -len(PARTIAL_SUFFIX)])
            if str(final) in referenced and not final.exists():
                os.replace(partial, final)
                finished += 1
            else:
                partial.unlink(missing_ok=True)
                removed += 1
        if finished:
            _fsync_dir(self.root)
        return finished, removed

    def unreferenced(self, referenced: set[str]) -> list[Path]:
        return [p for p in self.root.iterdir() if p.is_file() and not p.name.endswith(PARTIAL_SUFFIX) and str(p) not in referenced]
