"""Trang Bình luận hiện nội dung bài gốc của Page."""

import httpx
from test_step2 import env  # noqa: F401
from test_step4 import comment
from test_web import login

from app import posts
from app.models import Setting


class Graph:
    def __init__(self, author="111000", error=None):
        self.author, self.error, self.calls = author, error, 0

    def __call__(self, request):
        self.calls += 1
        assert request.url.path.endswith("/111000_9") and "page-token" not in str(request.url)
        assert request.headers["authorization"] == "Bearer page-token"
        if self.error:
            return httpx.Response(400, json={"error": {"code": self.error, "message": "bí mật"}})
        return httpx.Response(200, json={"message": "Tuyển nhà bán <b>nông sản</b>", "from": {"id": self.author},
                                         "permalink_url": "https://www.facebook.com/111000/posts/9"})


def fetch(app, graph):
    app.state.settings.show_posts = True
    posts.step(app.state.sessions, app.state.settings, httpx.Client(transport=httpx.MockTransport(graph)))


def test_post_is_read_once_and_shown_escaped(env, client):  # noqa: F811
    comment(env, client)
    comment(env, client, cid="111000_2", author="778")
    graph = Graph()
    fetch(env, graph)
    fetch(env, graph)
    assert graph.calls == 1
    login(client)
    html = client.get("/binh-luan").text
    assert html.count("Tuyển nhà bán &lt;b&gt;nông sản&lt;/b&gt;") == 2
    assert 'href="https://www.facebook.com/111000/posts/9"' in html


def test_other_peoples_posts_are_not_kept(env, client):  # noqa: F811
    comment(env, client)
    fetch(env, Graph(author="555"))
    with env.state.sessions() as session:
        assert "text" not in session.get(Setting, "bai:111000_9").value
    login(client)
    assert "Bài của Page" not in client.get("/binh-luan").text


def test_missing_permission_waits_before_retry(env, client):  # noqa: F811
    comment(env, client)
    graph = Graph(error=10)
    fetch(env, graph)
    fetch(env, graph)
    assert graph.calls == 1
    login(client)
    assert client.get("/binh-luan").status_code == 200
