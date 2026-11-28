from __future__ import annotations

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import Principal, require_roles
from ..models import MLAssessment, Patient, SymptomLog, utcnow
from ..services import analytics, audit, ml_service
from .patients import age_of, all_rows, profile_out, symptom_out

router = APIRouter(prefix="/api/doctor", tags=["Doctor portal"])
WINDOW_DAYS = 14
EMPTY_FLAGS = "[]"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _entry(r: SymptomLog, p: Patient) -> dict:
    return {"id": r.id, "patient_id": p.public_id, "patient_name": p.full_name, "description": r.description, "severity": r.severity,
            "created_at": r.created_at.isoformat() + "Z", "red_flags": [f["label"] for f in json.loads(r.safety_flags or EMPTY_FLAGS)]}


@router.get("/dashboard", summary="Doctor overview metrics (all values computed from the database)")
def dashboard(p: Principal = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    now = utcnow()
    since = now - timedelta(days=WINDOW_DAYS)
    thr = settings.high_severity_threshold
    total_patients = db.query(func.count(Patient.id)).scalar()
    total_entries = db.query(func.count(SymptomLog.id)).scalar()
    new_7 = db.query(func.count(Patient.id)).filter(Patient.created_at >= now - timedelta(days=7)).scalar()
    new_30 = db.query(func.count(Patient.id)).filter(Patient.created_at >= now - timedelta(days=30)).scalar()
    recent_rows = (db.query(SymptomLog, Patient).join(Patient, Patient.id == SymptomLog.patient_id)
                   .filter(SymptomLog.created_at >= since).order_by(SymptomLog.created_at.desc()).all())
    high = [(r, pt) for r, pt in recent_rows if r.severity >= thr]
    flagged = [(r, pt) for r, pt in recent_rows if r.safety_flags != EMPTY_FLAGS]
    allr = db.query(SymptomLog).all()
    daily = {}
    for i in range(WINDOW_DAYS):
        d = (now - timedelta(days=WINDOW_DAYS - 1 - i)).date()
        daily[d] = []
    for r, _ in recent_rows:
        daily.setdefault(r.created_at.date(), []).append(r.severity)
    trend = [{"date": d.isoformat(), "entries": len(v), "average_severity": round(sum(v) / len(v), 1) if v else None}
             for d, v in sorted(daily.items()) if d >= (now - timedelta(days=WINDOW_DAYS - 1)).date()]
    return {
        "metrics": {
            "total_patients": total_patients, "total_symptom_entries": total_entries,
            "new_patients_7_days": new_7, "new_patients_30_days": new_30,
            "patients_with_high_severity": len({pt.id for _, pt in high}),
            "high_severity_entries": len(high), "rule_alert_entries": len(flagged),
            "entries_last_14_days": len(recent_rows), "window_days": WINDOW_DAYS, "high_severity_threshold": thr,
        },
        "severity_distribution": analytics.distribution(allr),
        "symptom_frequency": analytics.frequency(allr, top=10),
        "daily_trend": trend, "trend_timezone": "UTC",
        "recent_activity": [_entry(r, pt) for r, pt in recent_rows[:10]],
        "review_queue": [_entry(r, pt) for r, pt in high[:10]],
        "rule_alerts": [_entry(r, pt) for r, pt in flagged[:10]],
        "notes": {
            "review_queue": f"Entries with severity {thr} or above in the last {WINDOW_DAYS} days. A high score is a prompt for review, not an emergency.",
            "rule_alerts": "Entries where an explicit red-flag rule matched the patient's own words (for example 'chest pain'). Rules are separate from the ML model.",
        },
    }


@router.get("/patients", summary="Search and list patients")
def patients(q: str | None = Query(None, max_length=100, description="Name or patient ID"), status: str = Query("all", pattern="^(all|active|inactive)$"),
             flag: str = Query("all", pattern="^(all|high_severity|rule_alert)$"), sort: str = Query("recent", pattern="^(recent|name|entries|registered)$"),
             page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
             p: Principal = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=WINDOW_DAYS)
    thr = settings.high_severity_threshold
    agg = (db.query(SymptomLog.patient_id.label("pid"), func.count(SymptomLog.id).label("n"), func.max(SymptomLog.created_at).label("last"),
                    func.sum(case((and_(SymptomLog.severity >= thr, SymptomLog.created_at >= since), 1), else_=0)).label("hi"),
                    func.sum(case((and_(SymptomLog.safety_flags != EMPTY_FLAGS, SymptomLog.created_at >= since), 1), else_=0)).label("fl"))
           .group_by(SymptomLog.patient_id).subquery())
    qry = db.query(Patient, agg.c.n, agg.c.last, agg.c.hi, agg.c.fl).outerjoin(agg, agg.c.pid == Patient.id)
    if q and q.strip():
        term = f"%{_esc(q.strip())}%"
        qry = qry.filter(or_(Patient.full_name.ilike(term, escape="\\"), Patient.public_id.ilike(term, escape="\\")))
    if status != "all":
        qry = qry.filter(Patient.is_active == (status == "active"))
    if flag == "high_severity":
        qry = qry.filter(agg.c.hi > 0)
    elif flag == "rule_alert":
        qry = qry.filter(agg.c.fl > 0)
    total = qry.count()
    order = {"recent": (agg.c.last.is_(None), agg.c.last.desc()), "name": (func.lower(Patient.full_name),),
             "entries": (func.coalesce(agg.c.n, 0).desc(),), "registered": (Patient.created_at.desc(),)}[sort]
    rows = qry.order_by(*order, Patient.public_id).limit(page_size).offset((page - 1) * page_size).all()
    items = []
    for pt, n, last, hi, fl in rows:
        latest = db.query(SymptomLog.severity).filter(SymptomLog.patient_id == pt.id).order_by(SymptomLog.created_at.desc()).first()
        items.append({"patient_id": pt.public_id, "full_name": pt.full_name, "age": age_of(pt.date_of_birth), "gender": pt.gender,
                      "registered_at": pt.created_at.isoformat() + "Z", "is_active": pt.is_active, "total_entries": n or 0,
                      "last_entry_at": last.isoformat() + "Z" if last else None, "latest_severity": latest[0] if latest else None,
                      "high_severity_recent": bool(hi), "rule_alert_recent": bool(fl)})
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": max(1, -(-total // page_size))}


@router.get("/patients/{patient_id}", summary="Full patient detail for review")
def patient_detail(patient_id: str, p: Principal = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    patient = db.query(Patient).filter(Patient.public_id == patient_id).one_or_none()
    if patient is None:
        raise HTTPException(404, detail="Patient not found.")
    rows = all_rows(db, patient)
    assessments = (db.query(MLAssessment).filter(MLAssessment.patient_id == patient.id)
                   .order_by(MLAssessment.created_at.desc(), MLAssessment.id.desc()).limit(10).all())
    flagged = [r for r in rows if r.safety_flags != EMPTY_FLAGS]
    audit.record(db, actor_id=p.id, actor_role="doctor", action="doctor.view_patient", target_type="patient", target_id=patient.public_id)
    db.commit()
    return {
        "profile": profile_out(patient).model_dump(mode="json"),
        "summary": analytics.summary(rows, len(flagged)),
        "history": [symptom_out(r, patient.public_id).model_dump(mode="json") for r in rows[:200]],
        "severity_trend": analytics.severity_trend(rows),
        "frequency": analytics.frequency(rows),
        "severity_distribution": analytics.distribution(rows),
        "patterns": analytics.patterns(rows),
        "insights": analytics.insights(rows),
        "assessments": [ml_service.to_out(a, patient.public_id) for a in assessments],
        "safety_flags": [{"symptom_id": r.id, "description": r.description, "created_at": r.created_at.isoformat() + "Z",
                          "flags": json.loads(r.safety_flags)} for r in flagged[:20]],
        "disclaimer": ml_service.DISCLAIMER,
    }
