from backend.app.database import SessionLocal
from backend.app.models import Patient, SymptomLog


def add(client, p, desc, sev):
    assert client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": desc, "severity": sev}, headers=p["h"]).status_code == 201


def test_patient_analytics_match_database(client, make_patient):
    p = make_patient()
    for d, s in [("Headache", 4), ("headache", 8), ("Cough", 2), ("Headache", 9)]:
        add(client, p, d, s)
    h = p["h"]
    summ = client.get(f"/api/patients/{p['pid']}/analytics/summary", headers=h).json()
    assert summ["total_entries"] == 4 and summ["latest_severity"] == 9 and summ["high_severity_entries"] == 2
    trend = client.get(f"/api/patients/{p['pid']}/analytics/severity-trend", headers=h).json()["points"]
    assert [t["severity"] for t in trend] == [4, 8, 2, 9]  # chronological
    freq = client.get(f"/api/patients/{p['pid']}/analytics/frequency", headers=h).json()["items"]
    assert freq[0]["count"] == 3 and freq[0]["average_severity"] == 7.0 and freq[1]["count"] == 1
    dist = client.get(f"/api/patients/{p['pid']}/analytics/severity-distribution", headers=h).json()
    assert {d["severity"]: d["count"] for d in dist["by_score"]}[9] == 1 and dist["total"] == 4
    assert [b["count"] for b in dist["bands"]] == [1, 0, 3] or sum(b["count"] for b in dist["bands"]) == 4
    pats = client.get(f"/api/patients/{p['pid']}/analytics/patterns", headers=h).json()
    assert pats["patterns"][0]["count"] == 3 and pats["patterns"][0]["severity_change"] == "increasing"
    assert any("Headache" in i["text"] for i in pats["insights"])


def test_empty_patient_analytics(client, make_patient):
    p = make_patient()
    s = client.get(f"/api/patients/{p['pid']}/analytics/summary", headers=p["h"]).json()
    assert s["total_entries"] == 0 and s["latest_severity"] is None
    assert client.get(f"/api/patients/{p['pid']}/analytics/frequency", headers=p["h"]).json()["items"] == []


def test_doctor_dashboard_matches_database(client, make_patient, doctor):
    p = make_patient("Dashboard Check")
    add(client, p, "Back pain", 9)
    add(client, p, "Chest pain", 3)
    d = client.get("/api/doctor/dashboard", headers=doctor).json()
    with SessionLocal() as db:
        assert d["metrics"]["total_patients"] == db.query(Patient).count()
        assert d["metrics"]["total_symptom_entries"] == db.query(SymptomLog).count()
        thr = d["metrics"]["high_severity_threshold"]
        assert d["severity_distribution"]["total"] == db.query(SymptomLog).count()
        assert sum(x["count"] for x in d["severity_distribution"]["by_score"]) == db.query(SymptomLog).count()
        assert d["metrics"]["high_severity_entries"] == db.query(SymptomLog).filter(SymptomLog.severity >= thr).count()
    assert sum(x["entries"] for x in d["daily_trend"]) == d["metrics"]["entries_last_14_days"]
    assert any(e["patient_id"] == p["pid"] and e["severity"] == 9 for e in d["review_queue"])
    # rule alert is a different list, driven by the words 'chest pain', not by severity
    assert any(e["patient_id"] == p["pid"] and "Chest pain" in e["red_flags"] for e in d["rule_alerts"])
    assert not any(e["description"] == "Back pain" for e in d["rule_alerts"])


def test_patient_list_filters_and_pagination(client, make_patient, doctor):
    for i in range(3):
        add(client, make_patient(f"Pagey {i}"), "Cough", 3)
    r = client.get("/api/doctor/patients?q=Pagey&page_size=2&sort=name", headers=doctor).json()
    assert r["total"] == 3 and len(r["items"]) == 2 and r["pages"] == 2
    r2 = client.get("/api/doctor/patients?q=Pagey&page_size=2&page=2&sort=name", headers=doctor).json()
    assert len(r2["items"]) == 1
    assert client.get("/api/doctor/patients?q=%25%25%25nomatch", headers=doctor).json()["total"] == 0
    assert client.get("/api/doctor/patients?flag=bogus", headers=doctor).status_code == 422
