from __future__ import annotations

import json
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from ml.model import MODEL_VERSION, get_model
from ml.safety import check_red_flags, match_vocabulary

from ..models import MLAssessment, Patient, SymptomLog, utcnow

log = logging.getLogger("healthtrack.ml")

DISCLAIMER = ("Educational decision-support output from a Random Forest trained on a small public demo dataset. "
              "It is not a diagnosis and has not been clinically validated. The score is the share of trees voting for a "
              "pattern, not a calibrated probability.")


class NoRecognisedSymptoms(Exception):
    pass


def to_out(a: MLAssessment, public_id: str) -> dict:
    return {
        "id": a.id, "patient_id": public_id, "created_at": a.created_at, "source": a.source, "model_version": a.model_version,
        "input_symptoms": json.loads(a.input_symptoms), "predicted_condition": a.predicted_condition,
        "model_score": a.model_score, "alternatives": json.loads(a.alternatives), "safety_flags": json.loads(a.safety_flags),
        "symptom_log_ids": json.loads(a.symptom_log_ids), "disclaimer": DISCLAIMER,
    }


def run_assessment(db: Session, patient: Patient, *, symptoms: list[str] | None, source: str, log_rows: list[SymptomLog] | None = None) -> MLAssessment:
    """Run the model, store the result. Red-flag rules run separately over the same text."""
    model = get_model()
    vocab = model.vocabulary
    if symptoms is not None:
        unknown = [s for s in symptoms if s not in model.display_to_raw]
        if unknown:
            raise ValueError("Unknown symptom name(s): " + ", ".join(unknown[:5]))
        names = list(dict.fromkeys(symptoms))
        rows = log_rows or []
    else:
        rows = log_rows
        if rows is None:
            cutoff = utcnow() - timedelta(days=14)
            rows = db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id, SymptomLog.created_at >= cutoff).order_by(SymptomLog.created_at.desc()).limit(50).all()
        names = []
        for r in rows:
            for n in match_vocabulary(f"{r.description}", vocab):
                if n not in names:
                    names.append(n)
    if not names:
        raise NoRecognisedSymptoms("None of the recent entries match symptoms the model knows. Try describing symptoms in plain terms such as 'cough' or 'headache', or pick symptoms from the list.")
    pred = model.predict(names)
    flags: list[dict] = []
    seen: set[str] = set()
    for r in rows:
        for f in check_red_flags(f"{r.description} {r.notes or ''}"):
            if f["code"] not in seen:
                seen.add(f["code"])
                flags.append(f)
    if source == "auto":  # do not store a repeat of the most recent result
        last = db.query(MLAssessment).filter(MLAssessment.patient_id == patient.id).order_by(MLAssessment.created_at.desc(), MLAssessment.id.desc()).first()
        if last is not None and set(json.loads(last.input_symptoms)) == set(names):
            return last
    a = MLAssessment(
        patient_id=patient.id, symptom_log_ids=json.dumps([r.id for r in rows]), input_symptoms=json.dumps(names),
        predicted_condition=pred.condition, model_score=pred.score, alternatives=json.dumps(pred.alternatives),
        safety_flags=json.dumps(flags), model_version=MODEL_VERSION, source=source)
    db.add(a)
    return a


def try_auto_assessment(db: Session, patient: Patient, new_row: SymptomLog) -> None:
    """Best-effort assessment after a symptom is saved. Any failure is logged and swallowed."""
    try:
        if not match_vocabulary(new_row.description, get_model().vocabulary):
            return
        cutoff = utcnow() - timedelta(days=7)
        rows = db.query(SymptomLog).filter(SymptomLog.patient_id == patient.id, SymptomLog.created_at >= cutoff).order_by(SymptomLog.created_at.desc()).limit(30).all()
        run_assessment(db, patient, symptoms=None, source="auto", log_rows=rows)
        db.commit()
    except Exception:  # noqa: BLE001 - symptom logging must never fail because of ML
        db.rollback()
        log.exception("Automatic assessment failed; symptom entry was kept.")
