"""Số phễu gửi Hi1 Marketing Hub. Cách đếm: docs/quy-tac-so-lieu-hub.md."""

import hashlib
import hmac
import json
import logging
import time
from datetime import timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.meta.parse import clean_ref
from app.models import Contact, Setting, StageEvent, utcnow
from app.security import decrypt
from app.stages import FUNNEL

log = logging.getLogger("hi1.hub")
VIETNAM = timezone(timedelta(hours=7))
FIELDS = ("new_leads", "qualified", "interested", "handed_to_merchant", "opted_out")
SOURCES = ("messenger", "comment", "lead_ads")
MILESTONES = {"qualified": "du_dieu_kien", "interested": "muon_mo_shop",
              "handed_to_merchant": "da_chuyen_merchant"}
BATCH = 500
RETRY_AFTER = 3600


def _day(value) -> str:
    return value.astimezone(VIETNAM).date().isoformat()


def compute(session: Session, key: str = "") -> list[dict]:
    contacts = list(session.scalars(select(Contact).where(Contact.category == "nha_ban")))
    events: dict[int, list] = {}
    for event in session.scalars(select(StageEvent).order_by(StageEvent.at, StageEvent.id)):
        events.setdefault(event.contact_id, []).append(event)
    # Cùng SĐT là một người (nhắn hai Page, hoặc điền form rồi nhắn tin).
    people: dict[object, list[Contact]] = {}
    for contact in contacts:
        phone = decrypt(key, contact.phone_enc) if key and contact.phone_enc else None
        same = ("p", contact.person_key) if contact.person_key else phone or ("c", contact.id)
        people.setdefault(same, []).append(contact)

    rows: dict[tuple[str, str, str], dict] = {}
    for group in people.values():
        first = min(group, key=lambda c: (c.created_at, c.id))
        ref = clean_ref(first.first_cta_ref) or "organic"
        source = first.first_source if first.first_source in SOURCES else "other"
        days = {"new_leads": _day(first.created_at)}
        history = sorted((e for c in group for e in events.get(c.id, [])), key=lambda e: e.at)
        for field, stage in MILESTONES.items():
            reached = next((e for e in history if e.to_stage in FUNNEL[FUNNEL.index(stage):]), None)
            if reached:
                days[field] = _day(reached.at)
        opted = [c.opted_out_at for c in group if c.opted_out_at]
        if opted:
            days["opted_out"] = _day(min(opted))
        for field, date in days.items():
            row = rows.setdefault((date, ref, source), {
                "date": date, "cta_ref": ref, "source": source} | dict.fromkeys(FIELDS, 0))
            row[field] += 1
    return [rows[k] for k in sorted(rows)]


def signature(secret: str, body: bytes, timestamp: int) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def _state(session: Session) -> dict:
    row = session.get(Setting, "hub")
    return dict(row.value) if row else {}


def _save_state(session: Session, value: dict) -> None:
    row = session.get(Setting, "hub")
    if row:
        row.value = value
    else:
        session.add(Setting(key="hub", value=value))


def state(sessions: sessionmaker) -> dict:
    with sessions() as session:
        return _state(session)


def send(sessions: sessionmaker, settings, post=httpx.post) -> str:
    """Gửi toàn bộ số (Hub ghi đè theo khóa). Trả về "" hoặc lý do lỗi."""
    if not settings.hub_url or not settings.sellbird_funnel_secret:
        return "Chưa cấu hình HUB_URL và SELLBIRD_FUNNEL_SECRET."
    with sessions() as session:
        rows = compute(session, settings.encryption_key)
        previous = _state(session)
    keys = {(r["date"], r["cta_ref"], r["source"]) for r in rows}
    # Khóa đã gửi mà nay không còn số nào thì gửi số 0 để Hub ghi đè.
    rows += [{"date": d, "cta_ref": c, "source": s} | dict.fromkeys(FIELDS, 0)
             for d, c, s in previous.get("keys", []) if (d, c, s) not in keys]
    error = ""
    for start in range(0, len(rows), BATCH):
        body = json.dumps({"rows": rows[start:start + BATCH]}, ensure_ascii=False,
                          separators=(",", ":")).encode()
        headers = {"content-type": "application/json", "x-sellbird-signature":
                   signature(settings.sellbird_funnel_secret, body, int(time.time()))}
        try:
            response = post(f"{settings.hub_url.rstrip('/')}/api/seller-funnel", content=body,
                            headers=headers, timeout=30)
        except httpx.HTTPError as exc:
            error = f"Không kết nối được Hub ({type(exc).__name__})."
            break
        if not 200 <= response.status_code < 300:
            error = f"Hub trả lỗi {response.status_code}."
            break
    with sessions() as session:
        value = _state(session) | {"tried_at": time.time(), "result": error or f"Đã gửi {len(rows)} dòng.",
                                   "tried_on": _day(utcnow())}
        if not error:
            value |= {"ok_on": _day(utcnow()), "keys": sorted(list(k) for k in keys)}
        _save_state(session, value)
        session.commit()
    return error


def maybe_send(sessions: sessionmaker, settings, post=httpx.post) -> None:
    """Gọi từ worker: mỗi đêm một lần thành công; lỗi thì một giờ sau thử lại."""
    now = utcnow().astimezone(VIETNAM)
    if not settings.hub_url or now.hour < settings.hub_send_hour:
        return
    last = state(sessions)
    if last.get("ok_on") == now.date().isoformat() or time.time() - last.get("tried_at", 0) < RETRY_AFTER:
        return
    error = send(sessions, settings, post)
    if error:
        log.warning("Gửi Hub: %s", error)
