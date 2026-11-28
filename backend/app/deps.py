from __future__ import annotations

from dataclasses import dataclass
from typing import Union

import re
import secrets

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import Admin, Doctor, Patient, RevokedToken
from .security import decode_token, hash_password

bearer = HTTPBearer(auto_error=False)
ROLE_MODEL = {"patient": Patient, "doctor": Doctor, "admin": Admin}


@dataclass
class Principal:
    role: str
    user: Union[Patient, Doctor, Admin]
    jti: str
    exp: int

    @property
    def id(self) -> str:
        return self.user.id


def _unauth(msg: str = "Not authenticated.") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=msg, headers={"WWW-Authenticate": "Bearer"})


def current_principal(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> Principal:
    if creds is None:
        raise _unauth()
    try:
        payload = decode_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise _unauth("Your session has expired. Please sign in again.")
    except jwt.PyJWTError:
        raise _unauth("Invalid session. Please sign in again.")
    model = ROLE_MODEL.get(payload.get("role"))
    if model is None:
        raise _unauth("Invalid session.")
    if db.get(RevokedToken, payload["jti"]) is not None:
        raise _unauth("This session has been signed out.")
    user = db.get(model, payload["sub"])
    if user is None:
        raise _unauth("Account no longer exists.")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="This account has been deactivated.")
    return Principal(role=payload["role"], user=user, jti=payload["jti"], exp=payload["exp"])


def require_roles(*roles: str):
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You do not have permission to perform this action.")
        return p
    return dep


def get_patient_for_access(public_id: str, p: Principal, db: Session, *, write: bool = False) -> Patient:
    """Authorise access to one patient's clinical data. The ID in the URL is never trusted by itself.

    - patient: only their own record (read and write)
    - doctor: any patient, read access (and analysis requests); never writes symptoms
    - admin: no access to clinical data
    """
    forbidden = HTTPException(status.HTTP_403_FORBIDDEN, detail="You do not have access to this patient's records.")
    if p.role == "patient":
        if not isinstance(p.user, Patient) or p.user.public_id != public_id:
            raise forbidden
        return p.user
    if p.role == "doctor" and not write:
        patient = db.query(Patient).filter(Patient.public_id == public_id).one_or_none()
        if patient is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Patient not found.")
        return patient
    raise forbidden


OPEN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


def optional_principal(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> Principal | None:
    """Like current_principal, but when HEALTHTRACK_OPEN_SYMPTOM_API is on, a request with no token returns None.

    A request that does send a token is always fully checked, in both modes.
    """
    if creds is None and settings.open_symptom_api:
        return None
    return current_principal(creds, db)


def open_mode_patient(public_id: str, db: Session, *, create: bool) -> Patient | None:
    """Open mode only: find the patient for this ID. For writes, create a bare demo patient if the ID is new."""
    if not OPEN_ID_RE.match(public_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="patient_id must be 1 to 20 letters, digits, '-' or '_'.")
    patient = db.query(Patient).filter(Patient.public_id == public_id).one_or_none()
    if patient is None and create:
        from datetime import date
        patient = Patient(public_id=public_id, full_name=f"Open-mode patient {public_id}", date_of_birth=date(2000, 1, 1),
                          email=f"{public_id.lower()}@open-mode.invalid", password_hash=hash_password(secrets.token_urlsafe(24)), is_demo=True)
        db.add(patient)
        db.flush()
    return patient
