from __future__ import annotations

import uuid
from datetime import timedelta

import bcrypt
import jwt

from .config import settings
from .models import utcnow


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


# Used to keep login timing similar when the email does not exist.
DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt(rounds=12)).decode("ascii")


def create_token(user_id: str, role: str) -> tuple[str, int]:
    exp = utcnow() + timedelta(minutes=settings.token_minutes)
    payload = {"sub": user_id, "role": role, "jti": str(uuid.uuid4()), "exp": exp, "iat": utcnow()}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm), settings.token_minutes * 60


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
