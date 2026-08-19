from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    password_protected: bool = True
    admin_password: str = ""
    passwords_file: str = "data/passwords.json"
    secret_key: str = "change-me-in-production"
    download_dir: str = "/tmp/ytdl"
    max_concurrent_downloads: int = 2
    file_ttl_minutes: int = 30
    port: int = 8080
    pot_provider_url: str = ""
    cookies_file: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
