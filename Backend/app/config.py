
import base64

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    jwt_issuer: str = "ghost-paper"
    app_encryption_key: str
    distribution_encryption_key: str
    allowed_origins: str = "http://localhost:5173"
    access_token_minutes: int = 10

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("jwt_secret")
    @classmethod
    def require_strong_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        return value

    @field_validator("app_encryption_key", "distribution_encryption_key")
    @classmethod
    def require_valid_encryption_key(cls, value: str) -> str:
        try:
            key = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        except Exception as error:
            raise ValueError("Encryption key must be URL-safe base64") from error

        if len(key) != 32:
            raise ValueError("Encryption key must decode to exactly 32 bytes")

        return value


settings = Settings()
