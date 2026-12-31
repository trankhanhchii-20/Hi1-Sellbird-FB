"""Vai trò: CSKH phân phiếu, CEO chỉ xem tổng quan, Sub-admin kiểm tra và soạn câu mẫu chờ duyệt."""

from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app import answers, notify, zalo_bot, zalo_listen
from app.models import AuditLog, Contact, Conversation, Draft, Handoff, Message, Page, Setting, User, utcnow
from app.security import check_password, encrypt, hash_password
from app.textutil import unmask_pii
from tests.conftest import PASSWORD
from tests.test_staff import csrf, enter, sign_in

PHONE = "0912345678"
DOC = """---
id: faq-1
chu_de: "Hi1 có giao hàng không?"
nguoi_duyet: "Lan"
tra_loi_mau: "Hi1 có giao hàng."
tu_dong: true
---
Câu hỏi: Hi1 có giao hàng không?
Trả lời: Hi1 có giao hàng.
"""


def add_user(app, email, role):
    with app.state.sessions() as session:
        session.add(User(email=email, name=email.split("@")[0].title(), role=role,
                         password_hash=hash_password(PASSWORD)))
        session.commit()


def add_ticket(app, owner=None):
    from cryptography.fernet import Fernet
    app.state.settings.encryption_key = app.state.settings.encryption_key or Fernet.generate_key().decode()
    with app.state.sessions() as session:
        user = session.scalar(select(User).where(User.email == owner)) if owner else None
        contact = Contact(page_id=1, psid=f"p{utcnow().timestamp()}", category="nha_ban", stage="dang_tu_van",
                          facts={"san_pham": "Mận sấy"},
                          phone_enc=encrypt(app.state.settings.encryption_key, PHONE))
        session.add(contact)
        session.flush()
        session.add(Conversation(contact_id=contact.id))
        ticket = Handoff(contact_id=contact.id, summary="x", assignee_id=user.id if user else None)
        session.add(ticket)
        session.commit()
        return ticket.id


def test_role_is_called_cskh(app, client):
    enter(app, client)
    page = client.get("/nhan-vien").text
    assert "CSKH" in page and "Chăm nhà bán" not in page and 'value="ceo"' in page


def test_ceo_only_looks(app, client):
    add_user(app, "ceo@example.com", "ceo")
    add_ticket(app)
    add_ticket(app, "mc@example.com")
    sign_in(client, "ceo@example.com")
    home = client.get("/")
    assert home.url.path == "/so-lieu" and "1 phiếu đang chờ CSKH phân" in home.text
    assert 'action="/so-lieu' not in home.text and "Thiết lập" not in home.text and "Hộp thư" not in home.text
    board, tickets = client.get("/pipeline"), client.get("/ban-giao")
    assert "Mận sấy" in board.text and "giai-doan" not in board.text and "hoi_thoai" not in board.text
    assert "Mận sấy" in tickets.text and "/chuyen" not in tickets.text and 'href="/ban-giao/' not in tickets.text
    for text in (home.text, board.text, tickets.text):
        assert PHONE not in text
    for url in ("/?hoi_thoai=1", "/anh/1", "/binh-luan", "/thiet-lap", "/nhan-vien", "/ban-giao/1",
                "/lien-he/1/ban-giao"):
        answer = client.get(url, follow_redirects=False)
        assert answer.status_code in (303, 403, 404), url
    token = csrf(client, "/ban-giao")
    for url in ("/ban-giao/1/chuyen", "/ban-giao/1/nhan", "/so-lieu/gui", "/so-lieu/ma-cta", "/lien-he/1/giai-doan",
                "/lien-he/1/ban-giao", "/lien-he/1/xin-so", "/lien-he/1/xoa"):
        assert client.post(url, data={"csrf": token, "ref": "abcd"}).status_code == 403, url


def talk(app, contact_id, text):
    with app.state.sessions() as session:
        conv = session.scalar(select(Conversation).where(Conversation.contact_id == contact_id))
        session.add(Message(conversation_id=conv.id, mid="m1", direction="in", sent_by="khach", text=text,
                            created_at=utcnow()))
        session.add(Draft(conversation_id=conv.id, text=f"Số {PHONE} đúng không", kind="ai", status="cho_duyet"))
        contact = session.get(Contact, contact_id)
        contact.consent_at = utcnow()
        session.get(Handoff, 1).summary = f"Sản phẩm: Mận sấy\nGọi {PHONE}"
        session.commit()
        return conv.id


def test_sub_admin_reads_chats_with_phones_hidden(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    add_ticket(app, "mc@example.com")
    conv = talk(app, 1, f"Gọi mình {PHONE} nhé")
    sign_in(client, "sub@example.com")
    page = client.get(f"/?hoi_thoai={conv}")
    assert page.url.path == "/" and "[SĐT] nhé" in page.text and PHONE not in page.text
    body = page.text.split("</nav>")[1]
    assert "/hoi-thoai/" not in body and "/lien-he/" not in body and 'value="bo"' not in body
    ticket = client.get("/ban-giao/1").text
    assert "Số điện thoại đang che" in ticket and PHONE not in ticket and "/chuyen" not in ticket
    with app.state.sessions() as session:  # che khi hiện, không sửa dữ liệu
        assert PHONE in session.scalar(select(Message.text)) and PHONE in session.scalar(select(Draft.text))
        assert session.scalar(select(AuditLog).where(AuditLog.action == "xem_sdt")) is None
        session.get(Handoff, 1).assignee_id = session.scalar(select(User.id).where(User.role == "sub_admin"))
        session.commit()
    assert PHONE in client.get(f"/?hoi_thoai={conv}").text and PHONE in client.get("/ban-giao/1").text


def test_sub_admin_cannot_change_the_system(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    add_ticket(app)
    sign_in(client, "sub@example.com")
    for url in ("/pipeline", "/binh-luan", "/thiet-lap", "/lien-he/1/ban-giao"):
        assert client.get(url).status_code == 403, url
    assert 'action="/so-lieu' not in client.get("/so-lieu").text
    token = csrf(client, "/cau-tra-loi")
    for url in ("/ban-giao/1/chuyen", "/so-lieu/gui", "/lien-he/1/xoa", "/lien-he/1/giai-doan", "/hoi-thoai/1",
                "/nhan-vien/phu-trach", "/thiet-lap/1", "/cau-tra-loi/1"):
        assert client.post(url, data={"csrf": token, "email": "a@b.vn", "page_id": 1}).status_code in (403, 404), url


def test_sub_admin_takes_tickets(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    ticket = add_ticket(app, "sub@example.com")
    sign_in(client, "sub@example.com")
    client.post(f"/ban-giao/{ticket}/nhan", data={"csrf": csrf(client, "/ban-giao/1")})
    with app.state.sessions() as session:
        assert session.get(Handoff, ticket).accepted_at


def test_check_page_sends_a_test_message(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    sent = []
    app.state.settings.zalo_bot_token = "t"
    app.state.zalo_send = lambda token, chat, text: sent.append(chat) or True
    with app.state.sessions() as session:
        merchant = session.scalar(select(User).where(User.email == "mc@example.com"))
        merchant.zalo_chat_id = "z-mc"
        merchant_id = merchant.id
        session.commit()
    sign_in(client, "sub@example.com")
    page = client.get("/kiem-tra").text
    assert "Worker không chạy" in page and "Gửi thử" in page
    token = csrf(client, "/kiem-tra")
    assert "Đã gửi tin thử" in client.post(f"/kiem-tra/thu-zalo/{merchant_id}", data={"csrf": token}).text
    assert sent == ["z-mc"]
    assert client.post("/nhan-vien/tim-zalo", data={"csrf": token}).status_code == 200
    sign_in(client, "sd@example.com")
    assert client.get("/kiem-tra").status_code == 403


def test_answer_is_used_only_after_review(app, client, tmp_path):
    (tmp_path / "faq-1.md").write_text(DOC, encoding="utf-8")
    app.state.settings.knowledge_dir = str(tmp_path)
    today = date.today()

    def used():
        with app.state.sessions() as session:
            return {d.id: d for d in answers.load(session, tmp_path, today)}
    old = used()["faq-1"]
    add_user(app, "sub@example.com", "sub_admin")
    sign_in(client, "sub@example.com")
    form = {"csrf": csrf(client, "/cau-tra-loi")}
    new = "Hi1 giao hàng toàn quốc qua các đơn vị vận chuyển."
    same = {"doc_id": "faq-1", "answer": old.answer}
    unsure = {"question": "Có ship không?", "answer": "Có [CẦN XÁC NHẬN]"}
    assert "chưa có gì thay đổi" in client.post("/cau-tra-loi", data=form | same).text
    assert "còn chỗ [CẦN" in client.post("/cau-tra-loi", data=form | unsure).text
    assert client.post("/cau-tra-loi", data=form | {"doc_id": "khong-co", "answer": new}).status_code == 404
    client.post("/cau-tra-loi", data=form | {"doc_id": "faq-1", "answer": new})
    client.post("/cau-tra-loi", data=form | {"question": "Có hỗ trợ chụp ảnh không?",
                                             "answer": "Hi1 có hướng dẫn chụp ảnh."})
    assert used() == {"faq-1": old}
    assert client.post("/cau-tra-loi/1", data=form | {"action": "duyet"}).status_code == 403

    sign_in(client, "sd@example.com")
    form = {"csrf": csrf(client, "/cau-tra-loi")}
    assert "Chờ duyệt (2)" in client.get("/cau-tra-loi").text
    assert "Đã duyệt" in client.post("/cau-tra-loi/1", data=form | {"action": "duyet"}).text
    assert "đã có người xử lý" in client.post("/cau-tra-loi/1", data=form | {"action": "tu_choi"}).text
    assert used()["faq-1"].answer == new and new in used()["faq-1"].body and old.answer not in used()["faq-1"].body
    client.post("/cau-tra-loi/2", data=form | {"action": "duyet"})
    assert used()["web-2"].auto is False and "chụp ảnh" in used()["web-2"].body

    # Sửa tiếp bản đã sửa, và sửa câu soạn trên web.
    client.post("/cau-tra-loi", data=form | {"doc_id": "faq-1", "answer": new + " Rất nhanh."})
    client.post("/cau-tra-loi/3", data=form | {"action": "duyet"})
    client.post("/cau-tra-loi", data=form | {"doc_id": "web-2", "answer": "Hi1 gửi tài liệu chụp ảnh."})
    client.post("/cau-tra-loi/4", data=form | {"action": "duyet"})
    assert used()["faq-1"].answer.endswith("Rất nhanh.") and used()["web-2"].answer == "Hi1 gửi tài liệu chụp ảnh."
    # Tệp gốc đổi sau đó thì theo tệp.
    (tmp_path / "faq-1.md").write_text(DOC.replace(old.answer, "Câu mới trong tệp."), encoding="utf-8")
    assert used()["faq-1"].answer == "Câu mới trong tệp."


def test_unmask_puts_the_real_numbers_back():
    raw = f"Số {PHONE} hay 0987654321, thư a@b.vn"
    assert unmask_pii("Thư [email], số [SĐT] và [SĐT]", raw) == f"Thư a@b.vn, số {PHONE} và 0987654321"
    assert unmask_pii("Không nhắc số", raw) == "Không nhắc số"
    assert unmask_pii("Số [SĐT]", raw) is None and unmask_pii("Số [SĐT]", "Chưa có số") is None
    assert unmask_pii("[SĐT], [SĐT]", f"Số {PHONE}") == f"{PHONE}, {PHONE}"


def test_sub_admin_edits_and_sends_a_waiting_draft(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    add_ticket(app, "mc@example.com")
    conv = talk(app, 1, "Hỏi chút")
    sent = []
    app.state.sender = lambda version, token, psid, text, **k: sent.append(text) or "m-out"
    with app.state.sessions() as session:
        session.get(Conversation, conv).window_expires_at = utcnow() + timedelta(hours=5)
        session.get(Page, 1).token_enc = encrypt(app.state.settings.encryption_key, "page-token")
        session.commit()
    sign_in(client, "sub@example.com")
    url = f"/?hoi_thoai={conv}"
    page = client.get(url).text
    assert "Duyệt và gửi" in page and "Số [SĐT] đúng không" in page and PHONE not in page
    form = {"csrf": csrf(client, "/ban-giao"), "action": "gui"}
    assert client.post("/ban-soan/1", data=form | {"action": "bo"}).status_code == 403
    assert "Chưa gửi" in client.post("/ban-soan/1", data=form | {"text": "[SĐT] [SĐT] [email]"}).text and not sent
    after = client.post("/ban-soan/1", data=form | {"text": "Dạ số [SĐT] phải không ạ"}).text
    assert sent == [f"Dạ số {PHONE} phải không ạ"] and PHONE not in after
    with app.state.sessions() as session:
        draft = session.get(Draft, 1)
        assert (draft.status, draft.auto) == ("da_gui", False)
        assert session.get(User, draft.reviewed_by).role == "sub_admin"
    sign_in(client, "mc@example.com")
    assert client.post("/ban-soan/1", data=form).status_code == 403


def test_sub_admin_adds_accounts_but_cannot_raise_rights(app, client):
    enter(app, client)
    add_user(app, "sub@example.com", "sub_admin")
    sign_in(client, "sub@example.com")
    page = client.get("/nhan-vien").text
    assert 'value="seller_dev"' not in page and 'name="merchants"' not in page and 'value="khoa"' not in page
    token = csrf(client, "/nhan-vien")
    new = {"csrf": token, "email": "lan@example.com", "name": "Lan", "password": PASSWORD}
    assert client.post("/nhan-vien", data=new | {"role": "seller_dev"}).status_code == 403
    assert client.post("/nhan-vien", data=new | {"role": "admin"}).status_code == 400
    assert "Đã thêm nhân viên" in client.post("/nhan-vien", data=new | {"role": "merchant"}).text
    with app.state.sessions() as session:
        ids = {u.email.split("@")[0]: u.id for u in session.scalars(select(User))}
    save = {"csrf": token, "action": "luu", "name": "Mới", "zalo": "z9"}
    for who, extra in (("ad", {}), ("sub", {"role": "admin"}), ("sub", {"role": "seller_dev"}), ("sd", {"role": "ceo"}),
                       ("mc", {"password": "x" * 12}), ("mc", {"action": "khoa"}), ("mc", {"action": "mo_khoa"})):
        assert client.post(f"/nhan-vien/{ids[who]}", data=save | extra).status_code == 403, (who, extra)
    assert "Đã lưu" in client.post(f"/nhan-vien/{ids['sd']}", data=save).text
    with app.state.sessions() as session:
        care = session.get(User, ids["sd"])
        assert (care.role, care.name, care.zalo_chat_id) == ("seller_dev", "Mới", "z9")
        assert check_password(PASSWORD, care.password_hash)


def test_sub_admin_installs_the_zalo_bot(app, client):
    add_user(app, "sub@example.com", "sub_admin")
    add_ticket(app)  # đặt khóa mã hóa
    state, asked = app.state, []
    state.zalo_name = lambda token: asked.append(token) or ("Bot Hi1" if token.startswith("1234") else "")
    sign_in(client, "sub@example.com")
    form = {"csrf": csrf(client, "/nhan-vien")}
    for bad in ("", "../x", "1234:abc/../..", "9999:abc-xyz"):
        assert "Zalo không nhận" in client.post("/nhan-vien/bot-zalo", data=form | {"token": bad}).text
    assert asked == ["9999:abc-xyz"]
    page = client.post("/nhan-vien/bot-zalo", data=form | {"token": " 1234:abc-xyz "}).text
    assert "Đã cài bot Bot Hi1" in page and "1234:abc-xyz" not in page
    assert zalo_bot.current(state.sessions, state.settings).zalo_bot_token == "1234:abc-xyz"
    with state.sessions() as session:
        assert "1234:abc-xyz" not in str(session.get(Setting, zalo_bot.KEY).value)
    again = form | {"token": "12345:moi-moi"}
    assert "tích ô xác nhận" in client.post("/nhan-vien/bot-zalo", data=again).text

    def swapped(token):  # đổi bot trong lúc đang đợi tin của bot cũ
        client.post("/nhan-vien/bot-zalo", data=again | {"doi": "co"})
        return [{"id": "z-cu", "type": "USER", "name": "Cũ"}]
    state.zalo_chats = swapped
    assert zalo_listen.step(state) and state.zalo_seen == {}
    assert zalo_bot.current(state.sessions, state.settings).zalo_bot_token == "12345:moi-moi"
    sign_in(client, "sd@example.com")
    assert client.post("/nhan-vien/bot-zalo", data=again | {"doi": "co"}).status_code == 403


def test_bot_name_asks_zalo():
    def post(data):
        return lambda url, **k: SimpleNamespace(json=lambda: data)
    assert notify.bot_name("1:a", post({"ok": True, "result": {"account_name": "bot.Hi1"}})) == "bot.Hi1"
    assert notify.bot_name("1:a", post({"ok": False, "error_code": 401})) == ""
