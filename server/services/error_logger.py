import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..db.connection import get_db, transaction
from ..utils.time_utils import normalize_ts_to_sl, now_sl_iso


def _now_iso() -> str:
    return now_sl_iso()


def classify_error_type(error_msg: str, status_code: Optional[int] = None) -> str:
    low = (error_msg or '').lower()
    if 'quota_exhausted' in low or any(
        k in low for k in ('exceeded your current quota', 'check your plan and billing', 'daily limit', 'per day', 'rpd', 'tpd')
    ):
        return 'quota_exhausted'
    if status_code == 429 or '429' in low or 'rate_limit' in low or 'rate limit' in low:
        return 'http_429'
    if 'timed out' in low or 'timeout' in low or 'connection reset' in low:
        return 'timeout'
    if 'missing_required' in low:
        return 'missing_required'
    if 'accounting_math' in low or 'balance_sheet_imbalance' in low or 'eps_consistency' in low:
        return 'accounting_math'
    if 'verbatim_hallucination' in low:
        return 'verbatim_hallucination'
    if 'group_first' in low:
        return 'group_first'
    if 'non-json' in low or 'json_validate_failed' in low or 'validation error' in low or 'validationerror' in low:
        return 'parse_error'
    if status_code is not None and 400 <= status_code < 500:
        return 'http_4xx'
    if status_code is not None and status_code >= 500:
        return 'http_5xx'
    return 'other'


def log_system_error(
    *,
    source: str,
    stage: str,
    error_message: str,
    severity: str = 'error',
    ticker: Optional[str] = None,
    report_id: Optional[str] = None,
    period_label: Optional[str] = None,
    provider: Optional[str] = None,
    key_label: Optional[str] = None,
    model: Optional[str] = None,
    error_type: Optional[str] = None,
    status_code: Optional[int] = None,
    context: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    try:
        db = get_db()
        etype = error_type or classify_error_type(error_message, status_code=status_code)
        ctx_json = json.dumps(context) if context else None
        now_iso = _now_iso()
        with transaction(db):
            cur = db.execute(
                """
                INSERT INTO system_error_logs (
                    created_at, source, stage, severity, ticker, report_id,
                    period_label, provider, key_label, model, error_type,
                    error_message, context_json, resolved
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    now_iso,
                    source,
                    stage,
                    severity,
                    ticker,
                    report_id,
                    period_label,
                    provider,
                    key_label,
                    model,
                    etype,
                    str(error_message or ''),
                    ctx_json,
                ),
            )
            return int(cur.lastrowid or 0)
    except Exception:
        return None


def resolve_report_errors(report_id: str, source: Optional[str] = None) -> int:
    if not report_id:
        return 0
    try:
        db = get_db()
        with transaction(db):
            if source:
                cur = db.execute(
                    'UPDATE system_error_logs SET resolved = 1 WHERE report_id = ? AND source = ? AND resolved = 0',
                    (report_id, source),
                )
            else:
                cur = db.execute(
                    'UPDATE system_error_logs SET resolved = 1 WHERE report_id = ? AND resolved = 0',
                    (report_id,),
                )
            return int(cur.rowcount or 0)
    except Exception:
        return 0


def list_system_error_logs(
    *,
    source: Optional[str] = None,
    error_type: Optional[str] = None,
    ticker: Optional[str] = None,
    unresolved_only: bool = True,
    limit: int = 200,
) -> Dict[str, Any]:
    db = get_db()
    clauses: List[str] = []
    params: List[Any] = []
    if unresolved_only:
        clauses.append('resolved = 0')
    if source and source.strip():
        clauses.append('source = ?')
        params.append(source.strip())
    if error_type and error_type.strip():
        clauses.append('error_type = ?')
        params.append(error_type.strip())
    if ticker and ticker.strip():
        clauses.append('UPPER(ticker) LIKE ?')
        params.append(f'%{ticker.strip().upper()}%')

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ''
    rows = db.execute(
        f'SELECT * FROM system_error_logs {where_sql} ORDER BY id DESC LIMIT ?',
        (*params, max(1, min(1000, int(limit)))),
    ).fetchall()

    sum_where = 'WHERE resolved = 0' if unresolved_only else ''
    sum_rows = db.execute(
        f'SELECT error_type, COUNT(*) AS cnt FROM system_error_logs {sum_where} GROUP BY error_type ORDER BY cnt DESC'
    ).fetchall()
    summary_by_type = {str(r['error_type']): int(r['cnt']) for r in sum_rows}
    total_unresolved = int(db.execute('SELECT COUNT(*) FROM system_error_logs WHERE resolved = 0').fetchone()[0])

    items = []
    for r in rows:
        d = dict(r)
        d['created_at'] = normalize_ts_to_sl(d.get('created_at'))
        items.append(d)
    return {
        'items': items,
        'summary_by_type': summary_by_type,
        'total_unresolved': total_unresolved,
    }


def resolve_error_log(log_id: int) -> bool:
    db = get_db()
    with transaction(db):
        cur = db.execute('UPDATE system_error_logs SET resolved = 1 WHERE id = ?', (log_id,))
        return (cur.rowcount or 0) > 0


def clear_error_logs(resolved_only: bool = True) -> int:
    db = get_db()
    with transaction(db):
        if resolved_only:
            cur = db.execute('DELETE FROM system_error_logs WHERE resolved = 1')
        else:
            cur = db.execute('DELETE FROM system_error_logs')
        return int(cur.rowcount or 0)


def export_error_logs(
    *,
    fmt: str = 'json',
    source: Optional[str] = None,
    error_type: Optional[str] = None,
    ticker: Optional[str] = None,
    unresolved_only: bool = False,
) -> str:
    data = list_system_error_logs(
        source=source,
        error_type=error_type,
        ticker=ticker,
        unresolved_only=unresolved_only,
        limit=1000,
    )['items']
    if fmt.lower() == 'csv':
        buf = io.StringIO()
        fieldnames = [
            'id', 'created_at', 'source', 'stage', 'severity', 'ticker',
            'report_id', 'period_label', 'provider', 'key_label', 'model',
            'error_type', 'error_message', 'resolved',
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for row in data:
            writer.writerow(row)
        return buf.getvalue()
    return json.dumps(data, indent=2)
