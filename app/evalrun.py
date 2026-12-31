"""Chạy bộ câu hỏi mẫu qua agent thật (tốn tiền API). Không gửi tin nào.

    python -m app.evalrun [thư mục eval]
"""

import sys
from pathlib import Path

import yaml

from app import knowledge
from app.ai import AiUnavailable, Brain
from app.config import get_settings
from app.db import make_sessionmaker
from app.models import utcnow
from app.policy import VIETNAM
from app.reply import NOT_IN_KNOWLEDGE, stage_guide
from app.textutil import fold, needs_human_topic


def check(case: dict, text: str, human: bool) -> list[str]:
    problems = [f"thiếu ý: {s}" for s in case.get("phai_co") or [] if fold(s) not in fold(text)]
    problems += [f"nói điều cấm: {s}" for s in case.get("khong_duoc") or [] if fold(s) in fold(text)]
    if case.get("can_nguoi") and not human:
        problems.append("phải giữ cho người")
    return problems


def run(cases: list[dict], brain: Brain, docs, guide: str) -> int:
    failed = 0
    for case in cases:
        question = case["cau_hoi"]
        reply = brain.draft([("in", question)], knowledge.select_docs(docs, question), guide)
        text = reply.text if reply.in_knowledge else NOT_IN_KNOWLEDGE
        human = (reply.needs_human or not reply.in_knowledge or reply.thieu or needs_human_topic(question)
                 or needs_human_topic(text))
        problems = check(case, text, human)
        failed += bool(problems)
        print(("LỖI " if problems else "ĐẠT ") + question + (f"  ->  {'; '.join(problems)}" if problems else ""))
    print(f"{len(cases) - failed}/{len(cases)} đạt")
    return failed


def main() -> None:
    settings = get_settings()
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(settings.knowledge_dir) / "eval")
    cases = [c for f in sorted(folder.glob("*.yaml")) for c in yaml.safe_load(f.read_text(encoding="utf-8"))]
    brain = Brain(settings, make_sessionmaker(settings.database_url))
    docs = knowledge.load(Path(settings.knowledge_dir), utcnow().astimezone(VIETNAM).date())
    try:
        failed = run(cases, brain, docs, stage_guide(settings.playbook_path, "moi"))
    except AiUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
