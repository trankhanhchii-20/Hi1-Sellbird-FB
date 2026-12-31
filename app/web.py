"""Giao diện nhân viên: đăng nhập, Hộp thư, duyệt bản soạn, thiết lập."""

import hmac
import secrets
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, update

from app import answers, catchup, erase, flow, handoff, health, learn, outbox
from app.ai import month_spend
from app.comments import REPLY_WINDOW
from app.ingest import opt_out, schedule_reply
from app.models import (
    AUTONOMY_LEVELS,
    CATEGORY_LABELS,
    MERCHANT_ROLES,
    ROLE_NAMES,
    STAGES,
    Answer,
    AuditLog,
    Comment,
    Consent,
    Contact,
    Conversation,
    Draft,
    Handoff,
    Message,
    MissingQuestion,
    Page,
    User,
    utcnow,
)
from app.security import check_password, decrypt, hash_password
from app.stages import FUNNEL
from app.textutil import auto_texts, mask_pii, unmask_pii

MIN_AUTO_TEXT = 20  # câu ngắn hơn dễ trùng lời nhân viên tự gõ
LEVEL_LABELS = {
    "duyet_tat_ca": "Duyệt tất cả",
    "tu_gui_cau_mau": "Tự gửi câu mẫu",
    "tu_gui_mac_dinh": "Tự gửi mặc định",
}
KIND_LABELS = {"ai": "Agent soạn", "faq": "Câu mẫu", "hen": "Câu hẹn", "nhac": "Tin nhắc",
               "kich_ban": "Câu phễu", "mau_bai": "Bài mẫu"}

BEATS = {"san_pham": 1, "ten": 1, "moi": 2, "dkkd": 3, "sdt": 3, "gio": 3}
CALL_TIMES = {**{key: label.capitalize() for key, label in flow.TIMES.items()}, "khong_goi": "Không gọi"}


def navigation(request: Request) -> dict:
    """Thanh điều hướng: người đang đăng nhập và số việc đang chờ."""
    user = getattr(request.state, "user", None)
    if user is None:
        return {"me": None}
    with request.app.state.sessions() as session:
        def count(query):
            return session.scalar(select(func.count()).select_from(query.subquery()))

        tickets = count(select(Handoff.id).where(Handoff.accepted_at.is_(None)))
        waiting = comments = proposals = 0
        if user.role in INBOX_ROLES:
            waiting = count(select(Conversation.id).join(Contact, Contact.id == Conversation.contact_id)
                            .where(Conversation.needs_human, Contact.erased_at.is_(None)))
            comments = count(select(Comment.id).where(
                Comment.status.in_(("moi", "loi_gui")), Comment.created_at > utcnow() - REPLY_WINDOW))
            proposals = count(select(Answer.id).where(Answer.status == "cho_duyet"))
    return {"me": user, "nav": {"path": request.url.path, "waiting": waiting, "comments": comments,
                                "proposals": proposals, "tickets": tickets, "csrf": csrf_token(request)}}


router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates", context_processors=[navigation])
VIETNAM = timezone(timedelta(hours=7))
INBOX_ROLES = ("seller_dev", "admin")
# CEO chỉ xem tổng quan: không đọc hội thoại, không thấy SĐT, không sửa gì.
# Sub-admin đọc Hộp thư và Số liệu để kiểm tra agent; SĐT che trừ phiếu của họ. Ở Hộp thư họ chỉ sửa và gửi
# được bản soạn đang chờ duyệt (Khanni chốt 31/12/2026).
HOME = {"merchant": "/ban-giao", "ceo": "/so-lieu"}
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def local_time(value: datetime | None) -> str:
    return value.astimezone(VIETNAM).strftime("%d/%m %H:%M") if value else ""


def epoch_time(value: float) -> str:
    return local_time(datetime.fromtimestamp(value, UTC))


def window_left(expires: datetime | None, now: datetime | None = None) -> tuple[str, str]:
    """(nhãn, mức) của đồng hồ cửa sổ 24 giờ. Mức: ok | sap_het | het."""
    seconds = (expires - (now or utcnow())).total_seconds() if expires else 0
    if seconds <= 0:
        return "Hết cửa sổ", "het"
    hours, minutes = int(seconds // 3600), int(seconds % 3600 // 60)
    return f"Còn {hours}g {minutes:02d}p", "sap_het" if seconds < 4 * 3600 else "ok"


def ago(value: datetime | None) -> str:
    """Bao lâu rồi, viết ngắn cho danh sách."""
    if not value:
        return ""
    minutes = int((utcnow() - value).total_seconds() // 60)
    if minutes < 1:
        return "Vừa xong"
    if minutes < 60:
        return f"{minutes} phút"
    return f"{minutes // 60} giờ" if minutes < 24 * 60 else value.astimezone(VIETNAM).strftime("%d/%m")


def day_name(value: datetime) -> str:
    day, today = value.astimezone(VIETNAM).date(), utcnow().astimezone(VIETNAM).date()
    return {0: "Hôm nay", 1: "Hôm qua"}.get((today - day).days, day.strftime("%d/%m/%Y"))


def initials(name: str) -> str:
    """Hai chữ cái cho ảnh đại diện; "" khi chưa biết tên."""
    words = [w for w in name.split() if w[0].isalpha()]
    return "" if "…" in name or not words else "".join(w[0] for w in words[-2:]).upper()


templates.env.globals["role_names"] = ROLE_NAMES
templates.env.filters.update(
    epoch_time=epoch_time,
    gio=local_time, cach=ago, ngay=day_name, chu_cai=initials,
    phut=lambda value: value.astimezone(VIETNAM).strftime("%H:%M"),
    mau=lambda name: sum(map(ord, name)) % 6)  # màu ảnh đại diện, cố định theo tên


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
                request.state.user = user
                return user
    raise NeedLogin


def inbox_user(user: User = Depends(current_user)) -> User:
    if user.role not in INBOX_ROLES:
        raise HTTPException(403, "Tài khoản này không xem được Hộp thư.")
    return user


def allow(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Tài khoản này không xem được mục này.")
        return user
    return check


overview_user = allow(*INBOX_ROLES, "ceo", "sub_admin")  # Số liệu
board_user = allow(*INBOX_ROLES, "ceo")  # Pipeline
reader_user = allow(*INBOX_ROLES, "sub_admin")  # Hộp thư, Câu trả lời
checker_user = allow("admin", "sub_admin")  # Kiểm tra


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
def inbox(request: Request, page: str = "", stage: str = "", hoi_thoai: str = "", cho: str = "",
          loi: str = "", viewer: User = Depends(current_user)):
    if viewer.role in HOME:
        return RedirectResponse(HOME[viewer.role], status_code=303)
    user = reader_user(viewer)
    page_id = int(page) if page.isdecimal() else None
    selected_id = int(hoi_thoai) if hoi_thoai.isdecimal() else None
    with request.app.state.sessions() as session:
        query = (select(Conversation, Contact, Page)
                 .join(Contact, Conversation.contact_id == Contact.id)
                 .join(Page, Contact.page_id == Page.id)
                 .where(Contact.erased_at.is_(None)))
        if page_id:
            query = query.where(Page.id == page_id)
        if stage in STAGES:
            query = query.where(Contact.stage == stage)
        order = Conversation.last_message_at.desc().nulls_last()
        if cho:  # hàng chờ: cửa sổ sắp hết xếp trước
            query = query.where(Conversation.needs_human)
            order = Conversation.window_expires_at.asc().nulls_last()
        rows, own = [], None
        if user.role not in INBOX_ROLES:  # những khách mà phiếu đang giao cho người này: không che
            own = set(session.scalars(select(Handoff.contact_id).where(Handoff.assignee_id == user.id)))
        for conv, contact, fb_page in session.execute(query.order_by(order).limit(200)):
            last = session.scalar(select(Message.text).where(Message.conversation_id == conv.id)
                                  .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
            last = last or ""
            rows.append(_row(conv, contact, fb_page, last if own is None or contact.id in own else mask_pii(last)))
        selected, messages, drafts, phone, dossier, hidden = None, [], [], "", None, False
        if selected_id:
            found = session.execute(
                select(Conversation, Contact, Page)
                .join(Contact, Conversation.contact_id == Contact.id)
                .join(Page, Contact.page_id == Page.id)
                .where(Conversation.id == selected_id, Contact.erased_at.is_(None))).first()
            if found:
                selected, dossier = _row(*found, ""), dossier_of(found[1])
                key = request.app.state.settings.encryption_key
                hidden = own is not None and found[1].id not in own
                allowed = not hidden and (found[1].first_source == "lead_ads" or found[1].consent_at)
                if allowed and found[1].phone_enc and key:
                    phone = decrypt(key, found[1].phone_enc)  # để nhân viên gọi
                messages = list(session.scalars(
                    select(Message).where(Message.conversation_id == selected_id)
                    .order_by(Message.created_at.desc(), Message.id.desc()).limit(200)))[::-1]
                drafts = list(session.scalars(select(Draft).where(
                    Draft.conversation_id == selected_id, Draft.status.in_(("cho_duyet", "loi_gui")))
                    .order_by(Draft.id.desc()).limit(3)))
                if hidden:
                    session.expunge_all()  # chỉ che trên trang, không ghi lại vào cơ sở dữ liệu
                    selected["note"] = mask_pii(selected["note"])
                    dossier["slots"] = [(label, mask_pii(value)) for label, value in dossier["slots"]]
                    dossier["extra"] = [(label, mask_pii(value)) for label, value in dossier["extra"]]
                    for row in (*messages, *drafts):
                        row.text = mask_pii(row.text)
        pages = list(session.scalars(select(Page).order_by(Page.name)))
        waiting = session.scalar(select(func.count()).select_from(Conversation)
                                 .join(Contact, Contact.id == Conversation.contact_id)
                                 .where(Conversation.needs_human, Contact.erased_at.is_(None)))
        alarms = health.problems(session)
    if phone:
        with request.app.state.sessions() as session:
            session.add(AuditLog(user_id=user.id, action="xem_sdt", target=f"hoi_thoai:{selected_id}"))
            session.commit()
    return templates.TemplateResponse(request, "inbox.html", {
        "user": user, "can_edit": user.role in INBOX_ROLES, "hidden": hidden,
        "rows": rows, "pages": pages, "stages": STAGES, "page_id": page_id,
        "stage": stage if stage in STAGES else "", "selected": selected, "messages": messages,
        "csrf": csrf_token(request), "drafts": drafts, "phone": phone, "cho": bool(cho), "error": loi[:200],
        "reasons": learn.REASONS, "learn_kinds": learn.LEARN_KINDS, "categories": CATEGORY_LABELS, "kinds": KIND_LABELS,
        "alarms": alarms, "dossier": dossier, "waiting": waiting, "funnel": [STAGES[key] for key in FUNNEL],
        "photo": next((m.id for m in messages[::-1] if m.image_url and m.direction == "in"), None),
    })


@router.get("/anh/{message_id}")
def photo(request: Request, message_id: int, user: User = Depends(reader_user)):
    """Ảnh khách gửi. Lấy qua máy chủ vì trình duyệt không được tải từ nơi khác; ảnh không lưu lại."""
    with request.app.state.sessions() as session:
        message = session.scalar(select(Message).join(Conversation, Conversation.id == Message.conversation_id)
                                 .join(Contact, Contact.id == Conversation.contact_id)
                                 .where(Message.id == message_id, Contact.erased_at.is_(None)))
    if message is None or not message.image_url:
        raise HTTPException(404)
    try:
        content, media_type = request.app.state.fetch_image(message.image_url)
    except ValueError:
        raise HTTPException(404) from None  # đường dẫn ảnh của Meta có hạn
    return Response(content, media_type=media_type, headers={"Cache-Control": "private, max-age=600"})


def dossier_of(contact: Contact) -> dict:
    """Năm điều agent cần hỏi và chi tiết sản phẩm nhà bán đã nói."""
    facts = contact.facts or {}
    call = facts.get("gio_goi") or ""
    slots = [("Sản phẩm", handoff.fact(contact, "san_pham")), ("Ảnh", handoff.fact(contact, "anh")),
             ("Đăng ký kinh doanh", handoff.fact(contact, "dkkd")),
             ("Số điện thoại", "Đã cho" if contact.phone_enc else ""), ("Giờ gọi", CALL_TIMES.get(call, call))]
    extra = [(label, facts[key]) for key, label in (
        ("gia", "Giá"), ("quy_cach", "Quy cách"), ("noi_san_xuat", "Nơi sản xuất"), ("tinh", "Tỉnh")) if facts.get(key)]
    talking = contact.category == "nha_ban" and contact.stage in FUNNEL[:-1]
    return {"slots": slots, "done": sum(bool(value) for _, value in slots), "extra": extra,
            "beat": BEATS.get(flow.step(contact), 3) if talking else None}


def _row(conv: Conversation, contact: Contact, page: Page, last: str) -> dict:
    label, level = window_left(conv.window_expires_at)
    return {
        "id": conv.id,
        "contact_id": contact.id,
        "opted_out": bool(contact.opted_out_at),
        "can_consent": bool(contact.phone_enc) and not contact.consent_at and not contact.opted_out_at,
        "proposed": STAGES.get(contact.proposed_stage),
        "name": contact.name or f"Khách …{contact.psid[-4:]}",
        "page": page.name,
        "category": CATEGORY_LABELS.get(contact.category, contact.category),
        "category_key": contact.category,
        "needs_human": conv.needs_human,
        "note": conv.note,
        "stage": STAGES.get(contact.stage, contact.stage),
        "cta": contact.first_cta_ref,
        "at": conv.last_message_at,
        "last": last[:90],
        "window": label,
        "hours": round(max(0, (conv.window_expires_at - utcnow()).total_seconds()) / 3600, 1)
        if conv.window_expires_at else 0,
        "level": level,
        "done": dossier_of(contact)["done"],
        "track": FUNNEL.index(contact.stage) if contact.stage in FUNNEL else -1,
    }


def _back(conversation_id: int, error: str = "") -> RedirectResponse:
    query = {"hoi_thoai": conversation_id} | ({"loi": error} if error else {})
    return RedirectResponse(f"/?{urlencode(query)}", status_code=303)


@router.post("/ban-soan/{draft_id}")
def review(request: Request, draft_id: int, action: str = Form(""), text: str = Form(""), ly_do: str = Form(""),
           csrf: str = Form(""), user: User = Depends(reader_user)):
    check_csrf(request, csrf)
    state = request.app.state
    with state.sessions() as session:
        draft = session.get(Draft, draft_id)
        if draft is None:
            raise HTTPException(404)
        conversation_id, before = draft.conversation_id, draft.text
        if action == "bo":
            inbox_user(user)
            done = session.execute(update(Draft).where(Draft.id == draft_id, Draft.status == "cho_duyet")
                                   .values(status="da_bo", reviewed_by=user.id, reviewed_at=utcnow()))
            if done.rowcount:
                session.add(AuditLog(user_id=user.id, action="bo_ban_soan", target=f"draft:{draft_id}"))
            session.commit()
            return _back(conversation_id)
    if action != "gui":
        raise HTTPException(400)
    if user.role not in INBOX_ROLES:  # họ sửa trên bản che SĐT: trả số thật lại trước khi gửi
        text = unmask_pii(text, before)
        if text is None:
            return _back(conversation_id, "Chưa gửi. Giữ nguyên các chữ [SĐT], [email] trong tin, hoặc bỏ hết.")
    error = outbox.deliver(state.sessions, state.settings, draft_id, user_id=user.id,
                           text=text.replace("\r\n", "\n"), sender=state.sender)
    if error in ("", outbox.RETRYING):
        learn.capture(state.sessions, draft_id, before, user.id, ly_do)
    return _back(conversation_id, error)


@router.post("/hoi-thoai/{conversation_id}")
def change_conversation(request: Request, conversation_id: int, action: str = Form(""),
                        category: str = Form(""), csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    with request.app.state.sessions() as session:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(404)
        if action == "phan_loai" and category in CATEGORY_LABELS:
            session.get(Contact, conversation.contact_id).category = category
            if category in ("nha_ban", "doi_tac_khac"):
                schedule_reply(session, conversation_id, 0)
        elif action == "tu_choi":
            contact = session.get(Contact, conversation.contact_id, with_for_update=True)
            if not contact.opted_out_at:
                opt_out(session, contact, conversation, "Nhân viên ghi nhận")
        elif action == "dong_y_goi":
            contact = session.get(Contact, conversation.contact_id, with_for_update=True)
            if contact.phone_enc and not contact.consent_at and not contact.opted_out_at:
                contact.consent_at = utcnow()
                session.add(Consent(contact_id=contact.id, purpose="goi_huong_dan_mo_shop",
                                    text_shown="Nhân viên ghi nhận: nhà bán đồng ý cho gọi."))
        elif action == "xong":
            contact = session.get(Contact, conversation.contact_id, with_for_update=True)
            if "yeu_cau_xoa" in (contact.facts or {}):
                if user.role != "admin":
                    return _back(conversation_id, "Yêu cầu xóa dữ liệu: chỉ admin đóng được.")
                contact.facts = {k: v for k, v in contact.facts.items() if k != "yeu_cau_xoa"}
            conversation.needs_human, conversation.note = False, ""
        else:
            raise HTTPException(400)
        session.add(AuditLog(user_id=user.id, action=action, target=f"hoi_thoai:{conversation_id} {category}"))
        session.commit()
    return _back(conversation_id)


@router.post("/lien-he/{contact_id}/xoa")
def erase_contact(request: Request, contact_id: int, xac_nhan: str = Form(""), csrf: str = Form(""),
                  user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    if user.role != "admin":
        raise HTTPException(403, "Chỉ admin xóa được dữ liệu.")
    key = request.app.state.settings.encryption_key
    with request.app.state.sessions() as session:
        contact = session.get(Contact, contact_id, with_for_update=True)
        if contact is None:
            raise HTTPException(404)
        conversation_id = session.scalar(select(Conversation.id).where(Conversation.contact_id == contact_id))
        if xac_nhan != "co":
            return _back(conversation_id, "Hãy tích ô xác nhận trước khi xóa.")
        try:
            group = erase.same_person(session, contact, key)
            erase.erase(session, group, group, user.id, "xoa_du_lieu")
            session.commit()
        except erase.EraseError as exc:
            session.rollback()
            return _back(conversation_id, str(exc))
    return RedirectResponse("/", status_code=303)


@router.get("/thiet-lap")
def settings_page(request: Request, loi: str = "", xong: str = "", user: User = Depends(inbox_user)):
    state = request.app.state
    with state.sessions() as session:
        docs = answers.load(session, Path(state.settings.knowledge_dir), utcnow().astimezone(VIETNAM).date())
        pages = list(session.scalars(select(Page).order_by(Page.name)))
        missing = list(session.scalars(select(MissingQuestion).where(MissingQuestion.status == "moi")
                                       .order_by(MissingQuestion.id.desc()).limit(50)))
        names = {u.id: u.name or u.email for u in session.scalars(
            select(User).where(User.role.in_(MERCHANT_ROLES), User.active).order_by(User.name, User.email))}
        page_staff = {p.id: ", ".join(name for id_, name in names.items() if id_ in p.merchant_ids) for p in pages}
        caught = {p.id: catchup.status(session, p.id) for p in pages}
    return templates.TemplateResponse(request, "settings.html", {
        "user": user, "pages": pages, "docs": docs, "missing": missing, "page_staff": page_staff,
        "levels": LEVEL_LABELS, "caught": caught,
        "spend": month_spend(state.sessions), "budget": state.settings.ai_monthly_budget_usd,
        "csrf": csrf_token(request), "error": loi[:500], "done": xong[:500],
    })


@router.post("/thiet-lap/{page_id}")
def change_page(request: Request, page_id: int, action: str = Form(""), level: str = Form(""),
                groups: list[str] = Form([]), auto_flow: str = Form(""),
                auto_comment: str = Form(""), auto_link: str = Form(""), meta_text: str = Form(""),
                csrf: str = Form(""),
                user: User = Depends(inbox_user)):
    """Ai trong đội cũng dừng tự gửi được; bật lại và đổi mức thì chỉ admin."""
    check_csrf(request, csrf)
    if action != "dung" and user.role != "admin":
        raise HTTPException(403, "Chỉ admin được đổi mức tự chủ.")
    if any(len(part) < MIN_AUTO_TEXT for part in auto_texts(meta_text)):
        message = f"Chưa lưu. Mỗi tin tự động của Meta cần ít nhất {MIN_AUTO_TEXT} ký tự để không nhầm với nhân viên."
        return RedirectResponse(f"/thiet-lap?{urlencode({'loi': message})}", status_code=303)
    with request.app.state.sessions() as session:
        page = session.get(Page, page_id)
        if page is None:
            raise HTTPException(404)
        if action == "dung":
            page.auto_send_paused = True
        elif action == "bat_lai":
            page.auto_send_paused, page.notice = False, ""
        elif action == "luu" and level in AUTONOMY_LEVELS:
            page.autonomy_level, page.auto_groups = level, groups
            page.auto_flow, page.auto_comment = auto_flow == "co", auto_comment == "co"
            page.auto_link, page.meta_auto_text = auto_link == "co", meta_text.strip()[:4000]
            if not page.auto_send_paused:  # admin đã xem và lưu lại; Page đang dừng thì giữ ghi chú tới khi bật
                page.notice = ""
        else:
            raise HTTPException(400)
        target = (f"page:{page_id} {level} phễu={auto_flow} bình_luận={auto_comment} link={auto_link} "
                  f"{','.join(groups)}")
        session.add(AuditLog(user_id=user.id, action=f"page_{action}", target=target.strip()))
        session.commit()
    return RedirectResponse("/thiet-lap", status_code=303)
