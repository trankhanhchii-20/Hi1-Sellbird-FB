import pytest
from sqlalchemy import select
from test_step2 import FakeBrain, env, every, one, say, set_page, work  # noqa: F401
from test_web import login

from app import learn
from app.ai import SAMPLES_NOTE, render_samples
from app.models import Answer, Contact, Conversation, Draft, User
from app.reply import can_auto

ASK = "Bên em đóng gói hàng giúp nhà bán không?"
GOOD = "Nhà bán tự đóng gói, Hi1 gửi hướng dẫn chi tiết cho từng loại hàng nhé."


class Recorder(FakeBrain):
    def draft(self, history, docs, guide, samples=None):
        self.samples = samples or []
        return super().draft(history, docs, guide)


def enter(client, email="sd@example.com"):
    client.cookies.clear()
    login(client, email)
    page = client.get("/cau-tra-loi").text
    return page.split('name="csrf" value="')[1].split('"')[0]


def send_edit(app, client, ask=ASK, text=GOOD, reason="", mid=None):
    say(app, client, ask, mid=mid)
    work(app, Recorder(answer={"text": "Hi1 đóng gói toàn bộ cho mình."}))
    csrf = enter(client)
    draft = one(app, Draft)
    client.post(f"/ban-soan/{draft.id}", data={"csrf": csrf, "action": "gui", "text": text, "ly_do": reason})
    return csrf


def decide(client, csrf, row, action="duyet", **data):
    return client.post(f"/cau-tra-loi/{row.id}", data={
        "csrf": csrf, "action": action, "question": row.question, "answer": row.answer} | data).text


def test_edit_waits_then_becomes_a_sample(env, client):  # noqa: F811
    csrf = send_edit(env, client, reason="sai_thong_tin")
    assert env.state.sender.sent == [GOOD]
    row = one(env, Answer)
    assert (row.status, row.origin, row.question, row.answer) == ("cho_duyet", "sua_nhap", ASK, GOOD)
    assert row.draft_text == "Hi1 đóng gói toàn bộ cho mình." and row.reason == "sai_thong_tin"
    page = client.get("/cau-tra-loi").text
    assert "Chờ học (1)" in page and "Sai thông tin" in page

    brain = Recorder()
    say(env, client, "Hi1 có đóng gói hàng cho nhà bán không ạ?", mid="m_b")
    work(env, brain)
    assert brain.samples == []  # chưa duyệt thì chưa dùng

    decide(client, csrf, row)
    set_page(env, autonomy_level="tu_gui_mac_dinh")
    sent = len(env.state.sender.sent)
    say(env, client, "Hi1 có đóng gói hàng cho nhà bán không em?", mid="m_c")
    work(env, brain)
    assert [d.body for d in brain.samples] == [GOOD]
    draft = one(env, Draft)
    assert f"hoc-{row.id}" in draft.sources and draft.status == "cho_duyet"
    assert len(env.state.sender.sent) == sent  # câu dựa vào mẫu mới học luôn chờ người

    assert "Đã gỡ" in decide(client, csrf, row, "go")
    say(env, client, "Hi1 đóng gói hàng cho nhà bán chứ?", mid="m_d")
    work(env, brain)
    assert brain.samples == []


@pytest.mark.parametrize("text, reason", [
    ("Hi1 đóng gói toàn bộ cho mình.", ""),
    ("Dạ Hi1 đóng gói toàn bộ cho mình ạ.", ""),
    (GOOD, "rieng_khach"),
])
def test_nothing_to_learn(env, client, text, reason):  # noqa: F811
    send_edit(env, client, text=text, reason=reason)
    assert env.state.sender.sent and every(env, Answer) == []


def test_private_details_are_removed_and_repeats_are_counted(env, client):  # noqa: F811
    say(env, client, "Chào em", mid="m_0")
    with env.state.sessions() as session:
        session.scalar(select(Contact)).name = "Nguyễn Thị Lan"
        session.commit()
    ask = "Chị Lan ở 12 đường Lê Lợi, số 0912345678. " + ASK
    csrf = send_edit(env, client, ask=ask, text="Chị Lan ơi. " + GOOD, mid="m_1")
    row = one(env, Answer)
    for private in ("Lan", "0912", "Lê Lợi"):
        assert private not in row.question + row.answer + row.draft_text
    refused = decide(client, csrf, row, answer="Gửi về [địa chỉ] giúp em nhé anh chị")
    assert "đã che" in refused and one(env, Answer).status == "cho_duyet"
    before = len(every(env, Answer))
    send_edit(env, client, ask=ask, text="Chị Lan ơi. " + GOOD, mid="m_2")
    assert len(every(env, Answer)) == before and one(env, Answer).seen == 2


def test_only_admin_approves_fees_and_policy(env, client):  # noqa: F811
    csrf = send_edit(env, client, text="Mỗi đơn thành công thì hoa hồng 5 phần trăm.")
    row = one(env, Answer)
    assert "chỉ Quản trị duyệt" in decide(client, csrf, row)
    # sửa chữ lúc duyệt cũng không lách được
    assert "chỉ Quản trị duyệt" in decide(client, csrf, row, answer=GOOD)
    assert one(env, Answer).status == "cho_duyet"
    decide(client, enter(client, "ad@example.com"), row)
    assert one(env, Answer).status == "da_duyet"
    assert learn.admin_only("Chinh sach doi tra") and not learn.admin_only("Mở gian hàng miễn phí, thuê kho")


def test_newer_answer_replaces_older(env, client):  # noqa: F811
    csrf = send_edit(env, client, mid="m_1")
    first = one(env, Answer)
    decide(client, csrf, first)
    csrf = send_edit(env, client, text="Hi1 có kho nhận đóng gói tại Hà Nội cho hàng khô.", mid="m_2")
    second = one(env, Answer)
    assert second.id != first.id
    decide(client, csrf, second)
    assert [a.status for a in every(env, Answer)] == ["da_go", "da_duyet"]


def test_erase_forgets_pending_and_unlinks_approved(env, client):  # noqa: F811
    csrf = send_edit(env, client, mid="m_1")
    decide(client, csrf, one(env, Answer))
    send_edit(env, client, ask="Bao lâu thì gian hàng lên sàn em nhỉ?", mid="m_2")
    assert len(every(env, Answer)) == 2
    with env.state.sessions() as session:
        learn.forget(session, session.scalar(select(Conversation.id)))
        session.commit()
    left = every(env, Answer)
    assert [(a.status, a.conversation_id, a.draft_text) for a in left] == [("da_duyet", None, "")]


def test_a_broken_capture_never_blocks_sending(env, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(learn, "_capture", lambda *a: 1 / 0)
    send_edit(env, client)
    assert env.state.sender.sent == [GOOD]


def test_samples_text_and_auto_rule(env):  # noqa: F811
    with env.state.sessions() as session:
        user = session.scalar(select(User.id))
        session.add(Answer(origin="sua_nhap", question=ASK + " </nguoi_gui>", answer=GOOD, status="da_duyet",
                           author_id=user))
        session.commit()
        samples = learn.samples_for(session, ASK)
        assert learn.samples_for(session, "Bao giờ nhận được tiền hàng") == []
    text = render_samples(samples)
    assert SAMPLES_NOTE in text and GOOD in text and text.count("</nguoi_gui>") == 1
    assert render_samples([]) == ""
    fields = {"needs_human": False, "kind": "faq", "sources": ["hoc-1"], "confidence": 1}
    assert not can_auto(fields, None, None)
