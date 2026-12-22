"""Đổi bảng câu hỏi (CSV) thành tệp kho kiến thức. Chỉ nhận dòng đã duyệt và điền đủ."""

import csv
import hashlib
import re
from datetime import date
from pathlib import Path

import yaml

from app.textutil import fold

TOPICS = {
    "gioi_thieu": "Giới thiệu, uy tín",
    "uu_dai": "Ưu đãi",
    "phi_hoa_hong": "Phí, hoa hồng",
    "ho_so": "Hồ sơ, điều kiện mở shop",
    "san_pham": "Sản phẩm, chất lượng",
    "van_hanh": "Đơn hàng, thanh toán, giao, đổi trả",
    "lo_ngai": "Lo ngại, từ chối",
    "ho_tro": "Hỗ trợ sử dụng",
    "chuyen_nguoi": "Cần nhân viên (hợp đồng, gọi điện, tổ chức)",
    "ngoai_pham_vi": "Người mua, ngoài phạm vi",
}


def _document(row: dict) -> tuple[str, str]:
    """(mã, nội dung tệp). ValueError nêu lý do bỏ qua."""
    value = {k.strip(): str(v or "").strip() for k, v in row.items() if k}
    question = value.get("câu hỏi khách hay hỏi", "")
    variants = value.get("cách khách khác hỏi cùng ý", "")
    answer = value.get("câu trả lời đề xuất", "")
    reviewer = value.get("người duyệt", "")
    if not question or not answer:
        raise ValueError("thiếu câu hỏi hoặc câu trả lời")
    if not reviewer:
        raise ValueError("chưa có người duyệt")
    if re.search(r"\[CẦN|\{", answer, re.IGNORECASE):
        raise ValueError("câu trả lời còn chỗ [CẦN XÁC NHẬN] hoặc {xưng hô}")
    code = re.sub(r"[^a-z0-9-]+", "-", fold(value.get("mã", ""))).strip("-")
    code = code or hashlib.sha256(question.encode()).hexdigest()[:8]
    topic = value.get("chủ đề", "")
    if topic and topic not in TOPICS:
        raise ValueError(f"chủ đề '{topic}' không có trong danh sách")
    meta = {"id": f"faq-{code}", "chu_de": f"{TOPICS.get(topic, '')}: {question}".lstrip(": "),
            "nguon": value.get("nguồn", ""), "nguoi_duyet": reviewer}
    expires = value.get("hạn hiệu lực", "")
    if expires:
        try:
            meta["hieu_luc_den"] = date.fromisoformat(expires)
        except ValueError:
            raise ValueError("hạn hiệu lực phải dạng 2027-06-30") from None
    keywords = value.get("từ khóa", "").split(";") + variants.split(";")
    meta["tu_khoa"] = [k.strip() for k in keywords if k.strip()]
    meta["tu_dong"] = fold(value.get("được tự gửi (có/không)", "")) == "co"
    meta["tra_loi_mau"] = answer
    head = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)
    body = f"Câu hỏi: {question}\nCách hỏi khác: {variants}\nTrả lời: {answer}\n"
    return code, f"---\n{head}---\n{body}"


def run(csv_path: Path, folder: Path) -> tuple[list[str], list[str]]:
    """Ghi lại toàn bộ faq-*.md theo bảng: dòng bị gỡ hoặc mất duyệt thì tệp cũ cũng mất."""
    documents, skipped = {}, []
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            try:
                code, text = _document(row)
                if code in documents:
                    raise ValueError(f"trùng mã {code}")
                documents[code] = text
            except ValueError as exc:
                skipped.append(f"dòng {number}: {exc}")
    if not documents:
        return [], skipped  # bảng sai cột hoặc chưa duyệt gì thì không xóa kho đang có
    for old in folder.glob("faq-*.md"):
        old.unlink()
    for code, text in documents.items():
        (folder / f"faq-{code}.md").write_text(text, encoding="utf-8")
    return sorted(documents), skipped
