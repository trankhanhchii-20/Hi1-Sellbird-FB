"""Máy chủ tắt: khi chạy lại app đọc hộp thư Page qua Meta giả lập và bù đúng tin còn thiếu."""

import logging
from datetime import timedelta

import httpx
import pytest
from test_step2 import env, every, one, say, set_page, work  # noqa: F401
from test_step6 import Bot, Chat, shop  # noqa: F401
from test_web import login

from app import catchup, erase
from app.ingest import LATE_NOTE, process_one
from app.models import Contact, Conversation, Message, Setting, WebhookEvent, utcnow

PAGE, GUEST = "111000", "9000001234"


class Meta:
    def __init__(self):
        self.threads, self.error, self.calls = {}, None, []

    def add(self, mid, text, ago, out=False, guest=GUEST):
        """ago: phút trước."""
        a, b = (PAGE, guest) if out else (guest, PAGE)
        self.threads.setdefault(guest, []).append({
            "id": mid, "message": text, "from": {"id": a}, "to": {"data": [{"id": b}]},
            "created_time": (utcnow() - timedelta(minutes=ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")})

    def __call__(self, request):
        self.calls.append((request.method, request.url.path))
        assert request.headers["authorization"] == "Bearer page-token" and "page-token" not in str(request.url)
        if self.error:
            return httpx.Response(400, json={"error": {"code": self.error, "message": "bí mật"}})
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"data": [
            {"id": f"t_{g}", "updated_time": max(m["created_time"] for m in ms), "messages": {"data": ms[::-1]}}
            for g, ms in self.threads.items()]})


@pytest.fixture
def meta():
    return Meta()


def catch(app, meta):
    state = app.state
    state.settings.catchup_minutes = 5
    catchup.Catchup(state.sessions, state.settings, httpx.Client(transport=httpx.MockTransport(meta))).step()
    while process_one(state.sessions, 0, state.settings.encryption_key):
        pass


def mark(app):
    with app.state.sessions() as session:
        row = session.get(Setting, "doc_bu:1")
        return row.value if row else None


def test_missed_message_is_answered_once(shop, client, meta):  # noqa: F811
    meta.add("m_1", "Chị muốn mở shop", 10)
    catch(shop, meta)
    work(shop, Bot())
    assert [m.text for m in every(shop, Message) if m.direction == "in"] == ["Chị muốn mở shop"]
    assert len(shop.state.sender.sent) == 1
    say(shop, client, "Chị muốn mở shop", mid="m_1")  # Meta gửi lại webhook muộn
    catch(shop, meta)
    work(shop, Bot())
    assert len(shop.state.sender.sent) == 1 and len(every(shop, Contact)) == 1


def test_known_messages_are_not_doubled_even_with_other_ids(shop, client, meta):  # noqa: F811
    say(shop, client, "Chào em", mid="hook_1", ago=600)
    meta.add("graph_1", "Chào em", 10)
    meta.add("graph_2", "Chào em", 5)  # khách nhắn lại đúng câu đó: là tin khác
    catch(shop, meta)
    assert [m.mid for m in every(shop, Message)] == ["hook_1", "graph_2"]


def test_old_message_waits_for_a_person(shop, client, meta):  # noqa: F811
    meta.add("m_1", "Chị muốn mở shop", 180)
    catch(shop, meta)
    work(shop, Bot())
    conversation = one(shop, Conversation)
    assert conversation.needs_human and conversation.note == LATE_NOTE and shop.state.sender.sent == []


def test_staff_reply_during_the_outage_is_respected(shop, client, meta):  # noqa: F811
    meta.add("m_1", "Chị muốn mở shop", 180)
    meta.add("m_2", "Chào chị, em là Lan", 170, out=True)
    meta.add("m_3", "Chị ở đây", 20, guest="77")
    meta.add("m_4", "Em gọi chị nhé", 15, out=True, guest="77")
    catch(shop, meta)
    work(shop, Bot())
    assert shop.state.sender.sent == [] and not any(c.needs_human for c in every(shop, Conversation))
    assert all(c.facts.get("flow_off") == "nhan_vien" for c in every(shop, Contact))


def test_stop_and_phone_in_missed_messages_still_count(shop, client, meta):  # noqa: F811
    meta.add("m_1", "0912345678", 200)
    meta.add("m_2", "Dừng", 190)
    catch(shop, meta)
    contact = one(shop, Contact)
    assert contact.phone_enc and contact.opted_out_at


def test_message_without_words_goes_to_a_person(shop, client, meta):  # noqa: F811
    meta.add("m_1", "", 10)
    catch(shop, meta)
    assert one(shop, Message).text == catchup.NO_TEXT and one(shop, Conversation).needs_human


def test_button_tap_keeps_its_meaning(shop, client, meta):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    meta.add("m_1", "Gặp nhân viên Hi1", 3)
    catch(shop, meta)
    assert "NHAN_VIEN" in [m.payload for m in every(shop, Message)]


def test_erased_person_does_not_come_back(shop, client, meta):  # noqa: F811
    say(shop, client, "Chị muốn mở shop", mid="m_1", ago=600)
    meta.add("m_1b", "Tin cũ của chị", 9)
    with shop.state.sessions() as session:
        contact = session.get(Contact, 1)
        erase.erase(session, [contact], [contact], None, "xoa")
        session.commit()
    catch(shop, meta)
    assert len(every(shop, Contact)) == 1 and every(shop, Message) == []


def test_too_fresh_message_is_left_to_the_webhook(shop, client, meta):  # noqa: F811
    meta.add("m_1", "Vừa nhắn", 1)
    catch(shop, meta)
    assert every(shop, WebhookEvent) == []


def test_refusal_is_shown_and_the_mark_is_kept(shop, client, meta, caplog):  # noqa: F811
    catch(shop, meta)
    before = mark(shop)["at"]
    meta.error = 10
    with caplog.at_level(logging.INFO):
        catch(shop, meta)
    value = mark(shop)
    assert value["at"] == before and "mã 10" in value["error"] and "bí mật" not in caplog.text
    login(client, "ad@example.com")
    assert "Chưa đọc bù được" in client.get("/thiet-lap").text
    meta.error = None
    catch(shop, meta)
    assert "Đọc bù tin bị lỡ: đang chạy" in client.get("/thiet-lap").text


def test_long_gap_subscribes_again(shop, client, meta):  # noqa: F811
    catch(shop, meta)
    assert all(method == "GET" for method, _ in meta.calls)
    with shop.state.sessions() as session:
        row = session.get(Setting, "doc_bu:1")
        row.value = dict(row.value) | {"at": row.value["at"] - 7200}
        session.commit()
    catch(shop, meta)
    assert ("POST", "/v27.0/111000/subscribed_apps") in meta.calls


def test_count_only_writes_nothing(shop, client, meta):  # noqa: F811
    meta.add("m_1", "Chị muốn mở shop", 10)
    state = shop.state
    with httpx.Client(transport=httpx.MockTransport(meta)) as http:
        found = catchup.check_page(state.sessions, state.settings, http, 1, write=False)
    assert (found.read, found.missing) == (1, 1)
    assert every(shop, WebhookEvent) == [] and mark(shop) is None
