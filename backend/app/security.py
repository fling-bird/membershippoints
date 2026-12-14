from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet

from .config import settings


fernet = Fernet(settings.pii_fernet_key)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    rounds = 310_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        _, raw_rounds, raw_salt, raw_digest = encoded.split("$", 3)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(raw_salt), int(raw_rounds)
        )
        return hmac.compare_digest(digest, base64.b64decode(raw_digest))
    except (ValueError, TypeError):
        return False


def create_token(subject: str, token_type: str, extra: dict[str, Any] | None = None) -> str:
    lifetime = timedelta(minutes=settings.access_minutes) if token_type == "access" else timedelta(days=settings.refresh_days)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + lifetime,
    }
    payload.update(extra or {})
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def encrypt_pii(value: str) -> str:
    return fernet.encrypt(value.strip().encode()).decode()


def decrypt_pii(value: str) -> str:
    return fernet.decrypt(value.encode()).decode()


def pii_hash(value: str) -> str:
    normalized = "".join(value.strip().upper().split())
    return hmac.new(settings.jwt_secret.encode(), normalized.encode(), hashlib.sha256).hexdigest()


def mask_phone(value: str) -> str:
    return value[:3] + "****" + value[-4:] if len(value) >= 7 else "****"


def mask_id_number(value: str) -> str:
    return value[:3] + "***********" + value[-4:] if len(value) >= 8 else "****"



def encrypt_account_password(password: str) -> str:
    # Unlike PII normalization, password whitespace is significant.
    return fernet.encrypt(password.encode()).decode()


def decrypt_account_password(ciphertext: str) -> str:
    return fernet.decrypt(ciphertext.encode()).decode()
