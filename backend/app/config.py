from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def _secret_key() -> str:
    key = os.environ.get("HEALTHTRACK_SECRET_KEY")
    if key:
        return key
    # No key configured: generate one once and keep it next to the (git-ignored) database.
    path = ROOT / "database" / ".secret_key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


class Settings:
    database_url: str = os.environ.get("HEALTHTRACK_DATABASE_URL", f"sqlite:///{(ROOT / 'database' / 'healthtrack.db').as_posix()}")
    secret_key: str = _secret_key()
    token_minutes: int = int(os.environ.get("HEALTHTRACK_TOKEN_MINUTES", "60"))
    cors_origins: list[str] = [o.strip() for o in os.environ.get("HEALTHTRACK_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
    max_failed_logins: int = int(os.environ.get("HEALTHTRACK_MAX_FAILED_LOGINS", "5"))
    lockout_minutes: int = int(os.environ.get("HEALTHTRACK_LOCKOUT_MINUTES", "10"))
    # Off by default. When on, the two symptom endpoints (POST/GET /api/patients/{id}/symptoms) accept requests with no
    # token, so a reviewer can try them with plain curl. Every other endpoint still needs a login.
    open_symptom_api: bool = os.environ.get("HEALTHTRACK_OPEN_SYMPTOM_API", "").strip().lower() in ("1", "true", "yes", "on")
    high_severity_threshold: int = 7
    jwt_algorithm: str = "HS256"


settings = Settings()
