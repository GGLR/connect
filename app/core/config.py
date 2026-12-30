import secrets
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    MERU_RUNTIME_URL: str = ""
    VERCEL: str = ""
    VERCEL_ENV: str = ""
    DATABASE_URL: str = ""
    DATABASE_URL_DIRECT: str = ""
    SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    DATABASE_URL_UNPOOLED: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_SETUP_KEY: str = ""
    ADMIN_TOTP_KEY: str = Field(default="", repr=False)
    GOOGLE_SCRIPT_URL: str = ""
    EMAIL_WEBHOOK_SECRET: str = ""

    @field_validator(
        "MERU_RUNTIME_URL", "DATABASE_URL", "DATABASE_URL_DIRECT", "DATABASE_URL_UNPOOLED"
    )
    @classmethod
    def normalize(cls, value: str):
        if value.startswith(("postgresql://", "postgres://")):
            return "postgresql+psycopg:" + value.split(":", 1)[1]
        return value

    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    TURNSTILE_SECRET_KEY: str = ""
    TURNSTILE_SITE_KEY: str = ""
    VERCEL_BLOB_READ_WRITE_TOKEN: str = ""
    APP_ENV: str = "development"

    model_config = {"extra": "ignore", "env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
