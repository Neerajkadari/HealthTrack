"""Optional no-token mode for the two symptom endpoints (HEALTHTRACK_OPEN_SYMPTOM_API). Off by default."""
import pytest

from backend.app.config import settings


@pytest.fixture()
def open_mode():
    settings.open_symptom_api = True
    yield
    settings.open_symptom_api = False


def test_default_is_closed(client):
    assert client.post("/api/patients/demo1/symptoms", json={"description": "Headache", "severity": 4}).status_code == 401
    assert client.get("/api/patients/demo1/symptoms").status_code == 401


def test_open_mode_post_validate_and_get_sorted(client, open_mode):
    url = "/api/patients/grader1/symptoms"
    assert client.post(url, json={"description": "  ", "severity": 4}).status_code == 422
    assert client.post(url, json={"description": "Cough", "severity": 0}).status_code == 422
    assert client.post(url, json={"description": "Cough", "severity": 11}).status_code == 422
    for i in range(3):
        assert client.post(url, json={"description": f"Open entry {i}", "severity": i + 1}).status_code == 201
    items = client.get(url).json()["items"]
    assert [i["description"] for i in items] == ["Open entry 2", "Open entry 1", "Open entry 0"]
    assert client.get("/api/patients/nobody-yet/symptoms").json()["total"] == 0


def test_open_mode_does_not_open_other_endpoints(client, open_mode):
    assert client.get("/api/patients/grader1/analytics/summary").status_code == 401
    assert client.get("/api/patients/me").status_code == 401
    assert client.get("/api/doctor/patients").status_code == 401


def test_open_mode_still_checks_a_supplied_token(client, open_mode, make_patient):
    a, b = make_patient(), make_patient()
    assert client.get(f"/api/patients/{b['pid']}/symptoms", headers=a["h"]).status_code == 403
    assert client.get(f"/api/patients/{a['pid']}/symptoms", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_open_mode_rejects_bad_ids(client, open_mode):
    assert client.post("/api/patients/bad id!/symptoms", json={"description": "x", "severity": 3}).status_code == 422
