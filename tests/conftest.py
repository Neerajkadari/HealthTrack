import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="healthtrack-test-")
os.environ["HEALTHTRACK_DATABASE_URL"] = f"sqlite:///{(Path(_tmp) / 'test.db').as_posix()}"
os.environ["HEALTHTRACK_SECRET_KEY"] = "test-secret-key-not-for-production-0123456789"
os.environ["HEALTHTRACK_MAX_FAILED_LOGINS"] = "5"

import itertools  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app.database import SessionLocal  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Admin, Doctor  # noqa: E402
from backend.app.security import hash_password  # noqa: E402

_n = itertools.count(1)
PW = "Test-Pass-123"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def register(client, name="Test Patient", email=None, **extra):
    email = email or f"patient{next(_n)}@example.com"
    body = {"full_name": name, "date_of_birth": "1990-05-01", "gender": "female", "email": email, "phone": "+91 98765 43210",
            "password": PW, "confirm_password": PW, **extra}
    return client.post("/api/auth/register", json=body), email


def login(client, email, password=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return r


def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def make_patient(client):
    def _make(name="Test Patient"):
        r, email = register(client, name)
        assert r.status_code == 201, r.text
        pid = r.json()["patient_id"]
        tok = login(client, email).json()["access_token"]
        return {"pid": pid, "email": email, "h": auth(tok), "token": tok}
    return _make


def _staff(model, email, name):
    with SessionLocal() as db:
        if not db.query(model).filter(model.email == email).first():
            db.add(model(full_name=name, email=email, password_hash=hash_password(PW)))
            db.commit()


@pytest.fixture(scope="session")
def doctor(client):
    _staff(Doctor, "doc@example.com", "Dr Test")
    return auth(login(client, "doc@example.com").json()["access_token"])


@pytest.fixture(scope="session")
def admin(client):
    _staff(Admin, "adm@example.com", "Admin Test")
    return auth(login(client, "adm@example.com").json()["access_token"])
