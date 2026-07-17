from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    CLOUDFLARE_ACCOUNT_ID: str
    CLOUDFLARE_API_TOKEN: str
    D1_DATABASE_ID: str
    R2_BUCKET_NAME: str
    R2_ACCESS_KEY_ID: str
    R2_SECRET_ACCESS_KEY: str
    R2_ENDPOINT_URL: str
    GEMINI_API_KEY: str
    ADMIN_USERNAME: str
    ADMIN_PASSWORD: str
    SESSION_SECRET_KEY: str
    CRON_SHARED_SECRET: str
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    CLOUDCONVERT_API_KEY: str | None = None
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
    JOOBLE_API_KEY: str | None = None
    SERPAPI_KEY: str | None = None
    THEIRSTACK_API_KEY: str | None = None
    GMAIL_OAUTH_TOKEN_JSON: str | None = None
    DISCORD_WEBHOOK_URL: str | None = None
    APPLICANT_ADDRESS_LINE1: str | None = None
    APPLICANT_ADDRESS_LINE2: str | None = None
    APPLICANT_CITY: str | None = None
    APPLICANT_STATE: str | None = None
    APPLICANT_POSTAL_CODE: str | None = None
    APPLICANT_COUNTRY: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
