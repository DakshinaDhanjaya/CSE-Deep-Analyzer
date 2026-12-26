from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait as wait_futures
import gc
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from ..db.companies import list_companies
from ..db.connection import get_db, transaction
from ..extraction.key_pool import (
    get_ai_control_settings,
    get_soonest_cooldown_info,
    list_api_keys_masked,
    select_ordered_keys,
)
from ..extraction.tier3_ai import extract_with_tier3_ai
from ..extraction.tier3_verifier import verify_and_persist_tier3
from .error_logger import log_system_error, resolve_report_errors
from .job_runtime import (
    AI_RECOVERY_SEM,
    JobControl,
    PDF_EXTRACT_SEM,
    register_job,
    unregister_job,
)
from .pipeline_counts import (
    _is_covered_by_existing_report,
    _sibling_base,
    classify_report_row,
    compute_pipeline_reconciliation,
    load_deduplicated_classified_reports,
    normalize_pdf_path,
)
from .recompute import recompute_all_scores

AUTO_PAUSE_FAILURE_THRESHOLD = 5
_INFRA_ERR_MARKERS = ('429', 'resource_exhausted', 'quota', 'timeout', 'timed out', 'connection', '503', '401', '403', 'invalid_key', 'auth')


def _is_infra_failure(err_text: str) -> bool:
    low = (err_text or '').lower()
    return any(tok in low for tok in _INFRA_ERR_MARKERS)

_tier3_status: Dict[str, Any] = {
    'state': 'idle',
    'running': False,
    'paused': False,
    'stop_requested': False,
    'target': 'partial_first',
    'processed': 0,
    'total': 0,
    'limit': 0,
    'upgraded': 0,
    'rejected': 0,
    'gate_rejected': 0,
    'errors': 0,
    'rejection_reasons': {},
    'active_provider': None,
    'active_key_label': None,
    'current_symbol': None,
    'active_workers': 0,
    'started_at': None,
    'cooldown_message': None,
    'pause_reason': None,
    'last_provider': None,
    'last_error': None,
    'recent_events': [],
    'updated_at': None,
}
_tier3_lock = threading.Lock()
_cooldown_wait_lock = threading.Lock()
_stop_event = threading.Event()
_pause_event = threading.Event()
_tier3_ctrl = JobControl('tier3_backfill', stop_event=_stop_event, pause_event=_pause_event)
_unlinked_ctrl = JobControl('extract_unlinked')
_started_mono: Optional[float] = None
_ended_mono: Optional[float] = None
_paused_accum_sec: float = 0.0
_pause_started_mono: Optional[float] = None
_completion_times: List[float] = []


def _reset_telemetry_locked(now_iso: str) -> None:
    global _started_mono, _ended_mono, _paused_accum_sec, _pause_started_mono, _completion_times
    _started_mono = time.monotonic()
    _ended_mono = None
    _paused_accum_sec = 0.0
    _pause_started_mono = None
    _completion_times = []
    _tier3_status['started_at'] = now_iso
    _tier3_status['active_workers'] = 0


def _active_elapsed_locked(now_m: Optional[float] = None) -> float:
    if _started_mono is None:
        return 0.0
    ref_m = now_m if now_m is not None else (
        _ended_mono if (_ended_mono is not None and not _tier3_status['running']) else time.monotonic()
    )
    paused_now = (ref_m - _pause_started_mono) if (_pause_started_mono is not None and _tier3_status['paused']) else 0.0
    return max(0.0, (ref_m - _started_mono) - _paused_accum_sec - paused_now)


def _compute_telemetry_locked() -> Dict[str, Any]:
    elapsed = _active_elapsed_locked()
    processed = int(_tier3_status['processed'])
    total = int(_tier3_status['total'])
    completion_pct = round((processed / total) * 100.0, 1) if total > 0 else 0.0
    rate_per_sec = 0.0
    if processed > 0 and elapsed > 0.0:
        overall_rate = processed / elapsed
        if len(_completion_times) >= 4:
            k = min(12, len(_completion_times))
            dt_win = _completion_times[-1] - _completion_times[-k]
            if dt_win >= 1.5:
                rolling_rate = (k - 1) / dt_win
                rate_per_sec = 0.7 * rolling_rate + 0.3 * overall_rate
            else:
                rate_per_sec = overall_rate
        else:
            rate_per_sec = overall_rate
    pdfs_per_min = round(rate_per_sec * 60.0, 1) if rate_per_sec > 0 else 0.0
    if not _tier3_status['running'] and total > 0 and processed >= total:
        eta_seconds: Optional[int] = 0
    elif processed <= 0 or total <= 0 or rate_per_sec <= 0:
        eta_seconds = None
    else:
        eta_seconds = max(0, round((total - processed) / rate_per_sec))
    return {
        'elapsed_seconds': int(round(elapsed)),
        'completion_pct': completion_pct,
        'eta_seconds': eta_seconds,
        'pdfs_per_min': pdfs_per_min,
    }


from ..utils.time_utils import now_sl_hms, now_sl_iso

def _now_iso() -> str:
    return now_sl_iso()


def _push_event(ev: Dict[str, Any]) -> None:
    with _tier3_lock:
        events = list(_tier3_status['recent_events'])
        events.insert(0, ev)
        _tier3_status['recent_events'] = events[:60]
        full_events = list(_tier3_status.get('full_events') or [])
        full_events.append(ev)
        if len(full_events) > 10000:
            del full_events[: len(full_events) - 10000]
        _tier3_status['full_events'] = full_events


def get_tier3_full_log(*, errors_only: bool = False) -> Dict[str, Any]:
    from .ops_jobs import format_transcript_text
    with _tier3_lock:
        events = list(_tier3_status.get('full_events') or reversed(_tier3_status.get('recent_events') or []))
        entries = []
        for ev in events:
            outcome = str(ev.get('outcome') or 'info')
            lvl = 'error' if outcome in ('error', 'gate_rejected', 'failed') else ('ok' if outcome == 'auto_verified' else 'warn')
            line = f"[{outcome}] {ev.get('symbol', '')} {ev.get('period', '')} ({ev.get('key_label', '')}) — {ev.get('detail', '')}"
            entries.append({'ts': str(ev.get('ts') or ''), 'level': lvl, 'line': line})
        return {
            'job_key': 'tier3_backfill',
            **format_transcript_text(
                label='Tier-3 AI Recovery Batch',
                started_at=_tier3_status.get('started_at'),
                state=str(_tier3_status.get('state') or 'idle'),
                processed=int(_tier3_status.get('processed') or 0),
                total=int(_tier3_status.get('total') or 0),
                elapsed_sec=float(_tier3_status.get('elapsed_seconds') or 0.0),
                summary=f"{_tier3_status.get('upgraded', 0)} verified · {_tier3_status.get('gate_rejected', 0)} gate-rej · {_tier3_status.get('errors', 0)} err",
                entries=entries,
                errors_only=errors_only,
            ),
        }


_providers_cache: Dict[str, Any] = {
    'gemini_configured': 0,
    'groq_configured': 0,
    'openrouter_configured': 0,
    'has_any': False,
}
_providers_cache_ts: float = 0.0
_PROVIDERS_CACHE_TTL_SEC = 15.0


def _get_cached_providers() -> Dict[str, Any]:
    """Keep /status zero-DB during high-frequency polling by caching key counts for 15s."""
    global _providers_cache, _providers_cache_ts
    now_m = time.monotonic()
    if now_m - _providers_cache_ts < _PROVIDERS_CACHE_TTL_SEC and _providers_cache_ts > 0:
        return dict(_providers_cache)
    try:
        keys = list_api_keys_masked()
        ready_keys = [k for k in keys if k['enabled'] and k['last_status'] != 'invalid_key']
        _providers_cache = {
            'gemini_configured': sum(1 for k in ready_keys if k['provider'] == 'gemini'),
            'groq_configured': sum(1 for k in ready_keys if k['provider'] == 'groq'),
            'openrouter_configured': sum(1 for k in ready_keys if k['provider'] == 'openrouter'),
            'has_any': len(ready_keys) > 0,
        }
        _providers_cache_ts = now_m
    except Exception:
        pass
    return dict(_providers_cache)


def get_tier3_backfill_status() -> Dict[str, Any]:
    provs = _get_cached_providers()
    with _tier3_lock:
        telemetry = _compute_telemetry_locked()
        return {
            **_tier3_status,
            **telemetry,
            'rejection_reasons': dict(_tier3_status['rejection_reasons']),
            'recent_events': list(_tier3_status['recent_events']),
            'providers': provs,
        }


def pause_tier3_backfill(reason: str = 'manual') -> Dict[str, Any]:
    global _pause_started_mono
    # Signal pause immediately without waiting on worker I/O locks
    _tier3_ctrl.request_pause(reason=reason)
    with _tier3_lock:
        if _tier3_status['running'] and not _tier3_status['paused']:
            _tier3_status['paused'] = True
            _tier3_status['state'] = 'paused'
            _tier3_status['pause_reason'] = reason
            _pause_started_mono = time.monotonic()
    return get_tier3_backfill_status()


def resume_tier3_backfill() -> Dict[str, Any]:
    global _paused_accum_sec, _pause_started_mono
    _tier3_ctrl.request_resume()
    with _tier3_lock:
        if _tier3_status['running']:
            if _pause_started_mono is not None:
                _paused_accum_sec += max(0.0, time.monotonic() - _pause_started_mono)
                _pause_started_mono = None
            _tier3_status['paused'] = False
            _tier3_status['pause_reason'] = None
            _tier3_status['state'] = 'running'
    return get_tier3_backfill_status()


def stop_tier3_backfill() -> Dict[str, Any]:
    global _paused_accum_sec, _pause_started_mono
    # Signal stop immediately (wakes all Event.wait sleeps in <50ms)
    _tier3_ctrl.request_stop()
    with _tier3_lock:
        if _tier3_status['running']:
            if _pause_started_mono is not None:
                _paused_accum_sec += max(0.0, time.monotonic() - _pause_started_mono)
                _pause_started_mono = None
            _tier3_status['stop_requested'] = True
            _tier3_status['paused'] = False
            _tier3_status['pause_reason'] = None
            _tier3_status['state'] = 'stopping'
    return get_tier3_backfill_status()


def _classify_report_row(r: Any) -> Dict[str, Any]:
    return classify_report_row(r)


def _load_deduplicated_classified_reports() -> List[Dict[str, Any]]:
    return load_deduplicated_classified_reports()


def _compute_pipeline_reconciliation() -> Dict[str, Any]:
    return compute_pipeline_reconciliation()


def get_verification_summary() -> Dict[str, Any]:
    items = _load_deduplicated_classified_reports()
    total = len(items)
    comp = [x for x in items if x['bucket'] == 'complete']
    part = [x for x in items if x['bucket'] == 'partial']
    unv = [x for x in items if x['bucket'] == 'unverified']

    comp_methods = {'Rule': 0, 'PDFPlumber': 0, 'AI-Verified': 0}
    for x in comp:
        m = x['extraction_method']
        comp_methods[m] = comp_methods.get(m, 0) + 1

    # Mutually exclusive partial buckets:
    # 1. math_or_unit_only (no alias_not_found error)
    # 2. missing_1_2_fields (core_fields_count >= 6 and not math_or_unit_only)
    # 3. other_partial (everything else in partial)
    part_math_unit = 0
    part_missing_1_2 = 0
    part_other = 0
    for x in part:
        if 'alias_not_found' not in x['error_codes']:
            part_math_unit += 1
        elif x['core_fields_count'] >= 6:
            part_missing_1_2 += 1
        else:
            part_other += 1

    # Mutually exclusive unverified buckets with deterministic priority:
    # scanned -> statement_not_found -> ai_gate_failed -> other
    unv_scan = 0
    unv_stmt = 0
    unv_gate = 0
    unv_other = 0
    for x in unv:
        if 'scanned_pdf_unsupported' in x['error_codes']:
            unv_scan += 1
        elif 'statement_not_found' in x['error_codes']:
            unv_stmt += 1
        elif x['ai_gate_reason']:
            unv_gate += 1
        else:
            unv_other += 1

    target_80 = max(0, int(round(total * 0.80)) - len(comp))
    return {
        'total_reports': total,
        'goal_80_remaining': target_80,
        'complete': {
            'count': len(comp),
            'pct': round((len(comp) / total) * 100.0, 1) if total else 0.0,
            'methods': comp_methods,
            'has_fcf_and_debt': sum(1 for x in comp if x['has_fcf_and_debt']),
        },
        'partial': {
            'count': len(part),
            'pct': round((len(part) / total) * 100.0, 1) if total else 0.0,
            'missing_1_2_fields': part_missing_1_2,
            'math_or_unit_only': part_math_unit,
            'other_partial': part_other,
        },
        'unverified': {
            'count': len(unv),
            'pct': round((len(unv) / total) * 100.0, 1) if total else 0.0,
            'statement_not_found': unv_stmt,
            'scanned': unv_scan,
            'ai_gate_failed': unv_gate,
            'other': unv_other,
        },
        'reconciliation': compute_pipeline_reconciliation(classified_items=items),
    }


def list_verification_reports(
    *,
    bucket: Optional[str] = None,
    search: Optional[str] = None,
    error_code: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    items = _load_deduplicated_classified_reports()
    if bucket in ('complete', 'partial', 'unverified'):
        items = [x for x in items if x['bucket'] == bucket]
    if search and search.strip():
        q = search.strip().lower()
        items = [x for x in items if q in x['symbol'].lower() or q in str(x['fiscal_year'])]
    if error_code and error_code.strip():
        ec = error_code.strip()
        items = [x for x in items if ec in x['error_codes']]

    total = len(items)
    sliced = items[offset : offset + limit]
    for x in sliced:
        x.pop('extraction_checks_json', None)
    return {'total': total, 'items': sliced}


def _record_gate_rejection(report_id: str, reason: str) -> None:
    db = get_db()
    row = db.execute(
        'SELECT extraction_checks_json FROM reports WHERE id = ?',
        (report_id,),
    ).fetchone()
    if row is None:
        return
    try:
        checks = json.loads(row['extraction_checks_json'] or '[]')
    except Exception:
        checks = []
    now_iso = _now_iso()
    checks = [c for c in checks if c.get('code') != 'tier3_gate_rejection']
    checks.append(
        {
            'code': 'tier3_gate_rejection',
            'severity': 'warning',
            'message': f'{reason}|tier3_attempted:{now_iso}',
        }
    )
    with transaction(db):
        db.execute(
            'UPDATE reports SET extraction_checks_json = ? WHERE id = ?',
            (json.dumps(checks), report_id),
        )


def retry_single_report_tier3(report_id: str) -> Dict[str, Any]:
    db = get_db()
    row = db.execute(
        """
        SELECT id, symbol, fiscal_year, period, level, pdf_path,
               period_end_date, fiscal_year_end_month, extraction_status,
               revenue, net_interest_income, ebit, net_profit, eps,
               total_assets, total_equity, total_liabilities, operating_cash_flow
        FROM reports WHERE id = ?
        """,
        (report_id,),
    ).fetchone()
    if row is None or not row['pdf_path']:
        err = 'Report or PDF path not found'
        return {
            'ok': False,
            'error': err,
            'outcome': 'failed',
            'summary': err,
            'before_status': None,
            'after_status': None,
            'fields_updated': 0,
            'error_reason': err,
        }
    before_status = str(row['extraction_status'] or 'needs_review')
    before_core = sum(
        1
        for k in (
            'revenue',
            'net_interest_income',
            'ebit',
            'net_profit',
            'eps',
            'total_assets',
            'total_equity',
            'total_liabilities',
            'operating_cash_flow',
        )
        if row[k] is not None
    )
    comp_map = {c.symbol: c for c in list_companies()}
    company = comp_map.get(row['symbol'])
    if company is None:
        err = f"Company {row['symbol']} not found"
        return {
            'ok': False,
            'error': err,
            'outcome': 'failed',
            'summary': err,
            'before_status': before_status,
            'after_status': before_status,
            'fields_updated': 0,
            'error_reason': err,
        }

    payload, meta = extract_with_tier3_ai(
        pdf_path=row['pdf_path'],
        symbol=row['symbol'],
        fiscal_year=int(row['fiscal_year']),
        period=str(row['period']),
    )
    if payload is None:
        err_msg = str(meta.get('error') or 'provider_failed')
        if err_msg not in ('no_eligible_api_keys', 'stopped_by_user'):
            _record_gate_rejection(row['id'], f'ai_gate_failed:{err_msg}')
        return {
            'ok': False,
            'error': err_msg,
            'outcome': 'failed',
            'summary': f'Not verified · {err_msg}',
            'before_status': before_status,
            'after_status': before_status,
            'fields_updated': 0,
            'error_reason': err_msg[:2000],
            'requires_vision': bool(meta.get('requires_vision', False)),
            'pool_availability': meta.get('pool_availability'),
        }

    ok, msg, saved_id = verify_and_persist_tier3(
        pdf_path=row['pdf_path'],
        company=company,
        fiscal_year=int(row['fiscal_year']),
        period=str(row['period']),
        payload=payload,
        meta=meta,
        existing_report_id=row['id'],
        period_end_date=row['period_end_date'],
        fiscal_year_end_month=row['fiscal_year_end_month'],
    )
    if not ok:
        _record_gate_rejection(row['id'], msg)
        return {
            'ok': False,
            'message': msg,
            'provider': meta.get('provider'),
            'report_id': saved_id,
            'outcome': 'failed',
            'summary': f'Not verified · {msg}',
            'before_status': before_status,
            'after_status': before_status,
            'fields_updated': 0,
            'error_reason': msg[:2000],
        }

    after_row = db.execute(
        """
        SELECT extraction_status,
               revenue, net_interest_income, ebit, net_profit, eps,
               total_assets, total_equity, total_liabilities, operating_cash_flow
        FROM reports WHERE id = ?
        """,
        (saved_id or row['id'],),
    ).fetchone()
    after_status = str(after_row['extraction_status'] or 'auto_verified') if after_row else 'auto_verified'
    after_core = (
        sum(
            1
            for k in (
                'revenue',
                'net_interest_income',
                'ebit',
                'net_profit',
                'eps',
                'total_assets',
                'total_equity',
                'total_liabilities',
                'operating_cash_flow',
            )
            if after_row[k] is not None
        )
        if after_row
        else before_core
    )
    fields_updated = max(0, after_core - before_core)
    status_transition = f'{before_status} → {after_status}' if before_status != after_status else after_status
    summary = (
        f'Verified · {status_transition} (+{fields_updated} core field(s))'
        if fields_updated > 0
        else (f'Verified · {status_transition}' if before_status != after_status else 'Checked · Already verified')
    )
    outcome = 'verified' if (before_status != after_status or fields_updated > 0 or after_status == 'auto_verified') else 'no_change'
    return {
        'ok': ok,
        'message': summary,
        'detail_message': msg,
        'provider': meta.get('provider'),
        'report_id': saved_id,
        'outcome': outcome,
        'summary': summary,
        'before_status': before_status,
        'after_status': after_status,
        'fields_updated': fields_updated,
        'error_reason': None,
    }


def select_priority_needs_review_candidates(
    limit: int = 100,
    retry_failed: bool = False,
    target: str = 'partial_first',
    symbol: Optional[str] = None,
) -> List[Dict[str, Any]]:
    items = _load_deduplicated_classified_reports()
    nr = [
        x for x in items
        if x['extraction_status'] == 'needs_review'
        and x['pdf_path']
        and (x.get('units_source') or '').lower() != 'manual'
    ]
    if not retry_failed:
        nr = [x for x in nr if 'tier3_attempted:' not in (x.get('extraction_checks_json') or '')]

    if target == 'symbol' and symbol:
        q = symbol.strip().upper()
        nr = [x for x in nr if x['symbol'].upper() == q]
    elif target == 'partial_first':
        nr.sort(
            key=lambda x: (
                0 if x['bucket'] == 'partial' else 1,
                -x['core_fields_count'],
                -int(x['fiscal_year']),
            )
        )
    elif target == 'unverified_only':
        nr = [x for x in nr if x['bucket'] == 'unverified']
        nr.sort(key=lambda x: (-int(x['fiscal_year']), -x['core_fields_count']))
    else:
        db = get_db()
        fresh_syms = {
            r[0]
            for r in db.execute(
                "SELECT DISTINCT symbol FROM reports WHERE extraction_status='auto_verified' AND period_end_date >= '2026-04-15'"
            ).fetchall()
        }
        p_rank = {'Q4': 5, 'Annual': 4, 'Q3': 3, 'Q2': 2, 'Q1': 1}
        nr.sort(
            key=lambda x: (
                1 if x['symbol'] in fresh_syms else 0,
                -int(x['fiscal_year']),
                -p_rank.get(str(x['period']), 0),
                -x['core_fields_count'],
            )
        )

    return nr[:limit]


def _wait_for_cooldown_if_recoverable() -> bool:
    cd = get_soonest_cooldown_info()
    if not cd or cd['wait_seconds'] > 120:
        return False
    wait_total = int(cd['wait_seconds'])
    label = cd['label']
    for rem in range(wait_total, 0, -1):
        while True:
            with _tier3_lock:
                if _tier3_status['stop_requested']:
                    _tier3_status['cooldown_message'] = None
                    return False
                is_paused = _tier3_status['paused']
                if not is_paused:
                    _tier3_status['state'] = 'waiting_cooldown'
                    _tier3_status['cooldown_message'] = f'Waiting {rem}s for {label} TPM reset...'
                    _tier3_status['updated_at'] = _now_iso()
                    break
            if _stop_event.wait(0.5):
                return False
        if _stop_event.wait(1.0):
            return False
    with _tier3_lock:
        if not _tier3_status['stop_requested'] and not _tier3_status['paused']:
            _tier3_status['state'] = 'running'
        _tier3_status['cooldown_message'] = None
        _tier3_status['updated_at'] = _now_iso()
    return True


def run_tier3_ai_backfill(
    limit: int = 50,
    retry_failed: bool = False,
    recompute: bool = True,
    target: str = 'partial_first',
    symbol: Optional[str] = None,
) -> Dict[str, Any]:
    _stop_event.clear()
    _pause_event.clear()
    now_iso = _now_iso()
    with _tier3_lock:
        _reset_telemetry_locked(now_iso)
        _tier3_status.update(
            {
                'state': 'running',
                'running': True,
                'paused': False,
                'stop_requested': False,
                'target': target,
                'processed': 0,
                'total': 0,
                'limit': limit,
                'upgraded': 0,
                'rejected': 0,
                'gate_rejected': 0,
                'errors': 0,
                'rejection_reasons': {},
                'last_error': None,
                'cooldown_message': None,
                'pause_reason': None,
                'recent_events': [],
                'updated_at': now_iso,
            }
        )

    try:
        keys = list_api_keys_masked()
        if not any(k['enabled'] and k['last_status'] not in ('invalid_key', 'quota_exhausted') for k in keys):
            err_msg = 'All API keys exhausted/disabled — batch paused cleanly'
            with _tier3_lock:
                _tier3_status['errors'] += 1
                _tier3_status['last_error'] = err_msg
            _push_event(
                {
                    'ts': _now_iso(),
                    'symbol': '-',
                    'period': '-',
                    'provider': 'none',
                    'key_label': '-',
                    'outcome': 'error',
                    'detail': err_msg,
                }
            )
            return {
                'status': 'skipped_no_api_keys',
                'state': 'idle',
                'processed': 0,
                'upgraded': 0,
                'rejected': 0,
                'errors': 1,
                'rejection_reasons': {},
                'message': err_msg,
            }

        candidates = select_priority_needs_review_candidates(
            limit=limit,
            retry_failed=retry_failed,
            target=target,
            symbol=symbol,
        )
        comp_map = {c.symbol: c for c in list_companies()}

        with _tier3_lock:
            _tier3_status['total'] = len(candidates)
            _tier3_status['limit'] = len(candidates)
            _tier3_status['updated_at'] = _now_iso()

        if not candidates:
            empty_msg = "0 eligible PDFs left in this queue — enable 'Retry Failed' or pick another queue."
            with _tier3_lock:
                _tier3_status['last_error'] = empty_msg
            _push_event(
                {
                    'ts': _now_iso(),
                    'symbol': '-',
                    'period': '-',
                    'provider': 'none',
                    'key_label': '-',
                    'outcome': 'info',
                    'detail': empty_msg,
                }
            )
            return get_tier3_backfill_status()
        if not select_ordered_keys(is_image_only=False):
            if not _wait_for_cooldown_if_recoverable():
                err_msg = 'All API keys exhausted/disabled — batch paused cleanly'
                with _tier3_lock:
                    _tier3_status['errors'] += 1
                    _tier3_status['last_error'] = err_msg
                    _tier3_status['updated_at'] = _now_iso()
                _push_event(
                    {
                        'ts': _now_iso(),
                        'symbol': '-',
                        'period': '-',
                        'provider': 'none',
                        'key_label': '-',
                        'outcome': 'paused',
                        'detail': err_msg,
                    }
                )
                return

        ai_cfg = get_ai_control_settings()
        req_conc = max(1, min(5, int(ai_cfg.get('concurrency') or 5)))
        active_ready_count = sum(1 for k in keys if k['enabled'] and k['last_status'] != 'invalid_key')
        effective_workers = min(5, max(1, min(req_conc, active_ready_count, len(candidates))))
        with _tier3_lock:
            _tier3_status['active_workers'] = effective_workers
        abort_event = threading.Event()
        register_job('tier3_backfill', _tier3_ctrl, threading.current_thread())
        consecutive_infra_failures = 0
        infra_fail_lock = threading.Lock()

        def _process_candidate(cand: Dict[str, Any]) -> None:
            nonlocal consecutive_infra_failures
            sym = cand['symbol']
            company = comp_map.get(sym)
            if company is None:
                with _tier3_lock:
                    _tier3_status['processed'] += 1
                    _completion_times.append(_active_elapsed_locked())
                    if len(_completion_times) > 20:
                        del _completion_times[:-20]
                    _tier3_status['updated_at'] = _now_iso()
                return

            while not abort_event.is_set() and not _tier3_ctrl.is_stopped():
                if not _tier3_ctrl.wait_if_paused(poll_sec=0.2):
                    return
                with _tier3_lock:
                    if _tier3_status['stop_requested']:
                        return
                    _tier3_status['current_symbol'] = f"{sym} {cand['fiscal_year']} {cand['period']}"
                try:
                    with AI_RECOVERY_SEM:
                        if _tier3_ctrl.is_stopped():
                            return
                        payload, meta = extract_with_tier3_ai(
                            pdf_path=cand['pdf_path'],
                            symbol=sym,
                            fiscal_year=int(cand['fiscal_year']),
                            period=str(cand['period']),
                            report_id=str(cand['id']),
                            stop_event=_stop_event,
                        )
                    if _tier3_ctrl.is_stopped() or meta.get('stopped'):
                        return
                    prov_str = meta.get('provider')
                    klabel = meta.get('key_label')
                    with _tier3_lock:
                        _tier3_status['active_provider'] = prov_str
                        _tier3_status['active_key_label'] = klabel
                    if payload is None:
                        err_msg = str(meta.get('error') or 'provider_failed')
                        if err_msg == 'no_eligible_api_keys':
                            with _cooldown_wait_lock:
                                if not select_ordered_keys(is_image_only=False):
                                    if _wait_for_cooldown_if_recoverable():
                                        continue
                                    stop_msg = 'All API keys exhausted/disabled — batch paused cleanly'
                                    with _tier3_lock:
                                        _tier3_status['last_error'] = stop_msg
                                    _push_event(
                                        {
                                            'ts': _now_iso(),
                                            'symbol': sym,
                                            'period': f"{cand['fiscal_year']} {cand['period']}",
                                            'provider': 'none',
                                            'key_label': '-',
                                            'outcome': 'paused',
                                            'detail': stop_msg,
                                        }
                                    )
                                    abort_event.set()
                                    return
                            continue
                        _record_gate_rejection(cand['id'], f'ai_gate_failed:{err_msg[:120]}')
                        if not meta.get('logged_in_key_pool'):
                            prov_parts = str(prov_str or '').split(':', 1)
                            log_system_error(
                                source='tier3_backfill',
                                stage='api_call',
                                ticker=sym,
                                report_id=str(cand['id']),
                                period_label=f"{cand['fiscal_year']} {cand['period']}",
                                provider=prov_parts[0] or None,
                                key_label=klabel,
                                model=prov_parts[1] if len(prov_parts) > 1 else None,
                                error_message=err_msg,
                            )
                        with _tier3_lock:
                            _tier3_status['errors'] += 1
                            _tier3_status['last_error'] = err_msg[:160]
                        if _is_infra_failure(err_msg):
                            should_auto_pause = False
                            with infra_fail_lock:
                                consecutive_infra_failures += 1
                                if consecutive_infra_failures >= AUTO_PAUSE_FAILURE_THRESHOLD:
                                    should_auto_pause = True
                                    consecutive_infra_failures = 0
                            if should_auto_pause:
                                pause_tier3_backfill(
                                    reason=f'auto_paused:{AUTO_PAUSE_FAILURE_THRESHOLD}_consecutive_failures({err_msg[:60]})'
                                )
                        _push_event(
                            {
                                'ts': _now_iso(),
                                'symbol': sym,
                                'period': f"{cand['fiscal_year']} {cand['period']}",
                                'provider': prov_str or 'none',
                                'key_label': klabel or '-',
                                'outcome': 'error',
                                'detail': err_msg[:100],
                            }
                        )
                    else:
                        with infra_fail_lock:
                            consecutive_infra_failures = 0
                        ok, msg, _ = verify_and_persist_tier3(
                            pdf_path=cand['pdf_path'],
                            company=company,
                            fiscal_year=int(cand['fiscal_year']),
                            period=str(cand['period']),
                            payload=payload,
                            meta=meta,
                            existing_report_id=cand['id'],
                            period_end_date=cand['period_end_date'],
                            fiscal_year_end_month=cand['fiscal_year_end_month'],
                        )
                        with _tier3_lock:
                            _tier3_status['last_provider'] = prov_str
                            if ok:
                                _tier3_status['upgraded'] += 1
                            else:
                                _tier3_status['rejected'] += 1
                                _tier3_status['gate_rejected'] += 1
                                reason_key = msg.split('(', 1)[0]
                                _tier3_status['rejection_reasons'][reason_key] = (
                                    _tier3_status['rejection_reasons'].get(reason_key, 0) + 1
                                )
                        if not ok:
                            _record_gate_rejection(cand['id'], msg)
                            prov_parts = str(prov_str or '').split(':', 1)
                            log_system_error(
                                source='tier3_backfill',
                                stage='gate_check',
                                severity='warning',
                                ticker=sym,
                                report_id=str(cand['id']),
                                period_label=f"{cand['fiscal_year']} {cand['period']}",
                                provider=prov_parts[0] or None,
                                key_label=klabel,
                                model=prov_parts[1] if len(prov_parts) > 1 else None,
                                error_message=msg,
                            )
                        else:
                            resolve_report_errors(str(cand['id']), 'tier3_backfill')
                        _push_event(
                            {
                                'ts': _now_iso(),
                                'symbol': sym,
                                'period': f"{cand['fiscal_year']} {cand['period']}",
                                'provider': prov_str or 'ai',
                                'key_label': klabel or '-',
                                'outcome': 'auto_verified' if ok else 'gate_rejected',
                                'detail': msg[:100],
                            }
                        )
                except Exception as exc:
                    with _tier3_lock:
                        _tier3_status['errors'] += 1
                        _tier3_status['last_error'] = str(exc)[:160]
                with _tier3_lock:
                    _tier3_status['processed'] += 1
                    _completion_times.append(_active_elapsed_locked())
                    if len(_completion_times) > 20:
                        del _completion_times[:-20]
                    _tier3_status['updated_at'] = _now_iso()
                return

        cand_idx = 0
        in_flight: set[Future[None]] = set()
        with ThreadPoolExecutor(max_workers=effective_workers) as executor:
            while cand_idx < len(candidates) or in_flight:
                while True:
                    with _tier3_lock:
                        stop_req = _tier3_status['stop_requested']
                        is_paused = _tier3_status['paused']
                    if stop_req or abort_event.is_set() or _stop_event.is_set() or not is_paused:
                        break
                    _stop_event.wait(0.25)

                with _tier3_lock:
                    stop_req = _tier3_status['stop_requested']
                    is_paused = _tier3_status['paused']

                while (
                    cand_idx < len(candidates)
                    and len(in_flight) < effective_workers
                    and not stop_req
                    and not is_paused
                    and not abort_event.is_set()
                ):
                    in_flight.add(executor.submit(_process_candidate, candidates[cand_idx]))
                    cand_idx += 1

                if not in_flight:
                    break
                done, in_flight = wait_futures(in_flight, timeout=0.5, return_when=FIRST_COMPLETED)
                for fut in done:
                    try:
                        fut.result()
                    except Exception as exc:
                        with _tier3_lock:
                            _tier3_status['errors'] += 1
                            _tier3_status['last_error'] = str(exc)[:160]
                if (stop_req or abort_event.is_set()) and not in_flight:
                    break

        if recompute and _tier3_status['upgraded'] > 0:
            recompute_all_scores()
    except Exception as exc:
        err_msg = f'Worker crashed: {str(exc)[:180]}'
        with _tier3_lock:
            _tier3_status['errors'] += 1
            _tier3_status['last_error'] = err_msg
        _push_event(
            {
                'ts': _now_iso(),
                'symbol': '-',
                'period': '-',
                'provider': 'worker',
                'key_label': '-',
                'outcome': 'error',
                'detail': err_msg,
            }
        )
    finally:
        global _ended_mono, _paused_accum_sec, _pause_started_mono
        with _tier3_lock:
            if _pause_started_mono is not None:
                _paused_accum_sec += max(0.0, time.monotonic() - _pause_started_mono)
                _pause_started_mono = None
            _ended_mono = time.monotonic()
            _tier3_status['running'] = False
            _tier3_status['paused'] = False
            _tier3_status['active_workers'] = 0
            _tier3_status['current_symbol'] = None
            _tier3_status['cooldown_message'] = None
            _tier3_status['state'] = (
                'stopped'
                if (_tier3_status['stop_requested'] or _stop_event.is_set())
                else ('paused' if 'exhausted' in str(_tier3_status.get('last_error') or '').lower() else 'completed')
            )
            _tier3_status['stop_requested'] = False
            _tier3_ctrl.reset(state='idle')
            _tier3_status['updated_at'] = _now_iso()
        unregister_job('tier3_backfill')

    return get_tier3_backfill_status()


def start_tier3_backfill_async(
    *,
    limit: int = 100,
    retry_failed: bool = False,
    target: str = 'partial_first',
    symbol: Optional[str] = None,
    recompute: bool = True,
) -> bool:
    now_iso = _now_iso()
    with _tier3_lock:
        if _tier3_status['running']:
            return False
        _reset_telemetry_locked(now_iso)
        _tier3_status.update(
            {
                'state': 'running',
                'running': True,
                'paused': False,
                'stop_requested': False,
                'target': target,
                'processed': 0,
                'total': 0,
                'limit': limit,
                'upgraded': 0,
                'rejected': 0,
                'gate_rejected': 0,
                'errors': 0,
                'rejection_reasons': {},
                'last_error': None,
                'cooldown_message': None,
                'pause_reason': None,
                'recent_events': [],
                'updated_at': _now_iso(),
            }
        )
    t = threading.Thread(
        target=run_tier3_ai_backfill,
        kwargs={
            'limit': limit,
            'retry_failed': retry_failed,
            'recompute': recompute,
            'target': target,
            'symbol': symbol,
        },
        daemon=True,
    )
    t.start()
    return True


_unlinked_lock = threading.Lock()
_unlinked_started_mono: Optional[float] = None
_unlinked_status: Dict[str, Any] = {
    'running': False,
    'total': 0,
    'processed': 0,
    'auto_verified': 0,
    'needs_review': 0,
    'errors': 0,
    'current_file': None,
    'current_symbol': None,
    'last_error': None,
    'started_at': None,
    'finished_at': None,
    'elapsed_sec': 0.0,
    'logs': [],
    'job_id': None,
}


def _append_unlinked_log(msg: str) -> None:
    stamp = now_sl_hms()
    with _unlinked_lock:
        logs: List[str] = _unlinked_status.setdefault('logs', [])
        logs.append(f'[{stamp}] {str(msg)[:240]}')
        if len(logs) > 80:
            del logs[:-80]


def get_extract_unlinked_status() -> Dict[str, Any]:
    with _unlinked_lock:
        out = dict(_unlinked_status)
        out['logs'] = list(_unlinked_status.get('logs') or [])
        if out.get('running') and _unlinked_started_mono is not None:
            out['elapsed_sec'] = round(max(0.0, time.monotonic() - _unlinked_started_mono), 1)
    out['state'] = _unlinked_ctrl.state
    out['pause_reason'] = _unlinked_ctrl.pause_reason
    return out


def pause_extract_unlinked(reason: str = 'manual') -> Dict[str, Any]:
    _unlinked_ctrl.request_pause(reason=reason)
    _append_unlinked_log(f'Pause requested ({reason})')
    return get_extract_unlinked_status()


def resume_extract_unlinked() -> Dict[str, Any]:
    _unlinked_ctrl.request_resume()
    _append_unlinked_log('Resume requested')
    return get_extract_unlinked_status()


def stop_extract_unlinked() -> Dict[str, Any]:
    _unlinked_ctrl.request_stop()
    _append_unlinked_log('Stop requested (finishing active item)')
    return get_extract_unlinked_status()


def _run_extract_unlinked_worker(job_id: Optional[str] = None, limit: int = 1000) -> None:
    global _unlinked_started_mono
    from ..extraction.pipeline import extract_and_save_pdf
    from ..db.prices import get_prices_by_symbol

    _unlinked_ctrl.reset(state='running')
    register_job('extract_unlinked', _unlinked_ctrl, threading.current_thread())
    _append_unlinked_log('Scanning unlinked PDFs for rule-only extraction')
    try:
        db = get_db()
        comp_map = {c.symbol: c for c in list_companies()}
        rep_rows = db.execute(
            "SELECT symbol, fiscal_year, period, period_end_date, pdf_path, extraction_status, units_source FROM reports"
        ).fetchall()
        all_rep_keys = {
            (str(r['symbol']).strip().upper(), int(r['fiscal_year']), str(r['period']))
            for r in rep_rows
            if r['symbol'] and r['fiscal_year'] is not None and r['period']
        }
        sibling_rep_keys = {
            (base, int(r['fiscal_year']), str(r['period']))
            for r in rep_rows
            if r['symbol'] and r['fiscal_year'] is not None and r['period']
            and (base := _sibling_base(str(r['symbol']))) is not None
        }
        verified_period_ends = {
            (str(r['symbol']).strip().upper(), str(r['period_end_date'])[:10])
            for r in rep_rows
            if r['symbol'] and r['period_end_date']
            and (r['extraction_status'] == 'auto_verified' or (r['units_source'] or '').lower() == 'manual')
        }
        linked_paths = {
            normalize_pdf_path(r['pdf_path'])
            for r in rep_rows
            if r['pdf_path'] and str(r['pdf_path']).strip()
        }
        linked_paths.discard('')

        candidates: List[Dict[str, Any]] = []
        skipped_dups = 0
        if job_id:
            rows = db.execute(
                """
                SELECT id AS item_id, symbol, fiscal_year, fiscal_period, report_type, target_path AS local_path
                FROM download_items
                WHERE job_id = ? AND status IN ('done', 'skipped')
                  AND (extraction_status IS NULL OR TRIM(extraction_status) = '')
                  AND target_path IS NOT NULL AND TRIM(target_path) != ''
                """,
                (job_id,),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT NULL AS item_id, symbol, fiscal_year, fiscal_period, report_type, local_path
                FROM downloaded_files
                WHERE local_path IS NOT NULL AND TRIM(local_path) != ''
                ORDER BY fiscal_year DESC
                """
            ).fetchall()

        seen_paths: set[str] = set()
        for r in rows:
            lp = str(r['local_path'])
            if not Path(lp).exists():
                continue
            np = normalize_pdf_path(lp)
            if not np or np in seen_paths or (not job_id and np in linked_paths):
                continue
            seen_paths.add(np)
            sym = str(r['symbol']).strip().upper()
            fy = int(r['fiscal_year']) if r['fiscal_year'] is not None else None
            per = 'Annual' if str(r['report_type']) == 'Annual' else (str(r['fiscal_period']) if r['fiscal_period'] else None)
            if _is_covered_by_existing_report(
                sym=sym,
                fy=fy,
                per=per,
                local_path=lp,
                rep_all_keys=all_rep_keys,
                rep_verified_period_ends=verified_period_ends,
                rep_sibling_keys=sibling_rep_keys,
            ):
                skipped_dups += 1
                continue
            candidates.append(
                {
                    'item_id': r['item_id'],
                    'symbol': sym,
                    'fiscal_year': fy,
                    'period': per,
                    'local_path': lp,
                    'norm_path': np,
                }
            )
            if len(candidates) >= limit:
                break

        with _unlinked_lock:
            _unlinked_status['total'] = len(candidates)
        if skipped_dups > 0:
            _append_unlinked_log(
                f'Queued {len(candidates)} actionable unlinked PDF(s) ({skipped_dups} duplicate/already-covered skipped)'
            )
        else:
            _append_unlinked_log(f'Queued {len(candidates)} unlinked PDF(s)')

        for idx, cand in enumerate(candidates, start=1):
            if _unlinked_ctrl.is_stopped() or not _unlinked_ctrl.wait_if_paused(poll_sec=0.2):
                _unlinked_ctrl.mark_stopped()
                break
            sym = cand['symbol']
            lp = cand['local_path']
            label = f"{sym} {cand['fiscal_year'] or ''} {cand['period'] or ''}".strip()
            with _unlinked_lock:
                _unlinked_status['current_file'] = label
                _unlinked_status['current_symbol'] = sym
            comp = comp_map.get(sym)
            if comp is None:
                with _unlinked_lock:
                    _unlinked_status['processed'] += 1
                    _unlinked_status['errors'] += 1
                _append_unlinked_log(f'SKIP missing company record: {label}')
                continue
            try:
                prices = get_prices_by_symbol(sym, 120)
                with PDF_EXTRACT_SEM:
                    if _unlinked_ctrl.is_stopped():
                        _unlinked_ctrl.mark_stopped()
                        break
                    ext_res, _ = extract_and_save_pdf(
                        lp,
                        company=comp,
                        prices=prices,
                        fiscal_year_hint=cand['fiscal_year'],
                        period_hint=cand['period'],
                        recompute=False,
                        gemini_fallback=False,
                    )
                ext_st = ext_res.extraction_status
                # Update matching download_items rows inside a short explicit transaction
                if cand['item_id']:
                    with transaction(db):
                        db.execute(
                            'UPDATE download_items SET extraction_status = ? WHERE id = ?',
                            (ext_st, cand['item_id']),
                        )
                with _unlinked_lock:
                    if ext_st == 'auto_verified':
                        _unlinked_status['auto_verified'] += 1
                    else:
                        _unlinked_status['needs_review'] += 1
                _append_unlinked_log(f'{label} -> {ext_st}')
            except Exception as exc:
                with _unlinked_lock:
                    _unlinked_status['errors'] += 1
                    _unlinked_status['last_error'] = str(exc)[:200]
                _append_unlinked_log(f'ERROR {label}: {str(exc)[:140]}')
            with _unlinked_lock:
                _unlinked_status['processed'] += 1
            if idx % 15 == 0:
                gc.collect()

        if _unlinked_ctrl.is_stopped():
            _unlinked_ctrl.mark_stopped()
            _append_unlinked_log('Stopped cleanly between items')
        else:
            _unlinked_ctrl.mark_completed()
            _append_unlinked_log('Completed unlinked extraction batch')
    except Exception as exc:
        _unlinked_ctrl.mark_failed(str(exc)[:200])
        with _unlinked_lock:
            _unlinked_status['last_error'] = str(exc)[:200]
        _append_unlinked_log(f'FAILED: {str(exc)[:160]}')
    finally:
        unregister_job('extract_unlinked')
        with _unlinked_lock:
            if _unlinked_started_mono is not None:
                _unlinked_status['elapsed_sec'] = round(max(0.0, time.monotonic() - _unlinked_started_mono), 1)
                _unlinked_started_mono = None
            _unlinked_status['running'] = False
            _unlinked_status['current_file'] = None
            _unlinked_status['current_symbol'] = None
            _unlinked_status['finished_at'] = _now_iso()


def start_extract_unlinked_async(job_id: Optional[str] = None, limit: int = 1000) -> bool:
    global _unlinked_started_mono
    with _unlinked_lock:
        if _unlinked_status['running']:
            return False
        _unlinked_started_mono = time.monotonic()
        _unlinked_status.update(
            {
                'running': True,
                'total': 0,
                'processed': 0,
                'auto_verified': 0,
                'needs_review': 0,
                'errors': 0,
                'current_file': None,
                'current_symbol': None,
                'last_error': None,
                'started_at': _now_iso(),
                'finished_at': None,
                'elapsed_sec': 0.0,
                'logs': [],
                'job_id': job_id,
            }
        )
    t = threading.Thread(
        target=_run_extract_unlinked_worker,
        kwargs={'job_id': job_id, 'limit': limit},
        name='extract-unlinked',
        daemon=True,
    )
    t.start()
    return True
