from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import AuditLog


def record(db: Session, *, actor_id: str | None, actor_role: str, action: str, target_type: str | None = None,
           target_id: str | None = None, detail: str | None = None) -> None:
    """Add an audit row to the caller's transaction (committed together with the action)."""
    db.add(AuditLog(actor_id=actor_id, actor_role=actor_role, action=action, target_type=target_type,
                    target_id=target_id, detail=(detail[:300] if detail else None)))
