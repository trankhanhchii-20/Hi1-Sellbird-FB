"""Tự gửi link nộp hồ sơ cùng câu xác nhận, khi nhà bán đủ 5 điều và không vướng gì."""

import pytest
from test_step2 import env, every, one, set_page  # noqa: F401
from test_step6 import MAN, Bot, Chat, shop  # noqa: F401
from test_step8 import Flaky
from test_web import login

from app.models import AuditLog, Contact, Conversation, Handoff, Page
from app.textutil import regulated_goods

LINK = "https://hi1-thu-ho-so-nha-ban.vercel.app"
PHONE = "0912345678"
CHE = {"san_pham": "chè Thái Nguyên", "hop_nganh": "co"}


@pytest.fixture
def linked(shop):  # noqa: F811
    set_page(shop, auto_link=True)
    return shop


def finish(chat, dkkd="DKKD:co", gio="GIO:chieu_mai"):
    chat.tap("ANH:bo_qua")
    chat.tap(dkkd)
    chat.type(PHONE)
    return chat.tap(gio)


def seller(app, client, first="chị bán chè", said=None, **kwargs):
    chat = Chat(app, client, Bot({first: CHE} | (said or {}), **kwargs))
    chat.type(first)
    return chat


def test_link_goes_with_the_confirmation_once(linked, client):
    chat = seller(linked, client)
    done = finish(chat)
    assert "chiều mai" in done and LINK in done
    assert "không đổi được" in done and "hộ kinh doanh" in done and "nhân viên gọi" in done
    assert "Link nộp hồ sơ: đã gửi lúc" in one(linked, Handoff).summary
    assert "tu_gui_link_ho_so" in [a.action for a in every(linked, AuditLog)]
    chat.type("cảm ơn em")
    assert sum(LINK in text for text in chat.sender.sent) == 1


def test_link_does_not_wait_for_a_photo(linked, client):
    chat = seller(linked, client)
    chat.tap("MO:muon")
    chat.tap("DKKD:co")
    chat.type(PHONE)
    assert LINK in chat.tap("GIO:sang_mai") and "anh" not in one(linked, Contact).facts


def test_off_by_default(shop, client):  # noqa: F811
    assert not one(shop, Page).auto_link
    done = finish(seller(shop, client))
    assert "chiều mai" in done and LINK not in done and "Link nộp" not in one(shop, Handoff).summary


def test_photo_sample_names_the_product(linked, client):
    chat = Chat(linked, client, Bot({"mận": MAN}))
    chat.start()
    chat.photo(caption="mận sấy")
    chat.tap("DKKD:co")
    chat.type(PHONE)
    assert LINK in chat.tap("GIO:sang_mai")


@pytest.mark.parametrize("description", ["Chai rượu mận.", "Lọ serum mận."])
def test_regulated_goods_seen_in_the_photo_wait(linked, client, description):
    chat = Chat(linked, client, Bot({"mận": MAN}))
    chat.bot.description = description
    chat.start()
    chat.photo(caption="mận nhà làm")
    chat.tap("DKKD:co")
    chat.type(PHONE)
    assert LINK not in chat.tap("GIO:sang_mai")
    assert "cần xem giấy tờ kỹ" in one(linked, Handoff).summary


def test_group_button_alone_does_not_name_the_product(linked, client):
    chat = Chat(linked, client)
    chat.start()
    chat.tap("SP:dac_san")
    assert LINK not in finish(chat) and "chưa nói rõ sản phẩm" in one(linked, Handoff).summary


@pytest.mark.parametrize("facts, note", [
    ({"hop_nganh": "khong"}, "nhóm hàng"), ({"hop_nganh": "chua_ro"}, "nhóm hàng"),
    ({"nganh_can_xem_ky": True}, "giấy tờ kỹ"), ({"san_pham": "rượu cần"}, "giấy tờ kỹ")])
def test_unsure_products_wait_for_merchant(linked, client, facts, note):
    chat = Chat(linked, client, Bot({"chị bán": CHE | facts}))
    chat.type("chị bán hàng nhà làm")
    done = finish(chat)
    assert "chiều mai" in done and LINK not in done
    assert "CHƯA gửi" in one(linked, Handoff).summary and note in one(linked, Handoff).summary


def test_changed_product_forgets_the_old_group(linked, client):
    chat = Chat(linked, client, Bot({"đồ điện": {"san_pham": "đồ điện cũ"}}))
    chat.start()
    chat.tap("ANH:bo_qua")
    chat.tap("SP:nong_san")
    chat.type("à chị bán đồ điện")
    assert LINK not in finish(chat)


def test_open_question_holds_the_link(linked, client):
    chat = seller(linked, client, said={"phí": {"la_cau_hoi": True, "needs_human": True}})
    chat.type("phí bao nhiêu em?")
    assert one(linked, Conversation).needs_human
    assert LINK not in finish(chat) and "chờ nhân viên" in one(linked, Handoff).summary


@pytest.mark.parametrize("last", [{"dkkd": "DKKD:chua"}, {"gio": "GIO:khong_goi"}])
def test_no_registration_or_no_call_gets_no_link(linked, client, last):
    chat = seller(linked, client)
    finish(chat, **last)
    assert not any(LINK in text for text in chat.sender.sent)


def test_paused_page_and_bad_link_send_nothing(linked, client):
    linked.state.settings.onboarding_url = "http://khong-an-toan.example"
    chat = seller(linked, client)
    assert "http" not in finish(chat)


def test_failed_confirmation_is_written_on_the_ticket(linked, client):
    chat = seller(linked, client)
    chat.tap("ANH:bo_qua")
    chat.tap("DKKD:co")
    chat.type(PHONE)
    chat.sender = Flaky(99)
    assert chat.tap("GIO:chieu_mai") == ""
    assert "CHƯA gửi, vì tin xác nhận gửi lỗi" in one(linked, Handoff).summary
    assert one(linked, Conversation).needs_human


def test_stop_before_the_last_step_gets_no_link(linked, client):
    chat = seller(linked, client)
    chat.tap("ANH:bo_qua")
    chat.type(PHONE)
    chat.type("Dừng")
    chat.tap("DKKD:co")
    chat.tap("GIO:chieu_mai")
    assert one(linked, Contact).opted_out_at and not any(LINK in text for text in chat.sender.sent)


def test_link_is_never_in_comment_replies(linked):
    settings = linked.state.settings
    assert "http" not in settings.comment_auto_text and "http" not in settings.comment_reply_text


def test_only_admin_turns_the_link_on(env, client):  # noqa: F811
    login(client, "ad@example.com")
    token = client.get("/thiet-lap").text.split('name="csrf" value="')[1].split('"')[0]
    data = {"action": "luu", "level": "duyet_tat_ca", "auto_link": "co", "csrf": token}
    client.post("/thiet-lap/1", data=data)
    assert one(env, Page).auto_link and "link=co" in one(env, AuditLog).target
    client.cookies.clear()
    login(client, "sd@example.com")
    assert client.post("/thiet-lap/1", data=data).status_code == 403


@pytest.mark.parametrize("text", ["Rượu cần", "ruou can", "kem dưỡng da", "my pham handmade", "thuốc nam",
                                  "TPCN", "nước giặt", "bia thủ công", "chè\nhoa chat"])
def test_regulated(text):
    assert regulated_goods(text)


@pytest.mark.parametrize("text", ["kích thước 20cm", "gỗ làm bìa sách", "chè Thái Nguyên", "mận sấy dẻo",
                                  "sản phẩm thuộc nhóm nông sản", "kem dừa", ""])
def test_not_regulated(text):
    assert not regulated_goods(text)


def test_opening_steps_offer_the_link_the_list_and_the_hotline(linked, client):
    chat = seller(linked, client)
    steps = chat.tap("MO:buoc")
    assert "3 bước" in steps and "1900 066 859" in steps and "{" not in steps and LINK not in steps
    assert chat.sender.buttons[-1] == ["HS:gui", "HS:xem", "MO:hoi", "NHAN_VIEN"]
    papers = chat.tap("HS:xem")
    assert "1. Đăng ký kinh doanh" in papers and "9. Hợp đồng" in papers and "đừng gửi giấy tờ" in papers
    assert chat.sender.buttons[-1] == ["HS:gui", "MO:hoi", "NHAN_VIEN"]
    link = chat.tap("HS:gui")
    assert LINK in link and "1900 066 859" in link and link.endswith("đăng ký kinh doanh chưa ạ?")
    assert "tu_gui_link_ho_so" in [a.action for a in every(linked, AuditLog)]
    chat.tap("DKKD:co")
    chat.type(PHONE)
    done = chat.tap("GIO:sang_mai")
    assert LINK not in done and "sáng mai" in done  # đã gửi rồi thì không gửi lại
    assert "Link nộp hồ sơ: đã gửi lúc" in one(linked, Handoff).summary


def test_typed_question_about_steps_gets_the_buttons_too(linked, client):
    chat = seller(linked, client, said={"các bước": {"ban_khoan": "thu_tuc", "la_cau_hoi": True}})
    text = chat.type("các bước mở shop thế nào em")
    assert "3 bước" in text and "1900 066 859" in text
    assert chat.sender.buttons[-1] == ["DKKD:co", "DKKD:chua", "HS:gui", "HS:xem", "NHAN_VIEN"]
    text = chat.tap("HS:xem")
    assert "9 mục" in text and text.endswith("đăng ký kinh doanh chưa ạ?")


def test_no_link_button_when_it_is_off_or_goods_need_review(shop, client):  # noqa: F811
    chat = seller(shop, client)
    chat.tap("MO:buoc")
    assert chat.sender.buttons[-1] == ["MO:muon", "HS:xem", "MO:hoi", "NHAN_VIEN"]
    assert LINK not in chat.tap("HS:gui")  # nút cũ còn sót lại
    set_page(shop, auto_link=True)
    with shop.state.sessions() as session:
        contact = session.get(Contact, 1)
        contact.facts = dict(contact.facts) | {"can_xem_ky": "co"}
        session.commit()
    assert LINK not in chat.tap("HS:gui")


def test_list_and_link_after_everything_is_known(linked, client):
    chat = seller(linked, client)
    chat.tap("DKKD:co")
    chat.type(PHONE)
    with linked.state.sessions() as session:
        contact = session.get(Contact, 1)
        contact.facts = dict(contact.facts) | {"gio_goi": "sang_mai"}
        session.commit()
    text = chat.tap("HS:gui")
    assert text.count(LINK) == 1 and "sáng mai" in text and "đã gửi lúc" in one(linked, Handoff).summary
