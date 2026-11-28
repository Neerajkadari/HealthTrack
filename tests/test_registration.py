import re
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models import Patient
from tests.conftest import PW, register


def test_register_generates_patient_id(client):
    r, email = register(client)
    assert r.status_code == 201
    body = r.json()
    assert re.fullmatch(r"HT-P-\d{4}-\d{5}", body["patient_id"])
    assert body["message"] == "Patient registration successful."
    assert "password" not in r.text.lower().replace("password_hash", "")


def test_client_supplied_patient_id_is_ignored(client):
    r, _ = register(client, patient_id="HT-P-1999-99999")
    assert r.status_code == 201
    assert r.json()["patient_id"] != "HT-P-1999-99999"


def test_same_name_gets_different_ids(client):
    a, _ = register(client, "Jane Same")
    b, _ = register(client, "Jane Same")
    assert a.json()["patient_id"] != b.json()["patient_id"]


def test_ids_are_sequential_and_unique(client):
    ids = [register(client)[0].json()["patient_id"] for _ in range(3)]
    nums = [int(i.split("-")[-1]) for i in ids]
    assert nums == sorted(nums) and len(set(ids)) == 3


def test_concurrent_registrations_get_unique_ids(client):
    def go(_):
        with TestClient(app) as c:
            r, _ = register(c, "Race Condition")
            return r.status_code, r.json().get("patient_id")
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(go, range(24)))
    assert all(code == 201 for code, _ in results), results
    ids = [pid for _, pid in results]
    assert len(set(ids)) == 24


def test_password_is_stored_hashed(client):
    r, email = register(client)
    with SessionLocal() as db:
        p = db.query(Patient).filter(Patient.email == email).one()
        assert p.password_hash != PW and p.password_hash.startswith("$2") and PW not in p.password_hash
        assert p.public_id == r.json()["patient_id"] and len(p.id) == 36


def test_duplicate_email_rejected_case_insensitive(client):
    r, email = register(client)
    r2, _ = register(client, email=email.upper())
    assert r2.status_code == 409


def test_invalid_registration_rejected(client):
    base = {"full_name": "A B", "date_of_birth": "1990-01-01", "email": "x@example.com", "password": PW, "confirm_password": PW}
    cases = [
        {"email": "not-an-email"}, {"password": "short1", "confirm_password": "short1"},
        {"password": "onlyletters", "confirm_password": "onlyletters"}, {"confirm_password": "Different-123"},
        {"full_name": " "}, {"date_of_birth": "2999-01-01"}, {"phone": "abc"}, {"gender": "unknown"},
    ]
    for c in cases:
        r = client.post("/api/auth/register", json={**base, **c})
        assert r.status_code == 422, (c, r.text)
        assert r.json()["detail"]


def test_login_logout_and_me(client, make_patient):
    p = make_patient("Login Person")
    me = client.get("/api/auth/me", headers=p["h"]).json()
    assert me["role"] == "patient" and me["patient_id"] == p["pid"]
    assert client.post("/api/auth/logout", headers=p["h"]).status_code == 204
    assert client.get("/api/auth/me", headers=p["h"]).status_code == 401  # token revoked


def test_wrong_password_and_lockout(client):
    r, email = register(client)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": email, "password": "Wrong-pass-1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": PW}).status_code == 429


def test_invalid_and_expired_tokens(client, monkeypatch):
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    from backend.app import security
    import jwt, time
    from backend.app.config import settings
    expired = jwt.encode({"sub": "x", "role": "patient", "jti": "j", "exp": int(time.time()) - 10}, settings.secret_key, algorithm="HS256")
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


def test_profile_update(client, make_patient):
    p = make_patient()
    r = client.patch("/api/patients/me", json={"phone": "+1 555 0100", "full_name": "New Name"}, headers=p["h"])
    assert r.status_code == 200 and r.json()["full_name"] == "New Name"
    assert client.patch("/api/patients/me", json={"full_name": "x"}, headers=p["h"]).status_code == 422
    assert client.get("/api/patients/me", headers=p["h"]).json()["patient_id"] == p["pid"]
