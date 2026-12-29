"""Bảng dữ liệu. Thời gian luôn lưu có múi giờ (UTC)."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("seller_dev", "merchant", "sub_admin", "ceo", "admin")
ROLE_NAMES = {"seller_dev": "CSKH", "merchant": "Nhân viên Merchant", "sub_admin": "Sub-admin", "ceo": "CEO",
              "admin": "Quản trị"}
MERCHANT_ROLES = ("merchant", "sub_admin")  # nhận được phiếu; Sub-admin là nhân viên Merchant kiêm thử nghiệm
CATEGORIES = ("chua_phan_loai", "nha_ban", "nguoi_mua", "doi_tac_khac", "spam")
STAGES = {
    "moi": "Mới",
    "dang_tu_van": "Đang tư vấn",
    "du_dieu_kien": "Đủ điều kiện",
    "muon_mo_shop": "Muốn mở shop",
    "da_chuyen_merchant": "Đã chuyển Merchant",
    "khong_phu_hop": "Không phù hợp",
    "khong_quan_tam": "Không quan tâm",
    "tu_choi_lien_he": "Từ chối liên hệ",
}
CATEGORY_LABELS = {
    "chua_phan_loai": "Chưa phân loại",
    "nha_ban": "Nhà bán",
    "nguoi_mua": "Người mua",
    "doi_tac_khac": "Đối tác/khác",
    "spam": "Spam",
}
AUTONOMY_LEVELS = ("duyet_tat_ca", "tu_gui_cau_mau", "tu_gui_mac_dinh")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s",
    })
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Id:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)


class Page(Id, Base):
    __tablename__ = "pages"
    fb_page_id: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    token_enc: Mapped[str | None] = mapped_column(Text)
    autonomy_level: Mapped[str] = mapped_column(Text, default="duyet_tat_ca")
    auto_send_paused: Mapped[bool] = mapped_column(default=False)
    auto_flow: Mapped[bool] = mapped_column(default=False, server_default="false")  # phễu tự động
    auto_comment: Mapped[bool] = mapped_column(default=False, server_default="false")  # tự nhắn người bình luận
    auto_link: Mapped[bool] = mapped_column(default=False, server_default="false")  # tự gửi link nộp hồ sơ
    notice: Mapped[str] = mapped_column(Text, default="", server_default="")  # vì sao hệ thống tự dừng; "" là ổn
    auto_groups: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # id câu mẫu được bật
    # Tin tự động đặt bên Meta Business Suite, cách nhau một dòng trống: để không nhầm là nhân viên trả lời.
    meta_auto_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # bỏ, thay bằng merchant_ids; xóa ở bản sau
    # Các nhân viên Merchant phụ trách Page; CSKH chọn ai nhận từng phiếu.
    merchant_ids: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # Phiếu mới báo ai: tắt là CSKH để họ phân; bật là cả đội Merchant của Page, ai nhận trước thì phụ trách.
    notify_team: Mapped[bool] = mapped_column(default=False, server_default="false")


class User(Id, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    name: Mapped[str] = mapped_column(Text, default="", server_default="")
    zalo_chat_id: Mapped[str] = mapped_column(Text, default="", server_default="")  # nơi nhận phiếu của riêng họ


class Contact(Id, Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("page_id", "psid"),)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    psid: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    phone_enc: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, default="chua_phan_loai")
    segment: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, default="moi", index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    facts: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")  # sản phẩm, tỉnh...
    proposed_stage: Mapped[str | None] = mapped_column(Text)  # agent đề xuất, người xác nhận
    first_cta_ref: Mapped[str] = mapped_column(Text, default="organic")
    first_source: Mapped[str] = mapped_column(Text, default="messenger")
    consent_at: Mapped[datetime | None]
    opted_out_at: Mapped[datetime | None]
    retain_until: Mapped[datetime | None]
    reminded_at: Mapped[datetime | None]  # đã soạn tin nhắc (tối đa một lần)
    call_task_at: Mapped[datetime | None]  # đã tạo việc gọi điện
    person_key: Mapped[int | None]  # giữ số đếm "một người" sau khi xóa SĐT
    erased_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Conversation(Id, Base):
    __tablename__ = "conversations"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"), unique=True)
    window_expires_at: Mapped[datetime | None]
    window_basis: Mapped[str | None] = mapped_column(Text)
    handled_by: Mapped[str] = mapped_column(Text, default="agent")
    needs_human: Mapped[bool] = mapped_column(default=False, server_default="false")
    note: Mapped[str] = mapped_column(Text, default="", server_default="")  # vì sao cần người
    held_at: Mapped[datetime | None]  # lần cuối gửi câu hẹn ngoài giờ
    last_message_at: Mapped[datetime | None] = mapped_column(index=True)


class Message(Id, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    mid: Mapped[str] = mapped_column(Text, unique=True)
    direction: Mapped[str] = mapped_column(Text)  # in | out
    text: Mapped[str] = mapped_column(Text, default="")
    sent_by: Mapped[str] = mapped_column(Text)  # nha_ban | page | agent | meta (tin tự động của Meta)
    payload: Mapped[str] = mapped_column(Text, default="", server_default="")  # nút khách bấm
    image_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime]


class Comment(Id, Base):
    __tablename__ = "comments"
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    comment_id: Mapped[str] = mapped_column(Text, unique=True)
    private_replied_at: Mapped[datetime | None]
    auto_at: Mapped[datetime | None]  # lúc agent tự nhắn riêng; để đếm giới hạn mỗi ngày
    post_id: Mapped[str] = mapped_column(Text, default="", server_default="")
    from_id: Mapped[str] = mapped_column(Text, default="", server_default="")
    from_name: Mapped[str] = mapped_column(Text, default="", server_default="")
    text: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(Text, default="moi", server_default="moi")
    error: Mapped[str | None] = mapped_column(Text)  # lỗi gửi, hoặc vì sao agent để lại cho nhân viên
    reply_text: Mapped[str] = mapped_column(Text, default="", server_default="")  # để nhận ra echo của chính tin này
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, server_default=func.now())


class Draft(Id, Base):
    __tablename__ = "drafts"
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    needs_human: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(Text, default="cho_duyet")
    kind: Mapped[str] = mapped_column(Text, default="ai", server_default="ai")  # ai|faq|hen|nhac|kich_ban|mau_bai
    quick_replies: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # [[tên, payload]]
    auto: Mapped[bool] = mapped_column(default=False, server_default="false")
    error: Mapped[str | None] = mapped_column(Text)
    in_reply_to: Mapped[int | None] = mapped_column(ForeignKey("messages.id"))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class StageEvent(Id, Base):
    __tablename__ = "stage_events"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"), index=True)
    from_stage: Mapped[str | None] = mapped_column(Text)
    to_stage: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    lost_reason: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Handoff(Id, Base):
    __tablename__ = "handoffs"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    summary: Mapped[str] = mapped_column(Text)
    checklist: Mapped[dict] = mapped_column(JSON, default=dict)
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notified_at: Mapped[datetime | None]
    accepted_at: Mapped[datetime | None]
    accepted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notify_result: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class OptOut(Id, Base):
    __tablename__ = "opt_outs"
    __table_args__ = (UniqueConstraint("page_id", "psid"),)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    psid: Mapped[str] = mapped_column(Text)
    phrase: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class Consent(Id, Base):
    __tablename__ = "consents"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    purpose: Mapped[str] = mapped_column(Text)
    text_shown: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class CtaRef(Id, Base):
    __tablename__ = "cta_refs"
    ref: Mapped[str] = mapped_column(Text, unique=True)
    campaign: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")


class MissingQuestion(Id, Base):
    __tablename__ = "missing_questions"
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"))
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="moi")


class Answer(Id, Base):
    """Câu trả lời mẫu soạn trên web. status: cho_duyet | da_duyet | tu_choi | da_go."""

    __tablename__ = "answers"
    doc_id: Mapped[str] = mapped_column(Text, default="", server_default="")  # câu đang sửa; "" là câu mới
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    base: Mapped[str] = mapped_column(Text, default="", server_default="")  # câu gốc trong tệp lúc sửa
    status: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    reviewed_at: Mapped[datetime | None]
    origin: Mapped[str] = mapped_column(Text, default="", server_default="")  # sua_nhap: học từ bản CSKH sửa
    draft_text: Mapped[str] = mapped_column(Text, default="", server_default="")  # bản agent soạn trước khi sửa
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")  # xem learn.REASONS
    seen: Mapped[int] = mapped_column(default=1, server_default="1")  # số lần CSKH sửa giống vậy
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"))  # để xóa theo khách


class WebhookEvent(Id, Base):
    """Hàng đợi sự kiện Meta. payload bị xóa sau khi xử lý xong để không giữ bản sao dữ liệu cá nhân."""

    __tablename__ = "webhook_events"
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True)
    fb_page_id: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    status: Mapped[str] = mapped_column(Text, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(default=utcnow)
    processed_at: Mapped[datetime | None]


class Job(Id, Base):
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    run_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(Text, default="pending")


class AiUsage(Id, Base):
    __tablename__ = "ai_usage"
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=0)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class AuditLog(Id, Base):
    __tablename__ = "audit_log"
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)
