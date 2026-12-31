"""Một cổng duy nhất quyết định có được gửi tin hay không."""

from datetime import datetime, timedelta, timezone

from app.models import Contact, Conversation, Page, utcnow

VIETNAM = timezone(timedelta(hours=7))


FLOW_KINDS = ("kich_ban", "mau_bai", "hen")


def refusal(contact: Contact, conversation: Conversation, page: Page, *, auto: bool,
            now: datetime | None = None, flow: bool = False, after_handoff: bool = False) -> str:
    """Lý do không được gửi, hoặc "" khi được. after_handoff: câu trả lời của reply.answer_after_handoff."""
    now = now or utcnow()
    if contact.opted_out_at or contact.stage == "tu_choi_lien_he":
        return "Người này đã từ chối liên hệ."
    if not conversation.window_expires_at or conversation.window_expires_at <= now:
        return "Đã hết cửa sổ 24 giờ."
    if auto and contact.stage == "da_chuyen_merchant" and not after_handoff:
        return "Đã chuyển Merchant, không tự gửi."
    if auto and (contact.facts or {}).get("khong_nhan_tin"):
        return "Người này hiện không nhận tin của Page. Chờ họ nhắn lại."
    allowed = page.autonomy_level != "duyet_tat_ca" or (flow and page.auto_flow)
    if auto and (page.auto_send_paused or not allowed):
        return "Page không cho tự gửi."
    return ""


def off_hours(now: datetime, start: int, end: int) -> bool:
    return not start <= now.astimezone(VIETNAM).hour < end
