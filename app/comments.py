"""Trả lời riêng bình luận: người bấm gửi, một lần cho mỗi bình luận, trong 7 ngày."""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.meta.send import SendError, TemporarySendError, send_private_reply
from app.models import AuditLog, Comment, Contact, Conversation, Message, OptOut, Page, StageEvent, utcnow
from app.security import decrypt

REPLY_WINDOW = timedelta(days=7)
MAX_CHARS = 2000


def reply(sessions: sessionmaker, settings, comment_pk: int, text: str, user_id: int,
          sender=send_private_reply) -> str:
    """Trả về "" hoặc lý do không gửi."""
    body = text.strip()
    if not body or len(body) > MAX_CHARS:
        return f"Tin phải có từ 1 đến {MAX_CHARS} ký tự."
    with sessions() as session:
        comment = session.get(Comment, comment_pk)
        if comment is None:
            return "Không tìm thấy bình luận."
        if utcnow() - comment.created_at >= REPLY_WINDOW:
            return "Quá 7 ngày, Meta không cho trả lời riêng nữa."
        page = session.get(Page, comment.page_id)
        if not page.token_enc:
            return "Page chưa có Page Access Token."
        # ID người bình luận có thể khác PSID nên chỉ chặn được khi hai ID trùng nhau.
        if session.scalar(select(Contact.id).where(
                Contact.page_id == page.id, Contact.psid == comment.from_id,
                Contact.opted_out_at.is_not(None))) or session.scalar(select(OptOut.id).where(
                    OptOut.page_id == page.id, OptOut.psid == comment.from_id)):
            return "Người này đã từ chối liên hệ."
        claimed = session.execute(update(Comment).where(Comment.id == comment_pk, Comment.status == "moi")
                                  .values(status="dang_gui"))
        if claimed.rowcount != 1:
            return "Bình luận này đã được xử lý."
        token = decrypt(settings.encryption_key, page.token_enc)
        comment_id = comment.comment_id
        session.commit()

    error, psid, mid, failed = "", "", "", "loi_gui"
    try:
        psid, mid = sender(settings.graph_version, token, comment_id, body)
    except TemporarySendError as exc:  # chưa gửi: để nhân viên bấm lại được
        error, failed = f"{exc} Tin chưa đi, hãy thử lại sau ít phút.", "moi"
    except SendError as exc:
        error = str(exc)

    with sessions() as session:
        comment = session.get(Comment, comment_pk)
        comment.status, comment.error = (failed, error) if error else ("da_gui", None)
        if not error:
            comment.private_replied_at = utcnow()
            if psid:
                _link_contact(session, comment, psid, mid, body)
        session.add(AuditLog(user_id=user_id, action="tra_loi_binh_luan", target=f"comment:{comment_pk}"))
        session.commit()
    return error


def _link_contact(session: Session, comment: Comment, psid: str, mid: str, body: str) -> None:
    contact = session.scalar(select(Contact).where(Contact.page_id == comment.page_id, Contact.psid == psid))
    if contact is None:
        contact = Contact(page_id=comment.page_id, psid=psid, name=comment.from_name or None,
                          first_source="comment")
        session.add(contact)
        session.flush()
        session.add(StageEvent(contact_id=contact.id, to_stage="moi", actor="he_thong"))
        session.add(Conversation(contact_id=contact.id))
        session.flush()
    conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
    heard = session.scalar(select(Message.id).where(
        Message.conversation_id == conversation.id, Message.direction == "in").limit(1))
    if not heard:  # echo của chính tin này có thể đã tạo liên hệ trước
        contact.first_source, contact.name = "comment", contact.name or comment.from_name or None
    if not session.scalar(select(Message.id).where(Message.mid == mid)):
        session.add(Message(conversation_id=conversation.id, mid=mid, direction="out", text=body,
                            sent_by="page", created_at=utcnow()))
    conversation.last_message_at = utcnow()
    comment.contact_id = contact.id
