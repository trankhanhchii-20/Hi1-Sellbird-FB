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


@lru_cache
def get_settings() -> Settings:
    return Settings()
