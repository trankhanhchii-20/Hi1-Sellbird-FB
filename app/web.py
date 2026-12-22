"""Giao diện nhân viên: đăng nhập và Hộp thư chỉ đọc."""

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.models import (
    CATEGORY_LABELS,
    STAGES,
    AuditLog,
    Contact,
    Conversation,
    Message,
    Page,
    User,
    utcnow,
)
from app.security import check_password, hash_password

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
VIETNAM = timezone(timedelta(hours=7))
INBOX_ROLES = ("seller_dev", "admin")
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def local_time(value: datetime | None) -> str:
    return value.astimezone(VIETNAM).strftime("%d/%m %H:%M") if value else ""


def window_left(expires: datetime | None, now: datetime | None = None) -> tuple[str, str]:
    """(nhãn, mức) của đồng hồ cửa sổ 24 giờ. Mức: ok | sap_het | het."""
    seconds = (expires - (now or utcnow())).total_seconds() if expires else 0
    if seconds <= 0:
        return "Hết cửa sổ", "het"
    hours, minutes = int(seconds // 3600), int(seconds % 3600 // 60)
    return f"Còn {hours}g {minutes:02d}p", "sap_het" if seconds < 4 * 3600 else "ok"


templates.env.filters["gio"] = local_time


def csrf_token(request: Request) -> str:
    return request.session.setdefault("csrf", secrets.token_urlsafe(32))


def check_csrf(request: Request, token: str) -> None:
    expected = request.session.get("csrf", "")
    if not expected or not hmac.compare_digest(expected.encode(), token.encode()):
        raise HTTPException(403, "Phiên đã hết hạn, hãy tải lại trang.")


class NeedLogin(Exception):
    pass


def current_user(request: Request) -> User:
    uid = request.session.get("uid")
    if uid:
        with request.app.state.sessions() as session:
            user = session.get(User, uid)
            if user and user.active:
                return user
    raise NeedLogin


def inbox_user(user: User = Depends(current_user)) -> User:
    if user.role not in INBOX_ROLES:
        raise HTTPException(403, "Tài khoản này không xem được Hộp thư.")
    return user


@router.get("/dang-nhap")
def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"csrf": csrf_token(request), "error": ""})


@router.post("/dang-nhap")
def login(request: Request, email: str = Form(""), password: str = Form(""), csrf: str = Form("")):
    check_csrf(request, csrf)
    email = email.strip().lower()
    limiter = request.app.state.limiter
    key = f"{email}|{request.client.host if request.client else ''}"

    def refuse(message: str, status: int):
        return templates.TemplateResponse(
            request, "login.html", {"csrf": csrf_token(request), "error": message}, status_code=status)

    if limiter.blocked(key):
        return refuse("Sai quá nhiều lần. Thử lại sau 15 phút.", 429)
    with request.app.state.sessions() as session:
        user = session.scalar(select(User).where(User.email == email))
        # Luôn băm một lần để thời gian phản hồi không lộ email nào tồn tại.
        ok = check_password(password, user.password_hash if user else _DUMMY_HASH)
        if not (ok and user and user.active):
            limiter.fail(key)
            return refuse("Sai email hoặc mật khẩu.", 401)
        session.add(AuditLog(user_id=user.id, action="dang_nhap"))
        session.commit()
    request.session.clear()
    request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)


@router.post("/dang-xuat")
def logout(request: Request, csrf: str = Form("")):
    check_csrf(request, csrf)
    request.session.clear()
    return RedirectResponse("/dang-nhap", status_code=303)


@router.get("/")
def inbox(request: Request, page: str = "", stage: str = "", hoi_thoai: str = "",
          user: User = Depends(inbox_user)):
    page_id = int(page) if page.isdecimal() else None
    selected_id = int(hoi_thoai) if hoi_thoai.isdecimal() else None
    with request.app.state.sessions() as session:
        query = (select(Conversation, Contact, Page)
                 .join(Contact, Conversation.contact_id == Contact.id)
                 .join(Page, Contact.page_id == Page.id))
        if page_id:
            query = query.where(Page.id == page_id)
        if stage in STAGES:
            query = query.where(Contact.stage == stage)
        rows = []
        for conv, contact, fb_page in session.execute(
                query.order_by(Conversation.last_message_at.desc().nulls_last()).limit(200)):
            last = session.scalar(select(Message.text).where(Message.conversation_id == conv.id)
                                  .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
            rows.append(_row(conv, contact, fb_page, last or ""))
        selected, messages = None, []
        if selected_id:
            found = session.execute(
                select(Conversation, Contact, Page)
                .join(Contact, Conversation.contact_id == Contact.id)
                .join(Page, Contact.page_id == Page.id)
                .where(Conversation.id == selected_id)).first()
            if found:
                selected = _row(*found, "")
                messages = list(session.scalars(
                    select(Message).where(Message.conversation_id == selected_id)
                    .order_by(Message.created_at.desc(), Message.id.desc()).limit(200)))[::-1]
        pages = list(session.scalars(select(Page).order_by(Page.name)))
    return templates.TemplateResponse(request, "inbox.html", {
        "user": user, "rows": rows, "pages": pages, "stages": STAGES, "page_id": page_id,
        "stage": stage if stage in STAGES else "", "selected": selected, "messages": messages,
        "csrf": csrf_token(request),
    })


def _row(conv: Conversation, contact: Contact, page: Page, last: str) -> dict:
    label, level = window_left(conv.window_expires_at)
    return {
        "id": conv.id,
        "name": contact.name or f"Khách …{contact.psid[-4:]}",
        "page": page.name,
        "category": CATEGORY_LABELS.get(contact.category, contact.category),
        "stage": STAGES.get(contact.stage, contact.stage),
        "cta": contact.first_cta_ref,
        "at": conv.last_message_at,
        "last": last[:90],
        "window": label,
        "level": level,
    }
