
import base64
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_email: str = ""
    smtp_app_password: str = ""

    database_url: str
    jwt_secret: str
    jwt_issuer: str = "ghost-paper"
    app_encryption_key: str

    # Dedicated secret for hashing exam access codes
    access_code_pepper: str

    allowed_origins: str = "http://localhost:5173"
    access_token_minutes: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )
    refresh_token_days: int = 7
    refresh_session_days: int = 30
    refresh_cookie_name: str = "gp_refresh"
    refresh_cookie_secure: bool = False
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("jwt_secret")
    @classmethod
    def require_strong_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        return value

    @field_validator("app_encryption_key")
    @classmethod
    def require_valid_encryption_key(cls, value: str) -> str:
        try:
            key = base64.urlsafe_b64decode(
                value + "=" * (-len(value) % 4)
            )
        except Exception as error:
            raise ValueError(
                "APP_ENCRYPTION_KEY must be URL-safe base64"
            ) from error

        if len(key) != 32:
            raise ValueError(
                "APP_ENCRYPTION_KEY must decode to exactly 32 bytes"
            )

        return value

    @field_validator("access_code_pepper")
    @classmethod
    def require_access_code_pepper(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError(
                "ACCESS_CODE_PEPPER must contain at least 32 characters"
            )
        return value


settings = Settings()
