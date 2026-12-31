"""Bot Zalo của nhân viên: luôn nghe, ai nhắn thì trả lại mã Zalo của họ và hiện họ ở trang Nhân viên.

Chạy trong tiến trình web (một tiến trình). Zalo trả mỗi tin một lần, nên không được có nơi khác cùng gọi getUpdates.
"""

import logging
import threading
import time

import httpx

from app import zalo_bot

log = logging.getLogger("hi1.zalo")
REPLY_EVERY = 60  # giây: nhắn dồn dập thì chỉ trả mã một lần, vì gói bot giới hạn số tin mỗi tháng
KEEP = 50  # số người gần nhất giữ lại để hiện ở trang Nhân viên
RETRY = (5, 15, 60)
IDLE = 3  # giây nghỉ khi lượt hỏi trả về ngay, hoặc khi chưa cài bot (cài trên web xong thì tự nghe)


def reply_text(chat_id: str) -> str:
    return (f"Mã Zalo của bạn: {chat_id}\n"
            "Bạn gửi mã này cho quản trị viên Hi1 Sellbird để nhận phiếu bàn giao. Đây là tin tự động.")


def token_of(state) -> str:
    return zalo_bot.current(state.sessions, state.settings).zalo_bot_token


def step(state, now=time.monotonic) -> bool:
    """Đợi một lượt tin. False nếu Zalo lỗi. Tin trả lời hỏng thì mã vẫn hiện ở trang Nhân viên."""
    token = token_of(state)
    if not token:
        return True
    try:
        chats = state.zalo_chats(token)
    except (httpx.HTTPError, ValueError):  # notify.zalo_chats đã ghi mã lỗi
        state.zalo_ok = False
        return False
    if token_of(state) != token:  # vừa đổi bot trong lúc đợi: mã của bot cũ không dùng được nữa
        return True
    state.zalo_ok = True
    for chat in chats:
        old = state.zalo_seen.pop(chat["id"], {})
        replied = old.get("replied")
        if replied is None or now() - replied >= REPLY_EVERY:
            if state.zalo_send(token, chat["id"], reply_text(chat["id"])):
                replied = now()
            else:
                log.warning("Bot Zalo không trả được mã cho người vừa nhắn")
        state.zalo_seen[chat["id"]] = chat | {"replied": replied}
        while len(state.zalo_seen) > KEEP:
            state.zalo_seen.pop(next(iter(state.zalo_seen)))
    return True


def start(state) -> threading.Event:
    stop = threading.Event()
    if not state.settings.zalo_listen:
        return stop

    def run() -> None:
        errors = 0
        while not stop.is_set():
            began = time.monotonic()
            try:
                ok = step(state)
            except Exception as exc:  # luồng này chết thì không ai báo, nên ghi lỗi rồi nghe tiếp
                log.error("Nghe bot Zalo lỗi: %s", type(exc).__name__)
                state.zalo_ok = ok = False
            errors = 0 if ok else errors + 1
            if errors:
                stop.wait(RETRY[min(errors, len(RETRY)) - 1])
            elif time.monotonic() - began < 1:
                stop.wait(IDLE)

    threading.Thread(target=run, name="zalo", daemon=True).start()
    return stop
