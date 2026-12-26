"""Trả lời riêng bình luận: một lần cho mỗi bình luận, trong 7 ngày (giới hạn của Meta).

Người bấm gửi; hoặc agent tự gửi khi Page bật "Tự nhắn người bình luận" và người đó có vẻ muốn bán hàng.
Agent chỉ nhắn mỗi người một lần, và để lại mọi trường hợp không chắc cho nhân viên.
"""

import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import guard
from app.ai import AiTemporary, AiUnavailable
from app.meta.send import PageRestrictedError, SendError, TemporarySendError, send_private_reply
from app.models import AuditLog, Comment, Contact, Conversation, Job, Message, OptOut, Page, StageEvent, utcnow
from app.security import decrypt
from app.textutil import erase_request, opt_out_level

REPLY_WINDOW = timedelta(days=7)
MAX_CHARS = 2000
RETRY_DELAYS = (30, 120, 600)  # giây
UNSURE = "Không rõ tin đã tới chưa. Kiểm trên Page."
log = logging.getLogger("hi1.comments")


def known_contacts(session: Session, comment: Comment) -> list[Contact]:
    """Hồ sơ đã có của người bình luận. ID ở bình luận có thể khác ID nhắn tin, nên tìm thêm qua bình luận cũ."""
    linked = select(Comment.contact_id).where(
        Comment.page_id == comment.page_id, Comment.from_id == comment.from_id, Comment.contact_id.is_not(None))
    return list(session.scalars(select(Contact).where(
        Contact.page_id == comment.page_id,
        (Contact.psid == comment.from_id) | Contact.id.in_(linked)))) if comment.from_id else []


def refused(session: Session, comment: Comment) -> bool:
    return any(c.opted_out_at for c in known_contacts(session, comment)) or bool(session.scalar(
        select(OptOut.id).where(OptOut.page_id == comment.page_id, OptOut.psid == comment.from_id)))


def reply(sessions: sessionmaker, settings, comment_pk: int, text: str, user_id: int | None,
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
        if refused(session, comment):
            return "Người này đã từ chối liên hệ."
        claimed = session.execute(update(Comment).where(Comment.id == comment_pk, Comment.status == "moi")
                                  .values(status="dang_gui", reply_text=body,
                                          auto_at=None if user_id else utcnow()))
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
    except PageRestrictedError as exc:  # chưa gửi: hết hạn chế thì nhân viên bấm lại được
        error, failed = str(exc), "moi"
        with sessions() as session:
            guard.pause_page(session, session.get(Page, session.get(Comment, comment_pk).page_id), error)
            session.commit()
    except SendError as exc:
        error = str(exc)

    try:
        _finish(sessions, comment_pk, user_id, error, failed, psid, mid, body)
    except IntegrityError:  # echo vừa tạo cùng liên hệ hoặc tin nhắn ở tiến trình khác: làm lại sẽ thấy
        _finish(sessions, comment_pk, user_id, error, failed, psid, mid, body)
    return error


def _finish(sessions, comment_pk, user_id, error, failed, psid, mid, body) -> None:
    with sessions() as session:
        comment = session.get(Comment, comment_pk)
        comment.status, comment.error = (failed, error) if error else ("da_gui", None)
        if not error:
            comment.private_replied_at = utcnow()
            if psid:
                _link_contact(session, comment, psid, mid, body, "page" if user_id else "agent")
        session.add(AuditLog(user_id=user_id, action="tra_loi_binh_luan" if user_id else "tu_nhan_binh_luan",
                             target=f"comment:{comment_pk}"))
        session.commit()


def leave(sessions: sessionmaker, comment_pk: int, note: str) -> None:
    """Để lại cho nhân viên ở trang Bình luận, kèm lý do."""
    with sessions() as session:
        comment = session.get(Comment, comment_pk)
        if comment.status == "moi":
            comment.error = note
        session.commit()


def hold_back(session: Session, settings, comment: Comment, page: Page) -> str | None:
    """Vì sao agent không tự nhắn; "" nghĩa là lặng lẽ bỏ (đã xử lý hoặc đã từ chối); None là được xét tiếp."""
    if comment.status != "moi":
        return ""
    if refused(session, comment):
        comment.status = "bo_qua"
        return ""
    guard.check_opt_outs(session, settings, page.id)  # ngay trước mỗi lần tự nhắn, nên không vượt ngưỡng được
    if not page.auto_comment or page.auto_send_paused:
        return "Page đang tắt tự nhắn."
    if not comment.from_id:
        return "Không rõ người bình luận."
    if known_contacts(session, comment):
        return "Người này đã có hội thoại với Page."
    if session.scalar(select(Comment.id).where(
            Comment.page_id == page.id, Comment.from_id == comment.from_id, Comment.id != comment.id,
            Comment.status.in_(("da_gui", "dang_gui", "loi_gui"))).limit(1)):
        return "Đã nhắn người này ở một bình luận khác."
    if opt_out_level(comment.text) or erase_request(comment.text):
        return "Có thể là từ chối hoặc yêu cầu xóa dữ liệu."
    if guard.sent_today(session, page.id) >= settings.comment_daily_limit:
        return f"Hôm nay agent đã tự nhắn đủ {settings.comment_daily_limit} người. Nhân viên trả lời giúp."
    return None


def auto_reply(sessions: sessionmaker, settings, brain, comment_pk: int, sender=send_private_reply) -> None:
    """Agent tự nhắn riêng. Lỗi tạm thời thì ném ra ngoài để thử lại."""
    with sessions() as session:
        comment = session.get(Comment, comment_pk)
        note = hold_back(session, settings, comment, session.get(Page, comment.page_id))
        text = comment.text
        session.commit()
    if note is not None:
        if note:
            leave(sessions, comment_pk, note)
        return
    if not text.strip():
        leave(sessions, comment_pk, "Bình luận không có chữ.")
        return
    intent = brain.read_comment(text)
    if intent.tieu_cuc or intent.muon_ban != "co" or intent.confidence < settings.auto_confidence:
        leave(sessions, comment_pk, "Có vẻ bực hoặc khiếu nại." if intent.tieu_cuc else
              "Không giống người muốn bán hàng." if intent.muon_ban == "khong" else "Không chắc có muốn bán hàng.")
        return
    with sessions() as session:  # trong lúc đọc, có thể đã có người bấm Dừng tự gửi hoặc xử lý tay
        comment = session.get(Comment, comment_pk)
        note = hold_back(session, settings, comment, session.get(Page, comment.page_id))
        session.commit()
    if note is not None:
        if note:
            leave(sessions, comment_pk, note)
        return
    error = reply(sessions, settings, comment_pk, settings.comment_auto_text, None, sender)
    if error:
        with sessions() as session:
            comment = session.get(Comment, comment_pk)
            if session.get(Page, comment.page_id).auto_send_paused:
                return  # Page vừa bị dừng: lý do đã ghi ở bình luận, không thử lại
            if comment.status == "moi":  # chắc chắn chưa đi
                raise TemporarySendError(error)


def run_job(sessions: sessionmaker, settings, brain, job_id: int, comment_pk: int, attempts: int,
            sender=send_private_reply) -> None:
    status, delay = "done", 0
    try:
        if attempts > 1:
            with sessions() as session:
                comment = session.get(Comment, comment_pk)
                if comment.status == "dang_gui":  # tiến trình chết giữa lúc gửi: không gửi lần hai
                    comment.status, comment.error = "loi_gui", UNSURE
                    session.commit()
        auto_reply(sessions, settings, brain, comment_pk, sender)
    except (AiTemporary, TemporarySendError) as exc:
        if attempts <= len(RETRY_DELAYS):
            status, delay = "pending", RETRY_DELAYS[attempts - 1]
        else:
            leave(sessions, comment_pk, f"Agent chưa nhắn được: {exc}")
    except AiUnavailable as exc:
        leave(sessions, comment_pk, f"Agent chưa đọc được: {exc}")
    except Exception as exc:
        log.error("Bình luận %s lỗi %s", comment_pk, type(exc).__name__)
        status = "failed"
        leave(sessions, comment_pk, "Agent gặp lỗi, cần người xử lý.")
    with sessions() as session:
        job = session.get(Job, job_id)
        job.status, job.run_at = status, utcnow() + timedelta(seconds=delay)
        session.commit()


def _link_contact(session: Session, comment: Comment, psid: str, mid: str, body: str,
                  sent_by: str) -> None:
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
                            sent_by=sent_by, created_at=utcnow()))
    conversation.last_message_at = utcnow()
    comment.contact_id = contact.id
