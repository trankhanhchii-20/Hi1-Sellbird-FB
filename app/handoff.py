"""Phiếu bàn giao cho nhân viên Merchant."""

from datetime import timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Contact, Conversation, Handoff, Job, Message, Page, User
from app.stages import StageError, _record
from app.textutil import mask_pii

VIETNAM = timezone(timedelta(hours=7))
# Bảng 9 mục của hi1-onboarding (COO duyệt D-04, 27/11/2026).
CHECKLIST = {
    "1": "Đăng ký kinh doanh (PDF)",
    "2": "Tên shop",
    "3": "SĐT quản trị (không đổi được sau khi tạo shop)",
    "4": "Địa chỉ kho lấy hàng",
    "5": "Logo",
    "6": "Email",
    "7": "Tài khoản ngân hàng đứng tên công ty (không dùng tài khoản cá nhân)",
    "8": "Giấy tờ sản phẩm (công bố, chứng nhận)",
    "9": "Bộ hợp đồng và phụ lục (Hi1 gửi, nhà bán ký và gửi lại)",
}
SEGMENTS = {
    "hop_tac_xa": "Hợp tác xã",
    "co_so_san_xuat": "Cơ sở sản xuất",
    "diem_ban_ocop": "Điểm bán OCOP",
    "ho_kinh_doanh": "Hộ kinh doanh",
}
FACTS = {"san_pham": "Sản phẩm", "gia": "Giá", "tinh": "Tỉnh", "dkkd": "Đăng ký kinh doanh",
         "anh": "Bài mẫu",
         "nguoi_quyet_dinh": "Người quyết định"}


def draft_summary(session: Session, contact: Contact) -> str:
    """Tóm tắt ghép từ dữ liệu đã có, không nhờ AI, để nhân viên sửa trước khi gửi."""
    conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
    messages = list(session.scalars(
        select(Message).where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(12)))[::-1]
    lines = [f"{label}: {(contact.facts or {}).get(key) or 'chưa hỏi được'}" for key, label in FACTS.items()]
    lines += ["", "Nhu cầu: ", "", "Trao đổi gần nhất:"]
    lines += [
        f"- {m.created_at.astimezone(VIETNAM):%d/%m %H:%M} "
        f"{'Nhà bán' if m.direction == 'in' else 'Hi1'}: {mask_pii(m.text)[:300]}"
        for m in messages]
    return "\n".join(lines)


def create(session: Session, contact: Contact, user: User | None, *, summary: str, items: list[str],
           segment: str, assignee_id: int | None) -> Handoff:
    """Lập phiếu, chuyển giai đoạn, dừng tin tự động và xếp việc báo nhân viên Merchant."""
    if contact.erased_at:
        raise StageError("Dữ liệu người này đã xóa.")
    if contact.opted_out_at:
        raise StageError("Người này đã từ chối liên hệ.")
    if contact.stage == "da_chuyen_merchant":
        raise StageError("Đã có phiếu bàn giao.")
    if not summary.strip():
        raise StageError("Cần có tóm tắt.")
    assignee = session.get(User, assignee_id) if assignee_id else None
    if assignee_id and (not assignee or not assignee.active or assignee.role != "merchant"):
        raise StageError("Người phụ trách phải là nhân viên Merchant.")
    contact.segment = segment if segment in SEGMENTS else None
    handoff = Handoff(contact_id=contact.id, summary=summary.strip()[:8000],
                      checklist={k: k in items for k in CHECKLIST},
                      assignee_id=assignee.id if assignee else None)
    session.add(handoff)
    _record(session, contact, "da_chuyen_merchant", user.email if user else "agent")
    conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
    conversation.handled_by, conversation.needs_human, conversation.note = "merchant", False, ""
    session.flush()
    session.add(Job(kind="bao_merchant", payload={"handoff_id": handoff.id}))
    session.add(AuditLog(user_id=user.id if user else None, action="ban_giao", target=f"handoff:{handoff.id}"))
    return handoff


def display_name(contact: Contact, page: Page) -> str:
    if contact.erased_at:
        return "(đã xóa dữ liệu)"
    return (contact.facts or {}).get("san_pham") or contact.name or f"Khách …{contact.psid[-4:]}"
