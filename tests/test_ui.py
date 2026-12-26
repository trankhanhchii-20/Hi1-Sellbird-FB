"""Phần hiển thị: ảnh khách gửi, biểu đồ, tóm tắt phiếu, nhãn thời gian."""

from datetime import timedelta

from conftest import fixture, post_webhook
from sqlalchemy import select
from test_web import login

from app.channels_web import charts
from app.handoff import summary_parts
from app.hub import FIELDS, VIETNAM
from app.ingest import process_one
from app.models import Contact, Message, utcnow
from app.web import ago, initials


def test_photo_is_served_through_the_app(app, client):
    post_webhook(client, fixture("message_with_ref.json"))
    process_one(app.state.sessions)
    with app.state.sessions() as session:
        message = session.scalar(select(Message))
        message.image_url = "https://scontent.fbcdn.net/anh.jpg"
        number = message.id
        session.commit()
    asked = []

    def fetch(url):
        asked.append(url)
        return b"du-lieu-anh", "image/png"

    app.state.fetch_image = fetch
    assert client.get(f"/anh/{number}", follow_redirects=False).status_code == 303  # chưa đăng nhập
    login(client, "mc@example.com")
    assert client.get(f"/anh/{number}").status_code == 403 and asked == []
    login(client)
    assert f'src="/anh/{number}"' in client.get("/?hoi_thoai=1").text
    response = client.get(f"/anh/{number}")
    assert (response.content, response.headers["content-type"]) == (b"du-lieu-anh", "image/png")
    assert response.headers["cache-control"].startswith("private")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/anh/999").status_code == 404

    def expired(url):
        raise ValueError("hết hạn")

    app.state.fetch_image = expired
    assert client.get(f"/anh/{number}").status_code == 404
    app.state.fetch_image = fetch
    with app.state.sessions() as session:
        session.scalar(select(Contact)).erased_at = utcnow()
        session.commit()
    assert client.get(f"/anh/{number}").status_code == 404


def test_charts():
    empty = charts([], dict.fromkeys(FIELDS, 0), {})
    assert [s["value"] for s in empty["steps"]] == [0, 0, 0, 0] and empty["campaigns"] == []
    assert len(empty["daily"]["new_leads"]) == 14
    today = utcnow().astimezone(VIETNAM).date().isoformat()
    row = {"date": today, "cta_ref": "ma-1", "source": "messenger"} | dict.fromkeys(FIELDS, 0)
    rows = [row | {"new_leads": 8, "qualified": 4, "handed_to_merchant": 2}, row | {"cta_ref": "ma-2", "new_leads": 2}]
    totals = {field: sum(r[field] for r in rows) for field in FIELDS}
    drawn = charts(rows, totals, {"ma-1": "Tháng 12"})
    assert [s["rate"] for s in drawn["steps"]] == [None, 40, 0, 0]
    assert drawn["daily"]["new_leads"][-1]["value"] == 10 and drawn["daily"]["new_leads"][-1]["px"] == 120
    first, second = drawn["campaigns"]
    assert (first["ref"], first["name"], first["rate"]) == ("ma-1", "Tháng 12", 25) and second["px"] < first["px"]


def test_summary_parts():
    parts = summary_parts(
        "Sản phẩm: Chè\nXin phép khi liên hệ.\nNhu cầu: \n\nTrao đổi gần nhất:\n"
        "- 26/12 09:00 Hi1: Bài mẫu\n\nHộp 200g: 320k\n- 26/12 09:01 Nhà bán: Đúng rồi")
    assert parts["facts"] == [("Sản phẩm", "Chè"), ("Nhu cầu", "")]
    assert parts["notes"] == ["Xin phép khi liên hệ."]
    assert [t["text"] for t in parts["talk"]] == ["Bài mẫu\nHộp 200g: 320k", "Đúng rồi"]
    assert summary_parts("")["facts"] == [] and summary_parts("Trao đổi gần nhất:\nlạ")["talk"][0]["text"] == "lạ"


def test_short_labels():
    now = utcnow()
    assert [ago(now), ago(now - timedelta(minutes=5)), ago(now - timedelta(hours=3)), ago(None)] == [
        "Vừa xong", "5 phút", "3 giờ", ""]
    assert (initials("Hợp tác xã Chè Suối Mây"), initials("Khách …1234"), initials("123")) == ("SM", "", "")
