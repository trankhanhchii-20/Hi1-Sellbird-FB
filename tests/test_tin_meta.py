"""Tin tự động đặt bên Meta Business Suite: không phải nhân viên trả lời, agent vẫn dẫn tiếp."""

import pytest
from test_step2 import Sender, env, every, login, one, say, set_page  # noqa: F401
from test_step6 import Bot, Chat, shop  # noqa: F401

from app.ai import render_history
from app.models import Contact, Message, Page
from app.textutil import is_auto_text

TEXT = "Đây là tin tự động của Hi1. Mở gian hàng miễn phí.\nMình đang bán sản phẩm gì ạ?"
HONEY = {"mật ong": {"san_pham": "mật ong", "nhom": "dac_san", "hop_nganh": "co", "category": "nha_ban"}}


def meta_says(app, client, text=TEXT):
    say(app, client, text, mid="tin_meta", is_echo=True)


def test_agent_carries_on_after_metas_message(shop, client):  # noqa: F811
    set_page(shop, meta_auto_text=TEXT)
    chat = Chat(shop, client, Bot(HONEY))
    meta_says(shop, client, f"Chào Lan,  {TEXT}")
    contact = one(shop, Contact)
    assert contact.first_source == "comment" and "flow_off" not in contact.facts
    assert every(shop, Message)[0].sent_by == "meta" and chat.sender.sent == []
    text = chat.type("chị bán mật ong")
    assert text.startswith("Dạ em chào mình, em là trợ lý tự động của Hi1.")  # agent luôn tự giới thiệu
    assert "Mình đang bán sản phẩm gì" not in text and "Mình muốn mở gian hàng" in text


def test_staff_message_still_stops_the_agent(shop, client):  # noqa: F811
    set_page(shop, meta_auto_text=TEXT)
    chat = Chat(shop, client, Bot(HONEY))
    meta_says(shop, client)
    say(shop, client, "Chào chị, em là Hoa bên Hi1", mid="tay", is_echo=True)
    assert one(shop, Contact).facts["flow_off"] == "nhan_vien"
    chat.type("chị bán mật ong")
    assert chat.sender.sent == []


def test_without_the_setting_nothing_changes(shop, client):  # noqa: F811
    meta_says(shop, client)
    contact = one(shop, Contact)
    assert contact.facts["flow_off"] == "nhan_vien" and contact.first_source == "messenger"


@pytest.mark.parametrize("sent, match", [
    ("CÂU MỘT  đủ dài để khai", True), ("Chào Lan, câu hai cũng đủ dài nhé.", True),
    ("câu một", False), ("", False),
])
def test_matching_ignores_spacing_and_case_only(sent, match):
    assert is_auto_text("Câu một đủ dài\nđể khai\r\n\r\ncâu hai cũng đủ dài", sent) is match
    assert is_auto_text("", sent) is False


def test_history_marks_metas_message():
    assert render_history([("meta", "a"), ("out", "b")]) == "<tin_tu_dong>a</tin_tu_dong>\n<page>b</page>"


def test_admin_saves_the_text_and_short_ones_are_refused(shop, client):  # noqa: F811
    login(client, "ad@example.com")
    token = client.get("/thiet-lap").text.split('name="csrf" value="')[1].split('"')[0]
    data = {"csrf": token, "action": "luu", "level": "duyet_tat_ca", "auto_flow": "co", "meta_text": TEXT}
    client.post("/thiet-lap/1", data=data)
    assert one(shop, Page).meta_auto_text.split() == TEXT.split()
    assert TEXT.split("\n")[1] in client.get("/thiet-lap").text
    assert "Chưa lưu" in client.post("/thiet-lap/1", data=data | {"meta_text": f"{TEXT}\n\nchào chị"}).text
    assert "chào chị" not in one(shop, Page).meta_auto_text
