"""Nội dung bài của Page, để nhân viên thấy người ta bình luận dưới bài nào. Chỉ đọc, bằng token của chính Page."""

import logging
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.comments import REPLY_WINDOW
from app.meta.connect import GRAPH, ConnectError, _call
from app.models import Comment, Page, Setting, utcnow
from app.security import decrypt

log = logging.getLogger("hi1.posts")
KEY = "bai:"
OPEN = ("moi", "loi_gui")
MAX_CHARS = 600
RETRY = timedelta(hours=1)  # bài đọc lỗi, ví dụ chưa được cấp quyền pages_read_engagement
PER_STEP = 10


def step(sessions: sessionmaker, settings, client: httpx.Client | None = None) -> None:
    """Đọc các bài còn thiếu của bình luận đang chờ nhân viên."""
    if not settings.show_posts:
        return
    now = utcnow()
    with sessions() as session:
        rows = session.execute(
            select(Comment.post_id, Page.fb_page_id, Page.token_enc).join(Page, Page.id == Comment.page_id)
            .where(Comment.status.in_(OPEN), Comment.post_id != "", Comment.created_at > now - REPLY_WINDOW,
                   Page.token_enc.is_not(None)).distinct()).all()
        have = {s.key: s.value for s in session.scalars(
            select(Setting).where(Setting.key.in_([KEY + r.post_id for r in rows])))}
    due = [r for r in rows if (old := have.get(KEY + r.post_id)) is None
           or old.get("error") and now.timestamp() - old["at"] > RETRY.total_seconds()]
    if not due:
        return
    http = client or httpx.Client(timeout=15)
    try:
        for post_id, page_id, token_enc in due[:PER_STEP]:
            value = _read(http, settings, post_id, page_id, decrypt(settings.encryption_key, token_enc))
            with sessions() as session:
                session.merge(Setting(key=KEY + post_id, value=value | {"at": now.timestamp()}))
                session.commit()
    finally:
        if http is not client:
            http.close()


def _read(client: httpx.Client, settings, post_id: str, page_id: str, token: str) -> dict:
    try:
        data = _call(client, "GET", f"{GRAPH}/{settings.graph_version}/{post_id}",
                     params={"fields": "message,permalink_url,from"}, headers={"Authorization": f"Bearer {token}"})
    except ConnectError as exc:
        log.warning("Chưa đọc được một bài của Page: %s", exc)
        return {"error": str(exc)}
    if str((data.get("from") or {}).get("id") or "") != page_id:
        return {}  # bài người khác đăng lên Page: không lưu
    link = str(data.get("permalink_url") or "")
    return {"text": str(data.get("message") or "")[:MAX_CHARS],
            "link": link if link.startswith("https://www.facebook.com/") else ""}


def shown(session: Session, post_ids) -> dict[str, dict]:
    """{post_id: {text, link}} của các bài đã đọc được."""
    keys = [KEY + p for p in set(post_ids) if p]
    return {s.key.removeprefix(KEY): s.value for s in session.scalars(select(Setting).where(Setting.key.in_(keys)))
            if s.value.get("text") or s.value.get("link")}
