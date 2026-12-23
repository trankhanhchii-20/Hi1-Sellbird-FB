import logging
import time

from app import erase, hub, outbox, reminders
from app.ai import Brain
from app.config import get_settings
from app.db import make_sessionmaker
from app.ingest import process_one
from app.reply import run_one


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    sessions = make_sessionmaker(settings.database_url)
    brain = Brain(settings, sessions)
    next_hub_check = 0.0
    while True:
        try:
            if time.monotonic() >= next_hub_check:
                next_hub_check = time.monotonic() + 60
                outbox.release_stuck(sessions)
                hub.maybe_send(sessions, settings)
                reminders.run(sessions, settings)
                erase.run_retention(sessions, settings)
            # Ghi hết tin đang chờ trước, để một tin "Dừng" được thấy trước khi soạn hay gửi.
            wrote = process_one(sessions, settings.reply_delay_seconds, settings.encryption_key)
            if not wrote and not run_one(sessions, settings, brain):
                time.sleep(1)
        except Exception as exc:
            logging.getLogger("hi1.worker").error("Lỗi worker: %s", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
