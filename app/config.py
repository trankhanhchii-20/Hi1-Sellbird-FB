from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    meta_app_id: str = ""  # cần cho nút Kết nối Page
    meta_app_secret: str = ""
    meta_login_config_id: str = ""  # Facebook Login for Business; để trống thì xin từng quyền
    meta_verify_token: str = ""
    encryption_key: str = ""
    session_secret: str
    cookie_secure: bool = True
    review_hour_start: int = 9
    review_hour_end: int = 17
    retention_days: int = 365  # không tương tác quá số ngày này thì xóa dữ liệu cá nhân; 0 là tắt
    reminder_after_hours: int = 20
    reminder_text: str = (
        "Dạ em nhắc lại để mình không lỡ thông tin. Mình còn cần em hỗ trợ gì về việc mở gian hàng không ạ? "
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
    catchup_minutes: int = 5  # mỗi bấy nhiêu phút đọc hộp thư Page tìm tin webhook bị lỡ; 0 là tắt
    graph_version: str = "v27.0"
    knowledge_dir: str = "knowledge"
    playbook_path: str = "playbooks/pheu-nha-ban.yaml"
    flow_path: str = "playbooks/luong-tu-dong.yaml"
    words_path: str = "app/loi-thoai-3-nhip.yaml"  # lời thoại 3 nhịp đã duyệt
    hub_url: str = ""
    sellbird_funnel_secret: str = ""
    hub_send_hour: int = 1  # giờ Việt Nam
    comment_reply_text: str = (
        "Dạ em là trợ lý của Hi1. Em thấy mình vừa bình luận trên trang. "
        "Mình đang bán sản phẩm gì để em hỗ trợ ạ?")
    # Ba mức chống spam dưới đây là đề xuất, Khanni chưa duyệt con số. Meta không công bố ngưỡng.
    comment_daily_limit: int = 20  # số người bình luận agent tự nhắn mỗi ngày trên một Page; 0 là không tự nhắn
    comment_stop_limit: int = 3  # bấy nhiêu người từ chối trong comment_stop_window người gần nhất thì tắt; 0 là bỏ
    comment_stop_window: int = 20
    block_repeats: bool = True  # không tự gửi hai tin giống hệt liền nhau (trừ câu phễu hỏi lại, đã giới hạn 2 lần)
    comment_auto_text: str = (  # agent tự gửi, nên phải nói rõ là tự động
        "Dạ em chào mình, em là trợ lý tự động của Hi1. Em thấy mình vừa bình luận trên trang. "
        "Mình đang bán sản phẩm gì để em hỗ trợ mở gian hàng ạ? Không muốn nhận tin thì mình nhắn Dừng giúp em.")
    hotline_call: str = "+841900066859"  # số cho nút gọi của Messenger (bắt buộc dạng +84); để trống thì chỉ ghi số
    hotline: str = "1900 066 859"  # chân trang hi1.vn, mẫu hợp đồng và trang nộp hồ sơ cùng ghi số này
    onboarding_url: str = "https://hi1-thu-ho-so-nha-ban.vercel.app"  # web thu hồ sơ, chỉ gửi khi Page bật
    onboarding_text: str = (
        "Trong lúc chờ, mình có thể gửi trước hồ sơ mở gian hàng tại: {link}\n"
        "- Số điện thoại quản trị không đổi được sau khi tạo shop, mình chọn số dùng lâu dài.\n"
        "- Tài khoản ngân hàng đứng tên công ty hoặc hộ kinh doanh.\n"
        "Vướng chỗ nào mình cứ để đó, nhân viên gọi sẽ hướng dẫn. Gian hàng chỉ mở khi hồ sơ được duyệt ạ.")
    public_url: str = ""  # ví dụ https://sellbird.example.vn, dùng cho link trong tin báo
    zalo_bot_token: str = ""
    zalo_listen: bool = True  # tắt ở bản thử chạy song song: mỗi bot chỉ một nơi được nghe tin
    zalo_chat_ids: str = ""  # cách nhau bằng dấu phẩy
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    merchant_emails: str = ""
    alert_emails: str = ""  # người nhận cảnh báo kỹ thuật; để trống thì chỉ hiện trong Hộp thư
    alert_zalo_chat_ids: str = ""
    # Trang /chinh-sach-rieng-tu và /xoa-du-lieu: thiếu một mục hoặc chưa duyệt thì chỉ admin xem được.
    privacy_company: str = ""
    privacy_address: str = ""
    privacy_contact: str = ""
    privacy_email: str = ""
    privacy_host: str = ""  # nhà cung cấp máy chủ và nơi đặt
    privacy_documents: str = ""  # web thu hồ sơ lưu giấy tờ ở đâu, có ở ngoài Việt Nam không
    privacy_erase_days: int = 0
    privacy_approved: bool = False  # chỉ bật khi luật sư đã duyệt


@lru_cache
def get_settings() -> Settings:
    return Settings()
