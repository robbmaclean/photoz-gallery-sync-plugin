"""In-process mock of the Photoz gallery integration API (v1) for tests.

Implements the contract semantics the plugin relies on: durable archival acknowledgments, idempotent
retries, immutable revision conflicts, tombstones (410), deletion feed with opaque cursor, share token
registration and revocation.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class GalleryState:
    def __init__(self, token: str = "test-device-token", device_id: str = "booth-1") -> None:
        self.lock = threading.Lock()
        self.token = token
        self.device_id = device_id
        self.media: dict[str, dict] = {}
        self.processed: dict[tuple[str, int], str] = {}
        self.originals: dict[tuple[str, str], bytes] = {}
        self.processed_content: dict[tuple[str, int], bytes] = {}
        self.tombstoned_media: set[str] = set()
        self.tombstoned_jobs: set[str] = set()
        self.deletion_log: list[dict] = []
        self.received_deletions: list[dict] = []
        self.tokens: dict[str, str] = {}
        self.revoked: set[str] = set()
        self.events: dict[str, dict] = {}
        self.uploads: list[dict] = []
        self.fail_next = 0
        self.store_then_fail_next = 0
        self.ack_override: dict | None = None
        self.requests: list[tuple[str, str]] = []

    # ---- gallery-side actions used by tests
    def delete_from_gallery(self, scope: str, target: str) -> str:
        op = f"gallery-{uuid.uuid4()}"
        with self.lock:
            (self.tombstoned_jobs if scope == "job" else self.tombstoned_media).add(target)
            self.deletion_log.append({"operation_id": op, "scope": scope, "target_identifier": target})
        return op

    def revoke_token(self, identifier: str) -> None:
        with self.lock:
            self.revoked.add(identifier)

    def is_tombstoned(self, identifier: str, job: str | None) -> bool:
        return identifier in self.tombstoned_media or (job is not None and job in self.tombstoned_jobs)


class _Handler(BaseHTTPRequestHandler):
    state: GalleryState

    def log_message(self, *args) -> None:
        pass

    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _error(self, code: int, err: str, message: str = "", **extra) -> None:
        self._send(code, {"error": {"code": err, "message": message or err, "retryable": code >= 500}, **extra})

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _auth(self) -> bool:
        if self.headers.get("Authorization") != f"Bearer {self.state.token}":
            self._error(401, "authentication_failed")
            return False
        return True

    def _route(self, method: str) -> None:
        s = self.state
        url = urlparse(self.path)
        s.requests.append((method, url.path))
        if not self._auth():
            return
        with s.lock:
            if s.fail_next > 0:
                s.fail_next -= 1
                self._body()
                self._error(503, "temporarily_unavailable")
                return
        parts = [p for p in url.path.split("/") if p]
        if parts[:2] != ["api", "v1"]:
            self._error(404, "not_found")
            return
        parts = parts[2:]
        if method == "POST" and parts == ["media"]:
            self._upload()
        elif method == "GET" and len(parts) == 2 and parts[0] == "media":
            self._get_media(parts[1])
        elif method == "PUT" and len(parts) == 3 and parts[0] == "media" and parts[2] == "share-token":
            self._register_token(parts[1])
        elif method == "POST" and parts == ["deletions"]:
            self._post_deletion()
        elif method == "GET" and parts == ["deletions"]:
            self._get_deletions(parse_qs(url.query))
        elif method == "GET" and len(parts) == 3 and parts[0] == "events" and parts[2] == "settings":
            ev = s.events.get(parts[1])
            self._send(200, ev) if ev else self._error(404, "event_not_found")
        else:
            self._error(404, "not_found")

    def do_GET(self) -> None:
        self._route("GET")

    def do_POST(self) -> None:
        self._route("POST")

    def do_PUT(self) -> None:
        self._route("PUT")

    def _upload(self) -> None:
        s = self.state
        raw = self._body()
        msg = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw
        )
        meta, content = None, None
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name == "metadata":
                meta = json.loads(part.get_content() if isinstance(part.get_content(), str) else part.get_content().decode())
            elif name == "file":
                content = part.get_payload(decode=True)
        if meta is None or content is None:
            self._error(422, "validation_failed", "metadata and file parts are required")
            return
        if meta.get("device_id") != s.device_id:
            self._error(403, "device_mismatch")
            return
        if hashlib.sha256(content).hexdigest() != meta["sha256"] or len(content) != meta["byte_size"]:
            self._error(422, "checksum_mismatch")
            return
        ident, job, role = meta["identifier"], meta["job_identifier"], meta["file_role"]
        with s.lock:
            if s.is_tombstoned(ident, job):
                scope, target = ("job", job) if job in s.tombstoned_jobs else ("media", ident)
                op = next((d["operation_id"] for d in s.deletion_log if d["target_identifier"] == target), "unknown")
                self._error(410, "media_deleted", deletion={"operation_id": op, "scope": scope, "target_identifier": target})
                return
            s.uploads.append(meta)
            if role == "processed":
                key = (ident, meta["revision"])
                if key in s.processed and s.processed[key] != meta["sha256"]:
                    self._error(409, "immutable_conflict")
                    return
                s.processed[key] = meta["sha256"]
                s.processed_content[key] = content
            else:
                s.originals[(ident, meta["sha256"])] = content
            m = s.media.setdefault(ident, {"job_identifier": job, "meta": meta})
            if role == "processed":
                m["meta"] = meta
            slug = (meta.get("captured_at") or "1970-01-01")[:10]
            created = slug not in s.events
            event = s.events.setdefault(slug, {"id": f"evt-{slug}", "name": f"Event {slug}", "slug": slug, "settings": {}})
            token_status = None
            if meta.get("photo_share_token_hash"):
                if ident in s.revoked:
                    token_status = "revoked"
                else:
                    s.tokens[ident] = meta["photo_share_token_hash"]
                    token_status = "registered"
            if s.store_then_fail_next > 0:
                s.store_then_fail_next -= 1
                self._error(500, "lost_ack_simulation")
                return
        body = {
            "status": "archived",
            "identifier": ident,
            "revision": meta["revision"],
            "file_role": role,
            "sha256": meta["sha256"],
            "event_created": created,
            "event": event,
        }
        if token_status:
            body["share_token_status"] = token_status
        if s.ack_override is not None:
            body.update(s.ack_override)
        self._send(201, body)

    def _get_media(self, ident: str) -> None:
        s = self.state
        with s.lock:
            m = s.media.get(ident)
            if m is None:
                self._error(404, "media_not_found")
                return
            files = [{"file_role": "processed", "revision": r, "sha256": h} for (i, r), h in s.processed.items() if i == ident]
            files += [{"file_role": "original", "sha256": h} for (i, h) in s.originals if i == ident]
            self._send(
                200,
                {
                    "identifier": ident,
                    "event_id": None,
                    "files": files,
                    "deleted": s.is_tombstoned(ident, m["job_identifier"]),
                    "share_token_status": "revoked" if ident in s.revoked else ("registered" if ident in s.tokens else "none"),
                },
            )

    def _register_token(self, ident: str) -> None:
        s = self.state
        payload = json.loads(self._body() or b"{}")
        with s.lock:
            if ident in s.revoked:
                self._error(409, "token_revoked")
                return
            if ident not in s.media:
                self._error(404, "media_not_found")
                return
            s.tokens[ident] = payload["photo_share_token_hash"]
        self._send(200, {"status": "registered"})

    def _post_deletion(self) -> None:
        s = self.state
        payload = json.loads(self._body() or b"{}")
        with s.lock:
            s.received_deletions.append(payload)
            if not any(d["operation_id"] == payload["operation_id"] for d in s.deletion_log):
                (s.tombstoned_jobs if payload["scope"] == "job" else s.tombstoned_media).add(payload["identifier"])
                s.deletion_log.append(
                    {"operation_id": payload["operation_id"], "scope": payload["scope"], "target_identifier": payload["identifier"]}
                )
        self._send(200, {"status": "tombstoned", "operation_id": payload["operation_id"]})

    def _get_deletions(self, query: dict) -> None:
        s = self.state
        cursor = query.get("cursor", ["c0"])[0]
        limit = int(query.get("limit", ["100"])[0])
        start = int(cursor[1:]) if cursor.startswith("c") else 0
        with s.lock:
            page = s.deletion_log[start : start + limit]
            end = start + len(page)
            self._send(200, {"deletions": page, "next_cursor": f"c{end}", "has_more": end < len(s.deletion_log)})


class MockGallery:
    def __init__(self, state: GalleryState | None = None) -> None:
        self.state = state or GalleryState()
        handler = type("Handler", (_Handler,), {"state": self.state})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self) -> MockGallery:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()
