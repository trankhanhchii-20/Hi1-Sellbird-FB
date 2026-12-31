import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import (
    answers_web,
    channels_web,
    check_web,
    connect_web,
    health,
    notify,
    pipeline_web,
    public_web,
    staff_web,
    web,
    zalo_listen,
)
from app.config import Settings, get_settings
from app.db import make_sessionmaker
from app.meta import webhook
from app.meta.media import fetch_image
from app.meta.send import send_private_reply, send_text
from app.security import LoginLimiter

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if len(settings.session_secret) < 32:
        raise RuntimeError("SESSION_SECRET phải dài ít nhất 32 ký tự.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Tiến trình web canh worker: worker chết thì không tự báo được.
        stop = health.start_watchdog(app.state.sessions, settings)
        stop_zalo = zalo_listen.start(app.state)
        yield
        stop.set()
        stop_zalo.set()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.sessions = make_sessionmaker(settings.database_url)
    app.state.limiter = LoginLimiter()
    app.state.sender = send_text
    app.state.private_sender = send_private_reply
    app.state.hub_post = httpx.post
    app.state.fetch_image = fetch_image
    app.state.zalo_chats, app.state.zalo_send = notify.zalo_chats, notify.send_zalo
    app.state.zalo_name = notify.bot_name
    app.state.zalo_seen, app.state.zalo_ok = {}, True
    app.state.graph = httpx.Client(timeout=20)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # dòng INFO in cả URL, có mã bí mật của app Meta
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax",
                       https_only=settings.cookie_secure, max_age=12 * 3600)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)  # ảnh khách gửi tự đặt Cache-Control
        return response

    @app.exception_handler(web.NeedLogin)
    def need_login(request: Request, exc: web.NeedLogin):
        return RedirectResponse("/dang-nhap", status_code=303)

    @app.get("/healthz")
    def alive():
        return {"ok": True}

    @app.get("/healthz/worker")
    def worker_health():
        """Cho dịch vụ theo dõi bên ngoài: 503 khi có sự cố. Không lộ chi tiết."""
        ok = not health.check(app.state.sessions)
        return JSONResponse({"ok": ok}, status_code=200 if ok else 503)

    app.include_router(webhook.router)
    app.include_router(web.router)
    app.include_router(pipeline_web.router)
    app.include_router(channels_web.router)
    app.include_router(connect_web.router)
    app.include_router(public_web.router)
    app.include_router(staff_web.router)
    app.include_router(answers_web.router)
    app.include_router(check_web.router)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    return app
