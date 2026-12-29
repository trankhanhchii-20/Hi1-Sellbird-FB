"""Mục Câu trả lời: xem câu mẫu, đề xuất câu mới hoặc bản sửa, CSKH hoặc Quản trị duyệt."""

import re
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import answers, learn
from app.models import Answer, AuditLog, User, utcnow
from app.policy import VIETNAM
from app.textutil import mask_pii
from app.web import INBOX_ROLES, check_csrf, csrf_token, inbox_user, reader_user, templates

router = APIRouter()


def back(**message: str) -> RedirectResponse:
    return RedirectResponse(f"/cau-tra-loi?{urlencode(message)}", status_code=303)


def current(request: Request, session) -> list:
    folder = Path(request.app.state.settings.knowledge_dir)
    return answers.load(session, folder, utcnow().astimezone(VIETNAM).date())


@router.get("/cau-tra-loi")
def listing(request: Request, loi: str = "", xong: str = "", user: User = Depends(reader_user)):
    with request.app.state.sessions() as session:
        docs = [d for d in current(request, session) if d.answer]
        rows = session.execute(select(Answer, User).join(User, User.id == Answer.author_id)
                               .where(Answer.status == "cho_duyet").order_by(Answer.id)).all()
        now = {d.id: d.answer for d in docs}
        waiting = [{"a": a, "author": u.name or u.email, "mine": u.id == user.id, "old": now.get(a.doc_id, ""),
                    "admin_only": learn.admin_only(a.question, a.answer, a.draft_text)}
                   for a, u in rows]
        refused = list(session.scalars(select(Answer).where(
            Answer.status == "tu_choi", Answer.origin != learn.ORIGIN,
            Answer.author_id == user.id).order_by(Answer.id.desc()).limit(5)))
        learned = list(session.scalars(select(Answer).where(
            Answer.status == "da_duyet", Answer.origin == learn.ORIGIN).order_by(Answer.id.desc())))
    return templates.TemplateResponse(request, "answers.html", {
        "learn": [w for w in waiting if w["a"].origin == learn.ORIGIN], "learned": learned,
        "reasons": learn.REASONS, "is_admin": user.role == "admin",
        "docs": docs, "waiting": [w for w in waiting if w["a"].origin != learn.ORIGIN],
        "refused": refused, "can_review": user.role in INBOX_ROLES,
        "limit": answers.MAX_ANSWER, "csrf": csrf_token(request), "error": loi[:300], "done": xong[:300]})


@router.post("/cau-tra-loi")
def propose(request: Request, doc_id: str = Form(""), question: str = Form(""), answer: str = Form(""),
            csrf: str = Form(""), user: User = Depends(reader_user)):
    check_csrf(request, csrf)
    question, answer = question.strip(), answer.replace("\r\n", "\n").strip()
    with request.app.state.sessions() as session:
        base = ""
        if doc_id:
            doc = next((d for d in current(request, session) if d.id == doc_id and d.answer), None)
            if doc is None:
                raise HTTPException(404)
            question = doc.topic[:300]
            if answer == doc.answer:
                return back(loi="Câu trả lời chưa có gì thay đổi.")
            # Sửa tiếp một câu đã sửa trên web: vẫn so với câu gốc trong tệp.
            earlier = session.scalar(select(Answer).where(Answer.doc_id == doc_id, Answer.status == "da_duyet",
                                                          Answer.answer == doc.answer)
                                     .order_by(Answer.id.desc()).limit(1))
            base = earlier.base if earlier else doc.answer
        error = answers.problem(question, answer)
        if error:
            return back(loi=error)
        row = Answer(doc_id=doc_id, question=question, answer=answer, base=base, status="cho_duyet",
                     author_id=user.id)
        session.add(row)
        session.flush()
        session.add(AuditLog(user_id=user.id, action="soan_cau_mau", target=f"answer:{row.id} {doc_id}".strip()))
        session.commit()
    return back(xong="Đã gửi, chờ CSKH hoặc Quản trị duyệt. Agent chưa dùng câu này.")


@router.post("/cau-tra-loi/{answer_id}")
def review(request: Request, answer_id: int, action: str = Form(""), question: str = Form(""),
           answer: str = Form(""), csrf: str = Form(""), user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    if action not in ("duyet", "tu_choi", "go"):
        raise HTTPException(400)
    with request.app.state.sessions() as session:
        row = session.get(Answer, answer_id, with_for_update=True)
        if row is None:
            raise HTTPException(404)
        learned = row.origin == learn.ORIGIN
        if action == "go" and not learned:
            raise HTTPException(400)
        if row.status != ("da_duyet" if action == "go" else "cho_duyet"):
            return back(loi="Câu này đã có người xử lý.")
        if action == "duyet":
            before = (row.question, row.answer, row.draft_text)
            if learned:  # người duyệt chỉnh được lần cuối, ví dụ bỏ nốt chi tiết riêng của khách
                row.question = mask_pii(question.strip())
                row.answer = mask_pii(answer.replace("\r\n", "\n").strip())
                error = answers.problem(row.question, row.answer)
                if not error and re.search(r"\[(?:tên|SĐT|email|số|địa chỉ)\]", row.answer):
                    error = "Câu trả lời còn chỗ đã che như [tên], [địa chỉ]. Viết lại cho chung rồi duyệt."
                if error:
                    session.rollback()
                    return back(loi=error)
            if user.role != "admin" and learn.admin_only(*before, row.question, row.answer):
                session.rollback()
                return back(loi="Câu về phí, hợp đồng, chính sách: chỉ Quản trị duyệt.")
        if action == "duyet" and learned:
            learn.replace_older(session, row)
        row.status = {"duyet": "da_duyet", "tu_choi": "tu_choi", "go": "da_go"}[action]
        row.reviewer_id, row.reviewed_at = user.id, utcnow()
        session.add(AuditLog(user_id=user.id, action=f"cau_mau_{action}", target=f"answer:{answer_id}"))
        session.commit()
    if action == "duyet" and learned:
        return back(xong="Đã duyệt. Agent dùng làm mẫu khi soạn nháp, chưa tự gửi.")
    return back(xong={"duyet": "Đã duyệt. Agent dùng câu này từ bây giờ.", "tu_choi": "Đã từ chối.",
                      "go": "Đã gỡ. Agent không dùng câu này nữa."}[action])
