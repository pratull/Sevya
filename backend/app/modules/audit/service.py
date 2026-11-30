import json
from typing import Any

from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


def record_audit_log(
    db: Session,
    actor_user_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist a safe operational audit trail entry inside the current DB transaction."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_json=json.dumps(metadata) if metadata else None,
    )
    db.add(entry)
    db.flush()
    return entry
