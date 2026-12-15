"""Configuration management for Elephant service."""

import logging
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yml"


class ProviderConfig(BaseModel):
    """Configuration for a carbon intensity provider."""

    api_token: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    resolution: Optional[str] = None


class DatabaseConfig(BaseModel):
    """Configuration for the database."""

    url: str


class Source(BaseModel):
    """Configuration for a region to fetch data for."""

    region: str
    provider: str
    api_token: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    resolution: Optional[str] = None
    update_interval: Optional[int] = Field(default=None, ge=1)
    only_get_current: bool = False
    primary: bool = False


class CronConfig(BaseModel):
    """Configuration for background polling."""

    run_cron_checker_seconds: int = Field(default=300, ge=1)
    sources: list[Source] = Field(default_factory=list)


class LoggingConfig(BaseModel):
    """Configuration for logging."""

    level: str = Field(default="INFO")


class CORSConfig(BaseModel):
    """Configuration for CORS."""

    allow_origins: list[str] = Field(default_factory=list)
    allow_credentials: bool = Field(default=False)
    allow_methods: list[str] = Field(default_factory=lambda: ["*"])
    allow_headers: list[str] = Field(default_factory=lambda: ["*"])


class Config(BaseModel):
    """Main configuration for Elephant service."""

    database: DatabaseConfig
    cron: CronConfig = Field(default_factory=CronConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    cors: CORSConfig = Field(default_factory=CORSConfig)


def load_config(config_path: Optional[Path] = None) -> Config:
    """Load configuration from YAML file."""
    if config_path is None:
        config_path = DEFAULT_CONFIG_PATH

    if not config_path.exists():
        raise FileNotFoundError(
            f"Configuration file not found: {config_path}. "
            f"Copy config.example.yml to config.yml and configure your API tokens."
        )

    logger.info("Loading configuration from %s", config_path)

    with open(config_path, "r", encoding="utf-8") as f:
        config_data = yaml.safe_load(f)

    try:
        return Config(**config_data)
    except Exception as e:
        raise ValueError(f"Invalid configuration: {e}") from e


try:
    # Load configuration eagerly so callers can simply import `config`
    config: Config = load_config()
except Exception:
    logger.exception("Failed to load configuration")
    raise
