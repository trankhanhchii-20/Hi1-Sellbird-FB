import logging
import time

from app import erase, health, hub, outbox, posts, reminders
from app.ai import Brain
from app.catchup import Catchup
from app.config import get_settings
from app.db import make_sessionmaker
from app.ingest import process_one
from app.reply import run_one

log = logging.getLogger("hi1.worker")
CHORES_EVERY = 60


def chores(sessions, settings, catchup=None) -> bool:
    """Việc định kỳ. Mỗi việc chạy riêng để một việc hỏng không chặn việc khác. False nếu có việc lỗi."""
    ok = True
    for name, chore in (("đọc bù", catchup.step if catchup else lambda: None),
                        ("bài của Page", lambda: posts.step(sessions, settings)),
                        ("tin kẹt", lambda: outbox.release_stuck(sessions)),
                        ("gửi Hub", lambda: hub.maybe_send(sessions, settings)),
                        ("nhắc", lambda: reminders.run(sessions, settings)),
                        ("thời hạn lưu", lambda: erase.run_retention(sessions, settings))):
        try:
            chore()
        except Exception as exc:
            log.error("Việc định kỳ %s lỗi: %s", name, type(exc).__name__)
            ok = False
    return ok


class Loop:
    def __init__(self, sessions, settings, brain):
        self.sessions, self.settings, self.brain = sessions, settings, brain
        self.errors = self.bad_chores = 0
        self.catchup = Catchup(sessions, settings)
        self.next_chores = self.next_beat = 0.0

    def step(self) -> float:
        """Một vòng. Trả về số giây nên nghỉ."""
        rest = 0.0
        try:
            if time.monotonic() >= self.next_chores:
                self.next_chores = time.monotonic() + CHORES_EVERY
                self.bad_chores = 0 if chores(self.sessions, self.settings, self.catchup) else self.bad_chores + 1
            # Ghi hết tin đang chờ trước, để một tin "Dừng" được thấy trước khi soạn hay gửi.
            wrote = process_one(self.sessions, self.settings.reply_delay_seconds, self.settings.encryption_key)
            if not wrote and not run_one(self.sessions, self.settings, self.brain):
                rest = 1
            self.errors = 0
        except Exception as exc:
            log.error("Lỗi worker: %s", type(exc).__name__)
            self.errors += 1
            rest = 5
        if time.monotonic() >= self.next_beat:
            try:
                health.beat(self.sessions, max(self.errors, self.bad_chores))
                self.next_beat = time.monotonic() + health.BEAT_EVERY
            except Exception as exc:  # mất CSDL: tiến trình web sẽ thấy nhịp cũ và báo
                log.error("Không ghi được nhịp: %s", type(exc).__name__)
                rest = 5
        return rest


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # dòng INFO của httpx in cả URL, có token bot Zalo
    settings = get_settings()
    sessions = make_sessionmaker(settings.database_url)
    loop = Loop(sessions, settings, Brain(settings, sessions))
    while True:
        rest = loop.step()
        if rest:
            time.sleep(rest)


if __name__ == "__main__":
    main()
