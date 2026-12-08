from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
import os


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/plakkoledx.db",
        env="DATABASE_URL",
        description="Database connection URL"
    )

    host: str = Field(default="localhost", env="HOST", description="Server host")
    port: int = Field(default=8000, env="PORT", description="Server port")

    discovery_scan_interval: int = Field(
        default=60,
        env="DISCOVERY_SCAN_INTERVAL",
        description="Interval in seconds between discovery scans"
    )
    discovery_timeout: int = Field(
        default=5,
        env="DISCOVERY_TIMEOUT",
        description="Timeout in seconds for discovery scans"
    )

    wled_timeout: int = Field(
        default=10,
        env="WLED_TIMEOUT",
        description="Timeout in seconds for WLED API calls"
    )
    wled_max_retries: int = Field(
        default=3,
        env="WLED_MAX_RETRIES",
        description="Maximum retries for WLED API calls"
    )

    debug: bool = Field(default=False, env="DEBUG", description="Enable debug mode")

    cors_origins: str = Field(
        default="http://localhost:8000,http://127.0.0.1:8000",
        env="CORS_ORIGINS",
        description="Comma-separated list of allowed CORS origins"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

settings = Settings()

if settings.cors_origins:
    cors_origins_list = [origin.strip() for origin in settings.cors_origins.split(",")]
else:
    cors_origins_list = ["*"]
