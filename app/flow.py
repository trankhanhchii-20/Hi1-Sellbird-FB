"""Phễu tự động theo 3 nhịp: gợi quan tâm, cho thấy giá trị, chốt bước tiếp.

Nhịp chỉ tiến, và nhảy thẳng được: khách nói muốn mở shop hay cho SĐT thì vào nhịp 3, không bị hỏi lùi.
Trả lời câu khách hỏi trước, rồi hỏi tiếp đúng một điều. Kéo tối đa 2 lần. Khách bực, không muốn hoặc bấm
"Gặp nhân viên" thì dừng ngay. Lời nói lấy nguyên văn từ tệp lời thoại đã duyệt.
"""

import logging
import re
from pathlib import Path

import yaml
from sqlalchemy import select

from app import handoff, outbox, stages
from app.ai import AiTemporary, AiUnavailable
from app.meta.media import fetch_image
from app.models import AuditLog, Consent, Contact, Conversation, Draft, Handoff, Message, Page, utcnow
from app.policy import VIETNAM, off_hours
from app.textutil import find_phone, fold, needs_human_topic, opt_out_level, regulated_goods, wrong_phone

log = logging.getLogger("hi1.flow")

ASK_PHONE = "sdt_khi_chuyen"  # facts["asked"] sau câu xin số lúc chuyển nhân viên
PHONE_AGAIN = "sdt_gui_lai"  # facts["asked"] sau câu báo số gõ sai
CLOSING = ("dkkd", "sdt", "gio")  # nhịp 3, mỗi lượt hỏi một điều
MAX_PULLS = 2
MAX_FIXES = 3  # làm lại bài mẫu quá số lần này thì chuyển nhân viên
DETAILS = {"san_pham": "Tên sản phẩm", "gia": "Giá", "quy_cach": "Quy cách", "noi_san_xuat": "Nơi sản xuất"}
PRODUCT_GROUPS = {"nong_san": "Nông sản", "dac_san": "Đặc sản chế biến", "thu_cong": "Đồ thủ công"}
TIMES = {"ngay": "gọi ngay", "sang_mai": "sáng mai", "chieu_mai": "chiều mai", "toi_mai": "tối mai"}
CALL_NOW = re.compile(r"\b(?:ngay(?! (?:mai|kia|mốt|\d))|bây giờ|luôn|liền)\b")  # "ngày" có dấu thì không khớp
# Lời khen hay chứng nhận mà AI không được tự thêm vào bài mẫu, trừ khi nhà bán tự nói.
CLAIMS = re.compile(
    r"ocop|vietgap|globalgap|hữu cơ|organic|chứng nhận|chữa|trị bệnh|giảm cân|tốt cho|bổ dưỡng|"
    r"chất bảo quản|an toàn|100\s*%|số 1|tốt nhất|cam kết|https?://|www\.", re.IGNORECASE)


def load(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def product_name(facts: dict) -> str:
    """Tên sản phẩm do nhà bán nói. Nút nhóm hàng ("Nông sản") chưa phải là tên."""
    name = facts.get("san_pham") or ""
    return "" if name in PRODUCT_GROUPS.values() else name


def step(contact: Contact) -> str | None:
    """Bước kế tiếp; None khi đủ để chốt giờ gọi.

    Nhịp 1: san_pham, ten. Nhịp 2: moi. Nhịp 3: dkkd, sdt, gio, khi đã cho SĐT hoặc facts["nhip"] là 3.
    Biết sản phẩm là lên nhịp 2, không chờ ảnh. Khách gửi ảnh lúc nào thì làm bài mẫu lúc đó.
    """
    facts = contact.facts or {}
    if contact.phone_enc or facts.get("nhip") == 3:
        known = {"dkkd": facts.get("dkkd"), "sdt": contact.phone_enc, "gio": facts.get("gio_goi")}
        return next((slot for slot in CLOSING if not known[slot]), None)
    if facts.get("anh") == "cho_ten" and not product_name(facts):
        return "ten"
    return "moi" if facts.get("san_pham") else "san_pham"


def invited_photo(facts: dict) -> bool:
    """Đã có ảnh, khách nói chưa có, hoặc agent đã mời gửi. Lời mời luôn đi cùng câu lợi ích, chỉ một lần."""
    return bool(facts.get("anh") or facts.get("da_noi_loi_ich"))


def with_staff(script: dict, buttons: list | None) -> list:
    return [*(list(b) for b in buttons or []), [script["nut_nhan_vien"], "NHAN_VIEN"]]


def question(script: dict, words: dict, contact: Contact, where: str, pitch: bool = False,
             fresh=lambda key, line: line) -> tuple[str, list, dict]:
    """Lời của một bước, nút bấm, và điều cần nhớ khi tin đã đi. fresh: đổi cách hỏi nếu vừa hỏi câu đó."""
    facts, marks = contact.facts or {}, {"asked": where}
    if where == "san_pham":
        text, buttons = fresh(where, script["hoi"]["san_pham"]["cau"]), script["hoi"]["san_pham"]["nut"]
        if pitch:
            text = f"{words['mo_dau']} {text}"
    elif where == "ten":
        text, buttons = fresh(where, words["hoi_ten"]), []
    elif where == "moi":
        spec = words["quyen_loi"]
        text, buttons = fresh(where, spec["hoi"]), spec["nut"]
        if not facts.get("da_noi_quyen_loi"):
            marks["da_noi_quyen_loi"] = True
            if invited_photo(facts):
                text = f"{spec['cau']} {text}"
            else:  # vừa biết sản phẩm: lợi ích, quyền lợi, mời gửi ảnh, rồi hỏi đúng một câu
                benefit = words["loi_ich"][facts.get("nhom") or "khac"]
                text = "\n\n".join([benefit, spec["cau"], words["xin_anh"], text])
                marks["da_noi_loi_ich"] = True
    else:
        text, buttons = fresh(where, script["hoi"][where]["cau"]), script["hoi"][where].get("nut")
        if where == "dkkd" and facts.get("asked") != "dkkd":
            text = f"{words['vao_nhip_3']} {text}"
        if where == "gio" and not facts.get("da_nhac_zalo"):
            text, marks["da_nhac_zalo"] = f"{script['nhac_zalo']}\n\n{text}", True
    return text, with_staff(script, buttons), marks


def link_ready(page: Page, facts: dict, settings) -> bool:
    """Được đưa nút và link nộp hồ sơ khi khách hỏi các bước mở shop."""
    return bool(page.auto_link and settings.onboarding_url.strip().startswith("https://")
                and facts.get("dkkd") != "chua" and facts.get("hop_nganh") != "khong"
                and not facts.get("can_xem_ky") and not regulated_goods(facts.get("san_pham") or ""))


def reminder(settings, contact: Contact) -> tuple[str, list] | None:
    """Tin nhắc một lần, theo chỗ đang dừng; None khi không còn gì để hỏi."""
    script, words, where = load(settings.flow_path), load(settings.words_path), step(contact)
    if where is None:
        return None
    spec, facts = words["nhac"], contact.facts or {}
    if where in CLOSING:
        known = {"dkkd": facts.get("dkkd"), "sdt": contact.phone_enc, "gio": facts.get("gio_goi")}
        text = spec["nhip_3"].replace("{thieu}", ", ".join(spec["thieu"][s] for s in CLOSING if not known[s]))
        buttons = script["hoi"][where].get("nut")
    elif where == "moi":
        text, buttons = spec["nhip_2"], [b for b in words["quyen_loi"]["nut"] if b[1] != "MO:buoc"]
    elif where == "ten":  # đã có ảnh, đừng xin ảnh lần nữa
        text, buttons = words["hoi_ten"], []
    else:
        text, buttons = spec["nhip_1"], []
    return f"{text} {spec['cuoi']}", with_staff(script, buttons)


CAUTION = {
    "khong_goi": "KHÔNG GỌI ĐIỆN: khách chọn trả lời qua Messenger.",
    "khong_muon": "CẨN THẬN: khách tỏ ý không muốn hoặc đang bực. Đọc hội thoại trước khi liên hệ.",
    "nguoi_mua": "Có thể là người mua, không phải nhà bán.",
}


def sync_ticket(session, contact: Contact, script: dict, create: bool = True) -> None:
    """Có SĐT là lập phiếu và báo Merchant ngay, dù còn thiếu điều khác. Agent vẫn hỏi tiếp.

    Mỗi nhà bán báo một lần: lần sau chỉ cập nhật tóm tắt của phiếu chưa ai nhận.
    """
    facts = contact.facts or {}
    if not contact.phone_enc or contact.opted_out_at or contact.erased_at or contact.stage not in stages.FUNNEL[:-1]:
        return
    ticket = handoff.open_ticket(session, contact)
    if ticket is None:
        ever = session.scalar(select(Handoff.id).where(Handoff.contact_id == contact.id).limit(1))
        if ever or not create:
            return
    if facts.get("gio_goi") == "khong_goi":
        contact.consent_at = None
    elif contact.consent_at is None and facts.get("asked") in ("sdt", ASK_PHONE, PHONE_AGAIN):
        # Câu xin số đã nói rõ: số dùng để nhân viên Hi1 liên hệ.
        contact.consent_at = utcnow()
        shown = (script["hoi"]["sdt"]["cau"] if facts["asked"] == "sdt" else script["xin_so_khi_chuyen"]
                 if facts["asked"] == ASK_PHONE else script["so_sai"]["gui_lai"])
        session.add(Consent(contact_id=contact.id, purpose="goi_huong_dan_mo_shop", text_shown=shown))
    caution = CAUTION.get("khong_goi" if facts.get("gio_goi") == "khong_goi" else facts.get("flow_off"))
    lines = [caution or "Hẹn gọi: khách chưa chọn giờ."]
    if not contact.consent_at and not caution:
        lines.append("Khách tự gửi số, chưa được hỏi có đồng ý cho gọi không: xin phép khi liên hệ.")
    summary = "\n".join([*lines, "", handoff.draft_summary(session, contact)])[:8000]
    if ticket:
        ticket.summary = summary
        return
    ticket = Handoff(contact_id=contact.id, summary=summary, checklist={k: k == "3" for k in handoff.CHECKLIST})
    session.add(ticket)
    session.flush()
    handoff.announce(session, ticket)
    session.add(AuditLog(action="lap_phieu_khi_co_sdt", target=f"handoff:{ticket.id}"))


BAD_PHONE = "Khách gửi số điện thoại chưa đúng: xem số khách gõ trong hội thoại rồi hỏi lại."


class Turn:
    """Một lượt: đọc những tin khách vừa gửi, cập nhật thông tin, gửi nhiều nhất một tin."""

    def __init__(self, sessions, settings, brain, conversation_id, last_id, sender, say, first=False,
                 last_try=True):
        self.sessions, self.settings, self.brain = sessions, settings, brain
        self.conversation_id, self.last_id, self.sender = conversation_id, last_id, sender
        self.save = say
        self.script, self.words = load(settings.flow_path), load(settings.words_path)
        self.hold_text = ""  # câu hẹn riêng khi khách hỏi phí chi tiết, hợp đồng
        self.last_try = last_try  # Claude lỗi nữa thì chuyển người, không chờ thêm
        self.bad_phone = 0  # số chữ số của SĐT khách gõ sai ở lượt này
        self.after_handoff = False  # đã chuyển Merchant, chỉ trả lời câu khách hỏi
        self.asking_again = False  # khách chưa theo điều vừa hỏi
        self.first = first  # chưa từng nhắn người này: phải tự giới thiệu

    def edit(self, change) -> None:
        """change(session, contact) trong một giao dịch có khóa liên hệ."""
        with self.sessions() as session:
            conversation = session.get(Conversation, self.conversation_id)
            contact = session.get(Contact, conversation.contact_id, with_for_update=True)
            if contact.erased_at:  # dữ liệu vừa bị xóa theo yêu cầu: không ghi lại
                return
            change(session, contact)
            session.commit()

    def contact(self) -> Contact:
        with self.sessions() as session:
            return session.get(Contact, session.get(Conversation, self.conversation_id).contact_id)

    def page(self) -> Page:
        with self.sessions() as session:
            return session.get(Page, self.contact().page_id)

    def fresh(self, key: str, line: str) -> str:
        """Khách chưa theo thì chọn cách hỏi chưa có trong hai tin gần nhất của Hi1.

        Khách đang theo thì giữ câu đã duyệt, chỉ đổi khi cả tin sẽ giống hệt tin vừa gửi.
        """
        def plain(text):  # soften bỏ bớt chữ "Dạ", "ạ" khi ghép câu
            return text.lower().replace(" ạ", "").replace("dạ ", "")

        with self.sessions() as session:
            recent = [plain(text) for text in session.scalars(select(Message.text).where(
                Message.conversation_id == self.conversation_id, Message.direction == "out")
                .order_by(Message.created_at.desc(), Message.id.desc()).limit(2))]
        options = [line, *self.words["hoi_lai"].get(key, [])]
        used = [o for o in options if (any(plain(o) in text for text in recent) if self.asking_again
                                       else recent[:1] == [plain(o)])]
        return next((o for o in options if o not in used), line)

    def phone_again(self) -> str:
        spec, count = self.script["so_sai"], self.bad_phone
        why = spec["dang"] if count == 10 else spec["dem"].replace("{n}", str(count))
        return f"{why} {spec['gui_lai']}"

    def recheck_phone(self) -> None:
        """Khách gõ sai số sau khi đã chuyển nhân viên: báo một lần; sai nữa thì để nhân viên hỏi."""
        if (self.contact().facts or {}).get("asked") == ASK_PHONE:
            if not self.send(self.phone_again()):
                self.remember(asked=PHONE_AGAIN)
        self.flag(BAD_PHONE)

    def fill(self, text: str) -> str:
        return text.replace("{hotline}", self.settings.hotline).replace(
            "{link}", self.settings.onboarding_url.strip())

    def link_sent(self) -> None:
        def change(session, contact):
            contact.facts = dict(contact.facts or {}) | {
                "da_gui_link": f"{utcnow().astimezone(VIETNAM):%H:%M ngày %d/%m}"}
            session.add(AuditLog(action="tu_gui_link_ho_so", target=f"contact:{contact.id}"))

        self.edit(change)

    def remember(self, **values) -> None:
        def change(session, contact):
            contact.facts = dict(contact.facts or {}) | values
            if contact.category == "chua_phan_loai" and {"san_pham", "anh", "dkkd", "nhip"} & values.keys():
                contact.category = "nha_ban"
            if contact.category == "nha_ban" and contact.facts.get("san_pham"):
                stages.agent_advance(session, contact, "dang_tu_van")
                if contact.facts.get("dkkd") == "co":
                    stages.agent_advance(session, contact, "du_dieu_kien")

        self.edit(change)

    def send(self, text: str, buttons: list | None = None, kind: str = "kich_ban", note: str = "") -> str:
        """Trả về "" khi đã gửi; outbox.SUPERSEDED khi khách vừa nhắn thêm và lượt sau sẽ xử lý."""
        if self.first:
            gap = "\n\n" if kind == "mau_bai" else " "
            text, self.first = f"{self.script['chao']}{gap}{text}", False
        draft_id = self.save(self.sessions, self.conversation_id, self.last_id, {
            "text": text[:outbox.MAX_CHARS], "kind": kind, "quick_replies": buttons or [],
            "needs_human": False, "reason": note or "Lời trong phễu tự động."})
        if draft_id is None:
            return outbox.SUPERSEDED
        error = outbox.deliver(self.sessions, self.settings, draft_id, sender=self.sender,
                               after_handoff=self.after_handoff)
        if error and error not in (outbox.SUPERSEDED, outbox.RETRYING):
            self.flag(f"Chưa tự gửi được: {error}")
        return error

    def flag(self, note: str) -> None:
        with self.sessions() as session:
            conversation = session.get(Conversation, self.conversation_id)
            conversation.needs_human, conversation.note = True, note
            session.commit()

    def ticket(self, create: bool = True) -> None:
        self.edit(lambda session, contact: sync_ticket(session, contact, self.script, create))

    def stop(self, reason: str, note: str, text: str = "") -> None:
        """Ngừng kéo. Từ đây chỉ nhân viên dẫn tiếp."""
        self.remember(flow_off=reason)
        self.ticket(create=reason not in ("khong_muon", "nguoi_mua"))
        if text and self.send(text) == outbox.SUPERSEDED:
            return
        self.flag(note)

    def hand_over(self, reason: str, note: str, text: str) -> None:
        """Chuyển nhân viên. Chưa có số thì xin luôn trong tin này, một lần; khách không cho vẫn được chuyển."""
        contact = self.contact()
        if contact.phone_enc or (contact.facts or {}).get("asked") in ("sdt", PHONE_AGAIN):  # vừa xin số
            self.stop(reason, note, text)
            return
        self.remember(flow_off=reason)
        ask = self.script["xin_so_khi_chuyen"]
        error = self.send(f"{text} {ask}", self.script["hoi"]["sdt"]["nut"])
        if error == outbox.SUPERSEDED:
            return
        if not error:
            self.remember(asked=ASK_PHONE)
        self.flag(f"{note} Chưa có số điện thoại.")

    def got_phone(self) -> None:
        """Khách cho số sau khi đã được chuyển: báo đã nhận. Phiếu đã lập ở sync_ticket."""
        self.remember(asked="da_co_so")
        if self.send(self.script["da_nhan_so"]) != outbox.SUPERSEDED:
            self.flag("Khách đã cho số điện thoại, chờ nhân viên liên hệ.")

    def last_image(self) -> str:
        with self.sessions() as session:
            return session.scalar(select(Message.image_url).where(
                Message.conversation_id == self.conversation_id, Message.direction == "in",
                Message.image_url != "").order_by(Message.id.desc()).limit(1)) or ""

    def sample(self, image_url: str, said: str, fetch) -> str | None:
        """Bài mẫu từ ảnh và điều nhà bán đã nói, hoặc None nếu phải để người làm."""
        facts = self.contact().facts or {}
        known = [f"{label}: {facts[key]}" for key, label in DETAILS.items() if facts.get(key)]
        said = "\n".join([*known, said]).strip()
        try:
            data, media_type = fetch(image_url)
            result = self.brain.sample(data, media_type, said)
        except (AiUnavailable, ValueError, OSError) as exc:
            if isinstance(exc, AiTemporary) and not self.last_try:
                raise  # cả lượt sẽ chạy lại sau ít phút
            log.warning("Không làm được bài mẫu: %s", type(exc).__name__)
            return None
        lines = [f"{label}: {facts.get(key) or '…'}" for key, label in DETAILS.items() if key != "san_pham"]
        body = "\n".join([facts["san_pham"], result.description.strip()[:700], *lines])
        added = [m.group() for m in CLAIMS.finditer(body) if m.group().lower() not in said.lower()]
        if result.unclear or added or find_phone(body) or not result.description.strip():
            return None
        return f"{self.words['bai_mau']['dau']}\n\n{body}"


# Dù Claude xếp loại thế nào, câu có các chữ này vẫn do nhân viên trả lời.
DETAIL = re.compile(
    r"\b(?:hop dong|hoa hong|chiet khau|phan tram|doi soat|khieu nai|hoan tien|cam ket|doanh so|thue|nhan tien|"
    r"tien ve|rut tien|khoi kien|boi thuong|thanh toan|ship|van chuyen|lua dao)\b|%|\d")


# Hỏi ưu đãi mà có các chữ này là hỏi mức cụ thể hay thời hạn, câu đã duyệt không trả lời được.
OFFER_DETAIL = re.compile(
    r"\b(?:voucher|giam|hoan xu|qua tang|bao nhieu|thoi han|het han|bao lau|keo dai|"
    r"(?:den|toi) (?:bao gio|khi nao|ngay nao))\b")


def settle(result, settings):
    """Chưa chắc là người mua thì coi như chưa rõ, để không bỏ rơi một nhà bán."""
    if result.category == "nguoi_mua" and result.confidence < settings.auto_confidence:
        result.category = "chua_ro"
    return result


def topics_of(result, said: str, settings) -> list[str]:
    """Một hoặc hai điều mà lời đã duyệt trả lời được; ["chi_tiet"] phải chờ người; [] là không thuộc nhóm nào."""
    if result.ban_khoan == "khong":
        return []
    topics = list(dict.fromkeys(t for t in (result.ban_khoan, result.y_thu_hai) if t != "khong"))
    if "chi_tiet" in topics or result.needs_human or result.confidence < settings.auto_confidence \
            or DETAIL.search(fold(said)) or "phi" not in topics and needs_human_topic(said) \
            or "uu_dai" in topics and (OFFER_DETAIL.search(fold(said)) or result.category == "nguoi_mua"):
        return ["chi_tiet"]
    return topics


def approved(words: dict, topics: list[str], answered: list[str]) -> str:
    """Lời đã duyệt cho các điều khách hỏi; "" khi phải chờ người: thiếu lời, hoặc mọi điều đều đã đáp rồi."""
    lines = [words["cac_buoc"]["cau"] if t == "thu_tuc" else words["ban_khoan"].get(t, "") for t in topics]
    return "\n\n".join(lines) if all(lines) and set(topics) - set(answered) else ""


def run(turn: Turn, incoming: list, classify, answer, can_auto, fetch=fetch_image) -> str:
    """incoming: các tin khách gửi kể từ tin cuối của Hi1.

    Trả về "cho_nguoi" khi có câu hỏi phải chờ người trả lời.
    classify() -> Classification; answer(result) -> (fields, câu hỏi gốc); can_auto(fields) -> bool.
    """
    payloads = [m.payload for m in incoming if m.payload]
    image = next((m.image_url for m in reversed(incoming) if m.image_url), "")
    typed = [m.text for m in incoming if not m.payload and not m.text.startswith("[Đính kèm")
             and not re.fullmatch(r"[\s+\d().-]{8,}", m.text)]
    said = "\n".join(typed)
    before, had = step(turn.contact()), turn.contact().facts or {}
    asked, words = had.get("asked"), turn.words
    asked = "sdt" if asked == PHONE_AGAIN else asked
    if not turn.contact().phone_enc:
        turn.bad_phone = next((n for m in reversed(incoming) if not m.payload
                               and (n := wrong_phone(m.text, asked == "sdt"))), 0)

    if "NHAN_VIEN" in payloads:
        turn.hand_over("nhan_vien", "Khách muốn gặp nhân viên.", turn.script["chuyen_nhan_vien"])
        return ""

    if payloads and set(payloads) == {"HOTLINE"} and not typed and not image:
        turn.ticket()
        spec, buttons = turn.script["goi_hotline"], turn.script["hoi"]["gio"]["nut"]
        call = [[spec["nut"], f"CALL:{turn.settings.hotline_call}"]] if turn.settings.hotline_call else []
        turn.send(turn.fill(spec["cau"]),
                  [*call, *with_staff(turn.script, [b for b in buttons if b[1] != "HOTLINE"])])
        return ""

    other_product, topics, tapped = False, [], ""
    for payload in payloads:
        key, _, value = payload.partition(":")
        if key == "SP" and value in PRODUCT_GROUPS:
            turn.remember(san_pham=PRODUCT_GROUPS[value], hop_nganh="co", nhom=value)
        elif key == "SP" and value == "khac":
            other_product = True
        elif key == "ANH" and had.get("anh") in (None, "bo_qua"):  # bấm lại nút cũ thì không xóa ảnh đã có
            turn.remember(anh="bo_qua")
        elif key == "DKKD" and value in ("co", "chua"):
            turn.remember(dkkd=value, nhip=3)
        elif key == "GIO" and asked == "gio" and value in (*TIMES, "khong_goi"):
            turn.remember(gio_goi=value)
        elif key == "BK" and value in words["ban_khoan"]:
            topics = [value]
        elif key in ("MO", "MAU", "HS"):
            tapped = payload
            if payload in ("MO:muon", "HS:gui"):
                turn.remember(nhip=3)

    result = None
    if typed:
        if opt_out_level(said) == "mo_ho":
            turn.stop("khong_muon", "Câu có thể là từ chối. Agent đã ngừng hỏi.")
            return ""
        result = classify()
        if result.category == "spam":
            return ""
        if result.category == "nguoi_mua":
            asks = result.la_cau_hoi or result.needs_human or result.ban_khoan != "khong" or "?" in said
            turn.stop("nguoi_mua", "Người mua: chuyển CSKH.", words["cho_nhan_vien"] if asks else "")
            return ""
        if result.khong_muon:
            turn.stop("khong_muon", "Khách không muốn hoặc đang bực. Agent đã ngừng hỏi.")
            return ""
        if result.gap_nhan_vien:
            turn.hand_over("nhan_vien", "Khách muốn gặp nhân viên.", turn.script["chuyen_nhan_vien"])
            return ""
        heard = {"san_pham": result.san_pham, "tinh": result.tinh, "gia": result.gia,
                 "nguoi_quyet_dinh": result.nguoi_quyet_dinh,
                 "quy_cach": result.quy_cach, "noi_san_xuat": result.noi_san_xuat,
                 "gio_goi": result.gio_goi if asked == "gio" else "",
                 "dkkd": "" if result.dkkd == "chua_ro" else result.dkkd}
        heard = {k: v.strip()[:300] for k, v in heard.items() if v and v.strip()}
        if CALL_NOW.search(heard.get("gio_goi", "").lower()):
            heard["gio_goi"] = "ngay"
        if result.hop_nganh != "chua_ro":
            heard["hop_nganh"] = result.hop_nganh
        elif heard.get("san_pham") and heard["san_pham"] != (turn.contact().facts or {}).get("san_pham"):
            heard["hop_nganh"] = "chua_ro"  # đổi sản phẩm thì nhóm hàng cũ không còn đúng
        if heard.get("san_pham") and (result.nhom != "khac" or not had.get("nhom")):
            heard["nhom"] = result.nhom
        if result.nganh_can_xem_ky:
            heard["can_xem_ky"] = "co"
        topics = topics_of(result, said, turn.settings) or topics
        if result.dong_y_mo_shop or "thu_tuc" in topics:
            heard["nhip"] = 3
        if heard:
            turn.remember(**heard)

    if turn.bad_phone:  # đã muốn cho số: vào nhịp 3 như khi cho số đúng
        turn.remember(nhip=3)
    turn.ticket()  # trước khi làm bài mẫu hay gửi tin, để việc đó hỏng cũng không mất số
    facts = turn.contact().facts or {}
    sample, fix = None, "khong"
    if facts.get("anh") == "da_gui_mau":
        fix = "chua_ro" if tapped == "MAU:sua" else result.sua_bai_mau if result else "khong"
        if fix == "khong" and asked == "sua_mau" and typed and not topics and not result.la_cau_hoi:
            fix = "co"  # vừa hỏi "cần sửa chỗ nào" nên câu này là lời sửa
    fixes = int(facts.get("lan_sua") or 0) + int(fix != "khong" and tapped != "MAU:sua")
    if fixes > MAX_FIXES and fix != "khong":
        turn.hand_over("sua_mau", "Khách vẫn báo bài mẫu sai: nhân viên sửa giúp.", turn.script["chuyen_nhan_vien"])
        return ""
    if (image and facts.get("anh") != "da_gui_mau") or facts.get("anh") == "cho_ten" or fix == "co":
        if product_name(facts):
            sample = turn.sample(image or turn.last_image(), said, fetch)
            turn.remember(anh="da_gui_mau" if sample else "cho_nhan_vien")
            if not sample:
                turn.flag("Cần người làm bài mẫu cho ảnh khách gửi.")
        else:
            turn.remember(anh="cho_ten")  # chưa biết tên thì hỏi, không đoán theo ảnh
    if fix != "khong":
        turn.remember(lan_sua=fixes)

    facts = turn.contact().facts or {}
    if facts.get("dkkd") == "chua":
        turn.hand_over("chua_dkkd", "Chưa có đăng ký kinh doanh: nhân viên tư vấn.", turn.script["chua_dang_ky"])
        return ""
    if facts.get("gio_goi") == "khong_goi":
        turn.stop("khong_goi", "Khách không muốn gọi điện, trả lời qua Messenger.",
                  turn.script["chuyen_nhan_vien"])
        return ""

    after = step(turn.contact())
    start = "GET_STARTED" in payloads
    looking = bool(result and result.xem_thu and after == "san_pham" and not facts.get("da_xem_thu"))
    # "Theo" nghĩa là điều vừa hỏi đã có, hoặc khách đang làm đúng việc được hỏi.
    told = any(facts.get(key) and not had.get(key) for key in DETAILS)
    followed = (not asked or start or other_product or after != before or asked != after or told
                or bool(sample or tapped or topics) or fix != "khong" or looking or turn.bad_phone)
    pulls = 0 if followed else int(facts.get("pulls") or 0) + 1  # chỉ ghi khi câu hỏi thật sự đi

    answered_before = facts.get("da_giai_dap") or []
    scripted = approved(words, topics, answered_before)
    if topics and not scripted:
        # Phí chi tiết, hợp đồng, hoặc hỏi lại điều đã đáp: nhân viên trả lời.
        turn.hold_text = words["cho_nhan_vien"]
    new_zalo = bool(facts.get("zalo_enc") and not facts.get("zalo_ok"))
    if new_zalo:  # vừa cho số Zalo riêng: ghi nhận, và lượt này không tính là chưa theo
        turn.remember(zalo_ok=True)
        pulls = 0
    turn.asking_again = pulls > 0
    is_question = not scripted and bool(
        topics or (result and (result.la_cau_hoi or result.needs_human or "?" in said) and not looking))
    if is_question:
        if result is None:  # bấm lại nút băn khoăn đã đáp: chưa có lượt đọc nào để soạn
            turn.flag("Khách hỏi lại điều agent đã trả lời.")
            turn.remember(asked=after)
            return "cho_nguoi"
        try:
            answered = answer(result)
        except AiUnavailable:
            if sample:  # bài mẫu chưa tới khách: lượt sau làm lại
                turn.remember(anh="cho_ten")
            raise
        if turn.hold_text:
            answered[0]["needs_human"] = True
        return reply_then_ask(turn, answered, after, pulls, sample, can_auto)
    if other_product:
        if turn.send(turn.script["san_pham_khac"], with_staff(turn.script, [])) == "":
            turn.remember(asked="san_pham", pulls=pulls)
        return ""
    if fix == "chua_ro":
        if turn.send(turn.fresh("sua", words["bai_mau"]["sua"]), with_staff(turn.script, [])) != outbox.SUPERSEDED:
            turn.remember(asked="sua_mau")
        return ""
    if tapped == "MO:hoi" and not scripted:
        spec = words["hoi_them"]
        if turn.send(spec["cau"], with_staff(turn.script, spec["nut"])) != outbox.SUPERSEDED:
            turn.remember(asked="hoi_them", pulls=0)
        return ""
    papers, with_link = words["ho_so"], link_ready(turn.page(), facts, turn.settings)
    paper = ""
    if tapped == "HS:xem":
        paper = papers["danh_sach"]
    elif tapped == "HS:gui" and with_link:  # nút cũ mà nay không còn đủ điều kiện thì chỉ hỏi tiếp
        paper = turn.fill(papers["gui"])
    zalo_noted = turn.script["da_nhan_zalo"] if new_zalo else ""
    if after is None:
        finish(turn, sample, "\n\n".join(p for p in (zalo_noted, turn.fill(scripted), paper) if p))
        return ""
    if turn.bad_phone and facts.get("so_sai") and not (scripted or paper or sample):
        turn.stop("so_sai", BAD_PHONE, turn.script["so_sai"]["chuyen"])
        return ""
    if pulls > MAX_PULLS:
        turn.stop("keo_2_lan", "Đã hỏi lại 2 lần mà khách chưa theo.", turn.script["chuyen_nhan_vien"])
        return ""

    lead, marks = [turn.fill(text) for text in (zalo_noted, scripted, paper) if text], {}
    if scripted:
        marks["da_giai_dap"] = list(dict.fromkeys([*answered_before, *topics]))
    if "ANH:bo_qua" in payloads and facts.get("anh") == "bo_qua":
        spec = words["chua_anh"]
        full = after == "moi" and not facts.get("da_noi_quyen_loi")
        lead.append(f"{spec['cau']} {spec['noi']}" if full else spec["cau"])
    paper_buttons = [papers["nut_gui"]] if with_link and tapped != "HS:gui" else []
    if tapped != "HS:xem":
        paper_buttons.append(papers["nut_xem"])
    if tapped in ("MO:buoc", "HS:xem") and after not in CLOSING:
        spec = words["cac_buoc"]
        text = papers["hoi"] if paper else f"{turn.fill(spec['cau'])} {spec['hoi']}"
        go = [] if with_link else [papers["nut_thay_the"]]
        buttons, more = with_staff(turn.script, [*go, *paper_buttons, *spec["nut"]]), {"asked": "moi"}
    elif looking:
        text, buttons, more = question(turn.script, words, turn.contact(), after)
        text, more["da_xem_thu"] = words["xem_thu"], True
    else:
        if tapped == "MO:buoc":
            lead.append(turn.fill(words["cac_buoc"]["cau"]))
        # Lời mời của tin đầu; vừa gỡ băn khoăn xong thì thôi, kẻo lặp ý.
        text, buttons, more = ask(turn, after, sample, start or not asked and not scripted)
        if paper or tapped == "MO:buoc" or "thu_tuc" in topics:
            buttons = [*buttons[:-1], *map(list, paper_buttons), buttons[-1]]
    if lead:  # vừa trả lời câu khách hỏi thì hỏi tiếp luôn, không cần câu vào nhịp 3
        text = text.removeprefix(words["vao_nhip_3"]).lstrip()
    text = "\n\n".join([*lead, text])
    error = turn.send(text, buttons, kind="mau_bai" if sample else "kich_ban")
    if not error and tapped == "HS:gui" and paper:
        turn.link_sent()
    if error == outbox.SUPERSEDED:
        if sample:  # bài mẫu chưa tới khách: lượt sau làm lại
            turn.remember(anh="cho_ten")
        return ""
    turn.remember(**marks, **more, pulls=pulls)
    return ""


def ask(turn: Turn, after: str, sample: str | None, pitch: bool = False) -> tuple[str, list, dict]:
    """Câu hỏi kế tiếp. Vừa làm bài mẫu ở nhịp 1, 2 thì hỏi bài đã đúng chưa; ở nhịp 3 thì hỏi tiếp luôn."""
    if sample and after not in CLOSING:
        spec = turn.words["bai_mau"]
        return f"{sample}\n\n{spec['hoi']}", with_staff(turn.script, spec["nut"]), {"asked": "mau"}
    if turn.bad_phone:
        text, buttons, marks = turn.phone_again(), with_staff(turn.script, []), {"asked": PHONE_AGAIN, "so_sai": True}
    else:
        text, buttons, marks = question(turn.script, turn.words, turn.contact(), after, pitch, turn.fresh)
    return f"{sample}\n\n{text}" if sample else text, buttons, marks


def reply_then_ask(turn: Turn, answered: tuple, after: str | None, pulls: int, sample: str | None,
                   can_auto) -> str:
    """Trả lời câu khách hỏi trước, rồi mới hỏi tiếp đúng một điều còn thiếu."""
    fields, asked_text = answered
    if fields["needs_human"]:
        turn.save(turn.sessions, turn.conversation_id, turn.last_id, fields)
        if sample:
            turn.send(sample, kind="mau_bai")
        turn.flag(f"Chờ trả lời: {asked_text[:200]}")
        turn.remember(pulls=pulls)
        return "cho_nguoi"
    parts, marks = [fields["text"]], {"pulls": pulls}
    if after and pulls <= MAX_PULLS:
        text, fields["quick_replies"], more = ask(
            turn, after, sample, pitch=not (turn.contact().facts or {}).get("asked"))
        parts.append(text)
        marks |= more
    elif sample:
        parts.append(sample)
    fields["text"] = "\n\n".join(parts)[:outbox.MAX_CHARS]
    draft_id = turn.save(turn.sessions, turn.conversation_id, turn.last_id, fields)
    if draft_id is None:
        return ""
    auto = can_auto(fields)
    error = outbox.deliver(turn.sessions, turn.settings, draft_id, sender=turn.sender) if auto else ""
    if error == outbox.SUPERSEDED:
        if sample:
            turn.remember(anh="cho_ten")
        return ""
    turn.remember(**marks)
    if not auto or error not in ("", outbox.RETRYING):
        turn.flag("Chờ duyệt câu trả lời.")
    if after and pulls > MAX_PULLS:
        turn.stop("keo_2_lan", "Đã hỏi lại 2 lần mà khách chưa theo.")
    return "" if auto else "cho_nguoi"


def link_blocker(session, contact: Contact, conversation: Conversation) -> str:
    """Vì sao chưa tự gửi link nộp hồ sơ; "" nghĩa là gửi được."""
    facts = contact.facts or {}
    if conversation.needs_human:
        return "còn việc hoặc câu hỏi chờ nhân viên"
    if facts.get("dkkd") != "co":
        return "chưa rõ đăng ký kinh doanh"
    if facts.get("hop_nganh") != "co":
        return "chưa rõ có đúng nhóm hàng Hi1 nhận không"
    if not invited_photo(facts):
        return "chưa đủ 5 điều, agent chưa xin ảnh"
    if not product_name(facts):
        return "khách mới chọn nhóm hàng, chưa nói rõ sản phẩm"
    said = [facts.get("san_pham") or "", *session.scalars(select(Message.text).where(
        Message.conversation_id == conversation.id, Message.direction == "in")),
        *session.scalars(select(Draft.text).where(
            Draft.conversation_id == conversation.id, Draft.kind == "mau_bai"))]
    if facts.get("can_xem_ky") or regulated_goods("\n".join(said)):
        return "có thể thuộc nhóm cần xem giấy tờ kỹ (thực phẩm chức năng, mỹ phẩm, rượu bia, hóa chất)"
    return ""


def finish(turn: Turn, sample: str | None = None, lead: str = "") -> None:
    """Đủ thông tin và đã đồng ý cho gọi: xác nhận với khách rồi tự lập phiếu bàn giao."""
    facts = turn.contact().facts or {}
    when = TIMES.get(facts.get("gio_goi"), facts.get("gio_goi"))
    text, url = turn.script["hoan_tat"].replace("{gio}", str(when)), turn.settings.onboarding_url.strip()
    pressed, start = utcnow().astimezone(VIETNAM), turn.settings.review_hour_start
    urgent, later = facts.get("gio_goi") == "ngay", ""
    if urgent:
        if off_hours(pressed, start, turn.settings.review_hour_end):
            later = f"từ {start}h sáng {'nay' if pressed.hour < start else 'mai'}"
        text = turn.fill(turn.script["goi_ngay"]["ngoai_gio" if later else "trong_gio"]).replace("{gio}", later)
        when = f"GỌI NGAY, khách yêu cầu lúc {pressed:%H:%M}" + (f", đã hẹn gọi {later}" if later else "")
        turn.remember(goi_tu=later)
    with turn.sessions() as session:
        conversation = session.get(Conversation, turn.conversation_id)
        contact = session.get(Contact, conversation.contact_id)
        enabled = session.get(Page, contact.page_id).auto_link and url.startswith("https://")
        blocker = link_blocker(session, contact, conversation) if enabled else ""
    if not facts.get("da_nhac_zalo"):  # khách cho luôn giờ gọi nên chưa qua câu hỏi giờ
        text = f"{text} {turn.script['nhac_zalo']}"
    in_lead = enabled and url in lead  # khách vừa bấm "Gửi hồ sơ ngay" ở lượt này
    sent_before = facts.get("da_gui_link") or (in_lead and f"{utcnow().astimezone(VIETNAM):%H:%M ngày %d/%m}")
    with_link = enabled and not blocker and not sent_before
    if with_link:
        text = f"{text}\n\n{turn.settings.onboarding_text.replace('{link}', url)}"
    # Mỗi lượt chỉ gửi được một tin, nên bài mẫu vừa sửa đi cùng câu xác nhận.
    error = turn.send("\n\n".join(p for p in (lead, sample, text) if p), kind="mau_bai" if sample else "kich_ban")
    if error == outbox.SUPERSEDED:
        if sample:
            turn.remember(anh="cho_ten")
        return  # khách vừa nhắn thêm (có thể là rút lại): chưa bàn giao vội

    def change(session, contact):
        if contact.consent_at is None:
            contact.consent_at = utcnow()
            session.add(Consent(contact_id=contact.id, purpose="goi_huong_dan_mo_shop",
                                text_shown=turn.script["hoi"]["gio"]["cau"]))
        summary = handoff.draft_summary(session, contact)
        now = utcnow().astimezone(VIETNAM)
        link = ""
        if sent_before and (facts.get("da_gui_link") or not error):
            link = f"\nLink nộp hồ sơ: đã gửi lúc {sent_before}."
        elif with_link and not error:
            link = f"\nLink nộp hồ sơ: đã gửi lúc {now:%H:%M ngày %d/%m}."
            session.add(AuditLog(action="tu_gui_link_ho_so", target=f"contact:{contact.id}"))
        elif enabled:
            link = f"\nLink nộp hồ sơ: CHƯA gửi, vì {blocker or 'tin xác nhận gửi lỗi, xem lại hội thoại'}."
        summary = f"Hẹn gọi: {when} (chọn ngày {now:%d/%m}){link}\n\n{summary}"
        ticket = handoff.open_ticket(session, contact)
        if urgent and ticket:  # phiếu đã báo lúc khách cho số: báo lại, lần này ghi gấp
            ticket.notified_at = None
        handoff.create(session, contact, None, summary=summary, items=["3"],
                       segment="", assignee_id=None)  # CSKH phân cho nhân viên Merchant

    try:
        turn.edit(change)
    except stages.StageError as exc:
        turn.flag(f"Chưa lập được phiếu: {exc}")
        return
    if error:  # sau bàn giao không tự gửi nữa, nên người phải báo khách
        turn.flag("Đã lập phiếu, nhưng câu xác nhận chưa tới khách: nhân viên báo giúp giờ hẹn gọi.")
