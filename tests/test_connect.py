"""Nút Kết nối Page và trang công khai. Meta được giả lập bằng httpx.MockTransport."""

import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from test_web import login

from app.models import AuditLog, Page, User, WebhookEvent
from app.security import decrypt, hash_password


class Meta:
    def __init__(self):
        self.calls, self.fail, self.subscribe_ok = [], False, True
        self.pages = [
            {"id": "111000", "name": "Page thử", "access_token": "tok-111", "tasks": ["MESSAGING", "MODERATE"]},
            {"id": "222000", "name": "Page <b>mới</b>", "access_token": "tok-222", "tasks": ["MESSAGING", "MODERATE"]},
            {"id": "333000", "name": "Thiếu quyền", "access_token": "tok-333", "tasks": ["ANALYZE"]}]

    def __call__(self, request):
        self.calls.append(request)
        path = request.url.path
        if self.fail:
            return httpx.Response(400, json={"error": {"code": 190, "message": "bi-mat-tu-meta"}})
        if path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={
                "access_token": "dai-han" if "fb_exchange_token" in request.url.params else "ngan-han"})
        if path.endswith("/me/accounts"):
            if "after" not in request.url.params:  # hai trang danh sách
                return httpx.Response(200, json={"data": self.pages[:1], "paging": {
                    "next": "x", "cursors": {"after": "con"}}})
            return httpx.Response(200, json={"data": self.pages[1:]})
        if path.endswith("/subscribed_apps"):
            return httpx.Response(200, json={"success": self.subscribe_ok})
        return httpx.Response(200, json={"result": "success"})


@pytest.fixture
def meta(app):
    settings = app.state.settings
    settings.meta_app_id, settings.public_url = "app-1", "https://app.example.com/"
    settings.encryption_key = Fernet.generate_key().decode()
    with app.state.sessions() as session:
        session.add(User(email="ad@example.com", password_hash=hash_password("mat-khau-thu-nghiem"), role="admin"))
        session.commit()
    fake = Meta()
    app.state.graph = httpx.Client(transport=httpx.MockTransport(fake))
    return fake


def sign_in(client):
    """Đăng nhập app rồi đăng nhập Facebook giả, tới màn chọn Page."""
    login(client, "ad@example.com")
    asked = urlsplit(client.get("/ket-noi-page", follow_redirects=False).headers["location"])
    query = {k: v[0] for k, v in parse_qs(asked.query).items()}
    back = client.get(f"/ket-noi-page/ve?state={query['state']}&code=ma", follow_redirects=False)
    return asked, query, back


def choose(client, *ids, **extra):
    html = client.get("/ket-noi-page/chon").text
    token = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    return client.post("/ket-noi-page/chon", data={"csrf": token, "page_ids": list(ids)} | extra)


def test_connect_pages(app, client, meta):
    with app.state.sessions() as session:
        session.add(WebhookEvent(dedupe_key="k", fb_page_id="222000", payload={"a": 1}, status="ignored"))
        session.commit()
    asked, query, back = sign_in(client)
    assert asked.netloc == "www.facebook.com" and query["redirect_uri"] == "https://app.example.com/ket-noi-page/ve"
    assert "pages_messaging" in query["scope"] and "config_id" not in query
    assert back.headers["location"] == "/ket-noi-page/chon"
    html = client.get("/ket-noi-page/chon").text
    assert "Page &lt;b&gt;mới&lt;/b&gt;" in html and 'value="333000" disabled' in html and "tok-" not in html

    html = choose(client, "222000", "333000").text
    assert "Đã kết nối: Page &lt;b&gt;mới&lt;/b&gt;." in html and "thiếu quyền" in html
    sent = [c for c in meta.calls if c.url.path.endswith("/subscribed_apps")]
    assert len(sent) == 1 and "222000" in sent[0].url.path and sent[0].headers["authorization"] == "Bearer tok-222"
    assert "messaging_policy_enforcement" in parse_qs(sent[0].content.decode())["subscribed_fields"][0]
    with app.state.sessions() as session:
        page = session.scalar(select(Page).where(Page.fb_page_id == "222000"))
        assert decrypt(app.state.settings.encryption_key, page.token_enc) == "tok-222"
        assert (page.autonomy_level, page.auto_flow, page.auto_comment) == ("duyet_tat_ca", False, False)
        assert session.scalar(select(Page).where(Page.fb_page_id == "333000")) is None
        assert session.scalar(select(WebhookEvent.status)) == "pending"
        assert session.scalar(select(AuditLog.target).where(AuditLog.action == "ket_noi_page")) == "222000"
    # Xong thì token đăng nhập không còn trong phiên.
    assert "Quá thời gian" in client.get("/ket-noi-page/chon").text


def test_reconnect_keeps_page_settings(app, client, meta):
    with app.state.sessions() as session:
        session.scalar(select(Page)).auto_flow = True
        session.commit()
    sign_in(client)
    choose(client, "111000")
    with app.state.sessions() as session:
        page = session.scalar(select(Page).where(Page.fb_page_id == "111000"))
        assert page.auto_flow and page.token_enc


def test_menu_only_when_asked(client, meta):
    sign_in(client)
    choose(client, "111000")
    assert not any("messenger_profile" in c.url.path for c in meta.calls)
    sign_in(client)
    choose(client, "111000", menu="co")
    assert any("messenger_profile" in c.url.path for c in meta.calls)


def test_state_must_match_and_is_single_use(client, meta):
    _, query, _ = sign_in(client)
    before = len(meta.calls)
    for state in ("", "sai", "ề", query["state"]):
        assert "không khớp" in client.get("/ket-noi-page/ve", params={"state": state, "code": "ma"}).text
    assert len(meta.calls) == before


def test_refused_or_failed_login_saves_nothing(app, client, meta):
    login(client, "ad@example.com")
    where = client.get("/ket-noi-page", follow_redirects=False).headers["location"]
    state = parse_qs(urlsplit(where).query)["state"][0]
    assert "chưa cấp quyền" in client.get(f"/ket-noi-page/ve?state={state}&error=access_denied").text
    meta.fail = True
    *_, back = sign_in(client)
    html = client.get(back.headers["location"]).text
    assert "Meta từ chối (mã 190)" in html and "bi-mat-tu-meta" not in html
    meta.fail, meta.subscribe_ok = False, False
    sign_in(client)
    assert "chưa nhận đăng ký" in choose(client, "222000").text
    with app.state.sessions() as session:
        assert session.scalar(select(Page).where(Page.fb_page_id == "222000")) is None


def test_expired_choice_and_session_token_is_encrypted(app, client, meta, monkeypatch):
    sign_in(client)
    import base64
    cookie = next(iter(client.cookies.jar)).value.split(".")[0]
    assert b"dai-han" not in base64.b64decode(cookie + "==")
    import app.connect_web as web
    now = web.time.time()
    monkeypatch.setattr(web.time, "time", lambda: now + web.CHOOSE_SECONDS + 5)
    assert "Quá thời gian" in client.get("/ket-noi-page/chon").text


def test_only_admin_and_complete_config(app, client, meta):
    login(client)
    for path in ("/ket-noi-page", "/ket-noi-page/ve", "/ket-noi-page/chon"):
        assert client.get(path).status_code == 403
    assert client.post("/ket-noi-page/chon", data={"page_ids": "111000"}).status_code == 403
    assert 'href="/ket-noi-page"' not in client.get("/thiet-lap").text
    login(client, "ad@example.com")
    assert client.post("/ket-noi-page/chon", data={"page_ids": "111000"}).status_code == 403  # thiếu csrf
    app.state.settings.meta_app_id = ""
    assert "META_APP_ID" in client.get("/ket-noi-page").text


def test_public_pages_wait_for_approval(app, client, meta):
    settings = app.state.settings
    assert client.get("/chinh-sach-rieng-tu").status_code == 404
    login(client)
    assert client.get("/chinh-sach-rieng-tu").status_code == 404
    login(client, "ad@example.com")
    draft = client.get("/chinh-sach-rieng-tu").text
    assert "Bản nháp" in draft and "[chưa điền tên pháp nhân]" in draft
    client.cookies.clear()
    for name in ("company", "address", "contact", "email", "host", "documents"):
        setattr(settings, f"privacy_{name}", f"giá trị {name}")
    settings.privacy_erase_days = 7
    assert client.get("/xoa-du-lieu").status_code == 404
    settings.privacy_approved = True
    for path in ("/chinh-sach-rieng-tu", "/xoa-du-lieu"):
        html = client.get(path).text
        assert "giá trị email" in html and "trong 7 ngày" in html and "Bản nháp" not in html and "<nav" not in html


def test_navigation_counts_and_roles(client, meta):
    login(client, "mc@example.com")
    html = client.get("/ban-giao").text
    assert 'href="/ban-giao"' in html and 'href="/pipeline"' not in html
    login(client, "ad@example.com")
    assert client.get("/").text.count('aria-current="page"') == 1
