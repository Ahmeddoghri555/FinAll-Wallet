import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_ENV: str = os.getenv("APP_ENV", "development")
    API_PREFIX: str = os.getenv("API_PREFIX", "/api/v1")
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "change-me-in-dev")
    JWT_ACCESS_EXPIRE_MINUTES: int = int(os.getenv("JWT_ACCESS_EXPIRE_MINUTES", "20"))
    JWT_REFRESH_EXPIRE_DAYS: int = int(os.getenv("JWT_REFRESH_EXPIRE_DAYS", "7"))
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://finall_user:finall_pass@localhost:5432/finall_db",
    )
    TEST_DATABASE_URL: str = os.getenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://finall_user:finall_pass@localhost:5432/finall_test_db",
    )
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    ]
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    DEFAULT_TX_LIMIT_MILLIMES: int = int(os.getenv("DEFAULT_TX_LIMIT_MILLIMES", "1000000"))
    DEFAULT_DAILY_LIMIT_MILLIMES: int = int(os.getenv("DEFAULT_DAILY_LIMIT_MILLIMES", "3000000"))


settings = Settings()
