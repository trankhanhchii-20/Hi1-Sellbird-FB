"""Xóa dữ liệu cá nhân theo yêu cầu hoặc quá thời hạn lưu.

Giữ lại: mốc giai đoạn, mã CTA, nguồn, phân loại (để số đã báo không đổi) và danh sách từ chối liên hệ
(ID trong Page, để không bao giờ nhắn lại người đã yêu cầu Dừng).
"""

from datetime import timedelta

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import learn
from app.models import (
    AuditLog,
    Comment,
    Consent,
    Contact,
    Conversation,
    Draft,
    Handoff,
    Message,
    MissingQuestion,
    OptOut,
    WebhookEvent,
    utcnow,
)
from app.security import decrypt

ERASED = "[Đã xóa dữ liệu]"
BATCH = 200


class EraseError(ValueError):
    pass


def _phone(key: str, contact: Contact) -> str | None:
    try:
        return decrypt(key, contact.phone_enc)
    except InvalidToken:  # mã hóa bằng khóa cũ: không đối chiếu được, nhưng không được chặn việc xóa
        return None


def same_person(session: Session, contact: Contact, key: str) -> list[Contact]:
    """Các liên hệ cùng SĐT (nhắn hai Page, hoặc điền form rồi nhắn tin)."""
    if not contact.phone_enc:
        return [contact]
    if not key:
        raise EraseError("Thiếu ENCRYPTION_KEY, chưa đối chiếu được SĐT.")
    phone = _phone(key, contact)
    if phone is None:
        return [contact]
    others = session.scalars(select(Contact).where(Contact.phone_enc.is_not(None)))
    return [c for c in others if _phone(key, c) == phone]


def _wipe(session: Session, contact: Contact) -> None:
    conversation = session.scalar(
        select(Conversation).where(Conversation.contact_id == contact.id).with_for_update())
    if conversation:
        sending = session.scalar(select(Draft.id).where(
            Draft.conversation_id == conversation.id, Draft.status == "dang_gui").limit(1))
        if sending:
            raise EraseError("Đang gửi một tin cho người này, thử lại sau một phút.")
        session.execute(delete(Draft).where(Draft.conversation_id == conversation.id))
        session.execute(delete(Message).where(Message.conversation_id == conversation.id))
        learn.forget(session, conversation.id)
        session.execute(delete(MissingQuestion).where(MissingQuestion.conversation_id == conversation.id))
        conversation.needs_human, conversation.note = False, ""
        conversation.window_expires_at, conversation.held_at = None, None
    session.execute(delete(Consent).where(Consent.contact_id == contact.id))
    for ticket in session.scalars(select(Handoff).where(Handoff.contact_id == contact.id)):
        ticket.summary = ERASED
    mine = (Comment.contact_id == contact.id) | (
        (Comment.page_id == contact.page_id) & (Comment.from_id == contact.psid))
    for comment in session.scalars(select(Comment).where(mine)):
        _wipe_comment(comment)
    # Sự kiện lỗi còn giữ nguyên nội dung tin; sự kiện đã xử lý thì payload đã trống từ trước.
    for event in session.scalars(select(WebhookEvent).where(
            WebhookEvent.payload.is_not(None), WebhookEvent.status == "failed")):
        ids = {str((event.payload.get(side) or {}).get("id") or "") for side in ("sender", "recipient")}
        author = str(((event.payload.get("value") or {}).get("from") or {}).get("id") or "")
        if contact.psid in ids | {author}:
            event.payload = None
    refused = session.scalar(select(OptOut).where(
        OptOut.page_id == contact.page_id, OptOut.psid == contact.psid))
    if refused:
        refused.phrase = ""
    elif contact.opted_out_at:
        session.add(OptOut(page_id=contact.page_id, psid=contact.psid, phrase=""))
    contact.name, contact.phone_enc, contact.segment, contact.proposed_stage = None, None, None, None
    contact.facts, contact.consent_at = {}, None
    contact.psid, contact.erased_at = f"xoa:{contact.id}", utcnow()


def _wipe_comment(comment: Comment) -> None:
    comment.text, comment.from_name, comment.from_id = "", "", ""
    comment.reply_text = ""
    if comment.status == "moi":
        comment.status = "bo_qua"


def erase(session: Session, targets: list[Contact], group: list[Contact], user_id: int | None,
          action: str) -> None:
    """Xóa targets; cả nhóm dùng chung person_key để số đếm không tách làm hai người."""
    key = min(c.person_key or c.id for c in group)
    for contact in group:
        contact.person_key = key
    for contact in targets:
        _wipe(session, contact)
        session.add(AuditLog(user_id=user_id, action=action, target=f"contact:{contact.id}"))


def run_retention(sessions: sessionmaker, settings, now=None) -> int:
    """Ẩn danh liên hệ quá hạn. Trả về số liên hệ đã xử lý."""
    now = now or utcnow()
    done = 0
    with sessions() as session:
        stale = (WebhookEvent.payload.is_not(None), WebhookEvent.received_at < now - timedelta(days=30))
        for event in session.scalars(select(WebhookEvent).where(*stale).limit(BATCH)):
            event.payload = None
        if settings.retention_days > 0:
            cutoff = now - timedelta(days=settings.retention_days)
            old = list(session.scalars(
                select(Contact).outerjoin(Conversation, Conversation.contact_id == Contact.id)
                .where(Contact.erased_at.is_(None),
                       func.coalesce(Conversation.last_message_at, Contact.created_at) < cutoff)
                .limit(BATCH)))
            for contact in old:
                try:
                    with session.begin_nested():
                        erase(session, [contact], same_person(session, contact, settings.encryption_key),
                              None, "xoa_qua_han")
                    done += 1
                except EraseError:
                    continue
            for comment in session.scalars(select(Comment).where(
                    Comment.created_at < cutoff, Comment.from_id != "").limit(BATCH)):
                _wipe_comment(comment)
        session.commit()
    return done


def erase_again(sessions: sessionmaker, settings, lines: list[str]) -> int:
    """Sau khi khôi phục bản sao lưu: xóa lại những người đã xóa. Mỗi dòng: "id,thời điểm tạo (giây)".

    Đối chiếu cả thời điểm tạo, vì sau khi khôi phục một id có thể được cấp lại cho người khác.
    """
    done = 0
    with sessions() as session:
        for line in lines:
            contact_id, _, created = line.strip().partition(",")
            if not (contact_id.isdecimal() and created.isdecimal()):
                continue
            contact = session.get(Contact, int(contact_id), with_for_update=True)
            if contact is None or contact.erased_at or int(contact.created_at.timestamp()) != int(created):
                continue
            erase(session, [contact], same_person(session, contact, settings.encryption_key), None,
                  "xoa_lai_sau_khoi_phuc")
            done += 1
        session.commit()
    return done
