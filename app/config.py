from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    encryption_key: str = ""
    session_secret: str
    cookie_secure: bool = True
    review_hour_start: int = 9
    review_hour_end: int = 17
    retention_days: int = 365  # không tương tác quá số ngày này thì xóa dữ liệu cá nhân; 0 là tắt
    reminder_after_hours: int = 20
    reminder_text: str = (
        "Dạ em nhắc lại để mình không lỡ thông tin ạ. Mình còn cần em hỗ trợ gì về việc mở gian hàng không ạ? "
        "Nếu không muốn nhận tin nữa, mình nhắn Dừng giúp em.")
    anthropic_api_key: str = ""
    ai_monthly_budget_usd: float = 50
    model_classify: str = "claude-haiku-5-5"
    model_draft: str = "claude-sonnet-5-6"
    offer_text: str = ""  # chỉ điền khi Hi1 đã xác nhận ưu đãi
    auto_confidence: float = 0.85
    holding_message: str = ""  # câu hẹn ngoài giờ đã duyệt; để trống thì không gửi
    holding_message_flow: str = (  # Page chạy phễu: gửi ngay khi câu hỏi phải chờ nhân viên
        "Dạ em ghi nhận câu hỏi ạ. Nhân viên Hi1 trả lời mình trong giờ làm việc.")
    reply_delay_seconds: int = 8
    graph_version: str = "v27.0"
    knowledge_dir: str = "knowledge"
    playbook_path: str = "playbooks/pheu-nha-ban.yaml"
    flow_path: str = "playbooks/luong-tu-dong.yaml"
    hub_url: str = ""
    sellbird_funnel_secret: str = ""
    hub_send_hour: int = 1  # giờ Việt Nam
    ask_photo_text: str = (  # câu mở đầu phễu: xin một lần đủ để làm bài mẫu, chỉ ảnh và tên là bắt buộc
        "Mình gửi em 1 ảnh sản phẩm, kèm: tên, giá bán, quy cách (nặng/dung tích), nơi sản xuất, "
        "em làm bài mẫu cho xem ngay ạ.\nVí dụ: Mật ong hoa nhãn, 150.000đ, chai 500 ml, Hưng Yên.")
    ask_name_text: str = (
        "Dạ em nhận được ảnh rồi ạ. Mình cho em tên sản phẩm, kèm giá, quy cách, nơi sản xuất nếu có, "
        "để em làm bài mẫu cho đúng ạ.")
    sample_check_text: str = "Thông tin đúng chưa ạ? Sai chỗ nào mình nhắn lại, em sửa ngay."
    ask_fix_text: str = "Dạ bài mẫu cần sửa chỗ nào ạ? Mình nhắn thông tin đúng giúp em."
    comment_reply_text: str = (
        "Dạ em là trợ lý của Hi1. Em thấy mình vừa bình luận trên trang. "
        "Mình đang bán sản phẩm gì để em hỗ trợ ạ?")
    comment_auto_text: str = (  # agent tự gửi, nên phải nói rõ là tự động
        "Dạ em chào mình, em là trợ lý tự động của Hi1 ạ. Em thấy mình vừa bình luận trên trang. "
        "Mình đang bán sản phẩm gì để em hỗ trợ mở gian hàng ạ? Không muốn nhận tin thì mình nhắn Dừng giúp em.")
    onboarding_url: str = "https://hi1-thu-ho-so-nha-ban.vercel.app"  # web thu hồ sơ, chỉ gửi khi Page bật
    onboarding_text: str = (
        "Trong lúc chờ, mình có thể gửi trước hồ sơ mở gian hàng tại: {link}\n"
        "- Số điện thoại quản trị không đổi được sau khi tạo shop, mình chọn số dùng lâu dài ạ.\n"
        "- Tài khoản ngân hàng đứng tên công ty hoặc hộ kinh doanh.\n"
        "Vướng chỗ nào mình cứ để đó, nhân viên gọi sẽ hướng dẫn. Gian hàng chỉ mở khi hồ sơ được duyệt ạ.")
    public_url: str = ""  # ví dụ https://sellbird.example.vn, dùng cho link trong tin báo
    zalo_bot_token: str = ""
    zalo_chat_ids: str = ""  # cách nhau bằng dấu phẩy
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    merchant_emails: str = ""
    alert_emails: str = ""  # người nhận cảnh báo kỹ thuật; để trống thì chỉ hiện trong Hộp thư
    alert_zalo_chat_ids: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
