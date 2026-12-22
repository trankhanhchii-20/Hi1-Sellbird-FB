"""Gửi tin qua Send API. Chỉ app.outbox được gọi hàm này."""

import httpx


class SendError(Exception):
    pass


def quick_reply(title: str, payload: str) -> dict:
    if payload == "user_phone_number":
        return {"content_type": "user_phone_number"}
    return {"content_type": "text", "title": title[:20], "payload": payload}


def send_text(graph_version: str, token: str, psid: str, text: str, client: httpx.Client | None = None,
              quick_replies: list | None = None) -> str:
    """Trả về message_id. Không tự thử lại: lỗi mạng có thể nghĩa là tin đã đi rồi."""
    post = (client or httpx).post
    message = {"text": text}
    if quick_replies:
        message["quick_replies"] = [quick_reply(t, p) for t, p in quick_replies[:13]]
    try:
        response = post(f"https://graph.facebook.com/{graph_version}/me/messages",
                        headers={"Authorization": f"Bearer {token}"}, timeout=20,
                        json={"recipient": {"id": psid}, "messaging_type": "RESPONSE",
                              "message": message})
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError(f"Không rõ đã gửi chưa ({type(exc).__name__}). Kiểm tra Page trước khi gửi lại.") from exc
    if response.status_code != 200 or "message_id" not in data:
        error = data.get("error") or {}
        raise SendError(f"Meta từ chối (mã {error.get('code', response.status_code)}).")
    return data["message_id"]


def send_private_reply(graph_version: str, token: str, comment_id: str, text: str,
                       client: httpx.Client | None = None) -> tuple[str, str]:
    """Trả lời riêng một bình luận. Trả về (psid người nhận hoặc "", message_id)."""
    post = (client or httpx).post
    try:
        response = post(f"https://graph.facebook.com/{graph_version}/me/messages",
                        headers={"Authorization": f"Bearer {token}"}, timeout=20,
                        json={"recipient": {"comment_id": comment_id}, "message": {"text": text}})
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError(f"Không rõ đã gửi chưa ({type(exc).__name__}). Kiểm tra Page trước.") from exc
    if response.status_code != 200 or "message_id" not in data:
        error = data.get("error") or {}
        raise SendError(f"Meta từ chối (mã {error.get('code', response.status_code)}).")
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
