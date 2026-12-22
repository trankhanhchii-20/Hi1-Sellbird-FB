import csv
import json
import time
from datetime import timedelta
from types import SimpleNamespace

from conftest import post_webhook
from sqlalchemy import select
from test_step2 import FakeBrain, env, every, one, say, work  # noqa: F401
from test_web import login

from app import comments, faq_import, hub, knowledge, leads
from app.ingest import process_one
from app.models import Comment, Contact, Job, Message, StageEvent, User, utcnow


def change(app, client, field, value):
    post_webhook(client, {"object": "page", "entry": [{"id": "111000", "changes": [
        {"field": field, "value": value}]}]})
    while process_one(app.state.sessions, 0, app.state.settings.encryption_key):
        pass


def comment(app, client, cid="111000_1", author="777", ago=60, **extra):
    change(app, client, "feed", {"item": "comment", "verb": "add", "comment_id": cid, "post_id": "111000_9",
                                 "from": {"id": author, "name": "Chị Thử"}, "message": "mở shop sao em",
                                 "created_time": int(time.time() - ago)} | extra)


def user_id(app):
    with app.state.sessions() as session:
        return session.scalar(select(User.id).where(User.email == "sd@example.com"))


class Private:
    def __init__(self, psid="9100"):
        self.sent, self.psid = [], psid

    def __call__(self, version, token, comment_id, text):
        self.sent.append((comment_id, text))
        return self.psid, f"m_priv_{len(self.sent)}"


def test_only_new_comments_from_others_are_kept(env, client):
    comment(env, client)
    comment(env, client)  # Meta gửi lặp
    comment(env, client, cid="111000_2", author="111000")  # chính Page
    change(env, client, "feed", {"item": "reaction", "verb": "add", "comment_id": "x"})
    assert [c.comment_id for c in every(env, Comment)] == ["111000_1"]


def test_private_reply_once_then_links_contact(env, client):
    comment(env, client)
    sender, pk, uid = Private(), one(env, Comment).id, user_id(env)
    args = (env.state.sessions, env.state.settings, pk, "Dạ em chào chị", uid)
    assert comments.reply(*args, sender=sender) == ""
    assert comments.reply(*args, sender=sender) != "" and len(sender.sent) == 1
    contact = one(env, Contact)
    assert (contact.psid, contact.first_source, contact.name) == ("9100", "comment", "Chị Thử")
    assert one(env, Message).direction == "out"


def test_old_comment_is_refused(env, client):
    comment(env, client, ago=8 * 86400)
    sender = Private()
    error = comments.reply(env.state.sessions, env.state.settings, one(env, Comment).id, "x",
                           user_id(env), sender=sender)
    assert "7 ngày" in error and not sender.sent


def test_lead_ads_become_phone_only_contacts(env, client):
    change(env, client, "leadgen", {"leadgen_id": "555", "page_id": "111000", "form_id": "f"})
    data = {"field_data": [{"name": "full_name", "values": ["Chủ Thử"]},
                           {"name": "phone_number", "values": ["+84912345678"]},
                           {"name": "san_pham", "values": ["mật ong"]}]}
    job = one(env, Job)
    leads.run_job(env.state.sessions, env.state.settings, job.id, job.payload, fetch=lambda *a: data)
    contact = one(env, Contact)
    assert (contact.first_source, contact.category, contact.name) == ("lead_ads", "nha_ban", "Chủ Thử")
    text = one(env, Message).text
    assert "mật ong" in text and "912345678" not in text
    login(client)
    assert "0912345678" in client.get("/?hoi_thoai=1").text


def test_failed_lead_fetch_is_retried(env, client):
    change(env, client, "leadgen", {"leadgen_id": "556"})

    def boom(*a):
        raise ValueError

    work_job = one(env, Job)
    leads.run_job(env.state.sessions, env.state.settings, work_job.id, work_job.payload, fetch=boom)
    assert one(env, Job).status == "pending" and every(env, Contact) == []


def test_counting_rules(env, client):
    say(env, client, "chị bán chè, sđt 0912345678", mid="a")
    work(env, FakeBrain({"san_pham": "chè"}))
    change(env, client, "leadgen", {"leadgen_id": "1"})
    job = [j for j in every(env, Job) if j.kind == "lay_lead"][0]
    leads.run_job(env.state.sessions, env.state.settings, job.id, job.payload, fetch=lambda *a: {
        "field_data": [{"name": "phone_number", "values": ["0912345678"]}]})
    with env.state.sessions() as session:
        first = session.scalar(select(Contact).order_by(Contact.id))
        session.add(StageEvent(contact_id=first.id, to_stage="muon_mo_shop", actor="x", at=utcnow()))
        session.commit()
        rows = hub.compute(session, env.state.settings.encryption_key)
    assert len(rows) == 1  # cùng SĐT chỉ đếm một người, nhảy cóc vẫn tính đủ
    assert [rows[0][f] for f in hub.FIELDS] == [1, 1, 1, 0, 0]
    assert (rows[0]["source"], rows[0]["cta_ref"]) == ("messenger", "organic")


def test_buyers_are_not_counted(env, client):
    say(env, client, "mua 1kg", mid="a")
    work(env, FakeBrain({"category": "nguoi_mua"}))
    with env.state.sessions() as session:
        assert hub.compute(session) == []


def test_hub_request_is_signed_and_vanished_rows_become_zero(env, client):
    say(env, client, "chị bán chè", mid="a")
    work(env, FakeBrain())
    settings = env.state.settings
    settings.hub_url, settings.sellbird_funnel_secret = "https://hub.test/", "s"
    calls = []

    def post(url, content, headers, timeout):
        calls.append((url, content, headers))
        return SimpleNamespace(status_code=200)

    assert hub.send(env.state.sessions, settings, post) == ""
    url, body, headers = calls[0]
    assert url == "https://hub.test/api/seller-funnel"
    stamp = int(headers["x-sellbird-signature"].split(",")[0][2:])
    assert headers["x-sellbird-signature"] == hub.signature("s", body, stamp)
    assert set(json.loads(body)["rows"][0]) == {"date", "cta_ref", "source", *hub.FIELDS}
    with env.state.sessions() as session:
        session.scalar(select(Contact)).category = "spam"
        session.commit()
    hub.send(env.state.sessions, settings, post)
    assert json.loads(calls[1][1])["rows"][0]["new_leads"] == 0
    settings.hub_send_hour = 0
    hub.maybe_send(env.state.sessions, settings, post)
    assert len(calls) == 2  # hôm nay đã gửi thành công


def test_hub_error_is_reported(env, client):
    settings = env.state.settings
    settings.hub_url, settings.sellbird_funnel_secret = "https://hub.test", "s"
    say(env, client, "chị bán chè", mid="a")
    work(env, FakeBrain())
    error = hub.send(env.state.sessions, settings, lambda *a, **k: SimpleNamespace(status_code=422))
    assert "422" in error and "ok_on" not in hub.state(env.state.sessions)


def test_screens_manual_opt_out_and_cta(env, client):
    comment(env, client)
    say(env, client, "chị bán chè", mid="a")
    login(client)
    html = client.get("/binh-luan").text
    token = html.split('name="csrf" value="')[1].split('"')[0]
    assert "Chị Thử" in html
    env.state.private_sender = Private()
    client.post(f"/binh-luan/{one(env, Comment).id}", data={"action": "gui", "text": "Dạ", "csrf": token})
    assert one(env, Comment).status == "da_gui"
    client.post("/so-lieu/ma-cta", data={"ref": "MoShop-OCOP", "csrf": token})
    assert "m.me/111000?ref=moshop-ocop" in client.get("/so-lieu").text
    assert "Mã gồm" in client.post("/so-lieu/ma-cta", data={"ref": "a b", "csrf": token}).text
    client.post("/hoi-thoai/1", data={"action": "tu_choi", "csrf": token})
    assert any(c.opted_out_at for c in every(env, Contact))


def test_faq_import_takes_only_approved_complete_rows(tmp_path):
    header = ["mã", "chủ đề", "câu hỏi khách hay hỏi", "cách khách khác hỏi cùng ý", "câu trả lời đề xuất",
              "người duyệt", "hạn hiệu lực", "được tự gửi (có/không)", "từ khóa"]
    good = ["CH-001", "ho_so", 'Mở shop: "sao"?', "đăng ký", "Dạ mình gửi em tên sản phẩm ạ.", "An", "",
            "có", "mở shop"]
    table = tmp_path / "t.csv"
    with table.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows([header, good, ["CH-002", *good[1:5], "", *good[6:]],
                                      ["CH-003", *good[1:4], "[CẦN XÁC NHẬN]", *good[5:]],
                                      ["CH-004", "la", *good[2:]]])
    written, skipped = faq_import.run(table, tmp_path)
    assert written == ["ch-001"] and len(skipped) == 3
    doc = knowledge.load(tmp_path, utcnow().date() + timedelta(days=1))[0]
    assert (doc.id, doc.auto, doc.answer) == ("faq-ch-001", True, good[4])
    assert "mở shop" in doc.keywords


def test_shipped_template_has_valid_columns(tmp_path):
    from pathlib import Path

    table = Path("knowledge/mau-thu-thap-cau-hoi.csv")
    written, skipped = faq_import.run(table, tmp_path)
    with table.open(encoding="utf-8-sig", newline="") as handle:
        assert len(written) + len(skipped) == len(list(csv.DictReader(handle)))
    assert not [s for s in skipped if "chủ đề" in s or "trùng mã" in s]
