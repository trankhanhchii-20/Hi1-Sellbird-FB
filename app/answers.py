"""Câu trả lời mẫu soạn trên web. Tệp trong knowledge/ là gốc; bản sửa đã duyệt thì thay hoặc thêm vào."""

import re
from dataclasses import replace
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import knowledge
from app.learn import ORIGIN
from app.models import Answer
from app.textutil import find_phone, needs_human_topic

MAX_ANSWER = 1500


def problem(question: str, answer: str) -> str:
    """Vì sao chưa lưu được; "" là được."""
    if len(question) < 5 or len(answer) < 10:
        return "Cần đủ câu hỏi và câu trả lời."
    if len(question) > 300 or len(answer) > MAX_ANSWER:
        return f"Câu hỏi tối đa 300 ký tự, câu trả lời tối đa {MAX_ANSWER} ký tự."
    if re.search(r"\[CẦN|[{}]", answer, re.IGNORECASE):
        return "Câu trả lời còn chỗ [CẦN XÁC NHẬN] hoặc dấu ngoặc nhọn."
    if find_phone(answer):
        return "Không ghi số điện thoại cá nhân trong câu trả lời mẫu. Hotline 1900 thì được."
    return ""


def _body(question: str, answer: str) -> str:
    return f"Câu hỏi: {question}\nTrả lời: {answer}"


def merge(docs: list[knowledge.Doc], approved: list[Answer]) -> list[knowledge.Doc]:
    """approved xếp cũ trước. Câu gốc đã đổi trong tệp sau khi sửa trên web thì theo tệp."""
    result = {doc.id: doc for doc in docs}
    originals = dict(result)
    for row in approved:
        if row.doc_id in originals:
            old = originals[row.doc_id]
            if old.answer == row.base:
                result[old.id] = replace(old, answer=row.answer, body=old.body.replace(old.answer, row.answer),
                                         auto=old.auto and not needs_human_topic(row.answer))
        elif not row.doc_id or row.doc_id.startswith("web-"):
            key = row.doc_id or f"web-{row.id}"
            result[key] = knowledge.Doc(
                id=key, topic=row.question, body=_body(row.question, row.answer), approved_by=str(row.reviewer_id),
                expires=None, keywords=(row.question,), answer=row.answer, auto=False)
    return list(result.values())


def load(session: Session, folder: Path, today: date) -> list[knowledge.Doc]:
    """Kho kiến thức agent dùng: tệp đã duyệt cộng câu đã duyệt trên web."""
    # Câu học từ bản sửa không vào kho chung: learn.samples_for chọn riêng vài câu giống câu khách hỏi.
    approved = list(session.scalars(select(Answer).where(Answer.status == "da_duyet", Answer.origin != ORIGIN)
                                    .order_by(Answer.id)))
    return merge(knowledge.load(folder, today), approved)
