"""Tin đến trong lúc agent đang soạn phải được thấy trước khi gửi; tin kẹt "đang gửi" không gửi lại."""

import time
from datetime import timedelta

from conftest import post_webhook
from sqlalchemy import select
from test_step2 import env  # noqa: F401
from test_step6 import Bot, Chat, shop  # noqa: F401

from app import outbox
from app.models import Contact, Conversation, Draft, Handoff, utcnow


class Interrupted(Bot):
    """Khách nhắn thêm đúng lúc agent đang gọi model. Web chỉ xếp hàng, worker đang bận."""

    def __init__(self, client, message, **kwargs):
        super().__init__(**kwargs)
        self.client, self.message = client, message

    def classify(self, history, docs):
        if self.message:
            body = {"object": "page", "entry": [{"id": "111000", "messaging": [{
                "sender": {"id": "9000001234"}, "recipient": {"id": "111000"},
                "timestamp": int(time.time() * 1000) + 999, "message": self.message}]}]}
            self.message = None
            post_webhook(self.client, body)
        return super().classify(history, docs)


def test_stop_while_thinking_sends_nothing(shop, client):  # noqa: F811
    shop.state.settings.reply_delay_seconds = 0  # để lượt kế chạy ngay trong test
    chat = Chat(shop, client)
    chat.start()
    chat.bot = Interrupted(client, {"mid": "stop", "text": "Dừng"})
    before = len(chat.sender.sent)
    chat.type("chao em")
    assert len(chat.sender.sent) == before and chat.one(Contact).opted_out_at
    assert not chat.one(Conversation).needs_human


def test_staff_button_while_thinking_sends_only_the_handover(shop, client):  # noqa: F811
    shop.state.settings.reply_delay_seconds = 0  # để lượt kế chạy ngay trong test
    chat = Chat(shop, client)
    chat.start()
    chat.bot = Interrupted(client, {"mid": "nv", "text": "Gặp nhân viên", "quick_reply": {"payload": "NHAN_VIEN"}})
    before = len(chat.sender.sent)
    chat.type("chao em")
    assert len(chat.sender.sent) == before + 1 and "chuyển nhân viên" in chat.sender.sent[-1]
    assert chat.one(Handoff) is None and chat.one(Contact).facts["flow_off"] == "nhan_vien"


def test_new_message_while_thinking_gets_one_reply(shop, client):  # noqa: F811
    shop.state.settings.reply_delay_seconds = 0  # để lượt kế chạy ngay trong test
    chat = Chat(shop, client)
    chat.start()
    chat.bot = Interrupted(client, {"mid": "more", "text": "em oi"})
    before = len(chat.sender.sent)
    chat.type("chao em")
    assert len(chat.sender.sent) == before + 1
    assert chat.one(Contact).facts["pulls"] == 1  # lượt bị thay không bị đếm hai lần


def test_stuck_send_goes_to_staff_and_is_not_resent(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    with shop.state.sessions() as session:
        draft = session.scalar(select(Draft))
        draft.status, draft.text = "dang_gui", "tin chưa rõ đã đi chưa"
        session.commit()
    sessions = shop.state.sessions
    assert outbox.release_stuck(sessions) == 0  # còn mới thì để yên
    assert outbox.release_stuck(sessions, utcnow() + timedelta(minutes=10)) == 1
    assert chat.one(Draft).status == "loi_gui" and chat.one(Conversation).note == outbox.UNSURE
