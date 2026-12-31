"""Phát hiện worker hỏng, hàng đợi kẹt, sao lưu trễ; báo qua Zalo, email và ngay trong Hộp thư."""

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app import notify, zalo_bot
from app.models import Job, Page, Setting, WebhookEvent, utcnow

log = logging.getLogger("hi1.health")
BEAT_EVERY = 15
STALE = 600  # giây; một lượt gọi Claude chậm nhất vẫn ngắn hơn mức này
MAX_ERRORS = 5
BACKUP_LATE = 30 * 3600
REPEAT = 6 * 3600
CHECK_EVERY = 60


def put(session: Session, key: str, value: dict) -> None:
    session.merge(Setting(key=key, value=value))


def beat(sessions: sessionmaker, errors: int = 0) -> None:
    """Worker báo còn sống. errors: số lỗi liên tiếp của vòng lặp."""
    with sessions() as session:
        put(session, "worker", {"at": time.time(), "errors": errors})
        session.commit()


def problems(session: Session, now: float | None = None) -> list[str]:
    now = now or time.time()
    found = []
    worker, backup = session.get(Setting, "worker"), session.get(Setting, "backup")
    if worker is None or now - worker.value["at"] > STALE:
        found.append("Worker không chạy: agent không đọc, không soạn, không gửi tin.")
    elif worker.value.get("errors", 0) >= MAX_ERRORS:
        found.append("Worker đang lỗi liên tục.")
    today = utcnow() - timedelta(hours=24)
    oldest = session.scalar(select(func.min(WebhookEvent.received_at)).where(WebhookEvent.status == "pending"))
    if oldest and now - oldest.timestamp() > STALE:
        found.append("Tin đến đang kẹt trong hàng đợi.")
    if session.scalar(select(WebhookEvent.id).where(
            WebhookEvent.status == "failed", WebhookEvent.received_at > today).limit(1)):
        found.append("Có tin đến không ghi được trong 24 giờ qua.")
    if session.scalar(select(Job.id).where(Job.status == "failed", Job.run_at > today).limit(1)):
        found.append("Có việc hỏng hẳn trong 24 giờ qua (trả lời, lấy lead hoặc báo Merchant).")
    for page in session.scalars(select(Page).where(Page.notice != "").order_by(Page.id)):
        found.append(f"Page {page.name}: {page.notice}")
    if backup and now - backup.value["at"] > BACKUP_LATE:  # chưa sao lưu lần nào thì chưa có dòng này
        found.append("Sao lưu đã trễ hơn 30 giờ.")
    return found


def check(sessions: sessionmaker) -> list[str]:
    try:
        with sessions() as session:
            return problems(session)
    except SQLAlchemyError:
        return ["Không đọc được cơ sở dữ liệu."]


class Watchdog:
    """Báo khi có sự cố mới, nhắc lại sau 6 giờ, và báo khi đã hết."""

    def __init__(self, sessions: sessionmaker, settings, send=notify.alert):
        self.sessions, self.settings, self.send = sessions, settings, send
        self.told: list[str] = []
        self.told_at = 0.0

    def step(self, now: float | None = None) -> None:
        now = now or time.time()
        found = check(self.sessions)
        if found == self.told and (not found or now - self.told_at < REPEAT):
            return
        for line in found:
            log.error("Sự cố: %s", line)
        text = "\n".join(["Hi1 Sellbird có sự cố:", *found]) if found else "Hi1 Sellbird: hệ thống đã bình thường lại."
        if self.settings.public_url:
            text += f"\n{self.settings.public_url}"
        settings = zalo_bot.current(self.sessions, self.settings)
        configured = settings.alert_emails or (settings.alert_zalo_chat_ids and settings.zalo_bot_token)
        if self.send(settings, text) or not configured:  # gửi hỏng thì phút sau thử lại
            self.told, self.told_at = found, now


def start_watchdog(sessions: sessionmaker, settings) -> threading.Event:
    stop = threading.Event()
    dog = Watchdog(sessions, settings)

    def loop() -> None:
        while not stop.wait(CHECK_EVERY):  # chờ trước, để worker kịp khởi động cùng lúc với web
            try:
                dog.step()
            except Exception as exc:
                log.error("Bộ canh lỗi %s", type(exc).__name__)

    threading.Thread(target=loop, name="watchdog", daemon=True).start()
    return stop
