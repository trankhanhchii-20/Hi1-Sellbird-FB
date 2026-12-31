"""Bình luận, số liệu, mã CTA."""

from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import comments, hub, posts
from app.meta.parse import clean_ref
from app.models import AuditLog, Comment, CtaRef, Handoff, Page, User, utcnow
from app.web import INBOX_ROLES, check_csrf, csrf_token, inbox_user, overview_user, templates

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
        shown = posts.shown(session, [c.post_id for c, _ in rows])
    return templates.TemplateResponse(request, "comments.html", {
        "rows": rows, "posts": shown, "default_text": request.app.state.settings.comment_reply_text,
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


FUNNEL_FIELDS = ("new_leads", "qualified", "interested", "handed_to_merchant")
DAYS, BAR, LINE = 14, 120, 110  # số ngày; chiều cao cột và chiều dài thanh, tính bằng px


def _percent(part: int, whole: int) -> int:
    return round(100 * part / whole) if whole else 0


def charts(rows: list[dict], totals: dict, names: dict) -> dict:
    """Số đã tính sẵn cho hình vẽ: phễu, cột theo ngày, thanh theo chiến dịch."""
    top = max(totals["new_leads"], 1)
    steps, previous = [], None
    for field in FUNNEL_FIELDS:
        steps.append({"field": field, "value": totals[field], "half": round(48 * totals[field] / top, 1),
                      "rate": _percent(totals[field], previous) if previous is not None else None})
        previous = totals[field]
    today = utcnow().astimezone(hub.VIETNAM).date()
    days = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    daily = {}
    for field in ("new_leads", "handed_to_merchant"):
        values = [sum(r[field] for r in rows if r["date"] == day.isoformat()) for day in days]
        most = max(*values, 1)
        daily[field] = [{"day": f"{day:%d/%m}", "value": value, "px": round(BAR * value / most)}
                        for day, value in zip(days, values, strict=True)]
    groups: dict[str, dict] = {}
    for r in rows:
        group = groups.setdefault(r["cta_ref"], dict.fromkeys(FUNNEL_FIELDS, 0))
        for field in FUNNEL_FIELDS:
            group[field] += r[field]
    most = max([g["new_leads"] for g in groups.values()] + [1])
    campaigns = [{"ref": ref, "name": names.get(ref, ""), "px": round(LINE * g["new_leads"] / most),
                  "rate": _percent(g["handed_to_merchant"], g["new_leads"])} | g for ref, g in groups.items()]
    return {"steps": steps, "daily": daily, "campaigns": sorted(campaigns, key=lambda c: -c["new_leads"]),
            "refused": _percent(totals["opted_out"], totals["new_leads"])}


def ticket_load(session: Session) -> dict:
    """Phiếu đang ở đâu: chờ phân, và mỗi nhân viên Merchant đang giữ bao nhiêu."""
    taken = func.count(Handoff.accepted_at)
    rows = session.execute(select(User, func.count(Handoff.id), taken).join(Handoff, Handoff.assignee_id == User.id)
                           .group_by(User.id).order_by(func.count(Handoff.id).desc(), User.id)).all()
    free = session.scalar(select(func.count(Handoff.id)).where(
        Handoff.assignee_id.is_(None), Handoff.accepted_at.is_(None)))
    return {"free": free, "people": [{"name": u.name or u.email, "given": given, "taken": done, "open": given - done}
                                     for u, given, done in rows]}


@router.get("/so-lieu")
def numbers(request: Request, loi: str = "", user: User = Depends(overview_user)):
    state = request.app.state
    with state.sessions() as session:
        rows = hub.compute(session, state.settings.encryption_key)
        refs = list(session.scalars(select(CtaRef).order_by(CtaRef.id.desc())))
        pages = list(session.scalars(select(Page).order_by(Page.name)))
        work = ticket_load(session)
    totals = {field: sum(r[field] for r in rows) for field in hub.FIELDS}
    names = {r.ref: r.campaign for r in refs}
    return templates.TemplateResponse(request, "numbers.html", {
        "can_edit": user.role in INBOX_ROLES, "work": work,
        "rows": rows[::-1][:200], "totals": totals, "charts": charts(rows, totals, names),
        "fields": hub.FIELDS, "refs": refs, "pages": pages,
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
