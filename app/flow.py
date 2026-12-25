"""Phễu tự động: danh sách thông tin cần lấy, không phải kịch bản bắt đi đúng thứ tự.

Trả lời câu khách hỏi trước, rồi hỏi tiếp đúng một điều còn thiếu. Kéo tối đa 2 lần. Khách bực,
không muốn hoặc bấm "Gặp nhân viên" thì dừng ngay.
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
from app.policy import VIETNAM
from app.textutil import find_phone, opt_out_level, regulated_goods

log = logging.getLogger("hi1.flow")

SLOTS = ("anh", "san_pham", "dkkd", "sdt", "gio")  # ảnh trước: câu xin ảnh xin luôn tên và các điều khác
MAX_PULLS = 2
MAX_FIXES = 3  # làm lại bài mẫu quá số lần này thì chuyển nhân viên
DETAILS = {"san_pham": "Tên sản phẩm", "gia": "Giá", "quy_cach": "Quy cách", "noi_san_xuat": "Nơi sản xuất"}
PRODUCT_GROUPS = {"nong_san": "Nông sản", "dac_san": "Đặc sản chế biến", "thu_cong": "Đồ thủ công"}
TIMES = {"sang_mai": "sáng mai", "chieu_mai": "chiều mai", "toi_mai": "tối mai"}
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


def missing(contact: Contact) -> str | None:
    facts = contact.facts or {}
    for slot in SLOTS:
        if slot == "san_pham" and facts.get("anh") == "cho_ten" and not product_name(facts):
            return slot
        if not (contact.phone_enc if slot == "sdt" else facts.get("gio_goi" if slot == "gio" else slot)):
            return slot
    return None


def question(script: dict, settings, slot: str, facts: dict) -> tuple[str, list]:
    spec = script["hoi"][slot]
    text, buttons = spec["cau"], [list(b) for b in spec.get("nut") or []]
    if slot == "anh" and (facts.get("asked") != "anh" or not product_name(facts)):
        text = settings.ask_photo_text
    elif slot == "san_pham" and facts.get("anh") == "cho_ten":
        text, buttons = settings.ask_name_text, []
    buttons.append([script["nut_nhan_vien"], "NHAN_VIEN"])
    return text, buttons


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
    elif contact.consent_at is None and facts.get("asked") == "sdt":
        # Câu xin số đã nói rõ: số dùng để nhân viên Hi1 gọi.
        contact.consent_at = utcnow()
        session.add(Consent(contact_id=contact.id, purpose="goi_huong_dan_mo_shop",
                            text_shown=script["hoi"]["sdt"]["cau"]))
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


class Turn:
    """Một lượt: đọc những tin khách vừa gửi, cập nhật thông tin, gửi nhiều nhất một tin."""

    def __init__(self, sessions, settings, brain, conversation_id, last_id, sender, say, first=False,
                 last_try=True):
        self.sessions, self.settings, self.brain = sessions, settings, brain
        self.conversation_id, self.last_id, self.sender = conversation_id, last_id, sender
        self.save = say
        self.script = load(settings.flow_path)
        self.last_try = last_try  # Claude lỗi nữa thì chuyển người, không chờ thêm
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

    def remember(self, **values) -> None:
        def change(session, contact):
            contact.facts = dict(contact.facts or {}) | values
            if contact.category == "chua_phan_loai" and {"san_pham", "anh", "dkkd"} & values.keys():
                contact.category = "nha_ban"
            if contact.category == "nha_ban" and contact.facts.get("san_pham"):
                stages.agent_advance(session, contact, "dang_tu_van")
                if contact.facts.get("dkkd") == "co":
                    stages.agent_advance(session, contact, "du_dieu_kien")

        self.edit(change)

    def send(self, text: str, buttons: list | None = None, kind: str = "kich_ban", note: str = "") -> str:
        """Trả về "" khi đã gửi; outbox.SUPERSEDED khi khách vừa nhắn thêm và lượt sau sẽ xử lý."""
        if self.first:
            text, self.first = f"{self.script['chao']}\n\n{text}", False
        draft_id = self.save(self.sessions, self.conversation_id, self.last_id, {
            "text": text[:outbox.MAX_CHARS], "kind": kind, "quick_replies": buttons or [],
            "needs_human": False, "reason": note or "Lời trong phễu tự động."})
        if draft_id is None:
            return outbox.SUPERSEDED
        error = outbox.deliver(self.sessions, self.settings, draft_id, sender=self.sender)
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
        return f"{self.script['dau_bai_mau']}\n\n{body}\n\n{self.settings.sample_check_text}"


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
    before = missing(turn.contact())
    had = turn.contact().facts or {}
    asked = had.get("asked")

    if "NHAN_VIEN" in payloads:
        turn.stop("nhan_vien", "Khách muốn gặp nhân viên.", turn.script["chuyen_nhan_vien"])
        return ""

    other_product = False
    for payload in payloads:
        key, _, value = payload.partition(":")
        if key == "SP" and value in PRODUCT_GROUPS:
            turn.remember(san_pham=PRODUCT_GROUPS[value], hop_nganh="co")
        elif key == "SP" and value == "khac":
            other_product = True
        elif key == "ANH":
            turn.remember(anh="bo_qua")
        elif key == "DKKD" and value in ("co", "chua"):
            turn.remember(dkkd=value)
        elif key == "GIO" and asked == "gio" and value in (*TIMES, "khong_goi"):
            turn.remember(gio_goi=value)

    result = None
    if typed:
        if opt_out_level(said) == "mo_ho":
            turn.stop("khong_muon", "Câu có thể là từ chối. Agent đã ngừng hỏi.")
            return ""
        result = classify()
        if result.category == "spam":
            return ""
        if result.category == "nguoi_mua":
            turn.stop("nguoi_mua", "Người mua: chuyển CSKH.")
            return ""
        if result.khong_muon:
            turn.stop("khong_muon", "Khách không muốn hoặc đang bực. Agent đã ngừng hỏi.")
            return ""
        if result.gap_nhan_vien:
            turn.stop("nhan_vien", "Khách muốn gặp nhân viên.", turn.script["chuyen_nhan_vien"])
            return ""
        heard = {"san_pham": result.san_pham, "tinh": result.tinh, "gia": result.gia,
                 "nguoi_quyet_dinh": result.nguoi_quyet_dinh,
                 "quy_cach": result.quy_cach, "noi_san_xuat": result.noi_san_xuat,
                 "gio_goi": result.gio_goi if asked == "gio" else "",
                 "dkkd": "" if result.dkkd == "chua_ro" else result.dkkd}
        heard = {k: v.strip()[:300] for k, v in heard.items() if v and v.strip()}
        if result.hop_nganh != "chua_ro":
            heard["hop_nganh"] = result.hop_nganh
        elif heard.get("san_pham") and heard["san_pham"] != (turn.contact().facts or {}).get("san_pham"):
            heard["hop_nganh"] = "chua_ro"  # đổi sản phẩm thì nhóm hàng cũ không còn đúng
        if result.nganh_can_xem_ky:
            heard["can_xem_ky"] = "co"
        if heard:
            turn.remember(**heard)

    turn.ticket()  # trước khi làm bài mẫu hay gửi tin, để việc đó hỏng cũng không mất số
    facts = turn.contact().facts or {}
    sample, vague = None, False
    fix = result.sua_bai_mau if result and facts.get("anh") == "da_gui_mau" else "khong"
    if fix != "khong":
        fixes = int(facts.get("lan_sua") or 0) + 1
        if fixes > MAX_FIXES:
            turn.stop("sua_mau", "Khách vẫn báo bài mẫu sai: nhân viên sửa giúp.", turn.script["chuyen_nhan_vien"])
            return ""
        vague = fix == "chua_ro"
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
        turn.stop("chua_dkkd", "Chưa có đăng ký kinh doanh: nhân viên tư vấn.", turn.script["chua_dang_ky"])
        return ""
    if facts.get("gio_goi") == "khong_goi":
        turn.stop("khong_goi", "Khách không muốn gọi điện, trả lời qua Messenger.",
                  turn.script["chuyen_nhan_vien"])
        return ""

    after = missing(turn.contact())
    is_question = bool(result and (result.la_cau_hoi or result.needs_human or "?" in said))
    start = "GET_STARTED" in payloads
    # "Theo" nghĩa là điều vừa hỏi đã có, hoặc khách đang làm đúng việc được hỏi.
    told = any(facts.get(key) and not had.get(key) for key in DETAILS)
    followed = (not asked or start or other_product or after != before or asked != after or told
                or bool(sample) or fix != "khong")
    pulls = 0 if followed else int(facts.get("pulls") or 0) + 1  # chỉ ghi khi câu hỏi thật sự đi

    if is_question:
        try:
            answered = answer(result)
        except AiUnavailable:
            if sample:  # bài mẫu chưa tới khách: lượt sau làm lại
                turn.remember(anh="cho_ten")
            raise
        return reply_then_ask(turn, answered, after, pulls, sample, can_auto)
    if vague:
        turn.send(turn.settings.ask_fix_text, [[turn.script["nut_nhan_vien"], "NHAN_VIEN"]])
        return ""
    if other_product:
        if turn.send(turn.script["san_pham_khac"], [[turn.script["nut_nhan_vien"], "NHAN_VIEN"]]) == "":
            turn.remember(asked="san_pham", pulls=pulls)
        return ""
    if after is None:
        finish(turn, sample)
        return ""
    if pulls > MAX_PULLS:
        turn.stop("keo_2_lan", "Đã hỏi lại 2 lần mà khách chưa theo.", turn.script["chuyen_nhan_vien"])
        return ""
    text, buttons = question(turn.script, turn.settings, after, facts)
    if sample:
        text = f"{sample}\n\n{text}"
    if turn.send(text, buttons, kind="mau_bai" if sample else "kich_ban") == outbox.SUPERSEDED:
        if sample:  # bài mẫu chưa tới khách: lượt sau làm lại
            turn.remember(anh="cho_ten")
        return ""
    turn.remember(asked=after, pulls=pulls)
    return ""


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
    parts = [fields["text"], sample]
    asking = {"pulls": pulls}
    if after and pulls <= MAX_PULLS:
        text, fields["quick_replies"] = question(turn.script, turn.settings, after, turn.contact().facts or {})
        parts.append(text)
        asking["asked"] = after
    fields["text"] = "\n\n".join(p for p in parts if p)[:outbox.MAX_CHARS]
    draft_id = turn.save(turn.sessions, turn.conversation_id, turn.last_id, fields)
    if draft_id is None:
        return ""
    auto = can_auto(fields)
    error = outbox.deliver(turn.sessions, turn.settings, draft_id, sender=turn.sender) if auto else ""
    if error == outbox.SUPERSEDED:
        if sample:
            turn.remember(anh="cho_ten")
        return ""
    turn.remember(**asking)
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
    if not product_name(facts):
        return "khách mới chọn nhóm hàng, chưa nói rõ sản phẩm"
    said = [facts.get("san_pham") or "", *session.scalars(select(Message.text).where(
        Message.conversation_id == conversation.id, Message.direction == "in")),
        *session.scalars(select(Draft.text).where(
            Draft.conversation_id == conversation.id, Draft.kind == "mau_bai"))]
    if facts.get("can_xem_ky") or regulated_goods("\n".join(said)):
        return "có thể thuộc nhóm cần xem giấy tờ kỹ (thực phẩm chức năng, mỹ phẩm, rượu bia, hóa chất)"
    return ""


def finish(turn: Turn, sample: str | None = None) -> None:
    """Đủ thông tin và đã đồng ý cho gọi: xác nhận với khách rồi tự lập phiếu bàn giao."""
    facts = turn.contact().facts or {}
    when = TIMES.get(facts.get("gio_goi"), facts.get("gio_goi"))
    text, url = turn.script["hoan_tat"].replace("{gio}", str(when)), turn.settings.onboarding_url.strip()
    with turn.sessions() as session:
        conversation = session.get(Conversation, turn.conversation_id)
        contact = session.get(Contact, conversation.contact_id)
        enabled = session.get(Page, contact.page_id).auto_link and url.startswith("https://")
        blocker = link_blocker(session, contact, conversation) if enabled else ""
    with_link = enabled and not blocker
    if with_link:
        text = f"{text}\n\n{turn.settings.onboarding_text.replace('{link}', url)}"
    # Mỗi lượt chỉ gửi được một tin, nên bài mẫu vừa sửa đi cùng câu xác nhận.
    error = turn.send(f"{sample}\n\n{text}" if sample else text, kind="mau_bai" if sample else "kich_ban")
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
        if with_link and not error:
            link = f"\nLink nộp hồ sơ: đã gửi lúc {now:%H:%M ngày %d/%m}."
            session.add(AuditLog(action="tu_gui_link_ho_so", target=f"contact:{contact.id}"))
        elif enabled:
            link = f"\nLink nộp hồ sơ: CHƯA gửi, vì {blocker or 'tin xác nhận gửi lỗi, xem lại hội thoại'}."
        summary = f"Hẹn gọi: {when} (chọn ngày {now:%d/%m}){link}\n\n{summary}"
        handoff.create(session, contact, None, summary=summary, items=["3"],
                       segment="", assignee_id=None)

    try:
        turn.edit(change)
    except stages.StageError as exc:
        turn.flag(f"Chưa lập được phiếu: {exc}")
        return
    if error:  # sau bàn giao không tự gửi nữa, nên người phải báo khách
        turn.flag("Đã lập phiếu, nhưng câu xác nhận chưa tới khách: nhân viên báo giúp giờ hẹn gọi.")
