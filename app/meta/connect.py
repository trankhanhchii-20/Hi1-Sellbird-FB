"""Đăng nhập Facebook để lấy token Page và đăng ký webhook, thay cho dán token bằng tay.

Không đưa nội dung lỗi của Meta hay URL ra ngoài: URL có mã bí mật của app và token.
"""

from urllib.parse import urlencode

import httpx

GRAPH = "https://graph.facebook.com"
# Quyền xin khi chưa đặt META_LOGIN_CONFIG_ID. Giữ khớp với docs/app-review.md.
SCOPES = ("pages_show_list", "pages_manage_metadata", "pages_messaging", "pages_read_engagement",
          "business_management")
# Sự kiện Meta gửi về webhook. Lead Ads (leadgen) để đợt sau.
FIELDS = ("messages", "messaging_postbacks", "messaging_referrals", "message_echoes", "feed",
          "messaging_policy_enforcement")
TASKS = {"MESSAGING", "MODERATE"}  # việc người kết nối phải được làm trên Page
MAX_LISTS = 10


class ConnectError(Exception):
    pass


def login_url(settings, redirect_uri: str, state: str) -> str:
    params = {"client_id": settings.meta_app_id, "redirect_uri": redirect_uri, "state": state,
              "response_type": "code"}
    if settings.meta_login_config_id:
        params["config_id"] = settings.meta_login_config_id
    else:
        params["scope"] = ",".join(SCOPES)
    return f"https://www.facebook.com/{settings.graph_version}/dialog/oauth?{urlencode(params)}"


def _call(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
    try:
        response = client.request(method, url, **kwargs)
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ConnectError(f"Không kết nối được Meta ({type(exc).__name__}).") from None
    if response.status_code != 200 or not isinstance(data, dict):
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        raise ConnectError(f"Meta từ chối (mã {code or response.status_code}).")
    return data


def user_token(client: httpx.Client, settings, redirect_uri: str, code: str) -> str:
    """Đổi mã đăng nhập lấy token dài hạn. Token Page lấy từ token này không có ngày hết hạn."""
    url = f"{GRAPH}/{settings.graph_version}/oauth/access_token"
    secret = {"client_id": settings.meta_app_id, "client_secret": settings.meta_app_secret}
    short = _call(client, "GET", url, params=secret | {"redirect_uri": redirect_uri, "code": code})
    if not short.get("access_token"):
        raise ConnectError("Meta không trả token.")
    long = _call(client, "GET", url, params=secret | {
        "grant_type": "fb_exchange_token", "fb_exchange_token": short["access_token"]})
    if not long.get("access_token"):
        raise ConnectError("Meta không trả token dài hạn.")
    return long["access_token"]


def list_pages(client: httpx.Client, settings, token: str) -> list[dict]:
    pages, params = [], {"fields": "id,name,access_token,tasks", "limit": 100}
    for _ in range(MAX_LISTS):
        data = _call(client, "GET", f"{GRAPH}/{settings.graph_version}/me/accounts", params=params,
                     headers={"Authorization": f"Bearer {token}"})
        for p in data.get("data") or []:
            if p.get("id"):
                pages.append({"id": str(p["id"]), "name": str(p.get("name") or p["id"]),
                              "token": p.get("access_token") or "",
                              "ok": bool(p.get("access_token")) and TASKS <= set(p.get("tasks") or [])})
        paging = data.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not after:
            break
        params = params | {"after": after}
    return pages


def subscribe(client: httpx.Client, settings, page_id: str, page_token: str) -> None:
    data = _call(client, "POST", f"{GRAPH}/{settings.graph_version}/{page_id}/subscribed_apps",
                 data={"subscribed_fields": ",".join(FIELDS)}, headers={"Authorization": f"Bearer {page_token}"})
    if data.get("success") is not True:
        raise ConnectError("Meta chưa nhận đăng ký sự kiện.")
