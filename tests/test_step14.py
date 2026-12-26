"""Chống spam: Meta cảnh báo thì dừng cả Page, giới hạn tự nhắn, không gửi lặp."""

import time
from datetime import timedelta

import httpx
import pytest
from conftest import post_webhook
from test_step2 import Sender, env, every, one, say, set_page, work  # noqa: F401
from test_step4 import Private, comment
from test_step6 import Bot, Chat, shop  # noqa: F401
from test_step10 import Broken, Reader, on, run  # noqa: F401
from test_web import login

from app import guard, health, outbox, reminders
from app.ai import DRAFT_RULES
from app.ingest import process_one
from app.meta.send import PageRestrictedError, RecipientBlockedError, SendError, TemporarySendError, send_text
from app.models import AuditLog, Comment, Contact, Conversation, Draft, Page, utcnow


def policy(app, client, action, reason="Spam", page="111000"):
    data = {"action": action} | ({"reason": reason} if reason else {})
    post_webhook(client, {"object": "page", "entry": [{"id": page, "time": 1, "messaging": [
        {"recipient": {"id": page}, "timestamp": int(time.time() * 1000), "policy_enforcement": data}]}]})
    while process_one(app.state.sessions, 0, app.state.settings.encryption_key):
        pass


def alarms(app):
    with app.state.sessions() as session:
        return [p for p in health.problems(session) if p.startswith("Page ")]


@pytest.mark.parametrize("action", ["warning", "block"])
def test_policy_event_pauses_the_page_and_alerts(shop, client, action):  # noqa: F811
    policy(shop, client, action)
    page = one(shop, Page)
    assert page.auto_send_paused and "Spam" in page.notice and len(alarms(shop)) == 1
    chat = Chat(shop, client)
    chat.start()
    assert chat.sender.sent == []
    policy(shop, client, "unblock", reason="")  # gỡ chặn không tự bật lại
    assert one(shop, Page).auto_send_paused and "đã gỡ chặn" in one(shop, Page).notice


def test_only_an_admin_turns_it_back_on(shop, client):  # noqa: F811
    policy(shop, client, "block")
    login(client, "ad@example.com")
    page = client.get("/thiet-lap")
    assert "Meta đã chặn Page" in page.text
    csrf = page.text.split('name="csrf" value="')[1].split('"')[0]
    client.post(f"/thiet-lap/{one(shop, Page).id}", data={"action": "bat_lai", "csrf": csrf})
    assert not one(shop, Page).auto_send_paused and alarms(shop) == []


@pytest.mark.parametrize("code, sub, kind", [
    (10, 1893063, PageRestrictedError), (2022, None, PageRestrictedError), (613, 2018338, PageRestrictedError),
    (551, 1545041, RecipientBlockedError), (551, None, RecipientBlockedError),
    (10, 2018108, RecipientBlockedError), (200, 1545041, RecipientBlockedError),
    (10, 2018278, SendError), (613, 2534040, TemporarySendError)])
def test_meta_codes(code, sub, kind):
    body = {"error": {"code": code} | ({"error_subcode": sub} if sub else {})}
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(400, json=body)))
    with pytest.raises(SendError) as caught:
        send_text("v1", "t", "1", "chào", client=client)
    assert type(caught.value) is kind


class Failing(Sender):
    def __init__(self, error):
        super().__init__()
        self.failure = error

    def __call__(self, *args, **kwargs):
        if self.failure:
            raise self.failure
        return super().__call__(*args, **kwargs)


def test_restricted_page_stops_on_first_failed_message(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.sender = Failing(PageRestrictedError("Meta đang hạn chế Page gửi tin (mã 10)."))
    chat.start()
    assert one(shop, Page).auto_send_paused and "hạn chế" in alarms(shop)[0]


def test_blocked_person_gets_nothing_until_they_write(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.sender = Failing(RecipientBlockedError("Không nhận tin (mã 551)."))
    chat.type("alo")
    assert one(shop, Contact).facts[guard.BLOCKED_KEY] and not one(shop, Page).auto_send_paused
    quiet = Sender()
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), quiet)
    assert quiet.sent == []
    chat.sender = Sender()
    chat.type("chị đây")
    assert chat.sender.sent and guard.BLOCKED_KEY not in one(shop, Contact).facts


def test_restricted_private_reply_pauses_and_can_be_resent(on, client):  # noqa: F811
    comment(on, client)
    private = Broken(PageRestrictedError("Meta đang hạn chế Page gửi tin (mã 10)."))
    run(on, Reader(), private)
    assert private.calls == 1 and one(on, Page).auto_send_paused
    assert one(on, Comment).status == "moi" and "hạn chế" in one(on, Comment).error


def test_daily_limit_leaves_the_rest_to_staff(on, client):  # noqa: F811
    on.state.settings.comment_daily_limit = 2
    for n in range(3):
        comment(on, client, cid=f"111000_{n}", author=f"70{n}")
        private = Private(psid=f"910{n}")
        run(on, Reader(), private)
    left = every(on, Comment)[-1]
    assert private.sent == [] and left.status == "moi" and "đủ 2 người" in left.error
    with on.state.sessions() as session:  # sang ngày khác thì đếm lại
        for row in session.query(Comment).filter(Comment.auto_at.is_not(None)):
            row.auto_at = utcnow() - timedelta(days=1)
        session.commit()
        assert guard.sent_today(session, one(on, Page).id) == 0


def test_too_many_stops_turn_comments_off(on, client):  # noqa: F811
    for n in range(4):
        comment(on, client, cid=f"111000_{n}", author=f"70{n}")
        run(on, Reader(), Private(psid=f"910{n}"))
        with on.state.sessions() as session:
            contact = session.query(Contact).filter_by(psid=f"910{n}").one_or_none()
            if contact:
                contact.opted_out_at = utcnow()
            session.commit()
    page = one(on, Page)
    assert [c.status for c in every(on, Comment)] == ["da_gui"] * 3 + ["moi"]
    assert not page.auto_comment and not page.auto_send_paused and "từ chối" in alarms(on)[0]
    assert "tu_tat_nhan_binh_luan" in [a.action for a in every(on, AuditLog)]


@pytest.mark.parametrize("enabled", [True, False])
def test_same_text_is_not_sent_twice_in_a_row(env, client, enabled):  # noqa: F811
    env.state.settings.block_repeats = enabled
    set_page(env, autonomy_level="tu_gui_cau_mau", auto_groups=["faq-mo-shop"])
    say(env, client, "mở shop sao em")
    conversation = one(env, Conversation).id
    results = []
    for _ in range(2):
        with env.state.sessions() as session:
            draft = Draft(conversation_id=conversation, text="Câu mẫu.", kind="faq", needs_human=False)
            session.add(draft)
            session.commit()
            draft_id = draft.id
        results.append(outbox.deliver(env.state.sessions, env.state.settings, draft_id, sender=env.state.sender))
    assert results == ["", outbox.REPEATED if enabled else ""]


def test_drafting_rules_cover_spam():
    for word in ("không thuyết phục tiếp", "gấp gáp giả", "OTP", "gắn thẻ", "người thật"):
        assert word in DRAFT_RULES
