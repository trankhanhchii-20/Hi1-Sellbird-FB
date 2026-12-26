"""Lưu token của một Page. Dùng chung cho lệnh add-page và nút Kết nối Page."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Page, WebhookEvent
from app.security import encrypt


def save_page(session: Session, fb_page_id: str, name: str, token: str, key: str) -> Page:
    """Page mới mặc định duyệt tất cả, mọi công tắc tự gửi đều tắt. Page cũ giữ nguyên thiết lập."""
    row = session.scalar(select(Page).where(Page.fb_page_id == fb_page_id)) or Page(fb_page_id=fb_page_id)
    row.name = name
    if token:
        row.token_enc = encrypt(key, token)
    session.add(row)
    # Sự kiện tới trước khi khai báo Page: xử lý lại.
    session.execute(update(WebhookEvent).where(
        WebhookEvent.fb_page_id == fb_page_id, WebhookEvent.status == "ignored",
        WebhookEvent.payload.is_not(None)).values(status="pending", attempts=0))
    return row
