"""Durable plugin state in a plugin-owned SQLite database (separate from photobooth-app's database)."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .models import MediaRecord
from .util import to_iso, utc_now

# State schema versioning (see docs/decisions.md D17):
# - SCHEMA_VERSION: version this release writes. Bump it and add MIGRATIONS[n] for every schema change.
# - MIN_READER_VERSION: oldest schema version whose code can still safely use a database at SCHEMA_VERSION.
#   Keep it unchanged for additive changes (new tables/nullable columns) so rollbacks keep working;
#   raise it only for incompatible changes. Older releases then refuse to open the state instead of corrupting it.
SCHEMA_VERSION = 1
MIN_READER_VERSION = 1
MIGRATIONS: dict[int, list[str]] = {}


class StateVersionError(RuntimeError):
    """The state database was written by a newer, incompatible plugin release."""


# file statuses
PENDING = "pending"
ARCHIVED = "archived"
CONFLICT = "conflict"
REJECTED = "rejected"
CANCELLED = "cancelled"
LOST = "lost"
BLOCKING_FILE_STATUSES = (PENDING, CONFLICT, REJECTED, LOST)

# deletion origins
ORIGIN_KIOSK = "kiosk"
ORIGIN_GALLERY = "gallery"
ORIGIN_RETENTION = "retention"
TOMBSTONE_ORIGINS = (ORIGIN_KIOSK, ORIGIN_GALLERY)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS media (
    identifier TEXT PRIMARY KEY,
    job_identifier TEXT NOT NULL,
    media_type TEXT NOT NULL,
    show_in_gallery INTEGER NOT NULL,
    sequence INTEGER,
    component_index INTEGER,
    captured_at TEXT,
    capture_time_trusted INTEGER NOT NULL DEFAULT 0,
    capture_time_source TEXT,
    boot_id TEXT,
    seen_monotonic REAL,
    processed_path TEXT NOT NULL,
    original_path TEXT,
    latest_revision INTEGER,
    local_state TEXT NOT NULL DEFAULT 'present',
    event_id TEXT,
    first_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS media_job ON media(job_identifier);
CREATE INDEX IF NOT EXISTS media_processed ON media(processed_path);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identifier TEXT NOT NULL,
    file_role TEXT NOT NULL,
    revision INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    snapshot_path TEXT,
    priority INTEGER NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    archived_at TEXT,
    archived_clock_trusted INTEGER,
    archive_seq INTEGER,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS files_processed_revision ON files(identifier, revision) WHERE file_role = 'processed';
CREATE UNIQUE INDEX IF NOT EXISTS files_original_content ON files(identifier, sha256) WHERE file_role = 'original';
CREATE INDEX IF NOT EXISTS files_status ON files(status, priority, id);

CREATE TABLE IF NOT EXISTS share_tokens (
    identifier TEXT PRIMARY KEY,
    token TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_clock_trusted INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'unregistered',
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS deletions (
    operation_id TEXT PRIMARY KEY,
    origin TEXT NOT NULL,
    scope TEXT NOT NULL,
    target_identifier TEXT NOT NULL,
    local_status TEXT NOT NULL,
    remote_status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deletions_target ON deletions(target_identifier);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    name TEXT,
    slug TEXT,
    settings_json TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revision_gaps (
    identifier TEXT NOT NULL,
    revision INTEGER NOT NULL,
    reason TEXT NOT NULL,
    detected_at TEXT NOT NULL,
    PRIMARY KEY (identifier, revision)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._migrate()
        except BaseException:
            self._conn.close()
            raise
        if os.name == "posix":
            for p in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
                if p.exists():
                    os.chmod(p, 0o600)

    def _migrate(self) -> None:
        has_meta = self._conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone()
        stored = int(self.get_meta("schema_version") or 0) if has_meta else 0
        min_reader = int(self.get_meta("min_reader_version") or 1) if has_meta else 1
        if min_reader > SCHEMA_VERSION:
            # written by a newer plugin release with an incompatible change: never touch it
            raise StateVersionError(
                f"plugin state {self.path} uses schema {stored} which needs plugin schema >= {min_reader} (this release: {SCHEMA_VERSION}); "
                "install a newer photoz-gallery-sync-plugin release. Nothing was changed."
            )
        if stored >= SCHEMA_VERSION:
            return  # current, or newer but declared readable by this release (additive changes only)
        if stored:
            backup = self.path.with_name(f"{self.path.name}.schema{stored}.bak")
            dest = sqlite3.connect(backup)
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
        with self.transaction() as c:
            if stored == 0:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        c.execute(statement)
            for version in range(max(stored, 1) + 1, SCHEMA_VERSION + 1):
                for statement in MIGRATIONS[version]:
                    c.execute(statement)
            self.set_meta("schema_version", str(SCHEMA_VERSION), c)
            self.set_meta("min_reader_version", str(MIN_READER_VERSION), c)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def _query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def _one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        rows = self._query(sql, params)
        return rows[0] if rows else None

    # ---------------------------------------------------------------- meta
    def get_meta(self, key: str) -> str | None:
        row = self._one("SELECT value FROM meta WHERE key = ?", (key,))
        return row["value"] if row else None

    def set_meta(self, key: str, value: str | None, conn: sqlite3.Connection | None = None) -> None:
        sql = "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
        if conn is not None:
            conn.execute(sql, (key, value))
        else:
            with self.transaction() as c:
                c.execute(sql, (key, value))

    def _next_counter(self, conn: sqlite3.Connection, key: str) -> int:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        value = int(row["value"]) + 1 if row and row["value"] else 1
        self.set_meta(key, str(value), conn)
        return value

    # ---------------------------------------------------------------- media
    def upsert_media(
        self,
        record: MediaRecord,
        *,
        component_index: int | None,
        capture_time_source: str,
        boot_id: str,
        seen_monotonic: float,
    ) -> None:
        captured_at = to_iso(record.created_at) if record.created_at else None
        with self.transaction() as c:
            c.execute(
                """
                INSERT INTO media(identifier, job_identifier, media_type, show_in_gallery, sequence, component_index, captured_at,
                                  capture_time_trusted, capture_time_source, boot_id, seen_monotonic, processed_path, original_path,
                                  first_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(identifier) DO UPDATE SET
                    show_in_gallery = excluded.show_in_gallery,
                    processed_path = excluded.processed_path,
                    original_path = COALESCE(excluded.original_path, media.original_path),
                    local_state = 'present'
                """,
                (
                    record.identifier,
                    record.job_identifier,
                    record.media_type,
                    int(record.show_in_gallery),
                    record.sequence,
                    component_index,
                    captured_at,
                    int(capture_time_source == "device_clock_synchronized"),
                    capture_time_source,
                    boot_id,
                    seen_monotonic,
                    str(record.processed),
                    str(record.captured_original) if record.captured_original else None,
                    to_iso(utc_now()),
                ),
            )

    def get_media(self, identifier: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM media WHERE identifier = ?", (identifier,))

    def media_by_processed_path(self, path: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM media WHERE processed_path = ? ORDER BY rowid DESC", (path,))

    def media_in_job(self, job_identifier: str) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM media WHERE job_identifier = ? ORDER BY sequence", (job_identifier,))

    def present_media(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM media WHERE local_state = 'present' ORDER BY sequence")

    def non_present_media_with_originals(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM media WHERE original_path IS NOT NULL AND local_state != 'present'")

    def set_media_state(self, identifier: str, state: str) -> None:
        with self.transaction() as c:
            c.execute("UPDATE media SET local_state = ? WHERE identifier = ?", (state, identifier))

    def mark_media_missing(self, identifiers: Iterable[str]) -> None:
        with self.transaction() as c:
            c.executemany("UPDATE media SET local_state = 'missing' WHERE identifier = ? AND local_state = 'present'", [(i,) for i in identifiers])

    def correct_capture_time(self, identifier: str, captured_at: str) -> None:
        with self.transaction() as c:
            c.execute(
                "UPDATE media SET captured_at = ?, capture_time_trusted = 1, capture_time_source = 'corrected_after_sync' WHERE identifier = ?",
                (captured_at, identifier),
            )

    def set_latest_revision(self, conn: sqlite3.Connection, identifier: str, revision: int) -> None:
        conn.execute(
            "UPDATE media SET latest_revision = ? WHERE identifier = ? AND (latest_revision IS NULL OR latest_revision < ?)",
            (revision, identifier, revision),
        )

    # ---------------------------------------------------------------- files / upload queue
    def has_processed_revision(self, identifier: str, revision: int) -> bool:
        return self._one("SELECT 1 FROM files WHERE identifier = ? AND file_role = 'processed' AND revision = ?", (identifier, revision)) is not None

    def has_original(self, identifier: str, sha256: str | None = None) -> bool:
        if sha256 is None:
            return self._one("SELECT 1 FROM files WHERE identifier = ? AND file_role = 'original'", (identifier,)) is not None
        return self._one("SELECT 1 FROM files WHERE identifier = ? AND file_role = 'original' AND sha256 = ?", (identifier, sha256)) is not None

    def latest_processed_revision(self, identifier: str) -> int | None:
        row = self._one("SELECT latest_revision FROM media WHERE identifier = ?", (identifier,))
        return row["latest_revision"] if row else None

    def add_file(
        self,
        *,
        identifier: str,
        file_role: str,
        revision: int,
        sha256: str,
        byte_size: int,
        filename: str,
        content_type: str,
        snapshot_path: str,
        priority: int,
        gaps: Iterable[int] = (),
    ) -> int:
        with self.transaction() as c:
            cur = c.execute(
                """INSERT INTO files(identifier, file_role, revision, sha256, byte_size, filename, content_type, snapshot_path, priority,
                                     status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (identifier, file_role, revision, sha256, byte_size, filename, content_type, snapshot_path, priority, to_iso(utc_now())),
            )
            if file_role == "processed":
                self.set_latest_revision(c, identifier, revision)
                # the file reappeared (e.g. restored from a backup): the revision is no longer lost
                c.execute(
                    "DELETE FROM revision_gaps WHERE identifier = ? AND revision = ? AND reason = 'file_missing'",
                    (identifier, revision),
                )
            for gap in gaps:
                self._record_gap(c, identifier, gap, "not_observed")
            return int(cur.lastrowid or 0)

    def pending_files(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM files WHERE status = 'pending' ORDER BY priority, id")

    def get_file(self, file_id: int) -> sqlite3.Row | None:
        return self._one("SELECT * FROM files WHERE id = ?", (file_id,))

    def files_for(self, identifier: str) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM files WHERE identifier = ? ORDER BY id", (identifier,))

    def referenced_snapshot_paths(self) -> set[str]:
        return {r["snapshot_path"] for r in self._query("SELECT snapshot_path FROM files WHERE snapshot_path IS NOT NULL")}

    def file_failed(self, file_id: int, error: str, status: str = PENDING) -> None:
        # only pending rows change: a concurrent cancellation (deletion) must win
        with self.transaction() as c:
            c.execute(
                "UPDATE files SET attempts = attempts + 1, last_error = ?, status = ? WHERE id = ? AND status = 'pending'",
                (error[:500], status, file_id),
            )

    def mark_archived(self, file_id: int, *, archived_at: str, clock_trusted: bool) -> None:
        with self.transaction() as c:
            seq = self._next_counter(c, "archive_seq")
            c.execute(
                """UPDATE files SET status = 'archived', last_error = NULL, archived_at = ?, archived_clock_trusted = ?, archive_seq = ?,
                   snapshot_path = NULL WHERE id = ?""",
                (archived_at, int(clock_trusted), seq, file_id),
            )

    def cancel_files(self, identifiers: Iterable[str]) -> list[str]:
        """Cancel not-yet-archived uploads. Returns snapshot paths that may now be removed."""
        removed: list[str] = []
        with self.transaction() as c:
            for identifier in identifiers:
                rows = c.execute(
                    "SELECT id, snapshot_path FROM files WHERE identifier = ? AND status IN ('pending', 'conflict', 'rejected', 'lost')",
                    (identifier,),
                ).fetchall()
                for row in rows:
                    if row["snapshot_path"]:
                        removed.append(row["snapshot_path"])
                    c.execute("UPDATE files SET status = 'cancelled', snapshot_path = NULL WHERE id = ?", (row["id"],))
        return removed

    def requeue_rejected(self) -> int:
        with self.transaction() as c:
            return c.execute("UPDATE files SET status = 'pending' WHERE status = 'rejected'").rowcount

    def media_has_archived_file(self, identifier: str) -> bool:
        return self._one("SELECT 1 FROM files WHERE identifier = ? AND status = 'archived'", (identifier,)) is not None

    def set_media_event(self, identifier: str, event: dict[str, Any]) -> None:
        event_id = str(event.get("id") or "")
        if not event_id:
            return
        with self.transaction() as c:
            c.execute("UPDATE media SET event_id = ? WHERE identifier = ?", (event_id, identifier))
            c.execute(
                """INSERT INTO events(event_id, name, slug, settings_json, updated_at) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(event_id) DO UPDATE SET name = excluded.name, slug = excluded.slug, settings_json = excluded.settings_json,
                   updated_at = excluded.updated_at""",
                (event_id, event.get("name"), event.get("slug"), json.dumps(event.get("settings") or {}), to_iso(utc_now())),
            )

    def get_event(self, event_id: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM events WHERE event_id = ?", (event_id,))

    # ---------------------------------------------------------------- revision gaps
    def _record_gap(self, conn: sqlite3.Connection, identifier: str, revision: int, reason: str) -> bool:
        cur = conn.execute(
            "INSERT OR IGNORE INTO revision_gaps(identifier, revision, reason, detected_at) VALUES (?, ?, ?, ?)",
            (identifier, revision, reason, to_iso(utc_now())),
        )
        return cur.rowcount > 0

    def record_gap(self, identifier: str, revision: int, reason: str) -> bool:
        """Returns True if the gap was newly recorded."""
        with self.transaction() as c:
            return self._record_gap(c, identifier, revision, reason)

    def gaps(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM revision_gaps ORDER BY detected_at")

    # ---------------------------------------------------------------- share tokens
    def get_or_create_token(self, identifier: str, factory, hasher, *, created_at: str, clock_trusted: bool) -> sqlite3.Row:
        with self.transaction() as c:
            row = c.execute("SELECT * FROM share_tokens WHERE identifier = ?", (identifier,)).fetchone()
            if row:
                return row
            token = factory()
            c.execute(
                "INSERT INTO share_tokens(identifier, token, token_hash, created_at, created_clock_trusted) VALUES (?, ?, ?, ?, ?)",
                (identifier, token, hasher(token), created_at, int(clock_trusted)),
            )
            return c.execute("SELECT * FROM share_tokens WHERE identifier = ?", (identifier,)).fetchone()

    def get_token(self, identifier: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM share_tokens WHERE identifier = ?", (identifier,))

    def set_token_status(self, identifier: str, status: str, error: str | None = None) -> None:
        with self.transaction() as c:
            # revoked/rejected are terminal: never resurrect a token the gallery refused
            c.execute(
                "UPDATE share_tokens SET status = ?, last_error = ? WHERE identifier = ? AND status NOT IN ('revoked', 'rejected')",
                (status, error, identifier),
            )

    def tokens_awaiting_registration(self) -> list[sqlite3.Row]:
        """Unregistered tokens whose item is archived and has no queued upload left that would carry the hash."""
        return self._query(
            """SELECT t.* FROM share_tokens t WHERE t.status = 'unregistered'
               AND EXISTS (SELECT 1 FROM files f WHERE f.identifier = t.identifier AND f.status = 'archived')
               AND NOT EXISTS (SELECT 1 FROM files f WHERE f.identifier = t.identifier AND f.status = 'pending')"""
        )

    # ---------------------------------------------------------------- deletions / tombstones
    def add_deletion(self, *, operation_id: str, origin: str, scope: str, target: str, remote_status: str, local_status: str = "pending") -> bool:
        with self.transaction() as c:
            cur = c.execute(
                """INSERT OR IGNORE INTO deletions(operation_id, origin, scope, target_identifier, local_status, remote_status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (operation_id, origin, scope, target, local_status, remote_status, to_iso(utc_now())),
            )
            return cur.rowcount == 1

    def apply_remote_deletions(self, records: list[dict[str, str]], next_cursor: str | None) -> list[dict[str, str]]:
        """Persist gallery deletions and the new cursor atomically. Returns newly recorded deletions."""
        new: list[dict[str, str]] = []
        with self.transaction() as c:
            for rec in records:
                cur = c.execute(
                    """INSERT OR IGNORE INTO deletions(operation_id, origin, scope, target_identifier, local_status, remote_status, created_at)
                       VALUES (?, 'gallery', ?, ?, 'pending', 'not_applicable', ?)""",
                    (rec["operation_id"], rec["scope"], rec["target_identifier"], to_iso(utc_now())),
                )
                if cur.rowcount == 1:
                    new.append(rec)
            if next_cursor is not None:
                self.set_meta("deletion_cursor", next_cursor, c)
        return new

    def get_deletion(self, operation_id: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM deletions WHERE operation_id = ?", (operation_id,))

    def deletions_pending_local(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM deletions WHERE local_status = 'pending' ORDER BY created_at")

    def deletions_pending_remote(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM deletions WHERE remote_status = 'pending' ORDER BY created_at")

    def set_deletion_status(self, operation_id: str, *, local: str | None = None, remote: str | None = None, error: str | None = None) -> None:
        with self.transaction() as c:
            if local:
                c.execute("UPDATE deletions SET local_status = ? WHERE operation_id = ?", (local, operation_id))
            if remote:
                c.execute("UPDATE deletions SET remote_status = ? WHERE operation_id = ?", (remote, operation_id))
            if error is not None:
                c.execute("UPDATE deletions SET attempts = attempts + 1, last_error = ? WHERE operation_id = ?", (error[:500], operation_id))

    def _covering(self, identifier: str, job_identifier: str | None, origins: tuple[str, ...] | None, local_pending: bool) -> list[sqlite3.Row]:
        sql = "SELECT * FROM deletions WHERE ((scope = 'media' AND target_identifier = ?) OR (scope = 'job' AND target_identifier = ?))"
        params: list[Any] = [identifier, job_identifier or ""]
        if origins:
            sql += f" AND origin IN ({','.join('?' * len(origins))})"
            params.extend(origins)
        if local_pending:
            sql += " AND local_status = 'pending'"
        return self._query(sql, params)

    def is_tombstoned(self, identifier: str, job_identifier: str | None) -> bool:
        return bool(self._covering(identifier, job_identifier, TOMBSTONE_ORIGINS, False))

    def tombstones_covering(self, identifier: str, job_identifier: str | None) -> list[sqlite3.Row]:
        return self._covering(identifier, job_identifier, TOMBSTONE_ORIGINS, False)

    def identifiers_in_scope(self, scope: str, target: str) -> list[str]:
        if scope == "job":
            return [r["identifier"] for r in self.media_in_job(target)]
        return [target]

    # ---------------------------------------------------------------- stats
    def counts(self) -> dict[str, int]:
        out = {f"files_{r['status']}": r["n"] for r in self._query("SELECT status, COUNT(*) AS n FROM files GROUP BY status")}
        out["deletions_pending_remote"] = len(self.deletions_pending_remote())
        out["deletions_pending_local"] = len(self.deletions_pending_local())
        out["revision_gaps"] = int(self._one("SELECT COUNT(*) AS n FROM revision_gaps")["n"])  # type: ignore[index]
        out["tokens_unregistered"] = int(self._one("SELECT COUNT(*) AS n FROM share_tokens WHERE status = 'unregistered'")["n"])  # type: ignore[index]
        return out
