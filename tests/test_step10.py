"""Agent tự nhắn riêng người bình luận, và câu hẹn gửi ngay khi phải chờ nhân viên."""

import time
from datetime import timedelta

import pytest
from sqlalchemy import select
from test_step2 import Sender, env, every, one, say, set_page  # noqa: F401
from test_step4 import Private, change, comment, user_id
from test_step6 import Bot, Chat, shop  # noqa: F401
from test_step8 import soon
from test_web import login

from app import comments, erase, reply
from app.ai import AiTemporary, AiUnavailable, CommentIntent
from app.meta.send import SendError, TemporarySendError
from app.models import AuditLog, Comment, Contact, Conversation, Draft, Job, Message, OptOut, Page, utcnow


class Reader(Bot):
    """Đọc bình luận theo kết quả định sẵn; `fails` lần đầu thì Claude quá tải."""

    def __init__(self, muon_ban="co", tieu_cuc=False, confidence=0.95, fails=0, error=None, during=None, **kwargs):
        super().__init__(**kwargs)
        self.intent = CommentIntent(muon_ban=muon_ban, tieu_cuc=tieu_cuc, confidence=confidence, reason="")
        self.fails, self.failure, self.during, self.read = fails, error, during, []

    def read_comment(self, text):
        self.read.append(text)
        if self.during:
            self.during()
        if self.failure:
            raise self.failure
        if len(self.read) <= self.fails:
            raise AiTemporary("Claude quá tải.")
        return self.intent


class Broken(Private):
    def __init__(self, *errors):
        super().__init__()
        self.errors, self.calls = list(errors), 0

    def __call__(self, *args):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return super().__call__(*args)


@pytest.fixture
def on(shop):  # noqa: F811
    set_page(shop, auto_comment=True)
    return shop


def run(app, brain, private):
    while reply.run_one(app.state.sessions, app.state.settings, brain, app.state.sender, private_sender=private):
        pass


def test_seller_comment_gets_one_automated_message(on, client):
    comment(on, client)
    comment(on, client)  # Meta gửi lặp
    private = Private()
    run(on, Reader(), private)
    assert len(private.sent) == 1 and private.sent[0][0] == "111000_1"
    assert "trợ lý tự động" in private.sent[0][1] and "Dừng" in private.sent[0][1]
    assert one(on, Comment).status == "da_gui" and one(on, Message).sent_by == "agent"
    log = one(on, AuditLog)
    assert log.action == "tu_nhan_binh_luan" and log.user_id is None
    comment(on, client, cid="111000_2")  # cùng người, bình luận khác
    run(on, Reader(), private)
    assert len(private.sent) == 1 and one(on, Comment).status == "moi" and one(on, Comment).error


@pytest.mark.parametrize("brain, note", [
    (Reader("khong"), "Không giống"), (Reader("khong_ro"), "Không chắc"), (Reader(confidence=0.5), "Không chắc"),
    (Reader(tieu_cuc=True), "bực"), (Reader(error=AiUnavailable("Đã hết hạn mức.")), "hạn mức")])
def test_anything_unsure_is_left_to_staff(on, client, brain, note):
    comment(on, client)
    private = Private()
    run(on, brain, private)
    assert private.sent == [] and one(on, Comment).status == "moi" and note in one(on, Comment).error
    login(client, "sd@example.com")
    assert one(on, Comment).error in client.get("/binh-luan").text


@pytest.mark.parametrize("text", ["", "đừng nhắn nữa", "xóa dữ liệu của tôi"])
def test_empty_or_refusing_comment_never_reaches_claude(on, client, text):
    comment(on, client, message=text)
    brain, private = Reader(), Private()
    run(on, brain, private)
    assert brain.read == [] and private.sent == [] and one(on, Comment).error


def test_off_by_default_and_when_paused(shop, client):  # noqa: F811
    brain, private = Reader(), Private()
    comment(shop, client)
    run(shop, brain, private)
    assert every(shop, Job) == []
    set_page(shop, auto_comment=True, auto_send_paused=True)
    comment(shop, client, cid="111000_2")
    run(shop, brain, private)
    assert brain.read == [] and private.sent == [] and one(shop, Comment).status == "moi"


def test_known_people_are_skipped(on, client):
    say(on, client, "alo", mid="cu")
    with on.state.sessions() as session:
        session.add(OptOut(page_id=1, psid="888", phrase="dừng"))
        session.commit()
    comment(on, client, author="9000001234")  # đã có hội thoại
    comment(on, client, cid="111000_2", author="888")  # đã nhắn Dừng
    private = Private()
    run(on, Reader(), private)
    first, second = every(on, Comment)
    assert private.sent == [] and "hội thoại" in first.error and second.status == "bo_qua"


def test_opt_out_is_remembered_through_an_earlier_comment(on, client):
    comment(on, client)
    private = Private(psid="9000001234")  # ID nhắn tin khác ID bình luận
    run(on, Reader(), private)
    say(on, client, "Dừng", mid="stop")
    assert one(on, Contact).opted_out_at
    comment(on, client, cid="111000_2")
    run(on, Reader(), private)
    assert len(private.sent) == 1 and one(on, Comment).status == "bo_qua"
    args = (on.state.sessions, on.state.settings, one(on, Comment).id, "x", user_id(on))
    assert comments.reply(*args, sender=private) and len(private.sent) == 1  # nhân viên bấm cũng không gửi


def test_older_than_seven_days_is_not_messaged(on, client):
    comment(on, client, ago=8 * 86400)
    private = Private()
    run(on, Reader(), private)
    assert private.sent == []


def test_temporary_errors_are_retried_then_left_to_staff(on, client):
    comment(on, client)
    brain, private = Reader(fails=1), Broken(TemporarySendError("Meta bận."))
    run(on, brain, private)
    assert private.calls == 0 and one(on, Job).status == "pending"
    soon(on)
    run(on, brain, private)
    assert private.calls == 1 and one(on, Comment).status == "moi"
    soon(on)
    run(on, brain, private)
    assert len(private.sent) == 1 and one(on, Comment).status == "da_gui"

    comment(on, client, cid="111000_2", author="778")
    tired = Reader(fails=99)
    for _ in range(6):
        run(on, tired, private)
        soon(on)
    assert len(tired.read) == 4 and one(on, Job).status == "done"
    assert one(on, Comment).status == "moi" and "chưa nhắn được" in one(on, Comment).error


def test_unknown_outcome_is_never_resent(on, client):
    comment(on, client)
    private = Broken(SendError("Không rõ tin đã tới chưa."))
    for _ in range(3):
        run(on, Reader(), private)
        soon(on)
    assert private.calls == 1 and one(on, Comment).status == "loi_gui"


def test_crash_while_sending_is_never_resent(on, client):
    comment(on, client)
    with on.state.sessions() as session:
        session.get(Comment, 1).status = "dang_gui"
        session.get(Job, 1).attempts = 1
        session.commit()
    private = Private()
    run(on, Reader(), private)
    assert private.sent == [] and one(on, Comment).status == "loi_gui" and "Kiểm trên Page" in one(on, Comment).error


def test_staff_or_pause_during_reading_wins(on, client):
    private = Private()
    comment(on, client)
    run(on, Reader(during=lambda: comments.reply(
        on.state.sessions, on.state.settings, 1, "Dạ em chào chị", user_id(on), private)), private)
    assert [text for _, text in private.sent] == ["Dạ em chào chị"]
    comment(on, client, cid="111000_2", author="778")
    run(on, Reader(during=lambda: set_page(on, auto_send_paused=True)), private)
    assert len(private.sent) == 1


@pytest.mark.parametrize("early", [True, False])
def test_agent_continues_when_commenter_answers(on, client, early):
    """Echo về trước hay sau khi ghi lại tin đã gửi đều không được coi là nhân viên nhắn tay."""
    text = on.state.settings.comment_auto_text
    chat = Chat(on, client, Reader(said={"chè": {"san_pham": "chè"}}))

    def echo():
        say(on, client, text, mid="m_priv_1", is_echo=True)

    class Meta(Private):
        def __call__(self, *args):
            result = super().__call__(*args)
            if early:
                echo()
            return result

    comment(on, client)
    private = Meta(psid="9000001234")
    run(on, chat.bot, private)
    if not early:
        echo()
    assert len(private.sent) == 1 and one(on, Comment).status == "da_gui"
    assert len(every(on, Contact)) == 1 and len(every(on, Message)) == 1
    assert "flow_off" not in (one(on, Contact).facts or {})
    assert "ảnh" in chat.type("chị bán chè")  # đi tiếp phễu, không hỏi lại sản phẩm


def test_real_staff_echo_still_stops_the_flow(on, client):
    chat = Chat(on, client)
    chat.start()
    say(on, client, "Chào chị, em là Lan ở Hi1", mid="tay", is_echo=True)
    assert one(on, Contact).facts["flow_off"]


# --- Câu hẹn

FEE = {"phí": {"la_cau_hoi": True, "needs_human": True}}


def test_first_message_fee_question_gets_greeting_and_promise(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot(FEE))
    said = chat.type("phí bao nhiêu em?")
    assert len(chat.sender.sent) == 1 and "trợ lý" in said and "ghi nhận câu hỏi" in said
    assert one(shop, Conversation).needs_human
    assert [d.status for d in every(shop, Draft) if d.kind == "ai"] == ["cho_duyet"]
    chat.type("phí sao em ơi?")
    assert len(chat.sender.sent) == 1  # mỗi giờ một lần
    with shop.state.sessions() as session:
        session.scalar(select(Conversation)).held_at = utcnow() - timedelta(hours=2)
        session.commit()
    assert "ghi nhận" in chat.type("vậy phí bao nhiêu?") and len(chat.sender.sent) == 2
    assert "em chào" not in chat.sender.sent[-1].lower()


def test_no_promise_when_staff_took_over_or_flow_is_off(shop, client):  # noqa: F811
    chat = Chat(shop, client, Bot(FEE))
    chat.start()
    chat.event(postback={"mid": "menu", "title": "Gặp nhân viên Hi1", "payload": "NHAN_VIEN"})
    count = len(chat.sender.sent)
    chat.type("phí bao nhiêu em?")
    assert len(chat.sender.sent) == count
    set_page(shop, auto_flow=False)
    say(shop, client, "phí bao nhiêu", mid="khac")
    reply.run_one(shop.state.sessions, shop.state.settings, Bot(FEE), chat.sender)
    assert len(chat.sender.sent) == count


# --- Thiết lập, xóa dữ liệu

def test_only_admin_turns_it_on(env, client):  # noqa: F811
    login(client, "sd@example.com")
    data = {"action": "luu", "level": "duyet_tat_ca", "auto_comment": "co", "csrf": "x"}
    assert client.post("/thiet-lap/1", data=data).status_code == 403
    client.cookies.clear()
    login(client, "ad@example.com")
    data["csrf"] = client.get("/thiet-lap").text.split('name="csrf" value="')[1].split('"')[0]
    client.post("/thiet-lap/1", data=data)
    assert one(env, Page).auto_comment and not one(env, Page).auto_flow
    client.post("/thiet-lap/1", data=data | {"auto_comment": ""})
    assert not one(env, Page).auto_comment


def test_erasure_clears_the_sent_text(on, client):
    comment(on, client)
    run(on, Reader(), Private())
    assert one(on, Comment).reply_text
    with on.state.sessions() as session:
        erase._wipe_comment(session.get(Comment, 1))
        session.commit()
    assert one(on, Comment).reply_text == "" and one(on, Comment).text == ""


def test_deleted_or_edited_comment_events_start_nothing(on, client):
    change(on, client, "feed", {"item": "comment", "verb": "edited", "comment_id": "111000_1", "message": "x",
                                "from": {"id": "7"}, "created_time": int(time.time())})
    assert every(on, Job) == []
