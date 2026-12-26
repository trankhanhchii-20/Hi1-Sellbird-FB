"""Nút Kết nối Page: đăng nhập Facebook, chọn Page, lưu token, đăng ký webhook. Chỉ admin."""

import hmac
import secrets
import time
from urllib.parse import urlencode, urlsplit

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import flow
from app.meta import connect
from app.meta.send import SendError, setup_messenger
from app.models import AuditLog, Page, User
from app.pages import save_page
from app.security import decrypt, encrypt
from app.web import check_csrf, csrf_token, current_user, templates

router = APIRouter()
CHOOSE_SECONDS = 600  # thời gian chọn Page sau khi đăng nhập Facebook


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Chỉ admin được kết nối Page.")
    return user


def missing(settings) -> list[str]:
    """Mục cấu hình còn thiếu để dùng nút Kết nối Page."""
    names = [name for name, value in (
        ("META_APP_ID", settings.meta_app_id), ("META_APP_SECRET", settings.meta_app_secret),
        ("ENCRYPTION_KEY", settings.encryption_key), ("PUBLIC_URL", settings.public_url)) if not value]
    if settings.public_url:
        parts = urlsplit(settings.public_url)
        if parts.scheme != "https" and parts.hostname != "localhost":
            names.append("PUBLIC_URL phải là https")
    return names


def _redirect_uri(settings) -> str:
    return settings.public_url.rstrip("/") + "/ket-noi-page/ve"


def _back(**notes: str) -> RedirectResponse:
    return RedirectResponse("/thiet-lap?" + urlencode({k: v for k, v in notes.items() if v}), status_code=303)


def _saved_token(request: Request) -> str | None:
    saved = request.session.get("fb_login") or {}
    if time.time() - saved.get("at", 0) > CHOOSE_SECONDS:
        return None
    try:
        return decrypt(request.app.state.settings.encryption_key, saved.get("token", ""))
    except InvalidToken:
        return None


@router.get("/ket-noi-page")
def start(request: Request, user: User = Depends(admin_user)):
    settings = request.app.state.settings
    if lacking := missing(settings):
        return _back(loi="Chưa kết nối được, cấu hình máy chủ còn thiếu: " + ", ".join(lacking) + ".")
    state = request.session["fb_state"] = secrets.token_urlsafe(32)
    return RedirectResponse(connect.login_url(settings, _redirect_uri(settings), state), status_code=303)


@router.get("/ket-noi-page/ve")
def returned(request: Request, state: str = "", code: str = "", error: str = "",
             user: User = Depends(admin_user)):
    settings = request.app.state.settings
    expected = request.session.pop("fb_state", "")
    if not expected or not hmac.compare_digest(expected.encode(), state.encode()):
        return _back(loi="Phiên đăng nhập Facebook không khớp. Bấm Kết nối Page lại.")
    if error or not code:
        return _back(loi="Bạn chưa cấp quyền trên Facebook, nên chưa kết nối Page nào.")
    try:
        token = connect.user_token(request.app.state.graph, settings, _redirect_uri(settings), code)
    except connect.ConnectError as exc:
        return _back(loi=str(exc))
    # Cookie phiên chỉ được ký chứ không giấu nội dung, nên phải mã hóa token.
    request.session["fb_login"] = {"token": encrypt(settings.encryption_key, token), "at": int(time.time())}
    return RedirectResponse("/ket-noi-page/chon", status_code=303)


@router.get("/ket-noi-page/chon")
def choose(request: Request, user: User = Depends(admin_user)):
    state = request.app.state
    token = _saved_token(request)
    if token is None:
        return _back(loi="Quá thời gian chọn Page. Bấm Kết nối Page lại.")
    try:
        pages = connect.list_pages(state.graph, state.settings, token)
    except connect.ConnectError as exc:
        return _back(loi=str(exc))
    with state.sessions() as session:
        known = set(session.scalars(select(Page.fb_page_id).where(Page.token_enc.is_not(None))))
    return templates.TemplateResponse(request, "connect.html", {
        "pages": pages, "known": known, "csrf": csrf_token(request)})


@router.post("/ket-noi-page/chon")
def save(request: Request, page_ids: list[str] = Form([]), menu: str = Form(""), csrf: str = Form(""),
         user: User = Depends(admin_user)):
    check_csrf(request, csrf)
    state = request.app.state
    settings = state.settings
    token = _saved_token(request)
    if token is None:
        return _back(loi="Quá thời gian chọn Page. Bấm Kết nối Page lại.")
    if not page_ids:
        return RedirectResponse("/ket-noi-page/chon", status_code=303)
    try:
        # Đọc lại từ Meta: không tin mã Page gửi lên từ trình duyệt.
        pages = [p for p in connect.list_pages(state.graph, settings, token) if p["ok"] and p["id"] in page_ids]
    except connect.ConnectError as exc:
        return _back(loi=str(exc))
    done, failed = [], []
    for page in pages:
        try:
            connect.subscribe(state.graph, settings, page["id"], page["token"])
        except connect.ConnectError as exc:
            failed.append(f"{page['name']}: {exc}")
            continue
        with state.sessions() as session:
            save_page(session, page["id"], page["name"], page["token"], settings.encryption_key)
            session.add(AuditLog(user_id=user.id, action="ket_noi_page", target=page["id"]))
            session.commit()
        done.append(page["name"])
        if menu == "co":
            try:
                setup_messenger(settings.graph_version, page["token"],
                                flow.load(settings.flow_path)["nut_nhan_vien"], post=state.graph.post)
            except SendError as exc:
                failed.append(f"{page['name']} đã kết nối nhưng chưa đặt được nút Bắt đầu và menu: {exc}")
    if len(pages) < len(set(page_ids)):
        failed.append("Có Page không còn trong danh sách hoặc thiếu quyền.")
    request.session.pop("fb_login", None)
    return _back(xong="Đã kết nối: " + ", ".join(done) + "." if done else "", loi=" ".join(failed))
