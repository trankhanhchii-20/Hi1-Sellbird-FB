"""Đường duy nhất để một bản soạn được gửi đi."""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app.ingest import process_one
from app.meta.send import SendError, send_text
from app.models import AuditLog, Contact, Conversation, Draft, Message, Page, utcnow
from app.policy import FLOW_KINDS, refusal
from app.security import decrypt

MAX_CHARS = 2000
SUPERSEDED = "Bản soạn này không còn chờ duyệt (đã gửi, đã bỏ hoặc có tin mới)."
STUCK_AFTER = timedelta(minutes=5)
UNSURE = "Không rõ tin đã tới người nhận chưa. Kiểm trên Page trước khi gửi lại."


def take_in_pending(sessions: sessionmaker, settings) -> None:
    """Ghi hết tin đang xếp hàng, để một tin "Dừng" đến trong lúc đang soạn được thấy trước khi gửi."""
    for _ in range(500):
        if not process_one(sessions, settings.reply_delay_seconds, settings.encryption_key):
            return


def release_stuck(sessions: sessionmaker, now=None) -> int:
    """Tin kẹt ở "đang gửi" (tiến trình chết giữa chừng): không gửi lại, giao cho người kiểm."""
    now = now or utcnow()
    with sessions() as session:
        stuck = list(session.scalars(select(Draft).where(
            Draft.status == "dang_gui", Draft.reviewed_at < now - STUCK_AFTER).with_for_update(skip_locked=True)))
        for draft in stuck:
            echoed = session.scalar(select(Message.id).where(
                Message.conversation_id == draft.conversation_id, Message.direction == "out",
                Message.text == draft.text, Message.created_at >= draft.reviewed_at - timedelta(minutes=1)).limit(1))
            if echoed:  # Meta đã báo lại tin này: thực ra gửi được
                draft.status = "da_gui"
                continue
            draft.status, draft.error = "loi_gui", UNSURE
            conversation = session.get(Conversation, draft.conversation_id)
            conversation.needs_human, conversation.note = True, UNSURE
        session.commit()
        return len(stuck)


def deliver(sessions: sessionmaker, settings, draft_id: int, *, user_id: int | None = None,
            text: str | None = None, sender=send_text) -> str:
    """Gửi bản soạn. user_id=None nghĩa là tự gửi. Trả về "" hoặc lý do không gửi."""
    auto = user_id is None
    take_in_pending(sessions, settings)
    with sessions() as session:
        draft = session.get(Draft, draft_id)
        if draft is None:
            return "Không tìm thấy bản soạn."
        # Khóa hội thoại để một tin "Dừng" không chen vào giữa lúc kiểm và lúc nhận bản soạn.
        conversation = session.get(Conversation, draft.conversation_id, with_for_update=True)
        contact = session.get(Contact, conversation.contact_id)
        page = session.get(Page, contact.page_id)
        if auto and draft.status == "thay_the":  # có tin mới, từ chối hoặc người đã trả lời
            return SUPERSEDED
        body = (draft.text if text is None else text).strip()
        if not body or len(body) > MAX_CHARS:
            return f"Tin phải có từ 1 đến {MAX_CHARS} ký tự."
        reason = refusal(contact, conversation, page, auto=auto, flow=draft.kind in FLOW_KINDS)
        if reason:
            return reason
        if not page.token_enc:
            return "Page chưa có Page Access Token."
        claimed = session.execute(update(Draft).where(Draft.id == draft_id, Draft.status == "cho_duyet")
                                  .values(status="dang_gui", text=body, auto=auto,
                                          reviewed_by=user_id, reviewed_at=utcnow()))
        if claimed.rowcount != 1:
            return SUPERSEDED
        token = decrypt(settings.encryption_key, page.token_enc)
        buttons = list(draft.quick_replies or [])
        psid, conversation_id = contact.psid, conversation.id
        session.commit()

    error, mid = "", ""
    try:
        extra = {"quick_replies": buttons} if buttons else {}
        mid = sender(settings.graph_version, token, psid, body, **extra)
    except SendError as exc:
        error = str(exc)

    with sessions() as session:
        conversation = session.get(Conversation, conversation_id, with_for_update=True)
        draft = session.get(Draft, draft_id)
        draft.status, draft.error = ("loi_gui", error) if error else ("da_gui", None)
        if error:
            conversation.needs_human, conversation.note = True, error
        else:
            existing = session.scalar(select(Message).where(Message.mid == mid))
            if existing:  # echo của Meta về trước
                existing.sent_by = "agent" if auto else "page"
            else:
                session.add(Message(conversation_id=conversation_id, mid=mid, direction="out", text=body,
                                    sent_by="agent" if auto else "page", created_at=utcnow()))
            conversation.last_message_at = utcnow()
            if not auto:
                conversation.needs_human, conversation.note = False, ""
        session.add(AuditLog(user_id=user_id, action="tu_gui" if auto else "duyet_gui", target=f"draft:{draft_id}"))
        session.commit()
    return error
