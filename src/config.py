"""Configuration management loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    mysql_host: str = os.getenv("MYSQL_HOST", "127.0.0.1")
    mysql_port: int = int(os.getenv("MYSQL_PORT", "3306"))
    mysql_user: str = os.getenv("MYSQL_USER", "root")
    mysql_password: str = os.getenv("MYSQL_PASSWORD", "")
    mysql_database: str = os.getenv("MYSQL_DATABASE", "ecommerce_dw")
    etl_source: str = os.getenv("ETL_SOURCE", "csv")
    api_base_url: str = os.getenv("API_BASE_URL", "https://fakestoreapi.com").rstrip("/")
    api_timeout_seconds: int = int(os.getenv("API_TIMEOUT_SECONDS", "15"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
    raw_data_dir: Path = PROJECT_ROOT / os.getenv("RAW_DATA_DIR", "data/raw")
    log_dir: Path = PROJECT_ROOT / os.getenv("LOG_DIR", "logs")
    schema_sql_path: Path = PROJECT_ROOT / "sql" / "01_schema.sql"

    def mysql_url(self, include_database: bool = True) -> str:
        user = quote_plus(self.mysql_user)
        password = quote_plus(self.mysql_password)
        db_part = f"/{self.mysql_database}" if include_database else ""
        return f"mysql+pymysql://{user}:{password}@{self.mysql_host}:{self.mysql_port}{db_part}?charset=utf8mb4"
