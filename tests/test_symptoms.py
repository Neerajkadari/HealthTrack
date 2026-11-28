import json
import time

import pytest

from backend.app.database import SessionLocal
from backend.app.models import MLAssessment, SymptomLog


def post(client, p, **kw):
    body = {"description": "Headache", "severity": 5, **kw}
    return client.post(f"/api/patients/{p['pid']}/symptoms", json=body, headers=p["h"])


def test_add_one_and_many_persist(client, make_patient):
    p = make_patient()
    r = post(client, p, description="  Headache  ", severity=6, duration="2 days", notes="evening")
    assert r.status_code == 201
    d = r.json()
    assert d["description"] == "Headache" and d["severity"] == 6 and d["duration"] == "2 days" and d["created_at"].endswith("Z")
    for i in range(4):
        assert post(client, p, description=f"Symptom {i}", severity=i + 1).status_code == 201
    got = client.get(f"/api/patients/{p['pid']}/symptoms", headers=p["h"]).json()
    assert got["total"] == 5 and len(got["items"]) == 5


@pytest.mark.parametrize("desc", ["", "   ", "\n\t "])
def test_empty_or_whitespace_description_rejected(client, make_patient, desc):
    p = make_patient()
    assert post(client, p, description=desc).status_code == 422


def test_missing_and_too_long_description(client, make_patient):
    p = make_patient()
    assert client.post(f"/api/patients/{p['pid']}/symptoms", json={"severity": 3}, headers=p["h"]).status_code == 422
    assert post(client, p, description="x" * 501).status_code == 422


@pytest.mark.parametrize("sev,code", [(1, 201), (10, 201), (0, 422), (11, 422), (-3, 422), (5.5, 422), ("5", 422), ("high", 422), (None, 422), (True, 422)])
def test_severity_boundaries_and_types(client, make_patient, sev, code):
    p = make_patient()
    assert post(client, p, severity=sev).status_code == code


def test_timestamps_and_newest_first(client, make_patient):
    p = make_patient()
    before = time.time()
    for i in range(3):
        post(client, p, description=f"Entry {i}")
        time.sleep(0.02)
    items = client.get(f"/api/patients/{p['pid']}/symptoms", headers=p["h"]).json()["items"]
    assert [i["description"] for i in items] == ["Entry 2", "Entry 1", "Entry 0"]
    stamps = [i["created_at"] for i in items]
    assert stamps == sorted(stamps, reverse=True)
    with SessionLocal() as db:  # server-side UTC timestamp, not client supplied
        row = db.query(SymptomLog).filter(SymptomLog.description == "Entry 0").one()
        assert abs(row.created_at.timestamp() - before) < 3600 * 24


def test_client_cannot_set_timestamp(client, make_patient):
    p = make_patient()
    r = post(client, p, created_at="2000-01-01T00:00:00Z")
    assert r.status_code == 201 and not r.json()["created_at"].startswith("2000")


def test_idempotent_double_submit(client, make_patient):
    p = make_patient()
    a = post(client, p, client_request_id="abc-123")
    b = post(client, p, client_request_id="abc-123")
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert client.get(f"/api/patients/{p['pid']}/symptoms", headers=p["h"]).json()["total"] == 1


def test_get_single_record_and_pagination(client, make_patient):
    p = make_patient()
    ids = [post(client, p, description=f"S{i}").json()["id"] for i in range(5)]
    one = client.get(f"/api/patients/{p['pid']}/symptoms/{ids[0]}", headers=p["h"])
    assert one.status_code == 200 and one.json()["description"] == "S0"
    page = client.get(f"/api/patients/{p['pid']}/symptoms?limit=2&offset=1", headers=p["h"]).json()
    assert page["total"] == 5 and [i["description"] for i in page["items"]] == ["S3", "S2"]


def test_red_flag_rule_is_separate_from_severity(client, make_patient):
    p = make_patient()
    low = post(client, p, description="Chest pain", severity=2).json()
    assert [f["code"] for f in low["safety_flags"]] == ["chest_pain"]  # fires on words, even at severity 2
    high = post(client, p, description="Sore knee", severity=10).json()
    assert high["safety_flags"] == []  # severity alone never raises a red flag
    neg = post(client, p, description="No chest pain, just a cough", severity=3).json()
    assert neg["safety_flags"] == []


def test_ml_failure_does_not_break_logging(client, make_patient, monkeypatch):
    from backend.app.services import ml_service
    def boom(*a, **k):
        raise RuntimeError("model exploded")
    monkeypatch.setattr(ml_service, "run_assessment", boom)
    p = make_patient()
    r = post(client, p, description="Cough", severity=4)
    assert r.status_code == 201
    assert client.get(f"/api/patients/{p['pid']}/symptoms", headers=p["h"]).json()["total"] == 1
