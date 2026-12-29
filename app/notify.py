"""Báo nhân viên Merchant qua Zalo Bot chính thức, email dự phòng. Tin báo không chứa SĐT hay lịch sử chat."""

import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy.orm import sessionmaker

from app.models import Handoff, Job, User, utcnow

log = logging.getLogger("hi1.notify")
ZALO_API = "https://bot-api.zaloplatforms.com"
MAX_ATTEMPTS = 3


def _list(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def send_zalo(token: str, chat_id: str, text: str, post=httpx.post) -> bool:
    try:
        response = post(f"{ZALO_API}/bot{token}/sendMessage", json={"chat_id": chat_id, "text": text[:2000]},
                        timeout=20)
        return response.status_code == 200 and response.json().get("ok") is True
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Zalo lỗi: %s", type(exc).__name__)  # URL chứa token nên không ghi ra log
        return False


ZALO_WAIT = 25  # giây chờ một tin mới mỗi lượt hỏi; trang Nhân viên hỏi nối tiếp cho đủ 5 phút


def zalo_chats(token: str, post=httpx.post) -> list[dict]:
    """Người vừa nhắn cho bot: id, kiểu chat, tên. Chỉ đọc được khi bot chưa đặt webhook."""
    try:
        # Tài liệu Zalo khai timeout là String (ví dụ lại ghi số); dạng chuỗi đã chạy được với Zalo thật.
        data = post(f"{ZALO_API}/bot{token}/getUpdates", json={"timeout": str(ZALO_WAIT)},
                    timeout=ZALO_WAIT + 10).json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Đọc tin bot Zalo lỗi: %s", type(exc).__name__)  # URL chứa token nên không ghi ra log
        raise
    if data.get("ok") is False and data.get("error_code") != 408:  # 408: hết giờ chờ mà chưa có tin
        log.warning("Zalo từ chối getUpdates: mã %s", data.get("error_code"))
        raise ValueError("Zalo từ chối getUpdates")
    result = data.get("result") or []
    chats = {}
    for item in result if isinstance(result, list) else [result]:
        message = item.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("id"):
            chats[str(chat["id"])] = {"id": str(chat["id"]), "type": chat.get("chat_type", ""),
                                      "name": (message.get("from") or {}).get("display_name", "")}
    if result and not chats:
        log.warning("Bot Zalo có tin mới nhưng không đọc được người gửi")
    return list(chats.values())


def send_email(settings, subject: str, body: str, smtp=smtplib.SMTP, to: str | None = None) -> bool:
    recipients = _list(settings.merchant_emails if to is None else to)
    if not settings.smtp_host or not recipients:
        return False
    message = EmailMessage()
    message["Subject"], message["From"] = subject, settings.smtp_from or settings.smtp_user
    message["To"] = ", ".join(recipients)
    message.set_content(body)
    try:
        with smtp(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("Email lỗi: %s", type(exc).__name__)
        return False


def notify(settings, handoff_id: int, zalo=send_zalo, email=send_email, own_chat: str = "") -> tuple[bool, str]:
    """(đã tới được ai đó chưa, mô tả kết quả). own_chat: Zalo của người phụ trách; không tới thì báo cả đội."""
    link = f"{settings.public_url.rstrip('/')}/ban-giao/{handoff_id}"
    text = f"Hi1 Sellbird: có phiếu bàn giao nhà bán #{handoff_id}. Mở phiếu: {link}"
    if own_chat and settings.zalo_bot_token and zalo(settings.zalo_bot_token, own_chat, text):
        return True, "Đã báo Zalo người phụ trách."
    chats = _list(settings.zalo_chat_ids) if settings.zalo_bot_token else []
    reached = sum(zalo(settings.zalo_bot_token, chat, text) for chat in chats)
    if chats and reached == len(chats):
        return True, f"Đã báo Zalo {reached}/{len(chats)}."
    by_email = email(settings, f"Phiếu bàn giao nhà bán #{handoff_id}", text)
    parts = [f"Zalo {reached}/{len(chats)}" if chats else "Zalo chưa cấu hình",
             "đã gửi email" if by_email else "email không gửi được"]
    return bool(reached or by_email), ", ".join(parts) + "."


def alert(settings, text: str, zalo=send_zalo, email=send_email) -> bool:
    """Cảnh báo kỹ thuật, gửi cả hai kênh đã cấu hình. True nếu ít nhất một kênh nhận."""
    chats = _list(settings.alert_zalo_chat_ids) if settings.zalo_bot_token else []
    reached = [zalo(settings.zalo_bot_token, chat, text) for chat in chats]
    if settings.alert_emails:
        reached.append(email(settings, "Hi1 Sellbird: cảnh báo hệ thống", text, to=settings.alert_emails))
    return any(reached)


def run_job(sessions: sessionmaker, settings, job_id: int, handoff_id: int) -> None:
    with sessions() as session:
        owner = session.get(User, session.get(Handoff, handoff_id).assignee_id or 0)
        own_chat = owner.zalo_chat_id if owner and owner.active else ""
    ok, result = notify(settings, handoff_id, own_chat=own_chat)
    with sessions() as session:
        job, handoff = session.get(Job, job_id), session.get(Handoff, handoff_id)
        handoff.notify_result = result
        if ok:
            handoff.notified_at, job.status = utcnow(), "done"
        elif job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
        else:
            job.status, job.run_at = "pending", utcnow() + timedelta(minutes=5 * job.attempts)
        session.commit()
