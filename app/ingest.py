"""Xếp sự kiện webhook vào hàng đợi rồi ghi thành liên hệ, hội thoại, tin nhắn."""

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.meta.parse import Incoming, parse_event, split_events
from app.models import Contact, Conversation, Message, Page, StageEvent, WebhookEvent, utcnow

log = logging.getLogger("hi1.ingest")
WINDOW = timedelta(hours=24)
MAX_ATTEMPTS = 5


def enqueue(session: Session, body: dict) -> int:
    """Lưu các sự kiện chưa từng thấy. Meta có thể gửi lặp nên khử trùng theo dedupe_key."""
    added = 0
    for key, page_id, event in split_events(body):
        try:
            with session.begin_nested():
                session.add(WebhookEvent(dedupe_key=key, fb_page_id=page_id, payload=event))
            added += 1
        except IntegrityError:
            pass
    session.commit()
    return added


def apply(session: Session, item: Incoming, page: Page) -> None:
    contact = session.scalar(select(Contact).where(Contact.page_id == page.id, Contact.psid == item.psid))
    if contact is None:
        # Mã CTA chỉ lấy ở lần chạm đầu tiên.
        contact = Contact(page_id=page.id, psid=item.psid, first_cta_ref=item.ref or "organic",
                          first_source="messenger", created_at=item.at)
        session.add(contact)
        session.flush()
        session.add(StageEvent(contact_id=contact.id, to_stage="moi", actor="he_thong", at=item.at))
        session.add(Conversation(contact_id=contact.id))
        session.flush()
    conversation = session.scalar(
        select(Conversation).where(Conversation.contact_id == contact.id).with_for_update())

    if item.kind != "referral" and not session.scalar(select(Message.id).where(Message.mid == item.mid)):
        outbound = item.kind == "echo"
        session.add(Message(
            conversation_id=conversation.id, mid=item.mid, direction="out" if outbound else "in",
            text=item.text, sent_by="page" if outbound else "nha_ban", created_at=item.at))
        if not conversation.last_message_at or item.at > conversation.last_message_at:
            conversation.last_message_at = item.at

    # Chỉ hành động của người dùng mới mở hoặc gia hạn cửa sổ; tin của Page thì không.
    if item.kind != "echo":
        expires = item.at + WINDOW
        if not conversation.window_expires_at or expires > conversation.window_expires_at:
            conversation.window_expires_at = expires
            conversation.window_basis = "tin_nguoi_dung"


def process_one(sessions: sessionmaker) -> bool:
    """Xử lý một sự kiện đang chờ. False khi hàng đợi trống."""
    with sessions() as session:
        row = session.scalar(
            select(WebhookEvent).where(WebhookEvent.status == "pending")
            .order_by(WebhookEvent.attempts, WebhookEvent.id).limit(1).with_for_update(skip_locked=True))
        if row is None:
            return False
        row_id = row.id
        try:
            page = session.scalar(select(Page).where(Page.fb_page_id == row.fb_page_id))
            item = parse_event(row.fb_page_id, row.payload or {}, row.dedupe_key) if page else None
            if item:
                apply(session, item, page)
            row.status = "done" if item else "ignored"
            row.error = None if page else "page chưa khai báo"
            row.processed_at = utcnow()
            if page:
                row.payload = None  # giữ lại payload của page chưa khai báo để chạy lại
            session.commit()
        except Exception as exc:  # một sự kiện hỏng không được chặn cả hàng đợi
            session.rollback()
            row = session.get(WebhookEvent, row_id, with_for_update=True)
            row.attempts += 1
            row.error = type(exc).__name__  # không ghi nội dung tin nhắn vào lỗi
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
            session.commit()
            log.warning("Sự kiện %s lỗi %s (lần %s)", row_id, type(exc).__name__, row.attempts)
        return True
