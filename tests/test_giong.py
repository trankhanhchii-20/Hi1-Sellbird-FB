"""Giọng trả lời: mỗi tin agent soạn nhiều nhất một chữ "ạ"."""

import re
from pathlib import Path

import pytest
from sqlalchemy import select
from test_step2 import FakeBrain, env, say, work  # noqa: F401

from app.config import Settings
from app.models import Draft
from app.textutil import soften


def count(text: str) -> int:
    return len(re.findall(r"\bạ\b", text))


@pytest.mark.parametrize("before, after", [
    ("Hi1 chỉ thêm một kênh, giá do shop tự quyết ạ. Anh/chị quyết định hay còn ai nữa ạ?",
     "Hi1 chỉ thêm một kênh, giá do shop tự quyết. Anh/chị quyết định hay còn ai nữa ạ?"),
    ("Dạ vâng ạ, em gửi ạ.\n\nMình xem nhé.", "Dạ vâng, em gửi ạ.\n\nMình xem nhé."),
    ("Dạ em gửi ạ. Bán hạt lạ, dạ hương.", "Dạ em gửi ạ. Bán hạt lạ, dạ hương."),
    ("Chào mình. Dạ, có 4 bước.\n\nDạ em hỗ trợ.", "Chào mình. Có 4 bước.\n\nEm hỗ trợ."),
    ("Dạ có. Dạ hương là hoa. Vải dạ đẹp.", "Dạ có. Dạ hương là hoa. Vải dạ đẹp."),
    ("Không có chữ đó.", "Không có chữ đó."),
])
def test_soften_keeps_only_the_last_one(before, after):
    assert soften(before) == after


def test_every_written_line_has_at_most_one():
    for path in ("app/loi-thoai-3-nhip.yaml", "playbooks/luong-tu-dong.yaml"):
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            for quoted in re.findall(r'"([^"]*)"', line.split("  #")[0]):
                assert count(quoted) <= 1, quoted
    for name, field in Settings.model_fields.items():
        if isinstance(field.default, str):
            assert count(field.default) <= 1, name


def test_drafts_are_softened(env, client):  # noqa: F811
    say(env, client, "Bên em bán ở đâu")
    work(env, FakeBrain(answer={"text": "Dạ em chào mình ạ. Hi1 là sàn của người Việt ạ. Mình bán gì ạ?"}))
    with env.state.sessions() as session:
        text = session.scalar(select(Draft.text))
    assert text == "Em là trợ lý tự động của Hi1. Em chào mình. Hi1 là sàn của người Việt. Mình bán gì ạ?"
