from types import SimpleNamespace

from sqlalchemy import select
from test_step2 import FakeBrain, env, every, one, say, set_page, work  # noqa: F401, F811
from test_web import login

from app import notify, stages
from app.models import Contact, Conversation, Handoff, Job, StageEvent, User
from app.security import decrypt
from app.textutil import find_phone


def csrf(client, url):
    return client.get(url).text.split('name="csrf" value="')[1].split('"')[0]


def test_agent_moves_no_further_than_qualified_and_only_proposes(env, client):
    say(env, client, "chị bán chè", mid="a")
    work(env, FakeBrain({"san_pham": "chè", "hop_nganh": "co"}))
    assert one(env, Contact).stage == "dang_tu_van"
    say(env, client, "chị tự quyết, chị muốn mở shop", mid="b")
    work(env, FakeBrain({"nguoi_quyet_dinh": "chị chủ", "dong_y_mo_shop": True}))
    contact = one(env, Contact)
    assert (contact.stage, contact.proposed_stage) == ("du_dieu_kien", "muon_mo_shop")
    assert [e.to_stage for e in every(env, StageEvent)] == ["moi", "dang_tu_van", "du_dieu_kien"]
    assert contact.facts["san_pham"] == "chè"


def test_manual_move_rules(env, client):
    say(env, client, "chào em")
    login(client)
    token, cid = csrf(client, "/pipeline"), one(env, Contact).id
    url = f"/lien-he/{cid}/giai-doan"
    assert "Hãy chọn lý do" in client.post(url, data={"to": "khong_quan_tam", "csrf": token}).text
    client.post(url, data={"to": "muon_mo_shop", "csrf": token})
    assert one(env, Contact).stage == "muon_mo_shop"
    client.post(url, data={"to": "khong_quan_tam", "reason": "lo_phi", "csrf": token})
    assert one(env, StageEvent).lost_reason == "lo_phi"
    assert client.post(url, data={"to": "moi", "csrf": "sai"}).status_code == 403
    with env.state.sessions() as session:
        assert not stages.agent_advance(session, session.get(Contact, cid), "du_dieu_kien")


def test_find_phone():
    assert find_phone("gọi +84 912 345 678 nhé") == "0912345678" and find_phone("giá 120000") == ""


def test_worker_keeps_phone(env, client):
    from conftest import post_webhook

    from app.ingest import process_one

    post_webhook(client, {"object": "page", "entry": [{"id": "111000", "messaging": [{
        "sender": {"id": "55"}, "recipient": {"id": "111000"}, "timestamp": 1797962000000,
        "message": {"mid": "p1", "text": "sđt chị 0912345678"}}]}]})
    key = env.state.settings.encryption_key
    while process_one(env.state.sessions, 0, key):
        pass
    contact = one(env, Contact)
    assert "0912" not in contact.phone_enc and decrypt(key, contact.phone_enc) == "0912345678"


def test_handoff_ticket_stops_auto_messages_and_merchant_accepts(env, client):
    say(env, client, "chị muốn mở shop, sđt 0912345678", mid="a")
    work(env, FakeBrain({"san_pham": "vải sấy", "tinh": "Bắc Giang"}))
    login(client)
    cid = one(env, Contact).id
    token = csrf(client, f"/lien-he/{cid}/ban-giao")
    form = {"summary": "Muốn mở shop vải sấy", "items": ["2", "5"], "csrf": token, "segment": "ho_kinh_doanh"}
    ticket_page = client.post(f"/lien-he/{cid}/ban-giao", data=form)
    assert "Checklist 9 mục" in ticket_page.text
    ticket = one(env, Handoff)
    assert ticket.checklist["2"] and not ticket.checklist["1"] and len(ticket.checklist) == 9
    assert one(env, Contact).stage == "da_chuyen_merchant"
    assert one(env, Conversation).handled_by == "merchant"
    assert "Đã có phiếu" in client.post(f"/lien-he/{cid}/ban-giao", data=form).text

    env.state.settings.public_url = "https://x.test"
    work(env, FakeBrain())  # xử lý việc báo Merchant: chưa cấu hình kênh nào
    job = [j for j in every(env, Job) if j.kind == "bao_merchant"][0]
    assert job.status == "pending" and "Zalo chưa cấu hình" in one(env, Handoff).notify_result

    set_page(env, autonomy_level="tu_gui_mac_dinh")
    say(env, client, "alo em", mid="b")
    brain = FakeBrain()
    work(env, brain)
    assert brain.seen == [] and env.state.sender.sent == []

    assert client.post(f"/ban-giao/{ticket.id}/nhan", data={"csrf": token}).status_code == 403
    with env.state.sessions() as session:
        chosen = session.scalar(select(User.id).where(User.email == "mc@example.com"))
    client.post(f"/ban-giao/{ticket.id}/chuyen", data={"csrf": token, "assignee": chosen})
    login(client, "mc@example.com")
    assert client.get("/", follow_redirects=False).headers["location"] == "/ban-giao"
    client.post(f"/ban-giao/{ticket.id}/nhan", data={"csrf": csrf(client, f"/ban-giao/{ticket.id}")})
    with env.state.sessions() as session:
        merchant = session.scalar(select(User.id).where(User.email == "mc@example.com"))
    assert one(env, Handoff).accepted_by == merchant


def settings(**extra):
    base = {"public_url": "https://x.test/", "zalo_bot_token": "bot-token", "zalo_chat_ids": "a, b",
            "smtp_host": "", "merchant_emails": "", "smtp_from": "", "smtp_user": ""}
    return SimpleNamespace(**base | extra)


def test_notify_message_has_no_personal_data_and_falls_back_to_email():
    calls = []

    def post(url, json, timeout):
        calls.append((url, json))
        return SimpleNamespace(status_code=200, json=lambda: {"ok": json["chat_id"] == "a"})

    mails = []
    ok, result = notify.notify(settings(), 7, zalo=lambda *a: notify.send_zalo(*a, post=post),
                               email=lambda s, subject, body: mails.append(body) or True)
    assert ok and "1/2" in result and "email" in result
    assert calls[0][0].endswith("/botbot-token/sendMessage")
    assert "https://x.test/ban-giao/7" in mails[0]
    ok, _ = notify.notify(settings(zalo_bot_token=""), 7)
    assert not ok
