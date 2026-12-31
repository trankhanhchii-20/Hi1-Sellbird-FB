import hashlib
import hmac
import json
import tempfile
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app.config import Settings
from app.main import create_app
from app.models import Base, Page, User
from app.security import hash_password

SECRET = "test-app-secret"
ROOT = Path(__file__).parent.parent
PASSWORD = "mat-khau-thu-nghiem"


@pytest.fixture(scope="session")
def database_url():
    pgserver = pytest.importorskip("pgserver")
    with tempfile.TemporaryDirectory() as folder:
        server = pgserver.get_server(folder, cleanup_mode="stop")
        url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        command.upgrade(config, "head")
        command.check(config)  # model và migration phải khớp
        yield url
        server.cleanup()


@pytest.fixture
def app(database_url):
    app = create_app(Settings(
        _env_file=None, database_url=database_url, meta_app_secret=SECRET, meta_verify_token="verify-me",
        session_secret="s" * 40, cookie_secure=False,
        show_posts=False, catchup_minutes=0))  # không gọi Meta thật; test_catchup tự bật
    with app.state.sessions() as session:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        session.add(Page(fb_page_id="111000", name="Page thử"))
        session.add(User(email="sd@example.com", password_hash=hash_password(PASSWORD), role="seller_dev"))
        session.add(User(email="mc@example.com", password_hash=hash_password(PASSWORD), role="merchant"))
        session.commit()
    yield app
    app.state.sessions.kw["bind"].dispose()


@pytest.fixture
def client(app):
    return TestClient(app)


def post_webhook(client, payload, secret=SECRET):
    body = json.dumps(payload, ensure_ascii=False).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=body, headers={"X-Hub-Signature-256": signature})


def fixture(name):
    return json.loads((ROOT / "tests" / "fixtures" / name).read_text())
