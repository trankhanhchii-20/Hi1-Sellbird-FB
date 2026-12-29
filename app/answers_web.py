"""Mục Câu trả lời: xem câu mẫu, đề xuất câu mới hoặc bản sửa, CSKH hoặc Quản trị duyệt."""

from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app import answers
from app.models import Answer, AuditLog, User, utcnow
from app.policy import VIETNAM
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
        waiting = [{"a": a, "author": u.name or u.email, "mine": u.id == user.id, "old": now.get(a.doc_id, "")}
                   for a, u in rows]
        refused = list(session.scalars(select(Answer).where(
            Answer.status == "tu_choi", Answer.author_id == user.id).order_by(Answer.id.desc()).limit(5)))
    return templates.TemplateResponse(request, "answers.html", {
        "docs": docs, "waiting": waiting, "refused": refused, "can_review": user.role in INBOX_ROLES,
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
def review(request: Request, answer_id: int, action: str = Form(""), csrf: str = Form(""),
           user: User = Depends(inbox_user)):
    check_csrf(request, csrf)
    if action not in ("duyet", "tu_choi"):
        raise HTTPException(400)
    with request.app.state.sessions() as session:
        row = session.get(Answer, answer_id, with_for_update=True)
        if row is None:
            raise HTTPException(404)
        if row.status != "cho_duyet":
            return back(loi="Câu này đã có người xử lý.")
        row.status = "da_duyet" if action == "duyet" else "tu_choi"
        row.reviewer_id, row.reviewed_at = user.id, utcnow()
        session.add(AuditLog(user_id=user.id, action=f"cau_mau_{action}", target=f"answer:{answer_id}"))
        session.commit()
    return back(xong="Đã duyệt. Agent dùng câu này từ bây giờ." if action == "duyet" else "Đã từ chối.")
