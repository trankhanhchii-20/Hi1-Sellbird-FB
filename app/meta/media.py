"""Tải ảnh người gửi đính kèm. Chỉ nhận máy chủ của Meta; ảnh không được lưu lại."""

from urllib.parse import urlsplit

import httpx

HOSTS = ("fbcdn.net", "fbsbx.com", "facebook.com")  # tài liệu Meta không ghi tên miền: kiểm khi thử thật
TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_BYTES = 4_000_000


def fetch_image(url: str, get=httpx.get) -> tuple[bytes, str]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError("ảnh không nằm trên máy chủ Meta")
    try:
        response = get(url, timeout=20)
    except httpx.HTTPError as exc:
        raise ValueError("không tải được ảnh") from exc
    media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if response.status_code != 200 or media_type not in TYPES or len(response.content) > MAX_BYTES:
        raise ValueError("không tải được ảnh")
    return response.content, media_type
