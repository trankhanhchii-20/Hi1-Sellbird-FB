"""Có SĐT là báo Merchant ngay; mỗi nhà bán chỉ một phiếu, báo một lần."""

import re
from datetime import timedelta

import pytest
from sqlalchemy import select
from test_step2 import Sender, env, every, one, say, set_page  # noqa: F401
from test_step6 import Bot, Chat, shop  # noqa: F401
from test_web import login

from app import notify, reminders
from app.models import Consent, Contact, Conversation, Draft, Handoff, Job, User, utcnow

PHONE = "0912345678"


@pytest.fixture
def told(monkeypatch):
    """Những phiếu Merchant đã được báo."""
    seen = []
    monkeypatch.setattr(notify, "notify",
                        lambda settings, handoff_id, **_: seen.append(handoff_id) or (True, "Đã báo."))
    return seen


def to_phone(shop, client, bot=None):  # noqa: F811
    chat = Chat(shop, client, bot)
    chat.start()
    for payload in ("SP:dac_san", "ANH:bo_qua", "DKKD:co"):
        chat.tap(payload)
    assert "số điện thoại" in chat.sender.sent[-1]
    return chat


def accept(shop, client):  # noqa: F811
    with shop.state.sessions() as session:  # Chăm nhà bán đã giao phiếu cho người này
        session.get(Handoff, 1).assignee_id = session.scalar(select(User.id).where(User.email == "mc@example.com"))
        session.commit()
    login(client, "mc@example.com")
    token = client.get("/ban-giao/1").text.split('name="csrf" value="')[1].split('"')[0]
    client.post("/ban-giao/1/nhan", data={"csrf": token})


def test_phone_then_silence_reaches_merchant_once(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    assert "lúc nào" in chat.type(PHONE)  # agent vẫn hỏi tiếp
    ticket = one(shop, Handoff)
    assert told == [ticket.id] and "chưa chọn giờ" in ticket.summary and "Đặc sản" in ticket.summary
    assert PHONE not in ticket.summary and one(shop, Contact).stage != "da_chuyen_merchant"
    assert one(shop, Consent).text_shown.startswith("Mình cho em số điện thoại")
    # Im lặng: vẫn nhắc một lần, nhưng không giao thêm việc gọi cho người khác.
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), chat.sender)
    assert "chỉ còn thiếu giờ gọi" in chat.sender.sent[-1]
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=25), chat.sender)
    assert one(shop, Contact).call_task_at is None and told == [ticket.id]


def test_completing_updates_the_same_ticket(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    chat.type(PHONE)
    chat.tap("GIO:chieu_mai")
    assert len(every(shop, Handoff)) == 1 and told == [1]
    assert one(shop, Handoff).summary.startswith("Hẹn gọi: chiều mai (chọn ngày")
    assert one(shop, Contact).stage == "da_chuyen_merchant"


def test_phone_volunteered_first_has_no_consent_yet(shop, client, told):  # noqa: F811
    chat = Chat(shop, client, Bot({"chè": {"san_pham": "chè"}}))
    chat.type(f"chị bán chè, sđt {PHONE}")
    assert told == [1] and "xin phép khi liên hệ" in one(shop, Handoff).summary
    assert every(shop, Consent) == [] and one(shop, Contact).consent_at is None
    chat.tap("DKKD:co")
    assert "Đăng ký kinh doanh: Có rồi" in one(shop, Handoff).summary and told == [1]


def test_wants_staff_and_leaves_phone(shop, client, told):  # noqa: F811
    chat = Chat(shop, client, Bot({"gặp": {"gap_nhan_vien": True}}))
    chat.type(f"cho chị gặp nhân viên, số chị {PHONE}")
    assert told == [1]


def test_phone_given_while_staff_is_talking(shop, client, told):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    say(shop, client, "Chị cho em xin số ạ", mid="echo", is_echo=True)
    chat.type(f"số chị {PHONE}")
    assert told == [1] and one(shop, Contact).facts["flow_off"] == "nhan_vien"


@pytest.mark.parametrize("said", [{"category": "nguoi_mua"}, {"category": "spam"}, {"khong_muon": True}])
def test_no_ticket_for_buyers_spam_or_annoyed(shop, client, told, said):  # noqa: F811
    Chat(shop, client, Bot({"alo": said})).type(f"alo {PHONE}")
    assert told == [] and every(shop, Handoff) == []


@pytest.mark.parametrize("change", [{"auto_flow": False}, {"auto_send_paused": True}])
def test_only_pages_running_the_flow_do_this(shop, client, told, change):  # noqa: F811
    set_page(shop, **change)
    Chat(shop, client).type(f"chị bán chè {PHONE}")
    assert told == [] and every(shop, Handoff) == []


def test_no_call_choice_is_written_on_the_ticket(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    chat.type(PHONE)
    chat.tap("GIO:khong_goi")
    assert one(shop, Handoff).summary.startswith("KHÔNG GỌI ĐIỆN") and told == [1]
    assert one(shop, Contact).consent_at is None


def test_stop_after_phone_hides_it_from_merchant(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    chat.type(PHONE)
    login(client, "mc@example.com")
    assert PHONE in client.get("/ban-giao/1").text
    chat.type("Dừng")
    page = client.get("/ban-giao/1").text
    assert PHONE not in page and "Không gọi" in page
    accept(shop, client)
    assert one(shop, Contact).stage == "tu_choi_lien_he"


def test_agent_stops_asking_once_merchant_accepts(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    chat.type(PHONE)
    accept(shop, client)
    assert one(shop, Contact).stage == "da_chuyen_merchant"
    assert one(shop, Conversation).handled_by == "merchant"
    count = len(chat.sender.sent)
    chat.tap("GIO:sang_mai")
    assert len(chat.sender.sent) == count and len(every(shop, Handoff)) == 1 and told == [1]


def test_failed_notice_is_announced_again_when_complete(shop, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(notify, "notify", lambda *a, **k: (False, "email không gửi được."))
    monkeypatch.setattr(notify, "MAX_ATTEMPTS", 1)
    chat = to_phone(shop, client)
    chat.type(PHONE)
    chat.tap("GIO:sang_mai")
    assert len([j for j in every(shop, Job) if j.kind == "bao_merchant"]) == 2 and len(every(shop, Handoff)) == 1


def staff_wanted(shop, client, bot=None):  # noqa: F811
    chat = Chat(shop, client, bot)
    chat.start()
    chat.tap("NHAN_VIEN")
    return chat


def test_staff_button_asks_for_the_phone_once(shop, client, told):  # noqa: F811
    chat = staff_wanted(shop, client)
    sent = chat.sender.sent[-1]
    assert "chuyển nhân viên" in sent and "Zalo" in sent and len(re.findall(r"\bạ\b", sent)) == 1
    assert chat.sender.buttons[-1] == [] and told == []
    assert one(shop, Conversation).needs_human and "Chưa có số" in one(shop, Conversation).note
    count = len(chat.sender.sent)
    assert "nhận được số" in chat.type(PHONE) and len(chat.sender.sent) == count + 1
    assert told == [one(shop, Handoff).id] and "Zalo" in one(shop, Consent).text_shown
    assert one(shop, Conversation).needs_human
    chat.type("cảm ơn em")
    assert len(chat.sender.sent) == count + 1 and told == [1]


def test_phone_in_a_sentence_is_confirmed(shop, client, told):  # noqa: F811
    chat = staff_wanted(shop, client)
    assert "nhận được số" in chat.type(f"zalo chị là {PHONE} nhé") and told == [1]


def test_shared_phone_button_is_confirmed(shop, client, told):  # noqa: F811
    chat = staff_wanted(shop, client)
    assert "nhận được số" in chat.tap("+84912345678", title="+84912345678") and told == [1]


def test_phone_with_a_question_waits_for_staff(shop, client, told):  # noqa: F811
    chat = staff_wanted(shop, client, Bot({"hoa hồng": {"la_cau_hoi": True, "needs_human": True}}))
    chat.type(f"{PHONE}, hoa hồng bao nhiêu")
    assert told == [1] and "nhận được số" not in chat.sender.sent[-1] and one(shop, Conversation).needs_human


def test_known_phone_is_not_asked_again(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    chat.type(PHONE)
    assert "số điện thoại" not in chat.tap("NHAN_VIEN") and "chuyển nhân viên" in chat.sender.sent[-1]


def test_phone_just_asked_is_not_asked_twice(shop, client, told):  # noqa: F811
    chat = to_phone(shop, client)
    assert "số điện thoại" not in chat.tap("NHAN_VIEN") and "chuyển nhân viên" in chat.sender.sent[-1]


def test_no_auto_thanks_when_staff_already_talks(shop, client, told):  # noqa: F811
    chat = staff_wanted(shop, client)
    say(shop, client, "Chào chị, em là Lan bên Hi1", mid="echo", is_echo=True)
    count = len(chat.sender.sent)
    chat.type(PHONE)
    assert told == [1] and len(chat.sender.sent) == count


def test_no_business_registration_also_asks_for_the_phone(shop, client, told):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.tap("SP:dac_san")
    assert "điều kiện đăng ký" in chat.tap("DKKD:chua") and "Zalo" in chat.sender.sent[-1]


def ask_form(client, cid=1):
    login(client, "ad@example.com")
    page = client.get(f"/lien-he/{cid}/ban-giao").text
    return page, page.split('name="csrf" value="')[1].split('"')[0]


def test_manual_ticket_warns_and_asks_for_the_phone_first(shop, client, told):  # noqa: F811
    chat = Chat(shop, client)
    chat.sender = sender = shop.state.sender
    chat.start()
    page, token = ask_form(client)
    assert "Chưa có số điện thoại" in page and "Vẫn lập phiếu, chưa có số" in page and "Xin số trước" in page
    assert client.post("/lien-he/1/xin-so", data={"csrf": "sai"}).status_code == 403
    done = client.post("/lien-he/1/xin-so", data={"csrf": token}).text
    assert len(sender.sent) == 2 and "Zalo" in sender.sent[1] and sender.buttons[-1] == []
    assert "app tự lập phiếu" in done and "đang chờ khách" in done and "Xin số trước" not in done
    assert "đang chờ khách" in client.post("/lien-he/1/xin-so", data={"csrf": token}).text
    assert len(sender.sent) == 2  # bấm lại không gửi tin thứ hai
    chat.type(PHONE)
    assert told == [1] and "Zalo" in one(shop, Consent).text_shown
    page, _ = ask_form(client)
    assert "Chưa có số điện thoại" not in page and "Lập phiếu và báo Zalo" in page


def test_phone_is_not_asked_when_it_should_not_be(shop, client, told):  # noqa: F811
    chat = Chat(shop, client, Bot({"phiền": {"khong_muon": True}}))
    chat.start()
    chat.type("phiền quá")
    page, token = ask_form(client)
    assert "không muốn" in page and "Xin số trước" not in page
    client.post("/lien-he/1/xin-so", data={"csrf": token})
    assert shop.state.sender.sent == []


def test_phone_cannot_be_asked_after_24_hours(shop, client, told):  # noqa: F811
    Chat(shop, client).start()
    with shop.state.sessions() as session:
        session.get(Conversation, 1).window_expires_at = utcnow() - timedelta(minutes=1)
        session.commit()
    page, token = ask_form(client)
    assert "24 giờ" in page and "24 giờ" in client.post("/lien-he/1/xin-so", data={"csrf": token}).text
    assert shop.state.sender.sent == [] and [d for d in every(shop, Draft) if d.status == "cho_duyet"] == []
