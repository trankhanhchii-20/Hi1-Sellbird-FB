import time

from conftest import fixture, post_webhook
from sqlalchemy import func, select

from app.ingest import process_one
from app.models import Contact, Conversation, Message, Page, StageEvent, WebhookEvent


def drain(app):
    while process_one(app.state.sessions):
        pass


def count(app, model):
    with app.state.sessions() as session:
        return session.scalar(select(func.count()).select_from(model))


def event(**extra):
    now = int(time.time() * 1000)
    base = {"sender": {"id": "9000001234"}, "recipient": {"id": "111000"}, "timestamp": now}
    return {"object": "page", "entry": [{"id": "111000", "messaging": [base | extra]}]}


def test_verify_handshake(client):
    ok = client.get("/webhook?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=42")
    assert (ok.status_code, ok.text) == (200, "42")
    assert client.get("/webhook?hub.mode=subscribe&hub.verify_token=sai&hub.challenge=42").status_code == 403


def test_bad_or_missing_signature_is_refused(app, client):
    assert post_webhook(client, fixture("message_with_ref.json"), secret="sai").status_code == 403
    assert client.post("/webhook", json={}).status_code == 403
    assert client.post("/webhook", content=b"{}",
                       headers={"X-Hub-Signature-256": "sha256=é".encode()}).status_code == 403
    app.state.settings.meta_app_secret = ""
    assert post_webhook(client, fixture("message_with_ref.json"), secret="").status_code == 403
    assert count(app, WebhookEvent) == 0


def test_signed_garbage_and_oversize(client):
    assert post_webhook(client, ["không phải object"]).status_code == 200
    assert client.post("/webhook", content=b"x" * 1_000_001).status_code == 413


def test_message_is_stored_once_with_first_touch_ref(app, client):
    for _ in range(2):  # Meta gửi lặp
        assert post_webhook(client, fixture("message_with_ref.json")).status_code == 200
    drain(app)
    assert (count(app, Contact), count(app, Message), count(app, StageEvent)) == (1, 1, 1)
    with app.state.sessions() as session:
        contact = session.scalar(select(Contact))
        assert (contact.first_cta_ref, contact.stage) == ("moshop-ocop-1218", "moi")
        assert session.scalar(select(WebhookEvent)).payload is None

    later = event(message={"mid": "m_2", "text": "giá sao", "referral": {"ref": "ma-khac-0001"}})
    post_webhook(client, later)
    drain(app)
    with app.state.sessions() as session:
        assert session.scalar(select(Contact)).first_cta_ref == "moshop-ocop-1218"


def test_echo_does_not_extend_window(app, client):
    post_webhook(client, fixture("message_with_ref.json"))
    drain(app)
    with app.state.sessions() as session:
        before = session.scalar(select(Conversation)).window_expires_at
    echo = event(sender={"id": "111000"}, recipient={"id": "9000001234"},
                 message={"mid": "m_echo", "text": "Dạ em chào chị", "is_echo": True})
    post_webhook(client, echo)
    drain(app)
    with app.state.sessions() as session:
        assert session.scalar(select(Conversation)).window_expires_at == before
        assert session.scalar(select(Message).where(Message.mid == "m_echo")).direction == "out"
    assert count(app, Contact) == 1


def test_referral_and_postback(app, client):
    post_webhook(client, event(referral={"ref": "AB Có Dấu", "type": "OPEN_THREAD"}))
    post_webhook(client, event(postback={"mid": "p_1", "title": "Bắt đầu"}))
    post_webhook(client, event(read={"watermark": 1}))
    drain(app)
    assert (count(app, Contact), count(app, Message)) == (1, 1)
    with app.state.sessions() as session:
        assert session.scalar(select(Contact)).first_cta_ref == "organic"
        assert session.scalar(select(Conversation)).window_expires_at is not None


def test_future_timestamp_cannot_stretch_window(app, client):
    payload = event(message={"mid": "m_f", "text": "a"})
    payload["entry"][0]["messaging"][0]["timestamp"] += 10 * 86_400_000
    post_webhook(client, payload)
    drain(app)
    with app.state.sessions() as session:
        expires = session.scalar(select(Conversation)).window_expires_at
        assert expires.timestamp() < time.time() + 25 * 3600


def test_unknown_page_is_kept_then_replayed(app, client):
    payload = fixture("message_with_ref.json")
    payload["entry"][0]["id"] = "222000"
    payload["entry"][0]["messaging"][0]["recipient"]["id"] = "222000"
    post_webhook(client, payload)
    drain(app)
    assert count(app, Message) == 0
    with app.state.sessions() as session:
        row = session.scalar(select(WebhookEvent))
        assert row.status == "ignored" and row.payload
        session.add(Page(fb_page_id="222000", name="Page muộn"))
        row.status = "pending"
        session.commit()
    drain(app)
    assert count(app, Message) == 1


def test_broken_event_does_not_block_the_queue(app, client):
    post_webhook(client, event(message={"mid": "m_bad", "text": {"khong": "phai chuoi"}}))
    post_webhook(client, event(message={"mid": "m_good", "text": "được"}))
    drain(app)
    with app.state.sessions() as session:
        statuses = dict(session.execute(select(WebhookEvent.dedupe_key, WebhookEvent.status)).all())
    assert statuses == {"mid:m_bad": "failed", "mid:m_good": "done"}
