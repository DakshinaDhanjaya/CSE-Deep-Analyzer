"""Standalone 0-API Local Python Re-Extraction Service.

Runs our upgraded deterministic extraction pipeline (Tier 1 PyMuPDF + Tier 2 pdfplumber +
Secondary SOCE/Notes/Shares/Dividends extractor + expanded SLFRS aliases) on already-downloaded
local PDFs without re-downloading files and with ZERO external HTTP or LLM API calls.
Works cleanly even when `offline_mode = True`.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from ..db.companies import get_company_by_symbol
from ..db.connection import get_db, transaction
from ..extraction.pipeline import extract_and_save_pdf
from ..extraction.secondary import extract_secondary_fields_deterministic
from ..models import CompanyRecord
from ..utils.time_utils import now_sl_hms, now_sl_iso
from .job_runtime import JobControl, PDF_EXTRACT_SEM, register_job, unregister_job
from .pipeline_counts import normalize_pdf_path
from .recompute import recompute_all_scores
from .worker_pool import submit_pdf_task


def _worker_extract_secondary(
    pdf_path: str,
    unit_multiplier: int,
    existing: Dict[str, Any],
    reference_shares: Optional[float],
) -> Any:
    """Top-level picklable pure-CPU worker (NO SQLite connections inside worker)."""
    return extract_secondary_fields_deterministic(
        pdf_path,
        unit_multiplier=unit_multiplier,
        existing_values=existing,
        reference_shares=reference_shares,
    )

logger = logging.getLogger(__name__)

ExtractMode = Literal['pending_and_review', 'backfill_missing_fields', 'force_all']

_control = JobControl('local_reextract')
_state_lock = threading.Lock()
_worker_thread: Optional[threading.Thread] = None

_status: Dict[str, Any] = {
    'state': 'idle',
    'pause_reason': None,
    'running': False,
    'mode': 'pending_and_review',
    'auto_recompute': True,
    'total': 0,
    'processed': 0,
    'valid_count': 0,
    'needs_review_count': 0,
    'fields_filled': 0,
    'skipped': 0,
    'skipped_missing': 0,
    'errors': 0,
    'current_symbol': None,
    'current_file': None,
    'last_error': None,
    'recomputed': False,
    'started_at': None,
    'finished_at': None,
    'elapsed_sec': 0.0,
    'outcome': None,
    'summary': None,
    'target_symbols': [],
    'logs': [],
}
_started_mono: Optional[float] = None


def _append_log(msg: str) -> None:
    stamp = now_sl_hms()
    line = f'[{stamp}] {str(msg)[:2000]}'
    with _state_lock:
        logs: List[str] = _status.setdefault('logs', [])
        logs.append(line)
        if len(logs) > 80:
            del logs[:-80]
        full_logs: List[str] = _status.setdefault('full_logs', [])
        full_logs.append(line)
        if len(full_logs) > 10000:
            del full_logs[: len(full_logs) - 10000]


def get_local_reextract_full_log(*, errors_only: bool = False) -> Dict[str, Any]:
    from .ops_jobs import _classify_log_level, format_transcript_text
    with _state_lock:
        lines = list(_status.get('full_logs') or _status.get('logs') or [])
        entries = [{'ts': '', 'level': _classify_log_level(ln), 'line': ln} for ln in lines]
        return {
            'job_key': 'local_reextract',
            **format_transcript_text(
                label='Local Python Re-Extraction',
                started_at=_status.get('started_at'),
                state=str(_control.state),
                processed=int(_status.get('processed') or 0),
                total=int(_status.get('total') or 0),
                elapsed_sec=float(_status.get('elapsed_sec') or 0.0),
                summary=_status.get('summary') or _status.get('message'),
                entries=entries,
                errors_only=errors_only,
            ),
        }


def _now_iso() -> str:
    return now_sl_iso()


def _is_ai_verified_row(row: Dict[str, Any]) -> bool:
    chk = str(row.get('extraction_checks_json') or '').lower()
    es = str(row.get('extraction_status') or '').lower()
    return ('ai_math_verified' in chk) or ('tier3_extraction_method' in chk) or ('ai_verified' in es)


def _is_manual_row(row: Dict[str, Any]) -> bool:
    st = str(row.get('status') or '').lower()
    es = str(row.get('extraction_status') or '').lower()
    prof = str(row.get('profile_used') or '').lower()
    return st == 'manual' or es == 'manual' or 'manual' in prof


def get_local_reextract_status() -> Dict[str, Any]:
    with _state_lock:
        out = dict(_status)
        out['logs'] = list(_status.get('logs') or [])
        running = _control.state in ('running', 'pausing', 'paused', 'stopping')
        if running and _started_mono is not None:
            out['elapsed_sec'] = round(max(0.0, time.monotonic() - _started_mono), 1)
    out['state'] = _control.state
    out['pause_reason'] = _control.pause_reason
    out['running'] = running
    return out


def pause_local_reextract(reason: str = 'manual') -> Dict[str, Any]:
    _control.request_pause(reason=reason)
    return get_local_reextract_status()


def resume_local_reextract() -> Dict[str, Any]:
    _control.request_resume()
    return get_local_reextract_status()


def stop_local_reextract() -> Dict[str, Any]:
    _control.request_stop()
    return get_local_reextract_status()


def _collect_candidates(
    mode: ExtractMode,
    symbols: Optional[List[str]] = None,
    overwrite_ai: bool = False,
) -> List[Dict[str, Any]]:
    db = get_db()
    clean_syms = [s.strip().upper() for s in (symbols or []) if s and s.strip()]
    sym_where = ''
    params: List[Any] = []
    if clean_syms:
        placeholders = ','.join('?' * len(clean_syms))
        sym_where = f' AND symbol IN ({placeholders})'
        params.extend(clean_syms)

    if mode == 'backfill_missing_fields':
        rows = db.execute(
            f"""
            SELECT id, symbol, fiscal_year, period, level, pdf_path, units_multiplier,
                   dividends_paid, dividends_per_share, shares_outstanding, lease_liabilities,
                   status, extraction_status, profile_used, extraction_checks_json
            FROM reports
            WHERE LOWER(COALESCE(status, '')) = 'valid'
              AND pdf_path IS NOT NULL AND TRIM(pdf_path) != ''
              AND (dividends_paid IS NULL OR dividends_per_share IS NULL OR shares_outstanding IS NULL)
              {sym_where}
            ORDER BY symbol, fiscal_year DESC, period
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    # pending_and_review or force_all: gather from downloaded_files + reports
    candidates: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    # Check reports rows with local pdf_path first
    rep_rows = db.execute(
        f"""
        SELECT id, symbol, fiscal_year, period, level, pdf_path, units_multiplier,
               status, extraction_status, profile_used, extraction_checks_json
        FROM reports
        WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''
          {sym_where}
        ORDER BY symbol, fiscal_year DESC, period
        """,
        params,
    ).fetchall()

    rep_by_path: Dict[str, Dict[str, Any]] = {}
    for rr in rep_rows:
        d = dict(rr)
        p = str(d.get('pdf_path') or '')
        if not p:
            continue
        rep_by_path[normalize_pdf_path(p)] = d
        st = str(d.get('status') or '').lower()
        if mode == 'pending_and_review':
            if st == 'valid' or _is_manual_row(d):
                continue
        elif mode == 'force_all':
            if _is_manual_row(d):
                continue
            if not overwrite_ai and st == 'valid' and _is_ai_verified_row(d):
                continue
        seen_paths.add(normalize_pdf_path(p))
        candidates.append(d)

    # Include unlinked/unextracted downloaded_files rows
    df_exists = bool(db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='downloaded_files'").fetchone())
    if df_exists:
        df_cols = {r[1] for r in db.execute('PRAGMA table_info(downloaded_files)').fetchall()}
        path_col = 'local_path' if 'local_path' in df_cols else ('target_path' if 'target_path' in df_cols else 'file_path')
        fy_col = 'fiscal_year' if 'fiscal_year' in df_cols else 'NULL'
        per_col = 'fiscal_period' if 'fiscal_period' in df_cols else ('period' if 'period' in df_cols else 'NULL')
        if path_col in df_cols:
            df_rows = db.execute(
                f"""
                SELECT symbol, {path_col} AS pdf_path, {fy_col} AS fiscal_year, {per_col} AS period
                FROM downloaded_files
                WHERE {path_col} IS NOT NULL AND TRIM({path_col}) != ''
                  {sym_where}
                ORDER BY symbol
                """,
                params,
            ).fetchall()
            for dr in df_rows:
                d = dict(dr)
                p = str(d.get('pdf_path') or '')
                norm_p = normalize_pdf_path(p)
                if not p or not norm_p or norm_p in seen_paths:
                    continue
                if mode == 'pending_and_review' and norm_p in rep_by_path:
                    existing_r = rep_by_path[norm_p]
                    if str(existing_r.get('status') or '').lower() == 'valid':
                        continue
                if mode == 'force_all' and norm_p in rep_by_path:
                    existing_r = rep_by_path[norm_p]
                    if _is_manual_row(existing_r):
                        continue
                    if not overwrite_ai and str(existing_r.get('status') or '').lower() == 'valid' and _is_ai_verified_row(existing_r):
                        continue
                seen_paths.add(norm_p)
                candidates.append(d)

    return candidates


def run_local_reextract(
    *,
    mode: ExtractMode = 'pending_and_review',
    symbols: Optional[List[str]] = None,
    auto_recompute: bool = True,
    overwrite_ai: bool = False,
) -> Dict[str, Any]:
    """Synchronously execute the 0-API local re-extraction batch (used by background thread and tests)."""
    global _started_mono
    _control.reset('running')
    register_job('local_reextract', _control, threading.current_thread())
    _started_mono = time.monotonic()
    candidates = _collect_candidates(mode=mode, symbols=symbols, overwrite_ai=overwrite_ai)

    with _state_lock:
        _status.update(
            {
                'state': 'running',
                'pause_reason': None,
                'running': True,
                'mode': mode,
                'auto_recompute': auto_recompute,
                'total': len(candidates),
                'processed': 0,
                'valid_count': 0,
                'needs_review_count': 0,
                'fields_filled': 0,
                'skipped': 0,
                'skipped_missing': 0,
                'errors': 0,
                'current_symbol': None,
                'current_file': None,
                'last_error': None,
                'recomputed': False,
                'started_at': _now_iso(),
                'finished_at': None,
                'elapsed_sec': 0.0,
                'outcome': None,
                'summary': None,
                'target_symbols': [s.strip().upper() for s in (symbols or []) if s and s.strip()],
                'logs': [],
            }
        )
    _append_log(f'Queued {len(candidates)} local PDF(s) (mode={mode})')

    any_updated = False
    db = get_db()
    try:
        for item in candidates:
            if not _control.wait_if_paused():
                _control.mark_stopped()
                break

            sym = str(item.get('symbol') or '').upper()
            pdf_path = str(item.get('pdf_path') or '')
            with _state_lock:
                _status['current_symbol'] = sym
                _status['current_file'] = os.path.basename(pdf_path) if pdf_path else None

            if not pdf_path or not os.path.exists(pdf_path):
                with _state_lock:
                    _status['skipped_missing'] += 1
                    _status['skipped'] += 1
                    _status['processed'] += 1
                continue

            if mode == 'backfill_missing_fields':
                try:
                    comp = get_company_by_symbol(sym)
                    existing = {
                        'dividends_paid': item.get('dividends_paid'),
                        'dividends_per_share': item.get('dividends_per_share'),
                        'shares_outstanding': item.get('shares_outstanding'),
                        'lease_liabilities': item.get('lease_liabilities'),
                    }
                    with PDF_EXTRACT_SEM:
                        use_proc_pool = os.environ.get('CSE_DISABLE_PDF_POOL') != '1' and os.environ.get('PYTEST_CURRENT_TEST') is None
                        if use_proc_pool:
                            found, _ = submit_pdf_task(
                                _worker_extract_secondary,
                                pdf_path,
                                int(item.get('units_multiplier') or 1),
                                existing,
                                comp.quantity_issued if comp else None,
                            ).result(timeout=120)
                        else:
                            found, _ = extract_secondary_fields_deterministic(
                                pdf_path,
                                unit_multiplier=int(item.get('units_multiplier') or 1),
                                existing_values=existing,
                                reference_shares=comp.quantity_issued if comp else None,
                            )
                    updates = {k: v for k, v in found.items() if existing.get(k) is None and v is not None}
                    if updates:
                        set_clause = ', '.join(f'{k} = ?' for k in updates)
                        vals = list(updates.values()) + [item['id']]
                        with transaction(db):
                            db.execute(f'UPDATE reports SET {set_clause} WHERE id = ?', vals)
                        any_updated = True
                        with _state_lock:
                            _status['fields_filled'] += len(updates)
                            _status['valid_count'] += 1
                    else:
                        with _state_lock:
                            _status['skipped'] += 1
                except Exception as exc:
                    logger.warning('Backfill failed for %s (%s): %s', sym, pdf_path, exc)
                    with _state_lock:
                        _status['errors'] += 1
                        _status['last_error'] = f'{sym}: {exc}'
                finally:
                    with _state_lock:
                        _status['processed'] += 1
                    time.sleep(0.01)
                continue

            # pending_and_review / force_all: run full local deterministic pipeline (0 API)
            try:
                if _is_manual_row(item):
                    with _state_lock:
                        _status['skipped'] += 1
                        _status['processed'] += 1
                    continue
                if mode == 'force_all' and not overwrite_ai and str(item.get('status') or '').lower() == 'valid' and _is_ai_verified_row(item):
                    with _state_lock:
                        _status['skipped'] += 1
                        _status['processed'] += 1
                    continue

                comp = get_company_by_symbol(sym) or CompanyRecord(symbol=sym, name=sym, sector='Unknown')
                with PDF_EXTRACT_SEM:
                    res, saved = extract_and_save_pdf(
                        pdf_path,
                        company=comp,
                        fiscal_year_hint=item.get('fiscal_year'),
                        period_hint=item.get('period'),
                        recompute=False,
                        gemini_fallback=False,
                    )
                if saved is not None and str(saved.status or '').lower() == 'valid':
                    any_updated = True
                    with _state_lock:
                        _status['valid_count'] += 1
                else:
                    if saved is not None:
                        any_updated = True
                    with _state_lock:
                        _status['needs_review_count'] += 1
            except Exception as exc:
                logger.warning('Local extract failed for %s (%s): %s', sym, pdf_path, exc)
                with _state_lock:
                    _status['errors'] += 1
                    _status['last_error'] = f'{sym}: {exc}'
            finally:
                with _state_lock:
                    _status['processed'] += 1
                time.sleep(0.01)

        if _control.is_stopped():
            _control.mark_stopped()
        else:
            if auto_recompute and any_updated:
                try:
                    recompute_all_scores()
                    with _state_lock:
                        _status['recomputed'] = True
                except Exception as exc:
                    logger.warning('Auto-recompute after local extract failed: %s', exc)
            _control.mark_completed()
    except Exception as exc:
        _control.mark_failed(str(exc))
        with _state_lock:
            _status['last_error'] = str(exc)
    finally:
        unregister_job('local_reextract')
        with _state_lock:
            if _started_mono is not None:
                _status['elapsed_sec'] = round(max(0.0, time.monotonic() - _started_mono), 1)
                _started_mono = None
            _status['state'] = _control.state
            _status['pause_reason'] = _control.pause_reason
            _status['running'] = False
            _status['current_symbol'] = None
            _status['current_file'] = None
            _status['finished_at'] = _now_iso()
            v_cnt = int(_status.get('valid_count') or 0)
            f_cnt = int(_status.get('fields_filled') or 0)
            nr_cnt = int(_status.get('needs_review_count') or 0)
            e_cnt = int(_status.get('errors') or 0)
            tot_cnt = int(_status.get('total') or 0)
            if _control.state == 'failed' or (e_cnt > 0 and v_cnt == 0 and f_cnt == 0 and nr_cnt == 0):
                _status['outcome'] = 'failed'
                _status['summary'] = f"Failed · {_status.get('last_error') or f'{e_cnt} error(s)'}"
            elif v_cnt > 0 or f_cnt > 0:
                _status['outcome'] = 'verified' if (v_cnt > 0 and nr_cnt == 0 and e_cnt == 0) else 'updated'
                parts = []
                if v_cnt > 0:
                    parts.append(f'{v_cnt} valid')
                if f_cnt > 0:
                    parts.append(f'+{f_cnt} field(s)')
                if nr_cnt > 0:
                    parts.append(f'{nr_cnt} review')
                if e_cnt > 0:
                    parts.append(f'{e_cnt} err')
                _status['summary'] = ' · '.join(parts)
            elif tot_cnt == 0:
                _status['outcome'] = 'no_change'
                _status['summary'] = 'Completed · No pending PDFs to extract'
            else:
                _status['outcome'] = 'no_change'
                _status['summary'] = f'Completed · {nr_cnt} still review, {_status.get("skipped", 0)} unchanged'

    return get_local_reextract_status()


def start_local_reextract_async(
    *,
    mode: ExtractMode = 'pending_and_review',
    symbols: Optional[List[str]] = None,
    auto_recompute: bool = True,
    overwrite_ai: bool = False,
) -> Dict[str, Any]:
    global _worker_thread
    if _control.state in ('running', 'pausing', 'paused', 'stopping'):
        return get_local_reextract_status()
    _control.reset('running')
    _worker_thread = threading.Thread(
        target=run_local_reextract,
        kwargs={
            'mode': mode,
            'symbols': symbols,
            'auto_recompute': auto_recompute,
            'overwrite_ai': overwrite_ai,
        },
        name='local-python-reextract',
        daemon=True,
    )
    _worker_thread.start()
    return get_local_reextract_status()
