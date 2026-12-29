"""Phiếu bàn giao cho nhân viên Merchant."""

import re
from datetime import timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Contact, Conversation, Handoff, Job, Message, Page, User
from app.stages import FUNNEL, StageError, _record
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
FACTS = {"san_pham": "Sản phẩm", "gia": "Giá", "quy_cach": "Quy cách",
         "noi_san_xuat": "Nơi sản xuất", "tinh": "Tỉnh", "dkkd": "Đăng ký kinh doanh",
         "anh": "Bài mẫu",
         "nguoi_quyet_dinh": "Người quyết định"}
VALUES = {
    "anh": {"da_gui_mau": "Đã gửi bài mẫu", "bo_qua": "Khách chưa có ảnh", "cho_ten": "Có ảnh, chờ tên"},
    "dkkd": {"co": "Có rồi", "chua": "Chưa đăng ký"},
}


def fact(contact: Contact, key: str) -> str:
    """Điều nhà bán đã nói, viết cho người đọc; "" khi chưa có."""
    value = (contact.facts or {}).get(key) or ""
    return VALUES.get(key, {}).get(value, value)


def draft_summary(session: Session, contact: Contact) -> str:
    """Tóm tắt ghép từ dữ liệu đã có, không nhờ AI, để nhân viên sửa trước khi gửi."""
    conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
    messages = list(session.scalars(
        select(Message).where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(12)))[::-1]
    lines = [f"{label}: {fact(contact, key) or 'chưa hỏi được'}" for key, label in FACTS.items()]
    lines += ["", "Nhu cầu: ", "", "Trao đổi gần nhất:"]
    lines += [
        f"- {m.created_at.astimezone(VIETNAM):%d/%m %H:%M} "
        f"{'Nhà bán' if m.direction == 'in' else 'Hi1'}: {mask_pii(m.text)[:300]}"
        for m in messages]
    return "\n".join(lines)


def summary_parts(text: str) -> dict:
    """Tách tóm tắt để hiện cho dễ đọc: thông tin "nhãn: giá trị", lưu ý và trao đổi gần nhất."""
    parts = {"facts": [], "notes": [], "talk": []}
    talking = False
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        label, colon, value = line.partition(":")
        if line.startswith("Trao đổi gần nhất"):
            talking = True
        elif talking:
            said = re.match(r"- (\d\d/\d\d \d\d:\d\d) (Nhà bán|Hi1): ?(.*)", line)
            if said or not parts["talk"]:
                at, who, words = said.groups() if said else ("", "", line)
                parts["talk"].append({"at": at, "who": who, "text": words})
            else:  # tin nhiều dòng
                parts["talk"][-1]["text"] += "\n" + line
        elif colon and len(label) <= 24:
            parts["facts"].append((label, value.strip()))
        else:
            parts["notes"].append(line)
    return parts


def open_ticket(session: Session, contact: Contact) -> Handoff | None:
    """Phiếu chưa ai nhận. Mỗi nhà bán chỉ có một phiếu như vậy; có thêm thông tin thì cập nhật nó."""
    return session.scalar(select(Handoff).where(Handoff.contact_id == contact.id, Handoff.accepted_at.is_(None))
                          .order_by(Handoff.id.desc()).limit(1))


def page_merchant(session: Session, contact: Contact) -> int | None:
    """Nhân viên Merchant phụ trách Page này, nếu admin đã chọn và tài khoản còn dùng."""
    page = session.get(Page, contact.page_id)
    user = session.get(User, page.merchant_id) if page.merchant_id else None
    return user.id if user and user.active and user.role == "merchant" else None


def announce(session: Session, handoff: Handoff) -> None:
    """Xếp việc báo Merchant, trừ khi phiếu này đã báo hoặc đang chờ báo."""
    if handoff.notified_at:
        return
    waiting = session.scalars(select(Job).where(Job.kind == "bao_merchant", Job.status.in_(("pending", "running"))))
    if not any(job.payload.get("handoff_id") == handoff.id for job in waiting):
        session.add(Job(kind="bao_merchant", payload={"handoff_id": handoff.id}))


def reassign(session: Session, ticket: Handoff, contact: Contact, assignee_id: int | None, user: User) -> str:
    """Điều chuyển phiếu. Người mới phải nhận lại phiếu và được báo Zalo. Trả về tên nơi nhận."""
    if contact.erased_at:
        raise StageError("Dữ liệu người này đã xóa.")
    if contact.opted_out_at or (contact.facts or {}).get("yeu_cau_xoa"):
        raise StageError("Người này đã từ chối liên hệ, không chuyển phiếu nữa.")
    person = session.get(User, assignee_id) if assignee_id else None
    if assignee_id and (not person or not person.active or person.role != "merchant"):
        raise StageError("Người phụ trách phải là nhân viên Merchant đang làm việc.")
    if ticket.assignee_id == assignee_id:
        raise StageError("Phiếu đang do đúng người này phụ trách.")
    old, ticket.assignee_id = ticket.assignee_id, assignee_id
    ticket.accepted_at = ticket.accepted_by = ticket.notified_at = None
    ticket.notify_result = ""
    pending = session.scalars(select(Job).where(Job.kind == "bao_merchant", Job.status == "pending"))
    if not any(job.payload.get("handoff_id") == ticket.id for job in pending):
        session.add(Job(kind="bao_merchant", payload={"handoff_id": ticket.id}))
    session.add(AuditLog(user_id=user.id, action="dieu_chuyen_phieu",
                         target=f"handoff:{ticket.id} {old or 'ca_doi'} -> {assignee_id or 'ca_doi'}"))
    return (person.name or person.email) if person else "cả đội Merchant"


def take_over(session: Session, contact: Contact, actor: str) -> None:
    """Merchant phụ trách từ đây: agent thôi hỏi và thôi tự gửi."""
    if contact.stage in FUNNEL[:-1]:
        _record(session, contact, "da_chuyen_merchant", actor)
        conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
        conversation.handled_by = "merchant"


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
    handoff = open_ticket(session, contact) or Handoff(contact_id=contact.id)
    handoff.summary, handoff.checklist = summary.strip()[:8000], {k: k in items for k in CHECKLIST}
    handoff.assignee_id = assignee.id if assignee else None
    session.add(handoff)
    _record(session, contact, "da_chuyen_merchant", user.email if user else "agent")
    conversation = session.scalar(select(Conversation).where(Conversation.contact_id == contact.id))
    conversation.handled_by, conversation.needs_human, conversation.note = "merchant", False, ""
    session.flush()
    announce(session, handoff)
    session.add(AuditLog(user_id=user.id if user else None, action="ban_giao", target=f"handoff:{handoff.id}"))
    return handoff


def display_name(contact: Contact, page: Page) -> str:
    if contact.erased_at:
        return "(đã xóa dữ liệu)"
    return (contact.facts or {}).get("san_pham") or contact.name or f"Khách …{contact.psid[-4:]}"
