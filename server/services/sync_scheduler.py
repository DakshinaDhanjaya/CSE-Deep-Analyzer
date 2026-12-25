"""Unified Data & Sync Hub scheduler service.

Persists per-task auto-refresh configuration and last-run state inside the
existing SQLite ``settings`` table (no schema migration required), enforces
single-flight locks, respects ``offline_mode``, and guarantees verified-only
pushes for Quick Sync.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..db.connection import get_db, get_read_db, transaction
from ..db.settings import get_settings

logger = logging.getLogger(__name__)

CONFIG_KEY = 'data_sync_hub_config'
STATE_KEY = 'data_sync_hub_state'

TASK_IDS: Tuple[str, ...] = ('tv_ratios', 'macro_values', 'qual_scan_top25', 'quick_sync')

INTERVAL_BOUNDS_HOURS: Dict[str, Tuple[int, int]] = {
    'tv_ratios': (6, 720),
    'macro_values': (24, 720),
    'qual_scan_top25': (168, 720),  # Capped at >= 7d to protect AI quotas
    'quick_sync': (1, 720),
}

DEFAULT_HUB_CONFIG: Dict[str, Any] = {
    'tv_ratios': {'enabled': False, 'interval_hours': 24},
    'macro_values': {'enabled': False, 'interval_hours': 168},
    'qual_scan_top25': {'enabled': False, 'interval_hours': 168},
    'quick_sync': {'enabled': False, 'interval_hours': 6, 'trigger_after_recompute': False},
    'qual_muted': False,
}

_lock = threading.Lock()
_running_tasks: Dict[str, str] = {}
_cancel_flags: Dict[str, bool] = {}
_stop_event = threading.Event()
_scheduler_thread: Optional[threading.Thread] = None
_custom_runners: Dict[str, Callable[[], Dict[str, Any]]] = {}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat().replace('+00:00', 'Z')


def _parse_iso(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _read_json_setting(key: str, default: Dict[str, Any]) -> Dict[str, Any]:
    for attempt in range(2):
        try:
            db = get_read_db() if attempt == 0 else get_db()
            row = db.execute('SELECT value_json FROM settings WHERE key = ?', (key,)).fetchone()
            if not row or not row['value_json']:
                return copy.deepcopy(default)
            parsed = json.loads(row['value_json'])
            return parsed if isinstance(parsed, dict) else copy.deepcopy(default)
        except (sqlite3.InterfaceError, sqlite3.ProgrammingError) as exc:
            if attempt == 0:
                continue
            logger.debug('Sync hub read %s skipped on closed/stale DB: %s', key, exc)
            return copy.deepcopy(default)
        except sqlite3.OperationalError as exc:
            if attempt == 0:
                continue
            logger.debug('Sync hub read %s operational error: %s', key, exc)
            return copy.deepcopy(default)
        except Exception:
            return copy.deepcopy(default)
    return copy.deepcopy(default)


def _write_json_setting(key: str, value: Dict[str, Any]) -> None:
    payload = json.dumps(value)
    for attempt in range(2):
        try:
            db = get_db()
            with transaction(db):
                db.execute(
                    """
                    INSERT INTO settings (key, value_json)
                    VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
                    """,
                    (key, payload),
                )
            return
        except (sqlite3.InterfaceError, sqlite3.ProgrammingError) as exc:
            if attempt == 0:
                continue
            logger.warning('Sync hub write %s skipped on closed/stale DB: %s', key, exc)
            return


def _clamp_interval(task_id: str, val: Any, fallback: int) -> int:
    lo, hi = INTERVAL_BOUNDS_HOURS[task_id]
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, n))


def get_hub_config() -> Dict[str, Any]:
    raw = _read_json_setting(CONFIG_KEY, DEFAULT_HUB_CONFIG)
    cfg = copy.deepcopy(DEFAULT_HUB_CONFIG)
    for tid in TASK_IDS:
        src = raw.get(tid) if isinstance(raw.get(tid), dict) else {}
        cfg[tid]['enabled'] = bool(src.get('enabled', DEFAULT_HUB_CONFIG[tid]['enabled']))
        cfg[tid]['interval_hours'] = _clamp_interval(
            tid, src.get('interval_hours'), DEFAULT_HUB_CONFIG[tid]['interval_hours']
        )
    cfg['quick_sync']['trigger_after_recompute'] = bool(
        (raw.get('quick_sync') or {}).get('trigger_after_recompute', False)
        if isinstance(raw.get('quick_sync'), dict)
        else False
    )
    cfg['qual_muted'] = bool(raw.get('qual_muted', False))
    return cfg


def update_hub_config(patch: Dict[str, Any]) -> Dict[str, Any]:
    cfg = get_hub_config()
    for tid in TASK_IDS:
        if isinstance(patch.get(tid), dict):
            p = patch[tid]
            if 'enabled' in p:
                cfg[tid]['enabled'] = bool(p['enabled'])
            if 'interval_hours' in p:
                cfg[tid]['interval_hours'] = _clamp_interval(
                    tid, p['interval_hours'], cfg[tid]['interval_hours']
                )
    if isinstance(patch.get('quick_sync'), dict) and 'trigger_after_recompute' in patch['quick_sync']:
        cfg['quick_sync']['trigger_after_recompute'] = bool(patch['quick_sync']['trigger_after_recompute'])
    if 'qual_muted' in patch:
        cfg['qual_muted'] = bool(patch['qual_muted'])
    _write_json_setting(CONFIG_KEY, cfg)
    return cfg


def _get_hub_state() -> Dict[str, Any]:
    raw = _read_json_setting(STATE_KEY, {})
    state: Dict[str, Any] = {}
    for tid in TASK_IDS:
        entry = raw.get(tid) if isinstance(raw.get(tid), dict) else {}
        state[tid] = {
            'last_run_at': entry.get('last_run_at'),
            'last_status': entry.get('last_status', 'idle'),
            'last_message': entry.get('last_message', ''),
            'last_duration_ms': entry.get('last_duration_ms'),
        }
    return state


def _record_task_state(
    task_id: str,
    status: str,
    message: str = '',
    duration_ms: Optional[int] = None,
    last_run_at: Optional[str] = None,
) -> None:
    with _lock:
        state = _get_hub_state()
        entry = state.setdefault(task_id, {})
        entry['last_run_at'] = last_run_at or _utc_iso()
        entry['last_status'] = status
        entry['last_message'] = str(message)[:240]
        entry['last_duration_ms'] = duration_ms
        _write_json_setting(STATE_KEY, state)


def _compute_next_run(cfg_entry: Dict[str, Any], state_entry: Dict[str, Any]) -> Optional[str]:
    if not cfg_entry.get('enabled'):
        return None
    hrs = int(cfg_entry.get('interval_hours') or 24)
    last_dt = _parse_iso(state_entry.get('last_run_at'))
    if last_dt is None:
        return _utc_iso(_utc_now())
    return _utc_iso(last_dt + timedelta(hours=hrs))


def set_custom_runner_for_tests(task_id: str, fn: Optional[Callable[[], Dict[str, Any]]]) -> None:
    if fn is None:
        _custom_runners.pop(task_id, None)
    else:
        _custom_runners[task_id] = fn


def _default_run_task(task_id: str) -> Dict[str, Any]:
    if task_id == 'tv_ratios':
        from scripts.merge_cse_tradingview import fetch_tradingview_srilanka, standardize_symbol
        import pandas as pd
        from ..db.companies import list_companies
        from ..db.pipelines import list_merged_fundamentals, upsert_merged_fundamentals

        tv_df = fetch_tradingview_srilanka()
        if tv_df is None or tv_df.empty:
            return {'status': 'ok', 'message': 'No TradingView rows returned'}
        fetched_at = _utc_iso()
        companies_by_std = {standardize_symbol(c.symbol): c for c in list_companies()}
        existing_by_std = {r['std_symbol']: r for r in list_merged_fundamentals(limit=1000)}

        def _num(val: Any) -> Optional[float]:
            if val is None or pd.isna(val):
                return None
            return float(val)

        rows: List[Dict[str, Any]] = []
        for rec in tv_df.where(pd.notnull(tv_df), None).to_dict(orient='records'):
            std = str(rec.get('std_symbol') or '').strip().upper()
            if not std:
                continue
            comp = companies_by_std.get(std)
            prev = existing_by_std.get(std, {})
            cse_symbol = comp.symbol if comp else str(prev.get('cse_symbol') or f'{std}000')
            rows.append(
                {
                    'std_symbol': std,
                    'cse_symbol': cse_symbol,
                    'cse_name': comp.name if comp else prev.get('cse_name'),
                    'sector': comp.sector if comp else prev.get('sector'),
                    'cse_close': prev.get('cse_close'),
                    'market_cap': comp.market_cap if (comp and comp.market_cap is not None) else prev.get('market_cap'),
                    'beta': prev.get('beta'),
                    'week_52_high': prev.get('week_52_high'),
                    'week_52_low': prev.get('week_52_low'),
                    'quantity_issued': comp.quantity_issued if (comp and comp.quantity_issued is not None) else prev.get('quantity_issued'),
                    'tv_ticker': rec.get('tv_ticker'),
                    'tv_name': rec.get('name'),
                    'tv_close': _num(rec.get('close')),
                    'price_earnings_ttm': _num(rec.get('price_earnings_ttm')),
                    'price_book_fq': _num(rec.get('price_book_fq')),
                    'return_on_equity': _num(rec.get('return_on_equity')),
                    'return_on_assets': _num(rec.get('return_on_assets')),
                    'earnings_per_share_basic_ttm': _num(rec.get('earnings_per_share_basic_ttm')),
                    'debt_to_equity': _num(rec.get('debt_to_equity')),
                    'dividends_yield': _num(rec.get('dividends_yield')),
                    'fetched_at': fetched_at,
                }
            )
        saved = upsert_merged_fundamentals(rows)
        return {'status': 'ok', 'message': f'Updated {saved} TradingView fundamentals'}

    if task_id == 'macro_values':
        from .macro_regime import refresh_macro_regime_with_ai

        res = refresh_macro_regime_with_ai(force=True)
        msg = res.get('message') or ('Macro refreshed' if res.get('refreshed') else 'Kept existing macro snapshot')
        return {'status': 'ok', 'message': str(msg)[:200]}

    if task_id == 'qual_scan_top25':
        from ..routes.qualitative import _run_qual_top_worker, _qual_lock, _qual_status, _qual_stop_event, _now_iso

        if get_hub_config().get('qual_muted'):
            return {'status': 'skipped_muted', 'message': 'Qualitative scans are muted'}
        from ..extraction.key_pool import list_api_keys_masked
        keys = list_api_keys_masked()
        if not any(k['enabled'] and k['last_status'] != 'invalid_key' for k in keys):
            return {'status': 'skipped_no_keys', 'message': 'No active AI API keys configured'}
        with _qual_lock:
            if _qual_status['running']:
                return {'status': 'skipped_already_running', 'message': 'Qualitative batch already running'}
            _qual_stop_event.clear()
            _qual_status.update(
                {
                    'state': 'running',
                    'running': True,
                    'processed': 0,
                    'total': 0,
                    'completed': 0,
                    'errors': 0,
                    'current_ticker': None,
                    'last_error': None,
                    'updated_at': _now_iso(),
                }
            )
        _run_qual_top_worker(25, False)
        return {'status': 'ok', 'message': 'Qualitative Top 25 scan finished'}

    if task_id == 'quick_sync':
        from .cloud_sync import get_sync_status, push_sync

        st = get_sync_status()
        if not st.get('configured'):
            return {'status': 'skipped_unconfigured', 'message': 'Supabase credentials not configured'}
        pending_tables = [
            tbl
            for tbl, counts in (st.get('per_table') or {}).items()
            if (counts.get('pending', 0) > 0 or counts.get('failed', 0) > 0)
        ]
        if not pending_tables:
            return {'status': 'ok', 'message': 'No pending verified rows to sync'}
        res = push_sync(
            scope='all_pending',
            tickers=[],
            tables=pending_tables,
            verified_only=True,  # ALWAYS verified-only
            conflict_mode='upsert',
        )
        return {
            'status': 'ok' if int(res.get('failed') or 0) == 0 else 'partial',
            'message': f"Synced {res.get('synced', 0)}, skipped {res.get('skipped', 0)}, failed {res.get('failed', 0)}",
        }

    raise ValueError(f'Unknown task id: {task_id}')


def run_task(task_id: str, *, background: bool = False) -> Tuple[int, Dict[str, Any]]:
    """Run a hub task with single-flight locking and offline_mode safety."""
    if task_id not in TASK_IDS:
        return 400, {'error': f'Unknown task: {task_id}'}

    cfg = get_hub_config()
    if task_id == 'qual_scan_top25' and cfg.get('qual_muted'):
        _record_task_state(task_id, 'skipped_muted', 'Qualitative scans are muted')
        return 200, {'started': False, 'status': 'skipped_muted', 'message': 'Qualitative scans are muted'}

    try:
        offline = bool(get_settings().offline_mode)
    except Exception:
        offline = False
    if offline:
        _record_task_state(task_id, 'skipped_offline', 'Skipped because offline_mode is enabled')
        return 200, {
            'started': False,
            'status': 'skipped_offline',
            'message': 'Skipped because offline_mode is enabled',
        }

    with _lock:
        if task_id in _running_tasks:
            return 409, {
                'started': False,
                'status': 'already_running',
                'error': f'{task_id} is already running',
            }
        _running_tasks[task_id] = _utc_iso()
        _cancel_flags[task_id] = False

    def _exec() -> Dict[str, Any]:
        started = time.monotonic()
        try:
            runner = _custom_runners.get(task_id)
            out = runner() if runner is not None else _default_run_task(task_id)
            dur = int((time.monotonic() - started) * 1000)
            st = str(out.get('status') or 'ok')
            msg = str(out.get('message') or 'Completed')
            _record_task_state(task_id, st, msg, duration_ms=dur)
            return {'started': True, 'status': st, 'message': msg, 'duration_ms': dur}
        except Exception as exc:
            dur = int((time.monotonic() - started) * 1000)
            logger.warning('Sync hub task %s failed: %s', task_id, exc)
            _record_task_state(task_id, 'error', str(exc)[:200], duration_ms=dur)
            return {'started': True, 'status': 'error', 'message': str(exc)[:200], 'duration_ms': dur}
        finally:
            with _lock:
                _running_tasks.pop(task_id, None)
                _cancel_flags.pop(task_id, None)

    if background:
        t = threading.Thread(target=_exec, daemon=True, name=f'sync-hub-{task_id}')
        t.start()
        return 202, {'started': True, 'status': 'running', 'task_id': task_id}

    return 200, _exec()


def stop_task(task_id: str) -> Dict[str, Any]:
    if task_id not in TASK_IDS:
        return {'ok': False, 'error': f'Unknown task: {task_id}'}
    with _lock:
        _cancel_flags[task_id] = True
    if task_id == 'qual_scan_top25':
        from ..routes.qualitative import stop_qualitative_batch

        q_st = stop_qualitative_batch()
        _record_task_state(task_id, 'stopped', 'Stop requested by user')
        return {'ok': True, 'task_id': task_id, 'status': q_st}
    _record_task_state(task_id, 'stopped', 'Stop requested by user')
    return {'ok': True, 'task_id': task_id, 'status': 'stopping'}


def notify_data_updated(source: str) -> None:
    """Trigger verified-only Quick Sync after recompute/scan when opted in."""
    if os.environ.get('PYTEST_CURRENT_TEST') or os.environ.get('CSE_DISABLE_SCHEDULER') == '1':
        return
    try:
        cfg = get_hub_config()
        qs = cfg.get('quick_sync') or {}
        if not qs.get('enabled') or not qs.get('trigger_after_recompute'):
            return
        if get_settings().offline_mode:
            _record_task_state('quick_sync', 'skipped_offline', f'Auto-sync after {source} skipped (offline_mode)')
            return
        run_task('quick_sync', background=True)
    except Exception as exc:
        logger.debug('Post-update auto quick sync skipped (%s): %s', source, exc)


def get_hub_status() -> Dict[str, Any]:
    cfg = get_hub_config()
    state = _get_hub_state()
    try:
        offline_mode = bool(get_settings().offline_mode)
    except Exception:
        offline_mode = False

    with _lock:
        running_snapshot = dict(_running_tasks)

    try:
        from ..routes.qualitative import get_qualitative_batch_status
        qual_batch = get_qualitative_batch_status()
    except Exception:
        qual_batch = None

    tasks: Dict[str, Any] = {}
    for tid in TASK_IDS:
        c = cfg[tid]
        s = state[tid]
        is_running = tid in running_snapshot or (tid == 'qual_scan_top25' and bool(qual_batch and qual_batch.get('running')))
        tasks[tid] = {
            'id': tid,
            'enabled': bool(c['enabled']),
            'interval_hours': int(c['interval_hours']),
            'trigger_after_recompute': bool(c.get('trigger_after_recompute', False)) if tid == 'quick_sync' else None,
            'verified_only': True if tid == 'quick_sync' else None,
            'muted': bool(cfg.get('qual_muted', False)) if tid == 'qual_scan_top25' else False,
            'running': is_running,
            'last_run_at': s.get('last_run_at'),
            'last_status': 'running' if is_running else s.get('last_status', 'idle'),
            'last_message': s.get('last_message', ''),
            'last_duration_ms': s.get('last_duration_ms'),
            'next_run_at': _compute_next_run(c, s),
            'progress': qual_batch if tid == 'qual_scan_top25' else None,
        }

    return {
        'offline_mode': offline_mode,
        'qual_muted': bool(cfg.get('qual_muted', False)),
        'scheduler_active': bool(_scheduler_thread and _scheduler_thread.is_alive()),
        'tasks': tasks,
        'config': cfg,
    }


def _tick_once() -> None:
    cfg = get_hub_config()
    try:
        if get_settings().offline_mode:
            return
    except Exception:
        return
    state = _get_hub_state()
    now = _utc_now()
    for tid in TASK_IDS:
        c = cfg[tid]
        if not c.get('enabled'):
            continue
        if tid == 'qual_scan_top25' and cfg.get('qual_muted'):
            continue
        with _lock:
            if tid in _running_tasks:
                continue
        last_dt = _parse_iso(state[tid].get('last_run_at'))
        interval = timedelta(hours=int(c.get('interval_hours') or 24))
        if last_dt is None or (now - last_dt) >= interval:
            run_task(tid, background=True)


def _scheduler_loop() -> None:
    while not _stop_event.wait(60.0):
        try:
            _tick_once()
        except Exception as exc:
            logger.debug('Sync hub scheduler tick error: %s', exc)


def start_scheduler() -> None:
    global _scheduler_thread
    if os.environ.get('PYTEST_CURRENT_TEST') or os.environ.get('CSE_DISABLE_SCHEDULER') == '1':
        return
    with _lock:
        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            return
        _stop_event.clear()
        _scheduler_thread = threading.Thread(
            target=_scheduler_loop,
            daemon=True,
            name='cse-data-sync-hub-scheduler',
        )
        _scheduler_thread.start()


def stop_scheduler(timeout_sec: float = 2.0) -> None:
    global _scheduler_thread
    _stop_event.set()
    t = _scheduler_thread
    if t is not None and t.is_alive():
        t.join(timeout=timeout_sec)
    _scheduler_thread = None
