import json
import re

import pytest

from ml.model import MODEL_VERSION, get_model
from ml.safety import check_red_flags, match_vocabulary


def test_model_loads_and_infers():
    m = get_model()
    assert len(m.feature_names) == 132 and len(m.conditions) == 41
    pred = m.predict(["Itching", "Skin Rash", "Nodal Skin Eruptions"])
    assert pred.condition == "Fungal infection" and 0 < pred.score <= 1 and len(pred.alternatives) == 3


def test_model_receives_expected_input_format():
    m = get_model()
    v = m.vector(["Cough", "High Fever"])
    assert v.shape == (132,) and set(v.tolist()) <= {0, 1} and v.sum() == 2
    with pytest.raises(ValueError):
        m.vector(["Not A Symptom"])
    with pytest.raises(ValueError):
        m.predict([])


def test_bundled_accuracy_is_reported_honestly():
    m = get_model()
    assert m.bundled_test_accuracy is not None and m.n_test_rows == 42  # measured on bundled file only


def test_manual_assessment_saved_and_retrievable(client, make_patient):
    p = make_patient()
    r = client.post(f"/api/patients/{p['pid']}/assessments", json={"symptoms": ["Itching", "Skin Rash"]}, headers=p["h"])
    assert r.status_code == 201
    a = r.json()
    assert a["model_version"] == MODEL_VERSION and a["input_symptoms"] == ["Itching", "Skin Rash"] and a["source"] == "manual"
    assert "not a diagnosis" in a["disclaimer"].lower()
    lst = client.get(f"/api/patients/{p['pid']}/assessments", headers=p["h"]).json()
    assert [x["id"] for x in lst] == [a["id"]]
    assert client.get(f"/api/assessments/{a['id']}", headers=p["h"]).json()["predicted_condition"] == a["predicted_condition"]


def test_assessment_from_logged_entries_and_auto_assessment(client, make_patient):
    p = make_patient()
    for d in ("Cough", "High fever with chills"):
        client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": d, "severity": 5}, headers=p["h"])
    autos = client.get(f"/api/patients/{p['pid']}/assessments", headers=p["h"]).json()
    assert autos and autos[0]["source"] == "auto" and "Cough" in autos[0]["input_symptoms"]
    r = client.post(f"/api/patients/{p['pid']}/assessments", json={}, headers=p["h"])
    assert r.status_code == 201 and {"Cough", "High Fever", "Chills"} <= set(r.json()["input_symptoms"])


def test_assessment_with_no_recognised_symptoms(client, make_patient):
    p = make_patient()
    client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "zzz qqq", "severity": 3}, headers=p["h"])
    assert client.post(f"/api/patients/{p['pid']}/assessments", json={}, headers=p["h"]).status_code == 422
    assert client.post(f"/api/patients/{p['pid']}/assessments", json={"symptoms": ["Bogus"]}, headers=p["h"]).status_code == 422


def test_red_flags_reported_separately_from_model(client, make_patient):
    p = make_patient()
    client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "Cough and chest pain", "severity": 6}, headers=p["h"])
    a = client.post(f"/api/patients/{p['pid']}/assessments", json={}, headers=p["h"]).json()
    assert [f["code"] for f in a["safety_flags"]] == ["chest_pain"]
    assert all("matched_phrase" in f for f in a["safety_flags"])


def test_model_unavailable_gives_clear_error(client, make_patient, monkeypatch):
    from backend.app.services import ml_service
    monkeypatch.setattr(ml_service, "get_model", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    p = make_patient()
    r = client.post(f"/api/patients/{p['pid']}/assessments", json={"symptoms": ["Cough"]}, headers=p["h"])
    assert r.status_code == 503 and "not affected" in r.json()["detail"]
    assert client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "Cough", "severity": 2}, headers=p["h"]).status_code == 201


def test_ml_info_has_limitations(client, make_patient):
    p = make_patient()
    info = client.get("/api/ml/info", headers=p["h"]).json()
    text = json.dumps(info).lower()
    assert "not clinically validated" in text and "calibrated" in text and len(info["symptoms"]) == 132


UNSUPPORTED = re.compile(r"\byou have\b|\bdiagnosed with\b|\bdiagnosis is\b|\bconfirmed\b|\bprobability of\b|\b\d+% (chance|likely)", re.I)


def test_no_unsupported_diagnostic_claims_in_api_text(client, make_patient, doctor):
    p = make_patient()
    client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "Cough and high fever", "severity": 6}, headers=p["h"])
    a = client.post(f"/api/patients/{p['pid']}/assessments", json={}, headers=p["h"]).json()
    texts = [a["disclaimer"], json.dumps(client.get(f"/api/patients/{p['pid']}/analytics/patterns", headers=p["h"]).json()),
             client.get("/api/doctor/dashboard", headers=doctor).json()["notes"]["review_queue"]]
    for t in texts:
        assert not UNSUPPORTED.search(str(t)), t
    assert "not a diagnosis" in a["disclaimer"].lower()


def test_safety_rules_unit():
    assert check_red_flags("Slurred speech since morning")[0]["code"] == "slurred_speech"
    assert check_red_flags("denies chest pain") == []
    assert check_red_flags("severity 10 headache") == []
    assert "Cough" in match_vocabulary("a bad cough", get_model().vocabulary)


def test_auto_assessment_not_duplicated_for_same_symptoms(client, make_patient):
    p = make_patient()
    for sev in (3, 4, 5):
        client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "Cough", "severity": sev}, headers=p["h"])
    autos = [a for a in client.get(f"/api/patients/{p['pid']}/assessments", headers=p["h"]).json() if a["source"] == "auto"]
    assert len(autos) == 1
