import logging
import time

from app.config import get_settings
from app.db import make_sessionmaker
from app.ingest import process_one


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    sessions = make_sessionmaker(get_settings().database_url)
    while True:
        try:
            if not process_one(sessions):
                time.sleep(1)
        except Exception as exc:
            logging.getLogger("hi1.worker").error("Lỗi worker: %s", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
