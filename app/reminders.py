"""Nhà bán im lặng: soạn một tin nhắc chờ duyệt; hết cửa sổ mà đã đồng ý cho gọi thì tạo việc gọi điện."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import flow, handoff, outbox
from app.meta.send import send_text
from app.models import Contact, Conversation, Draft, Message, Page, utcnow

WINDOW_HOURS = 24
REMIND_STAGES = ("moi", "dang_tu_van", "du_dieu_kien")
CALL_STAGES = (*REMIND_STAGES, "muon_mo_shop")


def _silent(session: Session, conversation_id: int) -> bool:
    """Tin cuối là của Hi1 và không còn bản soạn nào chờ."""
    last = session.scalar(select(Message.direction).where(Message.conversation_id == conversation_id)
                          .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    waiting = session.scalar(select(Draft.id).where(
        Draft.conversation_id == conversation_id, Draft.status.in_(("cho_duyet", "dang_gui"))).limit(1))
    return last == "out" and not waiting


def _candidates(session: Session, stages: tuple, *where, categories: tuple = ("nha_ban",)):
    return session.execute(
        select(Contact, Conversation).join(Conversation, Conversation.contact_id == Contact.id)
        .where(Contact.category.in_(categories), Contact.stage.in_(stages), Contact.opted_out_at.is_(None),
               Contact.erased_at.is_(None), Conversation.handled_by != "merchant", *where)
        .with_for_update(skip_locked=True)).all()


def run(sessions: sessionmaker, settings, now=None, sender=send_text) -> None:
    now = now or utcnow()
    automatic = []
    with sessions() as session:
        # Tin nhắc chưa kịp duyệt mà đã hết cửa sổ thì bỏ.
        for draft, conversation in session.execute(
                select(Draft, Conversation).join(Conversation, Conversation.id == Draft.conversation_id)
                .where(Draft.kind == "nhac", Draft.status == "cho_duyet",
                       Conversation.window_expires_at <= now)).all():
            draft.status, conversation.needs_human, conversation.note = "thay_the", False, ""
        session.flush()

        due = now + timedelta(hours=WINDOW_HOURS - settings.reminder_after_hours)
        for contact, conversation in _candidates(
                session, REMIND_STAGES, Contact.reminded_at.is_(None),
                Conversation.window_expires_at > now, Conversation.window_expires_at <= due,
                categories=("nha_ban", "chua_phan_loai")):
            page = session.get(Page, contact.page_id)
            facts = contact.facts or {}
            in_flow = page.auto_flow and not page.auto_send_paused and not facts.get("flow_off") and facts.get("asked")
            wanted = (contact.category == "nha_ban" or in_flow) and not facts.get("yeu_cau_xoa")
            if not wanted or not _silent(session, conversation.id):
                continue
            slot = flow.missing(contact) if in_flow else None
            if slot:  # trong phễu: tự nhắc đúng điều còn thiếu
                script = flow.load(settings.flow_path)
                question, buttons = flow.question(script, settings, slot, facts)
                draft = Draft(conversation_id=conversation.id, kind="kich_ban", quick_replies=buttons,
                              text=f"{script['nhac']}\n\n{question}", reason="Tự nhắc một lần.",
                              needs_human=False)
                session.add(draft)
                session.flush()
                contact.reminded_at = now
                automatic.append(draft.id)
                continue
            session.add(Draft(conversation_id=conversation.id, kind="nhac", text=settings.reminder_text,
                              reason="Nhà bán im lặng. Chỉ nhắc một lần.", needs_human=True))
            contact.reminded_at = now
            conversation.needs_human = True
            conversation.note = "Im lặng: duyệt tin nhắc trước khi hết cửa sổ 24 giờ."
        session.flush()

        for contact, conversation in _candidates(
                session, CALL_STAGES, Contact.call_task_at.is_(None), Contact.consent_at.is_not(None),
                Contact.phone_enc.is_not(None), Conversation.window_expires_at <= now):
            if not _silent(session, conversation.id) or handoff.open_ticket(session, contact):
                continue  # đã có phiếu thì Merchant gọi, không giao thêm cho người khác
            contact.call_task_at = now
            conversation.needs_human = True
            conversation.note = "Im lặng, đã hết cửa sổ: gọi điện (nhà bán đã đồng ý)."
        session.commit()
    for draft_id in automatic:
        error = outbox.deliver(sessions, settings, draft_id, sender=sender)
        if error not in ("", outbox.SUPERSEDED, outbox.RETRYING):
            with sessions() as session:
                conversation = session.get(Conversation, session.get(Draft, draft_id).conversation_id)
                conversation.needs_human, conversation.note = True, f"Tin nhắc chưa gửi được: {error}"
                session.commit()
