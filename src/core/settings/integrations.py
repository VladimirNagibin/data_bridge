"""
Настройки каналов интеграций: Telegram, WhatsApp Cloud API, email.

Секции независимы: пустые значения означают «канал не настроен»,
приложение при этом продолжает работать, а ошибка возникает только
при попытке использовать ненастроенный канал
(:class:`core.exceptions.IntegrationNotConfiguredError`).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# ===== Telegram =====
class TelegramSettings(BaseSettings):
    """Настройки Telegram Bot API."""

    enabled: bool = Field(default=False, description="Enable Telegram integration")
    bot_token: str = Field(default="", description="Bot API token")
    api_base: str = Field(
        default="https://api.telegram.org",
        description="Bot API base URL (self-hosted Bot API server supported)",
    )
    webhook_secret: str = Field(
        default="",
        description="Secret token for X-Telegram-Bot-Api-Secret-Token check",
    )
    default_chat_id: str = Field(
        default="",
        description="Default chat/channel for notifications",
    )
    request_timeout: float = Field(
        default=30.0,
        gt=0,
        description="HTTP request timeout in seconds",
    )

    model_config = SettingsConfigDict(
        env_prefix="TELEGRAM_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_configured(self) -> bool:
        """True, если задан токен бота."""
        return self.enabled and bool(self.bot_token)


# ===== WhatsApp Cloud API =====
class WhatsAppSettings(BaseSettings):
    """Настройки WhatsApp Cloud API (Meta)."""

    enabled: bool = Field(default=False, description="Enable WhatsApp integration")
    access_token: str = Field(default="", description="Meta access token")
    phone_number_id: str = Field(
        default="",
        description="WhatsApp business phone number ID",
    )
    business_account_id: str = Field(
        default="",
        description="WhatsApp Business Account ID",
    )
    verify_token: str = Field(
        default="",
        description="Token used to verify the webhook subscription",
    )
    api_version: str = Field(default="v21.0", description="Graph API version")
    api_base: str = Field(
        default="https://graph.facebook.com",
        description="Graph API base URL",
    )
    request_timeout: float = Field(
        default=30.0,
        gt=0,
        description="HTTP request timeout in seconds",
    )

    model_config = SettingsConfigDict(
        env_prefix="WHATSAPP_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_configured(self) -> bool:
        """True, если заданы токен и идентификатор номера."""
        return self.enabled and bool(self.access_token and self.phone_number_id)

    @property
    def messages_url(self) -> str:
        """URL отправки сообщений для текущей версии Graph API."""
        return (
            f"{self.api_base.rstrip('/')}/{self.api_version}"
            f"/{self.phone_number_id}/messages"
        )


# ===== Email =====
class EmailSettings(BaseSettings):
    """Настройки почтового канала (SMTP для отправки, IMAP для чтения)."""

    enabled: bool = Field(default=False, description="Enable email integration")
    from_address: str = Field(default="", description="Default From address")
    from_name: str = Field(default="data_bridge", description="Default From name")

    smtp_host: str = Field(default="", description="SMTP host")
    smtp_port: int = Field(default=587, description="SMTP port")
    smtp_user: str = Field(default="", description="SMTP username")
    smtp_password: str = Field(default="", description="SMTP password")
    smtp_use_tls: bool = Field(default=True, description="Use STARTTLS for SMTP")
    smtp_use_ssl: bool = Field(default=False, description="Use implicit SSL")

    imap_host: str = Field(default="", description="IMAP host")
    imap_port: int = Field(default=993, description="IMAP port")
    imap_user: str = Field(default="", description="IMAP username")
    imap_password: str = Field(default="", description="IMAP password")
    imap_mailbox: str = Field(default="INBOX", description="Mailbox to poll")
    imap_use_ssl: bool = Field(default=True, description="Use SSL for IMAP")

    request_timeout: float = Field(
        default=30.0,
        gt=0,
        description="Network timeout in seconds",
    )

    model_config = SettingsConfigDict(
        env_prefix="EMAIL_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_configured(self) -> bool:
        """True, если настроена отправка почты."""
        return self.enabled and bool(self.smtp_host and self.from_address)
