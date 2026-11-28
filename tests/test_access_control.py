import pytest


def add(client, p, desc, sev=4):
    return client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": desc, "severity": sev}, headers=p["h"])


def test_patient_isolation_both_directions(client, make_patient):
    a, b = make_patient("Patient A"), make_patient("Patient B")
    sa = add(client, a, "A-only headache").json()
    sb = add(client, b, "B-only cough").json()
    # each sees own data
    assert [i["description"] for i in client.get(f"/api/patients/{a['pid']}/symptoms", headers=a["h"]).json()["items"]] == ["A-only headache"]
    assert [i["description"] for i in client.get(f"/api/patients/{b['pid']}/symptoms", headers=b["h"]).json()["items"]] == ["B-only cough"]
    # cross-access blocked on every verb and sub-resource
    for who, other, other_sym in ((a, b, sb), (b, a, sa)):
        pid = other["pid"]
        assert client.get(f"/api/patients/{pid}/symptoms", headers=who["h"]).status_code == 403
        assert client.post(f"/api/patients/{pid}/symptoms", json={"description": "x", "severity": 3}, headers=who["h"]).status_code == 403
        assert client.get(f"/api/patients/{pid}/symptoms/{other_sym['id']}", headers=who["h"]).status_code == 403
        for sub in ("summary", "severity-trend", "frequency", "severity-distribution", "patterns"):
            assert client.get(f"/api/patients/{pid}/analytics/{sub}", headers=who["h"]).status_code == 403
        assert client.get(f"/api/patients/{pid}/assessments", headers=who["h"]).status_code == 403
        assert client.post(f"/api/patients/{pid}/assessments", json={"symptoms": ["Cough"]}, headers=who["h"]).status_code == 403
    # nothing leaked into either history
    assert client.get(f"/api/patients/{a['pid']}/symptoms", headers=a["h"]).json()["total"] == 1


def test_patient_cannot_read_other_patients_assessment(client, make_patient):
    a, b = make_patient(), make_patient()
    r = client.post(f"/api/patients/{a['pid']}/assessments", json={"symptoms": ["Cough", "High Fever"]}, headers=a["h"])
    assert r.status_code == 201
    aid = r.json()["id"]
    assert client.get(f"/api/assessments/{aid}", headers=a["h"]).status_code == 200
    assert client.get(f"/api/assessments/{aid}", headers=b["h"]).status_code == 404


def test_unauthenticated_blocked(client, make_patient):
    p = make_patient()
    pid = p["pid"]
    urls = [("get", f"/api/patients/{pid}/symptoms"), ("post", f"/api/patients/{pid}/symptoms"), ("get", "/api/patients/me"),
            ("get", f"/api/patients/{pid}/analytics/summary"), ("get", "/api/doctor/dashboard"), ("get", "/api/doctor/patients"),
            ("get", f"/api/doctor/patients/{pid}"), ("get", "/api/admin/overview"), ("get", "/api/admin/audit"), ("get", "/api/ml/info"),
            ("get", "/api/auth/me"), ("post", f"/api/patients/{pid}/assessments")]
    for verb, url in urls:
        r = getattr(client, verb)(url, **({"json": {}} if verb == "post" else {}))
        assert r.status_code == 401, (url, r.status_code)


def test_doctor_can_search_open_and_read_history(client, make_patient, doctor):
    p = make_patient("Searchable Zebra")
    add(client, p, "Headache", 6)
    add(client, p, "Headache", 8)
    by_name = client.get("/api/doctor/patients?q=zebra", headers=doctor).json()
    assert any(i["patient_id"] == p["pid"] for i in by_name["items"])
    by_id = client.get(f"/api/doctor/patients?q={p['pid']}", headers=doctor).json()
    assert by_id["total"] == 1 and by_id["items"][0]["total_entries"] == 2
    detail = client.get(f"/api/doctor/patients/{p['pid']}", headers=doctor).json()
    assert detail["profile"]["patient_id"] == p["pid"] and detail["summary"]["total_entries"] == 2
    assert len(detail["history"]) == 2 and len(detail["severity_trend"]) == 2
    assert detail["frequency"][0]["count"] == 2 and detail["patterns"][0]["symptom"] == "Headache"
    hist = client.get(f"/api/patients/{p['pid']}/symptoms", headers=doctor).json()
    assert hist["total"] == 2
    assert client.get("/api/doctor/patients/HT-P-2000-00000", headers=doctor).status_code == 404


def test_doctor_cannot_write_symptoms_for_patient(client, make_patient, doctor):
    p = make_patient()
    r = client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "x", "severity": 3}, headers=doctor)
    assert r.status_code == 403


def test_patient_cannot_use_doctor_or_admin_endpoints(client, make_patient):
    p = make_patient()
    for url in ("/api/doctor/dashboard", "/api/doctor/patients", f"/api/doctor/patients/{p['pid']}", "/api/admin/overview", "/api/admin/accounts", "/api/admin/audit"):
        assert client.get(url, headers=p["h"]).status_code == 403, url


def test_doctor_cannot_use_admin_endpoints(client, doctor):
    for url in ("/api/admin/overview", "/api/admin/accounts", "/api/admin/audit"):
        assert client.get(url, headers=doctor).status_code == 403
    assert client.post("/api/admin/accounts", json={"role": "doctor", "full_name": "X Y", "email": "x@example.com", "password": "Test-Pass-123"}, headers=doctor).status_code == 403


def test_admin_cannot_read_clinical_data(client, make_patient, admin):
    p = make_patient()
    assert client.get(f"/api/patients/{p['pid']}/symptoms", headers=admin).status_code == 403
    assert client.get("/api/doctor/dashboard", headers=admin).status_code == 403
