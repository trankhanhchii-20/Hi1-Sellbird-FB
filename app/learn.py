"""Học từ bản soạn mà CSKH đã sửa: lọc thông tin riêng, bỏ sửa nhỏ, gộp câu trùng. Người duyệt rồi mới dùng."""

import logging
import re
import unicodedata
from difflib import SequenceMatcher

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.knowledge import Doc
from app.models import Answer, Contact, Conversation, Draft, Message
from app.textutil import DISCLOSURE, fold, mask_pii, needs_human_topic

log = logging.getLogger("hi1.learn")
ORIGIN = "sua_nhap"  # Answer.origin của câu học từ bản sửa
PREFIX = "hoc-"  # id nguồn của câu đã học; bản soạn có nguồn này thì không tự gửi
LEARN_KINDS = ("ai", "faq")
MAX_SAMPLES = 3
SIMILAR = 0.34  # đủ giống để đưa làm mẫu
_POLICY = re.compile(r"\b(?:chính sách|đổi trả|trả hàng|bồi thường|thuế|chinh sach|doi tra|tra hang|boi thuong)\b")

REASONS = {"sai_thong_tin": "Sai thông tin", "sai_giong": "Sai giọng", "thieu_y": "Thiếu ý",
           "rieng_khach": "Chỉ hợp khách này"}
SMALL_EDIT = 0.93  # giống bản cũ hơn mức này thì coi là sửa nhỏ
SAME_QUESTION = 0.8

_LONG_NUMBER = re.compile(r"(?<!\d)(?!1[89]00)\d(?:[ .\-]?\d){8,}(?!\d)")  # số giấy tờ, tài khoản; chừa tổng đài
_UPPER = "A-ZĐÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
_PLACE = r"(?:số nhà|ngõ|ngách|hẻm|đường|phố|phường|xã|thị trấn|thôn|ấp|khu phố|quận|huyện)"
_ADDRESS = re.compile(
    rf"(?:\b(?:số\s+)?\d+[\w/]*,?\s+)?\b(?i:{_PLACE})\s+(?:\d+[\w/]*|[{_UPPER}]\w*(?:\s+[{_UPPER}]\w*)*)")
# Messenger chưa cho biết tên khách, nên bắt cả "chị Lan", "tên là Nam". Sau lời xưng hô phải là chữ viết hoa.
_NAME = rf"[{_UPPER}][^\W\d_]*(?:\s+[{_UPPER}][^\W\d_]*){{0,3}}(?!\w)"
_CALLED = re.compile(rf"(?<!\w)((?i:anh|chị|cô|chú|bác))\s+(?!(?i:anh|chị|cô|chú|bác|em)(?!\w)){_NAME}")
_IS_NAMED = re.compile(rf"(?<!\w)((?i:tên(?:\s+(?:em|chị|anh|mình|tôi))?(?:\s+là)?))\s+{_NAME}")
_COURTESY = {"anh", "chi", "em", "minh", "ban", "a", "da", "nhe", "nha", "a/chi", "oi", "vang", "co", "chu", "bac"}
_COMMON = _COURTESY | {"cho", "hoi", "la", "thi", "co", "khong", "duoc", "muon", "o", "tren", "nay", "voi", "va",
                       "cua", "gi", "the", "nao", "sao", "ben", "hi1", "toi"}


def scrub(text: str, name: str | None = None) -> str:
    """Bỏ tên khách, SĐT, email, dãy số dài và địa chỉ. Người duyệt vẫn đọc lại lần cuối."""
    text = unicodedata.normalize("NFC", str(text or ""))
    # SĐT đúng dạng trước, rồi dãy dài; nếu để mask_pii chạy trước, số căn cước sẽ còn sót đuôi.
    text = mask_pii(_LONG_NUMBER.sub(lambda m: mask_pii(m[0]) if len(re.sub(r"\D", "", m[0])) <= 11 else "[số]", text))
    text = _ADDRESS.sub("[địa chỉ]", text)
    words = unicodedata.normalize("NFC", name or "").split()
    # Cả họ tên trước, rồi từng chữ viết hoa: khách tên "Hoa" không làm mất chữ "hoa" thường.
    for part in [" ".join(words)] * (len(words) > 1) + [w for w in words if len(w) > 1]:
        flags = re.IGNORECASE if " " in part else 0
        text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)", "[tên]", text, flags=flags)
    text = _IS_NAMED.sub(r"\1 [tên]", _CALLED.sub(r"\1", text))
    text = re.sub(r"\[tên\](?:\s+\[tên\])+", "[tên]", text)
    return re.sub(r"(?i)\b(anh|chị|cô|chú|bác|bạn|em)\s+\[tên\]", r"\1", text).strip()


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def worth_learning(before: str, after: str, reason: str = "") -> bool:
    """Sửa đáng học: đổi con số, đổi có/không, hoặc đổi đủ nhiều chữ. Có chọn lý do thì chỉ cần khác chữ."""
    if reason == "rieng_khach":
        return False
    old, new = _words(before), _words(after)
    if old == new:
        return False
    if reason in REASONS:
        return True
    keep = {"không", "chưa", "miễn", "đừng"}
    if [w for w in old if w.isdigit() or w in keep] != [w for w in new if w.isdigit() or w in keep]:
        return True
    old, new = ([w for w in side if fold(w) not in _COURTESY] for side in (old, new))
    return SequenceMatcher(None, old, new, autojunk=False).ratio() < SMALL_EDIT


def likeness(a: str, b: str) -> float:
    """0 đến 1: hai câu hỏi giống nhau tới đâu, không kể dấu và chữ xưng hô."""
    left, right = ({w for w in re.findall(r"\w+", fold(text)) if w not in _COMMON} for text in (a, b))
    return len(left & right) / len(left | right) if left and right else 0.0


def admin_only(*texts: str) -> bool:
    """Câu về phí, hợp đồng, chính sách: chỉ Quản trị duyệt."""
    return any(needs_human_topic(text) or _POLICY.search(unicodedata.normalize("NFC", text).lower()) for text in texts)


def _question(session: Session, draft: Draft) -> str:
    """Các tin khách gõ liền nhau mà bản soạn này trả lời; bỏ tin bấm nút."""
    last = session.get(Message, draft.in_reply_to) if draft.in_reply_to else None
    if last is None:
        return ""
    lines = []
    for message in session.scalars(
            select(Message).where(Message.conversation_id == draft.conversation_id,
                                  Message.created_at <= last.created_at)
            .order_by(Message.created_at.desc(), Message.id.desc()).limit(12)):
        if message.direction != "in":
            break
        if message.text and not message.payload:
            lines.insert(0, message.text)
    return "\n".join(lines)


def capture(sessions: sessionmaker, draft_id: int, before: str, user_id: int, reason: str = "") -> None:
    """Gọi sau khi bản đã sửa được gửi. Lỗi ở đây không được làm hỏng việc gửi tin."""
    try:
        with sessions() as session:
            _capture(session, session.get(Draft, draft_id), before, user_id, reason if reason in REASONS else "")
            session.commit()
    except Exception as exc:
        log.error("Không lưu được bản sửa của draft %s: %s", draft_id, type(exc).__name__)


def _capture(session: Session, draft: Draft, before: str, user_id: int, reason: str) -> None:
    # Lời giới thiệu do mã thêm vào, không phải nội dung để học.
    before, after = before.removeprefix(DISCLOSURE), draft.text.removeprefix(DISCLOSURE)
    if draft.kind not in LEARN_KINDS or not worth_learning(before, after, reason):
        return
    contact = session.get(Contact, session.get(Conversation, draft.conversation_id, with_for_update=True).contact_id)
    question = scrub(_question(session, draft), contact.name)[:300]
    if contact.erased_at or len(question) < 5:
        return
    answer = scrub(after, contact.name)
    for old in session.scalars(select(Answer).where(
            Answer.origin == ORIGIN, Answer.status.in_(("cho_duyet", "da_duyet"))).with_for_update()):
        if likeness(old.question, question) >= SAME_QUESTION and not worth_learning(old.answer, answer):
            old.seen += 1
            return
    session.add(Answer(origin=ORIGIN, question=question, answer=answer, draft_text=scrub(before, contact.name),
                       reason=reason, status="cho_duyet", author_id=user_id, conversation_id=draft.conversation_id))


def samples_for(session: Session, question: str) -> list[Doc]:
    """Vài câu đã duyệt giống câu khách hỏi nhất; bằng nhau thì lấy câu mới hơn."""
    rows = session.scalars(select(Answer).where(Answer.origin == ORIGIN, Answer.status == "da_duyet"))
    ranked = sorted(((likeness(row.question, question), row.id, row) for row in rows), reverse=True)
    return [Doc(id=f"{PREFIX}{row.id}", topic=row.question, body=row.answer, approved_by=str(row.reviewer_id),
                expires=None, keywords=(), answer=row.answer, auto=False)
            for score, _, row in ranked[:MAX_SAMPLES] if score >= SIMILAR]


def replace_older(session: Session, row: Answer) -> None:
    """Duyệt câu mới cho cùng câu hỏi thì gỡ câu cũ, để agent không nhận hai mẫu trái nhau."""
    for old in session.scalars(select(Answer).where(Answer.origin == ORIGIN, Answer.status == "da_duyet")):
        if likeness(old.question, row.question) >= SAME_QUESTION:
            old.status = "da_go"


def forget(session: Session, conversation_id: int) -> None:
    """Khách xóa dữ liệu: bỏ câu chưa duyệt; câu đã duyệt không còn thông tin riêng nên chỉ cắt liên kết."""
    mine = Answer.conversation_id == conversation_id
    session.execute(delete(Answer).where(mine, Answer.status != "da_duyet"))
    session.execute(update(Answer).where(mine).values(conversation_id=None, draft_text=""))
