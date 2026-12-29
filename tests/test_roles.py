"""Vai trò: CSKH phân phiếu, CEO chỉ xem tổng quan."""

from sqlalchemy import select

from app.models import Contact, Conversation, Handoff, User, utcnow
from app.security import encrypt, hash_password
from tests.conftest import PASSWORD
from tests.test_staff import csrf, enter, sign_in

PHONE = "0912345678"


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
