"""Bot Zalo cài trên web. Token được mã hóa trong cơ sở dữ liệu; chưa cài thì dùng ZALO_BOT_TOKEN của máy chủ."""

import re

from sqlalchemy.orm import Session

from app.models import Setting
from app.security import decrypt, encrypt

KEY = "bot_zalo"
TOKEN = re.compile(r"\d{4,30}:[A-Za-z0-9_-]{3,200}")  # token nằm trong đường dẫn gọi Zalo nên phải đúng dạng


def name(session: Session) -> str:
    """Tên bot cài trên web; "" khi chưa cài."""
    row = session.get(Setting, KEY)
    return row.value["name"] if row else ""


def current(sessions, settings):
    """Cấu hình đang dùng: bot cài trên web thay cho bot đặt sẵn trên máy chủ."""
    with sessions() as session:
        row = session.get(Setting, KEY)
    if row is None:
        return settings
    return settings.model_copy(update={"zalo_bot_token": decrypt(settings.encryption_key, row.value["token_enc"])})


def save(session: Session, key: str, token: str, name: str) -> None:
    session.merge(Setting(key=KEY, value={"name": name[:80], "token_enc": encrypt(key, token)}))
