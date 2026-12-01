"""Configuração explícita, sem dependência de arquivos .env."""

from dataclasses import dataclass, field
from pathlib import Path
import os
from urllib.parse import quote, urlencode

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_DATABASE_URL = "postgresql:///radar_academico?" + urlencode({
    "host": str(BASE_DIR / "data" / "pgsocket"),
    "port": 5432,
}, quote_via=quote)


@dataclass(frozen=True)
class Settings:
    database_url: str | None = field(default_factory=lambda: os.environ.get("DATABASE_URL") or None,
                                    repr=False)
    require_postgres: bool = field(default_factory=lambda: os.environ.get("RADAR_REQUIRE_POSTGRES") == "1")
    # SQLite permanece disponível para testes que fornecem um arquivo temporário.
    database_path: Path | None = None
    seed: bool = field(default_factory=lambda: os.environ.get("RADAR_SEED", "1") == "1")
    session_hours: int = 8
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        item.strip() for item in os.environ.get(
            "RADAR_CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000"
        ).split(",") if item.strip()
    ))

    def __post_init__(self):
        if self.require_postgres and not self.database_url:
            raise ValueError("Configure DATABASE_URL para usar PostgreSQL nesta publicação.")
        if self.database_url is None and self.database_path is None:
            object.__setattr__(self, "database_url", LOCAL_DATABASE_URL)
        if self.database_url and not self.database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("DATABASE_URL deve ser uma URL PostgreSQL.")

