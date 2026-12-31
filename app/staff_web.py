"""Mục Nhân viên: tài khoản, Zalo nhận phiếu, bot Zalo và ai phụ trách phiếu của từng Page.

Quản trị làm được hết. Sub-admin thêm tài khoản (trừ CSKH), sửa tên và mã Zalo, cài bot Zalo; không đổi mật khẩu, vai
trò, không khóa ai và không chọn người phụ trách Page, vì các việc đó mở được SĐT khách đang che với họ.
"""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import zalo_bot
from app.models import MERCHANT_ROLES, ROLE_NAMES, AuditLog, Page, User
from app.security import hash_password
from app.web import check_csrf, checker_user, csrf_token, current_user, templates

router = APIRouter()
# Tài khoản quản trị chỉ tạo và khóa bằng dòng lệnh, để không ai tự khóa mình hay cấp quyền nhầm ở đây.
ROLE_LABELS = {role: ROLE_NAMES[role] for role in ("merchant", "sub_admin", "seller_dev", "ceo")}
SUB_ADMIN_ADDS = ("merchant", "sub_admin", "ceo")  # CSKH thấy mọi SĐT nên chỉ Quản trị thêm
MIN_PASSWORD = 12


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Chỉ admin quản lý nhân viên.")
    return user


def roles_for(user: User) -> dict[str, str]:
    """Những vai trò người này được cấp."""
    return {k: v for k, v in ROLE_LABELS.items() if user.role == "admin" or k in SUB_ADMIN_ADDS}


def back(**message: str) -> RedirectResponse:
    return RedirectResponse("/nhan-vien" + (f"?{urlencode(message)}" if message else ""), status_code=303)


def recent(state) -> list[dict]:
    return [{"id": c["id"], "name": c["name"]} for c in reversed(list(state.zalo_seen.values()))]


def try_zalo(state, person: User) -> dict:
    """Gửi tin thử tới Zalo của một nhân viên; trả về lời báo cho trang web."""
    token = zalo_bot.current(state.sessions, state.settings).zalo_bot_token
    if not token or not person.zalo_chat_id:
        return {"loi": "Chưa có Zalo để gửi thử."}
    ok = state.zalo_send(token, person.zalo_chat_id, "Hi1 Sellbird: tin thử. Phiếu bàn giao sẽ báo ở đây.")
    return {"xong": "Đã gửi tin thử tới Zalo."} if ok else {"loi": "Zalo không nhận tin thử."}


@router.get("/nhan-vien")
def staff(request: Request, loi: str = "", xong: str = "", user: User = Depends(checker_user)):
    state = request.app.state
    with state.sessions() as session:
        people = list(session.scalars(select(User).order_by(User.active.desc(), User.role, User.email)))
        pages = list(session.scalars(select(Page).order_by(Page.name)))
        bot = zalo_bot.name(session)
    return templates.TemplateResponse(request, "staff.html", {
        "user": user, "people": people, "pages": pages, "roles": roles_for(user),
        "is_admin": user.role == "admin", "bot": bot,
        "chats": recent(state),
        "merchants": [p for p in people if p.role in MERCHANT_ROLES and p.active],
        "carers": [p for p in people if p.role == "seller_dev" and p.active],
        "zalo_ready": bool(zalo_bot.current(state.sessions, state.settings).zalo_bot_token),
        "min_password": MIN_PASSWORD,
        "csrf": csrf_token(request), "error": loi[:300], "done": xong[:300]})


@router.post("/nhan-vien/tim-zalo")
def find_zalo(request: Request, csrf: str = Form(""), user: User = Depends(checker_user)):
    """Người đã nhắn bot, mới nhất trước. zalo_listen nghe liên tục; trang chỉ hỏi lại danh sách."""
    check_csrf(request, csrf)
    state = request.app.state
    if not zalo_bot.current(state.sessions, state.settings).zalo_bot_token:
        raise HTTPException(400)
    if not state.zalo_ok:
        raise HTTPException(502, "Chưa đọc được từ Zalo.")
    return {"chats": recent(state)}


@router.post("/nhan-vien/bot-zalo")
def set_bot(request: Request, token: str = Form(""), doi: str = Form(""), csrf: str = Form(""),
            user: User = Depends(checker_user)):
    """Cài bot báo phiếu. Hỏi Zalo trước khi lưu, để token sai không làm mất bot đang chạy."""
    check_csrf(request, csrf)
    state, token = request.app.state, token.strip()
    if not state.settings.encryption_key:
        return back(loi="Máy chủ chưa có khóa mã hóa (ENCRYPTION_KEY) nên chưa lưu được bot.")
    if zalo_bot.current(state.sessions, state.settings).zalo_bot_token and doi != "co":
        return back(loi="Đang có bot. Hãy tích ô xác nhận trước khi thay.")
    name = state.zalo_name(token) if zalo_bot.TOKEN.fullmatch(token) else ""
    if not name:
        return back(loi="Zalo không nhận mã này. Chép lại trọn mã bot (Bot Token) rồi thử lại.")
    with state.sessions() as session:
        zalo_bot.save(session, state.settings.encryption_key, token, name)
        session.add(AuditLog(user_id=user.id, action="cai_bot_zalo", target=f"bot:{name}"[:200]))
        session.commit()
    state.zalo_seen.clear()
    return back(xong=f"Đã cài bot {name}. Mỗi nhân viên nhắn \"chào\" cho bot này để lấy mã Zalo mới.")


@router.post("/nhan-vien")
def add(request: Request, email: str = Form(""), name: str = Form(""), role: str = Form("merchant"),
        password: str = Form(""), zalo: str = Form(""), csrf: str = Form(""), user: User = Depends(checker_user)):
    check_csrf(request, csrf)
    email = email.strip().lower()
    if role not in ROLE_LABELS:
        raise HTTPException(400)
    if role not in roles_for(user):
        raise HTTPException(403, "Chỉ Quản trị thêm được tài khoản CSKH.")
    if "@" not in email[1:-1] or " " in email:
        return back(loi="Email chưa đúng.")
    if len(password) < MIN_PASSWORD:
        return back(loi=f"Mật khẩu cần ít nhất {MIN_PASSWORD} ký tự.")
    with request.app.state.sessions() as session:
        if session.scalar(select(User.id).where(User.email == email)):
            return back(loi="Email này đã có tài khoản.")
        person = User(email=email, name=name.strip()[:80], role=role, zalo_chat_id=zalo.strip()[:80],
                      password_hash=hash_password(password), active=True)
        session.add(person)
        session.flush()
        session.add(AuditLog(user_id=user.id, action="them_nhan_vien", target=f"user:{person.id} {role}"))
        session.commit()
    return back(xong="Đã thêm nhân viên. Bạn gửi email và mật khẩu cho họ nhé.")


@router.post("/nhan-vien/phu-trach")
def assign(request: Request, page_id: int = Form(...), merchants: list[int] = Form([]), notify: str = Form("cham"),
           csrf: str = Form(""), user: User = Depends(admin_user)):
    """Các nhân viên Merchant phụ trách một Page. Ai nhận từng phiếu là do CSKH giao."""
    check_csrf(request, csrf)
    with request.app.state.sessions() as session:
        page = session.get(Page, page_id)
        chosen = sorted(session.scalars(select(User.id).where(
            User.id.in_(merchants), User.role.in_(MERCHANT_ROLES), User.active)))
        if page is None or len(chosen) != len(set(merchants)) or notify not in ("cham", "ca_doi"):
            raise HTTPException(400)
        page.merchant_ids, page.notify_team = chosen, notify == "ca_doi"
        session.add(AuditLog(user_id=user.id, action="chon_phu_trach",
                             target=f"page:{page_id} user:{','.join(map(str, chosen)) or 'chua_chon'} bao:{notify}"))
        session.commit()
    return back(xong="Đã lưu nhân viên phụ trách và nơi báo phiếu mới.")


@router.post("/nhan-vien/{person_id}")
def change(request: Request, person_id: int, action: str = Form("luu"), name: str = Form(""), role: str = Form(""),
           password: str = Form(""), zalo: str = Form(""), csrf: str = Form(""), user: User = Depends(checker_user)):
    check_csrf(request, csrf)
    state = request.app.state
    with state.sessions() as session:
        person = session.get(User, person_id)
        if person is None:
            raise HTTPException(404)
        if user.role != "admin" and (person.role == "admin" or password or role not in ("", person.role)
                                     or action not in ("luu", "thu_zalo")):
            raise HTTPException(403, "Chỉ Quản trị đổi mật khẩu, vai trò, hoặc khóa tài khoản.")
        if action == "thu_zalo":
            return back(**try_zalo(state, person))
        if action in ("khoa", "mo_khoa"):
            if person.role == "admin":
                raise HTTPException(400)
            person.active = action == "mo_khoa"
        elif action == "luu":
            if password and len(password) < MIN_PASSWORD:
                return back(loi=f"Mật khẩu cần ít nhất {MIN_PASSWORD} ký tự.")
            if person.role != "admin" and user.role == "admin":
                if role not in ROLE_LABELS:
                    raise HTTPException(400)
                person.role = role
                if password:
                    person.password_hash = hash_password(password)
            person.name, person.zalo_chat_id = name.strip()[:80], zalo.strip()[:80]
        else:
            raise HTTPException(400)
        session.add(AuditLog(user_id=user.id, action=f"nhan_vien_{action}", target=f"user:{person_id}"))
        session.commit()
    return back(xong="Đã lưu.")
