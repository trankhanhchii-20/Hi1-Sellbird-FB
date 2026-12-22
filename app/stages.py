"""Quy tắc chuyển giai đoạn.

Agent chỉ tự đi tới "Đủ điều kiện". "Muốn mở shop" và "Không phù hợp" agent chỉ đề xuất.
"Đã chuyển Merchant" chỉ xảy ra khi người lập phiếu bàn giao. Người thì sửa tay được, kể cả lùi.
"""

from sqlalchemy.orm import Session

from app.models import STAGES, Contact, StageEvent

FUNNEL = ("moi", "dang_tu_van", "du_dieu_kien", "muon_mo_shop", "da_chuyen_merchant")
AGENT_LIMIT = "du_dieu_kien"
LOST_STAGES = ("khong_phu_hop", "khong_quan_tam")
LOST_REASONS = {
    "khong_hop_nganh_hang": "Không hợp ngành hàng",
    "khong_quan_tam": "Không quan tâm",
    "lo_phi": "Lo phí",
    "da_ban_san_khac": "Đã bán sàn khác",
    "ngai_cong_nghe": "Ngại công nghệ",
    "im_lang": "Im lặng",
    "khac": "Khác",
}


class StageError(ValueError):
    pass


def _record(session: Session, contact: Contact, to: str, actor: str, reason: str | None = None) -> None:
    session.add(StageEvent(contact_id=contact.id, from_stage=contact.stage, to_stage=to, actor=actor,
                           lost_reason=reason))
    contact.stage = to
    if contact.proposed_stage == to:
        contact.proposed_stage = None


def agent_advance(session: Session, contact: Contact, to: str) -> bool:
    """Chỉ tiến, không quá "Đủ điều kiện", không đụng nhánh đã dừng."""
    if contact.stage not in FUNNEL or to not in FUNNEL:
        return False
    if not FUNNEL.index(contact.stage) < FUNNEL.index(to) <= FUNNEL.index(AGENT_LIMIT):
        return False
    _record(session, contact, to, "agent")
    return True


def manual_move(session: Session, contact: Contact, to: str, actor: str, reason: str = "") -> None:
    if to not in STAGES:
        raise StageError("Giai đoạn không hợp lệ.")
    if contact.opted_out_at:
        raise StageError("Người này đã từ chối liên hệ, không chuyển giai đoạn được.")
    if to in ("da_chuyen_merchant", "tu_choi_lien_he"):
        raise StageError("Dùng Chuyển Merchant, hoặc nút từ chối liên hệ trong Hộp thư.")
    if to in LOST_STAGES and reason not in LOST_REASONS:
        raise StageError("Hãy chọn lý do.")
    if to != contact.stage:
        _record(session, contact, to, actor, reason if to in LOST_STAGES else None)
        contact.proposed_stage = None


def apply_facts(session: Session, contact: Contact, result) -> None:
    """Ghi thông tin agent nghe được và tự tiến / đề xuất giai đoạn."""
    facts = dict(contact.facts or {})
    for key in ("san_pham", "tinh", "nguoi_quyet_dinh"):
        value = getattr(result, key).strip()[:300]
        if value:
            facts[key] = value
    if result.hop_nganh != "chua_ro":
        facts["hop_nganh"] = result.hop_nganh
    contact.facts = facts
    if contact.category != "nha_ban":
        return
    if facts.get("san_pham"):
        agent_advance(session, contact, "dang_tu_van")
    if facts.get("hop_nganh") == "co" and facts.get("san_pham") and facts.get("nguoi_quyet_dinh"):
        agent_advance(session, contact, "du_dieu_kien")
    if contact.stage in FUNNEL[:3]:
        if result.dong_y_mo_shop:
            contact.proposed_stage = "muon_mo_shop"
        elif facts.get("hop_nganh") == "khong":
            contact.proposed_stage = "khong_phu_hop"
