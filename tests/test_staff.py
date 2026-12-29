"""Mục Nhân viên: thêm Merchant, chọn người phụ trách từng Page, báo đúng Zalo của họ."""

import threading
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app import flow, handoff, notify, zalo_listen
from app.models import Contact, Conversation, Handoff, Job, Page, User, utcnow
from app.security import encrypt, hash_password
from tests.conftest import PASSWORD
from tests.test_step3 import csrf, settings


def enter(app, client):
    with app.state.sessions() as session:
        session.add(User(email="ad@example.com", password_hash=hash_password(PASSWORD), role="admin"))
        session.commit()
    client.post("/dang-nhap", data={"email": "ad@example.com", "password": PASSWORD,
                                    "csrf": csrf(client, "/dang-nhap")})
    return csrf(client, "/nhan-vien")


def sign_in(client, email):
    client.cookies.clear()
    client.post("/dang-nhap", data={"email": email, "password": PASSWORD, "csrf": csrf(client, "/dang-nhap")})


def person(app, email):
    with app.state.sessions() as session:
        return session.scalar(select(User).where(User.email == email))


def test_only_admin_manages_staff(app, client):
    client.post("/dang-nhap", data={"email": "sd@example.com", "password": PASSWORD,
                                    "csrf": csrf(client, "/dang-nhap")})
    token = csrf(client, "/thiet-lap")
    assert client.get("/nhan-vien").status_code == 403
    for url in ("/nhan-vien", "/nhan-vien/1", "/nhan-vien/phu-trach"):
        assert client.post(url, data={"csrf": token, "page_id": 1}).status_code == 403


def test_add_merchant_and_choose_owner_for_page(app, client):
    token = enter(app, client)
    form = {"csrf": token, "email": " Lan@Example.com ", "name": "Lan", "role": "merchant", "zalo": "z-lan",
            "password": PASSWORD}
    assert "ít nhất 12" in client.post("/nhan-vien", data=form | {"password": "ngan"}).text
    assert client.post("/nhan-vien", data=form | {"role": "admin"}).status_code == 400
    assert client.post("/nhan-vien", data=form | {"csrf": "sai"}).status_code == 403
    assert "Đã thêm nhân viên" in client.post("/nhan-vien", data=form).text
    assert "đã có tài khoản" in client.post("/nhan-vien", data=form).text
    lan = person(app, "lan@example.com")
    assert lan.role == "merchant" and lan.zalo_chat_id == "z-lan"

    seller = person(app, "sd@example.com")
    assign = {"csrf": token, "page_id": 1}
    assert client.post("/nhan-vien/phu-trach", data=assign | {"merchants": [seller.id]}).status_code == 400
    assert client.post("/nhan-vien/phu-trach", data=assign | {"notify": "x"}).status_code == 400
    default = person(app, "mc@example.com")
    client.post("/nhan-vien/phu-trach", data=assign | {"merchants": [lan.id, default.id]})
    with app.state.sessions() as session:
        contact = Contact(page_id=1, psid="p1")
        session.add(contact)
        session.flush()
        session.add(Conversation(contact_id=contact.id))
        session.commit()
        page = session.get(Page, 1)
        assert page.merchant_ids == sorted([lan.id, default.id]) and not page.notify_team
    assert "Lan" in client.get("/thiet-lap").text
    form = client.get("/lien-he/1/ban-giao").text
    assert "Phụ trách Page này" in form and "selected" not in form.split('name="assignee"')[1].split("</select>")[0]

    client.post(f"/nhan-vien/{lan.id}", data={"csrf": token, "action": "khoa"})
    with app.state.sessions() as session:
        assert [p.id for p in handoff.page_team(session, session.get(Page, 1))] == [default.id]


def test_admin_cannot_be_locked_or_demoted_here(app, client):
    token = enter(app, client)
    admin = person(app, "ad@example.com")
    url = f"/nhan-vien/{admin.id}"
    assert client.post(url, data={"csrf": token, "action": "khoa"}).status_code == 400
    client.post(url, data={"csrf": token, "action": "luu", "role": "merchant", "name": "Chi", "password": "x" * 12})
    after = person(app, "ad@example.com")
    assert (after.role, after.name, after.password_hash) == ("admin", "Chi", admin.password_hash)


def test_find_zalo_chat_and_send_test(app, client):
    token = enter(app, client)
    merchant = person(app, "mc@example.com")
    assert "chưa được cấu hình" in client.get("/nhan-vien").text
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": token}).status_code == 400
    app.state.settings.zalo_bot_token = "bot-token"
    app.state.zalo_chats = lambda t: [{"id": "z1", "type": "USER", "name": "<b>Lan</b>"}]
    sent = []
    app.state.zalo_send = lambda *a: sent.append(a) or True
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": "sai"}).status_code == 403
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": token}).json() == {"chats": []}
    assert zalo_listen.step(app.state)
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": token}).json()["chats"][0]["id"] == "z1"
    page = client.get("/nhan-vien").text
    assert "z1" in page and "<b>Lan</b>" not in page and "bot-token" not in page
    app.state.zalo_chats = lambda t: []
    assert zalo_listen.step(app.state)
    assert "z1" in client.get("/nhan-vien").text  # lượt sau không làm mất người đã thấy
    sent.clear()
    url = f"/nhan-vien/{merchant.id}"
    assert "Chưa có Zalo" in client.post(url, data={"csrf": token, "action": "thu_zalo"}).text
    client.post(url, data={"csrf": token, "action": "luu", "role": "merchant", "zalo": "z1"})
    assert "Đã gửi tin thử" in client.post(url, data={"csrf": token, "action": "thu_zalo"}).text
    assert sent[0][1] == "z1"


def test_bot_replies_with_the_code_once_a_minute(app):
    state, sent, clock = app.state, [], [0.0]
    state.settings.zalo_bot_token = "bot-token"
    state.zalo_chats = lambda t: [{"id": "z1", "type": "USER", "name": "Lan"}]
    state.zalo_send = lambda token, chat, text: sent.append((chat, text)) or True
    for clock[0] in (0.0, 10.0, 61.0):
        assert zalo_listen.step(state, now=lambda: clock[0])
    assert [chat for chat, _ in sent] == ["z1", "z1"] and "z1" in sent[0][1] and "tự động" in sent[0][1]
    state.zalo_send = lambda *a: False  # trả lời hỏng: mã vẫn hiện trên trang
    state.zalo_chats = lambda t: [{"id": "z2", "type": "USER", "name": ""}]
    assert zalo_listen.step(state) and list(state.zalo_seen) == ["z1", "z2"]


def test_zalo_error_is_shown_not_hidden(app, client):
    token = enter(app, client)
    app.state.settings.zalo_bot_token = "bot-token"

    def refuse(token):
        raise ValueError
    app.state.zalo_chats = refuse
    assert not zalo_listen.step(app.state)
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": token}).status_code == 502


def test_listener_starts_only_with_a_token_and_survives_errors(app):
    state, calls = app.state, []
    names = lambda: [t.name for t in threading.enumerate()]  # noqa: E731
    zalo_listen.start(state).set()
    assert "zalo" not in names()
    state.settings.zalo_bot_token = "bot-token"
    seen = threading.Event()

    def broken(token):
        calls.append(token)
        seen.set()
        raise RuntimeError
    state.zalo_chats = broken
    stop = zalo_listen.start(state)
    assert seen.wait(5) and "zalo" in names()
    stop.set()


def test_notify_chosen_people_first_then_group():
    seen = []
    ok, result = notify.notify(settings(), 7, own_chats=("z1",), zalo=lambda t, c, m: seen.append(c) or True)
    assert ok and seen == ["z1"] and "phụ trách" in result
    seen.clear()
    ok, _ = notify.notify(settings(), 7, own_chats=("z1",), zalo=lambda t, c, m: seen.append(c) or c != "z1")
    assert ok and seen == ["z1", "a", "b"]


def test_zalo_chats_reads_one_or_many():
    def post(result):
        return lambda *a, **k: SimpleNamespace(json=lambda: {"result": result})

    item = {"message": {"chat": {"id": 5, "chat_type": "USER"}, "from": {"display_name": "Lan"}}}
    want = [{"id": "5", "type": "USER", "name": "Lan"}]
    assert notify.zalo_chats("t", post(item)) == want == notify.zalo_chats("t", post([item, item]))
    assert notify.zalo_chats("t", post(None)) == []


def test_zalo_chats_waits_for_a_new_message(caplog):
    seen = {}

    def post(url, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(json=lambda: {"ok": False, "error_code": 408})

    assert notify.zalo_chats("t", post) == []
    with pytest.raises(ValueError):
        notify.zalo_chats("t", lambda *a, **k: SimpleNamespace(json=lambda: {"ok": False, "error_code": 401}))
    wait = seen["json"]["timeout"]
    assert isinstance(wait, str) and int(wait) >= 20 and seen["timeout"] > int(wait)
    assert "401" in caplog.text and "bott" not in caplog.text


def agent_ticket(app, team=False):
    """Agent tự lập phiếu cho một khách của Page 1; hai nhân viên Merchant và một Chăm nhà bán đều có Zalo."""
    app.state.settings.encryption_key = Fernet.generate_key().decode()
    with app.state.sessions() as session:
        first = session.scalar(select(User).where(User.email == "mc@example.com"))
        care = session.scalar(select(User).where(User.email == "sd@example.com"))
        other = User(email="minh@example.com", name="Minh", password_hash=hash_password(PASSWORD), role="merchant",
                     zalo_chat_id="z-minh")
        first.zalo_chat_id, care.zalo_chat_id = "z-lan", "z-care"
        away = User(email="xa@example.com", password_hash="x", role="merchant", zalo_chat_id="z-xa")
        session.add_all([other, away])
        session.flush()
        page = session.get(Page, 1)
        page.merchant_ids, page.notify_team = [first.id, other.id], team
        phone = encrypt(app.state.settings.encryption_key, "0912345678")
        contact = Contact(page_id=1, psid="p1", phone_enc=phone, stage="dang_tu_van")
        session.add(contact)
        session.flush()
        session.add(Conversation(contact_id=contact.id))
        session.flush()
        flow.sync_ticket(session, contact, {"hoi": {"sdt": {"cau": "xin số"}}}, create=True)
        session.commit()
        assert session.scalar(select(Handoff)).assignee_id is None


def run_notice(app, monkeypatch, during=None):
    """Chạy việc báo đang chờ; trả về (danh sách Zalo, cần phân không)."""
    seen = []

    def fake(settings, handoff_id, own_chats=(), who="", waiting=False):
        seen.append((sorted(own_chats), waiting))
        if during:
            during()
        return True, "Đã báo."
    monkeypatch.setattr(notify, "notify", fake)
    with app.state.sessions() as session:
        job_id = session.scalar(select(Job.id).where(Job.status == "pending"))
    notify.run_job(app.state.sessions, app.state.settings, job_id, 1)
    return seen[0]


def test_new_ticket_waits_for_seller_care_then_goes_to_the_chosen_person(app, client, monkeypatch):
    agent_ticket(app)
    assert run_notice(app, monkeypatch) == (["z-care"], True)
    sign_in(client, "mc@example.com")
    page = client.get("/ban-giao/1").text
    assert "chờ Chăm nhà bán phân" in page and "Tôi đã nhận phiếu" not in page
    token = csrf(client, "/ban-giao")
    assert client.post("/ban-giao/1/nhan", data={"csrf": token}).status_code == 403
    assert "Chờ phân (" not in client.get("/ban-giao").text
    sign_in(client, "sd@example.com")
    page = client.get("/ban-giao").text
    assert "Chờ phân (1)" in page and page.index("Phụ trách Page này") < page.index("Nhân viên Merchant khác")
    minh = person(app, "minh@example.com")
    done = client.post("/ban-giao/1/chuyen", data={"csrf": csrf(client, "/ban-giao"), "assignee": minh.id,
                                                   "ve": "danh_sach"})
    assert done.url.path == "/ban-giao" and "Đã giao phiếu cho Minh" in done.text and "Chờ phân (" not in done.text
    assert run_notice(app, monkeypatch) == (["z-minh"], False)
    sign_in(client, "mc@example.com")
    assert client.post("/ban-giao/1/nhan", data={"csrf": csrf(client, "/ban-giao/1")}).status_code == 403
    sign_in(client, "minh@example.com")
    client.post("/ban-giao/1/nhan", data={"csrf": csrf(client, "/ban-giao/1")})
    with app.state.sessions() as session:
        assert session.get(Handoff, 1).accepted_by == minh.id


def test_team_option_tells_the_page_team_and_first_to_accept_owns_it(app, client, monkeypatch):
    agent_ticket(app, team=True)
    assert run_notice(app, monkeypatch) == (["z-lan", "z-minh"], False)
    sign_in(client, "minh@example.com")
    client.post("/ban-giao/1/nhan", data={"csrf": csrf(client, "/ban-giao/1")})
    minh = person(app, "minh@example.com")
    sign_in(client, "mc@example.com")
    assert "Tôi đã nhận phiếu" not in client.get("/ban-giao/1").text
    client.post("/ban-giao/1/nhan", data={"csrf": csrf(client, "/ban-giao/1")})
    with app.state.sessions() as session:
        ticket = session.get(Handoff, 1)
        assert (ticket.assignee_id, ticket.accepted_by) == (minh.id, minh.id)


def test_agent_update_keeps_the_person_already_chosen(app, monkeypatch):
    agent_ticket(app)
    minh = person(app, "minh@example.com")
    with app.state.sessions() as session:
        ticket = session.get(Handoff, 1)
        ticket.assignee_id, ticket.notified_at = minh.id, utcnow()
        handoff.create(session, session.get(Contact, 1), None, summary="Hẹn gọi: sáng mai", items=["3"], segment="",
                       assignee_id=None)
        session.commit()
        ticket = session.scalar(select(Handoff))
        assert ticket.assignee_id == minh.id and ticket.notified_at and "sáng mai" in ticket.summary


def test_ticket_given_away_while_the_notice_is_sending_is_told_again(app, monkeypatch):
    agent_ticket(app)
    minh = person(app, "minh@example.com")

    def give():
        with app.state.sessions() as session:
            handoff.reassign(session, session.get(Handoff, 1), session.get(Contact, 1), minh.id, minh)
            session.commit()
    run_notice(app, monkeypatch, during=give)
    assert run_notice(app, monkeypatch) == (["z-minh"], False)


def test_seller_care_sees_all_tickets_and_moves_them(app, client):
    token = enter(app, client)
    for name in ("lan", "minh"):
        client.post("/nhan-vien", data={"csrf": token, "email": f"{name}@example.com", "name": name.title(),
                                        "role": "merchant", "zalo": f"z-{name}", "password": PASSWORD})
    lan, minh = person(app, "lan@example.com"), person(app, "minh@example.com")
    with app.state.sessions() as session:
        contact = Contact(page_id=1, psid="p1", facts={"san_pham": "Mận sấy"})
        session.add(contact)
        session.flush()
        session.add(Conversation(contact_id=contact.id))
        ticket = Handoff(contact_id=contact.id, summary="x", assignee_id=lan.id, notified_at=utcnow(),
                         accepted_at=utcnow(), accepted_by=lan.id, notify_result="Đã báo")
        session.add(ticket)
        session.commit()
    client.cookies.clear()
    client.post("/dang-nhap", data={"email": "sd@example.com", "password": PASSWORD,
                                    "csrf": csrf(client, "/dang-nhap")})
    assert "Lan" in client.get("/ban-giao").text and "Điều chuyển phiếu" in client.get("/ban-giao/1").text
    for url in ("/", "/binh-luan", "/pipeline", "/so-lieu", "/thiet-lap"):
        assert client.get(url).status_code == 200
    token = csrf(client, "/ban-giao/1")
    move = {"csrf": token, "assignee": minh.id}
    assert client.post("/ban-giao/1/chuyen", data=move | {"csrf": "sai"}).status_code == 403
    assert "phải là nhân viên Merchant" in client.post(
        "/ban-giao/1/chuyen", data=move | {"assignee": person(app, "sd@example.com").id}).text
    assert "Đã giao phiếu cho Minh" in client.post("/ban-giao/1/chuyen", data=move).text
    assert "đúng người này" in client.post("/ban-giao/1/chuyen", data=move).text
    with app.state.sessions() as session:
        ticket, jobs = session.get(Handoff, 1), list(session.scalars(select(Job)))
        assert ticket.assignee_id == minh.id and not ticket.accepted_at and not ticket.notified_at
        assert [j.payload for j in jobs] == [{"handoff_id": 1}]
        session.get(Contact, 1).opted_out_at = utcnow()
        session.commit()
    assert "từ chối liên hệ" in client.post("/ban-giao/1/chuyen", data=move | {"assignee": lan.id}).text


def test_merchant_cannot_move_tickets(app, client):
    client.post("/dang-nhap", data={"email": "mc@example.com", "password": PASSWORD,
                                    "csrf": csrf(client, "/dang-nhap")})
    assert client.post("/ban-giao/1/chuyen", data={"csrf": "x"}).status_code == 403
