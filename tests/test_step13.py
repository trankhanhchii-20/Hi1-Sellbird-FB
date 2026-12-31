"""Khâu C theo 3 nhịp: gợi quan tâm, cho thấy giá trị, chốt bước tiếp. Câu chữ đúng bản đã duyệt."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from test_step2 import Sender, env, every, one, set_page  # noqa: F401
from test_step6 import MAN, Bot, Chat, shop  # noqa: F401

from app import reminders
from app.handoff import CHECKLIST
from app.models import Contact, Conversation, Draft, Handoff, utcnow

WORDS = yaml.safe_load(Path("app/loi-thoai-3-nhip.yaml").read_text(encoding="utf-8"))
APPROVED = " ".join(Path("docs/loi-thoai-3-nhip.md").read_text(encoding="utf-8").split())


def spoken(line: str) -> str:
    """Câu đã duyệt khi đứng trước câu hỏi: chữ "ạ" nhường cho câu hỏi cuối. Chữ "Dạ" chỉ còn ở đầu tin."""
    return line.replace(" ạ", "").removeprefix("Dạ ")


def HOT(text):
    return text.replace("{hotline}", "1900 066 859")


def test_every_line_matches_the_approved_document():
    lines = [WORDS["mo_dau"], *WORDS["loi_ich"].values(), WORDS["xin_anh"], WORDS["xem_thu"],
             WORDS["bai_mau"]["dau"], WORDS["bai_mau"]["hoi"], *WORDS["chua_anh"].values(),
             WORDS["quyen_loi"]["cau"], WORDS["quyen_loi"]["hoi"], WORDS["hoi_them"]["cau"],
             HOT(WORDS["cac_buoc"]["cau"]), WORDS["cac_buoc"]["hoi"], WORDS["ho_so"]["hoi"],
             *WORDS["ban_khoan"].values(), WORDS["cho_nhan_vien"],
             WORDS["vao_nhip_3"], WORDS["nhac"]["nhip_1"], WORDS["nhac"]["nhip_2"],
             WORDS["nhac"]["nhip_3"].replace("{thieu}", "[ĐIỀU CÒN THIẾU]"), WORDS["nhac"]["cuoi"]]
    assert [line for line in lines if line not in APPROVED] == []
    for spec in ("bai_mau", "quyen_loi", "hoi_them", "cac_buoc"):
        assert all(len(title) <= 20 and title in APPROVED for title, _ in WORDS[spec]["nut"])


def test_paper_list_matches_the_staff_checklist():
    text = WORDS["ho_so"]["danh_sach"]
    assert [line.split(".")[0] for line in text.splitlines() if line[0].isdigit()] == list(CHECKLIST)
    assert all(len(WORDS["ho_so"][key][0]) <= 20 for key in ("nut_gui", "nut_thay_the", "nut_xem"))


def test_unknown_numbers_and_forbidden_promises_are_never_said():
    text = Path("app/loi-thoai-3-nhip.yaml").read_text(encoding="utf-8")
    said = "\n".join(line for line in text.splitlines() if not line.startswith("#")).lower()
    for word in ("rẻ nhất", "không mất khoản", "10 sản phẩm", "ngày làm việc", "%", "doanh số"):
        assert word not in said


@pytest.mark.parametrize("group, words", [("nong_san", "bán thẳng tới người mua"), ("dac_san", "xem tận mắt"),
                                          ("thu_cong", "kể được cách làm")])
def test_product_alone_opens_beat_two_and_invites_a_photo_once(shop, client, group, words):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    text = chat.tap(f"SP:{group}")
    assert text.index(words) < text.index("phí cổng thanh toán") < text.index("1 ảnh sản phẩm")
    assert text.endswith(WORDS["quyen_loi"]["hoi"]) and "số điện thoại" not in text
    assert "MO:muon" in chat.sender.buttons[-1] and "ANH:bo_qua" not in chat.sender.buttons[-1]
    assert chat.type("alo") == WORDS["hoi_lai"]["moi"][0]


def test_photo_in_beat_two_still_makes_the_sample(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận sấy": MAN}))
    chat.start()
    assert "1 ảnh sản phẩm" in chat.type("chị bán mận sấy")
    assert "BẢN XEM TRƯỚC" in chat.photo() and "MAU:dung" in chat.sender.buttons[-1]
    assert chat.tap("MAU:dung") == WORDS["quyen_loi"]["hoi"]


def test_old_no_photo_button_still_works_then_steps(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.tap("SP:nong_san")
    text = chat.tap("ANH:bo_qua")
    assert "có ảnh lúc nào" in text and "phí cổng thanh toán" not in text and WORDS["hoi_lai"]["moi"][0] in text
    assert "có 4 bước" in chat.tap("MO:buoc")
    text = chat.tap("MO:muon")
    assert text.startswith("Dạ em hỗ trợ mình luôn.") and "đăng ký kinh doanh" in text


def test_objection_buttons_answer_once_then_staff(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.tap("SP:nong_san")
    chat.tap("ANH:bo_qua")
    assert "băn khoăn điều gì" in chat.tap("MO:hoi") and "BK:phi" in chat.sender.buttons[-1]
    text = chat.tap("BK:phi")
    assert spoken(WORDS["ban_khoan"]["phi"]) in text and text.endswith("Mình muốn mở gian hàng luôn không ạ?")
    assert not one(shop, Conversation).needs_human
    assert chat.tap("BK:phi") == WORDS["cho_nhan_vien"] and one(shop, Conversation).needs_human


def test_typed_fee_worry_gets_the_approved_line_only(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mất phí": {"la_cau_hoi": True, "ban_khoan": "phi"}}))
    text = chat.type("mở gian hàng có mất phí không em")
    assert spoken(WORDS["ban_khoan"]["phi"]).lower() in text.lower()
    assert "sản phẩm gì" in text and WORDS["mo_dau"] not in text
    assert "trợ lý tự động" in text and [d.kind for d in every(shop, Draft)] == ["kich_ban"]


@pytest.mark.parametrize("said, topic, extra", [
    ("phí hoa hồng thế nào em", "phi", {}),
    ("mỗi đơn mất phí 5% à", "phi", {}),
    ("phí ship ai chịu", "phi", {}),
    ("bao giờ chị nhận tiền", "chi_tiet", {}),
    ("Shopee thu phí cao, bên em thì sao", "san_khac", {}),
    ("có mất phí không", "phi", {"confidence": 0.4}),
    ("có mất phí không", "phi", {"needs_human": True}),
])
def test_other_fee_questions_still_wait_for_staff(shop, client, said, topic, extra):  # noqa: F811
    chat = Chat(shop, client, Bot({said: {"la_cau_hoi": True, "ban_khoan": topic} | extra}))
    chat.start()
    assert chat.type(said) == WORDS["cho_nhan_vien"]
    assert one(shop, Conversation).needs_human
    assert [d.status for d in every(shop, Draft) if d.kind == "ai"] == ["cho_duyet"]


def test_wanting_to_open_jumps_to_beat_three_without_going_back(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"muốn mở": {"dong_y_mo_shop": True}}))
    assert "đăng ký kinh doanh" in chat.type("chị muốn mở gian hàng")
    assert "số điện thoại" in chat.tap("DKKD:co")
    assert "lúc nào" in chat.type("0912345678")
    assert "sáng mai" in chat.tap("GIO:sang_mai") and one(shop, Contact).stage == "da_chuyen_merchant"


def test_phone_in_beat_one_opens_the_ticket_and_closes(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    assert "đăng ký kinh doanh" in chat.type("0912345678") and one(shop, Handoff)


def test_just_looking_is_said_once(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"xem thử": {"xem_thu": True}}))
    chat.start()
    assert chat.type("chị xem thử thôi") == WORDS["xem_thu"]
    assert chat.type("xem thử mà") != WORDS["xem_thu"]


def test_fix_button_then_new_text_remakes_the_sample(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận sấy": MAN, "120": {"gia": "120.000đ"}}))
    chat.start()
    chat.photo(caption="mận sấy")
    assert "cần sửa chỗ nào" in chat.tap("MAU:sua")
    assert "Giá: 120.000đ" in chat.type("giá 120 nghìn")


def test_old_no_photo_button_keeps_the_sample(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"mận sấy": MAN}))
    chat.start()
    chat.photo(caption="mận sấy")
    chat.tap("ANH:bo_qua")
    assert one(shop, Contact).facts["anh"] == "da_gui_mau"


@pytest.mark.parametrize("taps, words", [
    ([], "Mình gửi 1 ảnh kèm tên và giá"),
    (["SP:nong_san"], "còn băn khoăn điều gì"),
    (["SP:nong_san", "ANH:bo_qua", "MO:muon", "DKKD:co"], "chỉ còn thiếu số điện thoại, giờ gọi ạ"),
])
def test_reminder_follows_the_beat(shop, client, taps, words):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    for payload in taps:
        chat.tap(payload)
    sender = Sender()
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), sender)
    assert len(sender.sent) == 1 and words in sender.sent[0] and sender.sent[0].endswith(WORDS["nhac"]["cuoi"])
    assert not re.search(r"\{\w+\}", sender.sent[0])
