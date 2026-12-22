import json
from typing import Optional
from ..models import CalibrationCutoffs, CalibrationRecord
from .connection import get_db, transaction


def _mark_pending(db, table_name: str, where_col: str, where_val: int, now_iso: str) -> None:
    cols = {r[1] for r in db.execute(f'PRAGMA table_info([{table_name}])').fetchall()}
    if 'sync_status' in cols:
        db.execute(
            f"UPDATE [{table_name}] SET sync_status = 'pending', updated_at = ? WHERE [{where_col}] = ?",
            (now_iso, where_val),
        )


def get_calibration() -> Optional[CalibrationRecord]:
    db = get_db()
    row = db.execute(
        'SELECT active_basis, cutoffs_json, distribution_json, computed_at FROM calibration WHERE id = 1'
    ).fetchone()
    if not row:
        return None
    return CalibrationRecord(
        active_basis=row['active_basis'],
        cutoffs=CalibrationCutoffs(**json.loads(row['cutoffs_json'])),
        distribution=json.loads(row['distribution_json']),
        computed_at=row['computed_at'],
    )


def save_calibration(record: CalibrationRecord) -> None:
    db = get_db()
    with transaction(db):
        db.execute(
            """INSERT INTO calibration (id, active_basis, cutoffs_json, distribution_json, computed_at)
               VALUES (1, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 active_basis = excluded.active_basis,
                 cutoffs_json = excluded.cutoffs_json,
                 distribution_json = excluded.distribution_json,
                 computed_at = excluded.computed_at""",
            (
                record.active_basis,
                json.dumps(record.cutoffs.model_dump()),
                json.dumps(record.distribution),
                record.computed_at,
            ),
        )
        _mark_pending(db, 'calibration', 'id', 1, record.computed_at)
