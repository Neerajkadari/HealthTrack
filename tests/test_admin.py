from tests.conftest import PW, auth, login, register


def test_admin_overview_and_lists(client, admin, make_patient):
    make_patient()
    o = client.get("/api/admin/overview", headers=admin)
    assert o.status_code == 200 and o.json()["patients"]["total"] >= 1
    pts = client.get("/api/admin/accounts?role=patient", headers=admin).json()
    assert pts["total"] >= 1 and "password_hash" not in str(pts) and "password" not in pts["items"][0]


def test_create_doctor_login_and_audit(client, admin):
    r = client.post("/api/admin/accounts", json={"role": "doctor", "full_name": "Dr Created", "email": "created.doc@example.com", "password": PW}, headers=admin)
    assert r.status_code == 201 and r.json()["role"] == "doctor" and "password" not in r.text
    assert login(client, "created.doc@example.com").status_code == 200
    dup = client.post("/api/admin/accounts", json={"role": "doctor", "full_name": "Dr Created", "email": "created.doc@example.com", "password": PW}, headers=admin)
    assert dup.status_code == 409
    log = client.get("/api/admin/audit?action=admin.create_doctor", headers=admin).json()
    assert log["total"] >= 1 and log["items"][0]["detail"] == "created.doc@example.com" and log["items"][0]["actor_role"] == "admin"


def test_deactivate_and_reactivate_patient(client, admin, make_patient):
    p = make_patient()
    acc = [a for a in client.get(f"/api/admin/accounts?role=patient&q={p['email']}", headers=admin).json()["items"]][0]
    assert client.patch(f"/api/admin/accounts/patient/{acc['id']}", json={"is_active": False}, headers=admin).json()["is_active"] is False
    assert login(client, p["email"]).status_code == 403
    assert client.get("/api/auth/me", headers=p["h"]).status_code == 403  # existing token stops working too
    client.patch(f"/api/admin/accounts/patient/{acc['id']}", json={"is_active": True}, headers=admin)
    assert login(client, p["email"]).status_code == 200
    actions = [a["action"] for a in client.get("/api/admin/audit?page_size=50", headers=admin).json()["items"]]
    assert "admin.deactivate_patient" in actions and "admin.activate_patient" in actions


def test_role_change_and_last_admin_protection(client, admin):
    c = client.post("/api/admin/accounts", json={"role": "doctor", "full_name": "Role Mover", "email": "mover@example.com", "password": PW}, headers=admin).json()
    r = client.post(f"/api/admin/accounts/doctor/{c['id']}/role", json={"new_role": "admin"}, headers=admin)
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert client.get("/api/admin/overview", headers=auth(login(client, "mover@example.com").json()["access_token"])).status_code == 200
    # cannot demote/deactivate yourself
    me = client.get("/api/auth/me", headers=admin).json()
    assert client.patch(f"/api/admin/accounts/admin/{me['id']}", json={"is_active": False}, headers=admin).status_code == 400
    assert client.post(f"/api/admin/accounts/admin/{me['id']}/role", json={"new_role": "doctor"}, headers=admin).status_code == 400
    # patients cannot change role
    assert client.post(f"/api/admin/accounts/patient/x/role", json={"new_role": "admin"}, headers=admin).status_code == 400


def test_audit_records_key_events(client, admin, make_patient, doctor):
    p = make_patient()
    client.post(f"/api/patients/{p['pid']}/symptoms", json={"description": "Cough", "severity": 3}, headers=p["h"])
    client.get(f"/api/doctor/patients/{p['pid']}", headers=doctor)
    items = client.get("/api/admin/audit?page_size=100", headers=admin).json()["items"]
    actions = {(a["action"], a["actor_role"]) for a in items}
    assert ("patient.register", "patient") in actions and ("auth.login", "patient") in actions
    assert ("symptom.create", "patient") in actions and ("doctor.view_patient", "doctor") in actions
    assert any(a["target_id"] == p["pid"] for a in items if a["action"] == "doctor.view_patient")


def test_failed_login_audited(client, admin):
    client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "Whatever-123"})
    items = client.get("/api/admin/audit?action=auth.login_failed", headers=admin).json()["items"]
    assert items and items[0]["actor_role"] == "anonymous"
