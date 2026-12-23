"""Runtime configuration for the TagSoul advisor service.

All values can be overridden with environment variables so the same code runs
on a laptop (fake model) and on the 5090 host (real Ollama model).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

GROUPS = ("human_only", "free_ai", "constrained_ai")
SCENES = ("room", "outfit")


def ollama_trust_env(url: str) -> bool:
    """Keep local Ollama and SSH forwarding independent of system proxies."""
    return urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    return Path(raw).expanduser().resolve() if raw else default


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw else default


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    image_dir: Path
    catalog_db: Path
    session_db: Path
    log_dir: Path
    ollama_url: str
    model: str
    extract_timeout_s: float
    explain_timeout_s: float
    default_group: str
    staff_token: str
    test_token: str
    image_support: bool
    cors_origins: tuple[str, ...]
    host: str
    port: int
    ranker: str = "rules"
    bge_index: Path | None = None
    bge_model: str = "bge-m3"
    embed_timeout_s: float = 4.0
    learned_model: Path | None = None
    model_concurrency: int = 2
    cookie_secure: bool = False
    handoff_enabled: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        root = _path("TAGSOUL_PROJECT_ROOT", PROJECT_ROOT)
        data_dir = _path("TAGSOUL_DATA_DIR", root / "data")
        return cls(
            project_root=root,
            data_dir=data_dir,
            image_dir=_path("TAGSOUL_IMAGE_DIR", data_dir / "images"),
            catalog_db=_path("TAGSOUL_CATALOG_DB", root / "catalog.sqlite"),
            session_db=_path("TAGSOUL_SESSION_DB", root / "advisor_sessions.sqlite"),
            log_dir=_path("TAGSOUL_LOG_DIR", root / "logs"),
            ollama_url=os.getenv("TAGSOUL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
            model=os.getenv("TAGSOUL_MODEL", "qwen3-vl:4b-instruct"),
            extract_timeout_s=_float("TAGSOUL_EXTRACT_TIMEOUT", 60.0),
            explain_timeout_s=_float("TAGSOUL_EXPLAIN_TIMEOUT", 40.0),
            default_group=os.getenv("TAGSOUL_DEFAULT_GROUP", "constrained_ai"),
            staff_token=os.getenv("TAGSOUL_STAFF_TOKEN", "tagsoul-dev-staff"),
            test_token=os.getenv("TAGSOUL_TEST_TOKEN", "tagsoul-dev-test"),
            image_support=os.getenv("TAGSOUL_IMAGE_SUPPORT", "0") == "1",
            ranker=os.getenv("TAGSOUL_RANKER", "bge"),
            bge_index=_path("TAGSOUL_BGE_INDEX", data_dir / "bge_index.json"),
            bge_model=os.getenv("TAGSOUL_BGE_MODEL", "bge-m3"),
            embed_timeout_s=_float("TAGSOUL_EMBED_TIMEOUT", 4.0),
            learned_model=_path("TAGSOUL_LEARNED_MODEL", root / "evaluation" / "artifacts" / "ranker_logreg_synthetic.json"),
            model_concurrency=int(os.getenv("TAGSOUL_MODEL_CONCURRENCY", "2")),
            cookie_secure=os.getenv("TAGSOUL_COOKIE_SECURE", "0") == "1",
            handoff_enabled=os.getenv("TAGSOUL_HANDOFF_ENABLED", "1") == "1",
            cors_origins=tuple(
                origin.strip()
                for origin in os.getenv(
                    "TAGSOUL_CORS_ORIGINS",
                    "http://localhost:3000,http://127.0.0.1:3000,"
                    "http://localhost:5173,http://127.0.0.1:5173",
                ).split(",")
                if origin.strip()
            ),
            host=os.getenv("TAGSOUL_HOST", "0.0.0.0"),
            port=int(os.getenv("TAGSOUL_PORT", "8000")),
        )

    def validate(self) -> None:
        if self.default_group not in GROUPS:
            raise ValueError(f"TAGSOUL_DEFAULT_GROUP must be one of {GROUPS}")
        if not self.model.strip():
            raise ValueError("TAGSOUL_MODEL must not be empty")
        if self.ranker not in {"rules", "bge", "learned_synthetic"}:
            raise ValueError("Unknown TAGSOUL_RANKER")
        if self.model_concurrency < 1:
            raise ValueError("TAGSOUL_MODEL_CONCURRENCY must be positive")
        if not self.staff_token or not self.test_token:
            raise ValueError("Staff and test tokens must be non-empty")
        if not math.isfinite(self.embed_timeout_s) or self.embed_timeout_s <= 0:
            raise ValueError("TAGSOUL_EMBED_TIMEOUT must be positive and finite")
        if self.cookie_secure and (
            self.staff_token == "tagsoul-dev-staff" or self.test_token == "tagsoul-dev-test"
        ):
            raise ValueError("HTTPS deployments require dedicated staff and test tokens")
