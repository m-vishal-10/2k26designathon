"""Environment-driven configuration for SENTINEL.

All settings are read from environment variables (optionally loaded from a
``.env`` file in the backend directory). Nothing secret is hardcoded: reviewer
credentials must be supplied through ``SENTINEL_REVIEWERS``.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent

log = logging.getLogger("sentinel.config")


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing env vars win."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


DEFAULT_WEIGHTS = {
    "liveness_agent": 0.25,
    "document_agent": 0.25,
    "identity_agent": 0.20,
    "device_agent": 0.15,
    "graph_agent": 0.15,
}


@dataclass(frozen=True)
class Reviewer:
    reviewer_id: str
    role: str  # analyst | reviewer | senior_reviewer
    token: str
    display_name: str


@dataclass
class Settings:
    data_dir: Path
    database_url: str
    upload_dir: Path
    generated_dir: Path
    model_dir: Path
    max_image_mb: float
    max_video_mb: float
    cors_origins: list[str]
    cors_origin_regex: str | None
    risk_weights: dict[str, float]
    retention_days: int
    challenge_ttl_seconds: int
    hash_salt: str
    reviewers: dict[str, Reviewer] = field(default_factory=dict)
    deepfake_model_path: str = ""
    log_level: str = "INFO"
    frontend_url: str = ""

    def reviewer_by_token(self, token: str | None) -> Reviewer | None:
        if not token:
            return None
        for reviewer in self.reviewers.values():
            if reviewer.token == token:
                return reviewer
        return None


def _parse_reviewers(spec: str) -> dict[str, Reviewer]:
    """Parse ``id:role:token[:Display Name],...``."""
    reviewers: dict[str, Reviewer] = {}
    for chunk in [c.strip() for c in spec.split(",") if c.strip()]:
        parts = chunk.split(":")
        if len(parts) < 3:
            log.warning("Ignoring malformed reviewer entry (expected id:role:token)")
            continue
        rid, role, token = parts[0], parts[1], parts[2]
        name = parts[3] if len(parts) > 3 else rid
        if role not in {"analyst", "reviewer", "senior_reviewer"}:
            log.warning("Ignoring reviewer %s with unknown role %s", rid, role)
            continue
        reviewers[rid] = Reviewer(rid, role, token, name)
    return reviewers


def _parse_weights(raw: str) -> dict[str, float]:
    if not raw:
        return dict(DEFAULT_WEIGHTS)
    try:
        weights = {k: float(v) for k, v in json.loads(raw).items()}
    except (ValueError, TypeError):
        log.warning("SENTINEL_RISK_WEIGHTS is not valid JSON; using defaults")
        return dict(DEFAULT_WEIGHTS)
    merged = {**DEFAULT_WEIGHTS, **{k: v for k, v in weights.items() if k in DEFAULT_WEIGHTS}}
    total = sum(merged.values()) or 1.0
    return {k: v / total for k, v in merged.items()}


@lru_cache
def get_settings() -> Settings:
    data_dir = Path(_env("SENTINEL_DATA_DIR", str(BACKEND_DIR / "data"))).resolve()
    settings = Settings(
        data_dir=data_dir,
        database_url=_env("SENTINEL_DATABASE_URL", f"sqlite:///{data_dir / 'sentinel.db'}"),
        upload_dir=data_dir / "uploads",
        generated_dir=data_dir / "generated",
        model_dir=Path(_env("SENTINEL_MODEL_DIR", str(data_dir / "models"))),
        max_image_mb=float(_env("SENTINEL_MAX_IMAGE_MB", "8")),
        max_video_mb=float(_env("SENTINEL_MAX_VIDEO_MB", "40")),
        cors_origins=[o.strip() for o in _env(
            "SENTINEL_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
        cors_origin_regex=_env("SENTINEL_CORS_ORIGIN_REGEX", "") or None,
        risk_weights=_parse_weights(_env("SENTINEL_RISK_WEIGHTS", "")),
        retention_days=int(_env("SENTINEL_RETENTION_DAYS", "30")),
        challenge_ttl_seconds=int(_env("SENTINEL_CHALLENGE_TTL_SECONDS", "180")),
        hash_salt=_env("SENTINEL_HASH_SALT", ""),
        reviewers=_parse_reviewers(_env("SENTINEL_REVIEWERS", "")),
        deepfake_model_path=_env("SENTINEL_DEEPFAKE_MODEL", ""),
        log_level=_env("SENTINEL_LOG_LEVEL", "INFO"),
        frontend_url=_env("SENTINEL_FRONTEND_URL", "").rstrip("/"),
    )
    if not settings.hash_salt:
        log.warning("SENTINEL_HASH_SALT not set; identifier hashes are unsalted (dev only)")
    if not settings.reviewers:
        log.warning("SENTINEL_REVIEWERS not set; reviewer endpoints will reject all requests")
    for d in (settings.upload_dir, settings.generated_dir, settings.model_dir):
        d.mkdir(parents=True, exist_ok=True)
    return settings
