"""Lệnh quản trị: tạo tài khoản, khai báo Page, chạy lại sự kiện của Page khai báo muộn."""

import argparse
import getpass

from sqlalchemy import select, update

from app.config import get_settings
from app.db import make_sessionmaker
from app.models import ROLES, AuditLog, Page, User, WebhookEvent
from app.security import encrypt, hash_password


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    user = sub.add_parser("create-user", help="Tạo hoặc đặt lại tài khoản")
    user.add_argument("email")
    user.add_argument("role", choices=ROLES)
    page = sub.add_parser("add-page", help="Khai báo hoặc cập nhật một Page")
    page.add_argument("fb_page_id")
    page.add_argument("name")
    args = parser.parse_args(argv)

    settings = get_settings()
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
