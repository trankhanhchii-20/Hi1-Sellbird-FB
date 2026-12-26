"""Trang công khai Meta đòi: chính sách quyền riêng tư và cách yêu cầu xóa dữ liệu.

Chỉ hiện ra ngoài khi đã điền đủ thông tin và PRIVACY_APPROVED=true. Trước đó chỉ admin xem được bản nháp.
"""

from fastapi import APIRouter, HTTPException, Request

from app.web import NeedLogin, current_user, templates

router = APIRouter()
FIELDS = {"privacy_company": "tên pháp nhân", "privacy_address": "địa chỉ", "privacy_contact": "người liên hệ",
          "privacy_email": "email", "privacy_host": "nơi đặt máy chủ",
          "privacy_documents": "nơi lưu hồ sơ mở gian hàng",
          "privacy_erase_days": "số ngày xử lý yêu cầu xóa"}


def missing(settings) -> list[str]:
    return [label for name, label in FIELDS.items() if not getattr(settings, name)]


def _is_admin(request: Request) -> bool:
    try:
        return current_user(request).role == "admin"
    except NeedLogin:
        return False


def _show(request: Request, template: str):
    settings = request.app.state.settings
    admin = _is_admin(request)
    draft = bool(missing(settings)) or not settings.privacy_approved
    if draft and not admin:
        raise HTTPException(404)
    values = {name.removeprefix("privacy_"): getattr(settings, name) or f"[chưa điền {label}]"
              for name, label in FIELDS.items()}
    return templates.TemplateResponse(request, template, values | {
        "draft": draft, "retention_days": settings.retention_days})


@router.get("/chinh-sach-rieng-tu")
def privacy(request: Request):
    return _show(request, "privacy.html")


@router.get("/xoa-du-lieu")
def erase_guide(request: Request):
    return _show(request, "erase_guide.html")
