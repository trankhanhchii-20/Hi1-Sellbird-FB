import re
from datetime import UTC, datetime, timedelta

from conftest import PASSWORD, fixture, post_webhook

from app.ingest import process_one
from app.security import decrypt, encrypt
from app.web import window_left


def login(client, email="sd@example.com", password=PASSWORD):
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/dang-nhap").text).group(1)
    return client.post("/dang-nhap", data={"email": email, "password": password, "csrf": token},
                       follow_redirects=False)


def test_inbox_requires_login(client):
    response = client.get("/", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/dang-nhap")


def test_login_and_read_inbox_escapes_content(app, client):
    payload = fixture("message_with_ref.json")
    payload["entry"][0]["messaging"][0]["message"]["text"] = "<script>alert(1)</script>"
    post_webhook(client, payload)
    process_one(app.state.sessions)
    assert login(client).status_code == 303
    html = client.get("/?page=&stage=&hoi_thoai=1").text
    assert "Khách …1234" in html and "moshop-ocop-1218" in html
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    assert client.get("/?page=abc&stage=x&hoi_thoai=²").status_code == 200


def test_merchant_cannot_read_inbox(client):
    login(client, "mc@example.com")
    response = client.get("/?hoi_thoai=1", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/ban-giao"
    assert client.get("/pipeline").status_code == 403


def test_wrong_password_is_limited(client):
    codes = [login(client, password="sai").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_csrf_is_required(client):
    client.get("/dang-nhap")
    response = client.post("/dang-nhap", data={"email": "a@example.com", "password": "x", "csrf": "sai"})
    assert response.status_code == 403


def test_window_clock():
    now = datetime(2026, 12, 23, tzinfo=UTC)
    assert window_left(None, now)[1] == "het"
    assert window_left(now, now)[1] == "het"
    assert window_left(now + timedelta(hours=3), now) == ("Còn 3g 00p", "sap_het")
    assert window_left(now + timedelta(hours=10), now)[1] == "ok"


def test_token_encryption_round_trip():
    from cryptography.fernet import Fernet

    key = Fernet.generate_key().decode()
    assert decrypt(key, encrypt(key, "EAAB-token")) == "EAAB-token"
