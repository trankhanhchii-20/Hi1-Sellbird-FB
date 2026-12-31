"""Bảng pipeline, phiếu bàn giao."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import flow, handoff, outbox, stages
from app.models import (
    MERCHANT_ROLES,
    STAGES,
    AuditLog,
    Contact,
    Conversation,
    Draft,
    Handoff,
    Message,
    Page,
    User,
    utcnow,
)
from app.policy import refusal
from app.security import decrypt
from app.textutil import mask_pii
from app.web import (
    CALL_TIMES,
    INBOX_ROLES,
    board_user,
    check_csrf,
    csrf_token,
    current_user,
    dossier_of,
    inbox_user,
    templates,
)

router = APIRouter()


@router.get("/pipeline")
def board(request: Request, loi: str = "", user: User = Depends(board_user)):
    columns = {key: [] for key in STAGES}
    with request.app.state.sessions() as session:
        rows = session.execute(
            select(Contact, Conversation, Page)
            .join(Conversation, Conversation.contact_id == Contact.id)
            .join(Page, Page.id == Contact.page_id)
            .where(Contact.category.in_(("nha_ban", "chua_phan_loai")), Contact.erased_at.is_(None))
            .order_by(Conversation.last_message_at.desc().nulls_last()).limit(500))
        for contact, conversation, page in rows:
            columns.setdefault(contact.stage, []).append({
                "id": contact.id, "conversation": conversation.id, "page": page.name,
                "name": handoff.display_name(contact, page), "tinh": (contact.facts or {}).get("tinh", ""),
                "nguoi": contact.name or "",
                "done": dossier_of(contact)["done"], "at": conversation.last_message_at,
                "needs_human": conversation.needs_human,
                "proposed": contact.proposed_stage, "locked": bool(contact.opted_out_at)})
    return templates.TemplateResponse(request, "pipeline.html", {
        "user": user, "can_edit": user.role in INBOX_ROLES, "columns": columns, "stages": STAGES,
        "reasons": stages.LOST_REASONS, "lost": stages.LOST_STAGES, "error": loi[:200], "csrf": csrf_token(request)})


@router.post("/lien-he/{contact_id}/giai-doan")
def move(request: Request, contact_id: int, to: str = Form(""), reason: str = Form(""),
         csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    if to == "da_chuyen_merchant":
        return RedirectResponse(f"/lien-he/{contact_id}/ban-giao", status_code=303)
    error = ""
    with request.app.state.sessions() as session:
        contact = session.get(Contact, contact_id, with_for_update=True)
        if contact is None:
            raise HTTPException(404)
        try:
            stages.manual_move(session, contact, to, user.email, reason)
            session.add(AuditLog(user_id=user.id, action="doi_giai_doan", target=f"contact:{contact_id} {to}"))
            session.commit()
        except stages.StageError as exc:
            error = str(exc)
    return RedirectResponse("/pipeline" + (f"?{urlencode({'loi': error})}" if error else ""), status_code=303)


def phone_blocker(session, contact: Contact, conversation: Conversation, page: Page, words: str) -> str:
    """Vì sao không gửi được câu xin số lúc này; "" nghĩa là gửi được."""
    facts = contact.facts or {}
    if contact.phone_enc:
        return "Khách đã cho số điện thoại."
    if contact.erased_at or facts.get("yeu_cau_xoa"):
        return "Khách đã yêu cầu xóa dữ liệu."
    if facts.get("flow_off") == "khong_muon":
        return "Khách tỏ ý không muốn, nên không xin thêm."
    last = session.scalar(select(Message).where(Message.conversation_id == conversation.id)
                          .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    sending = session.scalar(select(Draft.id).where(
        Draft.conversation_id == conversation.id, Draft.status.in_(("cho_duyet", "dang_gui")),
        Draft.text == words).limit(1))
    if sending or last and last.direction == "out" and words in last.text:
        return "Đã xin số, đang chờ khách trả lời."
    return refusal(contact, conversation, page, auto=False)


@router.post("/lien-he/{contact_id}/xin-so")
def ask_phone(request: Request, contact_id: int, csrf: str = Form(""), user: User = Depends(inbox_user)):
    """Nhân viên bấm "Xin số trước": gửi đúng câu đã duyệt, rồi để agent nhận số như thường."""
    check_csrf(request, csrf)
    state = request.app.state
    script = flow.load(state.settings.flow_path)
    words = script["xin_so_khi_chuyen"]

    def back(**message: str) -> RedirectResponse:
        return RedirectResponse(f"/lien-he/{contact_id}/ban-giao?{urlencode(message)}", status_code=303)

    with state.sessions() as session:
        # Khóa để bấm hai lần liền không gửi hai tin.
        conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact_id)
                                      .with_for_update())
        if conversation is None:
            raise HTTPException(404)
        contact = session.get(Contact, contact_id)
        page = session.get(Page, contact.page_id)
        blocker = phone_blocker(session, contact, conversation, page, words)
        if blocker:
            return back(loi=blocker)
        draft = Draft(conversation_id=conversation.id, text=words, kind="kich_ban", needs_human=False,
                      quick_replies=script["hoi"]["sdt"]["nut"], reason="Nhân viên bấm Xin số trước.")
        session.add(draft)
        session.commit()
        draft_id, automatic = draft.id, page.auto_flow and not page.auto_send_paused
    error = outbox.deliver(state.sessions, state.settings, draft_id, user_id=user.id, sender=state.sender)
    with state.sessions() as session:
        if error in ("", outbox.RETRYING):
            contact = session.get(Contact, contact_id, with_for_update=True)
            if not contact.erased_at:
                contact.facts = dict(contact.facts or {}) | {"asked": flow.ASK_PHONE}
        else:
            draft = session.get(Draft, draft_id)
            if draft.status == "cho_duyet":  # không để lại bản soạn chờ duyệt mà không ai cần
                draft.status = "da_bo"
        session.commit()
    if error:
        return back(loi=error)
    return back(xong="Đã gửi câu xin số. " + (
        "Khách cho số thì app tự lập phiếu và báo nhân viên Merchant, bạn không phải lập tay." if automatic
        else "Khách cho số rồi thì quay lại đây lập phiếu."))


@router.get("/lien-he/{contact_id}/ban-giao")
def handoff_form(request: Request, contact_id: int, loi: str = "", xong: str = "",
                 user: User = Depends(inbox_user)):
    words = flow.load(request.app.state.settings.flow_path)["xin_so_khi_chuyen"]
    with request.app.state.sessions() as session:
        contact = session.get(Contact, contact_id)
        if contact is None:
            raise HTTPException(404)
        summary = handoff.draft_summary(session, contact)
        merchants = handoff.merchant_groups(session, session.get(Page, contact.page_id))
        ticket = handoff.open_ticket(session, contact)
        chosen = ticket.assignee_id if ticket else None
        conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact_id))
        blocker = phone_blocker(session, contact, conversation, session.get(Page, contact.page_id), words)
    return templates.TemplateResponse(request, "handoff_new.html", {
        "contact": contact, "summary": summary, "merchants": merchants, "chosen": chosen,
        "checklist": handoff.CHECKLIST, "segments": handoff.SEGMENTS, "ask": words, "blocker": blocker,
        "error": loi[:200], "done": xong[:200], "csrf": csrf_token(request)})


@router.post("/lien-he/{contact_id}/ban-giao")
def handoff_create(request: Request, contact_id: int, summary: str = Form(""), segment: str = Form(""),
                   assignee: str = Form(""), items: list[str] = Form([]), csrf: str = Form(""),
                   user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    with request.app.state.sessions() as session:
        contact = session.get(Contact, contact_id, with_for_update=True)
        if contact is None:
            raise HTTPException(404)
        try:
            ticket = handoff.create(session, contact, user, summary=summary.replace("\r\n", "\n"),
                                    items=items, segment=segment,
                                    assignee_id=int(assignee) if assignee.isdecimal() else None)
            session.commit()
        except stages.StageError as exc:
            return RedirectResponse(f"/lien-he/{contact_id}/ban-giao?{urlencode({'loi': str(exc)})}", 303)
    return RedirectResponse(f"/ban-giao/{ticket.id}", status_code=303)


def refused(contact: Contact) -> bool:
    return bool(contact.opted_out_at or contact.erased_at or (contact.facts or {}).get("yeu_cau_xoa"))


@router.get("/ban-giao")
def handoffs(request: Request, loi: str = "", xong: str = "", user: User = Depends(current_user)):
    with request.app.state.sessions() as session:
        rows = session.execute(
            select(Handoff, Contact, Page, User)
            .join(Contact, Contact.id == Handoff.contact_id).join(Page, Page.id == Contact.page_id)
            .outerjoin(User, User.id == Handoff.assignee_id)
            .order_by(Handoff.accepted_at.is_not(None), Handoff.assignee_id.is_not(None), Handoff.id.desc())
            .limit(200)).all()
        can_move = user.role in INBOX_ROLES
        groups = {p.id: handoff.merchant_groups(session, p) for _, _, p, _ in rows} if can_move else {}
        items = [{"h": h, "name": handoff.display_name(c, p), "page": p.name,
                  "assignee": owner and (owner.name or owner.email),
                  "call": CALL_TIMES.get((c.facts or {}).get("gio_goi"), "Chưa hẹn"),
                  "papers": sum(bool(v) for v in h.checklist.values()), "groups": groups.get(p.id, []),
                  "waiting": can_move and not h.assignee_id and not h.accepted_at and not refused(c)}
                 for h, c, p, owner in rows]
    return templates.TemplateResponse(request, "handoffs.html", {
        "user": user, "items": [i for i in items if not i["waiting"]],
        "waiting": [i for i in items if i["waiting"]], "can_move": can_move, "can_open": user.role != "ceo",
        "error": loi[:200], "done": xong[:200], "csrf": csrf_token(request)})


@router.get("/ban-giao/{handoff_id}")
def handoff_detail(request: Request, handoff_id: int, loi: str = "", xong: str = "",
                   user: User = Depends(current_user)):
    if user.role == "ceo":
        raise HTTPException(403, "CEO xem danh sách phiếu, không mở thông tin liên hệ của khách.")
    state = request.app.state
    with state.sessions() as session:
        ticket = session.get(Handoff, handoff_id)
        if ticket is None:
            raise HTTPException(404)
        contact = session.get(Contact, ticket.contact_id)
        page = session.get(Page, contact.page_id)
        assignee = session.get(User, ticket.assignee_id) if ticket.assignee_id else None
        can_accept = handoff.may_accept(session, ticket, page, user)
        merchants = handoff.merchant_groups(session, page) if user.role in INBOX_ROLES else []
        session.add(AuditLog(user_id=user.id, action="xem_phieu", target=f"handoff:{handoff_id}"))
        session.commit()
    phone = zalo = ""
    stopped = refused(contact)
    hidden = user.role == "sub_admin" and ticket.assignee_id != user.id  # Sub-admin chỉ thấy số ở phiếu của mình
    if contact.phone_enc and not stopped and not hidden and state.settings.encryption_key:
        phone = decrypt(state.settings.encryption_key, contact.phone_enc)
        if (contact.facts or {}).get("zalo_enc"):
            zalo = decrypt(state.settings.encryption_key, contact.facts["zalo_enc"])
    return templates.TemplateResponse(request, "handoff.html", {
        "user": user, "h": ticket, "contact": contact, "page": page, "phone": phone, "zalo": zalo, "assignee": assignee,
        "merchants": merchants, "can_accept": can_accept, "hidden": hidden and bool(contact.phone_enc),
        "can_move": user.role in INBOX_ROLES and not stopped,
        "error": loi[:200], "done": xong[:200], "refused": stopped and not contact.erased_at,
        "summary": handoff.summary_parts(mask_pii(ticket.summary) if hidden else ticket.summary),
        "call": CALL_TIMES.get((contact.facts or {}).get("gio_goi"), "Chưa hẹn giờ gọi"),
        "segment": handoff.SEGMENTS.get(contact.segment, ""), "checklist": handoff.CHECKLIST,
        "name": handoff.display_name(contact, page), "csrf": csrf_token(request)})


@router.post("/ban-giao/{handoff_id}/nhan")
def accept(request: Request, handoff_id: int, csrf: str = Form(""), user: User = Depends(current_user)):
    check_csrf(request, csrf)
    if user.role not in (*MERCHANT_ROLES, "admin"):
        raise HTTPException(403, "Chỉ nhân viên Merchant xác nhận đã nhận.")
    with request.app.state.sessions() as session:
        ticket = session.get(Handoff, handoff_id, with_for_update=True)
        if ticket is None:
            raise HTTPException(404)
        page = session.get(Page, session.get(Contact, ticket.contact_id).page_id)
        if not ticket.accepted_at:
            if not handoff.may_accept(session, ticket, page, user):
                raise HTTPException(403, "Phiếu này không giao cho bạn. CSKH sẽ phân phiếu.")
            if user.role in MERCHANT_ROLES:
                ticket.assignee_id = user.id  # phiếu báo cả đội: ai nhận trước thì phụ trách
            ticket.accepted_at, ticket.accepted_by = utcnow(), user.id
            contact = session.get(Contact, ticket.contact_id, with_for_update=True)
            if not contact.opted_out_at and not contact.erased_at:
                handoff.take_over(session, contact, user.email)
            session.add(AuditLog(user_id=user.id, action="nhan_phieu", target=f"handoff:{handoff_id}"))
            session.commit()
    return RedirectResponse(f"/ban-giao/{handoff_id}", status_code=303)


@router.post("/ban-giao/{handoff_id}/chuyen")
def reassign(request: Request, handoff_id: int, assignee: str = Form(""), ve: str = Form(""),
             csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    with request.app.state.sessions() as session:
        ticket = session.get(Handoff, handoff_id, with_for_update=True)
        if ticket is None:
            raise HTTPException(404)
        try:
            name = handoff.reassign(session, ticket, session.get(Contact, ticket.contact_id),
                                    int(assignee) if assignee.isdecimal() else None, user)
            session.commit()
            message = {"xong": f"Đã giao phiếu cho {name}. App đang báo Zalo." if name else
                       "Đã trả phiếu về hàng chờ phân."}
        except stages.StageError as exc:
            message = {"loi": str(exc)}
    place = "/ban-giao" if ve == "danh_sach" else f"/ban-giao/{handoff_id}"
    return RedirectResponse(f"{place}?{urlencode(message)}", status_code=303)
