"""Xin ảnh kèm đủ thông tin trong một tin; chỉ làm bài mẫu theo tên nhà bán nói; sửa được bài."""

from datetime import timedelta

import pytest
from test_step2 import Sender, env, every, one  # noqa: F401
from test_step6 import MAN, Bot, Chat, shop  # noqa: F401

from app import reminders
from app.models import Contact, Conversation, Handoff, utcnow

NAME = {"mận sấy": {"san_pham": "Mận sấy dẻo", "hop_nganh": "co"}}


def test_photo_alone_asks_for_the_name_and_never_guesses(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot(NAME))
    chat.start()
    asked = chat.photo()
    assert "tên sản phẩm" in asked and "BẢN XEM TRƯỚC" not in asked and chat.bot.asked_with == []
    assert "san_pham" not in one(shop, Contact).facts and chat.sender.buttons[-1] == ["NHAN_VIEN"]
    sample = chat.type("mận sấy nhé em")  # dùng lại ảnh đã gửi ở lượt trước
    assert "BẢN XEM TRƯỚC" in sample and "Mận sấy dẻo" in sample
    assert "Giá: …\nQuy cách: …\nNơi sản xuất: …" in sample  # thiếu thì để trống, không hỏi thêm
    assert "đăng ký kinh doanh" in sample


def test_details_from_an_earlier_message_are_used(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận": MAN}))
    chat.start()
    assert "ảnh" in chat.type("chị có mận sấy 90k túi 500 g ở Sơn La")
    sample = chat.photo()
    assert "Giá: 90.000đ" in sample and "Nơi sản xuất: Sơn La" in sample
    assert "Tên sản phẩm: Mận sấy dẻo" in chat.bot.asked_with[0] and "túi 500 g" in chat.bot.asked_with[0]


def test_group_button_is_not_a_name(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    assert "sản phẩm gì" in chat.tap("ANH:bo_qua") and "SP:dac_san" in chat.sender.buttons[-1]
    assert "đăng ký" in chat.tap("SP:dac_san")
    assert "tên sản phẩm" in chat.photo() and chat.bot.asked_with == []


def test_seller_corrects_the_sample(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận sấy": MAN, "120": {"gia": "120.000đ", "sua_bai_mau": "co"}}))
    chat.start()
    chat.photo(caption="mận sấy")
    again = chat.type("giá 120 nghìn mới đúng em")
    assert "BẢN XEM TRƯỚC" in again and "Giá: 120.000đ" in again and "đăng ký kinh doanh" in again
    assert "giá 120 nghìn mới đúng" in chat.bot.asked_with[-1] and len(chat.bot.asked_with) == 2
    assert "số điện thoại" in chat.tap("DKKD:co") and len(chat.bot.asked_with) == 2


def test_vague_complaint_asks_what_to_fix_then_gives_up_to_staff(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận sấy": MAN, "sai": {"sua_bai_mau": "chua_ro"}}))
    chat.start()
    chat.photo(caption="mận sấy")
    for _ in range(3):
        assert "cần sửa chỗ nào" in chat.type("sai rồi em")
    assert "nhân viên" in chat.type("vẫn sai em ơi")
    assert one(shop, Contact).facts["flow_off"] == "sua_mau" and one(shop, Conversation).needs_human
    assert len(chat.bot.asked_with) == 1


def test_correction_with_the_last_answer_still_shows_the_new_sample(shop, client):  # noqa: F811
    last = {"gia": "120.000đ", "gio_goi": "chiều mai", "sua_bai_mau": "co"}
    chat = Chat(shop, client, Bot({"mận sấy": MAN, "chiều": last}))
    chat.start()
    chat.photo(caption="mận sấy")
    chat.tap("DKKD:co")
    chat.type("0912345678")
    done = chat.type("chiều mai gọi chị, giá 120 nghìn nhé")
    assert "Giá: 120.000đ" in done and "gọi mình chiều mai" in done
    assert "Giá: 120.000đ" in one(shop, Handoff).summary and "Quy cách: túi 500 g" in one(shop, Handoff).summary


def test_not_giving_the_name_is_asked_twice_then_staff(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.photo()
    assert "tên sản phẩm" in chat.type("ừ")
    assert "tên sản phẩm" in chat.type("ok")
    assert "nhân viên" in chat.type("thế à")
    assert one(shop, Contact).facts["flow_off"] == "keo_2_lan"


@pytest.mark.parametrize("photo, words", [(False, "Ví dụ: Mật ong"), (True, "tên sản phẩm")])
def test_reminder_repeats_the_right_question(shop, client, photo, words):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    if photo:
        chat.photo()
    sender = Sender()
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), sender)
    assert len(sender.sent) == 1 and words in sender.sent[0]
