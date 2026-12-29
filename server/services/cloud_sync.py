"""Production Cloud Sync service: local SQLite -> Supabase PostgREST.

Reuses scripts/push_to_cloud.py allowlists and row transformers so forbidden
tables, local paths, and tracking-only columns never leak to Supabase.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import httpx

from scripts import push_to_cloud as ptc
from ..db.connection import get_db, transaction
from ..utils.time_utils import normalize_ts_to_sl, now_sl_iso, parse_ts_to_sl

logger = logging.getLogger(__name__)

# Local-only sync tracking tables (have updated_at, last_synced_at, sync_status)
TRACKED_TABLES: Tuple[str, ...] = (
    'companies',
    'reports',
    'computed_ratios',
    'merged_fundamentals',
    'scores',
    'sector_benchmarks',
    'macro_official_indicators',
    'macro_regime_snapshots',
    'calibration',
    'announcements',
    'report_qualitative_scans',
)

# Tables selectable in UI (includes prices & derived tables without per-row sync_status)
SYNCABLE_TABLES: Tuple[str, ...] = ptc.FULL_SYNC_ORDER
SYNCABLE_TABLE_SET: Set[str] = set(SYNCABLE_TABLES)

# Maps Supabase table name -> (local SQLite table, primary key column, ticker column or None)
LOCAL_META: Dict[str, Tuple[str, str, Optional[str]]] = {
    'companies': ('companies', 'symbol', 'symbol'),
    'reports': ('reports', 'id', 'symbol'),
    'computed_ratios': ('computed_ratios', 'symbol', 'symbol'),
    'merged_fundamentals': ('merged_fundamentals', 'std_symbol', 'std_symbol'),
    'scores': ('scores', 'symbol', 'symbol'),
    'sector_benchmarks': ('sector_benchmarks', 'sector', None),
    'macro_official_indicators': ('macro_official_indicators', 'indicator_key', None),
    'macro_regime_snapshots': ('macro_regime_snapshots', 'id', None),
    'macro_event_overlays': ('macro_event_overlays', 'id', None),
    'calibration': ('calibration', 'id', None),
    'announcements': ('announcements', 'id', 'symbol'),
    'report_qualitative_scans': ('report_qualitative_scans', 'id', 'ticker'),
}

# Local-only tracking columns stripped from EVERY outbound Supabase payload
LOCAL_TRACKING_COLS = frozenset({'sync_status', 'last_synced_at', 'updated_at'})

# Natural UNIQUE keys in Supabase that differ from the local SQLite primary key (`id`).
# Note: `public.reports.id` and `public.report_qualitative_scans.id` have NO DB defaults,
# so `id` MUST remain on POST inserts, while PATCH updates omit `id` to preserve remote PKs.
NATURAL_KEY_COLS: Dict[str, Tuple[str, ...]] = {
    'reports': ('symbol', 'fiscal_year', 'period', 'level'),
    'report_qualitative_scans': ('report_id',),
}


def _conflict_cols_for_table(sb_table: str) -> str:
    nat_cols = NATURAL_KEY_COLS.get(sb_table)
    if nat_cols:
        return ','.join(nat_cols)
    return ptc.TABLE_CONFLICT_KEYS[sb_table]


def _is_conflict_409(err_msg: str) -> bool:
    if not err_msg:
        return False
    return 'HTTP 409' in err_msg or '23505' in err_msg


def _natural_key_tuple(sb_table: str, row: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
    nat_cols = NATURAL_KEY_COLS.get(sb_table)
    if not nat_cols:
        return None
    vals = tuple(row.get(col) for col in nat_cols)
    if any(v is None for v in vals):
        return None
    return vals


def _dedupe_batch_by_natural_key(
    sb_table: str,
    batch: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[Tuple[Any, ...], List[Dict[str, Any]]]]:
    """Keep the last row per natural UNIQUE key inside a single batch.

    Prevents PostgreSQL `ON CONFLICT DO UPDATE command cannot affect row a second time`.
    Returns (deduped_batch, superseded_rows_by_key).
    """
    if sb_table not in NATURAL_KEY_COLS or len(batch) <= 1:
        return batch, {}

    deduped: List[Dict[str, Any]] = []
    pos_by_key: Dict[Tuple[Any, ...], int] = {}
    superseded: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}

    for row in batch:
        key = _natural_key_tuple(sb_table, row)
        if key is None:
            deduped.append(row)
            continue
        if key in pos_by_key:
            prev_idx = pos_by_key[key]
            superseded.setdefault(key, []).append(deduped[prev_idx])
            deduped[prev_idx] = row
        else:
            pos_by_key[key] = len(deduped)
            deduped.append(row)

    return deduped, superseded


def _utc_now() -> str:
    return now_sl_iso()


def _get_supabase_creds() -> Tuple[str, str]:
    env = ptc.load_dotenv_silent(Path.cwd() / '.env')
    url = (os.environ.get('SUPABASE_URL') or env.get('SUPABASE_URL') or '').strip().rstrip('/')
    key = (
        os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
        or env.get('SUPABASE_SERVICE_ROLE_KEY')
        or ''
    ).strip()
    return url, key


def _table_exists(db: sqlite3.Connection, table_name: str) -> bool:
    if table_name not in LOCAL_META and table_name not in ('prices', 'technical_signals', 'sync_logs'):
        return False
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        is not None
    )


_table_cols_cache: Dict[Tuple[str, str], Set[str]] = {}


def invalidate_table_cols_cache() -> None:
    _table_cols_cache.clear()


def _db_cache_key(db: sqlite3.Connection) -> str:
    try:
        row = db.execute('PRAGMA database_list').fetchone()
        if row and row[2]:
            return str(row[2])
    except sqlite3.Error:
        pass
    return f'mem:{id(db)}'


def _table_cols(db: sqlite3.Connection, table_name: str) -> Set[str]:
    if table_name not in LOCAL_META:
        return set()
    cache_key = (_db_cache_key(db), table_name)
    cached = _table_cols_cache.get(cache_key)
    if cached is not None:
        return cached
    cols = {r[1] for r in db.execute(f'PRAGMA table_info([{table_name}])').fetchall()}
    if cols:
        _table_cols_cache[cache_key] = cols
    return cols


def mark_sync_pending(
    db: sqlite3.Connection,
    table_name: str,
    where_col: str,
    where_val: Any,
) -> None:
    """Safely mark a modified local row as pending cloud sync (allowlisted table/col)."""
    if table_name not in LOCAL_META:
        return
    cols = _table_cols(db, table_name)
    if 'sync_status' not in cols or where_col not in cols:
        return
    now_iso = _utc_now()
    db.execute(
        f"UPDATE [{table_name}] SET sync_status = 'pending', updated_at = ? WHERE [{where_col}] = ?",
        (now_iso, where_val),
    )


def validate_tables(tables: Optional[Sequence[str]]) -> List[str]:
    if not tables:
        return [t for t in SYNCABLE_TABLES if t not in ('prices_daily', 'price_monthly', 'optimizer_inputs', 'technical_signals_latest')]
    out: List[str] = []
    for t in tables:
        clean = str(t).strip()
        if clean in ptc.FORBIDDEN_TABLES:
            raise ValueError(f'Forbidden table: {clean}')
        if clean not in SYNCABLE_TABLE_SET:
            raise ValueError(f'Unsupported sync table: {clean}')
        if clean not in out:
            out.append(clean)
    return out


def strip_tracking_cols(row: Dict[str, Any], table_name: str) -> Dict[str, Any]:
    out = dict(row)
    for col in LOCAL_TRACKING_COLS:
        # Keep companies.last_synced_at ONLY if it's part of existing Supabase schema
        if table_name == 'companies' and col == 'last_synced_at':
            continue
        out.pop(col, None)
    return out


def _get_row_sync_map(db: sqlite3.Connection, local_table: str, pk_col: str) -> Dict[str, str]:
    cols = _table_cols(db, local_table)
    if 'sync_status' not in cols:
        return {}
    rows = db.execute(f'SELECT [{pk_col}], sync_status FROM [{local_table}]').fetchall()
    return {str(r[0]): str(r[1] or 'synced') for r in rows}


def _extract_table_rows(
    db: sqlite3.Connection,
    sb_table: str,
    daily_cache: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    extractors: Dict[str, Callable[[sqlite3.Connection], List[Dict[str, Any]]]] = {
        'companies': ptc.extract_companies,
        'reports': ptc.extract_reports,
        'computed_ratios': ptc.extract_computed_ratios,
        'merged_fundamentals': ptc.extract_merged_fundamentals,
        'scores': ptc.extract_scores,
        'sector_benchmarks': ptc.extract_sector_benchmarks,
        'macro_official_indicators': ptc.extract_macro_official_indicators,
        'macro_regime_snapshots': ptc.extract_macro_regime_snapshots,
        'macro_event_overlays': ptc.extract_macro_event_overlays,
        'calibration': ptc.extract_calibration,
        'announcements': ptc.extract_announcements,
        'report_qualitative_scans': ptc.extract_report_qualitative_scans,
        'prices_daily': ptc.extract_prices_daily,
        'technical_signals_latest': ptc.extract_technical_signals_latest,
    }

    def _get_daily() -> List[Dict[str, Any]]:
        if daily_cache is not None and 'prices_daily' in daily_cache:
            return daily_cache['prices_daily']
        rows = ptc.extract_prices_daily(db)
        if daily_cache is not None:
            daily_cache['prices_daily'] = rows
        return rows

    if sb_table == 'prices_daily':
        return _get_daily()
    if sb_table == 'price_monthly':
        return ptc.compute_price_monthly(_get_daily())
    if sb_table == 'optimizer_inputs':
        return ptc.compute_optimizer_inputs(_get_daily())
    fn = extractors.get(sb_table)
    if fn is None:
        return []
    return fn(db)


def _select_rows_for_sync(
    db: sqlite3.Connection,
    sb_table: str,
    *,
    scope: str = 'all_pending',
    tickers: Optional[Sequence[str]] = None,
    verified_only: bool = True,
    daily_cache: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Return (rows_to_send, skipped_count) for a given Supabase table."""
    ticker_set = {str(t).strip().upper() for t in (tickers or ()) if str(t).strip()}
    raw_rows = _extract_table_rows(db, sb_table, daily_cache=daily_cache)
    skipped = 0

    meta = LOCAL_META.get(sb_table)
    sync_map: Dict[str, str] = {}
    pk_col = meta[1] if meta else ''
    ticker_col = meta[2] if meta else None
    if meta:
        sync_map = _get_row_sync_map(db, meta[0], pk_col)

    # Precompute report verification map per symbol when enforcing verified_only on scores
    unverified_only_symbols: Set[str] = set()
    if sb_table == 'scores' and verified_only and _table_exists(db, 'reports'):
        rep_rows = db.execute(
            """
            SELECT symbol,
                   SUM(CASE WHEN status = 'valid' AND extraction_status = 'auto_verified' THEN 1 ELSE 0 END) AS verified_cnt,
                   COUNT(*) AS total_cnt
            FROM reports
            GROUP BY symbol
            """
        ).fetchall()
        for rr in rep_rows:
            if int(rr['total_cnt'] or 0) > 0 and int(rr['verified_cnt'] or 0) == 0:
                unverified_only_symbols.add(str(rr['symbol'] or '').upper())

    selected: List[Dict[str, Any]] = []
    for row in raw_rows:
        # Strict verified-only guards for reports and scores
        if sb_table == 'reports' and verified_only:
            if str(row.get('status') or '') != 'valid' or str(row.get('extraction_status') or '') != 'auto_verified':
                skipped += 1
                continue
        elif sb_table == 'scores' and verified_only:
            sym_upper = str(row.get('symbol') or '').upper()
            if sym_upper in unverified_only_symbols:
                skipped += 1
                continue
            drv_raw = row.get('drivers_json')
            if isinstance(drv_raw, dict) and drv_raw.get('rating_eligible') is False:
                skipped += 1
                continue
            elif isinstance(drv_raw, str) and '"rating_eligible": false' in drv_raw.lower():
                skipped += 1
                continue

        # Ticker filtering
        row_sym = str(row.get(ticker_col or 'symbol') or '').upper() if (ticker_col or 'symbol' in row) else ''
        if scope == 'selected_tickers':
            if row_sym and row_sym not in ticker_set:
                skipped += 1
                continue
            if not row_sym and ticker_set:
                # Non-ticker reference table: include only if explicitly requested
                skipped += 1
                continue
        elif scope == 'all_pending':
            if meta and sync_map:
                pk_val = str(row.get(pk_col))
                st = sync_map.get(pk_val, 'synced')
                if st not in ('pending', 'failed'):
                    skipped += 1
                    continue
            elif not meta:
                # Derived/price tables are only pushed on explicit full_resync / selected_tickers
                skipped += 1
                continue

        selected.append(strip_tracking_cols(row, sb_table))
    return selected, skipped


def get_sync_status() -> Dict[str, Any]:
    db = get_db()
    url, key = _get_supabase_creds()
    configured = bool(url and key)

    per_table: Dict[str, Dict[str, int]] = {}
    per_ticker: Dict[str, Dict[str, int]] = {}
    total_pending = 0
    total_failed = 0
    total_synced = 0
    latest_synced_dt = None
    latest_synced_at: Optional[str] = None

    for tbl in TRACKED_TABLES:
        if not _table_exists(db, tbl):
            continue
        cols = _table_cols(db, tbl)
        if 'sync_status' not in cols:
            continue
        counts = {'pending': 0, 'failed': 0, 'synced': 0}
        for r in db.execute(f'SELECT sync_status, COUNT(*) AS cnt FROM [{tbl}] GROUP BY sync_status').fetchall():
            st = str(r['sync_status'] or 'synced')
            if st in counts:
                counts[st] = int(r['cnt'])
        per_table[tbl] = counts
        total_pending += counts['pending']
        total_failed += counts['failed']
        total_synced += counts['synced']

        if 'last_synced_at' in cols:
            mx = db.execute(f'SELECT MAX(last_synced_at) FROM [{tbl}]').fetchone()[0]
            mx_dt = parse_ts_to_sl(mx)
            if mx_dt and (latest_synced_dt is None or mx_dt > latest_synced_dt):
                latest_synced_dt = mx_dt
                latest_synced_at = normalize_ts_to_sl(mx)

        _, _, ticker_col = LOCAL_META[tbl]
        if ticker_col:
            rows = db.execute(
                f"""
                SELECT [{ticker_col}] AS sym, sync_status, COUNT(*) AS cnt
                FROM [{tbl}]
                WHERE sync_status IN ('pending', 'failed')
                GROUP BY [{ticker_col}], sync_status
                """
            ).fetchall()
            for r in rows:
                sym = str(r['sym'] or '').upper()
                if not sym:
                    continue
                entry = per_ticker.setdefault(sym, {'pending': 0, 'failed': 0})
                st = str(r['sync_status'])
                if st in entry:
                    entry[st] += int(r['cnt'])

    if _table_exists(db, 'sync_logs'):
        mx_log = db.execute("SELECT MAX(synced_at) FROM sync_logs WHERE status = 'synced'").fetchone()[0]
        mx_log_dt = parse_ts_to_sl(mx_log)
        if mx_log_dt and (latest_synced_dt is None or mx_log_dt > latest_synced_dt):
            latest_synced_dt = mx_log_dt
            latest_synced_at = normalize_ts_to_sl(mx_log)

    return {
        'configured': configured,
        'total_pending': total_pending,
        'total_failed': total_failed,
        'total_synced': total_synced,
        'latest_synced_at': latest_synced_at,
        'per_table': per_table,
        'per_ticker': per_ticker,
        'available_tables': list(SYNCABLE_TABLES),
    }


def preview_sync(
    *,
    scope: str = 'all_pending',
    tickers: Optional[Sequence[str]] = None,
    tables: Optional[Sequence[str]] = None,
    verified_only: bool = True,
    conflict_mode: str = 'upsert',
) -> Dict[str, Any]:
    if scope not in ('all_pending', 'selected_tickers', 'full_resync'):
        raise ValueError(f'Invalid scope: {scope}')
    if conflict_mode not in ('upsert', 'skip'):
        raise ValueError(f'Invalid conflict_mode: {conflict_mode}')

    chosen_tables = validate_tables(tables)
    db = get_db()
    table_summaries: List[Dict[str, Any]] = []
    total_insert = 0
    total_update = 0
    total_skip = 0

    daily_cache: Dict[str, List[Dict[str, Any]]] = {}
    for sb_table in chosen_tables:
        rows, skipped = _select_rows_for_sync(
            db,
            sb_table,
            scope=scope,
            tickers=tickers,
            verified_only=verified_only,
            daily_cache=daily_cache,
        )
        # Partition locally into likely insert vs update using last_synced_at presence
        meta = LOCAL_META.get(sb_table)
        synced_pks: Set[str] = set()
        if meta and 'last_synced_at' in _table_cols(db, meta[0]):
            synced_pks = {
                str(r[0])
                for r in db.execute(
                    f'SELECT [{meta[1]}] FROM [{meta[0]}] WHERE last_synced_at IS NOT NULL'
                ).fetchall()
            }
        to_insert = 0
        to_update = 0
        if meta:
            pk = meta[1]
            for row in rows:
                if str(row.get(pk)) in synced_pks:
                    if conflict_mode == 'skip':
                        skipped += 1
                    else:
                        to_update += 1
                else:
                    to_insert += 1
        else:
            to_update = len(rows)

        table_summaries.append({
            'table': sb_table,
            'to_insert': to_insert,
            'to_update': to_update,
            'to_skip': skipped,
            'total': to_insert + to_update,
        })
        total_insert += to_insert
        total_update += to_update
        total_skip += skipped

    return {
        'scope': scope,
        'conflict_mode': conflict_mode,
        'verified_only': verified_only,
        'tables': table_summaries,
        'total_to_insert': total_insert,
        'total_to_update': total_update,
        'total_to_skip': total_skip,
    }


def _log_sync_event(
    db: sqlite3.Connection,
    *,
    ticker: Optional[str],
    table_name: str,
    action: str,
    status: str,
    message: str,
    synced_at: str,
) -> None:
    db.execute(
        """
        INSERT INTO sync_logs (ticker, table_name, action, status, message, synced_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (ticker, table_name, action, status, message[:500], synced_at),
    )


def _post_batch_supabase(
    url: str,
    service_key: str,
    sb_table: str,
    batch: List[Dict[str, Any]],
    conflict_mode: str,
    client: httpx.Client,
) -> Tuple[bool, str]:
    conflict_cols = _conflict_cols_for_table(sb_table)
    resolution = 'merge-duplicates' if conflict_mode == 'upsert' else 'ignore-duplicates'
    endpoint = f'{url}/rest/v1/{sb_table}?on_conflict={conflict_cols}'
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
        'Content-Type': 'application/json',
        'Prefer': f'resolution={resolution},return=minimal',
    }
    try:
        resp = client.post(endpoint, headers=headers, json=batch, timeout=45.0)
        if 200 <= resp.status_code < 300:
            return True, ''
        return False, f'HTTP {resp.status_code}: {resp.text[:240]}'
    except Exception as exc:
        return False, str(exc)[:240]


def _patch_row_by_natural_key(
    url: str,
    service_key: str,
    sb_table: str,
    row: Dict[str, Any],
    client: httpx.Client,
) -> Tuple[bool, int, str]:
    """Update an existing remote row in place by natural UNIQUE key, omitting `id`."""
    nat_cols = NATURAL_KEY_COLS.get(sb_table)
    if not nat_cols:
        return False, 0, f'No natural key configured for {sb_table}'
    key = _natural_key_tuple(sb_table, row)
    if key is None:
        return False, 0, f'Missing natural key value(s) for {sb_table}'

    params = {col: f'eq.{row[col]}' for col in nat_cols}
    payload = {k: v for k, v in row.items() if k != 'id'}
    endpoint = f'{url}/rest/v1/{sb_table}'
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
        'Content-Type': 'application/json',
        'Prefer': 'return=representation',
    }
    try:
        resp = client.patch(endpoint, params=params, headers=headers, json=payload, timeout=45.0)
        if 200 <= resp.status_code < 300:
            matched_cnt = 0
            if resp.content:
                try:
                    data = resp.json()
                    if isinstance(data, list):
                        matched_cnt = len(data)
                except ValueError:
                    matched_cnt = 0
            return True, matched_cnt, ''
        return False, 0, f'HTTP {resp.status_code}: {resp.text[:240]}'
    except Exception as exc:
        return False, 0, str(exc)[:240]


def _fetch_existing_sync_metadata_price_date(
    url: str,
    service_key: str,
    client: httpx.Client,
) -> Optional[str]:
    """Read the currently stored Supabase sync_metadata.latest_price_date (id=1)."""
    endpoint = f'{url}/rest/v1/sync_metadata'
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
    }
    try:
        resp = client.get(endpoint, params={'id': 'eq.1', 'select': 'latest_price_date'}, headers=headers, timeout=15.0)
        if 200 <= resp.status_code < 300 and resp.content:
            data = resp.json()
            if isinstance(data, list) and data:
                val = data[0].get('latest_price_date')
                return str(val) if val else None
    except Exception:
        pass
    return None


def push_sync(
    *,
    scope: str = 'all_pending',
    tickers: Optional[Sequence[str]] = None,
    tables: Optional[Sequence[str]] = None,
    verified_only: bool = True,
    conflict_mode: str = 'upsert',
    _poster: Optional[Callable[[str, List[Dict[str, Any]], str], Tuple[bool, str]]] = None,
    _existing_meta_fetcher: Optional[Callable[[], Optional[str]]] = None,
) -> Dict[str, Any]:
    if scope not in ('all_pending', 'selected_tickers', 'full_resync'):
        raise ValueError(f'Invalid scope: {scope}')
    if conflict_mode not in ('upsert', 'skip'):
        raise ValueError(f'Invalid conflict_mode: {conflict_mode}')

    url, service_key = _get_supabase_creds()
    if _poster is None and (not url or not service_key):
        raise ValueError('SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured on the backend (.env)')

    chosen_tables = validate_tables(tables)
    db = get_db()
    now_iso = _utc_now()
    total_synced = 0
    total_skipped = 0
    total_failed = 0
    errors: List[Dict[str, Any]] = []
    table_results: List[Dict[str, Any]] = []

    def _send(sb_tbl: str, batch: List[Dict[str, Any]], http_client: Optional[httpx.Client]) -> Tuple[bool, str]:
        if _poster is not None:
            return _poster(sb_tbl, batch, conflict_mode)
        assert http_client is not None
        return _post_batch_supabase(url, service_key, sb_tbl, batch, conflict_mode, http_client)

    def _patch_natural(sb_tbl: str, row: Dict[str, Any], http_client: Optional[httpx.Client]) -> Tuple[bool, int, str]:
        if http_client is None:
            return False, 0, 'HTTP client unavailable for natural-key PATCH fallback'
        return _patch_row_by_natural_key(url, service_key, sb_tbl, row, http_client)

    ctx_client = httpx.Client() if _poster is None else None
    daily_cache: Dict[str, List[Dict[str, Any]]] = {}
    try:
        for sb_table in chosen_tables:
            rows, skipped = _select_rows_for_sync(
                db,
                sb_table,
                scope=scope,
                tickers=tickers,
                verified_only=verified_only,
                daily_cache=daily_cache,
            )
            total_skipped += skipped
            meta = LOCAL_META.get(sb_table)
            batch_size = ptc.TABLE_BATCH_SIZES.get(sb_table, 200)
            t_synced = 0
            t_failed = 0

            for i in range(0, len(rows), batch_size):
                orig_batch = rows[i : i + batch_size]
                send_batch, superseded_by_key = _dedupe_batch_by_natural_key(sb_table, orig_batch)
                deduped_cnt = len(orig_batch) - len(send_batch)
                if deduped_cnt > 0:
                    logger.info(
                        'Deduplicated %d duplicate natural-key row(s) in %s batch before upsert',
                        deduped_cnt,
                        sb_table,
                    )

                ok, err_msg = _send(sb_table, send_batch, ctx_client)
                if not ok and sb_table == 'macro_event_overlays' and ('HTTP 404' in err_msg or 'PGRST205' in err_msg):
                    logger.warning('Skipping macro_event_overlays sync: remote Supabase table not yet created (%s)', err_msg)
                    skipped += len(rows) - i
                    break
                if ok:
                    t_synced += len(orig_batch)
                    if meta and 'sync_status' in _table_cols(db, meta[0]):
                        pk_vals = [row.get(meta[1]) for row in orig_batch if row.get(meta[1]) is not None]
                        with transaction(db):
                            for pv in pk_vals:
                                db.execute(
                                    f"UPDATE [{meta[0]}] SET sync_status = 'synced', last_synced_at = ? WHERE [{meta[1]}] = ?",
                                    (now_iso, pv),
                                )
                            _log_sync_event(
                                db,
                                ticker=None,
                                table_name=sb_table,
                                action=conflict_mode,
                                status='synced',
                                message=(
                                    f'Synced {len(orig_batch)} rows ({deduped_cnt} duplicate key(s) consolidated)'
                                    if deduped_cnt > 0
                                    else f'Synced {len(orig_batch)} rows'
                                ),
                                synced_at=now_iso,
                            )
                else:
                    # Fallback to per-row sends so one bad row never crashes the whole batch.
                    # For tables with natural UNIQUE keys, recover HTTP 409 / 23505 via PATCH (omitting `id`).
                    has_nat_key = sb_table in NATURAL_KEY_COLS
                    batch_is_409 = has_nat_key and conflict_mode == 'upsert' and _is_conflict_409(err_msg)

                    for row in send_batch:
                        row_key = _natural_key_tuple(sb_table, row)
                        group_rows = [row] + (superseded_by_key.get(row_key, []) if row_key is not None else [])
                        row_sym = str(row.get(meta[2])) if (meta and meta[2] and row.get(meta[2])) else None

                        r_ok = False
                        r_err = ''
                        r_action = conflict_mode
                        r_note = ''

                        if batch_is_409 and ctx_client is not None:
                            p_ok, matched_cnt, p_err = _patch_natural(sb_table, row, ctx_client)
                            if p_ok and matched_cnt > 0:
                                r_ok = True
                                r_action = 'upsert_patch'
                                r_note = f'Updated existing row by natural key after HTTP 409 conflict ({sb_table})'
                            elif p_ok and matched_cnt == 0:
                                # No existing remote row matched natural key; retry single-row POST keeping `id`.
                                r_ok, r_err = _send(sb_table, [row], ctx_client)
                            else:
                                r_ok, r_err = _send(sb_table, [row], ctx_client)
                                if not r_ok and p_err:
                                    r_err = r_err or p_err
                        else:
                            r_ok, r_err = _send(sb_table, [row], ctx_client)
                            if not r_ok and has_nat_key and conflict_mode == 'upsert' and _is_conflict_409(r_err) and ctx_client is not None:
                                p_ok, matched_cnt, p_err = _patch_natural(sb_table, row, ctx_client)
                                if p_ok and matched_cnt > 0:
                                    r_ok = True
                                    r_action = 'upsert_patch'
                                    r_note = f'Updated existing row by natural key after HTTP 409 conflict ({sb_table})'
                                elif not p_ok and p_err:
                                    r_err = f'{r_err} | PATCH fallback failed: {p_err}'

                        if r_ok:
                            t_synced += len(group_rows)
                            if meta and 'sync_status' in _table_cols(db, meta[0]):
                                with transaction(db):
                                    for gr in group_rows:
                                        db.execute(
                                            f"UPDATE [{meta[0]}] SET sync_status = 'synced', last_synced_at = ? WHERE [{meta[1]}] = ?",
                                            (now_iso, gr.get(meta[1])),
                                        )
                                    if r_note:
                                        _log_sync_event(
                                            db,
                                            ticker=row_sym,
                                            table_name=sb_table,
                                            action=r_action,
                                            status='synced',
                                            message=r_note,
                                            synced_at=now_iso,
                                        )
                        else:
                            t_failed += len(group_rows)
                            for gr in group_rows:
                                gr_sym = str(gr.get(meta[2])) if (meta and meta[2] and gr.get(meta[2])) else None
                                errors.append({
                                    'table': sb_table,
                                    'ticker': gr_sym,
                                    'pk': str(gr.get(meta[1])) if meta else None,
                                    'message': r_err or err_msg,
                                })
                            with transaction(db):
                                if meta and 'sync_status' in _table_cols(db, meta[0]):
                                    for gr in group_rows:
                                        db.execute(
                                            f"UPDATE [{meta[0]}] SET sync_status = 'failed' WHERE [{meta[1]}] = ?",
                                            (gr.get(meta[1]),),
                                        )
                                for gr in group_rows:
                                    gr_sym = str(gr.get(meta[2])) if (meta and meta[2] and gr.get(meta[2])) else None
                                    _log_sync_event(
                                        db,
                                        ticker=gr_sym,
                                        table_name=sb_table,
                                        action=conflict_mode,
                                        status='failed',
                                        message=r_err or err_msg,
                                        synced_at=now_iso,
                                    )

            total_synced += t_synced
            total_failed += t_failed
            table_results.append({
                'table': sb_table,
                'synced': t_synced,
                'skipped': skipped,
                'failed': t_failed,
            })

        # Keep Supabase sync_metadata (id=1) fresh so cloud-web header shows latest sync date.
        # Only advance latest_price_date when prices_daily was actually synced in this run;
        # on Quick Sync / partial sync without prices_daily, preserve the remote value.
        if total_synced > 0:
            try:
                user_ver = int(db.execute('PRAGMA user_version').fetchone()[0] or 0)
                prices_daily_synced = any(
                    r['table'] == 'prices_daily' and r['synced'] > 0 and r['failed'] == 0
                    for r in table_results
                )
                if prices_daily_synced:
                    latest_p_date = db.execute('SELECT MAX(date) FROM prices').fetchone()[0] if _table_exists(db, 'prices') else None
                    meta_latest_price_date = ptc._empty_to_none(latest_p_date)
                    include_price_date = True
                else:
                    if _existing_meta_fetcher is not None:
                        meta_latest_price_date = _existing_meta_fetcher()
                        include_price_date = meta_latest_price_date is not None
                    elif ctx_client is not None:
                        meta_latest_price_date = _fetch_existing_sync_metadata_price_date(url, service_key, ctx_client)
                        include_price_date = meta_latest_price_date is not None
                    else:
                        meta_latest_price_date = None
                        include_price_date = False

                latest_rep = db.execute('SELECT MAX(period_end_date) FROM reports').fetchone()[0] if _table_exists(db, 'reports') else None
                comp_cnt = int(db.execute('SELECT COUNT(*) FROM companies').fetchone()[0] or 0) if _table_exists(db, 'companies') else 0
                score_cnt = int(db.execute('SELECT COUNT(*) FROM scores').fetchone()[0] or 0) if _table_exists(db, 'scores') else 0
                rep_cnt = count_verified_reports_for_sync(db)
                raw_meta: Dict[str, Any] = {
                    'id': 1,
                    'synced_at': now_iso,
                    'db_user_version': user_ver,
                    'latest_report_period': ptc._empty_to_none(latest_rep),
                    'companies_count': comp_cnt,
                    'scores_count': score_cnt,
                    'reports_count': rep_cnt,
                    'notes': 'Updated via in-app Cloud Sync',
                }
                if include_price_date:
                    raw_meta['latest_price_date'] = meta_latest_price_date
                meta_row = ptc.sanitize_row(raw_meta)
                meta_ok, meta_err = _send('sync_metadata', [meta_row], ctx_client)
                if not meta_ok:
                    logger.warning('Failed to update Supabase sync_metadata: %s', meta_err)
            except Exception as meta_exc:
                logger.warning('Could not build/push sync_metadata: %s', meta_exc)
    finally:
        if ctx_client is not None:
            ctx_client.close()

    return {
        'synced': total_synced,
        'skipped': total_skipped,
        'failed': total_failed,
        'synced_at': now_iso,
        'tables': table_results,
        'errors': errors[:100],
    }


def count_verified_reports_for_sync(db) -> int:
    """Count strictly verified reports published to Supabase (valid + auto_verified)."""
    if not _table_exists(db, 'reports'):
        return 0
    rcols = {c[1] for c in db.execute('PRAGMA table_info(reports)').fetchall()}
    if 'status' in rcols and 'extraction_status' in rcols:
        return int(
            db.execute(
                "SELECT COUNT(*) FROM reports WHERE status = 'valid' AND extraction_status = 'auto_verified'"
            ).fetchone()[0]
            or 0
        )
    if 'status' in rcols:
        return int(db.execute("SELECT COUNT(*) FROM reports WHERE status = 'valid'").fetchone()[0] or 0)
    return int(db.execute('SELECT COUNT(*) FROM reports').fetchone()[0] or 0)


def get_sync_logs(
    *,
    limit: int = 100,
    status: Optional[str] = None,
    ticker: Optional[str] = None,
) -> List[Dict[str, Any]]:
    db = get_db()
    if not _table_exists(db, 'sync_logs'):
        return []
    clauses: List[str] = []
    params: List[Any] = []
    if status in ('synced', 'failed', 'skipped'):
        clauses.append('status = ?')
        params.append(status)
    if ticker and ticker.strip():
        clauses.append('UPPER(ticker) = ?')
        params.append(ticker.strip().upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
    lim = max(1, min(500, int(limit)))
    params.append(lim)
    rows = db.execute(
        f'SELECT id, ticker, table_name, action, status, message, synced_at FROM sync_logs {where} ORDER BY id DESC LIMIT ?',
        params,
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item['synced_at'] = normalize_ts_to_sl(item.get('synced_at'))
        out.append(item)
    return out
