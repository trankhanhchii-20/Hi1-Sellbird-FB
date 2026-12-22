from datetime import timedelta

from sqlalchemy import select
from test_step2 import FakeBrain, env, every, one, say, work  # noqa: F401
from test_web import login

from app import erase, hub, outbox, reminders
from app.ai import offer_line
from app.config import Settings
from app.models import Consent, Contact, Conversation, Draft, Message, OptOut, User, utcnow
from app.reply import stage_guide
from app.textutil import needs_human_topic


def uid(app):
    with app.state.sessions() as session:
        return session.scalar(select(User.id).where(User.email == "sd@example.com"))


def answered(app, client, text="chị bán chè, sđt 0912345678", ago=21 * 3600):
    """Nhà bán nhắn, nhân viên trả lời, rồi im lặng."""
    say(app, client, text, mid="a", ago=ago)
    work(app, FakeBrain({"san_pham": "chè"}))
    assert outbox.deliver(app.state.sessions, app.state.settings, one(app, Draft).id, user_id=uid(app),
                          sender=app.state.sender) == ""


def run(app, **later):
    reminders.run(app.state.sessions, app.state.settings, utcnow() + timedelta(**later))


def reminder_drafts(app):
    return [d for d in every(app, Draft) if d.kind == "nhac"]


def test_one_reminder_draft_waits_for_approval(env, client):
    answered(env, client)
    run(env)
    run(env)
    assert [d.status for d in reminder_drafts(env)] == ["cho_duyet"]
    assert len(env.state.sender.sent) == 1  # tin nhắc chưa được gửi
    assert one(env, Conversation).needs_human


def test_no_reminder_too_early_or_when_unanswered(env, client):
    answered(env, client, ago=3600)
    run(env)
    say(env, client, "alo", mid="b", ago=0)
    run(env, hours=21)
    assert reminder_drafts(env) == []


def test_expired_reminder_dropped_and_call_task_needs_consent(env, client):
    answered(env, client)
    run(env)
    run(env, hours=4)
    assert reminder_drafts(env)[0].status == "thay_the"
    assert one(env, Contact).call_task_at is None and not one(env, Conversation).needs_human
    login(client)
    html = client.get("/?hoi_thoai=1").text
    assert "0912345678" not in html.split("<section>")[1].split('class="msg')[0]
    token = html.split('name="csrf" value="')[1].split('"')[0]
    client.post("/hoi-thoai/1", data={"action": "dong_y_goi", "csrf": token})
    assert len(every(env, Consent)) == 1
    assert "SĐT: <b>0912345678" in client.get("/?hoi_thoai=1").text
    run(env, hours=4)
    assert one(env, Contact).call_task_at and "gọi điện" in one(env, Conversation).note


def test_admin_erases_personal_data_and_counts_stay(env, client):
    answered(env, client)
    say(env, client, "Dừng", mid="stop")
    with env.state.sessions() as session:
        before = hub.compute(session, env.state.settings.encryption_key)
    login(client)
    token = client.get("/").text.split('name="csrf" value="')[1].split('"')[0]
    url = f"/lien-he/{one(env, Contact).id}/xoa"
    assert client.post(url, data={"csrf": token, "xac_nhan": "co"}).status_code == 403
    login(client, "ad@example.com")
    token = client.get("/").text.split('name="csrf" value="')[1].split('"')[0]
    client.post(url, data={"csrf": token})
    assert every(env, Message)  # chưa tích xác nhận
    client.post(url, data={"csrf": token, "xac_nhan": "co"})
    contact = one(env, Contact)
    assert every(env, Message) == [] and every(env, Draft) == []
    assert (contact.phone_enc, contact.facts, contact.psid) == (None, {}, f"xoa:{contact.id}")
    assert one(env, OptOut).phrase == ""
    with env.state.sessions() as session:
        assert hub.compute(session, env.state.settings.encryption_key) == before
    # Người đã Dừng nhắn lại sau khi xóa: vẫn không nhắn họ.
    say(env, client, "chào em", mid="again")
    assert one(env, Contact).opted_out_at
    work(env, FakeBrain())
    assert every(env, Draft) == []


def test_retention_erases_only_stale_contacts(env, client):
    answered(env, client)
    assert erase.run_retention(env.state.sessions, env.state.settings) == 0
    assert erase.run_retention(env.state.sessions, env.state.settings, utcnow() + timedelta(days=366)) == 1
    assert one(env, Contact).erased_at and every(env, Message) == []
    env.state.settings.retention_days = 0
    assert erase.run_retention(env.state.sessions, env.state.settings, utcnow() + timedelta(days=999)) == 0


def test_erase_requests_go_to_a_person():
    for text in ["xóa dữ liệu của chị đi", "gỡ số điện thoại của tôi", "em xoa thong tin giup chi"]:
        assert needs_human_topic(text), text


def test_no_offer_is_promised_until_confirmed():
    assert Settings.model_fields["offer_text"].default == ""
    path = "playbooks/pheu-nha-ban.yaml"
    for stage in ("moi", "dang_tu_van", "du_dieu_kien", "muon_mo_shop"):
        guide = stage_guide(path, stage)
        assert guide and "uu_dai" not in guide and "ưu đãi" not in guide.lower()
    assert "quà thử" in stage_guide(path, "dang_tu_van", "quà thử")
    assert "Chưa có ưu đãi" in offer_line("  ") and "quà thử" in offer_line("quà thử")
