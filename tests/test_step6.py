"""Phễu tự động: nút bấm, bài mẫu từ ảnh, kéo về tối đa 2 lần, gặp nhân viên, tự bàn giao."""

import time
from datetime import timedelta

import pytest
from conftest import post_webhook
from sqlalchemy import select
from test_step2 import FakeBrain, Sender, env  # noqa: F401

from app import reminders, reply
from app.ai import Sample
from app.ingest import process_one
from app.meta.media import fetch_image
from app.meta.send import quick_reply
from app.models import Consent, Contact, Conversation, Draft, Handoff, Message, Page, utcnow

IMAGE = "https://scontent.xx.fbcdn.net/v/man.jpg"
MAN = {"san_pham": "Mận sấy dẻo", "gia": "90.000đ", "quy_cach": "túi 500 g", "noi_san_xuat": "Sơn La",
       "hop_nganh": "co"}


class Bot(FakeBrain):
    """Lời gõ tay được phân loại theo bảng; không khớp thì chẳng rút ra được gì."""

    def __init__(self, said=None, **kwargs):
        super().__init__(**kwargs)
        self.said, self.description, self.asked_with = said or {}, "Quả dẻo, màu nâu đỏ.", []

    def classify(self, history, docs):
        last = history[-1][1]
        self.c = next((v for k, v in self.said.items() if k in last), {})
        return super().classify(history, docs)

    def sample(self, image, media_type, said):
        self.asked_with.append(said)
        return Sample(description=self.description, unclear=False)


def fetch(url):
    return b"anh", "image/jpeg"


@pytest.fixture
def shop(env):  # noqa: F811
    with env.state.sessions() as session:
        session.scalar(select(Page)).auto_flow = True
        session.commit()
    return env


class Chat:
    def __init__(self, app, client, bot=None):
        self.app, self.client, self.bot, self.n = app, client, bot or Bot(), 0
        self.sender = Sender()

    def event(self, **event):
        self.n += 1
        base = {"sender": {"id": "9000001234"}, "recipient": {"id": "111000"},
                "timestamp": int(time.time() * 1000) + self.n}
        body = {"object": "page", "entry": [{"id": "111000", "messaging": [base | event]}]}
        assert post_webhook(self.client, body).status_code == 200
        state = self.app.state
        while process_one(state.sessions, 0, state.settings.encryption_key):
            pass
        while reply.run_one(state.sessions, state.settings, self.bot, self.sender, fetch):
            pass
        return self.sender.sent[-1] if self.sender.sent else ""

    def type(self, text):
        return self.event(message={"mid": f"in_{self.n}", "text": text})

    def tap(self, payload, title="nút"):
        return self.event(message={"mid": f"in_{self.n}", "text": title,
                                   "quick_reply": {"payload": payload}})

    def photo(self, caption=None, url=IMAGE):
        text = {"text": caption} if caption else {}
        return self.event(message={"mid": f"in_{self.n}", "attachments": [
            {"type": "image", "payload": {"url": url}}]} | text)

    def start(self):
        return self.event(postback={"mid": f"pb_{self.n}", "title": "Bắt đầu", "payload": "GET_STARTED"})

    def one(self, model):
        with self.app.state.sessions() as session:
            return session.scalar(select(model))


def test_full_path_to_handoff(shop, client):
    chat = Chat(shop, client, Bot({"mận sấy": MAN}))
    first = chat.start()
    assert "trợ lý" in first and "hoàn toàn miễn phí" in first and "sản phẩm gì" in first
    assert "số điện thoại" not in first and "SP:nong_san" in chat.sender.buttons[-1]
    sample = chat.photo(caption="mận sấy 90k, túi 500 g, Sơn La")
    assert "BẢN XEM TRƯỚC" in sample and "Mận sấy dẻo\nQuả dẻo" in sample and "đăng ký" not in sample
    assert "Giá: 90.000đ\nQuy cách: túi 500 g\nNơi sản xuất: Sơn La" in sample
    assert "đúng sản phẩm của mình chưa" in sample
    assert "phí cổng thanh toán" in chat.tap("MAU:dung") and chat.sender.buttons[-1][0] == "MO:muon"
    assert "đăng ký kinh doanh" in chat.tap("MO:muon")
    assert "số điện thoại" in chat.tap("DKKD:co")
    assert "user_phone_number" not in chat.sender.buttons[-1]
    assert "lúc nào" in chat.tap("+84912345678", "+84912345678")
    done = chat.tap("GIO:chieu_mai")
    assert "chiều mai" in done

    contact, handoff = chat.one(Contact), chat.one(Handoff)
    assert contact.stage == "da_chuyen_merchant" and contact.phone_enc and contact.consent_at
    assert "chiều mai" in handoff.summary and chat.one(Consent).purpose == "goi_huong_dan_mo_shop"
    with shop.state.sessions() as session:
        assert "PHONE" in [m.payload for m in session.scalars(select(Message))]
        assert not any("8491" in m.payload for m in session.scalars(select(Message)))


def test_skips_what_customer_already_said(shop, client):
    bot = Bot({"mận": {"san_pham": "mận sấy", "dkkd": "co"}})
    chat = Chat(shop, client, bot)
    reply_text = chat.type("chị làm mận sấy, có hộ kinh doanh rồi")
    assert "ảnh" in reply_text and "đăng ký" not in reply_text
    assert chat.one(Contact).stage == "du_dieu_kien"


def test_pulls_back_twice_then_hands_to_staff(shop, client):
    chat = Chat(shop, client)
    chat.start()
    assert "sản phẩm gì" in chat.type("alo")
    assert "mặt hàng nào" in chat.type("hmm")
    assert "nhân viên" in chat.type("kệ đi")
    assert chat.one(Contact).facts["flow_off"] == "keo_2_lan" and chat.one(Conversation).needs_human
    count = len(chat.sender.sent)
    chat.type("thế à")
    assert len(chat.sender.sent) == count  # đã thôi kéo


def test_answers_side_question_then_asks_one_thing(shop, client):
    with shop.state.sessions() as session:
        page = session.scalar(select(Page))
        page.autonomy_level, page.auto_groups = "tu_gui_cau_mau", ["faq-mo-shop"]
        session.commit()
    chat = Chat(shop, client, Bot({"thế nào": {"la_cau_hoi": True, "faq_id": "faq-mo-shop"}}))
    chat.start()
    text = chat.type("mở shop thế nào em?")
    assert text.index("nhân viên sẽ hướng dẫn") < text.index("sản phẩm gì")
    assert chat.sender.buttons[-1][-1] == "NHAN_VIEN"


def test_fee_question_waits_for_staff(shop, client):
    chat = Chat(shop, client, Bot({"phí": {"la_cau_hoi": True, "needs_human": True}}))
    chat.start()
    count = len(chat.sender.sent)
    chat.type("phí bao nhiêu em?")
    assert len(chat.sender.sent) == count + 1 and "ghi nhận câu hỏi" in chat.sender.sent[-1]  # chỉ câu hẹn
    assert chat.one(Conversation).needs_human
    with shop.state.sessions() as session:
        draft = session.scalar(select(Draft).where(Draft.status == "cho_duyet"))
    assert draft.quick_replies[-1][1] == "NHAN_VIEN"


def test_staff_button_and_annoyed_customer_stop_the_flow(shop, client):
    chat = Chat(shop, client)
    chat.start()
    assert "chuyển nhân viên" in chat.event(
        postback={"mid": "menu", "title": "Gặp nhân viên Hi1", "payload": "NHAN_VIEN"})
    assert chat.one(Contact).facts["flow_off"] == "nhan_vien" and chat.one(Conversation).needs_human


def test_annoyed_is_silent(shop, client):
    chat = Chat(shop, client, Bot({"phiền": {"khong_muon": True}}))
    chat.start()
    count = len(chat.sender.sent)
    chat.type("phiền quá")
    assert len(chat.sender.sent) == count and chat.one(Contact).facts["flow_off"] == "khong_muon"


def test_stop_word_still_wins(shop, client):
    chat = Chat(shop, client)
    chat.start()
    count = len(chat.sender.sent)
    chat.type("Dừng")
    assert len(chat.sender.sent) == count and chat.one(Contact).opted_out_at


def test_sample_with_invented_claim_goes_to_staff(shop, client):
    bot = Bot({"mận": MAN})
    bot.description = "Mận đạt OCOP."
    chat = Chat(shop, client, bot)
    chat.start()
    text = chat.photo(caption="mận sấy")
    assert "OCOP" not in text and "Mở gian hàng trên Hi1, mình được" in text
    assert chat.one(Contact).facts["anh"] == "cho_nhan_vien" and chat.one(Conversation).needs_human


def test_no_registration_goes_to_staff(shop, client):
    chat = Chat(shop, client)
    chat.start()
    assert "tư vấn" in chat.tap("DKKD:chua")
    assert chat.one(Handoff) is None


def test_off_by_default(env, client):  # noqa: F811
    chat = Chat(env, client)
    chat.start()
    assert chat.sender.sent == []


def test_reminds_once_without_approval(shop, client):
    chat = Chat(shop, client)
    chat.start()
    sender = Sender()
    later = utcnow() + timedelta(hours=21)
    reminders.run(shop.state.sessions, shop.state.settings, later, sender)
    reminders.run(shop.state.sessions, shop.state.settings, later, sender)
    assert len(sender.sent) == 1 and "Dừng" in sender.sent[0]


def test_image_only_from_meta_and_button_format():
    with pytest.raises(ValueError):
        fetch_image("https://evil.example.com/a.jpg")
    with pytest.raises(ValueError):
        fetch_image("http://scontent.fbcdn.net/a.jpg")
    assert quick_reply("", "user_phone_number") == {"content_type": "user_phone_number"}
    assert quick_reply("x" * 30, "A")["title"] == "x" * 20
