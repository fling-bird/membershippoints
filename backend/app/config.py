from __future__ import annotations

import base64
import hashlib
import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path


def _load_env_file() -> None:
    explicit = os.getenv("APP_ENV_FILE")
    path = Path(explicit) if explicit else Path(__file__).resolve().parents[1] / ".env"
    if explicit and not path.is_file():
        raise RuntimeError("Configured APP_ENV_FILE does not exist")
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    database_url: str = os.getenv("DATABASE_URL", "sqlite+pysqlite:///./membershippoints.db")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    oss_access_key_id: str = os.getenv("OSS_ACCESS_KEY_ID", "").strip()
    oss_access_key_secret: str = os.getenv("OSS_ACCESS_KEY_SECRET", "").strip()
    oss_endpoint: str = os.getenv("OSS_ENDPOINT", "").strip()
    oss_region: str = os.getenv("OSS_REGION", "").strip()
    oss_bucket: str = os.getenv("OSS_BUCKET", "").strip()
    oss_key_prefix: str = os.getenv("OSS_KEY_PREFIX", "membershippoints/client/").strip()
    oss_public_base_url: str = (os.getenv("OSS_PUBLIC_BASE_URL", "") or os.getenv("OSS_PUBLIC_DOMAIN", "")).strip()
    oss_upload_ttl_seconds: int = int(os.getenv("OSS_UPLOAD_TTL_SECONDS", "3600"))
    oss_download_ttl_seconds: int = int(os.getenv("OSS_SIGN_TTL_SECONDS", "900"))
    oss_max_upload_bytes: int = int(os.getenv("OSS_MAX_UPLOAD_BYTES", "268435456"))
    jwt_secret: str = os.getenv("JWT_SECRET", "development-only-secret-change-me-32-bytes")
    pii_key_material: str = os.getenv("PII_KEY", "development-only-pii-key")
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
    access_minutes: int = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))
    refresh_days: int = int(os.getenv("REFRESH_TOKEN_DAYS", "30"))
    auto_create_schema: bool = _bool("AUTO_CREATE_SCHEMA", False)
    inline_scheduler_enabled: bool = _bool("INLINE_SCHEDULER_ENABLED", True)
    inline_scheduler_interval_seconds: int = int(os.getenv("INLINE_SCHEDULER_INTERVAL_SECONDS", "10"))
    login_ip_limit_per_minute: int = int(os.getenv("LOGIN_IP_LIMIT_PER_MINUTE", "20"))
    login_max_failures: int = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
    login_lock_minutes: int = int(os.getenv("LOGIN_LOCK_MINUTES", "15"))

    @property
    def trusted_proxies(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        raw = os.getenv("TRUSTED_PROXIES", "127.0.0.1/32,::1/128")
        return [ipaddress.ip_network(x.strip(), strict=False) for x in raw.split(",") if x.strip()]

    @property
    def pii_fernet_key(self) -> bytes:
        digest = hashlib.sha256(self.pii_key_material.encode()).digest()
        return base64.urlsafe_b64encode(digest)

    @property
    def client_origins(self) -> list[str]:
        defaults = "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174,tauri://localhost,https://tauri.localhost"
        return [x.strip() for x in os.getenv("CLIENT_ORIGINS", defaults).split(",") if x.strip()]


settings = Settings()


def validate_production_settings() -> None:
    if settings.app_env.lower() not in {"production", "prod"}:
        return
    unsafe = []
    if settings.jwt_secret.startswith("development-") or len(settings.jwt_secret) < 32:
        unsafe.append("JWT_SECRET")
    if settings.pii_key_material.startswith("development-") or len(settings.pii_key_material) < 24:
        unsafe.append("PII_KEY")
    if settings.admin_password == "ChangeMe123!":
        unsafe.append("ADMIN_PASSWORD")
    if settings.auto_create_schema:
        unsafe.append("AUTO_CREATE_SCHEMA")
    if unsafe:
        raise RuntimeError(f"Unsafe production configuration: {', '.join(unsafe)}")
