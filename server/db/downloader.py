import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..models import (
    DownloadActionMode,
    DownloadItemRecord,
    DownloadItemStatus,
    DownloadJobRecord,
    DownloadJobStatus,
    DownloadPresetRecord,
    DownloadPreviewItem,
    DownloadScopeConfig,
    DownloadedFileRecord,
)
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _row_to_job(row: Any) -> DownloadJobRecord:
    raw_logs = row['log_json']
    logs: List[str] = []
    if raw_logs:
        try:
            parsed = json.loads(raw_logs)
            if isinstance(parsed, list):
                logs = [str(x) for x in parsed]
        except Exception:
            logs = []
    return DownloadJobRecord(
        id=row['id'],
        mode=row['mode'],
        status=row['status'],
        throttle_ms=int(row['throttle_ms'] or 1500),
        total_items=int(row['total_items'] or 0),
        completed_items=int(row['completed_items'] or 0),
        skipped_items=int(row['skipped_items'] or 0),
        failed_items=int(row['failed_items'] or 0),
        preset_id=row['preset_id'],
        logs=logs,
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        finished_at=row['finished_at'],
    )


def _row_to_item(row: Any) -> DownloadItemRecord:
    return DownloadItemRecord(
        id=row['id'],
        job_id=row['job_id'],
        symbol=row['symbol'],
        company_name=row['company_name'] or '',
        report_path=row['report_path'],
        file_text=row['file_text'],
        report_type=row['report_type'],
        is_amended=int(row['is_amended'] or 0),
        fiscal_year=row['fiscal_year'],
        fiscal_period=row['fiscal_period'],
        period_end_date=row['period_end_date'],
        filed_date=row['filed_date'],
        target_path=row['target_path'],
        content_hash=row['content_hash'],
        file_size_bytes=row['file_size_bytes'],
        deduped_from_path=row['deduped_from_path'],
        status=row['status'],
        extraction_status=row['extraction_status'],
        error=row['error'],
        attempts=int(row['attempts'] or 0),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
    )


def _row_to_file(row: Any) -> DownloadedFileRecord:
    return DownloadedFileRecord(**dict(row))


def _row_to_preset(row: Any) -> DownloadPresetRecord:
    cfg_raw = json.loads(row['config_json']) if row['config_json'] else {}
    return DownloadPresetRecord(
        id=row['id'],
        name=row['name'],
        config=DownloadScopeConfig(**cfg_raw),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
    )


def reset_stale_download_jobs() -> int:
    db = get_db()
    now = _now_iso()
    stale_rows = db.execute("SELECT id FROM download_jobs WHERE status = 'running'").fetchall()
    stale_ids = [str(r['id']) for r in stale_rows]
    with transaction(db):
        db.execute(
            "UPDATE download_items SET status = 'pending', updated_at = ? WHERE status IN ('downloading', 'extracting')",
            (now,),
        )
        cur = db.execute(
            "UPDATE download_jobs SET status = 'paused', updated_at = ? WHERE status = 'running'",
            (now,),
        )
        count = int(cur.rowcount)
    for job_id in stale_ids:
        append_download_job_log(job_id, 'Paused automatically after server restart; ready to resume')
        recompute_download_job_counts(job_id)
    return count


def create_download_job(
    *,
    mode: DownloadActionMode,
    throttle_ms: int,
    items: List[DownloadPreviewItem],
    preset_id: Optional[str] = None,
) -> DownloadJobRecord:
    db = get_db()
    now = _now_iso()
    job_id = str(uuid.uuid4())
    safe_throttle = max(1500, int(throttle_ms))
    logs = [f'[{now}] Created job ({mode}) with {len(items)} files @ {safe_throttle}ms throttle']
    with transaction(db):
        db.execute(
            """INSERT INTO download_jobs (
              id, mode, status, throttle_ms, total_items,
              completed_items, skipped_items, failed_items,
              preset_id, log_json, created_at, updated_at, finished_at
            ) VALUES (?, ?, 'pending', ?, ?, 0, 0, 0, ?, ?, ?, ?, NULL)""",
            (job_id, mode, safe_throttle, len(items), preset_id, json.dumps(logs), now, now),
        )
        for item in items:
            db.execute(
                """INSERT INTO download_items (
                  id, job_id, symbol, company_name, report_path, file_text,
                  report_type, is_amended, fiscal_year, fiscal_period,
                  period_end_date, filed_date, target_path, status,
                  attempts, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?)""",
                (
                    str(uuid.uuid4()),
                    job_id,
                    item.symbol,
                    item.company_name,
                    item.report_path,
                    item.file_text,
                    item.report_type,
                    1 if item.is_amended else 0,
                    item.fiscal_year,
                    item.fiscal_period,
                    item.period_end_date,
                    item.filed_date,
                    item.target_path,
                    now,
                    now,
                ),
            )
    job = get_download_job(job_id)
    assert job is not None
    return job


def get_download_job(job_id: str) -> Optional[DownloadJobRecord]:
    db = get_db()
    row = db.execute('SELECT * FROM download_jobs WHERE id = ?', (job_id,)).fetchone()
    return _row_to_job(row) if row else None


def list_download_jobs(limit: int = 25) -> List[DownloadJobRecord]:
    db = get_db()
    rows = db.execute(
        'SELECT * FROM download_jobs ORDER BY created_at DESC LIMIT ?',
        (limit,),
    ).fetchall()
    return [_row_to_job(r) for r in rows]


def list_download_items(job_id: str) -> List[DownloadItemRecord]:
    db = get_db()
    rows = db.execute(
        'SELECT * FROM download_items WHERE job_id = ? ORDER BY symbol ASC, period_end_date DESC, created_at ASC',
        (job_id,),
    ).fetchall()
    return [_row_to_item(r) for r in rows]


def get_next_pending_download_item(job_id: str) -> Optional[DownloadItemRecord]:
    db = get_db()
    row = db.execute(
        "SELECT * FROM download_items WHERE job_id = ? AND status = 'pending' ORDER BY created_at ASC, symbol ASC LIMIT 1",
        (job_id,),
    ).fetchone()
    return _row_to_item(row) if row else None


def append_download_job_log(job_id: str, line: str) -> None:
    db = get_db()
    now = _now_iso()
    row = db.execute('SELECT log_json FROM download_jobs WHERE id = ?', (job_id,)).fetchone()
    if row is None:
        return
    try:
        logs = json.loads(row['log_json']) if row['log_json'] else []
    except Exception:
        logs = []
    if not isinstance(logs, list):
        logs = []
    logs.append(f'[{now}] {line}')
    if len(logs) > 400:
        logs = logs[-400:]
    with transaction(db):
        db.execute(
            'UPDATE download_jobs SET log_json = ?, updated_at = ? WHERE id = ?',
            (json.dumps(logs), now, job_id),
        )


def recompute_download_job_counts(job_id: str) -> Optional[DownloadJobRecord]:
    db = get_db()
    now = _now_iso()
    rows = db.execute(
        'SELECT status, COUNT(*) as cnt FROM download_items WHERE job_id = ? GROUP BY status',
        (job_id,),
    ).fetchall()
    counts = {r['status']: int(r['cnt']) for r in rows}
    total = sum(counts.values())
    done_cnt = counts.get('done', 0)
    skip_cnt = counts.get('skipped', 0)
    fail_cnt = counts.get('failed', 0)
    with transaction(db):
        db.execute(
            """UPDATE download_jobs
               SET total_items = ?, completed_items = ?, skipped_items = ?, failed_items = ?, updated_at = ?
               WHERE id = ?""",
            (total, done_cnt, skip_cnt, fail_cnt, now, job_id),
        )
    return get_download_job(job_id)


def update_download_job_status(
    job_id: str,
    status: DownloadJobStatus,
    finished: bool = False,
) -> Optional[DownloadJobRecord]:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        db.execute(
            """UPDATE download_jobs
               SET status = ?, updated_at = ?, finished_at = CASE WHEN ? THEN ? ELSE finished_at END
               WHERE id = ?""",
            (status, now, 1 if finished else 0, now, job_id),
        )
    return get_download_job(job_id)


def update_download_item(
    item_id: str,
    *,
    status: Optional[DownloadItemStatus] = None,
    target_path: Optional[str] = None,
    content_hash: Optional[str] = None,
    file_size_bytes: Optional[int] = None,
    deduped_from_path: Optional[str] = None,
    extraction_status: Optional[str] = None,
    error: Optional[str] = None,
    clear_error: bool = False,
    increment_attempts: bool = False,
) -> None:
    db = get_db()
    now = _now_iso()
    sets = ['updated_at = :updated_at']
    params: Dict[str, Any] = {'id': item_id, 'updated_at': now}
    if status is not None:
        sets.append('status = :status')
        params['status'] = status
    if target_path is not None:
        sets.append('target_path = :target_path')
        params['target_path'] = target_path
    if content_hash is not None:
        sets.append('content_hash = :content_hash')
        params['content_hash'] = content_hash
    if file_size_bytes is not None:
        sets.append('file_size_bytes = :file_size_bytes')
        params['file_size_bytes'] = file_size_bytes
    if deduped_from_path is not None:
        sets.append('deduped_from_path = :deduped_from_path')
        params['deduped_from_path'] = deduped_from_path
    if extraction_status is not None:
        sets.append('extraction_status = :extraction_status')
        params['extraction_status'] = extraction_status
    if clear_error:
        sets.append('error = NULL')
    elif error is not None:
        sets.append('error = :error')
        params['error'] = error
    if increment_attempts:
        sets.append('attempts = attempts + 1')

    sql = f"UPDATE download_items SET {', '.join(sets)} WHERE id = :id"
    with transaction(db):
        db.execute(sql, params)


def cancel_pending_download_items(job_id: str) -> int:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        cur = db.execute(
            "UPDATE download_items SET status = 'cancelled', updated_at = ? WHERE job_id = ? AND status IN ('pending', 'downloading', 'extracting')",
            (now, job_id),
        )
        return int(cur.rowcount)


def retry_failed_download_items(
    job_id: str,
    *,
    include_upstream_blocked: bool = False,
) -> int:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        if include_upstream_blocked:
            cur = db.execute(
                "UPDATE download_items SET status = 'pending', error = NULL, updated_at = ? WHERE job_id = ? AND status = 'failed'",
                (now, job_id),
            )
        else:
            cur = db.execute(
                """
                UPDATE download_items
                   SET status = 'pending', error = NULL, updated_at = ?
                 WHERE job_id = ?
                   AND status = 'failed'
                   AND COALESCE(LOWER(error), '') NOT LIKE '%http 403%'
                   AND COALESCE(LOWER(error), '') NOT LIKE '%http 404%'
                   AND COALESCE(LOWER(error), '') NOT LIKE '%http 410%'
                """,
                (now, job_id),
            )
        return int(cur.rowcount)


def upsert_downloaded_file(
    *,
    symbol: str,
    report_path: str,
    report_type: str,
    is_amended: bool,
    fiscal_year: Optional[int],
    fiscal_period: Optional[str],
    period_end_date: Optional[str],
    filed_date: Optional[str],
    local_path: str,
    content_hash: str,
    file_size_bytes: int,
    original_filename: Optional[str] = None,
    source_url: Optional[str] = None,
) -> DownloadedFileRecord:
    db = get_db()
    now = _now_iso()
    fid = str(uuid.uuid4())
    eff_rel = report_path.lstrip('/')
    eff_url = source_url or (f'https://cdn.cse.lk/{eff_rel}' if eff_rel else None)
    with transaction(db):
        db.execute(
            """INSERT INTO downloaded_files (
              id, symbol, report_path, report_type, is_amended,
              fiscal_year, fiscal_period, period_end_date, filed_date,
              local_path, content_hash, file_size_bytes,
              original_filename, source_url, sha256, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_path) DO UPDATE SET
              symbol = excluded.symbol,
              report_type = excluded.report_type,
              is_amended = excluded.is_amended,
              fiscal_year = excluded.fiscal_year,
              fiscal_period = excluded.fiscal_period,
              period_end_date = excluded.period_end_date,
              filed_date = excluded.filed_date,
              local_path = excluded.local_path,
              content_hash = excluded.content_hash,
              file_size_bytes = excluded.file_size_bytes,
              original_filename = COALESCE(excluded.original_filename, downloaded_files.original_filename),
              source_url = COALESCE(excluded.source_url, downloaded_files.source_url),
              sha256 = COALESCE(excluded.sha256, excluded.content_hash)""",
            (
                fid,
                symbol,
                eff_rel,
                report_type,
                1 if is_amended else 0,
                fiscal_year,
                fiscal_period,
                period_end_date,
                filed_date,
                local_path,
                content_hash,
                file_size_bytes,
                original_filename,
                eff_url,
                content_hash,
                now,
            ),
        )
    rec = get_downloaded_file_by_report_path(eff_rel)
    assert rec is not None
    return rec


def get_downloaded_file_by_report_path(report_path: str) -> Optional[DownloadedFileRecord]:
    db = get_db()
    row = db.execute('SELECT * FROM downloaded_files WHERE report_path = ?', (report_path.lstrip('/'),)).fetchone()
    return _row_to_file(row) if row else None


def get_downloaded_file_by_original_filename(filename: str) -> Optional[DownloadedFileRecord]:
    db = get_db()
    row = db.execute('SELECT * FROM downloaded_files WHERE original_filename = ? LIMIT 1', (filename,)).fetchone()
    return _row_to_file(row) if row else None


def get_downloaded_file_by_hash(content_hash: str) -> Optional[DownloadedFileRecord]:
    db = get_db()
    row = db.execute(
        'SELECT * FROM downloaded_files WHERE content_hash = ? OR sha256 = ? LIMIT 1',
        (content_hash, content_hash),
    ).fetchone()
    return _row_to_file(row) if row else None


def get_downloaded_file_by_local_path(local_path: str) -> Optional[DownloadedFileRecord]:
    db = get_db()
    row = db.execute('SELECT * FROM downloaded_files WHERE local_path = ? LIMIT 1', (local_path,)).fetchone()
    return _row_to_file(row) if row else None


def list_downloaded_files(symbol: Optional[str] = None) -> List[DownloadedFileRecord]:
    db = get_db()
    if symbol:
        rows = db.execute(
            'SELECT * FROM downloaded_files WHERE symbol = ? ORDER BY fiscal_year DESC, period_end_date DESC',
            (symbol,),
        ).fetchall()
    else:
        rows = db.execute('SELECT * FROM downloaded_files ORDER BY created_at DESC').fetchall()
    return [_row_to_file(r) for r in rows]


def list_download_presets() -> List[DownloadPresetRecord]:
    db = get_db()
    rows = db.execute('SELECT * FROM download_presets ORDER BY updated_at DESC, name ASC').fetchall()
    return [_row_to_preset(r) for r in rows]


def get_download_preset(preset_id: str) -> Optional[DownloadPresetRecord]:
    db = get_db()
    row = db.execute('SELECT * FROM download_presets WHERE id = ?', (preset_id,)).fetchone()
    return _row_to_preset(row) if row else None


def save_download_preset(name: str, config: DownloadScopeConfig) -> DownloadPresetRecord:
    db = get_db()
    now = _now_iso()
    clean_name = name.strip()
    existing = db.execute('SELECT id FROM download_presets WHERE name = ?', (clean_name,)).fetchone()
    pid = existing['id'] if existing else str(uuid.uuid4())
    cfg_json = config.model_dump_json()
    with transaction(db):
        if existing:
            db.execute(
                'UPDATE download_presets SET config_json = ?, updated_at = ? WHERE id = ?',
                (cfg_json, now, pid),
            )
        else:
            db.execute(
                'INSERT INTO download_presets (id, name, config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)',
                (pid, clean_name, cfg_json, now, now),
            )
    preset = get_download_preset(pid)
    assert preset is not None
    return preset


def delete_download_preset(preset_id: str) -> bool:
    db = get_db()
    with transaction(db):
        cur = db.execute('DELETE FROM download_presets WHERE id = ?', (preset_id,))
        return int(cur.rowcount) > 0
