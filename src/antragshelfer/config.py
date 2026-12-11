from decimal import Decimal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from antragshelfer.errors import ConfigError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    anthropic_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    request_timeout_seconds: float = Field(default=90.0, gt=0)
    max_attempts: int = Field(default=4, ge=1, le=10)
    antragshelfer_daily_budget_usd: Decimal = Field(default=Decimal("1.00"), gt=0)

    def require(self, name: str) -> str:
        value = getattr(self, name)
        plain = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not plain:
            raise ConfigError(f"{name.upper()} is not set; add it to the .env file")
        return str(plain)
