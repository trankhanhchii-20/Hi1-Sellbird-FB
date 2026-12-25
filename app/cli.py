"""Lệnh quản trị: tạo tài khoản, khai báo Page, chạy lại sự kiện của Page khai báo muộn."""

import argparse
import getpass
from pathlib import Path

import httpx
from sqlalchemy import select, update

from app import erase, faq_import, flow, hub
from app.config import get_settings
from app.db import make_sessionmaker
from app.meta.send import SendError, setup_messenger
from app.models import ROLES, AuditLog, Page, User, WebhookEvent
from app.notify import ZALO_API
from app.security import decrypt, encrypt, hash_password


def print_zalo_chats(token: str) -> None:
    if not token:
        raise SystemExit("Chưa có ZALO_BOT_TOKEN.")
    try:
        data = httpx.post(f"{ZALO_API}/bot{token}/getUpdates", json={"timeout": 5}, timeout=15).json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SystemExit(f"Không đọc được từ Zalo ({type(exc).__name__}).") from None
    result = data.get("result") or []
    for item in result if isinstance(result, list) else [result]:
        message = item.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("id"):
            print(chat["id"], chat.get("chat_type", ""), (message.get("from") or {}).get("display_name", ""))
    if not result:
        print("Chưa có tin nào. Nhắn một tin cho bot rồi chạy lại.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    user = sub.add_parser("create-user", help="Tạo hoặc đặt lại tài khoản")
    user.add_argument("email")
    user.add_argument("role", choices=ROLES)
    page = sub.add_parser("add-page", help="Khai báo hoặc cập nhật một Page")
    page.add_argument("fb_page_id")
    page.add_argument("name")
    sub.add_parser("zalo-chats", help="Liệt kê chat_id đã nhắn cho bot Zalo (bot chưa đặt webhook)")
    sub.add_parser("send-hub", help="Gửi lại số phễu về Marketing Hub")
    faq = sub.add_parser("import-faq", help="Đổi bảng CSV câu hỏi đã duyệt thành tệp kho kiến thức")
    faq.add_argument("csv_path")
    menu = sub.add_parser("setup-messenger", help="Đặt nút Bắt đầu và menu Gặp nhân viên cho Page")
    menu.add_argument("fb_page_id")
    again = sub.add_parser("erase-again", help="Sau khi khôi phục sao lưu: xóa lại những người đã xóa")
    again.add_argument("list_path", help="tệp da-xoa.csv trong thư mục sao lưu")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.command == "zalo-chats":
        print_zalo_chats(settings.zalo_bot_token)
        return
    if args.command == "import-faq":
        written, skipped = faq_import.run(Path(args.csv_path), Path(settings.knowledge_dir))
        print(f"Đã tạo {len(written)} tệp.")
        for line in skipped:
            print("Bỏ qua", line)
        return
    if args.command == "setup-messenger":
        with make_sessionmaker(settings.database_url)() as session:
            page = session.scalar(select(Page).where(Page.fb_page_id == args.fb_page_id))
            if not page or not page.token_enc:
                raise SystemExit("Page chưa khai báo hoặc chưa có token.")
            token = decrypt(settings.encryption_key, page.token_enc)
        try:
            setup_messenger(settings.graph_version, token, flow.load(settings.flow_path)["nut_nhan_vien"])
        except SendError as exc:
            raise SystemExit(str(exc)) from None
        print("Xong.")
        return
    if args.command == "erase-again":
        lines = Path(args.list_path).read_text(encoding="utf-8").splitlines()
        print(f"Đã xóa lại {erase.erase_again(make_sessionmaker(settings.database_url), settings, lines)} liên hệ.")
        return
    if args.command == "send-hub":
        print(hub.send(make_sessionmaker(settings.database_url), settings) or "Đã gửi.")
        return
    with make_sessionmaker(settings.database_url)() as session:
        if args.command == "create-user":
            password = getpass.getpass("Mật khẩu (ít nhất 12 ký tự): ")
            if len(password) < 12:
                raise SystemExit("Mật khẩu quá ngắn.")
            email = args.email.strip().lower()
            row = session.scalar(select(User).where(User.email == email)) or User(email=email)
            row.role, row.password_hash, row.active = args.role, hash_password(password), True
            session.add(row)
        else:
            row = session.scalar(select(Page).where(Page.fb_page_id == args.fb_page_id)) or Page(
                fb_page_id=args.fb_page_id)
            row.name = args.name
            token = getpass.getpass("Page Access Token (Enter để bỏ qua ở Bước 1): ").strip()
            if token:
                row.token_enc = encrypt(settings.encryption_key, token)
            session.add(row)
            session.execute(update(WebhookEvent).where(
                WebhookEvent.fb_page_id == args.fb_page_id, WebhookEvent.status == "ignored",
                WebhookEvent.payload.is_not(None)).values(status="pending", attempts=0))
        target = args.email if args.command == "create-user" else args.fb_page_id
        session.add(AuditLog(action=args.command, target=target))
        session.commit()
    print("Xong.")


if __name__ == "__main__":
    main()
