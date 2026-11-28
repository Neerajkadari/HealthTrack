"""Starts the real server process twice against one database file and checks data survives a restart."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(port, db):
    env = {**os.environ, "HEALTHTRACK_DATABASE_URL": f"sqlite:///{db.as_posix()}", "HEALTHTRACK_SECRET_KEY": "persistence-test-secret-key-0123456789"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1).status_code == 200:
                return proc
        except Exception:
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("server did not start")


def test_data_survives_restart(tmp_path):
    db, port = tmp_path / "persist.db", _free_port()
    base = f"http://127.0.0.1:{port}"
    pw = "Persist-Pass-1"
    proc = _start(port, db)
    try:
        r = httpx.post(f"{base}/api/auth/register", json={"full_name": "Persist Me", "date_of_birth": "1990-01-01", "email": "persist@example.com", "password": pw, "confirm_password": pw}, timeout=20)
        pid = r.json()["patient_id"]
        tok = httpx.post(f"{base}/api/auth/login", json={"email": "persist@example.com", "password": pw}, timeout=20).json()["access_token"]
        for d, s in (("Headache", 4), ("Cough", 6)):
            assert httpx.post(f"{base}/api/patients/{pid}/symptoms", json={"description": d, "severity": s}, headers={"Authorization": f"Bearer {tok}"}, timeout=20).status_code == 201
    finally:
        proc.terminate(); proc.wait(timeout=20)
    proc = _start(port, db)
    try:
        tok2 = httpx.post(f"{base}/api/auth/login", json={"email": "persist@example.com", "password": pw}, timeout=20).json()["access_token"]
        got = httpx.get(f"{base}/api/patients/{pid}/symptoms", headers={"Authorization": f"Bearer {tok2}"}, timeout=20).json()
        assert got["total"] == 2 and [i["description"] for i in got["items"]] == ["Cough", "Headache"]
        r2 = httpx.post(f"{base}/api/auth/register", json={"full_name": "Next", "date_of_birth": "1990-01-01", "email": "next@example.com", "password": pw, "confirm_password": pw}, timeout=20)
        assert r2.json()["patient_id"] != pid  # counter also persisted
    finally:
        proc.terminate(); proc.wait(timeout=20)
