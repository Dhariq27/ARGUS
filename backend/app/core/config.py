"""Application settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_dotenv() -> None:
    """Minimal .env loader so local runs pick up settings without extra dependencies."""
    for candidate in (REPO_ROOT / ".env", REPO_ROOT / "backend" / ".env"):
        if not candidate.exists():
            continue
        try:
            content = candidate.read_text(encoding="utf-8")
        except Exception:
            content = candidate.read_text(encoding="latin-1")
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.split(" #", 1)[0].strip().strip('"').strip("'")   # allow trailing comments
            os.environ.setdefault(k.strip(), v)


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    # The single database: Supabase PostgreSQL, from DATABASE_URL in the project .env. No fallback database.
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    demo_data_dir: Path = field(default_factory=lambda: Path(os.getenv(
        "DEMO_DATA_DIR", str(REPO_ROOT / "data" / "synthetic"))))
    upload_dir: Path = field(default_factory=lambda: Path(os.getenv(
        "UPLOAD_DIR", str(REPO_ROOT / "data" / "raw"))))
    model_dir: Path = field(default_factory=lambda: Path(os.getenv("MODEL_DIR", str(REPO_ROOT / "models"))))
    # LLM brief generation (optional). Without a key the deterministic template brief is used.
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "anthropic"))
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-sonnet-5-5"))
    llm_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "30")))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")))
    # SIU capacity used to size the "recommended this week" set
    siu_weekly_case_capacity: int = field(default_factory=lambda: int(os.getenv("SIU_WEEKLY_CASE_CAPACITY", "15")))
    # Investigator PWA sign-in. Without a secret, a random one is generated per process (sessions end on restart).
    investigator_auth_secret: str = field(default_factory=lambda: os.getenv("INVESTIGATOR_AUTH_SECRET", ""))
    investigator_demo_password: str = field(default_factory=lambda: os.getenv("INVESTIGATOR_DEMO_PASSWORD",
                                                                              "nexus-demo"))
    investigator_session_hours: float = field(default_factory=lambda: float(os.getenv("INVESTIGATOR_SESSION_HOURS",
                                                                                      "10")))


settings = Settings()
