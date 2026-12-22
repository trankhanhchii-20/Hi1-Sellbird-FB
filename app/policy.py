"""Một cổng duy nhất quyết định có được gửi tin hay không."""

from datetime import datetime, timedelta, timezone

from app.models import Contact, Conversation, Page, utcnow

VIETNAM = timezone(timedelta(hours=7))


def refusal(contact: Contact, conversation: Conversation, page: Page, *, auto: bool,
            now: datetime | None = None) -> str:
    """Lý do không được gửi, hoặc "" khi được."""
    now = now or utcnow()
    if contact.opted_out_at or contact.stage == "tu_choi_lien_he":
        return "Người này đã từ chối liên hệ."
    if not conversation.window_expires_at or conversation.window_expires_at <= now:
        return "Đã hết cửa sổ 24 giờ."
    if auto and contact.stage == "da_chuyen_merchant":
        return "Đã chuyển Merchant, không tự gửi."
    if auto and (page.auto_send_paused or page.autonomy_level == "duyet_tat_ca"):
        return "Page không cho tự gửi."
    return ""


def off_hours(now: datetime, start: int, end: int) -> bool:
    return not start <= now.astimezone(VIETNAM).hour < end
