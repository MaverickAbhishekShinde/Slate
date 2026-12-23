from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/slate.db").strip())
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("SLATE_DATA_DIR", "./data")).resolve())
    cors_origins: list[str] = field(
        default_factory=lambda: [
            o.strip() for o in os.getenv("SLATE_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()
        ]
    )
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "").strip())
    max_result_rows: int = field(default_factory=lambda: int(os.getenv("SLATE_MAX_RESULT_ROWS", "10000")))
    max_groups: int = field(default_factory=lambda: int(os.getenv("SLATE_MAX_GROUPS", "50000")))
    timeout_ms: int = field(default_factory=lambda: int(os.getenv("SLATE_TIMEOUT_MS", "60000")))
    max_memory_mb: int = field(default_factory=lambda: int(os.getenv("SLATE_MAX_MEMORY_MB", "1024")))
    prompts_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "prompts"
    )

    @property
    def uploads_dir(self) -> Path:
        p = self.data_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def parquet_dir(self) -> Path:
        p = self.data_dir / "parquet"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def has_ai(self) -> bool:
        return bool(self.gemini_api_key)


settings = Settings()
