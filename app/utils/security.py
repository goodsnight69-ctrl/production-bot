import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Any

from jose import jwt
from passlib.context import CryptContext

from app.configs.settings import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def create_access_token(subject: str, payload: dict[str, Any] | None = None) -> str:
    settings = get_settings()
    now = datetime.utcnow()
    claims = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        **(payload or {}),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


def generate_access_code(prefix: str) -> str:
    return f"{prefix.upper()}-{secrets.token_urlsafe(12).replace('-', '').replace('_', '')[:16]}"


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def constant_time_equal(left: str | None, right: str | None) -> bool:
    return bool(left and right) and secrets.compare_digest(left, right)


def fingerprint_hash(*parts: str | None) -> str:
    normalized = "|".join(part or "" for part in parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
