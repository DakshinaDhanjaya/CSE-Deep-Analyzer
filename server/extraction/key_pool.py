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
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
import requests
from ..db.connection import get_db, transaction
from ..services.error_logger import log_system_error
from ..utils.time_utils import now_sl, now_sl_iso, parse_ts_to_sl, today_sl_str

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

MODEL_SUPPORTS_VISION: Dict[str, bool] = {
    'gemini-3.1-flash-lite': True,
    'gemini-2.5-flash-lite': True,
    'gemini-2.5-flash': True,
    'gemini-2.0-flash': True,
    'gemini-2.5-pro': True,
    'gemma-3-27b-it': False,
    'openrouter/free': False,
    'google/gemma-4-31b-it:free': False,
    'google/gemma-4-26b-a4b-it:free': False,
    'nvidia/nemotron-3-ultra-550b-a55b:free': False,
    'z-ai/glm-5.3:free': False,
    'openai/gpt-oss-120b': False,
    'openai/gpt-oss-20b': False,
    'qwen/qwen3.8-27b': False,
}


def model_supports_vision(provider: str, model: str) -> bool:
    prov = (provider or '').strip().lower()
    m = (model or '').strip()
    if m in MODEL_SUPPORTS_VISION:
        return bool(MODEL_SUPPORTS_VISION[m])
    if prov == 'gemini':
        low = m.lower()
        if 'gemma' in low:
            return False
        return 'flash' in low or 'pro' in low
    return False


def get_compatible_models_for_provider(
    provider: str,
    *,
    primary_model: Optional[str] = None,
    is_image_only: bool = False,
) -> List[str]:
    prov = (provider or '').strip().lower()
    ordered: List[str] = []
    for m in ([primary_model] if primary_model else []) + list(FREE_MODELS_BY_PROVIDER.get(prov, [])):
        clean = str(m or '').strip()
        if not clean or clean in ordered:
            continue
        if is_image_only and not model_supports_vision(prov, clean):
            continue
        ordered.append(clean)
    return ordered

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
    additions = (
        ('exhausted_models_json', 'TEXT'),
        ('exhausted_models_date', 'TEXT'),
        ('auto_rotated_from', 'TEXT'),
        ('last_tested_at', 'TEXT'),
        ('prompt_tokens_today', 'INTEGER DEFAULT 0'),
        ('output_tokens_today', 'INTEGER DEFAULT 0'),
        ('requests_total', 'INTEGER DEFAULT 0'),
        ('total_tokens', 'INTEGER DEFAULT 0'),
        ('model_usage_json', 'TEXT'),
        ('last_latency_ms', 'INTEGER'),
        ('limit_source', 'TEXT'),
    )
    for col, col_type in additions:
        if col not in cols:
            db.execute(f'ALTER TABLE api_key_pool ADD COLUMN {col} {col_type}')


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


_pool_lock = threading.RLock()
_rr_cursor = 0
_shift_events: List[Dict[str, Any]] = []
MAX_SHIFT_EVENTS = 25
_key_locks: Dict[int, threading.Lock] = {}
_key_locks_guard = threading.Lock()
_in_use_key_ids: set[int] = set()
_in_use_guard = threading.Lock()
_last_key_request_mono: Dict[int, float] = {}


def record_shift_event(
    *,
    from_key: str,
    from_model: str,
    reason: str,
    to_key: Optional[str] = None,
    to_model: Optional[str] = None,
    event_type: str = 'shift',
) -> None:
    with _pool_lock:
        _shift_events.insert(
            0,
            {
                'ts': _now_iso(),
                'event_type': event_type,
                'from_key': from_key,
                'from_model': from_model,
                'reason': str(reason)[:160],
                'to_key': to_key,
                'to_model': to_model,
            },
        )
        if len(_shift_events) > MAX_SHIFT_EVENTS:
            del _shift_events[MAX_SHIFT_EVENTS:]


def get_recent_shift_events(limit: int = 20) -> List[Dict[str, Any]]:
    with _pool_lock:
        return [dict(e) for e in _shift_events[:max(1, min(MAX_SHIFT_EVENTS, limit))]]


def clear_shift_events_for_tests() -> None:
    with _pool_lock:
        _shift_events.clear()


def extract_token_usage(
    payload_json: Any,
    provider: str,
    *,
    fallback_prompt_chars: int = 0,
    fallback_output_chars: int = 0,
) -> Tuple[int, int, int]:
    """Return ``(prompt_tokens, output_tokens, total_tokens)`` from provider metadata."""
    p_tok = 0
    o_tok = 0
    t_tok = 0
    if isinstance(payload_json, dict):
        if (provider or '').lower() == 'gemini':
            meta = payload_json.get('usageMetadata') or {}
            p_tok = int(meta.get('promptTokenCount') or 0)
            o_tok = int(meta.get('candidatesTokenCount') or 0)
            t_tok = int(meta.get('totalTokenCount') or 0)
        else:
            meta = payload_json.get('usage') or {}
            p_tok = int(meta.get('prompt_tokens') or 0)
            o_tok = int(meta.get('completion_tokens') or 0)
            t_tok = int(meta.get('total_tokens') or 0)
    if t_tok <= 0 and (p_tok > 0 or o_tok > 0):
        t_tok = p_tok + o_tok
    if t_tok <= 0 and (fallback_prompt_chars > 0 or fallback_output_chars > 0):
        p_tok = max(0, fallback_prompt_chars // 4)
        o_tok = max(0, fallback_output_chars // 4)
        t_tok = p_tok + o_tok
    return max(0, p_tok), max(0, o_tok), max(0, t_tok)


def _load_model_usage(raw_json: Optional[str]) -> Dict[str, Dict[str, Any]]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return {str(k): dict(v) for k, v in parsed.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _remaining_sec(iso_ts: Optional[str]) -> int:
    if not iso_ts:
        return 0
    try:
        dt = datetime.fromisoformat(str(iso_ts).replace('Z', '+00:00'))
        rem = int((dt - datetime.now(timezone.utc)).total_seconds())
        return max(0, rem)
    except Exception:
        return 0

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
    return today_sl_str()


def _now_iso() -> str:
    return now_sl_iso()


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
        'SELECT id, provider, model, enabled, daily_request_limit, limit_source, usage_date, exhausted_models_date, auto_rotated_from, last_status, cooldown_until FROM api_key_pool'
    ).fetchall()
    now_dt = now_sl()
    to_reset: List[Any] = []
    to_uncooldown: List[int] = []
    for r in rows:
        cd_dt = parse_ts_to_sl(r['cooldown_until']) if r['cooldown_until'] else None
        if r['usage_date'] != today or (r['exhausted_models_date'] and r['exhausted_models_date'] != today):
            to_reset.append(r)
        elif r['last_status'] in ('rate_limited', 'error') and cd_dt is not None and cd_dt <= now_dt:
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

                if r['auto_rotated_from'] or r['limit_source'] != 'manual':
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
                        limit_source = CASE WHEN limit_source = 'manual' THEN 'manual' ELSE 'default' END,
                        requests_today = 0, tokens_today = 0,
                        prompt_tokens_today = 0, output_tokens_today = 0,
                        remaining_requests_header = NULL, remaining_tokens_header = NULL,
                        exhausted_models_json = NULL, exhausted_models_date = NULL,
                        model_usage_json = NULL,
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


def _normalize_model_usage_for_today(model_usage: Dict[str, Dict[str, Any]], today: str, now_iso: str) -> bool:
    """Roll daily counters/observed_rpd on a new Sri Lanka date and expire elapsed cooldowns."""
    changed = False
    now_dt = parse_ts_to_sl(now_iso) or now_sl()
    for m_state in model_usage.values():
        m_date = m_state.get('usage_date')
        if m_date and m_date != today:
            m_state['requests_today'] = 0
            m_state['prompt_tokens_today'] = 0
            m_state['output_tokens_today'] = 0
            m_state['tokens_today'] = 0
            m_state['usage_date'] = today
            m_state['cooldown_until'] = None
            m_state['header_remaining_requests'] = None
            m_state['header_remaining_tokens'] = None
            if m_state.get('rpd_exhausted_date') != today:
                m_state['rpd_exhausted_date'] = None
                if m_state.get('limit_source') == 'observed_rpd':
                    m_state['model_daily_limit'] = None
                    m_state['limit_source'] = 'default'
                if m_state.get('status') in ('quota_exhausted', 'rate_limited', 'error', 'cooldown'):
                    m_state['status'] = 'ready'
                    m_state['last_error'] = None
            changed = True
        ex_date = m_state.get('rpd_exhausted_date')
        if ex_date and ex_date != today:
            m_state['rpd_exhausted_date'] = None
            if m_state.get('limit_source') == 'observed_rpd':
                m_state['model_daily_limit'] = None
                m_state['limit_source'] = 'default'
            if m_state.get('status') == 'quota_exhausted':
                m_state['status'] = 'ready'
                m_state['last_error'] = None
            changed = True
        cd = m_state.get('cooldown_until')
        cd_dt = parse_ts_to_sl(cd) if cd else None
        if m_state.get('status') in ('rate_limited', 'error', 'cooldown') and cd_dt is not None and cd_dt <= now_dt:
            m_state['status'] = 'ready'
            m_state['cooldown_until'] = None
            m_state['last_error'] = None
            changed = True
    return changed


def _is_model_slot_rpd_exhausted(m_state: Dict[str, Any], model_name: str, exhausted_set: set[str], today: str) -> bool:
    if model_name in exhausted_set:
        return True
    if m_state.get('rpd_exhausted_date') == today:
        return True
    if m_state.get('status') == 'quota_exhausted' and (m_state.get('usage_date') in (None, today)):
        return True
    rem_hdr = m_state.get('header_remaining_requests')
    if rem_hdr is not None and int(rem_hdr) <= 0 and m_state.get('usage_date') in (None, today):
        return True
    return False


def _resolve_model_limit_info(
    prov: str,
    model_name: str,
    m_state: Dict[str, Any],
    key_row: Dict[str, Any],
    today: str,
) -> Tuple[int, str]:
    """Return honest ``(effective_limit, limit_source)`` for a single ``(key, model)`` slot."""
    if m_state.get('header_limit_requests') is not None and int(m_state['header_limit_requests']) > 0:
        return int(m_state['header_limit_requests']), 'header'
    if key_row.get('limit_requests_header') is not None and int(key_row['limit_requests_header']) > 0 and model_name == str(key_row.get('model') or ''):
        return int(key_row['limit_requests_header']), 'header'
    if m_state.get('limit_source') == 'manual' and m_state.get('model_daily_limit'):
        return int(m_state['model_daily_limit']), 'manual'
    if key_row.get('limit_source') == 'manual' and key_row.get('daily_request_limit') and model_name == str(key_row.get('model') or ''):
        return int(key_row['daily_request_limit']), 'manual'
    if m_state.get('rpd_exhausted_date') == today and m_state.get('limit_source') == 'observed_rpd':
        obs = int(m_state.get('model_daily_limit') or m_state.get('requests_today') or 0)
        if obs > 0:
            return obs, 'observed_rpd'
    return get_default_rpd_for_model(prov, model_name), 'default'


def _expire_model_cooldowns(model_usage: Dict[str, Dict[str, Any]], now_iso: str) -> bool:
    return _normalize_model_usage_for_today(model_usage, _utc_today(), now_iso)


def _serialize_key_row(row: Any) -> Dict[str, Any]:
    d = dict(row)
    raw = d.pop('api_key', '')
    d['masked_key'] = mask_api_key(raw)
    d['enabled'] = bool(d.get('enabled', 1))
    d['prompt_tokens_today'] = int(d.get('prompt_tokens_today') or 0)
    d['output_tokens_today'] = int(d.get('output_tokens_today') or 0)
    d['tokens_today'] = int(d.get('tokens_today') or 0)
    d['requests_today'] = int(d.get('requests_today') or 0)
    d['requests_total'] = int(d.get('requests_total') or d['requests_today'])
    d['total_tokens'] = int(d.get('total_tokens') or d['tokens_today'])
    d['cooldown_remaining_sec'] = _remaining_sec(d.get('cooldown_until'))
    now_iso = _now_iso()
    today = _utc_today()
    prov = str(d.get('provider') or '').lower()
    active_model = str(d.get('model') or '')
    m_usage = _load_model_usage(d.get('model_usage_json'))
    _normalize_model_usage_for_today(m_usage, today, now_iso)
    exhausted_set: set[str] = set()
    if d.get('exhausted_models_date') == today and d.get('exhausted_models_json'):
        try:
            ex = json.loads(d['exhausted_models_json'])
            if isinstance(ex, list):
                exhausted_set = {str(x) for x in ex}
        except Exception:
            pass

    ordered_models: List[str] = []
    for m in [active_model] + list(FREE_MODELS_BY_PROVIDER.get(prov, [])) + list(m_usage.keys()):
        if m and m not in ordered_models:
            ordered_models.append(m)

    model_states: List[Dict[str, Any]] = []
    ready_model_count = 0
    for m in ordered_models:
        st_rec = m_usage.get(m, {})
        is_rpd = _is_model_slot_rpd_exhausted(st_rec, m, exhausted_set, today)
        cd_iso = st_rec.get('cooldown_until')
        rem = _remaining_sec(cd_iso)
        if d.get('last_status') == 'invalid_key':
            st_name = 'invalid_key'
        elif is_rpd:
            st_name = 'quota_exhausted'
        else:
            st_name = str(st_rec.get('status') or 'ready')
            if st_name in ('rate_limited', 'error', 'cooldown') and cd_iso and rem == 0:
                st_name = 'ready'
        if d['enabled'] and d.get('last_status') != 'invalid_key' and st_name == 'ready' and rem == 0:
            ready_model_count += 1
        eff_lim, lim_src = _resolve_model_limit_info(prov, m, st_rec, d, today)
        model_states.append({
            'model': m,
            'is_active': m == active_model,
            'supports_vision': model_supports_vision(prov, m),
            'supports_text': True,
            'status': st_name,
            'cooldown_until': cd_iso if rem > 0 else None,
            'cooldown_remaining_sec': rem,
            'rpd_exhausted_date': today if is_rpd else st_rec.get('rpd_exhausted_date'),
            'requests_today': int(st_rec.get('requests_today') or 0) if st_rec.get('usage_date') in (None, today) else 0,
            'requests_total': int(st_rec.get('requests_total') or 0),
            'prompt_tokens_today': int(st_rec.get('prompt_tokens_today') or 0) if st_rec.get('usage_date') in (None, today) else 0,
            'output_tokens_today': int(st_rec.get('output_tokens_today') or 0) if st_rec.get('usage_date') in (None, today) else 0,
            'tokens_today': int(st_rec.get('tokens_today') or 0) if st_rec.get('usage_date') in (None, today) else 0,
            'total_tokens': int(st_rec.get('total_tokens') or 0),
            'model_daily_limit': eff_lim,
            'limit_source': lim_src,
            'header_limit_requests': st_rec.get('header_limit_requests'),
            'header_remaining_requests': st_rec.get('header_remaining_requests'),
            'header_limit_tokens': st_rec.get('header_limit_tokens'),
            'header_remaining_tokens': st_rec.get('header_remaining_tokens'),
            'header_updated_at': st_rec.get('header_updated_at'),
            'last_error': st_rec.get('last_error'),
        })

    active_ms = next((ms for ms in model_states if ms['model'] == active_model), None)
    if active_ms:
        d['effective_daily_limit'] = int(active_ms['model_daily_limit'])
        d['limit_source'] = str(active_ms['limit_source'])
    else:
        eff_lim, lim_src = _resolve_model_limit_info(prov, active_model, {}, d, today)
        d['effective_daily_limit'] = eff_lim
        d['limit_source'] = lim_src
    d['ready_model_count'] = ready_model_count
    d['total_model_count'] = len(model_states)
    d['model_states'] = model_states
    return d


def get_api_pool_status() -> Dict[str, Any]:
    items = list_api_keys_masked()
    ready_keys = 0
    cooldown_keys = 0
    exhausted_keys = 0
    invalid_keys = 0
    disabled_keys = 0
    req_today = 0
    req_total = 0
    p_tok_today = 0
    o_tok_today = 0
    t_tok_today = 0
    t_tok_all = 0
    per_model: Dict[str, Dict[str, Any]] = {}

    for k in items:
        st = str(k.get('last_status') or '')
        if st == 'invalid_key':
            invalid_keys += 1
        elif not k.get('enabled'):
            if st in AUTO_QUOTA_STATUSES:
                exhausted_keys += 1
            else:
                disabled_keys += 1
        elif st in ('rate_limited', 'cooldown') or (k.get('cooldown_remaining_sec') or 0) > 0:
            cooldown_keys += 1
        elif st in AUTO_QUOTA_STATUSES:
            exhausted_keys += 1
        elif st == 'ready':
            ready_keys += 1
        else:
            cooldown_keys += 1

        req_today += int(k.get('requests_today') or 0)
        req_total += int(k.get('requests_total') or 0)
        p_tok_today += int(k.get('prompt_tokens_today') or 0)
        o_tok_today += int(k.get('output_tokens_today') or 0)
        t_tok_today += int(k.get('tokens_today') or 0)
        t_tok_all += int(k.get('total_tokens') or 0)

        for ms in k.get('model_states') or []:
            if not (ms.get('requests_today') or ms.get('tokens_today') or ms.get('is_active') or ms.get('status') != 'ready'):
                continue
            mname = ms['model']
            agg = per_model.setdefault(
                mname,
                {
                    'model': mname,
                    'ready_keys': 0,
                    'cooldown_keys': 0,
                    'exhausted_keys': 0,
                    'requests_today': 0,
                    'tokens_today': 0,
                    'prompt_tokens_today': 0,
                    'output_tokens_today': 0,
                },
            )
            if k.get('enabled') and k.get('last_status') != 'invalid_key':
                if ms['status'] == 'ready':
                    agg['ready_keys'] += 1
                elif ms['status'] in ('rate_limited', 'cooldown', 'error'):
                    agg['cooldown_keys'] += 1
                else:
                    agg['exhausted_keys'] += 1
            agg['requests_today'] += int(ms.get('requests_today') or 0)
            agg['tokens_today'] += int(ms.get('tokens_today') or 0)
            agg['prompt_tokens_today'] += int(ms.get('prompt_tokens_today') or 0)
            agg['output_tokens_today'] += int(ms.get('output_tokens_today') or 0)

    next_active = None
    try:
        ordered = select_ordered_keys(is_image_only=False)
        if ordered:
            top = ordered[0]
            next_active = {
                'id': top['id'],
                'label': top['label'],
                'provider': top['provider'],
                'model': top['model'],
            }
    except Exception:
        pass

    return {
        'items': items,
        'summary': {
            'total_keys': len(items),
            'ready_keys': ready_keys,
            'cooldown_keys': cooldown_keys,
            'exhausted_keys': exhausted_keys,
            'invalid_keys': invalid_keys,
            'disabled_keys': disabled_keys,
            'requests_today': req_today,
            'requests_total': req_total,
            'prompt_tokens_today': p_tok_today,
            'output_tokens_today': o_tok_today,
            'total_tokens_today': t_tok_today,
            'total_tokens': t_tok_all,
            'next_active': next_active,
        },
        'per_model_summary': sorted(per_model.values(), key=lambda x: (-x['tokens_today'], -x['requests_today'], x['model'])),
        'recent_shifts': get_recent_shift_events(20),
    }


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
    lim_src = 'manual' if daily_request_limit is not None else 'default'

    with transaction(db):
        cur = db.execute(
            """
            INSERT INTO api_key_pool (
                provider, label, api_key, model, enabled, priority,
                daily_request_limit, limit_source, rpm_limit, requests_today, tokens_today,
                last_status, usage_date, created_at
            ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, 0, 0, 'ready', ?, ?)
            """,
            (
                prov,
                clean_label,
                clean_key,
                clean_model,
                int(priority),
                eff_rpd,
                lim_src,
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
    _ensure_key_pool_columns(db)
    allowed = {'label', 'model', 'enabled', 'priority', 'daily_request_limit', 'rpm_limit'}
    clean = {k: v for k, v in updates.items() if k in allowed and v is not None}
    if 'daily_request_limit' in clean:
        clean['limit_source'] = 'manual'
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
                    WHERE id = ? AND last_status IN ('quota_exhausted', 'exhausted', 'cooldown', 'rate_limited', 'error', 'disabled')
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


def reenable_all_keys(include_invalid: bool = False, exhausted_only: bool = False) -> Dict[str, Any]:
    """Clear quota/cooldown pauses across keys & model slots; preserve invalid unless requested."""
    db = get_db()
    _ensure_key_pool_columns(db)
    rows = db.execute('SELECT * FROM api_key_pool ORDER BY priority ASC, id ASC').fetchall()
    reenabled_keys = 0
    cleared_model_cooldowns = 0
    with _pool_lock:
        with transaction(db):
            for r in rows:
                status = str(r['last_status'] or '')
                if status == 'invalid_key' and not include_invalid:
                    continue
                if exhausted_only and status not in AUTO_QUOTA_STATUSES:
                    continue
                m_usage = _load_model_usage(r['model_usage_json'])
                m_changed = False
                for ms in m_usage.values():
                    if ms.get('status') != 'ready' or ms.get('cooldown_until') or ms.get('rpd_exhausted_date') or ms.get('limit_source') == 'observed_rpd':
                        ms['status'] = 'ready'
                        ms['cooldown_until'] = None
                        ms['rpd_exhausted_date'] = None
                        ms['last_error'] = None
                        if ms.get('limit_source') == 'observed_rpd':
                            ms['model_daily_limit'] = None
                            ms['limit_source'] = 'default'
                        cleared_model_cooldowns += 1
                        m_changed = True
                prov = str(r['provider'] or '')
                if r['auto_rotated_from']:
                    restored_model = PROVIDER_DEFAULTS.get(prov, {}).get('model') or r['model']
                else:
                    restored_model = r['model']
                is_manual_lim = (r['limit_source'] == 'manual')
                header_lim = r['limit_requests_header']
                if is_manual_lim and r['daily_request_limit']:
                    restored_rpd = int(r['daily_request_limit'])
                elif header_lim and int(header_lim) > 0:
                    restored_rpd = int(header_lim)
                else:
                    restored_rpd = get_default_rpd_for_model(prov, restored_model)
                needs_key_reset = (
                    (not bool(r['enabled']))
                    or status != 'ready'
                    or bool(r['cooldown_until'])
                    or bool(r['exhausted_models_json'])
                    or bool(r['auto_rotated_from'])
                    or (not is_manual_lim and not header_lim and int(r['daily_request_limit'] or 0) != restored_rpd)
                )
                if not needs_key_reset and not m_changed:
                    continue
                db.execute(
                    """
                    UPDATE api_key_pool
                    SET enabled = 1,
                        model = ?,
                        daily_request_limit = ?,
                        limit_source = CASE WHEN limit_source = 'manual' THEN 'manual' WHEN limit_requests_header IS NOT NULL AND limit_requests_header > 0 THEN 'header' ELSE 'default' END,
                        last_status = 'ready',
                        cooldown_until = NULL,
                        last_error = NULL,
                        exhausted_models_json = NULL,
                        exhausted_models_date = NULL,
                        model_usage_json = ?,
                        auto_rotated_from = NULL
                    WHERE id = ?
                    """,
                    (restored_model, restored_rpd, json.dumps(m_usage) if m_usage else None, r['id']),
                )
                if needs_key_reset:
                    reenabled_keys += 1
    if reenabled_keys > 0 or cleared_model_cooldowns > 0:
        record_shift_event(
            from_key='pool',
            from_model='all',
            reason=f'Manual re-enable ({reenabled_keys} key(s), {cleared_model_cooldowns} model slot(s) reset)',
            to_key='pool',
            to_model='ready',
            event_type='reset',
        )
    status_payload = get_api_pool_status()
    return {
        'reenabled_keys': reenabled_keys,
        'cleared_model_cooldowns': cleared_model_cooldowns,
        **status_payload,
    }


def reenable_quota_exhausted_keys() -> int:
    return int(reenable_all_keys(include_invalid=False, exhausted_only=True)['reenabled_keys'])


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


def _collect_key_model_slots_unlocked(
    *,
    is_image_only: bool = False,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Evaluate every compatible ``(key, model)`` slot independently for 2D rotation & availability."""
    cfg = get_ai_control_settings()
    order = list(cfg['provider_order'])
    if is_image_only or not cfg['smart_vision_routing']:
        order = ['gemini'] + [p for p in order if p != 'gemini']
    else:
        order = [p for p in order if p in ('groq', 'gemini', 'openrouter', 'cerebras', 'mistral', 'sambanova')]

    db = get_db()
    _ensure_key_pool_columns(db)
    now_dt = now_sl()
    now_iso = now_dt.isoformat(timespec='seconds')
    today = _utc_today()
    prov_filter = (provider or '').strip().lower() or None
    model_filter = (model or '').strip() or None

    rows = db.execute('SELECT * FROM api_key_pool WHERE enabled = 1 ORDER BY priority ASC, id ASC').fetchall()
    with _in_use_guard:
        in_use_snapshot = set(_in_use_key_ids)

    ready_slots: List[Dict[str, Any]] = []
    eligible_keys = 0
    eligible_slots = 0
    ready_slot_count = 0
    cooldown_slot_count = 0
    rpd_slot_count = 0
    next_ready_in_sec: Optional[int] = None
    next_ready_label: Optional[str] = None
    next_ready_model: Optional[str] = None

    prov_rank = {p: i for i, p in enumerate(order)}

    for r in rows:
        d = dict(r)
        if d.get('last_status') == 'invalid_key':
            continue
        prov = str(d.get('provider') or '').lower()
        if prov_filter and prov != prov_filter:
            continue
        compat_models = get_compatible_models_for_provider(
            prov,
            primary_model=str(d.get('model') or ''),
            is_image_only=is_image_only,
        )
        if model_filter:
            compat_models = [m for m in compat_models if m == model_filter]
        if not compat_models:
            continue
        eligible_keys += 1

        m_usage = _load_model_usage(d.get('model_usage_json'))
        _normalize_model_usage_for_today(m_usage, today, now_iso)
        ex_set: set[str] = set()
        if d.get('exhausted_models_date') == today and d.get('exhausted_models_json'):
            try:
                parsed = json.loads(d['exhausted_models_json'])
                if isinstance(parsed, list):
                    ex_set = {str(x) for x in parsed}
            except Exception:
                pass

        for slot_idx, m_name in enumerate(compat_models):
            eligible_slots += 1
            ms = m_usage.get(m_name, {})
            if _is_model_slot_rpd_exhausted(ms, m_name, ex_set, today):
                rpd_slot_count += 1
                continue
            # Check manual limit explicitly set on this key's primary model
            if (
                d.get('limit_source') == 'manual'
                and d.get('daily_request_limit')
                and m_name == str(d.get('model') or '')
                and int(ms.get('requests_today') or d.get('requests_today') or 0) >= int(d['daily_request_limit'])
            ):
                rpd_slot_count += 1
                continue

            cd_raw = ms.get('cooldown_until')
            # Legacy compatibility: if key-level cooldown_until exists without per-model entry, apply to active model only
            if not cd_raw and m_name == str(d.get('model') or '') and not ms:
                cd_raw = d.get('cooldown_until')
            cd_dt = parse_ts_to_sl(cd_raw) if cd_raw else None
            if cd_dt is not None and cd_dt > now_dt:
                wait_sec = max(1, int((cd_dt - now_dt).total_seconds()) + 1)
                cooldown_slot_count += 1
                if next_ready_in_sec is None or wait_sec < next_ready_in_sec:
                    next_ready_in_sec = wait_sec
                    next_ready_label = str(d.get('label') or f"Key #{d['id']}")
                    next_ready_model = m_name
                continue

            ready_slot_count += 1
            slot = dict(d)
            slot['model'] = m_name
            slot['slot_index'] = slot_idx
            slot['is_fallback_model'] = slot_idx > 0
            slot['model_requests_today'] = int(ms.get('requests_today') or 0) if ms.get('usage_date') in (None, today) else 0
            slot['_prov_rank'] = prov_rank.get(prov, 99)
            slot['_in_use'] = 1 if d['id'] in in_use_snapshot else 0
            ready_slots.append(slot)

    # Order: free keys first -> provider rank -> model tier (Model 1 across all keys before Model 2!) -> priority -> usage/id
    if cfg['rotation_mode'] == 'round_robin':
        ready_slots.sort(
            key=lambda x: (
                x['_in_use'],
                x['_prov_rank'],
                x['slot_index'],
                x['priority'],
                x['id'],
            )
        )
        # Rotate evenly across keys sharing the top (in_use, prov_rank, slot_index) bucket
        global _rr_cursor
        if len(ready_slots) > 1:
            top_bucket = (ready_slots[0]['_in_use'], ready_slots[0]['_prov_rank'], ready_slots[0]['slot_index'])
            bucket_len = sum(
                1 for x in ready_slots
                if (x['_in_use'], x['_prov_rank'], x['slot_index']) == top_bucket
            )
            if bucket_len > 1:
                shift = _rr_cursor % bucket_len
                head = ready_slots[:bucket_len]
                ready_slots = head[shift:] + head[:shift] + ready_slots[bucket_len:]
            _rr_cursor = (_rr_cursor + 1) % 1_000_000
    else:
        ready_slots.sort(
            key=lambda x: (
                x['_in_use'],
                x['_prov_rank'],
                x['slot_index'],
                x['priority'],
                x['model_requests_today'],
                x['id'],
            )
        )

    for s in ready_slots:
        s.pop('_prov_rank', None)
        s.pop('_in_use', None)

    avail = {
        'is_image_only': bool(is_image_only),
        'provider_filter': prov_filter,
        'model_filter': model_filter,
        'eligible_total': eligible_keys,
        'eligible_slots': eligible_slots,
        'ready_now': ready_slot_count,
        'in_short_cooldown': cooldown_slot_count,
        'rpd_exhausted': rpd_slot_count,
        'next_ready_in_sec': next_ready_in_sec,
        'next_ready_label': next_ready_label,
        'next_ready_model': next_ready_model,
    }
    return ready_slots, avail


def select_ordered_key_model_slots(
    *,
    is_image_only: bool = False,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return ordered list of ready ``(key, model)`` slots for 2D intra-key & cross-key failover."""
    with _pool_lock:
        bootstrap_keys_from_env()
        _reset_stale_daily_counters()
        slots, _ = _collect_key_model_slots_unlocked(
            is_image_only=is_image_only,
            provider=provider,
            model=model,
        )
        return slots


def select_ordered_keys(is_image_only: bool = False) -> List[Dict[str, Any]]:
    """Return one best ready slot per eligible key (backward-compatible API)."""
    with _pool_lock:
        bootstrap_keys_from_env()
        _reset_stale_daily_counters()
        slots, _ = _collect_key_model_slots_unlocked(is_image_only=is_image_only)
        seen_ids: set[int] = set()
        out: List[Dict[str, Any]] = []
        for s in slots:
            kid = int(s['id'])
            if kid in seen_ids:
                continue
            seen_ids.add(kid)
            out.append(s)
        return out


def get_pool_availability(
    *,
    task: str = 'tier3',
    is_image_only: bool = False,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Filter-matched pool readiness summary counting real ready ``(key, model)`` slots."""
    with _pool_lock:
        bootstrap_keys_from_env()
        _reset_stale_daily_counters()
        _, avail = _collect_key_model_slots_unlocked(
            is_image_only=is_image_only,
            provider=provider,
            model=model,
        )
        avail['task'] = task
        return avail


def _parse_int_header(headers: Dict[str, Any], key: str) -> Optional[int]:
    for k, v in headers.items():
        if k.lower() == key.lower():
            try:
                return int(str(v).strip())
            except Exception:
                return None
    return None


def _parse_reset_seconds(headers: Dict[str, Any], error_msg: str = '', default_sec: int = 65) -> int:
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
    return default_sec


def get_soonest_cooldown_info(is_image_only: bool = False) -> Optional[Dict[str, Any]]:
    avail = get_pool_availability(is_image_only=is_image_only)
    wait_sec = avail.get('next_ready_in_sec')
    if wait_sec is None:
        return None
    return {
        'id': None,
        'provider': avail.get('provider_filter'),
        'label': avail.get('next_ready_label'),
        'model': avail.get('next_ready_model'),
        'wait_seconds': int(wait_sec),
    }


def record_key_success(
    key_id: int,
    tokens_used: int = 0,
    headers: Optional[Dict[str, Any]] = None,
    *,
    model: Optional[str] = None,
    prompt_tokens: int = 0,
    output_tokens: int = 0,
) -> None:
    db = get_db()
    _ensure_key_pool_columns(db)
    key_row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if key_row is None:
        return
    now_iso = _now_iso()
    today = _utc_today()
    used_model = (model or key_row['model'] or '').strip()
    p_tok = max(0, int(prompt_tokens or 0))
    o_tok = max(0, int(output_tokens or 0))
    t_tok = max(0, int(tokens_used or 0))
    if t_tok <= 0 and (p_tok > 0 or o_tok > 0):
        t_tok = p_tok + o_tok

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
        wait_secs = min(120, max(5, _parse_reset_seconds(tok_hdrs, default_sec=45) if tok_hdrs else 45))
        new_status = 'rate_limited'
        new_err = f'Proactive TPM pacing ({rem_tok} tok remaining)'
        cooldown_until = (now_sl() + timedelta(seconds=wait_secs)).isoformat(timespec='seconds')

    with _pool_lock:
        m_usage = _load_model_usage(key_row['model_usage_json'])
        _normalize_model_usage_for_today(m_usage, today, now_iso)
        ms = m_usage.setdefault(used_model, {})
        if ms.get('usage_date') != today:
            ms['requests_today'] = 0
            ms['prompt_tokens_today'] = 0
            ms['output_tokens_today'] = 0
            ms['tokens_today'] = 0
            ms['usage_date'] = today
        ms['requests_today'] = int(ms.get('requests_today') or 0) + 1
        ms['requests_total'] = int(ms.get('requests_total') or 0) + 1
        ms['prompt_tokens_today'] = int(ms.get('prompt_tokens_today') or 0) + p_tok
        ms['output_tokens_today'] = int(ms.get('output_tokens_today') or 0) + o_tok
        ms['tokens_today'] = int(ms.get('tokens_today') or 0) + t_tok
        ms['total_tokens'] = int(ms.get('total_tokens') or 0) + t_tok
        ms['status'] = new_status
        ms['cooldown_until'] = cooldown_until
        ms['last_error'] = new_err
        ms['last_used_at'] = now_iso
        if lim_req is not None and lim_req > 0:
            ms['header_limit_requests'] = int(lim_req)
            ms['model_daily_limit'] = int(lim_req)
            ms['limit_source'] = 'header'
            ms['header_updated_at'] = now_iso
        if rem_req is not None:
            ms['header_remaining_requests'] = int(rem_req)
            ms['header_updated_at'] = now_iso
        if lim_tok is not None and lim_tok > 0:
            ms['header_limit_tokens'] = int(lim_tok)
            ms['header_updated_at'] = now_iso
        if rem_tok is not None:
            ms['header_remaining_tokens'] = int(rem_tok)
            ms['header_updated_at'] = now_iso
        if rem_req == 0:
            ms['rpd_exhausted_date'] = today
            ms['status'] = 'quota_exhausted'
            ms['cooldown_until'] = None

        # Only reflect active model's cooldown on key row for backward-compatible UI/test status;
        # sibling models remain independently selectable in _collect_key_model_slots_unlocked()!
        is_active_model = used_model == str(key_row['model'] or '')
        key_status = new_status if is_active_model else str(key_row['last_status'] or 'ready')
        key_err = new_err if is_active_model else key_row['last_error']
        key_cd = cooldown_until if is_active_model else key_row['cooldown_until']

        with transaction(db):
            db.execute(
                """
                UPDATE api_key_pool
                SET requests_today = requests_today + 1,
                    requests_total = COALESCE(requests_total, 0) + 1,
                    prompt_tokens_today = COALESCE(prompt_tokens_today, 0) + ?,
                    output_tokens_today = COALESCE(output_tokens_today, 0) + ?,
                    tokens_today = tokens_today + ?,
                    total_tokens = COALESCE(total_tokens, 0) + ?,
                    model_usage_json = ?,
                    remaining_requests_header = CASE WHEN ? THEN COALESCE(?, remaining_requests_header) ELSE remaining_requests_header END,
                    remaining_tokens_header = CASE WHEN ? THEN COALESCE(?, remaining_tokens_header) ELSE remaining_tokens_header END,
                    limit_requests_header = CASE WHEN ? THEN COALESCE(?, limit_requests_header) ELSE limit_requests_header END,
                    limit_tokens_header = CASE WHEN ? THEN COALESCE(?, limit_tokens_header) ELSE limit_tokens_header END,
                    daily_request_limit = CASE
                        WHEN ? AND ? IS NOT NULL AND ? > 0 THEN ?
                        ELSE daily_request_limit
                    END,
                    limit_source = CASE
                        WHEN ? AND ? IS NOT NULL AND ? > 0 THEN 'header'
                        ELSE limit_source
                    END,
                    last_status = ?,
                    last_error = ?,
                    cooldown_until = ?,
                    last_used_at = ?,
                    usage_date = ?
                WHERE id = ?
                """,
                (
                    p_tok,
                    o_tok,
                    t_tok,
                    t_tok,
                    json.dumps(m_usage),
                    1 if is_active_model else 0,
                    rem_req,
                    1 if is_active_model else 0,
                    rem_tok,
                    1 if is_active_model else 0,
                    lim_req,
                    1 if is_active_model else 0,
                    lim_tok,
                    1 if is_active_model else 0,
                    lim_req,
                    lim_req,
                    lim_req,
                    1 if is_active_model else 0,
                    lim_req,
                    lim_req,
                    key_status,
                    key_err,
                    key_cd,
                    now_iso,
                    today,
                    key_id,
                ),
            )
            if rem_req == 0:
                prov = str(key_row['provider'] or '').lower()
                free_models = FREE_MODELS_BY_PROVIDER.get(prov, [])
                ex_list: List[str] = []
                if key_row['exhausted_models_date'] == today and key_row['exhausted_models_json']:
                    try:
                        parsed = json.loads(key_row['exhausted_models_json'])
                        if isinstance(parsed, list):
                            ex_list = [str(x) for x in parsed]
                    except Exception:
                        pass
                if used_model and used_model not in ex_list:
                    ex_list.append(used_model)
                db.execute(
                    'UPDATE api_key_pool SET exhausted_models_json = ?, exhausted_models_date = ? WHERE id = ?',
                    (json.dumps(ex_list), today, key_id),
                )
                if not any(m not in ex_list for m in free_models):
                    db.execute(
                        """
                        UPDATE api_key_pool
                        SET enabled = 0,
                            last_status = 'quota_exhausted',
                            cooldown_until = NULL,
                            last_error = ?
                        WHERE id = ?
                        """,
                        (f'All models hit header daily limit @ {now_iso}', key_id),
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
    m_usage = _load_model_usage(row['model_usage_json'])
    _normalize_model_usage_for_today(m_usage, today, _now_iso())
    ms_ex = m_usage.setdefault(exhausted_model, {})
    ms_ex['status'] = 'quota_exhausted'
    ms_ex['rpd_exhausted_date'] = today
    ms_ex['cooldown_until'] = None
    if ms_ex.get('limit_source') != 'header' and int(ms_ex.get('requests_today') or 0) > 0:
        ms_ex['model_daily_limit'] = int(ms_ex['requests_today'])
        ms_ex['limit_source'] = 'observed_rpd'
    ms_ex['last_error'] = (error_msg or 'Daily quota exhausted')[:160]
    with _pool_lock:
        with transaction(db):
            db.execute(
                """
                UPDATE api_key_pool
                SET model = ?,
                    daily_request_limit = CASE WHEN limit_source = 'manual' THEN daily_request_limit ELSE ? END,
                    limit_source = CASE WHEN limit_source = 'manual' THEN 'manual' ELSE 'default' END,
                    exhausted_models_json = ?,
                    exhausted_models_date = ?,
                    model_usage_json = ?,
                    auto_rotated_from = ?,
                    last_status = 'ready',
                    cooldown_until = NULL,
                    last_error = ?
                WHERE id = ?
                """,
                (next_model, new_rpd, json.dumps(exhausted_list), today, json.dumps(m_usage), exhausted_model, note[:240], key_id),
            )
    record_shift_event(
        from_key=str(row['label']),
        from_model=exhausted_model,
        reason=f'RPD exhausted ({status_code or "quota"})',
        to_key=str(row['label']),
        to_model=next_model,
        event_type='model_shift',
    )
    return next_model


def _is_hard_quota_exhausted(error_text: str, key_row: Optional[Any] = None, headers: Optional[Dict[str, Any]] = None) -> bool:
    """Strictly detect true daily quota (RPD) exhaustion — NEVER clamp on stale key caps or RPM bursts."""
    hdrs = headers or {}
    rem_req = _parse_int_header(hdrs, 'x-ratelimit-remaining-requests')
    if rem_req is not None and rem_req > 0:
        # Provider explicitly confirms daily requests remain (so 429 is TPM/RPM burst, NOT RPD!)
        return False
    low = (error_text or '').lower()
    is_per_minute = any(
        k in low for k in ('tokens per minute', 'tpm', 'rpm', 'requests per minute', 'perminute', 'per_minute', 'try again in')
    )
    if is_per_minute and not any(d in low for d in ('perday', 'per_day', 'per day', 'requests per day', 'generaterequestsperday')):
        return False
    if rem_req is not None and rem_req == 0:
        return True
    if any(
        k in low
        for k in (
            'generaterequestsperdayperprojectpermodel',
            'generaterequestsperday',
            'exceeded your current quota',
            'check your plan and billing',
            'per day',
            'perday',
            'per_day',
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
    model: Optional[str] = None,
    ticker: Optional[str] = None,
    report_id: Optional[str] = None,
    period_label: Optional[str] = None,
    log_error: bool = True,
) -> None:
    db = get_db()
    _ensure_key_pool_columns(db)
    now = now_sl()
    now_iso = now.isoformat(timespec='seconds')
    low = (error_msg or '').lower()
    hdrs = headers or {}
    key_row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if key_row is None:
        return
    used_model = (model or key_row['model'] or '').strip()
    enabled_val = int(key_row['enabled'])
    stored_error = error_msg[:240]
    m_usage = _load_model_usage(key_row['model_usage_json'])
    _expire_model_cooldowns(m_usage, now_iso)
    ms = m_usage.setdefault(used_model, {})

    shifted_to_model: Optional[str] = None
    if status_code in (401, 403) or 'api_key_invalid' in low or 'invalid api key' in low or 'unauthorized' in low:
        new_status = 'invalid_key'
        cooldown_until = None
        ms['status'] = 'invalid_key'
        ms['cooldown_until'] = None
        ms['last_error'] = stored_error
        record_shift_event(from_key=str(key_row['label']), from_model=used_model, reason='Invalid key (401/403)', event_type='invalid')
    elif _is_hard_quota_exhausted(error_msg, key_row, hdrs):
        # 2D isolation: mark ONLY (key, model) exhausted for TODAY (never overwrite key-wide daily_request_limit!)
        today = _utc_today()
        ms['status'] = 'quota_exhausted'
        ms['rpd_exhausted_date'] = today
        ms['usage_date'] = today
        ms['cooldown_until'] = None
        if ms.get('limit_source') != 'header':
            obs_req = int(ms.get('requests_today') or 0)
            if obs_req > 0:
                ms['model_daily_limit'] = obs_req
            ms['limit_source'] = 'observed_rpd'
        ms['last_error'] = f'[{now_iso}] {error_msg}'[:200]
        prov = str(key_row['provider'] or '').lower()
        ex_list: List[str] = []
        if key_row['exhausted_models_date'] == today and key_row['exhausted_models_json']:
            try:
                parsed = json.loads(key_row['exhausted_models_json'])
                if isinstance(parsed, list):
                    ex_list = [str(x) for x in parsed]
            except Exception:
                pass
        if used_model and used_model not in ex_list:
            ex_list.append(used_model)
        alt_model = next((m for m in FREE_MODELS_BY_PROVIDER.get(prov, []) if m not in ex_list), None)
        if alt_model:
            # Keep key enabled & healthy on fallback model (horizontal+vertical 2D isolation!)
            shifted_to_model = alt_model
            new_status = 'ready'
            enabled_val = 1
            cooldown_until = None
            stored_error = f'Shifted {used_model} → {alt_model} (daily quota on {used_model})'[:240]
            new_rpd = get_default_rpd_for_model(prov, alt_model)
            with _pool_lock:
                with transaction(db):
                    db.execute(
                        """
                        UPDATE api_key_pool
                        SET enabled = 1,
                            model = ?,
                            daily_request_limit = CASE WHEN limit_source = 'manual' THEN daily_request_limit ELSE ? END,
                            limit_source = CASE WHEN limit_source = 'manual' THEN 'manual' ELSE 'default' END,
                            exhausted_models_json = ?,
                            exhausted_models_date = ?,
                            model_usage_json = ?,
                            auto_rotated_from = ?,
                            last_status = 'ready',
                            last_error = ?,
                            cooldown_until = NULL,
                            last_used_at = ?
                        WHERE id = ?
                        """,
                        (alt_model, new_rpd, json.dumps(ex_list), today, json.dumps(m_usage), used_model, stored_error, now_iso, key_id),
                    )
            record_shift_event(
                from_key=str(key_row['label']),
                from_model=used_model,
                reason=f'RPD exhausted ({status_code or 429})',
                to_key=str(key_row['label']),
                to_model=alt_model,
                event_type='model_shift',
            )
            return
        new_status = 'quota_exhausted'
        enabled_val = 0
        cooldown_until = None
        stored_error = f'[{now_iso}] {error_msg}'[:240]
        with transaction(db):
            db.execute(
                'UPDATE api_key_pool SET exhausted_models_json = ?, exhausted_models_date = ? WHERE id = ?',
                (json.dumps(ex_list), today, key_id),
            )
        record_shift_event(from_key=str(key_row['label']), from_model=used_model, reason='All models quota exhausted', event_type='exhausted')
    elif status_code == 413 or '413' in low or 'too large' in low or 'payload too large' in low:
        new_status = 'ready'
        cooldown_until = None
    elif 'non-json' in low or 'returned non-json' in low:
        new_status = 'rate_limited'
        cooldown_until = (now + timedelta(seconds=10)).isoformat(timespec='seconds')
        ms['status'] = 'rate_limited'
        ms['cooldown_until'] = cooldown_until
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
        cooldown_until = (now + timedelta(seconds=20)).isoformat(timespec='seconds')
        ms['status'] = 'rate_limited'
        ms['cooldown_until'] = cooldown_until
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
        cooldown_until = (now + timedelta(seconds=15)).isoformat(timespec='seconds')
        ms['status'] = 'error'
        ms['cooldown_until'] = cooldown_until
    elif status_code == 429 or '429' in low or 'quota' in low or 'rate' in low or 'resource_exhausted' in low:
        new_status = 'rate_limited'
        if is_rpm_rate_limit_error(error_msg, hdrs):
            secs = min(90, max(20, _parse_reset_seconds(hdrs, error_msg, default_sec=20)))
        else:
            secs = max(60, _parse_reset_seconds(hdrs, error_msg, default_sec=65))
        cooldown_until = (now + timedelta(seconds=secs)).isoformat(timespec='seconds')
        ms['status'] = 'rate_limited'
        ms['cooldown_until'] = cooldown_until
        ms['last_error'] = stored_error
        record_shift_event(
            from_key=str(key_row['label']),
            from_model=used_model,
            reason=f'429 RPM ({secs}s cooldown)',
            to_key='next ready key',
            event_type='key_shift',
        )
    else:
        new_status = 'error'
        cooldown_until = (now + timedelta(seconds=15)).isoformat(timespec='seconds')
        ms['status'] = 'error'
        ms['cooldown_until'] = cooldown_until

    is_active_model = used_model == str(key_row['model'] or '')
    is_key_wide = new_status in ('invalid_key', 'quota_exhausted')
    row_status = new_status if (is_active_model or is_key_wide) else str(key_row['last_status'] or 'ready')
    row_err = stored_error if (is_active_model or is_key_wide) else key_row['last_error']
    row_cd = cooldown_until if (is_active_model or is_key_wide) else key_row['cooldown_until']

    with _pool_lock:
        with transaction(db):
            db.execute(
                """
                UPDATE api_key_pool
                SET enabled = ?,
                    last_status = ?,
                    last_error = ?,
                    cooldown_until = ?,
                    model_usage_json = ?,
                    last_used_at = ?
                WHERE id = ?
                """,
                (enabled_val, row_status, row_err, row_cd, json.dumps(m_usage), now_iso, key_id),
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
            p_tok, o_tok, toks = extract_token_usage(j, 'gemini', fallback_prompt_chars=12, fallback_output_chars=2)
            return {
                'id': key_id,
                'ok': True,
                'status_code': resp.status_code,
                'prompt_tokens': p_tok,
                'output_tokens': o_tok,
                'tokens_used': toks or 5,
                'headers': dict(resp.headers),
                'error': None,
                'cal_rpd': None,
                'resolved_model': cand_model,
            }

        rj = resp.json()
        p_tok, o_tok, toks = extract_token_usage(rj, prov, fallback_prompt_chars=12, fallback_output_chars=2)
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
            'prompt_tokens': p_tok,
            'output_tokens': o_tok,
            'tokens_used': toks or 5,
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
    lat_ms = probe.get('latency_ms')
    if probe['ok']:
        record_key_success(
            key_id,
            tokens_used=int(probe.get('tokens_used') or 5),
            headers=probe.get('headers') or {},
            model=probe.get('resolved_model'),
            prompt_tokens=int(probe.get('prompt_tokens') or 0),
            output_tokens=int(probe.get('output_tokens') or 0),
        )
        row_before = db.execute('SELECT provider, model FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
        resolved_model = probe.get('resolved_model')
        with transaction(db):
            if resolved_model and row_before is not None and resolved_model != row_before['model']:
                new_rpd = probe.get('cal_rpd') if probe.get('cal_rpd') is not None else get_default_rpd_for_model(str(row_before['provider']), str(resolved_model))
                db.execute(
                    'UPDATE api_key_pool SET model = ?, daily_request_limit = ?, auto_rotated_from = NULL, last_tested_at = ?, last_latency_ms = ? WHERE id = ?',
                    (str(resolved_model), int(new_rpd), now_iso, lat_ms, key_id),
                )
            elif probe.get('cal_rpd') is not None:
                db.execute(
                    'UPDATE api_key_pool SET daily_request_limit = ?, last_tested_at = ?, last_latency_ms = ? WHERE id = ?',
                    (int(probe['cal_rpd']), now_iso, lat_ms, key_id),
                )
            else:
                db.execute('UPDATE api_key_pool SET last_tested_at = ?, last_latency_ms = ? WHERE id = ?', (now_iso, lat_ms, key_id))
            db.execute(
                "UPDATE api_key_pool SET last_error = NULL WHERE id = ? AND last_status = 'ready'",
                (key_id,),
            )
        updated = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
        return {'ok': True, 'key': _serialize_key_row(updated), 'last_error': None, 'latency_ms': lat_ms}

    last_err = str(probe.get('error') or 'Unknown error')[:240]
    record_key_error(key_id, probe.get('status_code'), last_err, probe.get('headers') or {}, model=probe.get('resolved_model'), log_error=log_error)
    with transaction(db):
        db.execute('UPDATE api_key_pool SET last_tested_at = ?, last_latency_ms = ? WHERE id = ?', (now_iso, lat_ms, key_id))
    updated = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    return {'ok': False, 'key': _serialize_key_row(updated), 'error': last_err, 'last_error': last_err, 'latency_ms': lat_ms}


def test_api_key(key_id: int) -> Dict[str, Any]:
    db = get_db()
    _ensure_key_pool_columns(db)
    row = db.execute('SELECT * FROM api_key_pool WHERE id = ?', (key_id,)).fetchone()
    if row is None:
        raise ValueError(f'Key {key_id} not found')
    t0 = time.monotonic()
    probe = _probe_key_http(dict(row))
    probe['latency_ms'] = int((time.monotonic() - t0) * 1000)
    return _apply_probe_result(db, probe, log_error=True)


def enable_and_verify_all_keys(
    include_manual: bool = True,
    exhausted_only: bool = False,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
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
    def _timed_probe(tgt: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.monotonic()
        res = _probe_key_http(tgt)
        res['latency_ms'] = int((time.monotonic() - t0) * 1000)
        return res

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = []
        for idx, t in enumerate(targets):
            if idx > 0:
                time.sleep(0.15)
            futures.append((t, executor.submit(_timed_probe, t)))
        probes: List[Dict[str, Any]] = []
        for done_idx, (t, f) in enumerate(futures, 1):
            p = f.result()
            probes.append(p)
            if progress_cb:
                try:
                    progress_cb(done_idx, len(targets), str(t.get('label') or f"Key #{t['id']}"))
                except Exception:
                    pass

    results: List[Dict[str, Any]] = []
    ready_count = 0
    exhausted_count = 0
    invalid_count = 0
    error_count = 0

    for probe in probes:
        outcome = _apply_probe_result(db, probe, log_error=False)
        key_data = outcome['key']
        final_status = str(key_data.get('last_status') or '')
        if outcome['ok'] and final_status == 'ready':
            ready_count += 1
        elif final_status in ('quota_exhausted', 'rate_limited', 'exhausted', 'cooldown'):
            exhausted_count += 1
        elif final_status == 'invalid_key':
            invalid_count += 1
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
            'latency_ms': outcome.get('latency_ms'),
            'daily_request_limit': key_data.get('daily_request_limit'),
            'key': key_data,
        })

    pool_status = get_api_pool_status()
    return {
        'total_checked': len(results),
        'ready_count': ready_count,
        'exhausted_count': exhausted_count,
        'invalid_count': invalid_count,
        'error_count': error_count,
        'results': results,
        'items': pool_status['items'],
        'summary': pool_status['summary'],
        'recent_shifts': pool_status['recent_shifts'],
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
