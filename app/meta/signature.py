"""Kiểm chữ ký X-Hub-Signature-256 của Meta (HMAC-SHA256 của raw body với App Secret)."""

import hashlib
import hmac


def valid_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header[len("sha256="):].encode())
