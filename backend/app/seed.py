"""Create the database and clearly-labelled DEMO accounts with synthetic data.

Run:  python -m backend.app.seed
Demo passwords can be overridden with HEALTHTRACK_DEMO_*_PASSWORD (see .env.example).
No real patient data is used anywhere.
"""
from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta

from ml.safety import check_red_flags

from .database import SessionLocal, init_db
from .models import Admin, Doctor, Patient, SymptomLog, utcnow
from .security import hash_password
from .services import audit, ml_service
from .services.ids import next_patient_id

ADMIN_PW = os.environ.get("HEALTHTRACK_DEMO_ADMIN_PASSWORD", "Admin-Demo-2026")
DOCTOR_PW = os.environ.get("HEALTHTRACK_DEMO_DOCTOR_PASSWORD", "Doctor-Demo-2026")
PATIENT_PW = os.environ.get("HEALTHTRACK_DEMO_PATIENT_PASSWORD", "Patient-Demo-2026")

DEMO_PATIENTS = [
    ("Asha Demo", date(1991, 3, 14), "female", "patient@healthtrack.demo", [
        ("Headache", [6, 5, 7, 4, 6, 3], "2 days", "Worse in the evening"), ("Fatigue", [4, 5, 6, 5], "1 week", None),
        ("Cough", [3, 4, 2], "3 days", None)]),
    ("Ben Sample", date(1978, 11, 2), "male", "ben.sample@healthtrack.demo", [
        ("Chest tightness", [8, 6], "1 hour", "Eased after resting"), ("Joint pain", [5, 6, 7, 8], "2 weeks", "Knees"),
        ("High fever", [7, 5], "2 days", None)]),
    ("Chloe Example", date(2001, 6, 21), "female", "chloe.example@healthtrack.demo", [
        ("Nausea", [4, 3, 3, 2], "4 days", None), ("Stomach pain", [5, 4], "3 days", None), ("Headache", [3, 2], None, None)]),
    ("Dev Placeholder", date(1965, 1, 30), "male", "dev.placeholder@healthtrack.demo", [
        ("Back pain", [4, 4, 5, 5, 6, 6, 7], "3 weeks", "Lower back"), ("Breathlessness", [6, 7, 8], "1 week", "Climbing stairs")]),
    ("Esha Test", date(2010, 9, 9), "female", "esha.test@healthtrack.demo", [("Skin rash", [3, 3], "5 days", None), ("Itching", [4], None, None)]),
    ("Farid Fictional", date(1985, 5, 5), "male", "farid.fictional@healthtrack.demo", []),  # patient with no entries: shows empty states
]


def seed(verbose: bool = True) -> None:
    init_db()
    rng = random.Random(42)
    db = SessionLocal()
    try:
        for model, name, email, pw in ((Admin, "Demo Admin", "admin@healthtrack.demo", ADMIN_PW), (Doctor, "Dr. Priya Demo", "doctor@healthtrack.demo", DOCTOR_PW)):
            if not db.query(model).filter(model.email == email).first():
                db.add(model(full_name=name, email=email, password_hash=hash_password(pw)))
        db.commit()
        pw_hash = hash_password(PATIENT_PW)
        now = utcnow()
        for i, (name, dob, gender, email, groups) in enumerate(DEMO_PATIENTS):
            if db.query(Patient).filter(Patient.email == email).first():
                continue
            pt = Patient(public_id=next_patient_id(db), full_name=name, date_of_birth=dob, gender=gender, email=email, password_hash=pw_hash,
                         created_at=now - timedelta(days=28 - i * 4), is_demo=True)
            db.add(pt)
            db.flush()
            rows = []
            for desc, sevs, duration, notes in groups:
                for j, sev in enumerate(sevs):
                    days_ago = max(0.1, (len(sevs) - j) * rng.uniform(1.2, 2.6) + rng.uniform(0, 1))
                    r = SymptomLog(patient_id=pt.id, description=desc, severity=sev, duration=duration, notes=notes,
                                   created_at=now - timedelta(days=days_ago), safety_flags=json.dumps(check_red_flags(f"{desc} {notes or ''}")))
                    db.add(r)
                    rows.append(r)
            db.flush()
            if rows:
                try:
                    ml_service.run_assessment(db, pt, symptoms=None, source="auto", log_rows=rows)
                except ml_service.NoRecognisedSymptoms:
                    pass
            audit.record(db, actor_id=pt.id, actor_role="patient", action="patient.register", target_type="patient", target_id=pt.public_id, detail="demo seed")
            db.commit()
            if verbose:
                print(f"  demo patient {pt.public_id}  {email}")
        if verbose:
            print("Seed complete.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
