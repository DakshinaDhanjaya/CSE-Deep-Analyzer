import json
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
import requests
from ..db.connection import get_db, transaction
from ..services.error_logger import log_system_error

class DuplicateApiKeyError(ValueError):
    pass


PROVIDER_DISPLAY_NAMES: Dict[str, str] = {
    'gemini': 'Gemini',
    'openrouter': 'OpenRouter',
    'groq': 'Groq',
    'cerebras': 'Cerebras',
    'mistral': 'Mistral',
    'sambanova': 'SambaNova',
}

FREE_MODELS_BY_PROVIDER: Dict[str, List[str]] = {
    'gemini': ['gemini-3.1-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemma-3-27b-it'],
    'openrouter': [
        'openrouter/free',
        'google/gemma-4-31b-it:free',
        'google/gemma-4-26b-a4b-it:free',
        'nvidia/nemotron-3-ultra-550b-a55b:free',
        'z-ai/glm-5.3:free',
    ],
    'groq': ['openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3.8-27b'],
    'cerebras': ['llama-3.3-70b', 'llama3.1-8b'],
    'mistral': ['mistral-small-latest', 'open-mistral-nemo'],
    'sambanova': ['Meta-Llama-3.3-70B-Instruct', 'Meta-Llama-3.1-8B-Instruct'],
}

MODEL_RPD_DEFAULTS: Dict[str, int] = {
    'gemini-3.1-flash-lite': 1000,
    'gemini-2.5-flash-lite': 1000,
    'gemini-2.5-flash': 250,
    'gemini-2.0-flash': 1500,
    'gemma-3-27b-it': 14400,
    'gemini-2.5-pro': 100,
    'openrouter/free': 50,
    'llama-3.3-70b-versatile': 1000,
    'llama-3.1-8b-instant': 1000,
    'qwen/qwen3-32b': 1000,
    'openai/gpt-oss-120b': 1000,
    'openai/gpt-oss-20b': 1000,
    'llama-3.3-70b': 14400,
    'llama3.1-8b': 14400,
    'mistral-small-latest': 1000,
    'open-mistral-nemo': 1000,
    'Meta-Llama-3.3-70B-Instruct': 1000,
    'Meta-Llama-3.1-8B-Instruct': 1000,
}

RPD_TIER_BOUNDS = (50, 100, 250, 500, 1000, 1500, 5000, 14400)

PROVIDER_DEFAULTS: Dict[str, Dict[str, Any]] = {
    'gemini': {'model': 'gemini-3.1-flash-lite', 'daily_request_limit': 1000, 'rpm_limit': 10},
    'groq': {'model': 'openai/gpt-oss-120b', 'daily_request_limit': 1000, 'rpm_limit': 30},
    'openrouter': {'model': 'openrouter/free', 'daily_request_limit': 50, 'rpm_limit': 20},
    'cerebras': {'model': 'llama-3.3-70b', 'daily_request_limit': 14400, 'rpm_limit': 30},
    'mistral': {'model': 'mistral-small-latest', 'daily_request_limit': 1000, 'rpm_limit': 15},
    'sambanova': {'model': 'Meta-Llama-3.3-70B-Instruct', 'daily_request_limit': 1000, 'rpm_limit': 20},
}


def detect_provider_from_key(api_key: str) -> Optional[str]:
    clean = (api_key or '').strip()
    if clean.startswith(('AIza', 'AQ.')):
        return 'gemini'
    if clean.startswith('sk-or-'):
        return 'openrouter'
    if clean.startswith('gsk_'):
        return 'groq'
    if clean.startswith('csk-'):
        return 'cerebras'
    return None


def get_default_rpd_for_model(provider: str, model: str) -> int:
    clean = (model or '').strip()
    if clean in MODEL_RPD_DEFAULTS:
        return MODEL_RPD_DEFAULTS[clean]
    if provider == 'openrouter' and ':free' in clean:
        return 50
    return int(PROVIDER_DEFAULTS.get(provider, {}).get('daily_request_limit', 1000))


def _next_sequential_label(db: Any, provider: str) -> str:
    display = PROVIDER_DISPLAY_NAMES.get(provider, provider.title())
    rows = db.execute('SELECT label FROM api_key_pool WHERE provider = ?', (provider,)).fetchall()
    max_idx = 0
    pat = re.compile(r'#(\d+)\s*$')
    for r in rows:
        m = pat.search(str(r['label'] or ''))
        if m:
            max_idx = max(max_idx, int(m.group(1)))
    if max_idx == 0 and rows:
        max_idx = len(rows)
    return f'{display} Key #{max_idx + 1}'


def _ensure_key_pool_columns(db: Any) -> None:
    cols = {r[1] for r in db.execute('PRAGMA table_info(api_key_pool)').fetchall()}
    for col in ('exhausted_models_json', 'exhausted_models_date', 'auto_rotated_from', 'last_tested_at'):
        if col not in cols:
            db.execute(f'ALTER TABLE api_key_pool ADD COLUMN {col} TEXT')


AUTO_QUOTA_STATUSES = ('quota_exhausted', 'exhausted', 'cooldown')

DEPRECATED_MODEL_MAP: Dict[str, str] = {
    'gemini-3.5-flash-lite': 'gemini-3.1-flash-lite',
    'gemini-3.6-flash': 'gemini-3.1-flash-lite',
    'gemini-3.8-flash': 'gemini-3.1-flash-lite',
    'gemini-2.5-pro': 'gemini-3.1-flash-lite',
    'gemini-2.0-flash': 'gemini-3.1-flash-lite',
    'gemini-1.5-flash': 'gemini-3.1-flash-lite',
    'gemini-1.5-pro': 'gemini-3.1-flash-lite',
    'llama-3.3-70b-versatile': 'openai/gpt-oss-120b',
    'meta-llama/llama-3.3-70b-instruct:free': 'openrouter/free',
    'meta-llama/llama-3.1-8b-instruct:free': 'openrouter/free',
    'google/gemini-2.0-flash-exp:free': 'openrouter/free',
    'deepseek/deepseek-r1:free': 'openrouter/free',
    'qwen/qwen-2.5-72b-instruct:free': 'openrouter/free',
    'mistralai/mistral-7b-instruct:free': 'openrouter/free',
}


_pool_lock = threading.Lock()
_rr_cursor = 0
_key_locks: Dict[int, threading.Lock] = {}
_key_locks_guard = threading.Lock()
_in_use_key_ids: set[int] = set()
_in_use_guard = threading.Lock()
_last_key_request_mono: Dict[int, float] = {}

PROVIDER_MIN_INTERVAL_SEC: Dict[str, float] = {
    'gemini': 4.2,
    'groq': 2.2,
    'openrouter': 2.2,
    'cerebras': 2.0,
    'mistral': 4.0,
    'sambanova': 3.0,
}


def is_rpm_rate_limit_error(error_msg: str, headers: Optional[Dict[str, Any]] = None) -> bool:
    low = (error_msg or '').lower()
    if any(d in low for d in ('perday', 'per_day', 'per day', 'requests per day', 'rpd', 'daily limit', 'current quota')):
        return False
    return any(
        m in low
        for m in ('perminute', 'per_minute', 'per minute', 'requests per minute', 'tokens per minute', 'rpm', 'tpm', 'try again in', 'rate limit')
    )


@contextmanager
def acquire_key_slot(key_id: int, provider: str) -> Iterator[None]:
    with _key_locks_guard:
        lock = _key_locks.get(key_id)
        if lock is None:
            lock = threading.Lock()
            _key_locks[key_id] = lock
    with lock:
        with _in_use_guard:
            _in_use_key_ids.add(key_id)
            last_mono = _last_key_request_mono.get(key_id)
        min_gap = PROVIDER_MIN_INTERVAL_SEC.get((provider or '').lower(), 0.0)
        if last_mono is not None and min_gap > 0:
            elapsed = time.monotonic() - last_mono
            if elapsed < min_gap:
                time.sleep(min_gap - elapsed)
        try:
            yield
        finally:
            with _in_use_guard:
                _last_key_request_mono[key_id] = time.monotonic()
                _in_use_key_ids.discard(key_id)


def _utc_today() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def mask_api_key(raw: str) -> str:
    s = (raw or '').strip()
    if len(s) <= 8:
        return '****' + s[-2:] if len(s) >= 2 else '****'
    return f'{s[:4]}****{s[-4:]}'


def _read_dotenv_env() -> Dict[str, str]:
    merged = dict(os.environ)
    env_path = Path('.env')
    if env_path.exists():
        for raw in env_path.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in merged and v:
                merged[k] = v
    return merged


def _is_placeholder_key(raw: str) -> bool:
    low = (raw or '').strip().lower()
    if not low:
        return True
    return low.startswith(('your_', 'your-', 'paste_', 'example_', '<your')) or low in ('placeholder', 'changeme', 'none')


def _extract_http_error_message(resp: requests.Response) -> str:
    try:
        j = resp.json()
        err = j.get('error')
        if isinstance(err, dict) and err.get('message'):
            return str(err['message'])[:180]
        if isinstance(err, str):
            return err[:180]
    except Exception:
        pass
    return (resp.text or resp.reason or 'Request failed')[:180]


def bootstrap_keys_from_env() -> int:
    db = get_db()
    cnt = db.execute('SELECT COUNT(*) FROM api_key_pool').fetchone()[0]
    if cnt > 0:
        return 0
    env = _read_dotenv_env()
    now_iso = _now_iso()
    today = _utc_today()
    seeded = 0
    to_seed: List[tuple[str, str, str]] = []
    if env.get('GEMINI_API_KEYS'):
        for idx, k in enumerate([x.strip() for x in env['GEMINI_API_KEYS'].split(',') if not _is_placeholder_key(x)], 1):
            to_seed.append(('gemini', f'Gemini Key #{idx}', k))
    if env.get('GEMINI_API_KEY') and not _is_placeholder_key(env['GEMINI_API_KEY']):
        gk = env['GEMINI_API_KEY'].strip()
        if not any(x[2] == gk for x in to_seed):
            to_seed.append(('gemini', f'Gemini Key #{len(to_seed) + 1}', gk))
    if env.get('GROQ_API_KEY') and not _is_placeholder_key(env['GROQ_API_KEY']):
        to_seed.append(('groq', 'Groq Key #1', env['GROQ_API_KEY'].strip()))
    if env.get('OPENROUTER_API_KEY') and not _is_placeholder_key(env['OPENROUTER_API_KEY']):
        to_seed.append(('openrouter', 'OpenRouter Key #1', env['OPENROUTER_API_KEY'].strip()))

    if not to_seed:
        return 0
    with transaction(db):
        for prio, (prov, label, secret) in enumerate(to_seed, 1):
            defs = PROVIDER_DEFAULTS[prov]
            db.execute(
                """
                INSERT INTO api_key_pool (
                    provider, label, api_key, model, enabled, priority,
                    daily_request_limit, rpm_limit, requests_today, tokens_today,
                    last_status, usage_date, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, 0, 0, 'ready', ?, ?)
                """,
                (prov, label, secret, defs['model'], prio, defs['daily_request_limit'], defs['rpm_limit'], today, now_iso),
            )
            seeded += 1
    return seeded


def _migrate_deprecated_models() -> None:
    db = get_db()
    for old_m, new_m in DEPRECATED_MODEL_MAP.items():
        cnt = db.execute('SELECT COUNT(*) FROM api_key_pool WHERE model = ?', (old_m,)).fetchone()[0]
        if cnt > 0:
            with transaction(db):
                db.execute(
                    """
                    UPDATE api_key_pool
                    SET model = ?, last_status = 'ready', last_error = NULL, cooldown_until = NULL
                    WHERE model = ?
                    """,
                    (new_m, old_m),
                )


def _reset_stale_daily_counters() -> None:
    _migrate_deprecated_models()
    db = get_db()
    _ensure_key_pool_columns(db)
    today = _utc_today()
    rows = db.execute(
        'SELECT id, provider, model, enabled, daily_request_limit, usage_date, exhausted_models_date, auto_rotated_from, last_status, cooldown_until FROM api_key_pool'
    ).fetchall()
    now_iso = _now_iso()
    to_reset: List[Any] = []
    to_uncooldown: List[int] = []
    for r in rows:
        if r['usage_date'] != today or (r['exhausted_models_date'] and r['exhausted_models_date'] != today):
            to_reset.append(r)
        elif r['last_status'] in ('rate_limited', 'error') and r['cooldown_until'] and r['cooldown_until'] <= now_iso:
            to_uncooldown.append(r['id'])
    if to_reset or to_uncooldown:
        with transaction(db):
            for r in to_reset:
                kid = r['id']
                prov = r['provider']
                status = str(r['last_status'] or '')
                is_auto_quota = status in AUTO_QUOTA_STATUSES
                is_manual_disabled = (not bool(r['enabled'])) and not is_auto_quota and status != 'invalid_key'

                if is_auto_quota:
                    new_enabled = 1
                    new_status = 'ready'
                    clear_err = True
                elif is_manual_disabled:
                    new_enabled = 0
                    new_status = 'disabled'
                    clear_err = False
                elif status == 'invalid_key':
                    new_enabled = int(r['enabled'])
                    new_status = 'invalid_key'
                    clear_err = False
                else:
                    new_enabled = int(r['enabled'])
                    new_status = 'ready'
                    clear_err = status in ('rate_limited', 'error')

                if r['auto_rotated_from']:
                    restored_model = PROVIDER_DEFAULTS.get(prov, {}).get('model') or r['model']
                    restored_rpd = get_default_rpd_for_model(prov, restored_model)
                else:
                    restored_model = r['model']
                    restored_rpd = int(r['daily_request_limit'] or get_default_rpd_for_model(prov, restored_model))

                db.execute(
                    """
                    UPDATE api_key_pool
                    SET enabled = ?,
                        model = ?,
                        daily_request_limit = ?,
                        requests_today = 0, tokens_today = 0,
                        remaining_requests_header = NULL, remaining_tokens_header = NULL,
                        exhausted_models_json = NULL, exhausted_models_date = NULL,
                        auto_rotated_from = NULL,
                        cooldown_until = NULL,
                        last_status = ?,
                        last_error = CASE WHEN ? THEN NULL ELSE last_error END,
                        usage_date = ?
                    WHERE id = ?
                    """,
                    (new_enabled, restored_model, restored_rpd, new_status, 1 if clear_err else 0, today, kid),
                )
            for kid in to_uncooldown:
                db.execute(
                    "UPDATE api_key_pool SET last_status = 'ready', last_error = NULL, cooldown_until = NULL WHERE id = ?",
                    (kid,),
                )


def _serialize_key_row(row: Any) -> Dict[str, Any]:
    d = dict(row)
    raw = d.pop('api_key', '')
    d['masked_key'] = mask_api_key(raw)
    d['enabled'] = bool(d.get('enabled', 1))
    return d


def list_api_keys_masked() -> List[Dict[str, Any]]:
    bootstrap_keys_from_env()
    _reset_stale_daily_counters()
    db = get_db()
    rows = db.execute(
        'SELECT * FROM api_key_pool ORDER BY priority ASC, id ASC'
    ).fetchall()
    return [_serialize_key_row(r) for r in rows]


def add_api_key(
    *,
    provider: str,
    label: str,
    api_key: str,
    model: Optional[str] = None,
    priority: int = 1,
    daily_request_limit: Optional[int] = None,
    rpm_limit: Optional[int] = None,
) -> Dict[str, Any]:
    clean_key = (api_key or '').strip()
    if not clean_key:
        raise ValueError('API key is required')
    prov = (provider or '').strip().lower()
    if not prov or prov == 'auto':
        prov = detect_provider_from_key(clean_key) or ''
    if prov not in PROVIDER_DEFAULTS:
        raise ValueError(f'Unsupported provider: {provider}')
    defs = PROVIDER_DEFAULTS[prov]
    now_iso = _now_iso()
    today = _utc_today()
    db = get_db()
    _ensure_key_pool_columns(db)
    dup = db.execute(
        'SELECT id, label FROM api_key_pool WHERE TRIM(api_key) = ? LIMIT 1',
        (clean_key,),
    ).fetchone()
    if dup is not None:
        raise DuplicateApiKeyError(f"This API key is already registered as '{dup['label']}'.")

    clean_model = (model or defs['model']).strip()
    clean_label = (label or '').strip() or _next_sequential_label(db, prov)
    eff_rpd = int(daily_request_limit) if daily_request_limit is not None else get_default_rpd_for_model(prov, clean_model)

    with transaction(db):
        cur = db.execute(
            """
            INSERT INTO api_key_pool (
                provider, label, api_key, model, enabled, priority,
                daily_request_limit, rpm_limit, requests_today, tokens_today,
                last_status, usage_date, created_at
            ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, 0, 0, 'ready', ?, ?)
            """,
            (
                prov,
                clean_label,
                clean_key,
                clean_model,
                int(priority),
                eff_rpd,
                int(rpm_limit or defs['rpm_limit']),
                today,
                now_iso,
            ),
        )
        new_id = cur.lastrowid
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (new_id,)).fetchone()
    return _serialize_key_row(row)


def update_api_key(key_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    db = get_db()
    allowed = {'label', 'model', 'enabled', 'priority', 'daily_request_limit', 'rpm_limit'}
    clean = {k: v for k, v in updates.items() if k in allowed and v is not None}
    if 'enabled' in clean:
        clean['enabled'] = 1 if clean['enabled'] else 0
    if clean:
        sets = ', '.join(f'{k} = ?' for k in clean)
        vals = list(clean.values()) + [key_id]
        with transaction(db):
            db.execute(f'UPDATE api_key_pool SET {sets} WHERE id = ?', vals)
            if clean.get('enabled') == 1:
                db.execute(
                    """
                    UPDATE api_key_pool
                    SET last_status = 'ready', cooldown_until = NULL, last_error = NULL
                    WHERE id = ? AND last_status IN ('quota_exhausted', 'exhausted', 'cooldown', 'disabled')
                    """,
                    (key_id,),
                )
            elif clean.get('enabled') == 0:
                db.execute(
                    """
                    UPDATE api_key_pool
                    SET last_status = CASE WHEN last_status = 'invalid_key' THEN 'invalid_key' ELSE 'disabled' END,
                        cooldown_until = NULL
                    WHERE id = ?
                    """,
                    (key_id,),
                )
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    return _serialize_key_row(row) if row else None


def reenable_quota_exhausted_keys() -> int:
    db = get_db()
    _ensure_key_pool_columns(db)
    rows = db.execute(
        "SELECT id, provider, model, daily_request_limit, auto_rotated_from FROM api_key_pool WHERE last_status IN ('quota_exhausted', 'exhausted', 'cooldown')"
    ).fetchall()
    if not rows:
        return 0
    with transaction(db):
        for r in rows:
            prov = r['provider']
            if r['auto_rotated_from']:
                restored_model = PROVIDER_DEFAULTS.get(prov, {}).get('model') or r['model']
                restored_rpd = get_default_rpd_for_model(prov, restored_model)
            else:
                restored_model = r['model']
                restored_rpd = int(r['daily_request_limit'] or get_default_rpd_for_model(prov, restored_model))
            db.execute(
                """
                UPDATE api_key_pool
                SET enabled = 1,
                    model = ?,
                    daily_request_limit = ?,
                    last_status = 'ready',
                    cooldown_until = NULL,
                    last_error = NULL,
                    exhausted_models_json = NULL,
                    exhausted_models_date = NULL,
                    auto_rotated_from = NULL
                WHERE id = ?
                """,
                (restored_model, restored_rpd, r['id']),
            )
    return len(rows)


def delete_api_key(key_id: int) -> bool:
    global _rr_cursor
    db = get_db()
    with _in_use_guard:
        _last_key_request_mono.pop(key_id, None)
    with _pool_lock:
        with transaction(db):
            cur = db.execute('DELETE FROM api_key_pool WHERE id = ?', (key_id,))
        _rr_cursor = 0
    return cur.rowcount > 0


def cleanup_disabled_keys(include_quota_exhausted: bool = False) -> int:
    global _rr_cursor
    db = get_db()
    with _pool_lock:
        with transaction(db):
            if include_quota_exhausted:
                cur = db.execute('DELETE FROM api_key_pool WHERE enabled = 0')
            else:
                cur = db.execute("DELETE FROM api_key_pool WHERE enabled = 0 AND last_status != 'quota_exhausted'")
        _rr_cursor = 0
        return int(cur.rowcount or 0)


def is_vision_capable_key(krec: Dict[str, Any]) -> bool:
    """Return True if a key/provider supports multimodal image/vision input."""
    prov = str(krec.get('provider') or '').strip().lower()
    if prov == 'gemini':
        return True
    return False


def get_ai_control_settings() -> Dict[str, Any]:
    db = get_db()
    row = db.execute('SELECT * FROM ai_control_settings WHERE id = 1').fetchone()
    if row is None:
        return {
            'rotation_mode': 'exhaust_first',
            'provider_order': ['groq', 'gemini', 'openrouter'],
            'smart_vision_routing': True,
            'multimodal_enabled': True,
            'max_pages': 0,
            'page_mode': 'auto',
            'request_delay_sec': 1.0,
            'retry_failed_with_stronger_model': True,
            'auto_recompute_after_batch': True,
            'concurrency': 4,
        }
    try:
        order = json.loads(row['provider_order_json'] or '["groq","gemini","openrouter"]')
    except Exception:
        order = ['groq', 'gemini', 'openrouter']
    keys = set(row.keys())
    conc = int(row['concurrency']) if 'concurrency' in keys and row['concurrency'] is not None else 4
    mp = int(row['max_pages']) if row['max_pages'] is not None else 0
    if mp < 0:
        mp = 0
    elif mp > 20:
        mp = 20
    return {
        'rotation_mode': row['rotation_mode'],
        'provider_order': order,
        'smart_vision_routing': bool(row['smart_vision_routing']),
        'multimodal_enabled': bool(row['multimodal_enabled']),
        'max_pages': mp,
        'page_mode': 'auto' if mp == 0 else 'manual',
        'request_delay_sec': float(row['request_delay_sec']),
        'retry_failed_with_stronger_model': bool(row['retry_failed_with_stronger_model']),
        'auto_recompute_after_batch': bool(row['auto_recompute_after_batch']),
        'concurrency': max(1, min(8, conc)),
    }


def save_ai_control_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
    cur = get_ai_control_settings()
    merged = {**cur, **{k: v for k, v in payload.items() if v is not None}}
    if str(payload.get('page_mode') or '').lower() == 'auto':
        mp = 0
    else:
        raw_mp = int(merged.get('max_pages') if merged.get('max_pages') is not None else 0)
        mp = 0 if raw_mp <= 0 else max(6, min(20, raw_mp))
    conc = max(1, min(8, int(merged.get('concurrency') or 4)))
    now_iso = _now_iso()
    db = get_db()
    with transaction(db):
        db.execute(
            """
            INSERT INTO ai_control_settings (
                id, rotation_mode, provider_order_json, smart_vision_routing,
                multimodal_enabled, max_pages, request_delay_sec,
                retry_failed_with_stronger_model, auto_recompute_after_batch, concurrency, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                rotation_mode = excluded.rotation_mode,
                provider_order_json = excluded.provider_order_json,
                smart_vision_routing = excluded.smart_vision_routing,
                multimodal_enabled = excluded.multimodal_enabled,
                max_pages = excluded.max_pages,
                request_delay_sec = excluded.request_delay_sec,
                retry_failed_with_stronger_model = excluded.retry_failed_with_stronger_model,
                auto_recompute_after_batch = excluded.auto_recompute_after_batch,
                concurrency = excluded.concurrency,
                updated_at = excluded.updated_at
            """,
            (
                str(merged['rotation_mode']),
                json.dumps(merged['provider_order']),
                1 if merged['smart_vision_routing'] else 0,
                1 if merged['multimodal_enabled'] else 0,
                mp,
                float(merged['request_delay_sec']),
                1 if merged['retry_failed_with_stronger_model'] else 0,
                1 if merged['auto_recompute_after_batch'] else 0,
                conc,
                now_iso,
            ),
        )
    return get_ai_control_settings()


def select_ordered_keys(is_image_only: bool = False) -> List[Dict[str, Any]]:
    global _rr_cursor
    with _pool_lock:
        bootstrap_keys_from_env()
        _reset_stale_daily_counters()
        cfg = get_ai_control_settings()
        order = list(cfg['provider_order'])
        if is_image_only or not cfg['smart_vision_routing']:
            order = ['gemini'] + [p for p in order if p != 'gemini']
        else:
            order = [p for p in order if p in ('groq', 'gemini', 'openrouter', 'cerebras', 'mistral', 'sambanova')]

        db = get_db()
        now_iso = _now_iso()
        rows = db.execute(
            'SELECT * FROM api_key_pool WHERE enabled = 1'
        ).fetchall()

        eligible: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            if d['last_status'] == 'invalid_key':
                continue
            if d['cooldown_until'] and d['cooldown_until'] > now_iso:
                continue
            if d['daily_request_limit'] and d['requests_today'] >= d['daily_request_limit']:
                continue
            if d['remaining_requests_header'] is not None and d['remaining_requests_header'] <= 0:
                continue
            if is_image_only and not is_vision_capable_key(d):
                continue
            eligible.append(d)

        with _in_use_guard:
            in_use_snapshot = set(_in_use_key_ids)

        prov_rank = {p: i for i, p in enumerate(order)}
        if cfg['rotation_mode'] == 'round_robin':
            eligible.sort(
                key=lambda x: (
                    1 if x['id'] in in_use_snapshot else 0,
                    prov_rank.get(x['provider'], 99),
                    x['priority'],
                    x['id'],
                )
            )
            if len(eligible) > 1:
                shift = _rr_cursor % len(eligible)
                eligible = eligible[shift:] + eligible[:shift]
                eligible.sort(key=lambda x: 1 if x['id'] in in_use_snapshot else 0)
                _rr_cursor = (_rr_cursor + 1) % len(eligible)
        else:
            eligible.sort(
                key=lambda x: (
                    1 if x['id'] in in_use_snapshot else 0,
                    prov_rank.get(x['provider'], 99),
                    x['priority'],
                    x['requests_today'],
                    x['id'],
                )
            )
        return eligible


def _parse_int_header(headers: Dict[str, Any], key: str) -> Optional[int]:
    for k, v in headers.items():
        if k.lower() == key.lower():
            try:
                return int(str(v).strip())
            except Exception:
                return None
    return None


def _parse_reset_seconds(headers: Dict[str, Any], error_msg: str = '') -> int:
    msg_low = (error_msg or '').lower()
    m_msg = re.search(r'(?:try again in|retry in)\s+(\d+)m(\d+(?:\.\d+)?)s', msg_low)
    if m_msg:
        return int(m_msg.group(1)) * 60 + math.ceil(float(m_msg.group(2))) + 1
    m_sec = re.search(r'(?:try again in|retry in)\s+(\d+(?:\.\d+)?)s', msg_low)
    if m_sec:
        return max(2, math.ceil(float(m_sec.group(1))) + 1)
    for k, v in headers.items():
        if k.lower() in ('retry-after', 'x-ratelimit-reset-requests', 'x-ratelimit-reset-tokens'):
            txt = str(v).strip().lower()
            m = re.match(r'^(\d+(?:\.\d+)?)s?$', txt)
            if m:
                return max(5, math.ceil(float(m.group(1))) + 1)
            m2 = re.match(r'^(\d+)m(\d+(?:\.\d+)?)s$', txt)
            if m2:
                return int(m2.group(1)) * 60 + math.ceil(float(m2.group(2))) + 1
    return 65


def get_soonest_cooldown_info() -> Optional[Dict[str, Any]]:
    db = get_db()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat().replace('+00:00', 'Z')
    rows = db.execute(
        """
        SELECT id, provider, label, cooldown_until, daily_request_limit, requests_today
        FROM api_key_pool
        WHERE enabled = 1 AND last_status != 'invalid_key' AND cooldown_until IS NOT NULL
        """
    ).fetchall()
    best: Optional[Dict[str, Any]] = None
    for r in rows:
        if r['daily_request_limit'] and r['requests_today'] >= r['daily_request_limit']:
            continue
        cd_raw = str(r['cooldown_until'] or '').strip()
        if not cd_raw or cd_raw <= now_iso:
            continue
        try:
            dt = datetime.fromisoformat(cd_raw.replace('Z', '+00:00'))
            wait_sec = max(1, int((dt - now).total_seconds()) + 1)
        except Exception:
            continue
        if best is None or wait_sec < best['wait_seconds']:
            best = {
                'id': r['id'],
                'provider': r['provider'],
                'label': r['label'],
                'wait_seconds': wait_sec,
            }
    return best


def record_key_success(
    key_id: int,
    tokens_used: int = 0,
    headers: Optional[Dict[str, Any]] = None,
) -> None:
    db = get_db()
    if db.execute('SELECT 1 FROM api_key_pool WHERE id = ?', (key_id,)).fetchone() is None:
        return
    now_iso = _now_iso()
    today = _utc_today()
    hdrs = headers or {}
    rem_req = _parse_int_header(hdrs, 'x-ratelimit-remaining-requests')
    rem_tok = _parse_int_header(hdrs, 'x-ratelimit-remaining-tokens')
    lim_req = _parse_int_header(hdrs, 'x-ratelimit-limit-requests-day') or _parse_int_header(
        hdrs, 'x-ratelimit-limit-requests'
    )
    lim_tok = _parse_int_header(hdrs, 'x-ratelimit-limit-tokens')

    new_status = 'ready'
    new_err: Optional[str] = None
    cooldown_until: Optional[str] = None
    if rem_tok is not None and rem_tok < 3800:
        tok_hdrs = {k: v for k, v in hdrs.items() if k.lower() == 'x-ratelimit-reset-tokens'}
        wait_secs = min(120, max(5, _parse_reset_seconds(tok_hdrs) if tok_hdrs else 45))
        new_status = 'rate_limited'
        new_err = f'Proactive TPM pacing ({rem_tok} tok remaining)'
        cooldown_until = (datetime.now(timezone.utc) + timedelta(seconds=wait_secs)).isoformat().replace('+00:00', 'Z')

    with transaction(db):
        db.execute(
            """
            UPDATE api_key_pool
            SET requests_today = requests_today + 1,
                tokens_today = tokens_today + ?,
                remaining_requests_header = COALESCE(?, remaining_requests_header),
                remaining_tokens_header = COALESCE(?, remaining_tokens_header),
                limit_requests_header = COALESCE(?, limit_requests_header),
                limit_tokens_header = COALESCE(?, limit_tokens_header),
                daily_request_limit = CASE
                    WHEN ? IS NOT NULL AND ? > 0 THEN ?
                    ELSE daily_request_limit
                END,
                last_status = ?,
                last_error = ?,
                cooldown_until = ?,
                last_used_at = ?,
                usage_date = ?
            WHERE id = ?
            """,
            (
                max(0, int(tokens_used)),
                rem_req,
                rem_tok,
                lim_req,
                lim_tok,
                lim_req,
                lim_req,
                lim_req,
                new_status,
                new_err,
                cooldown_until,
                now_iso,
                today,
                key_id,
            ),
        )
        row = db.execute(
            'SELECT requests_today, daily_request_limit FROM api_key_pool WHERE id = ?',
            (key_id,),
        ).fetchone()
        if row and row['daily_request_limit'] and row['requests_today'] > row['daily_request_limit'] and lim_req is None:
            next_bound = next((b for b in RPD_TIER_BOUNDS if b >= int(row['requests_today'])), int(row['requests_today']) * 2)
            db.execute(
                'UPDATE api_key_pool SET daily_request_limit = ? WHERE id = ?',
                (next_bound, key_id),
            )
        elif row and row['daily_request_limit'] and row['requests_today'] >= row['daily_request_limit'] and rem_req == 0:
            db.execute(
                """
                UPDATE api_key_pool
                SET enabled = 0,
                    last_status = 'quota_exhausted',
                    cooldown_until = NULL,
                    last_error = ?
                WHERE id = ?
                """,
                (f'Daily limit reached ({row["requests_today"]}/{row["daily_request_limit"]}) @ {now_iso}', key_id),
            )


def rotate_key_to_next_free_model(
    key_id: int,
    exhausted_model: str,
    status_code: Optional[int] = None,
    error_msg: str = '',
) -> Optional[str]:
    db = get_db()
    _ensure_key_pool_columns(db)
    today = _utc_today()
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if row is None:
        return None
    prov = str(row['provider'] or '').lower()
    free_list = list(FREE_MODELS_BY_PROVIDER.get(prov, []))
    if not free_list:
        return None

    exhausted_list: List[str] = []
    if row['exhausted_models_date'] == today and row['exhausted_models_json']:
        try:
            parsed = json.loads(row['exhausted_models_json'])
            if isinstance(parsed, list):
                exhausted_list = [str(x) for x in parsed]
        except Exception:
            exhausted_list = []

    if exhausted_model and exhausted_model not in exhausted_list:
        exhausted_list.append(exhausted_model)

    next_model = next((m for m in free_list if m not in exhausted_list), None)
    if next_model is None:
        with transaction(db):
            db.execute(
                'UPDATE api_key_pool SET exhausted_models_json = ?, exhausted_models_date = ? WHERE id = ?',
                (json.dumps(exhausted_list), today, key_id),
            )
        return None

    new_rpd = get_default_rpd_for_model(prov, next_model)
    note = f'Auto-rotated from {exhausted_model} -> {next_model}'
    with transaction(db):
        db.execute(
            """
            UPDATE api_key_pool
            SET model = ?,
                daily_request_limit = ?,
                exhausted_models_json = ?,
                exhausted_models_date = ?,
                auto_rotated_from = ?,
                last_status = 'ready',
                cooldown_until = NULL,
                last_error = ?
            WHERE id = ?
            """,
            (next_model, new_rpd, json.dumps(exhausted_list), today, exhausted_model, note[:240], key_id),
        )
    return next_model


def _is_hard_quota_exhausted(error_text: str, key_row: Optional[Any] = None) -> bool:
    if key_row is not None:
        d_lim = key_row['daily_request_limit']
        r_today = key_row['requests_today']
        if d_lim and r_today is not None and int(r_today) >= int(d_lim):
            return True
    low = (error_text or '').lower()
    is_per_minute = any(
        k in low for k in ('tokens per minute', 'tpm', 'rpm', 'requests per minute', 'try again in')
    )
    if any(
        k in low
        for k in (
            'exceeded your current quota',
            'check your plan and billing',
            'per day',
            'requests per day',
            'tokens per day',
            'rpd',
            'tpd',
            'daily limit',
        )
    ):
        return True
    if 'resource_exhausted' in low and not is_per_minute:
        return True
    return False


def record_key_error(
    key_id: int,
    status_code: Optional[int],
    error_msg: str,
    headers: Optional[Dict[str, Any]] = None,
    *,
    ticker: Optional[str] = None,
    report_id: Optional[str] = None,
    period_label: Optional[str] = None,
    log_error: bool = True,
) -> None:
    db = get_db()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat().replace('+00:00', 'Z')
    low = (error_msg or '').lower()
    hdrs = headers or {}
    key_row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if key_row is None:
        return
    enabled_val = int(key_row['enabled'])
    stored_error = error_msg[:240]

    if status_code in (401, 403) or 'api_key_invalid' in low or 'invalid api key' in low or 'unauthorized' in low:
        new_status = 'invalid_key'
        cooldown_until = None
    elif _is_hard_quota_exhausted(error_msg, key_row):
        new_status = 'quota_exhausted'
        enabled_val = 0
        cooldown_until = None
        stored_error = f'[{now_iso}] {error_msg}'[:240]
        if key_row is not None and (key_row['requests_today'] or 0) > 0:
            r_today = int(key_row['requests_today'])
            if (key_row['daily_request_limit'] or 0) > r_today:
                with transaction(db):
                    db.execute('UPDATE api_key_pool SET daily_request_limit = ? WHERE id = ?', (r_today, key_id))
    elif status_code == 413 or '413' in low or 'too large' in low or 'payload too large' in low:
        new_status = 'ready'
        cooldown_until = None
    elif 'non-json' in low or 'returned non-json' in low:
        new_status = 'rate_limited'
        cooldown_until = (now + timedelta(seconds=10)).isoformat().replace('+00:00', 'Z')
    elif (
        status_code == 400
        or 'json_validate_failed' in low
        or 'failed_generation' in low
        or 'validationerror' in low
        or 'validation error' in low
    ):
        new_status = 'ready'
        cooldown_until = None
    elif status_code == 503 or '503' in low or 'unavailable' in low or 'high demand' in low:
        new_status = 'rate_limited'
        cooldown_until = (now + timedelta(seconds=20)).isoformat().replace('+00:00', 'Z')
    elif (
        'read timed out' in low
        or 'timed out' in low
        or 'timeout' in low
        or 'connection reset' in low
        or 'connectionreseterror' in low
        or '10054' in low
        or 'connection aborted' in low
        or 'remotedisconnected' in low
        or 'remote end closed' in low
    ):
        new_status = 'error'
        cooldown_until = (now + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')
    elif status_code == 429 or '429' in low or 'quota' in low or 'rate' in low or 'resource_exhausted' in low:
        new_status = 'rate_limited'
        secs = 20 if is_rpm_rate_limit_error(error_msg, hdrs) else _parse_reset_seconds(hdrs, error_msg)
        cooldown_until = (now + timedelta(seconds=secs)).isoformat().replace('+00:00', 'Z')
    else:
        new_status = 'error'
        cooldown_until = (now + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z')

    with transaction(db):
        db.execute(
            """
            UPDATE api_key_pool
            SET enabled = ?,
                last_status = ?,
                last_error = ?,
                cooldown_until = ?,
                last_used_at = ?
            WHERE id = ?
            """,
            (enabled_val, new_status, stored_error, cooldown_until, now_iso, key_id),
        )
    if log_error and new_status in ('invalid_key', 'quota_exhausted', 'rate_limited', 'error'):
        log_system_error(
            source='key_pool',
            stage='api_call',
            severity='warning' if new_status == 'rate_limited' else 'error',
            ticker=ticker or 'key_pool',
            report_id=report_id,
            period_label=period_label,
            provider=key_row['provider'] if key_row is not None else None,
            key_label=key_row['label'] if key_row is not None else None,
            model=key_row['model'] if key_row is not None else None,
            error_type=new_status if new_status == 'quota_exhausted' else None,
            error_message=error_msg,
            status_code=status_code,
        )


def _is_transient_socket_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return isinstance(exc, (ConnectionResetError, TimeoutError, requests.exceptions.ConnectionError, requests.exceptions.Timeout)) or any(
        tok in low
        for tok in (
            'connectionreseterror',
            '10054',
            'connection aborted',
            'connection reset',
            'remotedisconnected',
            'remote end closed',
            'timed out',
            'timeout',
        )
    )


def _probe_key_http(target: Dict[str, Any]) -> Dict[str, Any]:
    key_id = int(target['id'])
    prov = str(target['provider'])
    secret = str(target['api_key'])
    model = str(target['model'])

    candidates = [model] + [m for m in FREE_MODELS_BY_PROVIDER.get(prov, []) if m != model]
    endpoint_map = {
        'groq': 'https://api.groq.com/openai/v1/chat/completions',
        'openrouter': 'https://openrouter.ai/api/v1/chat/completions',
        'cerebras': 'https://api.cerebras.ai/v1/chat/completions',
        'mistral': 'https://api.mistral.ai/v1/chat/completions',
        'sambanova': 'https://api.sambanova.ai/v1/chat/completions',
    }

    last_failure: Optional[Dict[str, Any]] = None
    for idx, cand_model in enumerate(candidates):
        resp: Optional[requests.Response] = None
        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                if prov == 'gemini':
                    endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent'
                    resp = requests.post(
                        endpoint,
                        headers={'x-goog-api-key': secret, 'Content-Type': 'application/json'},
                        json={
                            'contents': [{'parts': [{'text': 'Reply with OK'}]}],
                            'generationConfig': {'maxOutputTokens': 5, 'temperature': 0.0},
                        },
                        timeout=20,
                    )
                else:
                    endpoint = endpoint_map.get(prov, 'https://openrouter.ai/api/v1/chat/completions')
                    headers = {'Authorization': f'Bearer {secret}', 'Content-Type': 'application/json'}
                    resp = requests.post(
                        endpoint,
                        headers=headers,
                        json={
                            'model': cand_model,
                            'max_tokens': 5,
                            'temperature': 0.0,
                            'messages': [{'role': 'user', 'content': 'Reply OK'}],
                        },
                        timeout=20,
                    )
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if attempt == 0 and _is_transient_socket_error(exc):
                    time.sleep(0.4)
                    continue
                break

        if last_exc is not None or resp is None:
            return {
                'id': key_id,
                'ok': False,
                'status_code': None,
                'tokens_used': 0,
                'headers': {},
                'error': str(last_exc or 'Request failed')[:240],
                'cal_rpd': None,
                'resolved_model': None,
            }

        if resp.status_code >= 400:
            short_msg = _extract_http_error_message(resp)
            err_str = f'HTTP {resp.status_code}: {short_msg}'[:240]
            low_msg = short_msg.lower()
            is_model_404 = resp.status_code == 404 or any(
                k in low_msg for k in ('no longer available', 'not found', 'unavailable for free', 'no endpoints found')
            )
            last_failure = {
                'id': key_id,
                'ok': False,
                'status_code': resp.status_code,
                'tokens_used': 0,
                'headers': dict(resp.headers),
                'error': err_str,
                'cal_rpd': None,
                'resolved_model': None,
            }
            if is_model_404 and idx + 1 < len(candidates):
                continue
            return last_failure

        if prov == 'gemini':
            j = resp.json()
            toks = int((j.get('usageMetadata') or {}).get('totalTokenCount') or 5)
            return {
                'id': key_id,
                'ok': True,
                'status_code': resp.status_code,
                'tokens_used': toks,
                'headers': dict(resp.headers),
                'error': None,
                'cal_rpd': None,
                'resolved_model': cand_model,
            }

        toks = int((resp.json().get('usage') or {}).get('total_tokens') or 5)
        cal_rpd: Optional[int] = None
        if prov == 'openrouter':
            try:
                k_resp = requests.get(
                    'https://openrouter.ai/api/v1/key',
                    headers={'Authorization': f'Bearer {secret}'},
                    timeout=10,
                )
                if k_resp.status_code == 200:
                    kdata = k_resp.json().get('data') or {}
                    is_free = kdata.get('is_free_tier', True)
                    lim = kdata.get('limit')
                    lim_rem = kdata.get('limit_remaining')
                    cal_rpd = 1000 if (is_free is False or (lim is not None and float(lim) >= 10) or (lim_rem is not None and float(lim_rem) >= 10)) else 50
            except Exception:
                pass
        return {
            'id': key_id,
            'ok': True,
            'status_code': resp.status_code,
            'tokens_used': toks,
            'headers': dict(resp.headers),
            'error': None,
            'cal_rpd': cal_rpd,
            'resolved_model': cand_model,
        }

    return last_failure or {
        'id': key_id,
        'ok': False,
        'status_code': None,
        'tokens_used': 0,
        'headers': {},
        'error': 'All candidate free models failed',
        'cal_rpd': None,
        'resolved_model': None,
    }


def _apply_probe_result(db: Any, probe: Dict[str, Any], *, log_error: bool = True) -> Dict[str, Any]:
    key_id = int(probe['id'])
    now_iso = _now_iso()
    if probe['ok']:
        record_key_success(key_id, tokens_used=int(probe.get('tokens_used') or 5), headers=probe.get('headers') or {})
        row_before = db.execute('SELECT provider, model FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
        resolved_model = probe.get('resolved_model')
        with transaction(db):
            if resolved_model and row_before is not None and resolved_model != row_before['model']:
                new_rpd = probe.get('cal_rpd') if probe.get('cal_rpd') is not None else get_default_rpd_for_model(str(row_before['provider']), str(resolved_model))
                db.execute(
                    'UPDATE api_key_pool SET model = ?, daily_request_limit = ?, auto_rotated_from = NULL, last_tested_at = ? WHERE id = ?',
                    (str(resolved_model), int(new_rpd), now_iso, key_id),
                )
            elif probe.get('cal_rpd') is not None:
                db.execute(
                    'UPDATE api_key_pool SET daily_request_limit = ?, last_tested_at = ? WHERE id = ?',
                    (int(probe['cal_rpd']), now_iso, key_id),
                )
            else:
                db.execute('UPDATE api_key_pool SET last_tested_at = ? WHERE id = ?', (now_iso, key_id))
            db.execute(
                "UPDATE api_key_pool SET last_error = NULL WHERE id = ? AND last_status = 'ready'",
                (key_id,),
            )
        updated = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
        return {'ok': True, 'key': _serialize_key_row(updated), 'last_error': None}

    last_err = str(probe.get('error') or 'Unknown error')[:240]
    record_key_error(key_id, probe.get('status_code'), last_err, probe.get('headers') or {}, log_error=log_error)
    with transaction(db):
        db.execute('UPDATE api_key_pool SET last_tested_at = ? WHERE id = ?', (now_iso, key_id))
    updated = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    return {'ok': False, 'key': _serialize_key_row(updated), 'error': last_err, 'last_error': last_err}


def test_api_key(key_id: int) -> Dict[str, Any]:
    db = get_db()
    _ensure_key_pool_columns(db)
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if row is None:
        raise ValueError(f'Key {key_id} not found')
    probe = _probe_key_http(dict(row))
    return _apply_probe_result(db, probe, log_error=True)


def enable_and_verify_all_keys(include_manual: bool = True, exhausted_only: bool = False) -> Dict[str, Any]:
    _reset_stale_daily_counters()
    db = get_db()
    _ensure_key_pool_columns(db)
    rows = db.execute('SELECT * FROM api_key_pool ORDER BY priority ASC, id ASC').fetchall()

    targets: List[Dict[str, Any]] = []
    for r in rows:
        status = str(r['last_status'] or '')
        is_auto_quota = status in AUTO_QUOTA_STATUSES
        is_manual_disabled = (not bool(r['enabled'])) and not is_auto_quota

        if not include_manual and is_manual_disabled:
            continue
        if exhausted_only:
            is_unhealthy = status in ('quota_exhausted', 'exhausted', 'cooldown', 'rate_limited', 'error') or (
                include_manual and not bool(r['enabled'])
            )
            if not is_unhealthy:
                continue
        targets.append(dict(r))

    if not targets:
        return {
            'total_checked': 0,
            'ready_count': 0,
            'exhausted_count': 0,
            'error_count': 0,
            'results': [],
        }

    with transaction(db):
        for t in targets:
            prov = str(t['provider'])
            if t.get('auto_rotated_from'):
                restored_model = PROVIDER_DEFAULTS.get(prov, {}).get('model') or t['model']
                restored_rpd = get_default_rpd_for_model(prov, restored_model)
            else:
                restored_model = t['model']
                restored_rpd = int(t.get('daily_request_limit') or get_default_rpd_for_model(prov, restored_model))
            t['model'] = restored_model
            t['daily_request_limit'] = restored_rpd
            db.execute(
                """
                UPDATE api_key_pool
                SET enabled = 1,
                    model = ?,
                    daily_request_limit = ?,
                    last_status = 'ready',
                    last_error = NULL,
                    cooldown_until = NULL,
                    exhausted_models_json = NULL,
                    exhausted_models_date = NULL,
                    auto_rotated_from = NULL
                WHERE id = ?
                """,
                (restored_model, restored_rpd, int(t['id'])),
            )

    workers = min(3, max(1, len(targets)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = []
        for idx, t in enumerate(targets):
            if idx > 0:
                time.sleep(0.15)
            futures.append(executor.submit(_probe_key_http, t))
        probes = [f.result() for f in futures]

    results: List[Dict[str, Any]] = []
    ready_count = 0
    exhausted_count = 0
    error_count = 0

    for probe in probes:
        outcome = _apply_probe_result(db, probe, log_error=False)
        key_data = outcome['key']
        final_status = str(key_data.get('last_status') or '')
        if outcome['ok'] and final_status == 'ready':
            ready_count += 1
        elif final_status in ('quota_exhausted', 'rate_limited', 'exhausted', 'cooldown'):
            exhausted_count += 1
        else:
            error_count += 1
        results.append({
            'id': key_data['id'],
            'label': key_data['label'],
            'provider': key_data['provider'],
            'model': key_data['model'],
            'ok': outcome['ok'],
            'last_status': final_status,
            'last_error': outcome.get('last_error'),
            'daily_request_limit': key_data.get('daily_request_limit'),
            'key': key_data,
        })

    return {
        'total_checked': len(results),
        'ready_count': ready_count,
        'exhausted_count': exhausted_count,
        'error_count': error_count,
        'results': results,
    }


def fetch_live_models_for_key(key_id: int) -> Dict[str, Any]:
    db = get_db()
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if row is None:
        raise ValueError(f'Key {key_id} not found')
    prov = row['provider']
    secret = row['api_key']

    try:
        if prov == 'gemini':
            resp = requests.get(
                'https://generativelanguage.googleapis.com/v1beta/models',
                headers={'x-goog-api-key': secret},
                timeout=20,
            )
            if resp.status_code >= 400:
                err = f'HTTP {resp.status_code}: {_extract_http_error_message(resp)}'
                return {'ok': False, 'provider': prov, 'models': [], 'error': err}
            raw_models = resp.json().get('models') or []
            live_set = {
                str(m.get('name', '')).removeprefix('models/')
                for m in raw_models
                if 'generateContent' in (m.get('supportedGenerationMethods') or [])
                and m.get('name')
            }
            allowed_free = FREE_MODELS_BY_PROVIDER['gemini']
            models = [m for m in allowed_free if m in live_set] or [m for m in sorted(live_set) if 'flash' in m or 'gemma' in m]
            return {'ok': True, 'provider': prov, 'models': models}

        models_url_map = {
            'groq': 'https://api.groq.com/openai/v1/models',
            'openrouter': 'https://openrouter.ai/api/v1/models',
            'cerebras': 'https://api.cerebras.ai/v1/models',
            'mistral': 'https://api.mistral.ai/v1/models',
            'sambanova': 'https://api.sambanova.ai/v1/models',
        }
        endpoint = models_url_map.get(prov, 'https://openrouter.ai/api/v1/models')
        resp = requests.get(
            endpoint,
            headers={'Authorization': f'Bearer {secret}'},
            timeout=20,
        )
        if resp.status_code >= 400:
            err = f'HTTP {resp.status_code}: {_extract_http_error_message(resp)}'
            return {'ok': False, 'provider': prov, 'models': [], 'error': err}
        raw_data = resp.json().get('data') or []
        if prov == 'openrouter':
            free_ids: List[str] = []
            for m in raw_data:
                mid = str(m.get('id') or '')
                if not mid:
                    continue
                pricing = m.get('pricing') or {}
                is_zero_cost = str(pricing.get('prompt')) == '0' and str(pricing.get('completion')) == '0'
                if mid == 'openrouter/free' or is_zero_cost or ':free' in mid:
                    free_ids.append(mid)
            unique_free = sorted(set(free_ids))
            if 'openrouter/free' in unique_free:
                ids = ['openrouter/free'] + [m for m in unique_free if m != 'openrouter/free']
            else:
                ids = ['openrouter/free'] + unique_free
        else:
            live_set = {str(m['id']) for m in raw_data if m.get('id')}
            allowed_free = FREE_MODELS_BY_PROVIDER.get(prov, [])
            ids = [m for m in allowed_free if m in live_set] or allowed_free or sorted(live_set)
        return {'ok': True, 'provider': prov, 'models': ids}
    except Exception as exc:
        return {'ok': False, 'provider': prov, 'models': [], 'error': str(exc)[:240]}
