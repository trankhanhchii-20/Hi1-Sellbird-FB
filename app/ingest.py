"""Xếp sự kiện webhook vào hàng đợi rồi ghi thành liên hệ, hội thoại, tin nhắn."""

import logging
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import guard
from app.meta.parse import Incoming, parse_event, policy_action, split_events
from app.meta.send import CALL
from app.models import (
    AuditLog,
    Comment,
    Contact,
    Conversation,
    Draft,
    Job,
    Message,
    OptOut,
    Page,
    StageEvent,
    WebhookEvent,
    utcnow,
)
from app.security import decrypt, encrypt
from app.textutil import erase_request, find_phone, is_auto_text, opt_out_level, zalo_phone

log = logging.getLogger("hi1.ingest")
WINDOW = timedelta(hours=24)
MAX_ATTEMPTS = 5
LATE = timedelta(hours=1)
LATE_NOTE = "Tin tới lúc máy chủ tắt, app vừa đọc bù. Xem rồi trả lời khách."
ERASE_NOTE = "Yêu cầu xóa dữ liệu: admin xác minh, xóa, rồi báo lại người gửi."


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


def cancel_drafts(session: Session, conversation_id: int) -> None:
    for draft in session.scalars(select(Draft).where(
            Draft.conversation_id == conversation_id, Draft.status == "cho_duyet")):
        draft.status = "thay_the"


def opt_out(session: Session, contact: Contact, conversation: Conversation, phrase: str) -> None:
    contact.opted_out_at = utcnow()
    session.add(StageEvent(contact_id=contact.id, from_stage=contact.stage, to_stage="tu_choi_lien_he",
                           actor="he_thong"))
    contact.stage = "tu_choi_lien_he"
    session.add(OptOut(page_id=contact.page_id, psid=contact.psid, phrase=phrase[:200]))
    conversation.needs_human = "yeu_cau_xoa" in (contact.facts or {})
    cancel_drafts(session, conversation.id)


def keep_phone(contact: Contact, key: str, text: str, phone: str) -> None:
    """Lưu số khách cho. Số thứ hai nói là Zalo (hoặc trả lời câu nhắc Zalo) thì giữ riêng, không đè số gọi."""
    facts, zalo = contact.facts or {}, zalo_phone(text)
    known = decrypt(key, contact.phone_enc) if contact.phone_enc else ""
    if not zalo and facts.get("asked") == "gio" and facts.get("da_nhac_zalo") and not re.search(r"[^\W\d_]", text):
        zalo = phone
    if not known or phone != zalo:
        contact.phone_enc, known = encrypt(key, phone), phone
    if zalo and zalo != known:
        contact.facts = {k: v for k, v in facts.items() if k != "zalo_ok"} | {"zalo_enc": encrypt(key, zalo)}


def schedule_reply(session: Session, conversation_id: int, delay: int) -> None:
    """Gộp các tin đến liên tiếp: một việc đang chờ cho mỗi hội thoại, mỗi tin mới lùi giờ chạy."""
    run_at = utcnow() + timedelta(seconds=delay)
    for job in session.scalars(select(Job).where(Job.kind == "tra_loi", Job.status == "pending")):
        if job.payload.get("conversation_id") == conversation_id:
            job.run_at = run_at
            return
    session.add(Job(kind="tra_loi", payload={"conversation_id": conversation_id}, run_at=run_at))


def apply(session: Session, item: Incoming, page: Page, reply_delay: int = 8, key: str = "") -> None:
    contact = session.scalar(select(Contact).where(Contact.page_id == page.id, Contact.psid == item.psid))
    by_meta = item.kind == "echo" and is_auto_text(page.meta_auto_text, item.text)
    if contact is None:
        # Mã CTA chỉ lấy ở lần chạm đầu tiên.
        contact = Contact(page_id=page.id, psid=item.psid, first_cta_ref=item.ref or "organic",
                          # Page chỉ nhắn trước được cho người vừa bình luận.
                          first_source="comment" if by_meta else "messenger", created_at=item.at)
        session.add(contact)
        session.flush()
        session.add(StageEvent(contact_id=contact.id, to_stage="moi", actor="he_thong", at=item.at))
        session.add(Conversation(contact_id=contact.id))
        # Người đã yêu cầu Dừng, kể cả sau khi dữ liệu bị xóa, không được nhắn lại.
        if session.scalar(select(OptOut.id).where(OptOut.page_id == page.id, OptOut.psid == item.psid)):
            contact.opted_out_at, contact.stage = utcnow(), "tu_choi_lien_he"
        session.flush()
    conversation = session.scalar(
        select(Conversation).where(Conversation.contact_id == contact.id).with_for_update())

    text, payload = item.text, item.payload
    if (item.kind == "referral" and page.auto_flow and contact.stage != "da_chuyen_merchant"
            and not (contact.facts or {}).get("flow_off")):
        # Người đã từng nhắn bấm lại link: coi như bấm "Bắt đầu" để agent mở lời.
        text, payload = "[Bấm link]", "GET_STARTED"
    if ((item.kind != "referral" or payload)
            and not session.scalar(select(Message.id).where(Message.mid == item.mid))):
        outbound = item.kind == "echo"
        session.add(Message(
            conversation_id=conversation.id, mid=item.mid, direction="out" if outbound else "in",
            text=text, sent_by="meta" if by_meta else "page" if outbound else "nha_ban", created_at=item.at,
            payload="" if outbound else ("PHONE" if find_phone(payload) else payload),
            image_url="" if outbound else item.image_url))
        session.flush()
        # Echo của chính tin agent vừa gửi (ví dụ câu hẹn) không được hủy bản soạn đang chờ.
        ours = outbound and session.scalar(select(Draft.id).where(
            Draft.conversation_id == conversation.id, Draft.text == item.text,
            Draft.status.in_(("dang_gui", "da_gui"))).limit(1))
        if outbound and not ours and item.text.startswith("[Đính kèm"):  # tin có nút gọi, echo về trước lúc ghi mã tin
            ours = any(str(payload).startswith(CALL) for buttons in session.scalars(select(Draft.quick_replies).where(
                Draft.conversation_id == conversation.id, Draft.status == "dang_gui")) for _, payload in buttons or [])
        # Tin trả lời riêng bình luận: echo có thể về trước khi app.comments kịp ghi lại tin đã gửi.
        ours = ours or (outbound and item.text and session.scalar(select(Comment.id).where(
            Comment.page_id == page.id, Comment.reply_text == item.text,
            Comment.status.in_(("dang_gui", "da_gui", "loi_gui"))).limit(1)))
        if ours:
            pass
        elif by_meta:  # máy gửi, không phải nhân viên: agent vẫn dẫn tiếp khi khách trả lời
            if "?" in item.text and not (contact.facts or {}).get("asked"):
                contact.facts = dict(contact.facts or {}) | {"asked": "san_pham"}  # khỏi chào mời lại từ đầu
        elif outbound:
            cancel_drafts(session, conversation.id)  # nhân viên đã tự trả lời ở nơi khác
            conversation.needs_human = "yeu_cau_xoa" in (contact.facts or {})
            if page.auto_flow:  # người đã vào cuộc thì agent thôi kéo
                contact.facts = dict(contact.facts or {}) | {"flow_off": "nhan_vien"}
        elif not payload and erase_request(item.text):
            # Trước cả kiểm "đã Dừng" hay "đã bàn giao": yêu cầu này lúc nào cũng phải tới tay người.
            cancel_drafts(session, conversation.id)
            contact.facts = dict(contact.facts or {}) | {"yeu_cau_xoa": item.at.isoformat()}
            if not contact.opted_out_at and opt_out_level(item.text) == "ro":
                opt_out(session, contact, conversation, item.text)
            conversation.needs_human, conversation.note = True, ERASE_NOTE
            session.add(AuditLog(action="yeu_cau_xoa", target=f"contact:{contact.id}"))
        elif not contact.opted_out_at:
            phone = find_phone(item.text) or find_phone(payload)
            if phone and key:
                keep_phone(contact, key, item.text, phone)
            cancel_drafts(session, conversation.id)
            if not payload and opt_out_level(item.text) == "ro":
                opt_out(session, contact, conversation, item.text)
            elif item.recovered and (item.recovered == "xem" or utcnow() - item.at > LATE):
                # Tin đã lâu: người đọc trước, tránh agent trả lời lạc lõng. Đã có tin trả lời sau đó thì thôi.
                if not session.scalar(select(Message.id).where(
                        Message.conversation_id == conversation.id, Message.direction == "out",
                        Message.created_at > item.at).limit(1)):
                    conversation.needs_human, conversation.note = True, LATE_NOTE
            else:
                schedule_reply(session, conversation.id, reply_delay)
        if not conversation.last_message_at or item.at > conversation.last_message_at:
            conversation.last_message_at = item.at

    if item.kind != "echo" and guard.BLOCKED_KEY in (contact.facts or {}):  # họ đã nhắn lại
        contact.facts = {k: v for k, v in contact.facts.items() if k != guard.BLOCKED_KEY}

    # Chỉ hành động của người dùng mới mở hoặc gia hạn cửa sổ; tin của Page thì không.
    if item.kind != "echo":
        expires = item.at + WINDOW
        if not conversation.window_expires_at or expires > conversation.window_expires_at:
            conversation.window_expires_at = expires
            conversation.window_basis = "tin_nguoi_dung"


def apply_change(session: Session, payload: dict, page: Page) -> None:
    """Bình luận thì lưu lại chờ người; Lead Ads thì xếp việc đi lấy nội dung form."""
    value = payload["value"]
    if payload["field"] == "leadgen":
        session.add(Job(kind="lay_lead", payload={"page_id": page.id, "leadgen_id": str(value["leadgen_id"])}))
        return
    comment_id = str(value["comment_id"])
    if session.scalar(select(Comment.id).where(Comment.comment_id == comment_id)):
        return
    author = value.get("from") or {}
    try:
        at = min(datetime.fromtimestamp(int(value.get("created_time")), UTC), utcnow())
    except (TypeError, ValueError, OverflowError, OSError):
        at = utcnow()
    comment = Comment(
        page_id=page.id, comment_id=comment_id, post_id=str(value.get("post_id") or ""),
        from_id=str(author.get("id") or ""), from_name=str(author.get("name") or "")[:200],
        text=str(value.get("message") or "")[:4000], created_at=at)
    session.add(comment)
    if page.auto_comment:
        session.flush()
        session.add(Job(kind="binh_luan", payload={"comment_pk": comment.id}))


def process_one(sessions: sessionmaker, reply_delay: int = 8, key: str = "") -> bool:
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
            payload = row.payload or {}
            change = bool(page) and "field" in payload
            item = None if change or not page else parse_event(row.fb_page_id, payload, row.dedupe_key)
            policy = policy_action(payload) if page and not change else None
            if policy:
                guard.policy_event(session, page, policy)
            elif change:
                apply_change(session, payload, page)
            elif item:
                apply(session, item, page, reply_delay, key)
            row.status = "done" if change or item or policy else "ignored"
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
