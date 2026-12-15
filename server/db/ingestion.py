import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..models import IngestionJobRecord, IngestionJobStatus
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _today_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def reset_stale_running_jobs() -> int:
    db = get_db()
    with transaction(db):
        cur = db.execute(
            "UPDATE ingestion_jobs SET status = 'pending', updated_at = ? WHERE status = 'running'",
            (_now_iso(),),
        )
        return cur.rowcount


def enqueue_jobs_bulk(inputs: List[Dict[str, Any]]) -> int:
    if not inputs:
        return 0
    db = get_db()
    now = _now_iso()
    inserted = 0
    with transaction(db):
        for item in inputs:
            cur = db.execute(
                """INSERT OR IGNORE INTO ingestion_jobs (
                  id, symbol, report_path, report_type, file_text,
                  fiscal_year_hint, period_hint, priority, status, attempts, error, updated_at
                ) VALUES (
                  :id, :symbol, :report_path, :report_type, :file_text,
                  :fiscal_year_hint, :period_hint, :priority, 'pending', 0, NULL, :updated_at
                )""",
                {
                    'id': str(uuid.uuid4()),
                    'symbol': canonicalize_symbol(str(item['symbol'])),
                    'report_path': item['report_path'],
                    'report_type': item['report_type'],
                    'file_text': item.get('file_text'),
                    'fiscal_year_hint': item.get('fiscal_year_hint'),
                    'period_hint': item.get('period_hint'),
                    'priority': float(item.get('priority') or 0),
                    'updated_at': now,
                },
            )
            inserted += cur.rowcount
    return inserted


def get_next_pending_job() -> Optional[IngestionJobRecord]:
    db = get_db()
    row = db.execute(
        """SELECT id, symbol, report_path, report_type, file_text,
                  fiscal_year_hint, period_hint, priority, status, attempts, error, updated_at
           FROM ingestion_jobs
           WHERE status = 'pending'
           ORDER BY priority DESC, updated_at ASC
           LIMIT 1"""
    ).fetchone()
    return IngestionJobRecord(**dict(row)) if row else None


def update_job_status(
    job_id: str,
    status: IngestionJobStatus,
    increment_attempts: bool = False,
    error: Optional[str] = None,
) -> None:
    db = get_db()
    with transaction(db):
        db.execute(
            """UPDATE ingestion_jobs
               SET status = :status,
                   attempts = attempts + :inc,
                   error = :error,
                   updated_at = :updated_at
               WHERE id = :id""",
            {
                'id': job_id,
                'status': status,
                'inc': 1 if increment_attempts else 0,
                'error': error,
                'updated_at': _now_iso(),
            },
        )


def retry_failed_jobs() -> int:
    db = get_db()
    with transaction(db):
        cur = db.execute(
            "UPDATE ingestion_jobs SET status = 'pending', error = NULL, updated_at = ? WHERE status = 'failed'",
            (_now_iso(),),
        )
        return cur.rowcount


def get_queue_counts() -> Dict[str, int]:
    db = get_db()
    rows = db.execute('SELECT status, COUNT(*) as cnt FROM ingestion_jobs GROUP BY status').fetchall()
    counts = {r['status']: int(r['cnt']) for r in rows}
    pending = counts.get('pending', 0)
    running = counts.get('running', 0)
    done = counts.get('done', 0)
    failed = counts.get('failed', 0)
    return {'pending': pending, 'running': running, 'done': done, 'failed': failed, 'total': pending + running + done + failed}


def list_failed_jobs(limit: int = 100) -> List[IngestionJobRecord]:
    db = get_db()
    rows = db.execute(
        """SELECT id, symbol, report_path, report_type, file_text,
                  fiscal_year_hint, period_hint, priority, status, attempts, error, updated_at
           FROM ingestion_jobs
           WHERE status = 'failed'
           ORDER BY updated_at DESC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    return [IngestionJobRecord(**dict(r)) for r in rows]


def list_all_jobs() -> List[IngestionJobRecord]:
    db = get_db()
    rows = db.execute(
        """SELECT id, symbol, report_path, report_type, file_text,
                  fiscal_year_hint, period_hint, priority, status, attempts, error, updated_at
           FROM ingestion_jobs
           ORDER BY priority DESC, updated_at DESC"""
    ).fetchall()
    return [IngestionJobRecord(**dict(r)) for r in rows]


def get_daily_usage(date: Optional[str] = None) -> int:
    db = get_db()
    d = date or _today_iso()
    row = db.execute('SELECT requests_count FROM ingestion_daily_usage WHERE date = ?', (d,)).fetchone()
    return int(row['requests_count']) if row else 0


def clear_legacy_queue() -> int:
    db = get_db()
    with transaction(db):
        cur = db.execute('DELETE FROM ingestion_jobs')
        return int(cur.rowcount)


def increment_daily_usage(date: Optional[str] = None) -> int:
    db = get_db()
    d = date or _today_iso()
    with transaction(db):
        db.execute(
            """INSERT INTO ingestion_daily_usage (date, requests_count)
               VALUES (?, 1)
               ON CONFLICT(date) DO UPDATE SET requests_count = requests_count + 1""",
            (d,),
        )
    return get_daily_usage(d)
