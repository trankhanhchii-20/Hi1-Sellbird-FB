"""Đọc bù tin bị lỡ: máy chủ tắt thì webhook mất, nên khi chạy lại app tự đọc hộp thư của Page.

Chỉ dùng Conversations API chính thức bằng token của chính Page. Tin còn thiếu được xếp vào cùng hàng đợi với
webhook nên mọi luật (Dừng, xóa dữ liệu, 24 giờ, chống spam) giữ nguyên. Không ghi nội dung tin vào log.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.ingest import enqueue
from app.meta.connect import GRAPH, ConnectError, _call, subscribe
from app.models import Contact, Conversation, Draft, Message, Page, Setting, WebhookEvent, utcnow
from app.security import decrypt

log = logging.getLogger("hi1.catchup")
FIELDS = "updated_time,messages.limit(20){id,created_time,from,to,message}"  # Meta chỉ cho xem 20 tin mới nhất
MAX_PAGES = 20
SETTLE = timedelta(minutes=2)  # tin vừa tới: chờ webhook, khỏi giành nhau
OVERLAP = timedelta(minutes=10)
FIRST_LOOK = timedelta(hours=24)
FARTHEST = timedelta(days=7)
SAME_TEXT = timedelta(seconds=30)  # cùng người, cùng chữ, sát giờ: coi là một tin dù mã khác nhau
LONG_GAP = timedelta(minutes=30)  # Meta ngừng gửi webhook sau khoảng 1 giờ gọi hỏng
NO_TEXT = "[Tin không có chữ: mở Page để xem]"


@dataclass
class Found:
    read: int = 0
    by_id: int = 0
    by_text: int = 0
    missing: int = 0


def _time(value) -> datetime | None:
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def read(client: httpx.Client, settings, page_id: str, token: str, since: datetime) -> list[dict]:
    """Các tin từ `since`, cũ trước mới sau."""
    out, params = [], {"platform": "messenger", "fields": FIELDS, "limit": 25}
    for _ in range(MAX_PAGES):
        data = _call(client, "GET", f"{GRAPH}/{settings.graph_version}/{page_id}/conversations", params=params,
                     headers={"Authorization": f"Bearer {token}"})
        threads = data.get("data") or []
        fresh = [t for t in threads if (_time(t.get("updated_time")) or since) >= since]
        for thread in fresh:
            for message in (thread.get("messages") or {}).get("data") or []:
                at = _time(message.get("created_time"))
                if message.get("id") and at and at >= since:
                    out.append(message | {"at": at})
        paging = data.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not fresh or not paging.get("next") or not after:
            break
        params = params | {"after": after}
    return sorted(out, key=lambda m: m["at"])


def _event(session: Session, page: Page, message: dict, found: Found) -> dict | None:
    """Sự kiện giống webhook cho một tin còn thiếu; None khi đã có."""
    found.read += 1
    mid, text, at = str(message["id"]), str(message.get("message") or ""), message["at"]
    if (session.scalar(select(WebhookEvent.id).where(WebhookEvent.dedupe_key == f"mid:{mid}"))
            or session.scalar(select(Message.id).where(Message.mid == mid))):
        found.by_id += 1
        return None
    author = str((message.get("from") or {}).get("id") or "")
    others = [str(p.get("id") or "") for p in (message.get("to") or {}).get("data") or []]
    outbound = author == page.fb_page_id
    psid = next((p for p in others if p and p != page.fb_page_id), "") if outbound else author
    if not psid:
        return None
    mine = (select(Message.id).join(Conversation, Message.conversation_id == Conversation.id)
            .join(Contact, Conversation.contact_id == Contact.id)
            .where(Contact.page_id == page.id, Contact.psid == psid,
                   Message.direction == ("out" if outbound else "in"),
                   Message.created_at.between(at - SAME_TEXT, at + SAME_TEXT)))
    if session.scalar((mine.where(Message.text == text) if text else mine).limit(1)):
        found.by_text += 1
        return None
    found.missing += 1
    body = {"mid": mid, "text": text or NO_TEXT}
    if outbound:
        body["is_echo"] = True
    else:
        button = _button(session, page, psid, text)
        if button:
            body["quick_reply"] = {"payload": button}
    sender, recipient = (page.fb_page_id, psid) if outbound else (psid, page.fb_page_id)
    return {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": int(at.timestamp() * 1000),
            "message": body, "recovered": "xem" if not text else "co"}


def _button(session: Session, page: Page, psid: str, text: str) -> str:
    """Meta chỉ trả chữ trên nút khách bấm; tìm lại mã nút từ tin gần nhất có nút."""
    draft = session.scalar(
        select(Draft).join(Conversation, Draft.conversation_id == Conversation.id)
        .join(Contact, Conversation.contact_id == Contact.id)
        .where(Contact.page_id == page.id, Contact.psid == psid, Draft.status == "da_gui")
        .order_by(Draft.id.desc()).limit(1))
    return next((payload for title, payload in (draft.quick_replies if draft else [])
                 if title[:20] == text and payload != "user_phone_number"), "")


def check_page(sessions: sessionmaker, settings, client: httpx.Client, page_id: int, write: bool = True) -> Found:
    """Đọc một Page và xếp tin còn thiếu vào hàng đợi. write=False thì chỉ đếm."""
    started, found = utcnow(), Found()
    with sessions() as session:
        page = session.get(Page, page_id)
        token = decrypt(settings.encryption_key, page.token_enc)
        state = session.get(Setting, f"doc_bu:{page_id}")
        last = datetime.fromtimestamp(state.value["at"], started.tzinfo) if state and state.value.get("at") else None
        # Tin của người đã xóa dữ liệu không được quay lại: không đọc gì trước lần xóa gần nhất.
        erased = session.scalar(select(func.max(Contact.erased_at)).where(Contact.page_id == page_id))
    since = max(started - FARTHEST, last - OVERLAP if last else started - FIRST_LOOK, *([erased] if erased else []))
    if write and last and started - last > LONG_GAP:
        subscribe(client, settings, page.fb_page_id, token)
    messages = read(client, settings, page.fb_page_id, token, since)
    with sessions() as session:
        page = session.get(Page, page_id)
        events = [e for e in (_event(session, page, m, found) for m in messages if m["at"] <= started - SETTLE) if e]
        if write:
            if events:
                enqueue(session, {"object": "page", "entry": [{"id": page.fb_page_id, "messaging": events}]})
            session.merge(Setting(key=f"doc_bu:{page_id}", value={
                "at": started.timestamp(), "error": "", "missing": found.missing}))
            session.commit()
    if found.missing or not last:
        log.info("Đọc bù Page %s: đọc %s tin, đã có %s theo mã, %s theo chữ, lấy lại %s",
                 page_id, found.read, found.by_id, found.by_text, found.missing)
    return found


class Catchup:
    def __init__(self, sessions: sessionmaker, settings, client: httpx.Client | None = None):
        self.sessions, self.settings, self.client = sessions, settings, client
        self.next = 0.0

    def step(self) -> None:
        if not self.settings.catchup_minutes or time.monotonic() < self.next:
            return
        with self.sessions() as session:
            if session.scalar(select(WebhookEvent.id).where(WebhookEvent.status == "pending").limit(1)):
                return  # ghi hết tin đã nhận trước, phút sau đọc bù
            pages = list(session.scalars(select(Page.id).where(Page.token_enc.is_not(None))))
        self.next = time.monotonic() + self.settings.catchup_minutes * 60
        client = self.client or httpx.Client(timeout=15)
        try:
            for page_id in pages:
                try:
                    check_page(self.sessions, self.settings, client, page_id)
                except ConnectError as exc:
                    self._failed(page_id, str(exc))
        finally:
            if client is not self.client:
                client.close()

    def _failed(self, page_id: int, error: str) -> None:
        """Giữ mốc đọc cũ để lần sau đọc lại đủ."""
        with self.sessions() as session:
            row = session.get(Setting, f"doc_bu:{page_id}")
            old = row.value if row else {}
            if old.get("error") != error:
                log.warning("Đọc bù Page %s chưa được: %s", page_id, error)
            session.merge(Setting(key=f"doc_bu:{page_id}", value=old | {"error": error}))
            session.commit()


def status(session: Session, page_id: int) -> dict:
    row = session.get(Setting, f"doc_bu:{page_id}")
    return row.value if row else {}
