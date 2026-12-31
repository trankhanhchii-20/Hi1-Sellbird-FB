"""Kho kiến thức: tệp Markdown có front matter. Chỉ tệp đã duyệt và còn hạn mới được dùng."""

import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from app.textutil import fold

log = logging.getLogger("hi1.knowledge")

# Khoảng 300 câu mẫu. Chọn theo từ khóa làm sót câu đúng, nên chỉ dùng khi kho lớn hơn mức này.
MAX_CHARS = 120_000


@dataclass(frozen=True)
class Doc:
    id: str
    topic: str
    body: str
    approved_by: str
    expires: date | None
    keywords: tuple[str, ...]
    answer: str  # câu trả lời mẫu, gửi nguyên văn được
    auto: bool

    def usable(self, today: date) -> bool:
        return bool(self.approved_by) and (self.expires is None or self.expires >= today)


def parse(text: str) -> Doc | None:
    match = re.match(r"\A---\n(.*?)\n---\n?(.*)\Z", text, re.DOTALL)
    if not match:
        return None
    meta = yaml.safe_load(match.group(1)) or {}
    if not meta.get("id"):
        return None
    expires = meta.get("hieu_luc_den")
    if expires and not isinstance(expires, date):
        expires = date.fromisoformat(str(expires))
    return Doc(
        id=str(meta["id"]), topic=str(meta.get("chu_de") or ""), body=match.group(2).strip(),
        approved_by=str(meta.get("nguoi_duyet") or "").strip(), expires=expires or None,
        keywords=tuple(str(k) for k in meta.get("tu_khoa") or []),
        answer=str(meta.get("tra_loi_mau") or "").strip(), auto=meta.get("tu_dong") is True)


def load(folder: Path, today: date) -> list[Doc]:
    docs, seen = [], set()
    for path in sorted(folder.glob("*.md")):
        try:
            doc = parse(path.read_text(encoding="utf-8"))
        except (ValueError, yaml.YAMLError) as exc:
            log.warning("Bỏ qua %s: %s", path.name, type(exc).__name__)
            continue
        if doc and doc.usable(today) and doc.id not in seen:
            seen.add(doc.id)
            docs.append(doc)
    return docs


def select_docs(docs: list[Doc], query: str, budget_chars: int = MAX_CHARS) -> list[Doc]:
    """Kho vừa mức thì đưa hết, phần này được cache; quá mức mới xếp theo từ khóa."""
    if sum(len(d.body) for d in docs) <= budget_chars:
        return docs
    words = set(re.findall(r"\w{2,}", fold(query)))

    def score(doc: Doc) -> int:
        hits = sum(10 for k in doc.keywords if fold(k) in fold(query))
        return hits + len(words & set(re.findall(r"\w{2,}", fold(doc.topic + " " + doc.body))))

    chosen, used = [], 0
    for doc in sorted(docs, key=score, reverse=True):
        if used + len(doc.body) <= budget_chars:
            chosen.append(doc)
            used += len(doc.body)
    return sorted(chosen, key=lambda d: d.id)
