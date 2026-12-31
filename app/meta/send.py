"""Gửi tin qua Send API. Chỉ app.outbox được gọi hàm này."""

import httpx


class SendError(Exception):
    pass


class TemporarySendError(SendError):
    """Chắc chắn tin CHƯA đi và lỗi chỉ tạm thời: gửi lại sau là an toàn."""


class PageRestrictedError(SendError):
    """Meta đang hạn chế hoặc cảnh báo chính Page: phải dừng tự gửi cả Page. Tin này chưa đi."""


class RecipientBlockedError(SendError):
    """Người nhận hiện không nhận tin của Page (chặn, hoặc tắt nhận tin)."""


class InvalidMessageError(SendError):
    """Meta không nhận nội dung tin (mã 100). Tin này chưa đi."""


CALL = "CALL:"  # nút mở cuộc gọi: ["Gọi hotline", "CALL:+84..."]

# Theo trang Common Error Codes của Messenger, đọc ngày 26/12/2026. None là mọi mã phụ.
PAGE_RESTRICTED = {(10, 1893063), (2022, None), (613, 2018338)}
RECIPIENT_BLOCKED = {(551, None), (10, 2018108), (200, 1545041)}


# (mã, mã phụ) mà trang Common Error Codes của Messenger bảo chờ rồi gọi lại. Mã 1 không có ở đây: Meta ghi
# rằng có khi tin đã đi mà vẫn trả lỗi này.
RETRYABLE = {(2, None), (4, None), (613, None), (613, 2534040)}


def _post_message(graph_version: str, token: str, body: dict, client: httpx.Client | None) -> dict:
    """Không tự thử lại ở đây: phải kiểm lại "Dừng" và cửa sổ 24 giờ trước mỗi lần gửi (xem app.outbox)."""
    post = (client or httpx).post
    try:
        response = post(f"https://graph.facebook.com/{graph_version}/me/messages",
                        headers={"Authorization": f"Bearer {token}"}, timeout=20, json=body)
        data = response.json()
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise TemporarySendError(f"Không kết nối được Meta ({type(exc).__name__}).") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError(f"Không rõ đã gửi chưa ({type(exc).__name__}). Kiểm tra Page trước khi gửi lại.") from exc
    if response.status_code != 200 or "message_id" not in data:
        error = data.get("error") or {}
        code = error.get("code")
        pair, whole = (code, error.get("error_subcode")), (code, None)
        if pair in PAGE_RESTRICTED or whole in PAGE_RESTRICTED:
            raise PageRestrictedError(f"Meta đang hạn chế Page gửi tin (mã {code}).")
        if pair in RECIPIENT_BLOCKED or whole in RECIPIENT_BLOCKED:
            raise RecipientBlockedError(f"Người này hiện không nhận tin của Page (mã {code}).")
        kind = TemporarySendError if pair in RETRYABLE else InvalidMessageError if code == 100 else SendError
        raise kind(f"Meta từ chối (mã {code or response.status_code}).")
    return data


def quick_reply(title: str, payload: str) -> dict:
    if payload == "user_phone_number":
        return {"content_type": "user_phone_number"}
    return {"content_type": "text", "title": title[:20], "payload": payload}


def send_text(graph_version: str, token: str, psid: str, text: str, client: httpx.Client | None = None,
              quick_replies: list | None = None) -> str:
    """Trả về message_id."""
    calls = [(t, p.removeprefix(CALL)) for t, p in quick_replies or [] if p.startswith(CALL)]
    replies = [quick_reply(t, p) for t, p in quick_replies or [] if not p.startswith(CALL)][:13]

    def post(content: dict) -> str:
        message = content | ({"quick_replies": replies} if replies else {})
        return _post_message(graph_version, token, {
            "recipient": {"id": psid}, "messaging_type": "RESPONSE", "message": message}, client)["message_id"]

    if calls and len(text) <= 640:  # giới hạn chữ của button template
        try:
            return post({"attachment": {"type": "template", "payload": {
                "template_type": "button", "text": text,
                "buttons": [{"type": "phone_number", "title": t[:20], "payload": p} for t, p in calls[:3]]}}})
        except InvalidMessageError:
            pass  # Meta không nhận nút gọi, tin chưa đi: gửi chữ, trong đó đã có số hotline
    return post({"text": text})


def send_private_reply(graph_version: str, token: str, comment_id: str, text: str,
                       client: httpx.Client | None = None) -> tuple[str, str]:
    """Trả lời riêng một bình luận. Trả về (psid người nhận hoặc "", message_id)."""
    data = _post_message(graph_version, token, {
        "recipient": {"comment_id": comment_id}, "message": {"text": text}}, client)
    return str(data.get("recipient_id") or ""), data["message_id"]


def setup_messenger(graph_version: str, token: str, staff_label: str, post=httpx.post) -> None:
    """Đặt nút "Bắt đầu" và menu luôn hiện nút gặp nhân viên cho một Page."""
    body = {"get_started": {"payload": "GET_STARTED"}, "persistent_menu": [{
        "locale": "default", "composer_input_disabled": False,
        "call_to_actions": [{"type": "postback", "title": staff_label[:30], "payload": "NHAN_VIEN"}]}]}
    try:
        response = post(f"https://graph.facebook.com/{graph_version}/me/messenger_profile",
                        headers={"Authorization": f"Bearer {token}"}, json=body, timeout=20)
    except httpx.HTTPError as exc:
        raise SendError(f"Không kết nối được Meta ({type(exc).__name__}).") from exc
    if response.status_code != 200:
        raise SendError(f"Meta từ chối (mã {response.status_code}).")
