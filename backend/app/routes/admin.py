from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import Principal, require_roles
from ..models import Admin, AuditLog, Doctor, Patient, SymptomLog, utcnow
from ..schemas import AccountCreate, AccountOut, AccountUpdate, AuditOut, RoleChange
from ..security import hash_password
from ..services import audit
from .auth import email_in_use

router = APIRouter(prefix="/api/admin", tags=["Admin portal"])
STAFF = {"doctor": Doctor, "admin": Admin}


def _out(role: str, u) -> AccountOut:
    return AccountOut(id=u.id, role=role, full_name=u.full_name, email=u.email, is_active=u.is_active, created_at=u.created_at,
                      patient_id=getattr(u, "public_id", None))


def _like_prefix(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _active_admins(db: Session) -> int:
    return db.query(func.count(Admin.id)).filter(Admin.is_active.is_(True)).scalar()


@router.get("/overview", summary="System overview")
def overview(p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    c = lambda m, *f: db.query(func.count(m.id)).filter(*f).scalar()  # noqa: E731
    recent = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(8).all()
    return {
        "patients": {"total": c(Patient), "active": c(Patient, Patient.is_active.is_(True)), "inactive": c(Patient, Patient.is_active.is_(False))},
        "doctors": {"total": c(Doctor), "active": c(Doctor, Doctor.is_active.is_(True))},
        "admins": {"total": c(Admin), "active": c(Admin, Admin.is_active.is_(True))},
        "symptom_entries": c(SymptomLog), "audit_events": c(AuditLog),
        "recent_activity": [_audit_out(a, db).model_dump(mode="json") for a in recent],
    }


def _audit_out(a: AuditLog, db: Session) -> AuditOut:
    name = None
    if a.actor_id:
        for m in (Patient, Doctor, Admin):
            u = db.get(m, a.actor_id)
            if u:
                name = u.full_name
                break
    return AuditOut(id=a.id, actor_id=a.actor_id, actor_role=a.actor_role, actor_name=name, action=a.action, target_type=a.target_type,
                    target_id=a.target_id, detail=a.detail, created_at=a.created_at)


@router.get("/accounts", summary="List accounts of one type")
def accounts(role: str = Query("patient", pattern="^(patient|doctor|admin)$"), q: str | None = Query(None, max_length=100),
             page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
             p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    model = {"patient": Patient, **STAFF}[role]
    qry = db.query(model)
    if q and q.strip():
        t = f"%{q.strip().replace('%', '').replace('_', '')}%"
        qry = qry.filter(model.full_name.ilike(t) | model.email.ilike(t))
    total = qry.count()
    rows = qry.order_by(model.created_at.desc()).limit(page_size).offset((page - 1) * page_size).all()
    return {"items": [_out(role, u).model_dump(mode="json") for u in rows], "total": total, "page": page, "page_size": page_size,
            "pages": max(1, -(-total // page_size))}


@router.post("/accounts", response_model=AccountOut, status_code=201, summary="Create a doctor or admin account")
def create_account(body: AccountCreate, p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    email = body.email.lower()
    if email_in_use(db, email):
        raise HTTPException(409, detail="An account with this email already exists.")
    u = STAFF[body.role](full_name=body.full_name, email=email, password_hash=hash_password(body.password))
    db.add(u)
    try:
        db.flush()
        audit.record(db, actor_id=p.id, actor_role="admin", action=f"admin.create_{body.role}", target_type=body.role, target_id=u.id, detail=email)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="An account with this email already exists.")
    return _out(body.role, u)


def _find(db: Session, role: str, account_id: str):
    model = {"patient": Patient, **STAFF}[role]
    u = db.get(model, account_id)
    if u is None:
        raise HTTPException(404, detail="Account not found.")
    return u


@router.patch("/accounts/{role}/{account_id}", response_model=AccountOut, summary="Rename or activate/deactivate an account")
def update_account(role: str, account_id: str, body: AccountUpdate, p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    if role not in ("patient", "doctor", "admin"):
        raise HTTPException(404, detail="Unknown account type.")
    u = _find(db, role, account_id)
    if body.is_active is False and role == "admin" and (u.id == p.id or _active_admins(db) <= 1):
        raise HTTPException(400, detail="You cannot deactivate your own account or the last active administrator.")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is not None:
            setattr(u, k, v)
    if "is_active" in changes and changes["is_active"] is not None:
        action = f"admin.{'activate' if u.is_active else 'deactivate'}_{role}"
    else:
        action = f"admin.update_{role}"
    audit.record(db, actor_id=p.id, actor_role="admin", action=action, target_type=role, target_id=getattr(u, "public_id", None) or u.id, detail=", ".join(sorted(changes)))
    db.commit()
    return _out(role, u)


@router.post("/accounts/{role}/{account_id}/role", response_model=AccountOut, summary="Change a staff account between doctor and admin")
def change_role(role: str, account_id: str, body: RoleChange, p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    if role not in STAFF:
        raise HTTPException(400, detail="Only doctor and admin accounts can change role. Patient accounts stay patients.")
    u = _find(db, role, account_id)
    if body.new_role == role:
        return _out(role, u)
    if role == "admin" and (u.id == p.id or _active_admins(db) <= 1):
        raise HTTPException(400, detail="You cannot remove your own admin role or the last active administrator.")
    moved = STAFF[body.new_role](id=u.id, full_name=u.full_name, email=u.email, password_hash=u.password_hash, is_active=u.is_active, created_at=u.created_at)
    db.delete(u)
    db.flush()
    db.add(moved)
    audit.record(db, actor_id=p.id, actor_role="admin", action="admin.change_role", target_type=body.new_role, target_id=u.id, detail=f"{role} -> {body.new_role}")
    db.commit()
    return _out(body.new_role, moved)


@router.get("/audit", summary="Audit log, newest first")
def audit_log(actor_role: str | None = Query(None, pattern="^(patient|doctor|admin|anonymous)$"), action: str | None = Query(None, max_length=60),
              page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              p: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    qry = db.query(AuditLog)
    if actor_role:
        qry = qry.filter(AuditLog.actor_role == actor_role)
    if action:
        qry = qry.filter(AuditLog.action.like(_like_prefix(action), escape="\\"))
    total = qry.count()
    rows = qry.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(page_size).offset((page - 1) * page_size).all()
    return {"items": [_audit_out(a, db).model_dump(mode="json") for a in rows], "total": total, "page": page, "page_size": page_size,
            "pages": max(1, -(-total // page_size))}
