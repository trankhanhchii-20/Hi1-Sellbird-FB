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
    retention_days: int = 365
    anthropic_api_key: str = ""
    ai_monthly_budget_usd: float = 50
    model_classify: str = "claude-haiku-5-5"
    model_draft: str = "claude-sonnet-5-6"
    offer_text: str = "dựng shop miễn phí 10 sản phẩm"
    auto_confidence: float = 0.85
    holding_message: str = ""  # câu hẹn ngoài giờ đã duyệt; để trống thì không gửi
    reply_delay_seconds: int = 8
    graph_version: str = "v27.0"
    knowledge_dir: str = "knowledge"
    playbook_path: str = "playbooks/pheu-nha-ban.yaml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
