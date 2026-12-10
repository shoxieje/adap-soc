import warnings
from typing import Literal, Self

from pydantic import (
    EmailStr,
    HttpUrl,
    PostgresDsn,
    SecretStr,
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use top level .env file (one level above ./backend/)
        env_file="../.env",
        env_ignore_empty=True,
        extra="ignore",
    )
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str
    # 60 minutes * 24 hours * 8 days = 8 days
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://localhost:5173"
    FASTAPI_ENV: Literal["development"] | None = None

    PROJECT_NAME: str
    SENTRY_DSN: HttpUrl | None = None
    DATABASE_URL: PostgresDsn

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _use_psycopg_driver(cls, value: str | PostgresDsn) -> str:
        database_url = str(value)
        for scheme in ("postgres://", "postgresql://"):
            if database_url.startswith(scheme):
                return database_url.replace(scheme, "postgresql+psycopg://", 1)
        return database_url

    SMTP_TLS: bool = True
    SMTP_SSL: bool = False
    SMTP_PORT: int = 587
    SMTP_HOST: str | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAILS_FROM_EMAIL: EmailStr | None = None
    EMAILS_FROM_NAME: str | None = None

    @model_validator(mode="after")
    def _set_default_emails_from(self) -> Self:
        if not self.EMAILS_FROM_NAME:
            self.EMAILS_FROM_NAME = self.PROJECT_NAME
        return self

    EMAIL_RESET_TOKEN_EXPIRE_HOURS: int = 48
    # Live DNS/MX check on user-supplied email domains (enable in production; keep False
    # in offline dev/CI so synthetic test domains continue working).
    VERIFY_EMAIL_MX: bool = False
    # Sliding-window rate limiting and brute-force lockout on auth endpoints.
    AUTH_RATE_LIMIT_ENABLED: bool = True

    @computed_field  # type: ignore[prop-decorator]
    @property
    def emails_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.EMAILS_FROM_EMAIL)

    EMAIL_TEST_USER: EmailStr = "test@example.com"
    FIRST_SUPERUSER: EmailStr
    FIRST_SUPERUSER_PASSWORD: str

    # Encrypted image store (ekyc.storage): any secret string; the directory defaults to
    # data/store/ at the repo root (/app/data/store in the backend container).
    IMAGE_STORE_KEY: str = "changethis"
    IMAGE_STORE_DIR: str | None = None
    # Demo only: a folder of prepared applicants (`data/build_demo_samples.py`). Unset, the
    # "Dùng hồ sơ mẫu" picker does not show and the demo routes answer 404.
    DEMO_SAMPLES_DIR: str | None = None

    # Identity-data retention (PDPA / Law 14/2022/QH15): days before the job erases
    # never-submitted or rejected onboarding sessions. Verified sessions are never erased.
    RETENTION_ABANDONED_DAYS: int = 30
    RETENTION_REJECTED_DAYS: int = 90

    LLM_PROVIDER: Literal["disabled", "gemini"] = "disabled"
    LLM_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_API_KEY: SecretStr | None = None
    # Hard cap on LLM spend per UTC day, across every process. Once reached, calls fall back.
    LLM_DAILY_BUDGET_USD: float = 0.10

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        if value == "changethis":
            message = (
                f'The value of {var_name} is "changethis", '
                "for security, please change it, at least for deployments."
            )
            if self.FASTAPI_ENV == "development":
                warnings.warn(message, stacklevel=1)
            else:
                raise ValueError(message)

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        self._check_default_secret("SECRET_KEY", self.SECRET_KEY)
        for host in self.DATABASE_URL.hosts():
            self._check_default_secret("DATABASE_URL password", host["password"])
        self._check_default_secret(
            "FIRST_SUPERUSER_PASSWORD", self.FIRST_SUPERUSER_PASSWORD
        )
        self._check_default_secret("IMAGE_STORE_KEY", self.IMAGE_STORE_KEY)

        return self


settings = Settings()  # type: ignore # ty: ignore[unused-ignore-comment]
