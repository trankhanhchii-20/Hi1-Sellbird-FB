"""Chống bị Meta đánh spam: tự dừng Page khi Meta cảnh báo hoặc chặn, và giới hạn tin tự nhắn.

Dừng ở đây chỉ người mới bật lại được, ở trang Thiết lập. Ghi chú của Page hiện trong Hộp thư và được bộ canh báo đi.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Comment, Contact, Conversation, Message, Page, utcnow
from app.policy import VIETNAM

BLOCKED_KEY = "khong_nhan_tin"  # facts: Meta báo người này không nhận tin; họ nhắn lại thì xóa


def pause_page(session: Session, page: Page, why: str) -> None:
    """Dừng mọi tin tự gửi của Page. Nhân viên vẫn gửi tay được."""
    page.auto_send_paused, page.notice = True, f"{why} Đã dừng tự gửi; xem Page rồi admin mới bật lại."[:500]
    session.add(AuditLog(action="tu_dung_page", target=f"page:{page.id}"))


def policy_event(session: Session, page: Page, event: dict) -> None:
    """Webhook messaging_policy_enforcement: warning, block hoặc unblock."""
    action, reason = str(event.get("action") or ""), str(event.get("reason") or "").strip()[:250]
    if action == "unblock":  # không tự bật lại
        if page.auto_send_paused:
            page.notice = "Meta đã gỡ chặn gửi tin. Tự gửi vẫn đang dừng, admin xem rồi bật lại."
        session.add(AuditLog(action="meta_go_chan", target=f"page:{page.id}"))
        return
    label = {"warning": "Meta cảnh báo Page vi phạm chính sách nhắn tin.", "block": "Meta đã chặn Page gửi tin."}
    # Giá trị lạ cũng dừng: thà dừng nhầm còn hơn gửi tiếp khi Page đang bị xử lý.
    pause_page(session, page, label.get(action, "Meta gửi thông báo xử lý vi phạm.")
               + (f" Lý do Meta ghi: {reason}" if reason else ""))


def sent_today(session: Session, page_id: int) -> int:
    """Số bình luận agent đã tự nhắn riêng hôm nay, theo giờ Việt Nam."""
    start = utcnow().astimezone(VIETNAM).replace(hour=0, minute=0, second=0, microsecond=0)
    return session.scalar(select(func.count(Comment.id)).where(
        Comment.page_id == page_id, Comment.auto_at >= start, Comment.status != "moi")) or 0


def check_opt_outs(session: Session, settings, page_id: int) -> None:
    """Nhiều người vừa được tự nhắn lại nhắn Dừng: tắt tự nhắn người bình luận."""
    page = session.get(Page, page_id)
    if not page.auto_comment or settings.comment_stop_limit <= 0:
        return
    recent = select(Comment.contact_id).where(
        Comment.page_id == page_id, Comment.auto_at.is_not(None), Comment.status == "da_gui",
        ).order_by(Comment.auto_at.desc(), Comment.id.desc()).limit(settings.comment_stop_window).subquery()
    stopped = session.scalar(select(func.count(Contact.id)).where(
        Contact.id.in_(select(recent.c.contact_id)), Contact.opted_out_at.is_not(None))) or 0
    if stopped < settings.comment_stop_limit:
        return
    page.auto_comment = False
    page.notice = (f"{stopped} trong {settings.comment_stop_window} người được tự nhắn gần nhất đã từ chối. "
                   "Đã tắt Tự nhắn người bình luận.")
    session.add(AuditLog(action="tu_tat_nhan_binh_luan", target=f"page:{page_id}"))


def repeats(session: Session, conversation_id: int, text: str) -> bool:
    """Tin này giống hệt tin gần nhất Hi1 đã gửi cho người đó."""
    last = session.scalar(select(Message.text).where(
        Message.conversation_id == conversation_id, Message.direction == "out")
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    return last is not None and last.strip() == text.strip()


def mark_blocked(session: Session, conversation: Conversation) -> None:
    contact = session.get(Contact, conversation.contact_id, with_for_update=True, populate_existing=True)
    if not contact.erased_at:
        contact.facts = dict(contact.facts or {}) | {BLOCKED_KEY: True}
