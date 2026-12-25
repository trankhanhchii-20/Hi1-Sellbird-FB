"""Lỗi tạm thời của Claude và Meta, yêu cầu xóa dữ liệu, cảnh báo worker, sao lưu."""

import os
import shutil
import subprocess
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

import anthropic
import httpx
import pytest
from sqlalchemy import select, text, update
from test_step2 import FakeBrain, Sender, env, every, one, reviewer, say, set_page, work  # noqa: F401
from test_step5 import answered
from test_step6 import Bot, Chat, shop  # noqa: F401
from test_web import login

from app import comments, erase, health, notify, outbox, reminders, reply, worker
from app.ai import AiTemporary, AiUnavailable, Brain
from app.meta.send import SendError, TemporarySendError, send_text
from app.models import (
    Comment,
    Contact,
    Conversation,
    Draft,
    Handoff,
    Job,
    Message,
    Page,
    Setting,
    WebhookEvent,
    utcnow,
)

TEMP = TemporarySendError("Meta từ chối (mã 4).")


class Flaky(Sender):
    """Lỗi tạm thời `fails` lần đầu rồi gửi được."""

    def __init__(self, fails, before=None):
        super().__init__()
        self.fails, self.calls, self.before = fails, 0, before

    def __call__(self, *args, **kwargs):
        self.calls += 1
        if self.before:
            self.before()
        if self.calls <= self.fails:
            raise TEMP
        return super().__call__(*args, **kwargs)


class Tired(Bot):
    """Claude quá tải `fails` lần đầu."""

    def __init__(self, fails, step="classify", **kwargs):
        super().__init__(**kwargs)
        self.fails, self.step = fails, step

    def _maybe(self, step):
        if step == self.step and self.fails:
            self.fails -= 1
            raise AiTemporary("Lỗi gọi Claude: OverloadedError")

    def classify(self, history, docs):
        self._maybe("classify")
        return super().classify(history, docs)

    def draft(self, history, docs, guide):
        self._maybe("draft")
        return super().draft(history, docs, guide)

    def sample(self, image, media_type, said):
        self._maybe("sample")
        return super().sample(image, media_type, said)


def soon(app):
    """Cho mọi việc đang chờ tới giờ chạy ngay."""
    with app.state.sessions() as session:
        session.execute(update(Job).where(Job.status == "pending").values(run_at=utcnow()))
        session.commit()


# --- Meta

def answer_with(status, body):
    return SimpleNamespace(post=lambda *a, **k: SimpleNamespace(status_code=status, json=lambda: body))


@pytest.mark.parametrize("code,subcode,temporary", [
    (4, None, True), (2, None, True), (613, None, True), (613, 2534040, True),
    (1, None, False), (4, 2018354, False), (613, 2018338, False), (10, 2018278, False), (551, None, False)])
def test_only_documented_retry_codes_are_temporary(code, subcode, temporary):
    client = answer_with(400, {"error": {"code": code, "error_subcode": subcode}})
    with pytest.raises(SendError) as caught:
        send_text("v27.0", "tok", "1", "Dạ", client)
    assert isinstance(caught.value, TemporarySendError) is temporary


@pytest.mark.parametrize("error,temporary", [
    (httpx.ConnectError("x"), True), (httpx.ConnectTimeout("x"), True),
    (httpx.ReadTimeout("x"), False), (httpx.RemoteProtocolError("x"), False)])
def test_unknown_outcome_is_never_resent(error, temporary):
    def post(*a, **k):
        raise error

    with pytest.raises(SendError) as caught:
        send_text("v27.0", "tok", "1", "Dạ", SimpleNamespace(post=post))
    assert isinstance(caught.value, TemporarySendError) is temporary


def approve(app, sender):
    return outbox.deliver(app.state.sessions, app.state.settings, one(app, Draft).id, user_id=reviewer(app),
                          sender=sender, text="Dạ chào chị")


def test_temporary_send_error_is_retried_once_it_clears(env, client):  # noqa: F811
    say(env, client, "Chào em")
    work(env, FakeBrain())
    env.state.sender = Flaky(2)
    assert approve(env, env.state.sender) == outbox.RETRYING
    work(env, FakeBrain())
    assert env.state.sender.calls == 1  # chưa tới giờ gửi lại
    for _ in range(3):
        soon(env)
        work(env, FakeBrain())
    assert env.state.sender.sent == ["Dạ chào chị"] and env.state.sender.calls == 3
    assert one(env, Draft).status == "da_gui" and one(env, Draft).reviewed_by == reviewer(env)
    assert not one(env, Conversation).needs_human


def test_send_retries_give_up_and_tell_staff(env, client):  # noqa: F811
    say(env, client, "Chào em")
    work(env, FakeBrain())
    env.state.sender = Flaky(99)
    approve(env, env.state.sender)
    for _ in range(6):
        soon(env)
        work(env, FakeBrain())
    assert env.state.sender.calls == 1 + len(outbox.RETRY_DELAYS)
    assert one(env, Draft).status == "loi_gui" and one(env, Conversation).needs_human


def test_stop_between_retries_wins(env, client):  # noqa: F811
    say(env, client, "Chào em", mid="a")
    work(env, FakeBrain())
    env.state.sender = Flaky(1)
    approve(env, env.state.sender)
    say(env, client, "Dừng", mid="b")
    soon(env)
    work(env, FakeBrain())
    assert env.state.sender.sent == [] and one(env, Draft).status == "thay_the"
    assert not one(env, Conversation).needs_human


def test_message_arriving_during_failed_send_cancels_the_retry(env, client):  # noqa: F811
    say(env, client, "Chào em", mid="a")
    work(env, FakeBrain())
    env.state.sender = Flaky(1, before=lambda: say(env, client, "khoan đã em", mid="b"))
    assert approve(env, env.state.sender) == outbox.SUPERSEDED
    assert [j.kind for j in every(env, Job) if j.status == "pending"] == ["tra_loi"]


def test_retry_refused_after_window_closes_is_flagged(env, client):  # noqa: F811
    say(env, client, "Chào em")
    work(env, FakeBrain())
    env.state.sender = Flaky(1)
    approve(env, env.state.sender)
    with env.state.sessions() as session:
        session.scalar(select(Conversation)).window_expires_at = utcnow()
        session.commit()
    soon(env)
    work(env, FakeBrain())
    assert env.state.sender.sent == [] and "24 giờ" in one(env, Conversation).note


def test_flow_question_survives_a_meta_outage(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.sender = Flaky(1)
    chat.start()
    assert not chat.one(Conversation).needs_human
    soon(shop)
    while reply.run_one(shop.state.sessions, shop.state.settings, chat.bot, chat.sender):
        pass
    assert len(chat.sender.sent) == 1 and "1 ảnh sản phẩm" in chat.sender.sent[0]


def test_handoff_is_kept_when_confirmation_fails(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    for payload in ("SP:dac_san", "ANH:bo_qua", "DKKD:co", "+84912345678"):
        chat.tap(payload, payload)
    chat.sender = Flaky(99)
    chat.tap("GIO:chieu_mai")
    assert chat.one(Handoff) and "chưa tới khách" in chat.one(Conversation).note


def test_private_reply_can_be_retried_by_hand(env):  # noqa: F811
    with env.state.sessions() as session:
        session.add(Comment(page_id=session.scalar(select(Page.id)), comment_id="c1", from_id="7", text="giá?"))
        session.commit()

    def busy(*a):
        raise TEMP

    args = (env.state.sessions, env.state.settings, 1, "Dạ", reviewer(env))
    assert "thử lại" in comments.reply(*args, sender=busy)
    assert one(env, Comment).status == "moi"
    assert comments.reply(*args, sender=lambda *a: ("", "m1")) == ""


# --- Claude

def status_error(status):
    request = httpx.Request("POST", "https://api.anthropic.com")
    return anthropic.APIStatusError("x", response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize("error,temporary", [
    (lambda: status_error(529), True), (lambda: status_error(429), True), (lambda: status_error(500), True),
    (lambda: anthropic.APITimeoutError(request=None), True),
    (lambda: status_error(400), False), (lambda: status_error(401), False)])
def test_claude_errors_are_sorted(env, error, temporary):  # noqa: F811
    def create(**kw):
        raise error()

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(AiUnavailable) as caught:
        Brain(env.state.settings, env.state.sessions, client).draft([("in", "chào")], [], "")
    assert isinstance(caught.value, AiTemporary) is temporary


@pytest.mark.parametrize("step", ["classify", "draft"])
def test_claude_outage_delays_the_draft(env, client, step):  # noqa: F811
    say(env, client, "Chào em")
    brain = Tired(2, step)
    work(env, brain)
    assert every(env, Draft) == [] and not one(env, Conversation).needs_human
    for _ in range(2):
        soon(env)
        work(env, brain)
    assert [d.status for d in every(env, Draft)] == ["cho_duyet"]


def test_long_claude_outage_goes_to_staff(env, client):  # noqa: F811
    say(env, client, "Chào em")
    brain = Tired(99)
    for _ in range(6):
        soon(env)
        work(env, brain)
    assert brain.fails == 99 - 1 - len(reply.AI_RETRY_DELAYS)
    assert "Claude" in one(env, Conversation).note and one(env, Conversation).needs_human
    assert one(env, Job).status == "done"


def test_message_during_claude_outage_leaves_one_job(env, client):  # noqa: F811
    say(env, client, "Chào em", mid="a")

    class Late(Tired):
        def classify(self, history, docs):
            if self.fails:
                say(env, client, "chị bán chè", mid="b")
            return super().classify(history, docs)

    brain = Late(1)
    work(env, brain)
    soon(env)
    work(env, brain)
    assert [j.status for j in every(env, Job)] == ["done", "done"]
    assert [d.status for d in every(env, Draft)] == ["cho_duyet"]


def test_sample_waits_for_claude(shop, client):  # noqa: F811
    chat = Chat(shop, client, Tired(1, "sample", said={"mận": {"san_pham": "mận sấy"}}))
    chat.start()
    before = len(chat.sender.sent)
    chat.photo(caption="mận sấy")
    assert len(chat.sender.sent) == before and "anh" not in chat.one(Contact).facts
    soon(shop)
    while reply.run_one(shop.state.sessions, shop.state.settings, chat.bot, chat.sender,
                        lambda url: (b"anh", "image/jpeg")):
        pass
    assert "BẢN XEM TRƯỚC" in chat.sender.sent[-1]


# --- Yêu cầu xóa dữ liệu

def test_erase_request_reaches_admin_even_after_stop(env, client):  # noqa: F811
    say(env, client, "Dừng", mid="a")
    say(env, client, "xóa dữ liệu của tôi", mid="b")
    say(env, client, "alo", mid="c")
    brain = FakeBrain()
    work(env, brain)
    conversation = one(env, Conversation)
    assert conversation.needs_human and "xóa dữ liệu" in conversation.note
    assert brain.seen == [] and every(env, Draft) == []
    say(env, client, "Dạ em đã ghi nhận", mid="echo", is_echo=True)  # nhân viên trả lời: yêu cầu vẫn còn
    assert one(env, Conversation).needs_human
    for email, open_after in (("sd@example.com", True), ("ad@example.com", False)):
        login(client, email)
        token = client.get("/").text.split('name="csrf" value="')[1].split('"')[0]
        client.post("/hoi-thoai/1", data={"action": "xong", "csrf": token})
        assert one(env, Conversation).needs_human is open_after


def test_erase_request_silences_flow_and_reminders(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    count = len(chat.sender.sent)
    chat.type("xóa thông tin của chị đi")
    say(shop, client, "Dạ vâng", mid="echo", is_echo=True)
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), chat.sender)
    assert len(chat.sender.sent) == count


def test_paused_page_reminder_waits_for_staff(shop, client):  # noqa: F811
    chat = Chat(shop, client)
    chat.start()
    chat.tap("SP:dac_san")
    set_page(shop, auto_send_paused=True)
    count = len(chat.sender.sent)
    reminders.run(shop.state.sessions, shop.state.settings, utcnow() + timedelta(hours=21), chat.sender)
    assert len(chat.sender.sent) == count and chat.one(Conversation).needs_human
    assert [d.kind for d in every(shop, Draft)][-1] == "nhac"


def test_erase_clears_failed_events_and_survives_old_key(env, client):  # noqa: F811
    answered(env, client)
    with env.state.sessions() as session:
        for psid in ("9000001234", "khac"):
            session.add(WebhookEvent(dedupe_key=psid, fb_page_id="111000", status="failed",
                                     payload={"sender": {"id": psid}, "message": {"text": "riêng tư"}}))
        page_id = session.scalar(select(Page.id))
        session.add(Contact(page_id=page_id, psid="cu", phone_enc="khoa-cu-khong-giai-duoc"))
        session.commit()
    later = utcnow() + timedelta(days=366)
    with env.state.sessions() as session:
        contact = session.scalar(select(Contact).where(Contact.psid == "9000001234"))
        erase.erase(session, [contact], erase.same_person(session, contact, env.state.settings.encryption_key),
                    None, "xoa_du_lieu")
        session.commit()
    left = {e.dedupe_key: e.payload for e in every(env, WebhookEvent) if e.status == "failed"}
    assert left["9000001234"] is None and left["khac"]
    assert erase.run_retention(env.state.sessions, env.state.settings, later) == 1  # liên hệ khóa cũ


# --- Worker

def test_problems_and_recovery_are_reported_once(env, client):  # noqa: F811
    sessions, told = env.state.sessions, []
    env.state.settings.alert_emails = "it@example.com"
    dog = health.Watchdog(sessions, env.state.settings, send=lambda s, t: told.append(t) or True)
    assert client.get("/healthz/worker").status_code == 503
    dog.step()
    dog.step()
    assert len(told) == 1 and "Worker không chạy" in told[0]
    dog.step(time.time() + health.REPEAT + 1)
    assert len(told) == 2
    health.beat(sessions)
    dog.step()
    dog.step()
    assert len(told) == 3 and "bình thường" in told[2]
    assert client.get("/healthz/worker").json() == {"ok": True}


def test_unsent_alert_is_tried_again(env):  # noqa: F811
    env.state.settings.alert_emails = "it@example.com"
    tries = []
    dog = health.Watchdog(env.state.sessions, env.state.settings, send=lambda s, t: bool(tries.append(t)))
    dog.step()
    dog.step()
    assert len(tries) == 2


def test_every_kind_of_problem_is_seen(env, client):  # noqa: F811
    sessions = env.state.sessions
    health.beat(sessions, errors=health.MAX_ERRORS)
    old = utcnow() - timedelta(hours=1)
    with sessions() as session:
        session.add(WebhookEvent(dedupe_key="a", fb_page_id="1", received_at=old))
        session.add(WebhookEvent(dedupe_key="b", fb_page_id="1", status="failed"))
        session.add(Job(kind="lay_lead", status="failed"))
        session.add(Setting(key="backup", value={"at": time.time() - health.BACKUP_LATE - 1}))
        session.commit()
        assert len(health.problems(session)) == 5
    login(client)
    assert "lỗi liên tục" in client.get("/").text


def test_database_down_is_a_problem():
    from app.db import make_sessionmaker
    assert health.check(make_sessionmaker("postgresql+psycopg://x@127.0.0.1:1/x")) == ["Không đọc được cơ sở dữ liệu."]


def test_loop_counts_errors_and_one_bad_chore_stops_nothing(env, client, monkeypatch):  # noqa: F811
    sessions, ran = env.state.sessions, []

    def boom(*a, **k):
        raise RuntimeError

    loop = worker.Loop(sessions, env.state.settings, FakeBrain())
    monkeypatch.setattr(worker.reminders, "run", boom)
    monkeypatch.setattr(worker.erase, "run_retention", lambda *a: ran.append(1))
    loop.step()
    assert ran == [1] and (loop.errors, loop.bad_chores) == (0, 1)
    monkeypatch.setattr(worker, "process_one", boom)
    for _ in range(health.MAX_ERRORS):
        loop.next_beat = 0
        loop.step()
    assert health.check(sessions) == ["Worker đang lỗi liên tục."]


def test_alert_channels():
    settings = SimpleNamespace(zalo_bot_token="t", alert_zalo_chat_ids="1, 2", alert_emails="a@b.vn")
    seen = []
    assert notify.alert(settings, "x", zalo=lambda t, c, m: seen.append(c) or False,
                        email=lambda s, sub, body, to: seen.append(to) or True)
    assert seen == ["1", "2", "a@b.vn"]


# --- Sao lưu

def test_backup_restore_and_erase_again(env, client, database_url, tmp_path):  # noqa: F811
    pgserver = pytest.importorskip("pgserver")
    tools = Path(pgserver.__file__).parent / "pginstall" / "bin"
    if not shutil.which("openssl") or not (tools / "pg_dump").exists():
        pytest.skip("thiếu openssl hoặc pg_dump")
    answered(env, client, text="chị bán chè bí mật")
    parts = urlsplit(database_url.replace("+psycopg", ""))
    base = os.environ | {
        "PATH": f"{tools}:{os.environ['PATH']}", "PGUSER": unquote(parts.username or ""),
        "PGHOST": unquote(parse_qs(parts.query).get("host", [parts.hostname or ""])[0]),
        "PGPORT": str(parts.port or 5432), "BACKUP_PASSPHRASE": "mat-khau-thu", "BACKUP_DIR": str(tmp_path)}
    script = str(Path(__file__).parent.parent / "deploy" / "backup.sh")

    def run(*args, **extra):
        return subprocess.run(["bash", script, *args], env=base | extra, capture_output=True, text=True)

    source = parts.path.strip("/")
    first = run("now", PGDATABASE=source)
    assert first.returncode == 0, first.stderr
    dump = next(tmp_path.glob("hi1-*.dump.enc"))
    assert b"PGDMP" not in dump.read_bytes()[:64] and oct(dump.stat().st_mode)[-3:] == "600"
    assert "Sao lưu" not in str(health.check(env.state.sessions))

    # Người này được xóa sau khi đã sao lưu; danh sách da-xoa.csv ghi lại điều đó.
    with env.state.sessions() as session:
        contact = session.scalar(select(Contact))
        erase.erase(session, [contact], [contact], None, "xoa_du_lieu")
        session.commit()
    time.sleep(1.1)  # tên tệp tính đến giây
    assert run("now", PGDATABASE=source).returncode == 0

    engine = env.state.sessions.kw["bind"]
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("DROP DATABASE IF EXISTS khoi_phuc"))
        connection.execute(text("CREATE DATABASE khoi_phuc"))
    assert run("restore", str(dump), PGDATABASE="khoi_phuc", BACKUP_PASSPHRASE="sai").returncode != 0
    restored = run("restore", str(dump), PGDATABASE="khoi_phuc")
    assert restored.returncode == 0, restored.stderr
    from app.db import make_sessionmaker
    sessions = make_sessionmaker(engine.url.set(database="khoi_phuc").render_as_string(hide_password=False))
    with sessions() as session:
        assert session.scalar(select(Message.text).where(Message.direction == "in")) == "chị bán chè bí mật"
    lines = (tmp_path / "da-xoa.csv").read_text().splitlines()
    wrong_person = [f"{lines[0].split(',')[0]},1"]
    assert erase.erase_again(sessions, env.state.settings, wrong_person) == 0
    assert erase.erase_again(sessions, env.state.settings, ["rác", *lines]) == 1
    with sessions() as session:
        assert session.scalar(select(Message)) is None and session.scalar(select(Contact)).erased_at
    sessions.kw["bind"].dispose()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("DROP DATABASE khoi_phuc"))
