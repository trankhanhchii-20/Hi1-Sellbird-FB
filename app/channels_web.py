"""Bình luận, số liệu, mã CTA."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import comments, hub
from app.meta.parse import clean_ref
from app.models import AuditLog, Comment, CtaRef, Page, User, utcnow
from app.web import check_csrf, csrf_token, inbox_user, templates

router = APIRouter()


def _go(path: str, error: str = "") -> RedirectResponse:
    return RedirectResponse(path + (f"?{urlencode({'loi': error})}" if error else ""), status_code=303)


@router.get("/binh-luan")
def comment_list(request: Request, loi: str = "", user: User = Depends(inbox_user)):
    since = utcnow() - comments.REPLY_WINDOW
    with request.app.state.sessions() as session:
        rows = list(session.execute(
            select(Comment, Page.name).join(Page, Page.id == Comment.page_id)
            .where(Comment.status.in_(("moi", "loi_gui")), Comment.created_at > since)
            .order_by(Comment.created_at).limit(100)))
    return templates.TemplateResponse(request, "comments.html", {
        "rows": rows, "default_text": request.app.state.settings.comment_reply_text,
        "error": loi[:200], "csrf": csrf_token(request)})


@router.post("/binh-luan/{comment_pk}")
def comment_action(request: Request, comment_pk: int, action: str = Form(""), text: str = Form(""),
                   csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    state = request.app.state
    error = ""
    if action == "gui":
        error = comments.reply(state.sessions, state.settings, comment_pk, text.replace("\r\n", "\n"),
                               user.id, sender=state.private_sender)
    else:
        with state.sessions() as session:
            comment = session.get(Comment, comment_pk)
            if comment and comment.status in ("moi", "loi_gui"):
                comment.status = "bo_qua"
                session.add(AuditLog(user_id=user.id, action="bo_binh_luan", target=f"comment:{comment_pk}"))
                session.commit()
    return _go("/binh-luan", error)


@router.get("/so-lieu")
def numbers(request: Request, loi: str = "", user: User = Depends(inbox_user)):
    state = request.app.state
    with state.sessions() as session:
        rows = hub.compute(session, state.settings.encryption_key)
        refs = list(session.scalars(select(CtaRef).order_by(CtaRef.id.desc())))
        pages = list(session.scalars(select(Page).order_by(Page.name)))
    totals = {field: sum(r[field] for r in rows) for field in hub.FIELDS}
    return templates.TemplateResponse(request, "numbers.html", {
        "rows": rows[::-1][:200], "totals": totals, "fields": hub.FIELDS, "refs": refs, "pages": pages,
        "hub": hub.state(state.sessions), "error": loi[:200], "csrf": csrf_token(request)})


@router.post("/so-lieu/gui")
def resend(request: Request, csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    state = request.app.state
    error = hub.send(state.sessions, state.settings, post=state.hub_post)
    with state.sessions() as session:
        session.add(AuditLog(user_id=user.id, action="gui_hub", target=error))
        session.commit()
    return _go("/so-lieu", error)


@router.post("/so-lieu/ma-cta")
def add_ref(request: Request, ref: str = Form(""), campaign: str = Form(""), csrf: str = Form(""),
            user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    code = clean_ref(ref)
    if not code or code == "organic":
        return _go("/so-lieu", "Mã gồm 4 đến 40 ký tự a-z, 0-9, gạch ngang, gạch dưới.")
    with request.app.state.sessions() as session:
        if session.scalar(select(CtaRef.id).where(CtaRef.ref == code)):
            return _go("/so-lieu", "Mã này đã có.")
        session.add(CtaRef(ref=code, campaign=campaign.strip()[:200]))
        session.add(AuditLog(user_id=user.id, action="them_ma_cta", target=code))
        session.commit()
    return _go("/so-lieu")
