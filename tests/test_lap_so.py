"""SĐT gõ sai, không hỏi lặp nguyên văn, nút Gọi ngay và Gọi hotline, nhắc Zalo. Mọi số ở đây là số giả."""

import json
import re
import threading

import httpx
import pytest
from conftest import post_webhook
from test_giong import count
from test_step2 import env, every, one, set_page  # noqa: F401
from test_step6 import Bot, Chat, shop  # noqa: F401

from app import flow, notify, zalo_listen
from app.ai import AiUnavailable
from app.ingest import process_one
from app.meta.send import send_text
from app.models import Contact, Conversation, Draft, Handoff, Job, Message, utcnow
from app.security import decrypt
from app.textutil import drop_last_question, find_phone, wrong_phone, zalo_phone

PHONE, LONG, OTHER = "0912345678", "09123456789", "0987654321"
SCRIPT = flow.load("playbooks/luong-tu-dong.yaml")


def at_phone(shop, client, said=None):  # noqa: F811
    chat = Chat(shop, client, Bot(said or {}))
    chat.start()
    chat.tap("SP:nong_san")
    chat.tap("MO:muon")
    assert "số điện thoại" in chat.tap("DKKD:co")
    return chat


def facts(shop):  # noqa: F811
    return one(shop, Contact).facts


@pytest.mark.parametrize("text, asked, digits", [
    (LONG, False, 11), ("091234567", False, 9), ("0912 345 678 9", True, 11), ("912345678", True, 9),
    ("+84 91234567", True, 9), (f"zalo chị {LONG}", False, 11),
    (PHONE, True, 0), ("+84 0912345678", True, 0), ("024 1234 5678", True, 0), ("912345678", False, 0),
    ("01-01-2026", True, 0), ("giá 120.000", True, 0), ("mã đơn 012345678901", False, 0), ("alo", True, 0),
])
def test_wrong_phone(text, asked, digits):
    assert wrong_phone(text, asked) == digits


def test_landline_double_prefix_and_zalo():
    assert find_phone("024 1234 5678") == "02412345678" and find_phone("+84 0912345678") == PHONE
    assert zalo_phone(f"gọi {PHONE}, Zalo {OTHER}") == OTHER and zalo_phone(PHONE) == ""


def test_wrong_number_is_explained_once_then_staff(shop, client):  # noqa: F811
    chat = at_phone(shop, client)
    text = chat.type(LONG)
    assert "đang có 11 chữ số" in text and "gửi lại" in text and count(text) == 1
    assert chat.type(LONG) == SCRIPT["so_sai"]["chuyen"]
    assert facts(shop)["flow_off"] == "so_sai" and "chưa đúng" in one(shop, Conversation).note
    assert LONG not in one(shop, Conversation).note
    assert "nhận được số" in chat.type(PHONE) and one(shop, Handoff)  # gửi đúng sau đó vẫn thành phiếu


def test_corrected_number_goes_on(shop, client):  # noqa: F811
    chat = at_phone(shop, client)
    chat.type(LONG)
    assert "lúc nào" in chat.type(PHONE) and one(shop, Contact).consent_at and one(shop, Handoff)


def test_wrong_number_before_being_asked(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    assert "9 chữ số" in chat.type("091234567")
    assert "đăng ký kinh doanh" in chat.type(PHONE)


def test_wrong_number_after_handing_over(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    assert "số điện thoại" in chat.tap("NHAN_VIEN")
    assert "11 chữ số" in chat.type(LONG)
    sent = len(chat.sender.sent)
    chat.type(LONG)
    assert len(chat.sender.sent) == sent and one(shop, Conversation).needs_human
    assert "nhận được số" in chat.type(PHONE)


@pytest.mark.parametrize("taps", [[], ["SP:nong_san"], ["SP:nong_san", "MO:muon"],
                                  ["SP:nong_san", "MO:muon", "DKKD:co"],
                                  ["SP:nong_san", "MO:muon", "DKKD:co", "+84912345678"]])
def test_no_question_is_repeated_word_for_word(shop, client, taps):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    for payload in taps:
        chat.tap(payload)
    chat.type("ừ")
    chat.type("ok")
    asked = [text.replace(" ạ", "") for text in chat.sender.sent[-3:]]
    assert len(set(asked)) == 3 and asked[1] not in asked[0]
    assert "nhân viên" in chat.type("thế à") and facts(shop)["flow_off"] == "keo_2_lan"


def ready(shop, client, said=None):  # noqa: F811
    chat = at_phone(shop, client, said)
    text = chat.type(PHONE)
    assert "nhắn Zalo" in text and text.endswith(SCRIPT["hoi"]["gio"]["cau"]) and count(text) == 1
    assert chat.sender.buttons[-1][:3] == ["GIO:ngay", "HOTLINE", "GIO:sang_mai"]
    return chat


@pytest.mark.parametrize("closed", [False, True])
def test_call_now(shop, client, closed):  # noqa: F811
    chat = ready(shop, client)
    if closed:
        shop.state.settings.review_hour_start = shop.state.settings.review_hour_end = 9
    with shop.state.sessions() as session:  # phiếu đã báo Zalo lúc có số
        for job in session.query(Job).filter_by(kind="bao_merchant"):
            job.status = "done"
        session.query(Handoff).one().notified_at = one(shop, Contact).created_at
        session.commit()
    text = chat.tap("GIO:ngay")
    assert ("sớm nhất" in text) != closed and ("từ 9h sáng" in text and "1900" in text) == closed
    assert "GỌI NGAY" in one(shop, Handoff).summary and one(shop, Contact).stage == "da_chuyen_merchant"
    jobs = [j for j in every(shop, Job) if j.kind == "bao_merchant" and j.status == "pending"]
    assert len(jobs) == 1


def test_typed_call_now(shop, client):  # noqa: F811
    chat = ready(shop, client, {"gọi chị": {"gio_goi": "gọi ngay bây giờ"}})
    assert "sớm nhất" in chat.type("gọi chị ngay đi em") and facts(shop)["gio_goi"] == "ngay"
    assert not flow.CALL_NOW.search("ngày mai") and not flow.CALL_NOW.search("ngay mai")


def test_urgent_notice(shop, client, monkeypatch):  # noqa: F811
    ready(shop, client).tap("GIO:ngay")
    told = []
    monkeypatch.setattr(notify, "notify", lambda *a, **k: (told.append(k["urgent"]), (True, "ok"))[1])
    notify.run_job(shop.state.sessions, shop.state.settings, every(shop, Job)[-1].id, one(shop, Handoff).id)
    assert told[0].startswith("GẤP, khách muốn được gọi ngay")


def test_hotline_keeps_the_question_open(shop, client):  # noqa: F811
    chat = ready(shop, client)
    assert "1900 066 859" in chat.tap("HOTLINE")
    buttons = chat.sender.buttons[-1]
    assert buttons[:2] == ["CALL:+841900066859", "GIO:ngay"] and "HOTLINE" not in buttons
    assert "chiều mai" in chat.tap("GIO:chieu_mai")


def test_call_button_body_and_fallback():
    seen = []

    def meta(request):
        seen.append(json.loads(request.content)["message"])
        bad = "attachment" in seen[-1] and len(seen) > 1
        return httpx.Response(400 if bad else 200, json={"error": {"code": 100}} if bad else {"message_id": "m"})

    client = httpx.Client(transport=httpx.MockTransport(meta))
    buttons = [["Gọi hotline", "CALL:+841900066859"], ["Sáng mai", "GIO:sang_mai"]]
    for _ in range(2):
        assert send_text("v1", "t", "p", "Gọi 1900", client, buttons) == "m"
    assert seen[0]["attachment"]["payload"]["buttons"] == [
        {"type": "phone_number", "title": "Gọi hotline", "payload": "+841900066859"}]
    assert [r["payload"] for r in seen[0]["quick_replies"]] == ["GIO:sang_mai"]
    assert seen[2]["text"] == "Gọi 1900" and len(seen[2]["quick_replies"]) == 1


def test_echo_of_the_call_button_is_not_staff(shop, client):  # noqa: F811
    chat = ready(shop, client)

    def sender(version, token, psid, text, quick_replies=None):
        post_webhook(client, {"object": "page", "entry": [{"id": "111000", "messaging": [{
            "sender": {"id": "111000"}, "recipient": {"id": psid}, "timestamp": 1,
            "message": {"mid": "m_call", "is_echo": True, "attachments": [{"type": "template", "payload": {}}]}}]}]})
        process_one(shop.state.sessions, 0, shop.state.settings.encryption_key)
        return "m_call"

    chat.sender = type("S", (), {"sent": [], "__call__": staticmethod(sender)})()
    chat.tap("HOTLINE")
    assert "flow_off" not in facts(shop)
    assert [m.text for m in every(shop, Message) if m.mid == "m_call"][0].startswith("Dạ mình gọi hotline")
    assert every(shop, Draft)[-1].status == "da_gui"


@pytest.mark.parametrize("said", [OTHER, f"zalo chị là {OTHER}"])
def test_other_zalo_number_is_kept_apart(shop, client, said):  # noqa: F811
    chat = ready(shop, client)
    text = chat.type(said)
    assert "ghi nhận số Zalo" in text and "GIO:ngay" in chat.sender.buttons[-1]
    key, contact = shop.state.settings.encryption_key, one(shop, Contact)
    assert decrypt(key, contact.phone_enc) == PHONE and decrypt(key, contact.facts["zalo_enc"]) == OTHER
    assert "ghi nhận số Zalo" not in chat.type("ừ")


def handed(shop, client, said=None):  # noqa: F811
    chat = ready(shop, client, said)
    chat.tap("GIO:sang_mai")
    assert one(shop, Contact).stage == "da_chuyen_merchant"
    return chat


FEE = {"phí": {"la_cau_hoi": True, "ban_khoan": "phi"}, "hợp đồng": {"la_cau_hoi": True, "ban_khoan": "chi_tiet"}}
WORDS = flow.load("app/loi-thoai-3-nhip.yaml")


def test_after_handoff_approved_answers_still_go_out(shop, client):  # noqa: F811
    chat = handed(shop, client, FEE)
    assert chat.type("về phí mở shop thì sao") == WORDS["ban_khoan"]["phi"]
    assert not one(shop, Conversation).needs_human
    assert "9 mục" in chat.tap("HS:xem")


def test_after_handoff_other_questions_wait_for_staff(shop, client):  # noqa: F811
    chat = handed(shop, client, FEE)
    assert chat.type("hợp đồng có ràng buộc gì") == WORDS["cho_nhan_vien"]
    assert one(shop, Conversation).needs_human
    assert [d.status for d in every(shop, Draft) if d.kind == "ai"] == ["cho_duyet"]
    chat.type("về phí mở shop thì sao")
    assert one(shop, Conversation).needs_human  # câu hợp đồng vẫn chờ người


def test_after_handoff_small_talk_is_not_answered(shop, client):  # noqa: F811
    chat = handed(shop, client)
    sent = len(chat.sender.sent)
    chat.type("cảm ơn em")
    chat.type("thôi không cần đâu")
    chat.tap("NHAN_VIEN")
    assert len(chat.sender.sent) == sent and one(shop, Conversation).needs_human


@pytest.mark.parametrize("how", ["page", "web"])
def test_after_handoff_agent_is_silent_once_staff_wrote(shop, client, how):  # noqa: F811
    chat = handed(shop, client, FEE)
    if how == "page":
        chat.event(sender={"id": "111000"}, recipient={"id": "9000001234"},
                   message={"mid": "staff", "is_echo": True, "text": "Chào chị, em Lan đây"})
    else:
        with shop.state.sessions() as session:
            session.add(Message(conversation_id=1, mid="staff", direction="out", text="Chào chị", sent_by="page",
                                created_at=utcnow()))
            session.commit()
    sent = len(chat.sender.sent)
    chat.type("về phí mở shop thì sao")
    assert len(chat.sender.sent) == sent and one(shop, Conversation).needs_human


@pytest.mark.parametrize("extra", [{"gap_nhan_vien": True}, {"category": "nguoi_mua"}, {"category": "spam"}])
def test_after_handoff_a_question_is_never_met_with_silence(shop, client, extra):  # noqa: F811
    chat = handed(shop, client, {"phí": {"la_cau_hoi": True, "ban_khoan": "phi"} | extra})
    assert chat.type("phí mở gian hàng bao nhiêu?") == WORDS["cho_nhan_vien"]
    assert one(shop, Conversation).needs_human


def test_after_handoff_claude_down_still_promises(shop, client, monkeypatch):  # noqa: F811
    chat = handed(shop, client)

    def broken(*args):
        raise AiUnavailable("hỏng")

    monkeypatch.setattr(chat.bot, "classify", broken)
    assert chat.type("phí mở gian hàng bao nhiêu?") == WORDS["cho_nhan_vien"]


def test_after_handoff_draft_has_no_leading_question(shop, client):  # noqa: F811
    chat = handed(shop, client, {"kho": {"la_cau_hoi": True}})
    chat.bot.r = {"text": "Kho ở Hà Nội. Mình đang bán sản phẩm gì ạ?"}
    chat.type("kho ở đâu")
    assert [d.text for d in every(shop, Draft) if d.kind == "ai"] == ["Kho ở Hà Nội."]


def test_drop_last_question():
    assert drop_last_question("Có ạ.\n\nMình bán gì? Ở đâu ạ?") == "Có ạ."
    assert drop_last_question("Mình bán gì ạ?") == "Mình bán gì ạ?" and drop_last_question("Có ạ.") == "Có ạ."


@pytest.mark.parametrize("on", [True, False])
def test_zalo_listening_can_be_turned_off(app, monkeypatch, on):
    app.state.settings.zalo_listen = on
    heard = threading.Event()
    monkeypatch.setattr(zalo_listen, "step", lambda state: heard.set() or True)
    stop = zalo_listen.start(app.state)
    assert heard.wait(1 if on else 0.2) == on
    stop.set()


@pytest.mark.parametrize("said", ["Thủ tục mở shop như nào?", "thu tuc mo shop nhu nao", "cần giấy tờ gì để mở shop"])
@pytest.mark.parametrize("greeted", [False, True])
def test_steps_are_answered_at_once_for_a_newcomer(shop, client, said, greeted):  # noqa: F811
    chat = Chat(shop, client, Bot({said: {"la_cau_hoi": True, "ban_khoan": "thu_tuc", "dong_y_mo_shop": True}}))
    if greeted:
        chat.start()
    text = chat.type(said)
    steps = text.index("4 bước")
    assert steps < text.index("đăng ký kinh doanh") and "sản phẩm gì" not in text and "số điện thoại" not in text
    assert ("trợ lý tự động" in text[:steps]) != greeted and "HS:xem" in chat.sender.buttons[-1]
    assert count(text) == 1 and not one(shop, Conversation).needs_human
    assert len(re.findall(r"\bdạ\b", text.lower())) == int(greeted) and "em hỗ trợ mình luôn" not in text.lower()


OFFER = "Hi1 hỗ trợ dựng gian hàng miễn phí cho tất cả nhà bán, không giới hạn số sản phẩm."


@pytest.mark.parametrize("after", [False, True])
def test_offer_question_gets_the_approved_line(shop, client, after):  # noqa: F811
    said = {"ưu đãi": {"la_cau_hoi": True, "ban_khoan": "uu_dai"}}
    chat = handed(shop, client, said) if after else Chat(shop, client, Bot(said))
    text = chat.type("bên em có ưu đãi gì cho nhà bán mới không")
    assert OFFER in text and not one(shop, Conversation).needs_human
    assert (text == f"Dạ {OFFER}") if after else text.endswith("sản phẩm gì ạ?")


@pytest.mark.parametrize("said, extra", [
    ("ưu đãi đến bao giờ", {}), ("có voucher ưu đãi không", {}), ("ưu đãi giảm 10%", {}), ("ưu đãi bao nhiêu", {}),
    ("ưu đãi hoa hồng sao em", {}), ("ưu đãi hợp đồng", {"y_thu_hai": "thu_tuc"})])
def test_offer_details_wait_for_staff(shop, client, said, extra):  # noqa: F811
    chat = Chat(shop, client, Bot({"ưu đãi": {"la_cau_hoi": True, "ban_khoan": "uu_dai"} | extra}))
    chat.start()
    assert chat.type(said) == WORDS["cho_nhan_vien"] and one(shop, Conversation).needs_human


def test_buyer_asking_for_a_sale_is_not_told_the_seller_offer(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"khuyến mãi": {"category": "nguoi_mua", "ban_khoan": "uu_dai"}}))
    chat.start()
    chat.type("mua mận có khuyến mãi không")
    assert not any(OFFER in text for text in chat.sender.sent)


@pytest.mark.parametrize("after", [False, True])
def test_two_approved_questions_are_both_answered(shop, client, after):  # noqa: F811
    both = {"la_cau_hoi": True, "ban_khoan": "uu_dai", "y_thu_hai": "thu_tuc"}
    chat = handed(shop, client, {"thủ tục": both}) if after else Chat(shop, client, Bot({"thủ tục": both}))
    text = chat.type("có ưu đãi gì không, thủ tục như nào")
    assert text.index(OFFER) < text.index("4 bước") and "HS:xem" in chat.sender.buttons[-1]
    assert set(facts(shop)["da_giai_dap"]) == {"uu_dai", "thu_tuc"} and not one(shop, Conversation).needs_human


def test_fee_and_steps_together(shop, client):  # noqa: F811
    both = {"la_cau_hoi": True, "ban_khoan": "thu_tuc", "y_thu_hai": "phi"}
    chat = Chat(shop, client, Bot({"thủ tục": both}))
    text = chat.type("thủ tục sao em, có mất phí không")
    assert text.index("4 bước") < text.index("hoàn toàn miễn phí. Khi có đơn")


def test_new_customer_is_introduced_once(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"hợp đồng": {"la_cau_hoi": True, "ban_khoan": "chi_tiet"}}))
    assert "trợ lý tự động" in chat.type("hợp đồng ràng buộc gì")
    assert [d.text for d in every(shop, Draft) if d.kind == "ai"] == ["Mình đang bán sản phẩm gì ạ?"]


def test_unsure_buyer_still_gets_a_promise_and_a_draft(shop, client):  # noqa: F811
    said = {"hợp đồng": {"category": "nguoi_mua", "confidence": 0.6, "la_cau_hoi": True, "ban_khoan": "chi_tiet",
                         "needs_human": True}}
    chat = Chat(shop, client, Bot(said))
    text = chat.type("hợp đồng ràng buộc gì")
    assert "trợ lý tự động" in text and "nhờ nhân viên Hi1 trả lời" in text
    assert [d.status for d in every(shop, Draft) if d.kind == "ai"] == ["cho_duyet"]
    contact = one(shop, Contact)
    assert contact.category != "nguoi_mua" and not (contact.facts or {}).get("flow_off")
    assert one(shop, Conversation).needs_human


@pytest.mark.parametrize("said, extra", [
    ("Voucher bao nhiêu?", {"confidence": 0.85, "ban_khoan": "chi_tiet"}),
    ("Shop đang có khuyến mãi mua hàng không?", {"confidence": 0.6}),
    ("Shop đang có khuyến mãi mua hàng không?", {"confidence": 0.95, "ban_khoan": "uu_dai"})])
@pytest.mark.parametrize("after", [False, True])
def test_buyer_question_is_never_met_with_silence(shop, client, said, extra, after):  # noqa: F811
    table = {said: {"category": "nguoi_mua", "la_cau_hoi": True} | extra}
    chat = handed(shop, client, table) if after else Chat(shop, client, Bot(table))
    sent = len(chat.sender.sent)
    text = chat.type(said)
    assert len(chat.sender.sent) == sent + 1 and "nhân viên Hi1" in text.replace("Nhân", "nhân") and OFFER not in text
    assert one(shop, Conversation).needs_human


def test_clear_buyer_without_a_question_only_goes_to_staff(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"2 túi": {"category": "nguoi_mua"}}))
    chat.type("lấy chị 2 túi")
    assert chat.sender.sent == [] and one(shop, Contact).facts["flow_off"] == "nguoi_mua"
    assert "CSKH" in one(shop, Conversation).note


def test_offer_below_the_threshold_is_only_promised(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot({"ưu đãi": {"la_cau_hoi": True, "ban_khoan": "uu_dai", "confidence": 0.8}}))
    text = chat.type("Có ưu đãi gì cho nhà bán mới mở không?")
    assert OFFER not in text and "nhờ nhân viên Hi1 trả lời" in text
