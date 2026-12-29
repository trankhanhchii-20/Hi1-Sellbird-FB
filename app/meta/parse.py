"""Đổi payload webhook Messenger thành từng sự kiện nhỏ. Nội dung người gửi chỉ là dữ liệu."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

CTA_RE = re.compile(r"[a-z0-9_-]{4,40}")


@dataclass(frozen=True)
class Incoming:
    page_id: str
    psid: str
    at: datetime
    kind: str  # message | echo | postback | referral
    mid: str | None
    text: str
    ref: str | None
    payload: str = ""
    image_url: str = ""
    recovered: str = ""  # đọc bù sau khi máy chủ tắt: "co", hoặc "xem" khi người phải mở Page xem


def split_events(body: dict) -> list[tuple[str, str, dict]]:
    """[(dedupe_key, page_id, event)] cho mọi sự kiện messaging/standby."""
    if not isinstance(body, dict) or body.get("object") != "page":
        return []
    out = []
    for entry in body.get("entry") or []:
        page_id = str(entry.get("id") or "")
        for change in entry.get("changes") or []:
            field, value = change.get("field"), change.get("value") or {}
            author = str((value.get("from") or {}).get("id") or "")
            if (field == "feed" and value.get("item") == "comment" and value.get("verb") == "add"
                    and value.get("comment_id") and author != page_id):
                out.append((f"comment:{value['comment_id']}", page_id, {"field": "feed", "value": value}))
            elif field == "leadgen" and value.get("leadgen_id"):
                out.append((f"lead:{value['leadgen_id']}", page_id, {"field": "leadgen", "value": value}))
        for event in [*(entry.get("messaging") or []), *(entry.get("standby") or [])]:
            mid = (event.get("message") or {}).get("mid") or (event.get("postback") or {}).get("mid")
            raw = json.dumps(event, sort_keys=True, ensure_ascii=False).encode()
            key = f"mid:{mid}" if mid else "sha:" + hashlib.sha256(page_id.encode() + raw).hexdigest()
            out.append((key, page_id, event))
    return out


def clean_ref(value) -> str | None:
    ref = str(value or "").strip().lower()
    return ref if CTA_RE.fullmatch(ref) else None


def _time(value) -> datetime:
    now = datetime.now(UTC)
    try:
        at = datetime.fromtimestamp(int(value) / 1000, UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return now
    # Không để một mốc thời gian lệch về tương lai kéo dài cửa sổ 24 giờ.
    return min(at, now + timedelta(minutes=1))


def policy_action(event: dict) -> dict | None:
    """Nội dung messaging_policy_enforcement: Meta cảnh báo, chặn hoặc gỡ chặn chính Page."""
    data = event.get("policy_enforcement")
    return data if isinstance(data, dict) else None


def parse_event(page_id: str, event: dict, dedupe_key: str) -> Incoming | None:
    """None khi là sự kiện không cần lưu (đã xem, đã nhận, cảm xúc...)."""
    message, postback, referral = event.get("message"), event.get("postback"), event.get("referral")
    sender = str((event.get("sender") or {}).get("id") or "")
    recipient = str((event.get("recipient") or {}).get("id") or "")
    ref, text, mid = None, "", None
    payload, image_url = "", ""

    if message:
        kind = "echo" if message.get("is_echo") else "message"
        mid = message.get("mid")
        text = message.get("text") or ""
        if not text and message.get("attachments"):
            types = ", ".join(str(a.get("type", "tệp")) for a in message["attachments"])
            text = f"[Đính kèm: {types}]"
        referral = message.get("referral") or referral
        payload = str((message.get("quick_reply") or {}).get("payload") or "")[:200]
        for attachment in message.get("attachments") or []:
            data = attachment.get("payload") or {}
            if attachment.get("type") == "image" and data.get("url") and not data.get("sticker_id"):
                image_url = str(data["url"])[:2000]
    elif postback:
        payload = str(postback.get("payload") or "")[:200]
        kind, mid = "postback", postback.get("mid")
        text = postback.get("title") or ""
        referral = postback.get("referral") or referral
    elif referral:
        kind = "referral"
    else:
        return None

    psid = recipient if kind == "echo" else sender
    if not psid or psid == page_id:
        return None
    if referral:
        ref = clean_ref(referral.get("ref"))
    return Incoming(page_id, psid, _time(event.get("timestamp")), kind, mid or dedupe_key, text, ref,
                    payload, image_url, str(event.get("recovered") or ""))
