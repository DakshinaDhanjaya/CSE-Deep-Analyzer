"""Idempotent one-way PC -> Supabase PostgreSQL sync for CSE Deep Analyzer.

Strictly READ-ONLY on local SQLite (file:data/cse-analyst.db?mode=ro).
Never reads/exports api_key_pool or local-only provenance/download/log tables.
Never prints SUPABASE_SERVICE_ROLE_KEY or any secret value.

Usage:
    python scripts/push_to_cloud.py --dry-run
    python scripts/push_to_cloud.py --apply
    python scripts/push_to_cloud.py --apply --skip-daily-prices
    python scripts/push_to_cloud.py --apply --only companies,scores,price_monthly
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / 'data' / 'cse-analyst.db'

FORBIDDEN_TABLES = frozenset({
    'api_key_pool',
    'downloaded_files',
    'download_items',
    'download_jobs',
    'download_presets',
    'ingestion_jobs',
    'ingestion_daily_usage',
    'report_provenance',
    'report_unit_audit',
    'unmapped_labels',
    'layout_memory',
    'learned_aliases',
    'system_error_logs',
    'extraction_cache',
    'gemini_extractions',
    'ai_control_settings',
    'settings',
    'sqlite_sequence',
})

FORBIDDEN_REPORT_COLUMNS = frozenset({
    'pdf_path',
    'extraction_checks_json',
    'original_values_json',
    'unit_check_json',
})

REPORT_ALLOWLIST_COLS: Tuple[str, ...] = (
    'id', 'symbol', 'fiscal_year', 'period', 'level',
    'revenue', 'net_profit', 'total_assets', 'total_liabilities', 'total_equity',
    'eps', 'operating_cash_flow', 'cash_at_end', 'current_assets', 'current_liabilities',
    'long_term_debt', 'interest_expense', 'ebit', 'retained_earnings', 'dividends_per_share',
    'shares_outstanding', 'gross_profit', 'eps_diluted', 'profit_attributable_to_parent',
    'results_from_operating_activities', 'profit_before_tax', 'investing_cash_flow',
    'financing_cash_flow', 'capex', 'free_cash_flow', 'non_current_liabilities',
    'status', 'verified_at', 'created_at', 'units_multiplier', 'units_source',
    'needs_unit_confirmation', 'net_interest_income', 'npl_ratio', 'capital_adequacy_ratio',
    'extraction_status', 'profile_used', 'period_end_date', 'months_covered',
    'fiscal_year_end_month', 'cumulative_values_json', 'llm_assisted', 'cost_of_sales',
    'income_tax_expense', 'finance_income', 'equity_attributable_to_parent',
    'non_controlling_interest', 'stated_capital', 'short_term_debt', 'lease_liabilities',
    'total_debt', 'depreciation_amortization', 'fair_value_gains', 'inventories',
    'trade_receivables', 'dividends_paid', 'impairment_charges',
)

REPORT_BOOL_COLS = frozenset({'needs_unit_confirmation', 'llm_assisted'})
REPORT_JSON_COLS = frozenset({'cumulative_values_json'})

TABLE_CONFLICT_KEYS: Dict[str, str] = {
    'sync_metadata': 'id',
    'companies': 'symbol',
    'reports': 'id',
    'computed_ratios': 'symbol',
    'merged_fundamentals': 'std_symbol',
    'scores': 'symbol',
    'sector_benchmarks': 'sector',
    'macro_official_indicators': 'indicator_key',
    'macro_regime_snapshots': 'id',
    'macro_event_overlays': 'id',
    'calibration': 'id',
    'prices_daily': 'symbol,date',
    'price_monthly': 'symbol,month',
    'optimizer_inputs': 'symbol',
    'technical_signals_latest': 'symbol',
    'announcements': 'id',
    'report_qualitative_scans': 'id',
}

TABLE_BATCH_SIZES: Dict[str, int] = {
    'prices_daily': 500,
    'price_monthly': 500,
    'reports': 200,
    'scores': 100,
    'announcements': 200,
}

FULL_SYNC_ORDER: Tuple[str, ...] = (
    'companies',
    'reports',
    'computed_ratios',
    'merged_fundamentals',
    'scores',
    'sector_benchmarks',
    'macro_official_indicators',
    'macro_regime_snapshots',
    'macro_event_overlays',
    'calibration',
    'prices_daily',
    'price_monthly',
    'optimizer_inputs',
    'technical_signals_latest',
    'announcements',
    'report_qualitative_scans',
)


def load_dotenv_silent(env_path: Path) -> Dict[str, str]:
    loaded: Dict[str, str] = {}
    if not env_path.exists():
        return loaded
    for raw in env_path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and v:
            loaded[k] = v
    return loaded


def sanitize_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if isinstance(val, (np.floating,)):
        fv = float(val)
        return None if (math.isnan(fv) or math.isinf(fv)) else fv
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, dict):
        return {str(k): sanitize_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [sanitize_value(x) for x in val]
    return val


def sanitize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: sanitize_value(v) for k, v in row.items()}


def parse_json_safe(raw: Any, default: Any = None) -> Any:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return default
    if isinstance(raw, (dict, list)):
        return sanitize_value(raw)
    try:
        return sanitize_value(json.loads(str(raw)))
    except Exception:
        return default


def strip_local_paths(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in ('pdf_path', 'local_path', 'target_path', 'deduped_from_path'):
                continue
            out[k] = strip_local_paths(v)
        return out
    if isinstance(obj, list):
        return [strip_local_paths(x) for x in obj]
    if isinstance(obj, str) and ('c:\\users\\' in obj.lower() or obj.lower().startswith('data\\pdfs\\')):
        return None
    return obj


def derive_report_verification_flags(units_source: Optional[str], checks_raw: Optional[str]) -> Dict[str, Any]:
    txt = checks_raw or ''
    if (units_source or '').strip().lower() == 'manual':
        method = 'manual'
    elif 'tier3_extraction_method' in txt or 'ai_math_verified' in txt:
        method = 'ai_verified'
    elif 'tier2_extraction_method' in txt or 'extraction_method=pdfplumber' in txt:
        method = 'pdfplumber'
    else:
        method = 'rule'
    return {
        'verification_method': method,
        'has_derived_component': 'derived_component' in txt,
        'has_ytd_adjustment': 'ytd_minus_prior_quarters' in txt,
    }


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    if isinstance(val, (int, float)):
        return val != 0
    return str(val).strip().lower() in ('1', 'true', 'yes', 't')


def _empty_to_none(val: Any) -> Any:
    if isinstance(val, str) and not val.strip():
        return None
    return val


def _rows_from_query(db: sqlite3.Connection, sql: str) -> List[Dict[str, Any]]:
    cur = db.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def extract_companies(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM companies ORDER BY symbol')
    out = []
    for r in rows:
        r['is_sp_sl20'] = _to_bool(r.get('is_sp_sl20'))
        r['last_synced_at'] = _empty_to_none(r.get('last_synced_at'))
        out.append(sanitize_row(r))
    return out


def extract_reports(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    select_cols = ', '.join(REPORT_ALLOWLIST_COLS) + ', extraction_checks_json'
    rows = _rows_from_query(db, f'SELECT {select_cols} FROM reports ORDER BY symbol, fiscal_year, period, level')
    out: List[Dict[str, Any]] = []
    for r in rows:
        checks_raw = r.pop('extraction_checks_json', None)
        derived = derive_report_verification_flags(r.get('units_source'), checks_raw)
        clean: Dict[str, Any] = {}
        for col in REPORT_ALLOWLIST_COLS:
            val = r.get(col)
            if col in REPORT_BOOL_COLS:
                clean[col] = _to_bool(val)
            elif col in REPORT_JSON_COLS:
                clean[col] = parse_json_safe(val, default=None)
            elif col in ('period_end_date', 'verified_at'):
                clean[col] = _empty_to_none(val)
            else:
                clean[col] = val
        clean.update(derived)
        # Double-check forbidden keys are absent
        for fk in FORBIDDEN_REPORT_COLUMNS:
            clean.pop(fk, None)
        out.append(sanitize_row(clean))
    return out


def extract_computed_ratios(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM computed_ratios ORDER BY symbol')
    for r in rows:
        r['latest_price_date'] = _empty_to_none(r.get('latest_price_date'))
    return [sanitize_row(r) for r in rows]


def extract_merged_fundamentals(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM merged_fundamentals ORDER BY std_symbol')
    for r in rows:
        r['fetched_at'] = _empty_to_none(r.get('fetched_at'))
    return [sanitize_row(r) for r in rows]


def extract_scores(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM scores ORDER BY symbol')
    for r in rows:
        r['pillars_json'] = parse_json_safe(r.get('pillars_json'), default={})
        r['drivers_json'] = parse_json_safe(r.get('drivers_json'), default={})
        r['flags_json'] = parse_json_safe(r.get('flags_json'), default=[])
        r['playbooks_json'] = parse_json_safe(r.get('playbooks_json'), default=None)
    return [sanitize_row(r) for r in rows]


def extract_sector_benchmarks(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [sanitize_row(r) for r in _rows_from_query(db, 'SELECT * FROM sector_benchmarks ORDER BY sector')]


def extract_macro_official_indicators(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [sanitize_row(r) for r in _rows_from_query(db, 'SELECT * FROM macro_official_indicators ORDER BY indicator_key')]


def extract_macro_regime_snapshots(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM macro_regime_snapshots ORDER BY id')
    json_cols = (
        'factors_json', 'sector_tilts_json', 'catalysts_json',
        'official_indicators_json', 'sources_json', 'forward_risks_json', 'sector_catalysts_json',
    )
    for r in rows:
        for jc in json_cols:
            if jc in ('factors_json', 'sector_tilts_json', 'catalysts_json'):
                r[jc] = parse_json_safe(r.get(jc), default=[] if 'factors' in jc or 'catalysts' in jc else {})
            else:
                r[jc] = parse_json_safe(r.get(jc), default=None)
    return [sanitize_row(r) for r in rows]


def extract_macro_event_overlays(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='macro_event_overlays'"
    ).fetchone()
    if not exists:
        return []
    rows = _rows_from_query(db, 'SELECT * FROM macro_event_overlays ORDER BY id')
    for r in rows:
        r['sectors_json'] = parse_json_safe(r.get('sectors_json'), default=[])
        r['symbols_json'] = parse_json_safe(r.get('symbols_json'), default=[])
        if 'verified' in r:
            r['verified'] = _to_bool(r.get('verified'))
    return [sanitize_row(r) for r in rows]


def extract_calibration(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT * FROM calibration ORDER BY id')
    for r in rows:
        r['cutoffs_json'] = parse_json_safe(r.get('cutoffs_json'), default={})
        r['distribution_json'] = parse_json_safe(r.get('distribution_json'), default={})
    return [sanitize_row(r) for r in rows]


def extract_prices_daily(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    # Omit open (70,214 / 72,903 NULL in local SQLite)
    return [
        sanitize_row(r)
        for r in _rows_from_query(
            db,
            'SELECT symbol, date, high, low, close, volume, turnover FROM prices ORDER BY symbol, date',
        )
    ]


def compute_price_monthly(daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_sym_month: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for r in daily_rows:
        dt = str(r.get('date') or '')
        if len(dt) >= 7:
            by_sym_month[(str(r['symbol']), dt[:7])].append(r)

    by_sym: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    for (sym, ym), grp in by_sym_month.items():
        grp.sort(key=lambda x: str(x['date']))
        last = grp[-1]
        vol = sum(float(x['volume']) for x in grp if x.get('volume') is not None)
        tov = sum(float(x['turnover']) for x in grp if x.get('turnover') is not None)
        by_sym[sym].append((
            ym,
            {
                'symbol': sym,
                'month': ym,
                'month_end_date': last['date'],
                'close': float(last['close']),
                'monthly_return': None,
                'volume': round(vol, 2) if vol else 0.0,
                'turnover': round(tov, 2) if tov else 0.0,
                'obs_count': len(grp),
            },
        ))

    out: List[Dict[str, Any]] = []
    for sym in sorted(by_sym.keys()):
        series = sorted(by_sym[sym], key=lambda t: t[0])
        prev_close: Optional[float] = None
        for _, item in series:
            if prev_close is not None and prev_close > 0:
                item['monthly_return'] = round((item['close'] / prev_close) - 1.0, 6)
            prev_close = item['close']
            out.append(sanitize_row(item))
    return out


def compute_optimizer_inputs(daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_sym: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in daily_rows:
        if r.get('close') is not None and float(r['close']) > 0:
            by_sym[str(r['symbol'])].append(r)

    aspi_ret_by_date: Dict[str, float] = {}
    if 'ASPI' in by_sym:
        aspi_bars = sorted(by_sym['ASPI'], key=lambda x: str(x['date']))
        for i in range(1, len(aspi_bars)):
            c0 = float(aspi_bars[i - 1]['close'])
            c1 = float(aspi_bars[i]['close'])
            if c0 > 0:
                aspi_ret_by_date[str(aspi_bars[i]['date'])] = (c1 / c0) - 1.0

    out: List[Dict[str, Any]] = []
    for sym in sorted(by_sym.keys()):
        bars = sorted(by_sym[sym], key=lambda x: str(x['date']))
        rets: List[float] = []
        pair_s: List[float] = []
        pair_m: List[float] = []
        for i in range(1, len(bars)):
            c0 = float(bars[i - 1]['close'])
            c1 = float(bars[i]['close'])
            if c0 <= 0:
                continue
            r_i = (c1 / c0) - 1.0
            rets.append(r_i)
            dt = str(bars[i]['date'])
            if dt in aspi_ret_by_date:
                pair_s.append(r_i)
                pair_m.append(aspi_ret_by_date[dt])

        turnovers = [float(b['turnover']) for b in bars if b.get('turnover') is not None]
        avg_tov = float(np.mean(turnovers)) if turnovers else None

        ann_ret: Optional[float] = None
        ann_vol: Optional[float] = None
        if len(rets) >= 2:
            arr = np.array(rets, dtype=float)
            ann_ret = float(np.mean(arr) * 252.0)
            ann_vol = float(np.std(arr, ddof=1) * math.sqrt(252.0))

        beta: Optional[float] = None
        if len(pair_s) >= 20:
            s_arr = np.array(pair_s, dtype=float)
            m_arr = np.array(pair_m, dtype=float)
            m_var = float(np.var(m_arr, ddof=1))
            if m_var > 1e-12:
                cov_sm = float(np.cov(s_arr, m_arr, ddof=1)[0, 1])
                beta = cov_sm / m_var

        out.append(sanitize_row({
            'symbol': sym,
            'annualized_return': round(ann_ret, 6) if ann_ret is not None else None,
            'annualized_vol': round(ann_vol, 6) if ann_vol is not None else None,
            'avg_daily_turnover': round(avg_tov, 2) if avg_tov is not None else None,
            'beta_vs_aspi': round(beta, 4) if beta is not None else None,
            'obs_count': len(bars),
            'as_of_date': bars[-1]['date'] if bars else None,
            'cov_meta_json': {'return_obs': len(rets), 'beta_obs': len(pair_s)},
        }))
    return out


def extract_technical_signals_latest(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    sql = """
        SELECT ts.*
        FROM technical_signals ts
        INNER JOIN (
            SELECT symbol, MAX(trade_date) AS max_date
            FROM technical_signals
            GROUP BY symbol
        ) latest
          ON ts.symbol = latest.symbol AND ts.trade_date = latest.max_date
        ORDER BY ts.symbol
    """
    bool_cols = (
        'signal_golden_cross', 'signal_golden_cross_entry',
        'signal_rsi_overbought', 'signal_rsi_oversold', 'signal_volume_spike',
    )
    rows = _rows_from_query(db, sql)
    for r in rows:
        for bc in bool_cols:
            r[bc] = _to_bool(r.get(bc))
    return [sanitize_row(r) for r in rows]


def extract_announcements(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = _rows_from_query(db, 'SELECT id, symbol, published_at, title, category, raw_json FROM announcements ORDER BY id')
    for r in rows:
        r['published_at'] = _empty_to_none(r.get('published_at'))
        r['raw_json'] = strip_local_paths(parse_json_safe(r.get('raw_json'), default=None))
    return [sanitize_row(r) for r in rows]


def extract_report_qualitative_scans(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    sql = """
        SELECT id, report_id, ticker, scanned_at, provider_model, status,
               one_off_items_json, total_one_off_net_lkr, red_flags_json,
               catalysts_json, overall_risk_level, summary_short
        FROM report_qualitative_scans
        ORDER BY id
    """
    rows = _rows_from_query(db, sql)
    for r in rows:
        r['one_off_items_json'] = parse_json_safe(r.get('one_off_items_json'), default=[])
        r['red_flags_json'] = parse_json_safe(r.get('red_flags_json'), default=[])
        r['catalysts_json'] = parse_json_safe(r.get('catalysts_json'), default=[])
    return [sanitize_row(r) for r in rows]


def build_payload(
    db: sqlite3.Connection,
    *,
    selected: Optional[Sequence[str]] = None,
    skip_daily_prices: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    wanted = set(selected) if selected else set(FULL_SYNC_ORDER)
    if skip_daily_prices:
        wanted.discard('prices_daily')
    for bad in wanted & FORBIDDEN_TABLES:
        raise ValueError(f'Forbidden local-only table requested: {bad}')

    need_daily = ('prices_daily' in wanted) or ('price_monthly' in wanted) or ('optimizer_inputs' in wanted)
    daily_rows = extract_prices_daily(db) if need_daily else []

    payload: Dict[str, List[Dict[str, Any]]] = {}
    extractors = {
        'companies': lambda: extract_companies(db),
        'reports': lambda: extract_reports(db),
        'computed_ratios': lambda: extract_computed_ratios(db),
        'merged_fundamentals': lambda: extract_merged_fundamentals(db),
        'scores': lambda: extract_scores(db),
        'sector_benchmarks': lambda: extract_sector_benchmarks(db),
        'macro_official_indicators': lambda: extract_macro_official_indicators(db),
        'macro_regime_snapshots': lambda: extract_macro_regime_snapshots(db),
        'macro_event_overlays': lambda: extract_macro_event_overlays(db),
        'calibration': lambda: extract_calibration(db),
        'prices_daily': lambda: daily_rows,
        'price_monthly': lambda: compute_price_monthly(daily_rows),
        'optimizer_inputs': lambda: compute_optimizer_inputs(daily_rows),
        'technical_signals_latest': lambda: extract_technical_signals_latest(db),
        'announcements': lambda: extract_announcements(db),
        'report_qualitative_scans': lambda: extract_report_qualitative_scans(db),
    }

    for tbl in FULL_SYNC_ORDER:
        if tbl in wanted:
            payload[tbl] = extractors[tbl]()

    # Build sync_metadata row
    user_ver = db.execute('PRAGMA user_version').fetchone()[0]
    latest_p_date = db.execute('SELECT MAX(date) FROM prices').fetchone()[0]
    latest_rep = db.execute('SELECT MAX(period_end_date) FROM reports').fetchone()[0]
    payload['sync_metadata'] = [sanitize_row({
        'id': 1,
        'synced_at': datetime.now(timezone.utc).isoformat(),
        'db_user_version': int(user_ver),
        'latest_price_date': _empty_to_none(latest_p_date),
        'latest_report_period': _empty_to_none(latest_rep),
        'companies_count': len(payload.get('companies') or []) or db.execute('SELECT COUNT(*) FROM companies').fetchone()[0],
        'scores_count': len(payload.get('scores') or []) or db.execute('SELECT COUNT(*) FROM scores').fetchone()[0],
        'reports_count': len(payload.get('reports') or []) or db.execute('SELECT COUNT(*) FROM reports').fetchone()[0],
        'notes': f'skip_daily_prices={skip_daily_prices}; tables={len(payload)}',
    })]
    return payload


def _chunks(items: Sequence[Dict[str, Any]], size: int) -> Iterable[Sequence[Dict[str, Any]]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _upsert_table(
    client: httpx.Client,
    supabase_url: str,
    service_key: str,
    table: str,
    rows: Sequence[Dict[str, Any]],
) -> None:
    if not rows:
        return
    conflict = TABLE_CONFLICT_KEYS[table]
    batch_size = TABLE_BATCH_SIZES.get(table, 250)
    url = f'{supabase_url.rstrip("/")}/rest/v1/{table}'
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
        'Content-Type': 'application/json',
        'Prefer': 'resolution=merge-duplicates,return=minimal',
    }
    params = {'on_conflict': conflict}

    for batch in _chunks(rows, batch_size):
        body = json.dumps(list(batch), allow_nan=False)
        last_err: Optional[Exception] = None
        for attempt in range(4):
            try:
                resp = client.post(url, params=params, headers=headers, content=body, timeout=60.0)
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_err = RuntimeError(f'HTTP {resp.status_code} on {table}: {resp.text[:200]}')
                    time.sleep(min(8.0, 0.8 * (2 ** attempt)))
                    continue
                if resp.status_code == 404 and table == 'macro_event_overlays':
                    print(f'  SKIPPED {table}: remote Supabase table not yet created (404)')
                    return
                if resp.status_code >= 400:
                    if table == 'macro_event_overlays' and 'PGRST205' in resp.text:
                        print(f'  SKIPPED {table}: remote Supabase table not yet created (PGRST205)')
                        return
                    raise RuntimeError(f'HTTP {resp.status_code} on {table}: {resp.text[:300]}')
                last_err = None
                break
            except httpx.HTTPError as exc:
                last_err = exc
                time.sleep(min(8.0, 0.8 * (2 ** attempt)))
        if last_err is not None:
            raise last_err


def _prune_stale_keys(
    client: httpx.Client,
    supabase_url: str,
    service_key: str,
    table: str,
    pk_col: str,
    keep_keys: Sequence[str],
) -> None:
    if not keep_keys:
        return
    url = f'{supabase_url.rstrip("/")}/rest/v1/{table}'
    headers = {
        'apikey': service_key,
        'Authorization': f'Bearer {service_key}',
    }
    resp = client.get(url, params={'select': pk_col}, headers=headers, timeout=30.0)
    if resp.status_code >= 400:
        return
    remote_keys = {str(r[pk_col]) for r in resp.json() if pk_col in r}
    stale = sorted(remote_keys - set(str(k) for k in keep_keys))
    for k in stale:
        client.delete(url, params={pk_col: f'eq.{k}'}, headers=headers, timeout=30.0)


def main() -> None:
    parser = argparse.ArgumentParser(description='One-way read-only SQLite -> Supabase sync')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true', help='Validate & report counts/sizes without uploading')
    mode.add_argument('--apply', action='store_true', help='Upsert rows to Supabase via PostgREST')
    parser.add_argument('--skip-daily-prices', action='store_true')
    parser.add_argument('--only', type=str, default=None, help='Comma-separated list of tables')
    parser.add_argument('--db', type=str, default=str(DEFAULT_DB_PATH))
    args = parser.parse_args()

    selected = [x.strip() for x in args.only.split(',') if x.strip()] if args.only else None
    db_path = Path(args.db).resolve()
    db_uri = f'file:{db_path.as_posix()}?mode=ro'
    db = sqlite3.connect(db_uri, uri=True)
    try:
        payload = build_payload(db, selected=selected, skip_daily_prices=args.skip_daily_prices)
    finally:
        db.close()

    total_bytes = 0
    print(f'=== CLOUD SYNC PLAN ({"DRY-RUN" if args.dry_run else "APPLY"}) ===')
    for tbl, rows in payload.items():
        raw_json = json.dumps(rows, allow_nan=False)
        sz = len(raw_json.encode('utf-8'))
        total_bytes += sz
        print(f'  {tbl:28s} rows={len(rows):>7,}  json={sz / (1024 * 1024):>6.2f} MiB')
    print(f'  {"TOTAL":28s} json={total_bytes / (1024 * 1024):>6.2f} MiB (allow_nan=False PASS)')

    if args.dry_run:
        return

    dotenv = load_dotenv_silent(ROOT / '.env')
    supabase_url = os.environ.get('SUPABASE_URL') or dotenv.get('SUPABASE_URL') or ''
    service_key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or dotenv.get('SUPABASE_SERVICE_ROLE_KEY') or ''
    if not supabase_url or not service_key:
        print('ERROR: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in env or .env', file=sys.stderr)
        sys.exit(2)

    with httpx.Client() as client:
        for tbl, rows in payload.items():
            _upsert_table(client, supabase_url, service_key, tbl, rows)
            print(f'  UPSERTED {tbl}: {len(rows):,} rows')
        if 'sector_benchmarks' in payload:
            _prune_stale_keys(client, supabase_url, service_key, 'sector_benchmarks', 'sector', [r['sector'] for r in payload['sector_benchmarks']])
        if 'macro_official_indicators' in payload:
            _prune_stale_keys(client, supabase_url, service_key, 'macro_official_indicators', 'indicator_key', [r['indicator_key'] for r in payload['macro_official_indicators']])
    print('=== SYNC COMPLETE ===')


if __name__ == '__main__':
    main()
