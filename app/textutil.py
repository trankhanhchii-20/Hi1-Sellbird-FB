"""Xử lý tiếng Việt: bỏ dấu, nhận từ chối, che SĐT, rào nội dung người gửi."""

import re
import unicodedata

DISCLOSURE = "Em là trợ lý tự động của Hi1. "  # đứng trước câu trả lời đầu tiên khách nhận


def fold(text: str) -> str:
    """Chữ thường, bỏ dấu, đ thành d."""
    text = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace("đ", "d")


# "Dạ" đứng đầu câu, không phải đầu tin; chừa các từ như "dạ hương", "dạ dày".
_LATER_DA = re.compile(r"((?:[.!?…:]\s+|\n\s*)(?:- )?)Dạ\b(?! (?:hương|lan|quang|dày|yến|lý)\b)[ ,]+(\w)")


def soften(text: str) -> str:
    """Bớt câu nệ (Khanni, 29 và 31/12/2026): cả tin chỉ giữ chữ "Dạ" ở đầu tin và chữ "ạ" cuối cùng."""
    short = unicodedata.normalize("NFC", text)
    short = _LATER_DA.sub(lambda m: m[1] + m[2].upper(), short)
    parts = re.split(r"\s*\bạ\b", short)
    return short if len(parts) <= 2 else f"{''.join(parts[:-1])} ạ{parts[-1]}"


def drop_last_question(text: str) -> str:
    """Bỏ câu hỏi dẫn ở cuối tin. Cả tin là câu hỏi thì giữ nguyên."""
    kept = text.rstrip()
    while kept.endswith("?"):
        cut = max((m.end() for m in re.finditer(r"[.!?…]\s+|\n+", kept)), default=0)
        kept = kept[:cut].rstrip()
    return kept or text


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def auto_texts(setting: str) -> list[str]:
    """Các tin tự động đã khai ở Thiết lập, cách nhau một dòng trống."""
    return [_plain(part) for part in re.split(r"\n\s*\n", setting.replace("\r", "")) if part.strip()]


def is_auto_text(setting: str, text: str) -> bool:
    """Tin có chứa trọn một câu đã khai. Meta có thể chèn tên khách ở đầu hoặc cuối."""
    return any(part in _plain(text) for part in auto_texts(setting))


def _fold_keeping_stop(text: str) -> str:
    """Bỏ dấu, nhưng "dùng", "đúng", "dụng" không được thành "dừng/đừng"."""
    raw = unicodedata.normalize("NFC", str(text or "")).lower()
    raw = re.sub(r"\b(?:dùng|đúng|dụng|đụng|dũng|đứng|dưng|đựng)\b", "_", raw)
    words = re.sub(r"[^\w\s,.;!?]", " ", fold(raw))
    return " ".join(words.split())


_END = r"(?=$|\s*[,.;!?]|(?: (?:a|nhe|nha|nhen|voi|di|giup|cho|em|chi|anh|minh|toi)\b)+\s*(?:$|[,.;!?]))"
_SEND = r"(?:nhan tin|nhan|gui tin nhan|gui tin|gui|lien he|lien lac|lam phien|goi)"
_CLEAR = re.compile(
    r"\b(?:"
    r"(?:dung|ngung|thoi|cho|khong) " + _SEND + r"(?: (?:tin nhan|tin|gi))?(?: (?:cho|den) \w+)? nua\b"
    r"|(?:dung|ngung) " + _SEND + r"(?: (?:cho|den) (?:em|chi|anh|minh|toi))?" + _END +
    r"|khong (?:muon )?nhan (?:them )?(?:tin nhan|tin|quang cao)?\s*(?:nay )?nua\b"
    r"|khong muon nhan (?:tin|quang cao)"
    r"|huy (?:dang ky|nhan tin)"
    r")")
_BARE_STOP = {"dung", "dung lai", "ngung", "stop", "huy"}
_BARE_UNSURE = {"khong", "khong can", "thoi", "thoi khoi", "khong quan tam", "khong cam on",
                "khong co nhu cau", "khong nhu cau"}
_UNSURE = re.compile(r"\b(?:khong (?:can|quan tam|co nhu cau|nhu cau)|dung " + _SEND + r"|phien qua|spam)\b")
_COURTESY = {"a", "nhe", "nha", "ah", "em", "chi", "anh", "ban", "oi", "da", "giup", "di", "dau"}


def opt_out_level(text: str) -> str:
    """"ro" (dừng ngay), "mo_ho" (giữ lại cho người) hoặc ""."""
    folded = _fold_keeping_stop(text)
    bare = " ".join(w for w in re.sub(r"[^\w\s]", " ", folded).split() if w not in _COURTESY)
    if bare in _BARE_STOP or _CLEAR.search(folded):
        return "ro"
    if bare in _BARE_UNSURE or _UNSURE.search(folded):
        return "mo_ho"
    return ""


_SENSITIVE_MARKED = re.compile(
    r"\b(?:phí|hoa hồng|chiết khấu|giá|doanh số|cam kết|hợp đồng|khiếu nại|lừa đảo|hoàn tiền|bực|"
    r"thanh toán|đối soát)\b|%|https?://|www\.")
_SENSITIVE_PLAIN = re.compile(
    r"\b(?:phi|hoa hong|chiet khau|gia bao nhieu|bao nhieu tien|doanh so|cam ket|hop dong|khieu nai|"
    r"lua dao|hoan tien|thanh toan|doi soat)\b")


_REGULATED = (
    r"thực phẩm chức năng|tpcn|thực phẩm bảo vệ sức khỏe|viên uống|viên nang|viên sủi|collagen|giảm cân|thuốc|"
    r"mỹ phẩm|mĩ phẩm|serum|son môi|son dưỡng|kem dưỡng|kem trộn|kem chống nắng|kem face|dưỡng da|trị mụn|"
    r"sữa rửa mặt|sữa tắm|dầu gội|xà phòng|xà bông|nước hoa|"
    r"rượu|bia|đồ uống có cồn|"
    r"hóa chất|hoá chất|phân bón|trừ sâu|diệt cỏ|tẩy rửa|nước giặt|bột giặt|nước rửa chén|nước rửa bát|nước lau sàn")
_REGULATED_MARKED = re.compile(rf"\b(?:{_REGULATED})\b")
_REGULATED_PLAIN = re.compile(rf"\b(?:{fold(_REGULATED)})\b")


def regulated_goods(text: str) -> bool:
    """Nhóm hàng cần xem giấy tờ kỹ: thực phẩm chức năng, mỹ phẩm, rượu bia, hóa chất. Thà nhầm còn hơn sót.

    Chỉ so dạng bỏ dấu với dòng gõ không dấu, để "kích thước" không thành "thuốc".
    """
    for line in unicodedata.normalize("NFC", str(text or "")).lower().splitlines():
        if _REGULATED_MARKED.search(line) or (fold(line) == line and _REGULATED_PLAIN.search(line)):
            return True
    return False


def erase_request(text: str) -> bool:
    """Người gửi muốn xóa dữ liệu của mình. Thà báo nhầm cho người còn hơn bỏ sót."""
    return bool(re.search(r"\b(xoa|go)\b.{0,30}\b(du lieu|thong tin|so dien thoai|sdt|so cua)\b", fold(text)))


def needs_human_topic(text: str) -> bool:
    """Chủ đề luôn cần người. Thà giữ nhầm còn hơn tự gửi nhầm."""
    if erase_request(text):
        return True
    lowered = unicodedata.normalize("NFC", str(text or "")).lower()
    lowered = re.sub(r"mi[ễe]n ph[íi]", " ", lowered)
    return bool(_SENSITIVE_MARKED.search(lowered) or _SENSITIVE_PLAIN.search(lowered))


_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[ .\-]?\d){8,10}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def mask_pii(text: str) -> str:
    return _EMAIL.sub("[email]", _PHONE.sub("[SĐT]", str(text or "")))


def unmask_pii(text: str, original: str) -> str | None:
    """Trả SĐT, email thật vào bản đã sửa từ bản che. None nếu không biết chữ che nào ứng với số nào."""
    phones = re.findall(rf"\[SĐT\]|{_PHONE.pattern}", original)
    emails = re.findall(rf"\[email\]|{_EMAIL.pattern}", _PHONE.sub("[SĐT]", original))
    for mark, values in (("[SĐT]", phones), ("[email]", emails)):
        parts = text.split(mark)
        used = len(parts) - 1
        if used and used != len(values):
            if len(set(values)) != 1:
                return None
            values = values[:1] * used
        if used:
            text = parts[0] + "".join(value + part for value, part in zip(values, parts[1:], strict=True))
    return text


def fence(text: str) -> str:
    """Bọc nội dung người gửi; thẻ giả bên trong bị vô hiệu."""
    clean = unicodedata.normalize("NFKC", str(text or "")).replace("<", "‹").replace(">", "›")
    return f"<nguoi_gui>\n{clean}\n</nguoi_gui>"


def find_phone(text: str) -> str:
    """Số điện thoại Việt Nam đầu tiên trong tin, dạng 0xxxxxxxxx (máy bàn 02 có 11 chữ số), hoặc ""."""
    for match in _PHONE.finditer(str(text or "")):
        digits = _national(match.group())
        if len(digits) == 10 or len(digits) == 11 and digits.startswith("02"):
            return digits
    return ""


def zalo_phone(text: str) -> str:
    """Số đứng sau chữ "Zalo" trong tin, hoặc ""."""
    _, mark, after = str(text or "").lower().partition("zalo")
    return find_phone(after) if mark else ""


def _national(text: str) -> str:
    """Chỉ còn chữ số, +84 đổi thành 0. Khách hay gõ thừa thành +84 0912..."""
    digits = re.sub(r"\D", "", text)
    return "0" + digits[2:].removeprefix("0") if digits.startswith("84") and len(digits) >= 10 else digits


_NUMBER = re.compile(r"(?<![\d.,])\+?\d(?:[ .()\-]{0,2}\d){6,13}(?!\d)")
_DATE = re.compile(r"\d{1,2}[ .\-]\d{1,2}[ .\-]\d{4}")
_PHONE_WORDS = re.compile(r"\b(?:sdt|so dien thoai|dien thoai|zalo|so may|goi)\b")


def wrong_phone(text: str, asked: bool = False) -> int:
    """Khách định cho số điện thoại mà gõ thừa hay thiếu: trả về số chữ số. 0 là không phải trường hợp này.

    asked: vừa xin số, nên dãy số nào đủ dài cũng coi là số điện thoại. Không thì tin phải chỉ có dãy số bắt đầu
    bằng 0 (hoặc 84), hoặc có nhắc tới điện thoại, Zalo.
    """
    text = str(text or "")
    if find_phone(text):
        return 0
    for match in _NUMBER.finditer(text):
        digits = _national(match.group())
        if _DATE.fullmatch(match.group()) or not digits.startswith("0") and (not asked or len(digits) < 8):
            continue
        if asked or not re.search(r"[^\W\d_]", text) or _PHONE_WORDS.search(fold(text)):
            return len(digits)
    return 0
