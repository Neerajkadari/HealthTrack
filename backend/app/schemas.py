from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, StrictInt, field_validator, model_validator


def _iso(d: datetime) -> str:
    return d.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


UTC = Annotated[datetime, PlainSerializer(_iso, return_type=str, when_used="json")]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _password_rules(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes.")
    if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
        raise ValueError("Password must contain at least one letter and one digit.")
    return v


def _clean_name(v: str) -> str:
    v = re.sub(r"\s+", " ", v).strip()
    if len(v) < 2:
        raise ValueError("Name must be at least 2 characters.")
    if len(v) > 120:
        raise ValueError("Name must be at most 120 characters.")
    return v


class RegisterRequest(BaseModel):
    full_name: str
    date_of_birth: date
    gender: Literal["female", "male", "non-binary", "prefer_not_to_say"] | None = None
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    password: str
    confirm_password: str

    @field_validator("full_name")
    @classmethod
    def _n(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("password")
    @classmethod
    def _p(cls, v: str) -> str:
        return _password_rules(v)

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date) -> date:
        today = date.today()
        if v >= today:
            raise ValueError("Date of birth must be in the past.")
        if (today - v).days > 150 * 366:
            raise ValueError("Date of birth is not plausible.")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not re.fullmatch(r"[+()\-\s\d]{6,30}", v):
            raise ValueError("Phone number may only contain digits, spaces, + ( ) -.")
        return v

    @model_validator(mode="after")
    def _match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: str
    role: Literal["patient", "doctor", "admin"]
    full_name: str
    email: str
    patient_id: str | None = None  # public patient ID (patients only)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class RegisterOut(BaseModel):
    message: str
    patient_id: str
    full_name: str
    email: str


class PatientProfile(ORM):
    patient_id: str = Field(validation_alias="public_id")
    full_name: str
    date_of_birth: date
    age: int | None = None
    gender: str | None
    email: str
    phone: str | None
    created_at: UTC
    is_active: bool


class ProfileUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = Field(default=None, max_length=30)
    gender: Literal["female", "male", "non-binary", "prefer_not_to_say"] | None = None
    date_of_birth: date | None = None

    @field_validator("full_name")
    @classmethod
    def _n(cls, v):
        return _clean_name(v) if v is not None else v

    @field_validator("date_of_birth")
    @classmethod
    def _d(cls, v):
        return RegisterRequest._dob(v) if v else v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        return RegisterRequest._phone(v)


class SymptomCreate(BaseModel):
    description: str
    severity: StrictInt = Field(description="Integer from 1 to 10")
    duration: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)
    client_request_id: str | None = Field(default=None, max_length=64)

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        v = re.sub(r"[ \t]+", " ", v).strip()
        if not v:
            raise ValueError("Symptom description is required.")
        if len(v) > 500:
            raise ValueError("Symptom description must be at most 500 characters.")
        return v

    @field_validator("severity")
    @classmethod
    def _sev(cls, v: int) -> int:
        if not 1 <= v <= 10:
            raise ValueError("Severity must be a whole number from 1 to 10.")
        return v

    @field_validator("duration", "notes")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None


class SymptomOut(BaseModel):
    id: str
    patient_id: str
    description: str
    severity: int
    duration: str | None
    notes: str | None
    created_at: UTC
    safety_flags: list[dict] = []


class SymptomPage(BaseModel):
    items: list[SymptomOut]
    total: int
    limit: int
    offset: int


class AnalyzeRequest(BaseModel):
    symptoms: list[str] | None = Field(default=None, max_length=30, description="Model symptom names. If omitted, symptoms are matched from the patient's last 14 days of entries.")


class AssessmentOut(BaseModel):
    id: str
    patient_id: str
    created_at: UTC
    source: str
    model_version: str
    input_symptoms: list[str]
    predicted_condition: str
    model_score: float
    alternatives: list[dict]
    safety_flags: list[dict]
    symptom_log_ids: list[str]
    disclaimer: str


class AccountOut(BaseModel):
    id: str
    role: str
    full_name: str
    email: str
    is_active: bool
    created_at: UTC
    patient_id: str | None = None


class AccountCreate(BaseModel):
    role: Literal["doctor", "admin"]
    full_name: str
    email: EmailStr
    password: str

    @field_validator("full_name")
    @classmethod
    def _n(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("password")
    @classmethod
    def _p(cls, v: str) -> str:
        return _password_rules(v)


class AccountUpdate(BaseModel):
    full_name: str | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def _n(cls, v):
        return _clean_name(v) if v is not None else v


class RoleChange(BaseModel):
    new_role: Literal["doctor", "admin"]


class AuditOut(BaseModel):
    id: str
    actor_id: str | None
    actor_role: str
    actor_name: str | None = None
    action: str
    target_type: str | None
    target_id: str | None
    detail: str | None
    created_at: UTC
