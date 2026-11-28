from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ml.model import get_model

from ..database import get_db
from ..deps import Principal, current_principal, get_patient_for_access, open_mode_patient, optional_principal, require_roles
from ..models import MLAssessment, Patient, SymptomLog
from ..schemas import (AnalyzeRequest, AssessmentOut, PatientProfile, ProfileUpdate, SymptomCreate, SymptomOut, SymptomPage)
from ..services import analytics, audit, ml_service

router = APIRouter(prefix="/api", tags=["Patients, symptoms, analytics and ML"])


def age_of(dob: date) -> int:
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def profile_out(p: Patient) -> PatientProfile:
    out = PatientProfile.model_validate(p)
    out.age = age_of(p.date_of_birth)
    return out


def symptom_out(s: SymptomLog, public_id: str) -> SymptomOut:
    return SymptomOut(id=s.id, patient_id=public_id, description=s.description, severity=s.severity, duration=s.duration,
                      notes=s.notes, created_at=s.created_at, safety_flags=json.loads(s.safety_flags or "[]"))


def all_rows(db: Session, patient: Patient) -> list[SymptomLog]:
    return db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id).order_by(SymptomLog.created_at.desc(), SymptomLog.id).all()


# ---------- profile ----------
@router.get("/patients/me", response_model=PatientProfile, summary="Current patient's profile")
def my_profile(p: Principal = Depends(require_roles("patient"))):
    return profile_out(p.user)


@router.patch("/patients/me", response_model=PatientProfile, summary="Update permitted profile fields (name, phone, gender, date of birth)")
def update_profile(body: ProfileUpdate, p: Principal = Depends(require_roles("patient")), db: Session = Depends(get_db)):
    changed = body.model_dump(exclude_unset=True)
    for k, v in changed.items():
        setattr(p.user, k, v)
    audit.record(db, actor_id=p.id, actor_role="patient", action="patient.update_profile", target_type="patient", target_id=p.user.public_id, detail=", ".join(sorted(changed)))
    db.commit()
    return profile_out(p.user)


# ---------- symptoms ----------
@router.post("/patients/{patient_id}/symptoms", response_model=SymptomOut, status_code=201, summary="Record a symptom for the authenticated patient")
def create_symptom(patient_id: str, body: SymptomCreate, response: Response, p: Principal | None = Depends(optional_principal), db: Session = Depends(get_db)):
    if p is None:  # open mode, no token (see HEALTHTRACK_OPEN_SYMPTOM_API)
        patient = open_mode_patient(patient_id, db, create=True)
        p = Principal(role="patient", user=patient, jti="open-mode", exp=0)
    else:
        patient = get_patient_for_access(patient_id, p, db, write=True)
    if body.client_request_id:  # idempotency: an accidental double submit returns the first record
        existing = db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id, SymptomLog.client_request_id == body.client_request_id).first()
        if existing:
            response.status_code = status.HTTP_200_OK
            return symptom_out(existing, patient.public_id)
    from ml.safety import check_red_flags
    flags = check_red_flags(f"{body.description} {body.notes or ''}")
    row = SymptomLog(patient_id=patient.id, description=body.description, severity=body.severity, duration=body.duration,
                     notes=body.notes, client_request_id=body.client_request_id, safety_flags=json.dumps(flags))
    db.add(row)
    try:
        db.flush()
        audit.record(db, actor_id=p.id, actor_role="patient", action="symptom.create", target_type="symptom", target_id=row.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id, SymptomLog.client_request_id == body.client_request_id).first()
        if existing:
            response.status_code = status.HTTP_200_OK
            return symptom_out(existing, patient.public_id)
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Could not save the entry. Please try again.")
    ml_service.try_auto_assessment(db, patient, row)
    return symptom_out(row, patient.public_id)


@router.get("/patients/{patient_id}/symptoms", response_model=SymptomPage, summary="Symptom history, newest first")
def list_symptoms(patient_id: str, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                  p: Principal | None = Depends(optional_principal), db: Session = Depends(get_db)):
    if p is None:  # open mode, no token
        patient = open_mode_patient(patient_id, db, create=False)
        if patient is None:
            return SymptomPage(items=[], total=0, limit=limit, offset=offset)
    else:
        patient = get_patient_for_access(patient_id, p, db)
    q = db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id)
    total = q.count()
    rows = q.order_by(SymptomLog.created_at.desc(), SymptomLog.id.desc()).limit(limit).offset(offset).all()
    if p is not None and p.role == "doctor":
        audit.record(db, actor_id=p.id, actor_role="doctor", action="doctor.view_symptoms", target_type="patient", target_id=patient.public_id)
        db.commit()
    return SymptomPage(items=[symptom_out(r, patient.public_id) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/patients/{patient_id}/symptoms/{symptom_id}", response_model=SymptomOut, summary="One symptom record")
def get_symptom(patient_id: str, symptom_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    patient = get_patient_for_access(patient_id, p, db)
    row = db.query(SymptomLog).filter(SymptomLog.id == symptom_id, SymptomLog.patient_id == patient.id).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Symptom record not found.")
    return symptom_out(row, patient.public_id)


# ---------- analytics ----------
def _rows(patient_id: str, p: Principal, db: Session):
    patient = get_patient_for_access(patient_id, p, db)
    return patient, all_rows(db, patient)


@router.get("/patients/{patient_id}/analytics/summary", tags=["Analytics"], summary="Patient dashboard summary")
def a_summary(patient_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    patient, rows = _rows(patient_id, p, db)
    flags = sum(1 for r in rows if json.loads(r.safety_flags or "[]"))
    return {"patient_id": patient.public_id, **analytics.summary(rows, flags)}


@router.get("/patients/{patient_id}/analytics/severity-trend", tags=["Analytics"], summary="Severity over time (chronological)")
def a_trend(patient_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return {"points": analytics.severity_trend(_rows(patient_id, p, db)[1])}


@router.get("/patients/{patient_id}/analytics/frequency", tags=["Analytics"], summary="Symptom frequency")
def a_freq(patient_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return {"items": analytics.frequency(_rows(patient_id, p, db)[1])}


@router.get("/patients/{patient_id}/analytics/severity-distribution", tags=["Analytics"], summary="Severity distribution")
def a_dist(patient_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return analytics.distribution(_rows(patient_id, p, db)[1])


@router.get("/patients/{patient_id}/analytics/patterns", tags=["Analytics"], summary="Repeated symptom patterns and educational insights")
def a_patterns(patient_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    rows = _rows(patient_id, p, db)[1]
    return {"patterns": analytics.patterns(rows), "insights": analytics.insights(rows),
            "note": "Pattern notes are computed from logged entries for educational review. They are not diagnoses."}


# ---------- ML ----------
@router.get("/ml/info", tags=["Machine learning"], summary="Model details, symptom vocabulary and limitations")
def ml_info(p: Principal = Depends(current_principal)):
    m = get_model()
    from ml.model import MODEL_VERSION
    return {"model_version": MODEL_VERSION, "algorithm": "RandomForestClassifier (280 trees)", "symptoms": m.vocabulary,
            "condition_count": len(m.conditions), "training_rows": m.n_training_rows, "bundled_test_rows": m.n_test_rows,
            "bundled_test_accuracy": round(m.bundled_test_accuracy or 0, 4),
            "limitations": ["Accuracy is measured on a small bundled test file from the same public dataset and does not show real-world diagnostic performance.",
                            "The score is the fraction of trees voting for a pattern, not a calibrated probability.",
                            "Not clinically validated. Educational decision-support only; not a diagnosis."]}


@router.post("/patients/{patient_id}/assessments", response_model=AssessmentOut, status_code=201, tags=["Machine learning"], summary="Run a symptom-pattern analysis and save it")
def analyze(patient_id: str, body: AnalyzeRequest, p: Principal = Depends(require_roles("patient", "doctor")), db: Session = Depends(get_db)):
    patient = get_patient_for_access(patient_id, p, db)
    try:
        a = ml_service.run_assessment(db, patient, symptoms=body.symptoms, source="manual")
    except ml_service.NoRecognisedSymptoms as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except Exception:  # model unavailable: report it, do not crash
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="The analysis model is currently unavailable. Your symptom entries are not affected.")
    audit.record(db, actor_id=p.id, actor_role=p.role, action="ml.assessment", target_type="patient", target_id=patient.public_id)
    db.commit()
    return ml_service.to_out(a, patient.public_id)


@router.get("/patients/{patient_id}/assessments", response_model=list[AssessmentOut], tags=["Machine learning"], summary="Previous assessments, newest first")
def list_assessments(patient_id: str, limit: int = Query(20, ge=1, le=100), p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    patient = get_patient_for_access(patient_id, p, db)
    rows = db.query(MLAssessment).filter(MLAssessment.patient_id == patient.id).order_by(MLAssessment.created_at.desc(), MLAssessment.id.desc()).limit(limit).all()
    return [ml_service.to_out(a, patient.public_id) for a in rows]


@router.get("/assessments/{assessment_id}", response_model=AssessmentOut, tags=["Machine learning"], summary="One assessment")
def get_assessment(assessment_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    a = db.get(MLAssessment, assessment_id)
    if a is None or p.role == "admin":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    patient = db.get(Patient, a.patient_id)
    if p.role == "patient" and p.id != a.patient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    return ml_service.to_out(a, patient.public_id)
