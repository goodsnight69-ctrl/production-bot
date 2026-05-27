from functools import lru_cache
from typing import Annotated

from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Premium Telegram Subscription OS"
    environment: str = "production"
    debug: bool = False

    bot_token: str = Field(..., validation_alias="BOT_TOKEN")
    admin_bot_token: str | None = Field(default=None, validation_alias="ADMIN_BOT_TOKEN")
    bot_username: str = Field(default="BotName", validation_alias="BOT_USERNAME")

    database_url: PostgresDsn = Field(..., validation_alias="DATABASE_URL")
    redis_url: RedisDsn = Field("redis://redis:6379/0", validation_alias="REDIS_URL")

    jwt_secret: str = Field(..., min_length=32, validation_alias="JWT_SECRET")
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 45
    session_timeout_minutes: int = 30

    admin_ips: list[str] = Field(default_factory=list, validation_alias="ADMIN_IP_WHITELIST")
    dashboard_base_url: AnyHttpUrl | str = Field("http://localhost:8000", validation_alias="DASHBOARD_BASE_URL")

    upi_id: str = Field(..., validation_alias="UPI_ID")
    universal_qr_path: str = Field("storage/universal_qr.png", validation_alias="UNIVERSAL_QR_PATH")
    merchant_name: str = Field("Premium Access", validation_alias="MERCHANT_NAME")

    topic_group_id: int | None = Field(default=None, validation_alias="TOPIC_GROUP_ID")
    topic_noir_logs: int | None = Field(default=None, validation_alias="TOPIC_NOIR_LOGS")
    topic_sinwave_logs: int | None = Field(default=None, validation_alias="TOPIC_SINWAVE_LOGS")
    topic_gareeb_logs: int | None = Field(default=None, validation_alias="TOPIC_GAREEB_LOGS")
    topic_flagged_payments: int | None = Field(default=None, validation_alias="TOPIC_FLAGGED_PAYMENTS")
    topic_system_logs: int | None = Field(default=None, validation_alias="TOPIC_SYSTEM_LOGS")
    topic_fraud_alerts: int | None = Field(default=None, validation_alias="TOPIC_FRAUD_ALERTS")

    noir_channel_id: int | None = Field(default=None, validation_alias="NOIR_CHANNEL_ID")
    sinwave_channel_id: int | None = Field(default=None, validation_alias="SINWAVE_CHANNEL_ID")
    gareeb_channel_id: int | None = Field(default=None, validation_alias="GAREEB_CHANNEL_ID")

    invoice_storage_dir: str = "storage/invoices"
    screenshot_storage_dir: str = "storage/payment_screenshots"
    max_screenshot_mb: int = 10

    sentry_dsn: str | None = Field(default=None, validation_alias="SENTRY_DSN")
    backup_dir: str = "storage/backups"

    @field_validator("admin_ips", mode="before")
    @classmethod
    def split_admin_ips(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()

