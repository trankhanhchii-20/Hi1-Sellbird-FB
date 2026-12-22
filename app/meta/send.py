"""Gửi tin qua Send API. Chỉ app.outbox được gọi hàm này."""

import httpx


class SendError(Exception):
    pass


def send_text(graph_version: str, token: str, psid: str, text: str, client: httpx.Client | None = None) -> str:
    """Trả về message_id. Không tự thử lại: lỗi mạng có thể nghĩa là tin đã đi rồi."""
    post = (client or httpx).post
    try:
        response = post(f"https://graph.facebook.com/{graph_version}/me/messages",
                        headers={"Authorization": f"Bearer {token}"}, timeout=20,
                        json={"recipient": {"id": psid}, "messaging_type": "RESPONSE",
                              "message": {"text": text}})
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError(f"Không rõ đã gửi chưa ({type(exc).__name__}). Kiểm tra Page trước khi gửi lại.") from exc
    if response.status_code != 200 or "message_id" not in data:
        error = data.get("error") or {}
        raise SendError(f"Meta từ chối (mã {error.get('code', response.status_code)}).")
    return data["message_id"]
