from datetime import datetime, timezone
from typing import List, Optional
from ..models import ReportUnitAuditRow
from .connection import get_db, transaction


def insert_unit_audit(
    report_id: str,
    new_multiplier: int,
    source: str,
    old_multiplier: Optional[int] = None,
    reason: Optional[str] = None,
    changed_at: Optional[str] = None,
) -> None:
    db = get_db()
    ts = changed_at or datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    with transaction(db):
        db.execute(
            """INSERT INTO report_unit_audit (report_id, changed_at, old_multiplier, new_multiplier, source, reason)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (report_id, ts, old_multiplier, new_multiplier, source, reason),
        )


def list_unit_audit_rows(limit: int = 200) -> List[ReportUnitAuditRow]:
    db = get_db()
    rows = db.execute(
        'SELECT id, report_id, changed_at, old_multiplier, new_multiplier, source, reason FROM report_unit_audit ORDER BY id DESC LIMIT ?',
        (limit,),
    ).fetchall()
    return [ReportUnitAuditRow(**dict(r)) for r in rows]


def list_last_auto_migration_audit_rows() -> List[ReportUnitAuditRow]:
    db = get_db()
    latest = db.execute(
        "SELECT changed_at FROM report_unit_audit WHERE source = 'auto' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not latest:
        return []
    prefix = str(latest['changed_at'])[:16]
    rows = db.execute(
        "SELECT id, report_id, changed_at, old_multiplier, new_multiplier, source, reason FROM report_unit_audit WHERE source = 'auto' AND changed_at LIKE ? ORDER BY id DESC",
        (f'{prefix}%',),
    ).fetchall()
    return [ReportUnitAuditRow(**dict(r)) for r in rows]
