"""Mục Kiểm tra: Page, Zalo và các việc lỗi. Sub-admin và Quản trị xem, gửi thử Zalo; không đổi được gì."""

from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import catchup, health, zalo_bot
from app.models import AuditLog, Contact, Conversation, Draft, Handoff, Page, User, utcnow
from app.staff_web import recent, try_zalo
from app.web import check_csrf, checker_user, csrf_token, templates

router = APIRouter()
DAYS = 7


@router.get("/kiem-tra")
def overview(request: Request, loi: str = "", xong: str = "", user: User = Depends(checker_user)):
    state, since = request.app.state, utcnow() - timedelta(days=DAYS)
    with state.sessions() as session:
        pages = [{"p": p, "caught": catchup.status(session, p.id) or {}}
                 for p in session.scalars(select(Page).order_by(Page.name))]
        people = list(session.scalars(select(User).where(User.active).order_by(User.role, User.email)))
        failed = session.execute(
            select(Draft, Contact).join(Conversation, Conversation.id == Draft.conversation_id)
            .join(Contact, Contact.id == Conversation.contact_id)
            .where(Draft.status == "loi_gui", Draft.created_at > since, Contact.erased_at.is_(None))
            .order_by(Draft.id.desc()).limit(20)).all()
        untold = list(session.scalars(select(Handoff).where(Handoff.notified_at.is_(None), Handoff.created_at > since)
                                      .order_by(Handoff.id.desc()).limit(20)))
        alarms = health.problems(session)
    return templates.TemplateResponse(request, "check.html", {
        "pages": pages, "people": people, "alarms": alarms, "untold": untold,
        "failed": [{"d": d, "name": c.name or f"Khách …{c.psid[-4:]}"} for d, c in failed],
        "zalo_ready": bool(zalo_bot.current(state.sessions, state.settings).zalo_bot_token),
        "zalo_ok": state.zalo_ok, "chats": recent(state),
        "days": DAYS, "csrf": csrf_token(request), "error": loi[:300], "done": xong[:300]})


@router.post("/kiem-tra/thu-zalo/{person_id}")
def test_zalo(request: Request, person_id: int, csrf: str = Form(""), user: User = Depends(checker_user)):
    check_csrf(request, csrf)
    with request.app.state.sessions() as session:
        person = session.get(User, person_id)
        if person is None or not person.active:
            raise HTTPException(404)
        message = try_zalo(request.app.state, person)
        session.add(AuditLog(user_id=user.id, action="thu_zalo", target=f"user:{person_id}"))
        session.commit()
    return RedirectResponse(f"/kiem-tra?{urlencode(message)}", status_code=303)
