"""Settings read from environment variables (prefix BR_)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CORS = "http://localhost:5173,http://127.0.0.1:8000"
_TRUE = {"1", "true", "yes", "on"}
# backend/src/blast_radius/config.py -> repository root / frontend / dist
DEFAULT_STATIC_DIR = str(Path(__file__).resolve().parents[3] / "frontend" / "dist")


@dataclass(frozen=True)
class Settings:
    store_path: str = "data/demo.rl"
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(DEFAULT_CORS.split(",")))
    read_only: bool = False
    log_level: str = "INFO"
    static_dir: str = DEFAULT_STATIC_DIR

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        origins = e.get("BR_CORS_ORIGINS", DEFAULT_CORS)
        return cls(
            store_path=e.get("BR_STORE", "data/demo.rl"),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            read_only=e.get("BR_READ_ONLY", "").strip().lower() in _TRUE,
            log_level=e.get("BR_LOG_LEVEL", "INFO").upper(),
            static_dir=e.get("BR_STATIC_DIR", DEFAULT_STATIC_DIR),
        )
