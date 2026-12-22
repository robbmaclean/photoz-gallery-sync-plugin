"""Photo share tokens: generated locally (offline), stable per media item, only the hash leaves the device."""

from __future__ import annotations

import hashlib
import secrets

TOKEN_BYTES = 32  # 256 bits


def new_share_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()
