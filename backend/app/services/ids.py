from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session


def next_patient_id(db: Session) -> str:
    """Generate HT-P-<year>-<5 digit sequence> inside the caller's transaction.

    The INSERT...ON CONFLICT takes the database write lock first, so concurrent
    registrations are serialised and each gets a distinct number. The UNIQUE
    constraint on patients.public_id is the final safety net.
    """
    year = datetime.now(timezone.utc).year
    db.execute(text("INSERT INTO id_counters (year, value) VALUES (:y, 0) ON CONFLICT(year) DO NOTHING"), {"y": year})
    db.execute(text("UPDATE id_counters SET value = value + 1 WHERE year = :y"), {"y": year})
    value = db.execute(text("SELECT value FROM id_counters WHERE year = :y"), {"y": year}).scalar_one()
    return f"HT-P-{year}-{value:05d}"
