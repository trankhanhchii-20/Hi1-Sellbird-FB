import logging
import time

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
    while True:
        try:
            # Ghi hết tin đang chờ trước, để một tin "Dừng" được thấy trước khi soạn hay gửi.
            wrote = process_one(sessions, settings.reply_delay_seconds, settings.encryption_key)
            if not wrote and not run_one(sessions, settings, brain):
                time.sleep(1)
        except Exception as exc:
            logging.getLogger("hi1.worker").error("Lỗi worker: %s", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
