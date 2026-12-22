"""Lead Ads: lấy nội dung form từ Graph API. Người điền form chưa nhắn Page nên chỉ gọi điện được."""

import logging
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Contact, Conversation, Job, Message, Page, StageEvent, utcnow
from app.security import decrypt, encrypt
from app.textutil import find_phone

log = logging.getLogger("hi1.leads")
MAX_ATTEMPTS = 5


def fetch_lead(graph_version: str, token: str, leadgen_id: str, get=httpx.get) -> dict:
    response = get(f"https://graph.facebook.com/{graph_version}/{leadgen_id}",
                   headers={"Authorization": f"Bearer {token}"}, timeout=20)
    data = response.json()
    if response.status_code != 200 or "field_data" not in data:
        raise ValueError("Meta không trả nội dung lead")
    return data


def save(session: Session, page: Page, leadgen_id: str, data: dict, key: str) -> None:
    psid = f"lead:{leadgen_id}"
    if session.scalar(select(Contact.id).where(Contact.page_id == page.id, Contact.psid == psid)):
        return
    fields = {str(f.get("name")): ", ".join(str(v) for v in f.get("values") or [])[:500]
              for f in data.get("field_data") or []}
    phone = find_phone(fields.get("phone_number", ""))
    # Form Lead Ads của Hi1 dùng để tuyển nhà bán; nhân viên đổi phân loại nếu không đúng.
    contact = Contact(page_id=page.id, psid=psid, first_source="lead_ads", category="nha_ban",
                      name=fields.get("full_name") or None,
                      phone_enc=encrypt(key, phone) if phone and key else None)
    session.add(contact)
    session.flush()
    session.add(StageEvent(contact_id=contact.id, to_stage="moi", actor="he_thong"))
    conversation = Conversation(contact_id=contact.id, needs_human=True, last_message_at=utcnow(),
                                note="Lead Ads: liên hệ bằng điện thoại, không nhắn Messenger được.")
    session.add(conversation)
    session.flush()
    answers = [f"{k}: {v}" for k, v in fields.items() if k not in ("phone_number", "email", "full_name")]
    session.add(Message(conversation_id=conversation.id, mid=psid, direction="in", sent_by="nha_ban",
                        text="[Form Lead Ads] " + "; ".join(answers), created_at=utcnow()))


def run_job(sessions: sessionmaker, settings, job_id: int, payload: dict, fetch=fetch_lead) -> None:
    try:
        with sessions() as session:
            page = session.get(Page, payload["page_id"])
            token = decrypt(settings.encryption_key, page.token_enc)
        data = fetch(settings.graph_version, token, payload["leadgen_id"])
        with sessions() as session:
            save(session, page, payload["leadgen_id"], data, settings.encryption_key)
            session.get(Job, job_id).status = "done"
            session.commit()
    except Exception as exc:
        log.warning("Lấy lead lỗi %s", type(exc).__name__)
        with sessions() as session:
            job = session.get(Job, job_id)
            if job.attempts >= MAX_ATTEMPTS:
                job.status = "failed"
            else:
                job.status, job.run_at = "pending", utcnow() + timedelta(minutes=5 * job.attempts)
            session.commit()
