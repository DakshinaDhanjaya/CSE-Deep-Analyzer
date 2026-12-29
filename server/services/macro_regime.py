from concurrent.futures import ThreadPoolExecutor
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import requests
from ..db.connection import get_db
from ..db.scores import ensure_scores_macro_columns
from ..extraction.key_pool import record_key_error, record_key_success, select_ordered_keys
from .macro_sources import (
    MACRO_CATEGORY_WEIGHTS,
    OFFICIAL_SOURCES_ALLOWLIST,
    build_source_badges,
    classify_source_tier,
    compute_deterministic_macro_factors,
    compute_freshness_multiplier,
    compute_staleness_days,
    compute_top10_macro_score,
    enrich_indicator_freshness,
    extract_missing_top10_from_evidence,
    fetch_all_official_indicators,
    fetch_live_sl_official_evidence,
    save_official_indicator,
)
from .math_utils import clamp
from .symbols import normalize_sector_name as normalize_sector

DEFAULT_SECTOR_MACRO_BETAS: Dict[str, float] = {
    'interest_rates_cbsl': 0.45,
    'fx_lkr_stability': 0.25,
    'inflation_purchasing_power': 0.40,
    'fiscal_imf_tax_policy': 0.45,
    'political_stability': 0.50,
    'external_tourism_commodities': 0.30,
}

SECTOR_MACRO_BETAS: Dict[str, Dict[str, float]] = {
    'Banks': {
        'interest_rates_cbsl': 0.70,
        'fx_lkr_stability': 0.35,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.80,
        'political_stability': 0.65,
        'external_tourism_commodities': 0.20,
    },
    'Diversified Financials': {
        'interest_rates_cbsl': 0.80,
        'fx_lkr_stability': 0.30,
        'inflation_purchasing_power': 0.35,
        'fiscal_imf_tax_policy': 0.70,
        'political_stability': 0.60,
        'external_tourism_commodities': 0.20,
    },
    'Insurance': {
        'interest_rates_cbsl': 0.25,
        'fx_lkr_stability': 0.25,
        'inflation_purchasing_power': 0.30,
        'fiscal_imf_tax_policy': 0.55,
        'political_stability': 0.50,
        'external_tourism_commodities': 0.20,
    },
    'Food, Beverage & Tobacco': {
        'interest_rates_cbsl': 0.30,
        'fx_lkr_stability': 0.20,
        'inflation_purchasing_power': 0.65,
        'fiscal_imf_tax_policy': 0.25,
        'political_stability': 0.35,
        'external_tourism_commodities': 0.40,
    },
    'Materials': {
        'interest_rates_cbsl': 0.45,
        'fx_lkr_stability': -0.25,
        'inflation_purchasing_power': 0.30,
        'fiscal_imf_tax_policy': 0.35,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.55,
    },
    'Capital Goods': {
        'interest_rates_cbsl': 0.65,
        'fx_lkr_stability': 0.25,
        'inflation_purchasing_power': 0.40,
        'fiscal_imf_tax_policy': 0.55,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.35,
    },
    'Consumer Services': {
        'interest_rates_cbsl': 0.40,
        'fx_lkr_stability': -0.45,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.90,
    },
    'Retailing': {
        'interest_rates_cbsl': 0.50,
        'fx_lkr_stability': 0.45,
        'inflation_purchasing_power': 0.80,
        'fiscal_imf_tax_policy': 0.35,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.25,
    },
    'Telecommunication Services': {
        'interest_rates_cbsl': 0.45,
        'fx_lkr_stability': 0.35,
        'inflation_purchasing_power': 0.45,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.25,
    },
    'Utilities': {
        'interest_rates_cbsl': 0.50,
        'fx_lkr_stability': 0.30,
        'inflation_purchasing_power': 0.20,
        'fiscal_imf_tax_policy': 0.60,
        'political_stability': 0.65,
        'external_tourism_commodities': 0.20,
    },
    'Energy': {
        'interest_rates_cbsl': 0.35,
        'fx_lkr_stability': 0.50,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.50,
        'political_stability': 0.55,
        'external_tourism_commodities': 0.45,
    },
    'Health Care Equipment & Services': {
        'interest_rates_cbsl': 0.30,
        'fx_lkr_stability': 0.40,
        'inflation_purchasing_power': 0.45,
        'fiscal_imf_tax_policy': 0.30,
        'political_stability': 0.35,
        'external_tourism_commodities': 0.20,
    },
    'Real Estate': {
        'interest_rates_cbsl': 0.80,
        'fx_lkr_stability': 0.20,
        'inflation_purchasing_power': 0.35,
        'fiscal_imf_tax_policy': 0.50,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.30,
    },
    'Transportation': {
        'interest_rates_cbsl': 0.35,
        'fx_lkr_stability': -0.35,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.80,
    },
    'Automobiles & Components': {
        'interest_rates_cbsl': 0.60,
        'fx_lkr_stability': 0.60,
        'inflation_purchasing_power': 0.65,
        'fiscal_imf_tax_policy': 0.45,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.20,
    },
    'Real Estate Management & Development': {
        'interest_rates_cbsl': 0.80,
        'fx_lkr_stability': 0.20,
        'inflation_purchasing_power': 0.35,
        'fiscal_imf_tax_policy': 0.50,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.30,
    },
    'Property & Casualty Insurance': {
        'interest_rates_cbsl': 0.25,
        'fx_lkr_stability': 0.25,
        'inflation_purchasing_power': 0.30,
        'fiscal_imf_tax_policy': 0.55,
        'political_stability': 0.50,
        'external_tourism_commodities': 0.20,
    },
}


def ensure_event_overlays_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS macro_event_overlays (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            sectors_json TEXT,
            symbols_json TEXT,
            score_delta REAL NOT NULL DEFAULT 0.0,
            confidence REAL NOT NULL DEFAULT 0.75,
            source_url TEXT,
            verified INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            notes TEXT,
            created_at TEXT NOT NULL
        )
        '''
    )
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(macro_event_overlays)').fetchall()}
    if 'is_active' not in cols:
        conn.execute('ALTER TABLE macro_event_overlays ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1')
    if 'notes' not in cols:
        conn.execute('ALTER TABLE macro_event_overlays ADD COLUMN notes TEXT')


def _event_row_to_dict(r: sqlite3.Row, now_dt: Optional[datetime] = None) -> Dict[str, Any]:
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    keys = r.keys() if hasattr(r, 'keys') else ()
    try:
        sectors = json.loads(r['sectors_json'] or '[]')
    except Exception:
        sectors = []
    try:
        symbols = json.loads(r['symbols_json'] or '[]')
    except Exception:
        symbols = []
    is_active = bool(r['is_active']) if 'is_active' in keys and r['is_active'] is not None else True
    eff = _parse_event_date(str(r['effective_from']))
    exp = _parse_event_date(str(r['expires_at']))
    is_expired = exp is not None and now > exp
    is_upcoming = eff is not None and now < eff
    status = 'inactive' if not is_active else 'expired' if is_expired else 'upcoming' if is_upcoming else 'active'
    return {
        'id': str(r['id']),
        'title': str(r['title']),
        'category': str(r['category']),
        'effective_from': str(r['effective_from']),
        'expires_at': str(r['expires_at']),
        'sectors': sectors if isinstance(sectors, list) else [],
        'symbols': symbols if isinstance(symbols, list) else [],
        'score_delta': round(clamp(float(r['score_delta'] or 0.0), -10.0, 10.0), 2),
        'confidence': round(clamp(float(r['confidence'] if r['confidence'] is not None else 0.75), 0.1, 1.0), 2),
        'source_url': str(r['source_url'] or ''),
        'verified': bool(r['verified']),
        'is_active': is_active,
        'notes': str(r['notes'] or '') if 'notes' in keys and r['notes'] is not None else '',
        'created_at': str(r['created_at'] or '') if 'created_at' in keys else '',
        'status': status,
    }


def upsert_event_overlay(conn: sqlite3.Connection, event: Dict[str, Any]) -> Dict[str, Any]:
    ensure_event_overlays_table(conn)
    title = str(event.get('title') or '').strip()[:160]
    if not title:
        raise ValueError('Event title is required.')
    eff_raw = str(event.get('effective_from') or '').strip()[:32]
    exp_raw = str(event.get('expires_at') or '').strip()[:32]
    eff_dt = _parse_event_date(eff_raw)
    exp_dt = _parse_event_date(exp_raw)
    if eff_dt is None or exp_dt is None:
        raise ValueError('effective_from and expires_at must be valid YYYY-MM-DD dates.')
    if eff_dt > exp_dt:
        raise ValueError('effective_from must be on or before expires_at.')
    raw_id = str(event.get('id') or '').strip()
    if not raw_id:
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:40] or 'macro-event'
        raw_id = f'{slug}-{eff_raw[:10]}'
    now_iso = datetime.now(timezone.utc).isoformat()
    raw_delta = event.get('score_delta') if event.get('score_delta') is not None else event.get('impact_score')
    score_delta = round(clamp(float(raw_delta if raw_delta is not None else 0.0), -10.0, 10.0), 2)
    confidence = round(clamp(float(event.get('confidence') if event.get('confidence') is not None else 0.75), 0.1, 1.0), 2)
    raw_sectors = event.get('sectors') if event.get('sectors') is not None else (event.get('affected_sectors') or [])
    sectors = [normalize_sector(str(s)) for s in raw_sectors if str(s).strip()]
    symbols = [str(s).strip().upper() for s in (event.get('symbols') or []) if str(s).strip()]
    category = str(event.get('category') or event.get('event_type') or 'political_stability').strip()[:60]
    is_active = 1 if event.get('is_active', True) else 0
    notes = str(event.get('notes') or '').strip()[:500]
    conn.execute(
        '''
        INSERT INTO macro_event_overlays (
            id, title, category, effective_from, expires_at, sectors_json, symbols_json,
            score_delta, confidence, source_url, verified, is_active, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            title = excluded.title,
            category = excluded.category,
            effective_from = excluded.effective_from,
            expires_at = excluded.expires_at,
            sectors_json = excluded.sectors_json,
            symbols_json = excluded.symbols_json,
            score_delta = excluded.score_delta,
            confidence = excluded.confidence,
            source_url = excluded.source_url,
            verified = excluded.verified,
            is_active = excluded.is_active,
            notes = excluded.notes
        ''',
        (
            raw_id,
            title,
            category,
            eff_raw,
            exp_raw,
            json.dumps(sectors),
            json.dumps(symbols),
            score_delta,
            confidence,
            str(event.get('source_url') or '')[:280],
            1 if event.get('verified') else 0,
            is_active,
            notes,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute('SELECT * FROM macro_event_overlays WHERE id = ?', (raw_id,)).fetchone()
    return _event_row_to_dict(row) if row is not None else {
        'id': raw_id,
        'title': title,
        'category': category,
        'effective_from': eff_raw,
        'expires_at': exp_raw,
        'sectors': sectors,
        'symbols': symbols,
        'score_delta': score_delta,
        'confidence': confidence,
        'source_url': str(event.get('source_url') or '')[:280],
        'verified': bool(event.get('verified')),
        'is_active': bool(is_active),
        'notes': notes,
        'status': 'active' if is_active else 'inactive',
    }


def list_all_event_overlays(
    conn: Optional[sqlite3.Connection] = None,
    now_dt: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    db = conn or get_db()
    ensure_event_overlays_table(db)
    rows = db.execute('SELECT * FROM macro_event_overlays ORDER BY created_at DESC, expires_at DESC').fetchall()
    return [_event_row_to_dict(r, now_dt=now_dt) for r in rows]


def update_event_overlay(
    conn: sqlite3.Connection,
    event_id: str,
    patch: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    ensure_event_overlays_table(conn)
    row = conn.execute('SELECT * FROM macro_event_overlays WHERE id = ?', (event_id,)).fetchone()
    if row is None:
        return None
    cur = _event_row_to_dict(row)
    merged = {**cur}
    for k in ('title', 'category', 'effective_from', 'expires_at', 'sectors', 'symbols', 'score_delta', 'confidence', 'source_url', 'verified', 'is_active', 'notes'):
        if k in patch and patch[k] is not None:
            merged[k] = patch[k]
    if 'impact_score' in patch and patch['impact_score'] is not None:
        merged['score_delta'] = patch['impact_score']
    if 'affected_sectors' in patch and patch['affected_sectors'] is not None:
        merged['sectors'] = patch['affected_sectors']
    if 'event_type' in patch and patch['event_type'] is not None:
        merged['category'] = patch['event_type']
    merged['id'] = event_id
    return upsert_event_overlay(conn, merged)


def delete_event_overlay(conn: sqlite3.Connection, event_id: str) -> bool:
    ensure_event_overlays_table(conn)
    cur = conn.execute('DELETE FROM macro_event_overlays WHERE id = ?', (event_id,))
    conn.commit()
    return cur.rowcount > 0


def _parse_event_date(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        if len(s) == 10:
            return datetime.strptime(s, '%Y-%m-%d').replace(tzinfo=timezone.utc)
        norm = s[:-1] + '+00:00' if s.endswith('Z') else s
        dt = datetime.fromisoformat(norm)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def list_active_event_overlays(
    conn: Optional[sqlite3.Connection] = None,
    now_dt: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    db = conn or get_db()
    ensure_event_overlays_table(db)
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    rows = db.execute('SELECT * FROM macro_event_overlays ORDER BY expires_at ASC').fetchall()
    active: List[Dict[str, Any]] = []
    for r in rows:
        item = _event_row_to_dict(r, now_dt=now)
        if not item['is_active']:
            continue
        eff = _parse_event_date(item['effective_from'])
        exp = _parse_event_date(item['expires_at'])
        if exp is None or now > exp:
            continue
        if eff is not None and now < eff:
            continue
        active.append(item)
    return active


def compute_active_event_delta(
    *,
    sector: Optional[str],
    symbol: Optional[str] = None,
    event_overlays: Optional[List[Dict[str, Any]]] = None,
    now_dt: Optional[datetime] = None,
) -> float:
    """Sum active matching event overlay score deltas, clamped strictly to [-10.0, +10.0]."""
    if not event_overlays:
        return 0.0
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    canon_sec = normalize_sector(sector) if sector else ''
    sym_u = str(symbol or '').strip().upper()
    total = 0.0
    for ev in event_overlays:
        if not isinstance(ev, dict):
            continue
        eff = _parse_event_date(str(ev.get('effective_from') or ''))
        exp = _parse_event_date(str(ev.get('expires_at') or ''))
        if exp is None or now > exp:
            continue
        if eff is not None and now < eff:
            continue
        ev_syms = [str(s).strip().upper() for s in (ev.get('symbols') or []) if str(s).strip()]
        ev_secs = [normalize_sector(str(s)) for s in (ev.get('sectors') or []) if str(s).strip()]
        if ev_syms and sym_u not in ev_syms:
            continue
        if ev_secs and canon_sec not in ev_secs:
            continue
        delta = clamp(float(ev.get('score_delta') or 0.0), -10.0, 10.0)
        conf = clamp(float(ev.get('confidence') if ev.get('confidence') is not None else 0.75), 0.1, 1.0)
        total += delta * conf
    return round(clamp(total, -10.0, 10.0), 2)


DEFAULT_SECTOR_TOP10_BETAS: Dict[str, float] = {
    'rates_curve': 0.45,
    'inflation': 0.40,
    'fx_usd_lkr': 0.25,
    'reserves_cover': 0.30,
    'fiscal_tax': 0.40,
    'imf_debt': 0.40,
    'gdp_credit': 0.45,
    'remittances_tourism': 0.30,
    'commodities_freight': 0.25,
    'political_regulatory': 0.45,
}

CANONICAL_20_CSE_SECTORS: Tuple[str, ...] = (
    'Automobiles & Components',
    'Banks',
    'Capital Goods',
    'Commercial & Professional Services',
    'Consumer Durables & Apparel',
    'Consumer Services',
    'Diversified Financials',
    'Energy',
    'Food, Beverage & Tobacco',
    'Health Care Equipment & Services',
    'Household & Personal Products',
    'Insurance',
    'Listed Equity',
    'Materials',
    'Real Estate Management & Development',
    'Retailing',
    'Software & Services',
    'Telecommunication Services',
    'Transportation',
    'Utilities',
)

_REAL_ESTATE_TOP10_BETAS: Dict[str, float] = {
    'rates_curve': 0.75, 'inflation': 0.30, 'fx_usd_lkr': 0.20, 'reserves_cover': 0.25,
    'fiscal_tax': 0.45, 'imf_debt': 0.40, 'gdp_credit': 0.60, 'remittances_tourism': 0.35,
    'commodities_freight': 0.20, 'political_regulatory': 0.65,
}

SECTOR_TOP10_BETAS: Dict[str, Dict[str, float]] = {
    'Banks': {
        'rates_curve': 0.65, 'inflation': 0.20, 'fx_usd_lkr': 0.25, 'reserves_cover': 0.35,
        'fiscal_tax': 0.70, 'imf_debt': 0.75, 'gdp_credit': 0.70, 'remittances_tourism': 0.25,
        'commodities_freight': 0.10, 'political_regulatory': 0.55,
    },
    'Diversified Financials': {
        'rates_curve': 0.75, 'inflation': 0.30, 'fx_usd_lkr': 0.25, 'reserves_cover': 0.30,
        'fiscal_tax': 0.65, 'imf_debt': 0.60, 'gdp_credit': 0.70, 'remittances_tourism': 0.20,
        'commodities_freight': 0.10, 'political_regulatory': 0.50,
    },
    'Insurance': {
        'rates_curve': 0.20, 'inflation': 0.30, 'fx_usd_lkr': 0.25, 'reserves_cover': 0.25,
        'fiscal_tax': 0.50, 'imf_debt': 0.55, 'gdp_credit': 0.40, 'remittances_tourism': 0.20,
        'commodities_freight': 0.10, 'political_regulatory': 0.45,
    },
    'Food, Beverage & Tobacco': {
        'rates_curve': 0.25, 'inflation': 0.65, 'fx_usd_lkr': 0.20, 'reserves_cover': 0.20,
        'fiscal_tax': 0.25, 'imf_debt': 0.20, 'gdp_credit': 0.40, 'remittances_tourism': 0.45,
        'commodities_freight': 0.40, 'political_regulatory': 0.30,
    },
    'Materials': {
        'rates_curve': 0.40, 'inflation': 0.25, 'fx_usd_lkr': -0.30, 'reserves_cover': 0.20,
        'fiscal_tax': 0.30, 'imf_debt': 0.25, 'gdp_credit': 0.45, 'remittances_tourism': 0.25,
        'commodities_freight': 0.50, 'political_regulatory': 0.40,
    },
    'Capital Goods': {
        'rates_curve': 0.60, 'inflation': 0.35, 'fx_usd_lkr': 0.25, 'reserves_cover': 0.30,
        'fiscal_tax': 0.50, 'imf_debt': 0.45, 'gdp_credit': 0.60, 'remittances_tourism': 0.30,
        'commodities_freight': 0.30, 'political_regulatory': 0.65,
    },
    'Consumer Services': {
        'rates_curve': 0.35, 'inflation': 0.20, 'fx_usd_lkr': -0.45, 'reserves_cover': 0.15,
        'fiscal_tax': 0.35, 'imf_debt': 0.30, 'gdp_credit': 0.35, 'remittances_tourism': 0.90,
        'commodities_freight': 0.25, 'political_regulatory': 0.65,
    },
    'Retailing': {
        'rates_curve': 0.45, 'inflation': 0.80, 'fx_usd_lkr': 0.55, 'reserves_cover': 0.50,
        'fiscal_tax': 0.30, 'imf_debt': 0.25, 'gdp_credit': 0.45, 'remittances_tourism': 0.30,
        'commodities_freight': 0.40, 'political_regulatory': 0.40,
    },
    'Telecommunication Services': {
        'rates_curve': 0.40, 'inflation': 0.45, 'fx_usd_lkr': 0.35, 'reserves_cover': 0.25,
        'fiscal_tax': 0.40, 'imf_debt': 0.35, 'gdp_credit': 0.40, 'remittances_tourism': 0.25,
        'commodities_freight': 0.15, 'political_regulatory': 0.40,
    },
    'Utilities': {
        'rates_curve': 0.45, 'inflation': 0.20, 'fx_usd_lkr': 0.30, 'reserves_cover': 0.25,
        'fiscal_tax': 0.55, 'imf_debt': 0.50, 'gdp_credit': 0.25, 'remittances_tourism': 0.15,
        'commodities_freight': 0.35, 'political_regulatory': 0.60,
    },
    'Energy': {
        'rates_curve': 0.30, 'inflation': 0.25, 'fx_usd_lkr': 0.45, 'reserves_cover': 0.45,
        'fiscal_tax': 0.45, 'imf_debt': 0.40, 'gdp_credit': 0.30, 'remittances_tourism': 0.20,
        'commodities_freight': 0.55, 'political_regulatory': 0.50,
    },
    'Health Care Equipment & Services': {
        'rates_curve': 0.25, 'inflation': 0.45, 'fx_usd_lkr': 0.40, 'reserves_cover': 0.35,
        'fiscal_tax': 0.25, 'imf_debt': 0.20, 'gdp_credit': 0.30, 'remittances_tourism': 0.20,
        'commodities_freight': 0.20, 'political_regulatory': 0.30,
    },
    'Real Estate': dict(_REAL_ESTATE_TOP10_BETAS),
    'Real Estate Management & Development': dict(_REAL_ESTATE_TOP10_BETAS),
    'Consumer Durables & Apparel': {
        'rates_curve': 0.30, 'inflation': 0.20, 'fx_usd_lkr': -0.40, 'reserves_cover': 0.15,
        'fiscal_tax': 0.30, 'imf_debt': 0.20, 'gdp_credit': 0.25, 'remittances_tourism': 0.20,
        'commodities_freight': 0.55, 'political_regulatory': 0.35,
    },
    'Commercial & Professional Services': {
        'rates_curve': 0.45, 'inflation': 0.35, 'fx_usd_lkr': 0.15, 'reserves_cover': 0.25,
        'fiscal_tax': 0.50, 'imf_debt': 0.35, 'gdp_credit': 0.60, 'remittances_tourism': 0.25,
        'commodities_freight': 0.20, 'political_regulatory': 0.45,
    },
    'Household & Personal Products': {
        'rates_curve': 0.30, 'inflation': 0.60, 'fx_usd_lkr': 0.45, 'reserves_cover': 0.35,
        'fiscal_tax': 0.35, 'imf_debt': 0.20, 'gdp_credit': 0.35, 'remittances_tourism': 0.25,
        'commodities_freight': 0.45, 'political_regulatory': 0.30,
    },
    'Software & Services': {
        'rates_curve': 0.15, 'inflation': 0.15, 'fx_usd_lkr': -0.55, 'reserves_cover': 0.15,
        'fiscal_tax': 0.45, 'imf_debt': 0.20, 'gdp_credit': 0.25, 'remittances_tourism': 0.15,
        'commodities_freight': 0.05, 'political_regulatory': 0.45,
    },
    'Listed Equity': dict(DEFAULT_SECTOR_TOP10_BETAS),
    'Transportation': {
        'rates_curve': 0.30, 'inflation': 0.25, 'fx_usd_lkr': -0.35, 'reserves_cover': 0.20,
        'fiscal_tax': 0.35, 'imf_debt': 0.25, 'gdp_credit': 0.40, 'remittances_tourism': 0.75,
        'commodities_freight': 0.50, 'political_regulatory': 0.40,
    },
    'Automobiles & Components': {
        'rates_curve': 0.55, 'inflation': 0.65, 'fx_usd_lkr': 0.65, 'reserves_cover': 0.65,
        'fiscal_tax': 0.45, 'imf_debt': 0.35, 'gdp_credit': 0.50, 'remittances_tourism': 0.25,
        'commodities_freight': 0.40, 'political_regulatory': 0.40,
    },
}


def compute_stock_macro_overlay(
    *,
    sector: Optional[str],
    macro_snap: Dict[str, Any],
    debt_to_equity: Optional[float] = None,
    interest_coverage: Optional[float] = None,
    is_net_cash: bool = False,
    mos_pct: float = 0.0,
    roe_pct: float = 0.0,
    symbol: Optional[str] = None,
    event_overlays: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[float, str, float, str]:
    canon_sec = normalize_sector(sector)
    high_leverage = (debt_to_equity is not None and debt_to_equity >= 1.2) or (
        interest_coverage is not None and interest_coverage < 2.5
    )

    t10 = macro_snap.get('top10_macro')
    t10_cats = (
        t10.get('categories')
        if isinstance(t10, dict) and isinstance(t10.get('categories'), list)
        else None
    )
    use_top10 = (
        macro_snap.get('source') != 'manual_override'
        and t10_cats is not None
        and any(
            isinstance(c, dict) and c.get('status') != 'missing' and c.get('score') is not None
            for c in t10_cats
        )
    )

    contributions: List[Tuple[float, str, float]] = []
    weighted_impact = 0.0
    weight_norm = 0.0

    if use_top10 and t10_cats is not None:
        raw_sec_key = str(sector or '').strip()
        betas_10 = dict(
            SECTOR_TOP10_BETAS.get(canon_sec)
            or SECTOR_TOP10_BETAS.get(raw_sec_key)
            or DEFAULT_SECTOR_TOP10_BETAS
        )
        if high_leverage:
            # Bounded <= 1.25x / 1.15x to avoid double-counting against the Quality pillar
            betas_10['rates_curve'] = betas_10.get('rates_curve', 0.45) * 1.25
            betas_10['political_regulatory'] = betas_10.get('political_regulatory', 0.45) * 1.15
        for cat in t10_cats:
            if not isinstance(cat, dict):
                continue
            if cat.get('status') == 'missing' or cat.get('score') is None:
                continue
            ck = str(cat.get('key') or '')
            if ck not in betas_10:
                continue
            c_score = clamp(float(cat['score']), -1.0, 1.0)
            c_conf = clamp(float(cat.get('confidence') if cat.get('confidence') is not None else 0.75), 0.1, 1.0)
            c_w = clamp(float(cat.get('weight') if cat.get('weight') is not None else 0.10), 0.01, 0.50)
            c_fresh = clamp(float(cat.get('freshness_mult') if cat.get('freshness_mult') is not None else 1.0), 0.20, 1.0)
            eff_beta = betas_10[ck]
            if is_net_cash and c_score < 0.0 and ck in ('rates_curve', 'political_regulatory') and eff_beta > 0:
                eff_beta *= 0.65
            if (mos_pct >= 20.0 or roe_pct >= 18.0) and c_score < 0.0 and ck in ('inflation', 'fiscal_tax') and eff_beta > 0:
                eff_beta *= 0.80
            eff_w = abs(eff_beta) * c_w * c_fresh * c_conf
            contrib = eff_beta * c_score * c_w * c_fresh * c_conf
            weighted_impact += contrib
            weight_norm += eff_w
            short_lbl = str(cat.get('label') or ck.replace('_', ' ').title())
            contributions.append((abs(contrib), short_lbl, contrib * 10.0))
        raw_ratio = (weighted_impact / max(1e-6, weight_norm)) if weight_norm > 0 else 0.0
    else:
        # Legacy 6-factor fallback ONLY when top10_macro is absent or manual_override is active
        betas = dict(SECTOR_MACRO_BETAS.get(canon_sec, DEFAULT_SECTOR_MACRO_BETAS))
        factors = macro_snap.get('factors') or []
        factor_map = {str(f['key']): f for f in factors if isinstance(f, dict) and 'key' in f}
        if high_leverage:
            betas['interest_rates_cbsl'] = betas.get('interest_rates_cbsl', 0.45) * 1.25
            betas['political_stability'] = betas.get('political_stability', 0.50) * 1.15

        for k, beta in betas.items():
            f_obj = factor_map.get(k)
            if not f_obj:
                continue
            f_score = clamp(float(f_obj.get('score') or 0.0), -1.0, 1.0)
            f_conf = clamp(float(f_obj.get('confidence') or 0.75), 0.1, 1.0)
            eff_beta = beta
            if is_net_cash and f_score < 0.0 and k in ('interest_rates_cbsl', 'political_stability') and eff_beta > 0:
                eff_beta *= 0.65
            if (mos_pct >= 20.0 or roe_pct >= 18.0) and f_score < 0.0 and k in ('inflation_purchasing_power', 'fiscal_imf_tax_policy') and eff_beta > 0:
                eff_beta *= 0.80
            contrib = eff_beta * f_score * f_conf
            weighted_impact += contrib
            weight_norm += abs(eff_beta) * f_conf
            short_lbl = str(f_obj.get('short_label') or k)
            contributions.append((abs(contrib), short_lbl, contrib))
        raw_ratio = (weighted_impact / max(1.0, weight_norm)) if weight_norm > 0 else 0.0
    raw_tilts = macro_snap.get('sector_tilts') or {}
    sector_tilts: Dict[str, float] = {}
    for sk, sv in raw_tilts.items():
        if sv is None:
            continue
        try:
            sector_tilts[normalize_sector(str(sk))] = clamp(float(sv), -0.25, 0.25)
        except (TypeError, ValueError):
            continue
    raw_scats = macro_snap.get('sector_catalysts') or {}
    if isinstance(raw_scats, dict):
        for sk, sv in raw_scats.items():
            if isinstance(sv, dict) and sv.get('tilt') is not None:
                c_key = normalize_sector(str(sk))
                if c_key not in sector_tilts:
                    try:
                        sector_tilts[c_key] = clamp(float(sv['tilt']), -0.25, 0.25)
                    except (TypeError, ValueError):
                        pass
    ai_tilt = 0.0 if macro_snap.get('_derived_sector_tilts') else sector_tilts.get(canon_sec, 0.0)

    active_events = event_overlays if event_overlays is not None else macro_snap.get('active_event_overlays')
    event_delta = compute_active_event_delta(
        sector=canon_sec,
        symbol=symbol,
        event_overlays=active_events if isinstance(active_events, list) else None,
    )
    blended_ratio = clamp(0.85 * raw_ratio + ai_tilt, -1.0, 1.0)
    impact_score = round(clamp(blended_ratio * 100.0 + event_delta, -100.0, 100.0), 1)
    if impact_score >= 35.0:
        stance = 'Strong Tailwind'
    elif impact_score >= 12.0:
        stance = 'Tailwind'
    elif impact_score > -12.0:
        stance = 'Neutral'
    elif impact_score > -35.0:
        stance = 'Headwind'
    else:
        stance = 'Strong Headwind'

    return_adj_pct = round(clamp(blended_ratio * 4.0, -4.5, 3.5), 2)
    contributions.sort(key=lambda x: x[0], reverse=True)
    driver_parts = [f"{lbl} ({'+' if val >= 0 else ''}{val:.2f})" for mag, lbl, val in contributions[:2] if mag > 0.01]
    if high_leverage:
        driver_parts.append('Leverage sensitivity')
    elif is_net_cash:
        driver_parts.append('Net-cash buffer')
    return impact_score, stance, return_adj_pct, ', '.join(driver_parts) if driver_parts else 'Balanced macro exposure'


def compute_symbol_macro_impact(
    *,
    sector: Optional[str],
    macro_snap: Dict[str, Any],
    db_metrics: Optional[Dict[str, Any]] = None,
    green_flags: Optional[List[str]] = None,
    mos_pct: Optional[float] = None,
) -> Tuple[float, str, float, str]:
    metrics = db_metrics or {}
    g_flags = green_flags or []
    de_raw = metrics.get('debt_equity') if metrics.get('debt_equity') is not None else metrics.get('debt_to_equity')
    ic_raw = metrics.get('interest_coverage')
    roe_raw = metrics.get('roe')
    de_val = float(de_raw) if de_raw is not None else None
    ic_val = float(ic_raw) if ic_raw is not None else None
    roe_val = float(roe_raw) if roe_raw is not None else 0.0
    is_nc = (de_val is not None and de_val <= 0.10) or ('Net Cash' in g_flags)
    return compute_stock_macro_overlay(
        sector=sector,
        macro_snap=macro_snap,
        debt_to_equity=de_val,
        interest_coverage=ic_val,
        is_net_cash=is_nc,
        mos_pct=float(mos_pct) if mos_pct is not None else 0.0,
        roe_pct=roe_val,
    )


SECTOR_MEDIAN_VOL_FALLBACK: Dict[str, float] = {
    'Banks': 0.23,
    'Diversified Financials': 0.29,
    'Insurance': 0.24,
    'Food, Beverage & Tobacco': 0.22,
    'Materials': 0.26,
    'Capital Goods': 0.26,
    'Consumer Services': 0.30,
    'Retailing': 0.26,
    'Telecommunication Services': 0.24,
    'Utilities': 0.22,
    'Energy': 0.27,
    'Health Care Equipment & Services': 0.24,
    'Real Estate': 0.26,
    'Transportation': 0.28,
    'Automobiles & Components': 0.28,
}


def _extract_top10_factor_map(macro_snap: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """Map Top-10 category scores cleanly from top10_macro, falling back to 6-factor vector."""
    out: Dict[str, Optional[float]] = {
        'rates_curve': None,
        'inflation': None,
        'fx_usd_lkr': None,
        'reserves_cover': None,
        'fiscal_tax': None,
        'imf_debt': None,
        'gdp_credit': None,
        'remittances_tourism': None,
        'commodities_freight': None,
        'political_regulatory': None,
    }
    t10 = macro_snap.get('top10_macro')
    if isinstance(t10, dict) and isinstance(t10.get('categories'), list):
        for cat in t10['categories']:
            if isinstance(cat, dict) and cat.get('key') in out and cat.get('score') is not None:
                out[str(cat['key'])] = clamp(float(cat['score']), -1.0, 1.0)
    fmap = {
        str(f['key']): clamp(float(f.get('score') or 0.0), -1.0, 1.0)
        for f in (macro_snap.get('factors') or [])
        if isinstance(f, dict) and 'key' in f and f.get('score') is not None
    }
    if out['rates_curve'] is None and 'interest_rates_cbsl' in fmap:
        out['rates_curve'] = fmap['interest_rates_cbsl']
    if out['inflation'] is None and 'inflation_purchasing_power' in fmap:
        out['inflation'] = fmap['inflation_purchasing_power']
    if out['fx_usd_lkr'] is None and 'fx_lkr_stability' in fmap:
        out['fx_usd_lkr'] = fmap['fx_lkr_stability']
    if out['fiscal_tax'] is None and 'fiscal_imf_tax_policy' in fmap:
        out['fiscal_tax'] = fmap['fiscal_imf_tax_policy']
    if out['political_regulatory'] is None and 'political_stability' in fmap:
        out['political_regulatory'] = fmap['political_stability']
    if out['remittances_tourism'] is None and 'external_tourism_commodities' in fmap:
        out['remittances_tourism'] = fmap['external_tourism_commodities']
    return out


def compute_macro_interactions(macro_snap: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Compute non-linear CSE factor-combination interaction regimes."""
    fv = _extract_top10_factor_map(macro_snap)
    rates = fv['rates_curve']
    infl = fv['inflation']
    fx = fv['fx_usd_lkr']
    res = fv['reserves_cover']
    comm = fv['commodities_freight']
    gdp = fv['gdp_credit']
    debt = fv['imf_debt']
    fiscal = fv['fiscal_tax']
    pol = fv['political_regulatory']

    # 1. Stagflation Squeeze: rates < 0 AND inflation < 0
    stag_active = (rates is not None and rates < 0.0) and (infl is not None and infl < 0.0)
    stag_int = round(clamp(math.sqrt(abs(rates) * abs(infl)), 0.0, 1.0), 3) if stag_active else 0.0

    # 2. FX Import Shock: fx < 0 AND (reserves < 0 OR commodities < 0)
    aux_neg = min(
        v for v in [res if (res is not None and res < 0.0) else 0.0, comm if (comm is not None and comm < 0.0) else 0.0]
    )
    fx_shock_active = (fx is not None and fx < 0.0) and (aux_neg < 0.0)
    fx_shock_int = round(clamp(math.sqrt(abs(fx) * abs(aux_neg)), 0.0, 1.0), 3) if fx_shock_active else 0.0

    # 3. Credit Easing Tailwind: rates > 0 AND gdp_credit > 0
    ease_active = (rates is not None and rates > 0.0) and (gdp is not None and gdp > 0.0)
    ease_int = round(clamp(math.sqrt(rates * gdp), 0.0, 1.0), 3) if ease_active else 0.0

    # 4. Sovereign / Fiscal Stress: imf_debt < 0 AND (fiscal < 0 OR political < 0)
    sov_aux = min(
        v for v in [fiscal if (fiscal is not None and fiscal < 0.0) else 0.0, pol if (pol is not None and pol < 0.0) else 0.0]
    )
    sov_active = (debt is not None and debt < 0.0) and (sov_aux < 0.0)
    sov_int = round(clamp(math.sqrt(abs(debt) * abs(sov_aux)), 0.0, 1.0), 3) if sov_active else 0.0

    return {
        'stagflation_squeeze': {
            'active': stag_active,
            'label': 'Stagflation Squeeze',
            'intensity': stag_int,
            'sectors': ['Retailing', 'Materials', 'Capital Goods', 'Diversified Financials', 'Automobiles & Components'],
        },
        'fx_import_shock': {
            'active': fx_shock_active,
            'label': 'FX Import Shock',
            'intensity': fx_shock_int,
            'sectors': ['Retailing', 'Energy', 'Automobiles & Components', 'Health Care Equipment & Services'],
        },
        'credit_easing_tailwind': {
            'active': ease_active,
            'label': 'Credit Easing Tailwind',
            'intensity': ease_int,
            'sectors': ['Banks', 'Diversified Financials', 'Real Estate', 'Capital Goods'],
        },
        'sovereign_fiscal_stress': {
            'active': sov_active,
            'label': 'Sovereign / Fiscal Stress',
            'intensity': sov_int,
            'sectors': ['Banks', 'Diversified Financials', 'Utilities', 'Insurance'],
        },
    }


def compute_stock_macro_price_band(
    *,
    price: Optional[float],
    sector: Optional[str],
    macro_snap: Dict[str, Any],
    fair_value: Optional[float] = None,
    mos_pct: Optional[float] = None,
    base_annual_vol: Optional[float] = None,
    debt_to_equity: Optional[float] = None,
    interest_coverage: Optional[float] = None,
    is_net_cash: bool = False,
    roe_pct: Optional[float] = None,
    flags: Optional[List[str]] = None,
    symbol: Optional[str] = None,
    event_overlays: Optional[List[Dict[str, Any]]] = None,
    horizon_years: float = 1.0,
    risk_free_rate: float = 0.095,
) -> Dict[str, Any]:
    """Compute stock-level Bear/Base/Bull macro price levels and GJR-GARCH-inspired asymmetric risk."""
    canon_sec = normalize_sector(sector)
    flag_set = set(flags or [])
    m_score, m_stance, _, m_drivers = compute_stock_macro_overlay(
        sector=canon_sec,
        macro_snap=macro_snap,
        debt_to_equity=debt_to_equity,
        interest_coverage=interest_coverage,
        is_net_cash=is_net_cash,
        mos_pct=float(mos_pct or 0.0),
        roe_pct=float(roe_pct or 0.0),
        symbol=symbol,
        event_overlays=event_overlays,
    )

    interactions = macro_snap.get('interactions') or compute_macro_interactions(macro_snap)
    inter_adj = 0.0
    inter_labels: List[str] = []
    if interactions['stagflation_squeeze']['active'] and canon_sec in interactions['stagflation_squeeze']['sectors']:
        inter_adj -= 8.0 * interactions['stagflation_squeeze']['intensity']
        inter_labels.append('Stagflation Squeeze')
    if interactions['fx_import_shock']['active']:
        if canon_sec in interactions['fx_import_shock']['sectors']:
            inter_adj -= 7.0 * interactions['fx_import_shock']['intensity']
            inter_labels.append('FX Import Shock')
        elif canon_sec in ('Consumer Services', 'Materials', 'Transportation'):
            inter_adj += 3.0 * interactions['fx_import_shock']['intensity']
    if interactions['credit_easing_tailwind']['active'] and canon_sec in interactions['credit_easing_tailwind']['sectors']:
        inter_adj += 7.5 * interactions['credit_easing_tailwind']['intensity']
        inter_labels.append('Credit Easing')
    if interactions['sovereign_fiscal_stress']['active']:
        pen = 6.0 if canon_sec in interactions['sovereign_fiscal_stress']['sectors'] else 3.0
        inter_adj -= pen * interactions['sovereign_fiscal_stress']['intensity']
        inter_labels.append('Sovereign Stress')

    raw_impact = clamp(m_score + inter_adj, -100.0, 100.0)

    # Research Prior #5 Quality Gate: cap positive macro tailwinds <= 25% on loss-making/distressed firms
    severe_distress = {'Negative Equity', 'Going Concern / Audit Flag', 'Altman Distress Zone', 'Paper-Profit Trap'}
    weak_fundamentals = (roe_pct is not None and roe_pct < 0.0) or bool(flag_set & severe_distress)
    if weak_fundamentals and raw_impact > 0.0:
        raw_impact *= 0.25
        inter_labels.append('Quality-gated tailwind')

    eff_impact = round(raw_impact, 1)
    if eff_impact >= 35.0:
        stance = 'Strong Tailwind'
    elif eff_impact >= 12.0:
        stance = 'Tailwind'
    elif eff_impact > -12.0:
        stance = 'Neutral'
    elif eff_impact > -35.0:
        stance = 'Headwind'
    else:
        stance = 'Strong Headwind'

    # Bounded annualized expected return/drift shift in [-6.0%, +4.5%]
    delta_mu_pct = round(clamp((eff_impact / 100.0) * 6.0, -6.0, 4.5), 2)
    delta_mu = delta_mu_pct / 100.0

    # GJR-GARCH / TGARCH-inspired asymmetric volatility split
    sigma_0 = (
        clamp(float(base_annual_vol), 0.12, 0.85)
        if (base_annual_vol is not None and math.isfinite(float(base_annual_vol)) and float(base_annual_vol) > 0.0)
        else SECTOR_MEDIAN_VOL_FALLBACK.get(canon_sec, 0.25)
    )
    high_lev = (debt_to_equity is not None and debt_to_equity >= 1.2) or (
        interest_coverage is not None and interest_coverage < 2.5
    )
    is_fin_high_beta = canon_sec in ('Diversified Financials', 'Banks')
    sov_int = float(interactions['sovereign_fiscal_stress']['intensity']) if interactions['sovereign_fiscal_stress']['active'] else 0.0

    if eff_impact < 0.0 or sov_int > 0.0:
        stress = abs(min(0.0, eff_impact)) / 100.0
        extra_amp = (0.08 if high_lev else 0.0) + (0.05 if is_fin_high_beta else 0.0)
        downside_mult = clamp(1.0 + stress * (0.45 + extra_amp) + sov_int * 0.18, 1.0, 1.45)
        upside_mult = clamp(1.0 + stress * 0.06, 0.95, 1.10)
    else:
        relief = eff_impact / 100.0
        downside_mult = clamp(1.0 - relief * 0.15, 0.85, 1.0)
        upside_mult = clamp(1.0 + relief * 0.10, 1.0, 1.12)

    sigma_down = sigma_0 * downside_mult
    sigma_up = sigma_0 * upside_mult
    macro_vol_annual_pct = round((0.60 * sigma_down + 0.40 * sigma_up) * 100.0, 2)

    # Heavy-tailed Student-t 95% tail factor (~1.85 vs Gaussian 1.645)
    t_sqrt = math.sqrt(max(0.25, float(horizon_years)))
    z_down_95 = 1.85
    z_up_80 = 1.05
    z_down_80 = 1.15

    # Fundamental pull (strictly bounded so distressed/unanchored stocks cannot project absurd upside)
    fv_pull = 0.0
    if price and price > 0 and fair_value and fair_value > 0:
        fv_gap = (fair_value - price) / price
        fv_pull = clamp(fv_gap * 0.25, -0.15, 0.22)
    mu_base = clamp(float(risk_free_rate) * 0.65 + fv_pull + delta_mu, -0.25, 0.28)
    mu_env = clamp(mu_base, -0.18, 0.20)

    downside_risk_95 = clamp(1.0 - math.exp(min(0.0, delta_mu * horizon_years) - z_down_95 * sigma_down * t_sqrt), 0.02, 0.85)
    stress_dd = clamp(downside_risk_95 * 1.18, 0.03, 0.90)
    macro_downside_risk_pct = round(downside_risk_95 * 100.0, 2)
    macro_stress_drawdown_pct = round(stress_dd * 100.0, 2)

    if macro_downside_risk_pct >= 45.0 or (eff_impact <= -35.0 and high_lev):
        risk_level = 'High'
    elif macro_downside_risk_pct >= 34.0 or eff_impact <= -20.0:
        risk_level = 'Elevated'
    elif macro_downside_risk_pct >= 24.0:
        risk_level = 'Moderate'
    else:
        risk_level = 'Low'

    p_bear: Optional[float] = None
    p_base: Optional[float] = None
    p_bull: Optional[float] = None
    upside_pct: Optional[float] = None
    base_upside_pct: Optional[float] = None
    downside_pct: Optional[float] = None
    rr_ratio: Optional[float] = None

    if price is not None and math.isfinite(float(price)) and float(price) > 0.0:
        p0 = float(price)
        p_base_raw = p0 * math.exp(mu_base * horizon_years)
        p_bear_raw = p0 * math.exp(mu_env * horizon_years - z_down_80 * sigma_down * t_sqrt)
        p_bull_raw = p0 * math.exp(mu_env * horizon_years + z_up_80 * sigma_up * t_sqrt)
        # Ensure strict ordering bear < base < bull
        p_bear_raw = min(p_bear_raw, p_base_raw * 0.96)
        p_bull_raw = max(p_bull_raw, p_base_raw * 1.04)
        p_bear = round(max(0.01, p_bear_raw), 2)
        p_base = round(max(0.01, p_base_raw), 2)
        p_bull = round(max(0.01, p_bull_raw), 2)
        upside_pct = round(((p_bull - p0) / p0) * 100.0, 2)
        base_upside_pct = round(((p_base - p0) / p0) * 100.0, 2)
        downside_pct = round(((p_bear - p0) / p0) * 100.0, 2)
        rr_ratio = round(max(0.0, base_upside_pct) / max(1.0, abs(downside_pct)), 2)

    combined_drivers = ', '.join(dict.fromkeys([d for d in ([m_drivers] + inter_labels) if d]))[:240]
    return {
        'macro_impact_score': eff_impact,
        'macro_stance': stance,
        'macro_drivers': combined_drivers,
        'macro_return_shift_pct': delta_mu_pct,
        'macro_vol_annual_pct': macro_vol_annual_pct,
        'downside_vol_mult': round(downside_mult, 3),
        'upside_vol_mult': round(upside_mult, 3),
        'macro_downside_risk_pct': macro_downside_risk_pct,
        'macro_stress_drawdown_pct': macro_stress_drawdown_pct,
        'macro_risk_level': risk_level,
        'macro_price_bear': p_bear,
        'macro_price_base': p_base,
        'macro_price_bull': p_bull,
        'macro_upside_pct': upside_pct,
        'macro_base_upside_pct': base_upside_pct,
        'macro_downside_pct': downside_pct,
        'macro_risk_reward_ratio': rr_ratio,
        'quality_gated': bool(weak_fundamentals),
    }


def apply_bounded_macro_rating_adjustment(
    composite: Optional[float],
    rating: str,
    rating_eligible: bool,
    flags: List[str],
    macro_impact_score: float,
    macro_risk_level: Optional[str] = None,
    macro_risk_reward_ratio: Optional[float] = None,
) -> Tuple[Optional[float], str]:
    """Bounded [-6.0, +6.0] composite adjustment with asymmetric macro risk downgrade gate."""
    if composite is None:
        return None, rating
    macro_pts = round(clamp(macro_impact_score * 0.06, -6.0, 6.0), 1)
    adjusted_comp = round(clamp(float(composite) + macro_pts, 0.0, 100.0), 1)
    if not rating_eligible:
        return adjusted_comp, rating
    severe = {'Negative Equity', 'Going Concern / Audit Flag', 'Altman Distress Zone', 'Paper-Profit Trap'}
    if any(f in severe for f in flags):
        return adjusted_comp, rating
    next_rating = rating
    risk_downgrade = (
        macro_impact_score <= -35.0
        or macro_risk_level == 'High'
        or (macro_risk_reward_ratio is not None and macro_risk_reward_ratio < 0.85)
    )
    if risk_downgrade and rating == 'Strong Buy':
        next_rating = 'Buy'
    return adjusted_comp, next_rating

MACRO_FACTORS_META: List[Dict[str, str]] = [
    {
        'key': 'interest_rates_cbsl',
        'label': 'CBSL Policy & T-Bill Rates',
        'short_label': 'CBSL Rates',
    },
    {
        'key': 'fx_lkr_stability',
        'label': 'LKR / USD & FX Reserves',
        'short_label': 'FX / LKR',
    },
    {
        'key': 'inflation_purchasing_power',
        'label': 'Inflation & Consumer Demand',
        'short_label': 'Inflation',
    },
    {
        'key': 'fiscal_imf_tax_policy',
        'label': 'IMF Program & Fiscal/Tax Policy',
        'short_label': 'IMF & Tax',
    },
    {
        'key': 'political_stability',
        'label': 'Political & Policy Continuity',
        'short_label': 'Political',
    },
    {
        'key': 'external_tourism_commodities',
        'label': 'Tourism, Tea & Global Trade',
        'short_label': 'Tourism & Trade',
    },
]

FACTOR_KEYS = [f['key'] for f in MACRO_FACTORS_META]

DEFAULT_BASELINE_FACTORS: List[Dict[str, Any]] = [
    {
        'key': 'interest_rates_cbsl',
        'label': 'CBSL Policy & T-Bill Rates',
        'score': 0.35,
        'confidence': 0.80,
        'trend': 'Easing',
        'rationale': 'Accommodative CBSL OPR and lower T-bill yields support credit growth and equity multiples.',
    },
    {
        'key': 'fx_lkr_stability',
        'label': 'LKR / USD & FX Reserves',
        'score': 0.25,
        'confidence': 0.75,
        'trend': 'Stable',
        'rationale': 'Gross official reserves and remittance inflows keep LKR/USD relatively anchored.',
    },
    {
        'key': 'inflation_purchasing_power',
        'label': 'Inflation & Consumer Demand',
        'score': 0.20,
        'confidence': 0.75,
        'trend': 'Benign',
        'rationale': 'Low headline inflation aids real disposable income recovery after prior cost-of-living shocks.',
    },
    {
        'key': 'fiscal_imf_tax_policy',
        'label': 'IMF Program & Fiscal/Tax Policy',
        'score': 0.25,
        'confidence': 0.75,
        'trend': 'On Track',
        'rationale': 'Continued IMF EFF compliance and debt restructuring anchor sovereign risk, offset by elevated corporate taxes.',
    },
    {
        'key': 'political_stability',
        'label': 'Political & Policy Continuity',
        'score': 0.15,
        'confidence': 0.70,
        'trend': 'Stable',
        'rationale': 'Parliamentary majority reduces near-term policy reversal risk while investors watch SOE and tariff reforms.',
    },
    {
        'key': 'external_tourism_commodities',
        'label': 'Tourism, Tea & Global Trade',
        'score': 0.35,
        'confidence': 0.80,
        'trend': 'Improving',
        'rationale': 'Strong tourist arrivals and resilient tea/apparel exports bolster external current account.',
    },
]


def ensure_macro_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS macro_regime_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            as_of_date TEXT NOT NULL,
            source TEXT NOT NULL,
            regime_label TEXT NOT NULL,
            overall_macro_score REAL NOT NULL,
            volatility_multiplier REAL NOT NULL,
            factors_json TEXT NOT NULL,
            sector_tilts_json TEXT NOT NULL,
            summary TEXT NOT NULL,
            catalysts_json TEXT NOT NULL,
            official_indicators_json TEXT,
            sources_json TEXT,
            forward_risks_json TEXT,
            sector_catalysts_json TEXT,
            created_at TEXT NOT NULL
        )
        '''
    )
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(macro_regime_snapshots)').fetchall()}
    if 'official_indicators_json' not in cols:
        conn.execute('ALTER TABLE macro_regime_snapshots ADD COLUMN official_indicators_json TEXT')
    if 'sources_json' not in cols:
        conn.execute('ALTER TABLE macro_regime_snapshots ADD COLUMN sources_json TEXT')
    if 'forward_risks_json' not in cols:
        conn.execute('ALTER TABLE macro_regime_snapshots ADD COLUMN forward_risks_json TEXT')
    if 'sector_catalysts_json' not in cols:
        conn.execute('ALTER TABLE macro_regime_snapshots ADD COLUMN sector_catalysts_json TEXT')


def derive_political_regulatory_score(
    indicators: Dict[str, Dict[str, Any]],
    *,
    c_fis_obj: Optional[Dict[str, Any]] = None,
) -> Optional[Tuple[float, str, str, str]]:
    """Deterministically derive bounded [-1.0, +1.0] political/regulatory score from grounded signals."""
    parts: List[float] = []
    src_org = 'IMF / Sovereign Assessment'
    src_url = 'https://www.imf.org/external/datamapper/profile/LKA'
    as_of = ''

    imf_obj = indicators.get('imf_eff_review') if isinstance(indicators.get('imf_eff_review'), dict) else None
    if imf_obj and imf_obj.get('text_value'):
        txt = str(imf_obj['text_value']).lower()
        if any(w in txt for w in ('stall', 'suspend', 'delay', 'miss', 'fail', 'cancel')):
            parts.append(-0.45)
        elif any(w in txt for w in ('complet', 'approv', 'board', 'staff-level', 'on track', 'review')):
            parts.append(0.30)
        as_of = str(imf_obj.get('as_of_date') or '')[:16]
        src_org = str(imf_obj.get('source_org') or src_org)
        src_url = str(imf_obj.get('source_url') or src_url)

    sov_obj = indicators.get('sovereign_rating') if isinstance(indicators.get('sovereign_rating'), dict) else None
    if sov_obj and sov_obj.get('text_value'):
        stxt = str(sov_obj['text_value']).lower()
        if any(w in stxt for w in ('upgrade', 'positive', 'ccc+', 'b-', 'b ', 'stable outlook')):
            parts.append(0.35)
        elif any(w in stxt for w in ('downgrade', 'negative', 'default', 'sd', 'rd', 'selective default')):
            parts.append(-0.55)
        elif 'affirm' in stxt:
            parts.append(0.10)
        if not as_of:
            as_of = str(sov_obj.get('as_of_date') or '')[:16]
        if sov_obj.get('source_url'):
            src_url = str(sov_obj['source_url'])
        if sov_obj.get('source_org'):
            src_org = str(sov_obj['source_org'])

    if c_fis_obj and isinstance(c_fis_obj.get('political_stability'), dict):
        ps_raw = c_fis_obj['political_stability'].get('score')
        if ps_raw is not None:
            try:
                parts.append(clamp(float(ps_raw), -1.0, 1.0))
            except (TypeError, ValueError):
                pass

    if not parts:
        return None
    return (round(clamp(sum(parts) / len(parts), -1.0, 1.0), 3), src_org, src_url, as_of)


def _derive_regime_metrics(factors: List[Dict[str, Any]]) -> Tuple[float, float, str]:
    if not factors:
        return 0.0, 1.0, 'Neutral / Mixed'
    weighted_sum = 0.0
    weight_total = 0.0
    for f in factors:
        fkey = str(f.get('key') or '')
        sc = clamp(float(f.get('score') or 0.0), -1.0, 1.0)
        cf = clamp(float(f.get('confidence') or 0.75), 0.2, 1.0)
        struct_w = float(MACRO_CATEGORY_WEIGHTS.get(fkey, 1.0 / max(1, len(factors))))
        age_raw = f.get('staleness_days')
        fresh_mult = compute_freshness_multiplier(fkey, int(age_raw)) if isinstance(age_raw, (int, float)) else 1.0
        eff_w = struct_w * cf * fresh_mult
        weighted_sum += sc * eff_w
        weight_total += eff_w
    avg_score = weighted_sum / max(1e-6, weight_total)
    overall_score = round(clamp(avg_score * 100.0, -100.0, 100.0), 1)
    pol_score = next((float(f.get('score') or 0.0) for f in factors if f.get('key') == 'political_stability'), 0.0)
    fx_score = next((float(f.get('score') or 0.0) for f in factors if f.get('key') == 'fx_lkr_stability'), 0.0)
    stress = max(0.0, -avg_score) * 0.35 + max(0.0, -pol_score) * 0.15 + max(0.0, -fx_score) * 0.10
    relief = max(0.0, avg_score) * 0.18
    vol_mult = round(clamp(1.0 + stress - relief, 0.85, 1.40), 3)

    if overall_score >= 30.0:
        label = 'IMF Recovery / Easing'
    elif overall_score >= 10.0:
        label = 'Constructive / Gradual Recovery'
    elif overall_score > -15.0:
        label = 'Neutral / Mixed'
    elif overall_score > -40.0:
        label = 'Cautious / Tightening'
    else:
        label = 'High Macro/Political Risk'
    return overall_score, vol_mult, label


def _normalize_factors(raw_factors: Any, base_factors: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    by_key: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_factors, list):
        for item in raw_factors:
            if isinstance(item, dict) and item.get('key'):
                by_key[str(item['key'])] = item
    elif isinstance(raw_factors, dict):
        for k, v in raw_factors.items():
            if isinstance(v, dict):
                by_key[str(k)] = v
            else:
                by_key[str(k)] = {'score': v}

    fallback_map = {f['key']: f for f in (base_factors or DEFAULT_BASELINE_FACTORS)}
    out: List[Dict[str, Any]] = []
    for meta in MACRO_FACTORS_META:
        k = meta['key']
        src = by_key.get(k, {})
        fb = fallback_map.get(k, {})
        score = round(clamp(float(src.get('score', fb.get('score', 0.0))), -1.0, 1.0), 3)
        conf = round(clamp(float(src.get('confidence', fb.get('confidence', 0.75))), 0.1, 1.0), 2)
        trend = str(src.get('trend') or fb.get('trend') or ('Supportive' if score > 0.15 else 'Headwind' if score < -0.15 else 'Neutral'))[:40]
        rationale = str(src.get('rationale') or fb.get('rationale') or '')[:260]
        default_method = 'Official Math' if k in ('interest_rates_cbsl', 'fx_lkr_stability', 'inflation_purchasing_power', 'external_tourism_commodities') else 'Grounded Rubric (Temp 0)'
        method = str(src.get('method') or fb.get('method') or default_method)[:40]
        out.append(
            {
                'key': k,
                'label': meta['label'],
                'short_label': meta['short_label'],
                'score': score,
                'confidence': conf,
                'trend': trend,
                'rationale': rationale,
                'method': method,
            }
        )
    return out


def snap_rubric_tier(raw_score: Any) -> float:
    val = clamp(float(raw_score or 0.0), -1.0, 1.0)
    tiers = (-1.0, -0.5, 0.0, 0.5, 1.0)
    return min(tiers, key=lambda t: abs(t - val))


def _filter_allowlisted_sources(raw_sources: Any) -> List[Dict[str, str]]:
    if not isinstance(raw_sources, list):
        return []
    out: List[Dict[str, str]] = []
    seen_urls: set[str] = set()
    for item in raw_sources:
        if not isinstance(item, dict):
            continue
        url = str(item.get('url') or '').strip()
        org = str(item.get('organization') or '').strip()
        title = str(item.get('title') or '').strip()
        dt = str(item.get('date') or '').strip()
        tier = classify_source_tier(url, org)
        if tier is None:
            continue
        if url and url in seen_urls:
            continue
        if url:
            seen_urls.add(url)
        out.append(
            {
                'organization': org[:80] or 'Official Source',
                'tier': tier,
                'title': title[:140] or org[:80],
                'url': url[:300],
                'date': dt[:32],
            }
        )
    return out[:15]


def _baseline_snapshot() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    factors = _normalize_factors(DEFAULT_BASELINE_FACTORS)
    overall, vol_mult, label = _derive_regime_metrics(factors)
    return {
        'id': None,
        'as_of_date': now.date().isoformat(),
        'source': 'default_baseline',
        'regime_label': label,
        'overall_macro_score': overall,
        'volatility_multiplier': vol_mult,
        'factors': factors,
        'sector_tilts': {},
        'summary': (
            'Sri Lanka baseline regime reflects gradual post-crisis recovery under IMF EFF continuity, '
            'accommodative CBSL rates, improving tourism inflows, and stable LKR liquidity.'
        ),
        'catalysts': [
            'CBSL monetary easing supporting credit & valuation expansion',
            'Tourism arrivals and worker remittances anchoring FX stability',
            'Corporate tax & utility tariff policy continuity watchpoints',
        ],
        'created_at': now.isoformat(),
    }


def _row_to_snapshot(row: sqlite3.Row) -> Dict[str, Any]:
    factors_raw = json.loads(row['factors_json'])
    sector_tilts = json.loads(row['sector_tilts_json'])
    catalysts = json.loads(row['catalysts_json'])
    keys = row.keys() if hasattr(row, 'keys') else ()
    ind_raw = json.loads(row['official_indicators_json']) if ('official_indicators_json' in keys and row['official_indicators_json']) else {}
    src_raw = json.loads(row['sources_json']) if ('sources_json' in keys and row['sources_json']) else []
    fwd_raw = json.loads(row['forward_risks_json']) if ('forward_risks_json' in keys and row['forward_risks_json']) else []
    scat_raw = json.loads(row['sector_catalysts_json']) if ('sector_catalysts_json' in keys and row['sector_catalysts_json']) else {}
    norm_tilts: Dict[str, float] = {}
    for k, v in (sector_tilts or {}).items():
        if v is None:
            continue
        try:
            norm_tilts[normalize_sector(str(k))] = round(clamp(float(v), -0.25, 0.25), 3)
        except (TypeError, ValueError):
            continue
    norm_cats: Dict[str, str] = {}
    if isinstance(scat_raw, dict):
        for k, v in scat_raw.items():
            c_sec = normalize_sector(str(k))
            if isinstance(v, dict):
                if v.get('tilt') is not None and c_sec not in norm_tilts:
                    try:
                        norm_tilts[c_sec] = round(clamp(float(v['tilt']), -0.25, 0.25), 3)
                    except (TypeError, ValueError):
                        pass
                cat_txt = v.get('catalyst') or v.get('summary') or v.get('note') or ''
                if str(cat_txt).strip():
                    norm_cats[c_sec] = str(cat_txt)[:160]
            elif v is not None and str(v).strip():
                norm_cats[c_sec] = str(v)[:160]
    return {
        'id': int(row['id']),
        'as_of_date': str(row['as_of_date']),
        'source': str(row['source']),
        'regime_label': str(row['regime_label']),
        'overall_macro_score': float(row['overall_macro_score']),
        'volatility_multiplier': float(row['volatility_multiplier']),
        'factors': _normalize_factors(factors_raw),
        'sector_tilts': norm_tilts,
        'summary': str(row['summary']),
        'catalysts': [str(c) for c in (catalysts or [])][:5],
        'official_indicators': ind_raw if isinstance(ind_raw, dict) else {},
        'sources': src_raw if isinstance(src_raw, list) else [],
        'forward_risks': [str(x) for x in (fwd_raw or [])][:6] if isinstance(fwd_raw, list) else [],
        'sector_catalysts': norm_cats,
        'created_at': str(row['created_at']),
    }


def _save_snapshot(conn: sqlite3.Connection, snap: Dict[str, Any]) -> Dict[str, Any]:
    ensure_macro_table(conn)
    cur = conn.execute(
        '''
        INSERT INTO macro_regime_snapshots (
            as_of_date, source, regime_label, overall_macro_score,
            volatility_multiplier, factors_json, sector_tilts_json,
            summary, catalysts_json, official_indicators_json, sources_json,
            forward_risks_json, sector_catalysts_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            snap['as_of_date'],
            snap['source'],
            snap['regime_label'],
            float(snap['overall_macro_score']),
            float(snap['volatility_multiplier']),
            json.dumps(snap['factors']),
            json.dumps(snap.get('sector_tilts') or {}),
            snap['summary'],
            json.dumps(snap.get('catalysts') or []),
            json.dumps(snap.get('official_indicators') or {}),
            json.dumps(snap.get('sources') or []),
            json.dumps(snap.get('forward_risks') or []),
            json.dumps(snap.get('sector_catalysts') or {}),
            snap['created_at'],
        ),
    )
    snap['id'] = int(cur.lastrowid) if cur.lastrowid else None
    if snap['id'] is not None:
        _mcols = {r[1] for r in conn.execute('PRAGMA table_info(macro_regime_snapshots)').fetchall()}
        if 'sync_status' in _mcols:
            conn.execute(
                "UPDATE macro_regime_snapshots SET sync_status = 'pending', updated_at = ? WHERE id = ?",
                (snap['created_at'], snap['id']),
            )
    conn.commit()
    return snap


def compute_sector_macro_impacts(
    macro_snap: Dict[str, Any],
    event_overlays: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Compute differentiated macro impact across all 20 canonical CSE sectors."""
    overlays = event_overlays if event_overlays is not None else macro_snap.get('active_event_overlays')
    if not isinstance(overlays, list):
        overlays = []
    sectors = list(CANONICAL_20_CSE_SECTORS)
    if 'Plantations' not in sectors:
        sectors.append('Plantations')
    results: List[Dict[str, Any]] = []
    for sec in sectors:
        lookup_sec = 'Food, Beverage & Tobacco' if sec == 'Plantations' else sec
        score, stance, ret_adj, drivers = compute_stock_macro_overlay(
            sector=lookup_sec,
            macro_snap=macro_snap,
            event_overlays=overlays,
        )
        ev_cnt = sum(
            1
            for ev in overlays
            if isinstance(ev, dict)
            and (
                not ev.get('sectors')
                or normalize_sector(sec) in [normalize_sector(str(s)) for s in (ev.get('sectors') or [])]
            )
            and not ev.get('symbols')
        )
        results.append(
            {
                'sector': sec,
                'macro_impact_score': score,
                'macro_stance': stance,
                'expected_return_adj_pct': ret_adj,
                'top_drivers': drivers,
                'active_event_count': ev_cnt,
            }
        )
    results.sort(key=lambda x: x['macro_impact_score'], reverse=True)
    return results


def derive_sector_tilts_from_impacts(
    macro_snap: Dict[str, Any],
    event_overlays: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, float]:
    """Derive bounded [-0.25, +0.25] tilts across all 20 canonical CSE sectors without double-counting."""
    clean_snap = {**macro_snap, 'sector_tilts': {}, '_derived_sector_tilts': True}
    impacts = compute_sector_macro_impacts(clean_snap, event_overlays=event_overlays)
    out: Dict[str, float] = {}
    for item in impacts:
        sec = str(item.get('sector') or '')
        if sec not in CANONICAL_20_CSE_SECTORS:
            continue
        out[sec] = round(clamp(float(item.get('macro_impact_score') or 0.0) / 100.0, -0.25, 0.25), 3)
    return out


def _spearman_rank_ic(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    if n < 2:
        return None

    def _ranks(vals: List[float]) -> List[float]:
        order = sorted(range(n), key=lambda i: vals[i])
        ranks = [0.0] * n
        for r_idx, orig_idx in enumerate(order):
            ranks[orig_idx] = float(r_idx + 1)
        return ranks

    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5
    vy = sum((b - my) ** 2 for b in ry) ** 0.5
    if vx <= 1e-9 or vy <= 1e-9:
        return None
    return round(cov / (vx * vy), 3)


def calibrate_sector_betas_from_history(
    prior_betas: Dict[str, float],
    feature_rows: List[Dict[str, float]],
    target_returns: List[float],
    *,
    realized_downside_vols: Optional[List[float]] = None,
    shrinkage_alpha: float = 0.75,
    ridge_lambda: float = 1.0,
    train_ratio: float = 0.70,
) -> Dict[str, Any]:
    """Walk-forward ridge calibration with Bayesian shrinkage toward CSE empirical priors.

    When n_periods < 24, enforces shrinkage_alpha >= 0.75 (empirical shift capped <= 25%)
    and economic sign-guards so noisy small samples cannot flip established signs.
    """
    n = min(len(feature_rows), len(target_returns))
    keys = list(prior_betas.keys())
    alpha = clamp(float(shrinkage_alpha), 0.0, 1.0)
    if n < 24:
        alpha = max(0.75, alpha)
    lam = max(0.05, float(ridge_lambda))

    if n < 6 or not keys:
        return {
            'calibrated_betas': dict(prior_betas),
            'calibration_meta': {
                'calibration_version': 'top10_v2_calibrated',
                'n_periods': n,
                'sample_count': n,
                'train_count': 0,
                'test_count': 0,
                'shrinkage_alpha': 1.0,
                'ridge_lambda': lam,
                'out_of_sample_ic': None,
                'oos_rank_ic': None,
                'oos_directional_hit_rate': None,
                'directional_hit_rate': None,
                'oos_vol_calibration_error': None,
                'mae': None,
                'calibrated_at': datetime.now(timezone.utc).isoformat(),
                'status': 'insufficient_history_prior_only',
            },
        }

    split = max(3, min(n - 2, int(round(n * clamp(train_ratio, 0.5, 0.85)))))
    train_x, train_y = feature_rows[:split], target_returns[:split]
    test_x, test_y = feature_rows[split:n], target_returns[split:n]

    calibrated: Dict[str, float] = {}
    for k in keys:
        prior_b = float(prior_betas[k])
        xs = [float(r.get(k) or 0.0) for r in train_x]
        denom = sum(x * x for x in xs) + lam
        numer = sum(x * float(y) for x, y in zip(xs, train_y))
        emp_b = numer / denom if denom > 1e-9 else prior_b
        # Economic sign-guard: block noisy sign flips opposite to established CSE priors
        if prior_b != 0.0 and (emp_b * prior_b) < 0.0:
            emp_b = prior_b * 0.25
        blended = alpha * prior_b + (1.0 - alpha) * emp_b
        calibrated[k] = round(clamp(blended, -1.25, 1.25), 3)

    preds = [sum(calibrated[k] * float(r.get(k) or 0.0) for k in keys) for r in test_x]
    mae = sum(abs(p - y) for p, y in zip(preds, test_y)) / max(1, len(test_y))
    hits = sum(1 for p, y in zip(preds, test_y) if (p >= 0 and y >= 0) or (p < 0 and y < 0))
    hit_rate = hits / max(1, len(test_y))
    rank_ic = _spearman_rank_ic(preds, test_y)

    ic_val: Optional[float] = None
    if len(test_y) >= 2:
        mp = sum(preds) / len(preds)
        my = sum(test_y) / len(test_y)
        cov = sum((p - mp) * (y - my) for p, y in zip(preds, test_y))
        vp = sum((p - mp) ** 2 for p in preds) ** 0.5
        vy = sum((y - my) ** 2 for y in test_y) ** 0.5
        if vp > 1e-9 and vy > 1e-9:
            ic_val = round(cov / (vp * vy), 3)

    vol_err: Optional[float] = None
    if realized_downside_vols and len(realized_downside_vols) >= n:
        test_vols = [float(v) for v in realized_downside_vols[split:n]]
        pred_vol = sum(float(v) for v in realized_downside_vols[:split]) / max(1, split)
        vol_err = round(sum(abs(pred_vol - v) for v in test_vols) / max(1, len(test_vols)), 4)

    return {
        'calibrated_betas': calibrated,
        'calibration_meta': {
            'calibration_version': 'top10_v2_calibrated',
            'n_periods': n,
            'sample_count': n,
            'train_count': len(train_y),
            'test_count': len(test_y),
            'shrinkage_alpha': round(alpha, 3),
            'ridge_lambda': lam,
            'out_of_sample_ic': ic_val,
            'oos_rank_ic': rank_ic,
            'oos_directional_hit_rate': round(hit_rate, 3),
            'directional_hit_rate': round(hit_rate, 3),
            'oos_vol_calibration_error': vol_err,
            'mae': round(mae, 4),
            'calibrated_at': datetime.now(timezone.utc).isoformat(),
            'status': 'calibrated',
        },
    }


def compute_shrinkage_calibrated_betas(
    prior_betas: Dict[str, float],
    feature_rows: List[Dict[str, float]],
    target_returns: List[float],
    *,
    shrinkage_alpha: float = 0.70,
    ridge_lambda: float = 1.0,
    train_ratio: float = 0.70,
) -> Dict[str, Any]:
    """Backward-compatible wrapper around calibrate_sector_betas_from_history."""
    return calibrate_sector_betas_from_history(
        prior_betas,
        feature_rows,
        target_returns,
        shrinkage_alpha=shrinkage_alpha,
        ridge_lambda=ridge_lambda,
        train_ratio=train_ratio,
    )


def get_current_macro_regime() -> Dict[str, Any]:
    conn = get_db()
    ensure_macro_table(conn)
    ensure_event_overlays_table(conn)
    row = conn.execute(
        'SELECT * FROM macro_regime_snapshots ORDER BY id DESC LIMIT 1'
    ).fetchone()
    snap = _row_to_snapshot(row) if row is not None else _baseline_snapshot()
    enriched_inds, degraded, fresh_summary = enrich_indicator_freshness(snap.get('official_indicators') or {})
    snap['official_indicators'] = enriched_inds
    snap['degraded_sources'] = degraded
    snap['freshness_summary'] = fresh_summary
    snap['category_weights'] = dict(MACRO_CATEGORY_WEIGHTS)
    active_events = list_active_event_overlays(conn)
    snap['active_event_overlays'] = active_events
    top10 = compute_top10_macro_score(enriched_inds, event_overlays=active_events)
    snap['top10_macro'] = top10
    snap['interactions'] = compute_macro_interactions(snap)
    snap['macro_regime_version'] = 'top10_v2_calibrated'
    snap['macro_coverage'] = top10.get('coverage')
    existing_tilts = snap.get('sector_tilts') or {}
    has_explicit_tilts = any(abs(float(v)) > 1e-6 for v in existing_tilts.values() if isinstance(v, (int, float)))
    if not has_explicit_tilts:
        snap['_derived_sector_tilts'] = True
        snap['sector_tilts'] = derive_sector_tilts_from_impacts(snap, event_overlays=active_events)
    snap['sector_macro_impacts'] = compute_sector_macro_impacts(snap, event_overlays=active_events)
    snap['calibration_meta'] = {
        'calibration_version': 'top10_v2_calibrated',
        'mode': 'prior_anchored_bayesian_shrinkage',
        'shrinkage_alpha': 0.75,
        'asymmetric_leverage_split': True,
    }
    return snap


_PILLAR_INDICATOR_KEYS: Dict[str, Tuple[str, ...]] = {
    'rates_curve': ('cbsl_opr_pct', 'cbsl_policy_stance', 'cbsl_srr_pct', 'cbsl_awpr_pct', 'cbsl_tbill_364d_pct'),
    'inflation': ('ccpi_yoy_pct', 'cbsl_ccpi_yoy_pct', 'imf_cpi_yoy_pct', 'wb_cpi_yoy_pct'),
    'fx_usd_lkr': ('usd_lkr_spot', 'cbsl_usd_lkr'),
    'reserves_cover': ('gross_reserves_usd_bn', 'wb_fx_reserves_usd', 'wb_current_account_pct'),
    'fiscal_tax': ('imf_fiscal_balance_gdp_pct',),
    'imf_debt': ('imf_gross_debt_gdp_pct',),
    'gdp_credit': ('imf_gdp_growth_pct', 'wb_gdp_growth_pct', 'cse_aspi_30d_pct'),
    'remittances_tourism': ('remittances_yoy_pct', 'tourism_revenue_yoy_pct'),
    'commodities_freight': ('brent_crude_usd', 'fuel_import_shock'),
    'political_regulatory': ('imf_eff_review', 'sovereign_rating', 'political_regulatory_score'),
}


def _safe_http_url(raw: Any) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return None
    u = raw.strip()
    low = u.lower()
    if low.startswith('https://') or low.startswith('http://'):
        return u
    return None


def build_macro_reference_payload(
    macro_snap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a strictly read-only provenance & formula audit payload for all 10 pillars and 20 sectors."""
    snap = macro_snap if macro_snap is not None else get_current_macro_regime()
    t10 = snap.get('top10_macro') if isinstance(snap.get('top10_macro'), dict) else {}
    t10_cats = t10.get('categories') if isinstance(t10.get('categories'), list) else []
    indicators = snap.get('official_indicators') if isinstance(snap.get('official_indicators'), dict) else {}
    active_events = snap.get('active_event_overlays') if isinstance(snap.get('active_event_overlays'), list) else []

    eff_weight_sum = sum(
        float(c.get('effective_weight') or 0.0)
        for c in t10_cats
        if isinstance(c, dict) and c.get('status') != 'missing' and c.get('score') is not None
    )

    pillars_out: Dict[str, Dict[str, Any]] = {}
    for cat in t10_cats:
        if not isinstance(cat, dict) or not cat.get('key'):
            continue
        ck = str(cat['key'])
        ind_list: List[Dict[str, Any]] = []
        for ik in _PILLAR_INDICATOR_KEYS.get(ck, ()):
            raw_ind = indicators.get(ik)
            if not isinstance(raw_ind, dict):
                continue
            ind_list.append(
                {
                    'key': ik,
                    'label': str(raw_ind.get('label') or ik),
                    'value': raw_ind.get('value'),
                    'text_value': raw_ind.get('text_value'),
                    'unit': str(raw_ind.get('unit') or ''),
                    'as_of_date': str(raw_ind.get('as_of_date') or '') or None,
                    'source_org': str(raw_ind.get('source_org') or ''),
                    'source_tier': str(raw_ind.get('source_tier') or ''),
                    'source_url': _safe_http_url(raw_ind.get('source_url')),
                }
            )

        news_evidence: List[Dict[str, Any]] = []
        if ck == 'political_regulatory':
            imf_ev = indicators.get('imf_eff_review')
            if isinstance(imf_ev, dict) and imf_ev.get('text_value'):
                txt = str(imf_ev['text_value'])
                low = txt.lower()
                rule = 'No keyword match'
                pts = None
                for kw in ('stall', 'suspend', 'delay', 'miss', 'fail', 'cancel'):
                    if kw in low:
                        rule = f'keyword "{kw}" -> -0.45'
                        pts = -0.45
                        break
                if pts is None:
                    for kw in ('complet', 'approv', 'board', 'staff-level', 'on track', 'review'):
                        if kw in low:
                            rule = f'keyword "{kw}" -> +0.30'
                            pts = 0.30
                            break
                news_evidence.append(
                    {
                        'headline': txt,
                        'source': str(imf_ev.get('source_org') or 'IMF'),
                        'published_date': str(imf_ev.get('as_of_date') or '') or None,
                        'url': _safe_http_url(imf_ev.get('source_url')),
                        'rule': rule,
                        'score_delta': pts,
                    }
                )
            sov_ev = indicators.get('sovereign_rating')
            if isinstance(sov_ev, dict) and sov_ev.get('text_value'):
                txt = str(sov_ev['text_value'])
                low = txt.lower()
                rule = 'No keyword match'
                pts = None
                if any(w in low for w in ('upgrade', 'positive', 'ccc+', 'b-', 'b ', 'stable outlook')):
                    rule = 'sovereign upgrade/stable keyword -> +0.35'
                    pts = 0.35
                elif any(w in low for w in ('downgrade', 'negative', 'default', 'sd', 'rd', 'selective default')):
                    rule = 'sovereign downgrade/negative keyword -> -0.55'
                    pts = -0.55
                elif 'affirm' in low:
                    rule = 'sovereign affirm keyword -> +0.10'
                    pts = 0.10
                news_evidence.append(
                    {
                        'headline': txt,
                        'source': str(sov_ev.get('source_org') or 'Rating Agency'),
                        'published_date': str(sov_ev.get('as_of_date') or '') or None,
                        'url': _safe_http_url(sov_ev.get('source_url')),
                        'rule': rule,
                        'score_delta': pts,
                    }
                )

        sc = cat.get('score')
        ew = float(cat.get('effective_weight') or 0.0)
        contrib_pts = round((ew * float(sc) * 100.0) / eff_weight_sum, 2) if (sc is not None and eff_weight_sum > 0) else 0.0
        pillars_out[ck] = {
            'key': ck,
            'label': str(cat.get('label') or ck),
            'weight': float(cat.get('weight') or 0.0),
            'score': sc,
            'confidence': cat.get('confidence'),
            'age_days': cat.get('age_days'),
            'freshness_mult': cat.get('freshness_mult'),
            'effective_weight': ew,
            'weighted_contribution_pts': contrib_pts,
            'status': str(cat.get('status') or 'missing'),
            'note': str(cat.get('note') or ''),
            'evidence': str(cat.get('evidence') or ''),
            'formula': 'pillar_contrib_pts = (weight × freshness × confidence × score × 100) / sum(effective_weights)',
            'indicators': ind_list,
            'news_evidence': news_evidence,
            'evidence_note': (
                None
                if news_evidence
                else 'Driven by deterministic macro sensitivity formula (no specific news article matched)'
            ),
            'sources': [_safe_http_url(u) for u in (cat.get('sources') or []) if _safe_http_url(u)],
        }

    sectors_out: Dict[str, Dict[str, Any]] = {}
    for sm in (snap.get('sector_macro_impacts') or []):
        if not isinstance(sm, dict) or not sm.get('sector'):
            continue
        sec_name = str(sm['sector'])
        lookup_sec = 'Food, Beverage & Tobacco' if sec_name == 'Plantations' else sec_name
        canon_sec = normalize_sector(lookup_sec)
        betas_10 = dict(
            SECTOR_TOP10_BETAS.get(canon_sec)
            or SECTOR_TOP10_BETAS.get(lookup_sec)
            or DEFAULT_SECTOR_TOP10_BETAS
        )
        contribs: List[Dict[str, Any]] = []
        weighted_impact = 0.0
        weight_norm = 0.0
        for cat in t10_cats:
            if not isinstance(cat, dict) or cat.get('status') == 'missing' or cat.get('score') is None:
                continue
            ck = str(cat.get('key') or '')
            if ck not in betas_10:
                continue
            c_score = clamp(float(cat['score']), -1.0, 1.0)
            c_conf = clamp(float(cat.get('confidence') if cat.get('confidence') is not None else 0.75), 0.1, 1.0)
            c_w = clamp(float(cat.get('weight') if cat.get('weight') is not None else 0.10), 0.01, 0.50)
            c_fresh = clamp(float(cat.get('freshness_mult') if cat.get('freshness_mult') is not None else 1.0), 0.20, 1.0)
            beta = float(betas_10[ck])
            eff_w = abs(beta) * c_w * c_fresh * c_conf
            raw_c = beta * c_score * c_w * c_fresh * c_conf
            weighted_impact += raw_c
            weight_norm += eff_w
            contribs.append(
                {
                    'key': ck,
                    'label': str(cat.get('label') or ck),
                    'pillar_score': round(c_score, 3),
                    'beta': round(beta, 3),
                    'weight': round(c_w, 3),
                    'freshness_mult': round(c_fresh, 3),
                    'confidence': round(c_conf, 3),
                    'raw_contribution': round(raw_c, 5),
                    'display_pts': round(raw_c * 10.0, 3),
                    'direction': 'positive' if raw_c > 0.0001 else ('negative' if raw_c < -0.0001 else 'neutral'),
                    'note': str(cat.get('note') or ''),
                }
            )
        contribs.sort(key=lambda x: abs(float(x['raw_contribution'])), reverse=True)
        matched_events: List[Dict[str, Any]] = []
        for ev in active_events:
            if not isinstance(ev, dict):
                continue
            ev_secs = [normalize_sector(str(s)) for s in (ev.get('sectors') or [])]
            if (not ev_secs or normalize_sector(sec_name) in ev_secs) and not ev.get('symbols'):
                matched_events.append(
                    {
                        'id': ev.get('id'),
                        'title': str(ev.get('title') or ''),
                        'category': str(ev.get('category') or ''),
                        'score_delta': ev.get('score_delta'),
                        'effective_from': ev.get('effective_from'),
                        'expires_at': ev.get('expires_at'),
                        'source_url': _safe_http_url(ev.get('source_url')),
                        'notes': str(ev.get('notes') or ''),
                    }
                )
        sectors_out[sec_name] = {
            'sector': sec_name,
            'macro_impact_score': sm.get('macro_impact_score'),
            'macro_stance': sm.get('macro_stance'),
            'expected_return_adj_pct': sm.get('expected_return_adj_pct'),
            'top_drivers': sm.get('top_drivers'),
            'active_event_count': len(matched_events),
            'numerator_sum': round(weighted_impact, 5),
            'denominator': round(weight_norm, 5),
            'raw_ratio': round(weighted_impact / max(1e-6, weight_norm), 4) if weight_norm > 0 else 0.0,
            'formula': 'sector_ratio = sum(beta × score × weight × freshness × confidence) / sum(|beta| × weight × freshness × confidence)',
            'contributions': contribs,
            'event_overlays': matched_events,
            'news_note': (
                None
                if matched_events
                else 'Driven by deterministic macro sensitivity formula (no specific news article matched)'
            ),
        }

    return {
        'disclaimer': 'Reference & Audit Only — Not a Recommendation',
        'macro_regime_version': snap.get('macro_regime_version', 'top10_v2_calibrated'),
        'as_of_date': snap.get('as_of_date'),
        'overall_score': t10.get('overall_score'),
        'coverage': t10.get('coverage'),
        'regime_label': snap.get('regime_label'),
        'pillars': pillars_out,
        'sectors': sectors_out,
    }


def save_manual_macro_override(
    factor_scores: Dict[str, float],
    *,
    summary: Optional[str] = None,
    regime_label: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_db()
    current = get_current_macro_regime()
    base_factors = current['factors']
    merged_input: Dict[str, Dict[str, Any]] = {f['key']: dict(f) for f in base_factors}
    for k, val in (factor_scores or {}).items():
        if k in merged_input:
            sc = round(clamp(float(val), -1.0, 1.0), 3)
            merged_input[k]['score'] = sc
            merged_input[k]['trend'] = 'Supportive' if sc > 0.15 else 'Headwind' if sc < -0.15 else 'Neutral'
            merged_input[k]['rationale'] = f'Manual scenario override ({sc:+.2f})'

    factors = _normalize_factors(merged_input, base_factors)
    overall, vol_mult, derived_label = _derive_regime_metrics(factors)
    now = datetime.now(timezone.utc)
    snap = {
        'as_of_date': now.date().isoformat(),
        'source': 'manual_override',
        'regime_label': (regime_label or derived_label)[:60],
        'overall_macro_score': overall,
        'volatility_multiplier': vol_mult,
        'factors': factors,
        'sector_tilts': current.get('sector_tilts') or {},
        'summary': (summary or f'Custom Sri Lanka macro/political scenario override ({overall:+.1f}/100).')[:500],
        'catalysts': current.get('catalysts') or [],
        'created_at': now.isoformat(),
    }
    saved = _save_snapshot(conn, snap)
    sync_scores_macro_impact(saved)
    return saved


def reset_macro_regime_to_live() -> Dict[str, Any]:
    conn = get_db()
    ensure_macro_table(conn)
    latest_ai = conn.execute(
        "SELECT id FROM macro_regime_snapshots WHERE source = 'ai_live' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if latest_ai is not None:
        conn.execute(
            "DELETE FROM macro_regime_snapshots WHERE id > ? AND source = 'manual_override'",
            (int(latest_ai['id']),),
        )
    else:
        conn.execute("DELETE FROM macro_regime_snapshots WHERE source = 'manual_override'")
    conn.commit()
    snap = get_current_macro_regime()
    sync_scores_macro_impact(snap)
    return snap


def sync_scores_macro_impact(macro_snap: Optional[Dict[str, Any]] = None) -> int:
    conn = get_db()
    ensure_scores_macro_columns(conn)
    snap = macro_snap or get_current_macro_regime()
    comp_rows = conn.execute('SELECT symbol, sector FROM companies').fetchall()
    sector_map = {str(r['symbol']): normalize_sector(r['sector']) for r in comp_rows}
    score_rows = conn.execute(
        'SELECT symbol, composite, rating, flags_json, drivers_json, macro_impact_score, base_composite, base_rating, base_mos_pct FROM scores'
    ).fetchall()
    updated = 0
    for r in score_rows:
        sym = str(r['symbol'])
        try:
            drv = json.loads(r['drivers_json']) if r['drivers_json'] else {}
        except Exception:
            drv = {}
        try:
            flags = json.loads(r['flags_json']) if r['flags_json'] else []
        except Exception:
            flags = []
        metrics = drv.get('metrics') if isinstance(drv.get('metrics'), dict) else {}
        green_flags = drv.get('green_flags') if isinstance(drv.get('green_flags'), list) else []
        de_raw = metrics.get('debt_equity')
        ic_raw = metrics.get('interest_coverage')
        roe_raw = metrics.get('roe')
        de_val = float(de_raw) if de_raw is not None else None
        ic_val = float(ic_raw) if ic_raw is not None else None
        roe_val = float(roe_raw) if roe_raw is not None else 0.0
        is_nc = (de_val is not None and de_val <= 0.10) or ('Net Cash' in green_flags)
        mos_val = float(r['base_mos_pct']) if r['base_mos_pct'] is not None else 0.0
        impact_score, stance, _, drivers = compute_stock_macro_overlay(
            sector=sector_map.get(sym, 'Unknown'),
            macro_snap=snap,
            debt_to_equity=de_val,
            interest_coverage=ic_val,
            is_net_cash=is_nc,
            mos_pct=mos_val,
            roe_pct=roe_val,
        )
        raw_comp = r['composite']
        cur_rat = str(r['rating'] or 'Insufficient data')
        rating_eligible = (
            bool(drv.get('rating_eligible'))
            if drv.get('rating_eligible') is not None
            else (cur_rat != 'Insufficient data')
        )
        if r['base_composite'] is not None:
            base_comp = float(r['base_composite'])
        elif raw_comp is not None:
            old_pts = round(clamp(float(r['macro_impact_score'] or 0.0) * 0.06, -6.0, 6.0), 1)
            base_comp = round(clamp(float(raw_comp) - old_pts, 0.0, 100.0), 1)
        else:
            base_comp = None
        base_rat = str(r['base_rating']) if r['base_rating'] else cur_rat
        adj_comp, adj_rating = apply_bounded_macro_rating_adjustment(
            base_comp,
            base_rat,
            rating_eligible,
            flags if isinstance(flags, list) else [],
            impact_score,
        )
        conn.execute(
            '''UPDATE scores
               SET macro_impact_score = ?, macro_stance = ?, macro_drivers = ?,
                   composite = ?, rating = ?,
                   base_composite = COALESCE(base_composite, ?),
                   base_rating = COALESCE(base_rating, ?)
               WHERE symbol = ?''',
            (impact_score, stance, drivers, adj_comp, adj_rating, base_comp, base_rat, sym),
        )
        _scols = {r[1] for r in conn.execute('PRAGMA table_info(scores)').fetchall()}
        if 'sync_status' in _scols:
            conn.execute(
                "UPDATE scores SET sync_status = 'pending', updated_at = ? WHERE symbol = ?",
                (datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'), sym),
            )
        updated += 1
    conn.commit()
    return updated


def apply_ephemeral_macro_override(
    base_snapshot: Dict[str, Any],
    override_factors: Optional[Dict[str, float]],
) -> Dict[str, Any]:
    if not override_factors:
        return base_snapshot
    merged_input: Dict[str, Dict[str, Any]] = {f['key']: dict(f) for f in base_snapshot.get('factors', [])}
    changed = False
    for k, val in override_factors.items():
        if k in merged_input:
            sc = round(clamp(float(val), -1.0, 1.0), 3)
            merged_input[k]['score'] = sc
            merged_input[k]['trend'] = 'Supportive' if sc > 0.15 else 'Headwind' if sc < -0.15 else 'Neutral'
            changed = True
    if not changed:
        return base_snapshot
    factors = _normalize_factors(merged_input, base_snapshot.get('factors'))
    overall, vol_mult, label = _derive_regime_metrics(factors)
    out = dict(base_snapshot)
    out['source'] = 'what_if_override'
    out['regime_label'] = label
    out['overall_macro_score'] = overall
    out['volatility_multiplier'] = vol_mult
    out['factors'] = factors
    return out


def _extract_json_object(text: str) -> Dict[str, Any]:
    cleaned = (text or '').strip()
    if cleaned.startswith('```'):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        cleaned = '\n'.join(lines).strip()
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError('AI macro response was not a JSON object')
    return parsed


_STRICT_SOURCE_TEXT = (
    'STRICT SOURCE POLICY: Search and cite ONLY Tier 1 (cbsl.gov.lk, treasury.gov.lk, statistics.gov.lk, cse.lk, sltda.gov.lk), '
    'Tier 2 (imf.org, worldbank.org, fitchratings.com, moodys.com, spglobal.com, adb.org), or '
    'Tier 3 (economynext.com, tradingeconomics.com, reuters.com, bloomberg.com, kpmg.com). Reject unverified blogs or social media.\n'
)

_ANTI_HALLUCINATION_RULE = (
    'ANTI-HALLUCINATION RULE: ONLY extract numbers or ratings that appear VERBATIM in the provided LIVE EVIDENCE text below. '
    'NEVER use prior training memory or invent numbers. If a metric is NOT explicitly stated in the provided evidence, you MUST return null. '
    'Include a "quotes" object mapping each non-null extracted field to its exact verbatim substring from the LIVE EVIDENCE text.\n'
)


def _build_evidence_text(
    evidence_items: Optional[List[Dict[str, str]]],
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    parts: List[str] = []
    if struct_indicators:
        for k, v in struct_indicators.items():
            if isinstance(v, dict) and (v.get('value') is not None or v.get('text_value') is not None):
                val_s = v['value'] if v.get('value') is not None else v.get('text_value')
                parts.append(f"{v.get('label', k)}: {val_s} {v.get('unit', '')} ({v.get('source_org', '')})")
    if evidence_items:
        for it in evidence_items[:10]:
            parts.append(f"{it.get('title', '')} — {it.get('snippet', '')} ({it.get('source_name', '')})")
    return '\n'.join(parts)


def _format_evidence_block(
    evidence_items: Optional[List[Dict[str, str]]],
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    lines: List[str] = []
    if struct_indicators:
        for k, v in struct_indicators.items():
            if isinstance(v, dict) and (v.get('value') is not None or v.get('text_value') is not None):
                val_s = v['value'] if v.get('value') is not None else v.get('text_value')
                lines.append(f"- [Structural | {v.get('as_of_date', '')} | {v.get('source_org', '')}] {v.get('label', k)}: {val_s} {v.get('unit', '')}")
    if evidence_items:
        for it in evidence_items[:10]:
            lines.append(
                f"- [{it.get('source_tier', 'Tier 3')} | {it.get('published_date', '')} | {it.get('source_name', '')}] "
                f"{it.get('title', '')} — {it.get('snippet', '')} ({it.get('url', '')})"
            )
    if not lines:
        return ''
    return (
        '\nLIVE OFFICIAL EVIDENCE PACK:\n'
        + '\n'.join(lines)
        + '\n'
    )


def _verify_against_evidence(
    val: Any,
    quote: Optional[str],
    evidence_text: str,
    *,
    is_numeric: bool = True,
    require_quote: bool = True,
) -> bool:
    if val is None:
        return False
    norm_ev = re.sub(r'\s+', ' ', evidence_text or '').lower()
    if not norm_ev.strip():
        return False

    q_str = re.sub(r'\s+', ' ', str(quote or '')).strip().lower()
    if q_str:
        q_probe = q_str[:60] if len(q_str) > 60 else q_str
        if q_probe not in norm_ev:
            return False
    elif require_quote:
        return False

    if is_numeric:
        try:
            num = float(val)
        except (TypeError, ValueError):
            return False
        candidates = {str(val).strip().lower(), f'{num:.2f}', f'{num:.1f}', f'{num:g}'}
        if abs(num - round(num)) < 1e-6:
            candidates.add(str(int(round(num))))
        hay = q_str if q_str else norm_ev
        for cand in candidates:
            if not cand:
                continue
            pat = r'(?<![\d.])' + re.escape(cand) + r'(?![\d])'
            if re.search(pat, hay) or re.search(pat, norm_ev):
                return True
        return False

    val_str = str(val).strip()
    if not val_str:
        return False
    rating_tokens = re.findall(r'\b(?:AAA|AA[+\-]?|A[+\-]?|BBB[+\-]?|BB[+\-]?|B[+\-]?|CCC[+\-]?|CC|C|RD|SD|Caa\d|Ba\d|Baa\d)\b', val_str, re.I)
    for tok in rating_tokens:
        if tok.lower() not in norm_ev:
            return False
    return True


_INDICATOR_BOUNDS: Dict[str, Tuple[float, float]] = {
    'cbsl_opr_pct': (2.0, 30.0),
    'cbsl_srr_pct': (0.5, 15.0),
    'cbsl_awpr_pct': (3.0, 35.0),
    'ccpi_yoy_pct': (-10.0, 80.0),
    'usd_lkr_spot': (150.0, 600.0),
    'gross_reserves_usd_bn': (0.2, 50.0),
    'remittances_yoy_pct': (-60.0, 200.0),
    'fuel_import_shock': (-1.0, 1.0),
    'tourism_revenue_yoy_pct': (-80.0, 300.0),
    'private_credit_growth_pct': (-30.0, 60.0),
}


def _safe_float(val: Any, key: Optional[str] = None) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if key and key in _INDICATOR_BOUNDS:
        lo, hi = _INDICATOR_BOUNDS[key]
        if num < lo or num > hi:
            return None
    return num


def _build_call_monetary_inflation_prompt(
    today_str: str,
    evidence_items: Optional[List[Dict[str, str]]] = None,
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    ev_block = _format_evidence_block(evidence_items, struct_indicators)
    is_fallback = evidence_items is not None
    guard = _ANTI_HALLUCINATION_RULE if is_fallback else ''
    return (
        f'Today is {today_str}. Extract the LATEST verified Sri Lanka monetary policy & inflation numbers.\n'
        f'{_STRICT_SOURCE_TEXT}{guard}{ev_block}\n'
        'Return ONLY valid JSON (use null whenever a field is not explicitly stated):\n'
        '{\n'
        '  "cbsl_opr_pct": null,\n'
        '  "cbsl_policy_stance": null,\n'
        '  "cbsl_srr_pct": null,\n'
        '  "cbsl_awpr_pct": null,\n'
        '  "ccpi_yoy_pct": null,\n'
        '  "as_of_date": "YYYY-MM-DD",\n'
        '  "forward_monetary_outlook": null,\n'
        '  "quotes": {"cbsl_opr_pct": "exact verbatim quote from evidence if non-null"},\n'
        '  "sources": [{"organization": "CBSL", "title": "Monetary Policy Review", "url": "https://www.cbsl.gov.lk/...", "date": "YYYY-MM-DD"}]\n'
        '}'
    )


def _build_call_fx_reserves_prompt(
    today_str: str,
    evidence_items: Optional[List[Dict[str, str]]] = None,
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    ev_block = _format_evidence_block(evidence_items, struct_indicators)
    is_fallback = evidence_items is not None
    guard = _ANTI_HALLUCINATION_RULE if is_fallback else ''
    return (
        f'Today is {today_str}. Extract the LATEST verified Sri Lanka FX, reserves, remittances, and fuel shock indicators.\n'
        f'{_STRICT_SOURCE_TEXT}{guard}{ev_block}\n'
        'Return ONLY valid JSON (use null whenever not explicitly stated; fuel_import_shock in -1.0..+1.0 where negative=cost shock):\n'
        '{\n'
        '  "usd_lkr_spot": null,\n'
        '  "gross_reserves_usd_bn": null,\n'
        '  "remittances_yoy_pct": null,\n'
        '  "fuel_import_shock": null,\n'
        '  "as_of_date": "YYYY-MM-DD",\n'
        '  "quotes": {"usd_lkr_spot": "exact verbatim quote if non-null", "gross_reserves_usd_bn": "exact verbatim quote if non-null"},\n'
        '  "sources": [{"organization": "CBSL", "title": "External Sector", "url": "https://www.cbsl.gov.lk/...", "date": "YYYY-MM-DD"}]\n'
        '}'
    )


def _build_call_fiscal_political_prompt(
    today_str: str,
    evidence_items: Optional[List[Dict[str, str]]] = None,
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    ev_block = _format_evidence_block(evidence_items, struct_indicators)
    is_fallback = evidence_items is not None
    guard = _ANTI_HALLUCINATION_RULE if is_fallback else ''
    return (
        f'Today is {today_str}. Assess Sri Lanka fiscal/IMF program progress, sovereign credit rating, and political/policy continuity.\n'
        f'{_STRICT_SOURCE_TEXT}{guard}{ev_block}\n'
        'DISCRETE RUBRIC SCORING: Score fiscal_imf_tax_policy and political_stability strictly using ONE of: '
        '-1.0 (Crisis/Severe Headwind), -0.5 (Moderate Headwind / Stalled IMF Review / Fiscal Slippage), '
        '0.0 (Neutral/Mixed), 0.5 (Constructive/Stabilizing: Active IMF EFF Review Completed or Budget On Track), 1.0 (Strong Tailwind).\n'
        'Return ONLY valid JSON (use null for imf_eff_review or sovereign_rating if not verbatim in evidence):\n'
        '{\n'
        '  "imf_eff_review": null,\n'
        '  "sovereign_rating": null,\n'
        '  "forward_fiscal_milestones": [],\n'
        '  "fiscal_imf_tax_policy": {"score": 0.0, "confidence": 0.7, "trend": "Neutral", "rationale": "dated evidence"},\n'
        '  "political_stability": {"score": 0.0, "confidence": 0.7, "trend": "Neutral", "rationale": "dated evidence"},\n'
        '  "quotes": {"imf_eff_review": "exact verbatim quote if non-null", "sovereign_rating": "exact verbatim quote if non-null"},\n'
        '  "sources": [{"organization": "IMF", "title": "Sri Lanka EFF Review", "url": "https://www.imf.org/...", "date": "YYYY-MM-DD"}]\n'
        '}'
    )


def _build_call_sectors_external_prompt(
    today_str: str,
    evidence_items: Optional[List[Dict[str, str]]] = None,
    struct_indicators: Optional[Dict[str, Any]] = None,
) -> str:
    ev_block = _format_evidence_block(evidence_items, struct_indicators)
    is_fallback = evidence_items is not None
    guard = _ANTI_HALLUCINATION_RULE if is_fallback else ''
    return (
        f'Today is {today_str}. Extract Sri Lanka tourism revenue YoY, private credit growth, and forward 6-18m catalysts for CSE sectors.\n'
        f'{_STRICT_SOURCE_TEXT}{guard}{ev_block}\n'
        'Return ONLY valid JSON (use null whenever a numeric field is not verbatim in evidence; sector_tilts bounded -0.25 to +0.25):\n'
        '{\n'
        '  "tourism_revenue_yoy_pct": null,\n'
        '  "private_credit_growth_pct": null,\n'
        '  "regime_label": null,\n'
        '  "summary": "2-3 sentence synthesis grounded ONLY in the evidence",\n'
        '  "forward_risks": [],\n'
        '  "sector_tilts": {"Automobiles & Components": 0.0, "Banks": 0.0, "Capital Goods": 0.0, "Commercial & Professional Services": 0.0, "Consumer Durables & Apparel": 0.0, "Consumer Services": 0.0, "Diversified Financials": 0.0, "Energy": 0.0, "Food, Beverage & Tobacco": 0.0, "Health Care Equipment & Services": 0.0, "Household & Personal Products": 0.0, "Insurance": 0.0, "Listed Equity": 0.0, "Materials": 0.0, "Real Estate Management & Development": 0.0, "Retailing": 0.0, "Software & Services": 0.0, "Telecommunication Services": 0.0, "Transportation": 0.0, "Utilities": 0.0},\n'
        '  "sector_catalysts": {},\n'
        '  "quotes": {"tourism_revenue_yoy_pct": "exact verbatim quote if non-null", "private_credit_growth_pct": "exact verbatim quote if non-null"},\n'
        '  "sources": [{"organization": "SLTDA", "title": "Tourism Report", "url": "https://www.sltda.gov.lk/...", "date": "YYYY-MM-DD"}]\n'
        '}'
    )


class _GeminiHttpError(RuntimeError):
    def __init__(self, status_code: Optional[int], message: str, headers: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.headers = headers or {}


def _call_gemini_grounded(key_row: Dict[str, Any], prompt: str) -> Tuple[Dict[str, Any], int, Dict[str, Any]]:
    api_key = str(key_row.get('api_key') or '')
    model = str(key_row.get('model') or 'gemini-2.5-flash-lite')
    endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    headers = {'x-goog-api-key': api_key, 'Content-Type': 'application/json'}
    grounded_payload = {
        'contents': [{'parts': [{'text': prompt}]}],
        'tools': [{'google_search': {}}],
        'generationConfig': {
            'temperature': 0.0,
            'topP': 1.0,
            'maxOutputTokens': 2048,
        },
    }
    resp = requests.post(endpoint, headers=headers, json=grounded_payload, timeout=15)
    if resp.status_code == 400:
        plain_payload = {
            'contents': [{'parts': [{'text': prompt}]}],
            'generationConfig': {
                'responseMimeType': 'application/json',
                'temperature': 0.0,
                'topP': 1.0,
                'maxOutputTokens': 2048,
            },
        }
        resp = requests.post(endpoint, headers=headers, json=plain_payload, timeout=15)
    if resp.status_code >= 400:
        raise _GeminiHttpError(resp.status_code, f'HTTP {resp.status_code}: {resp.text[:240]}', dict(resp.headers))
    data = resp.json()
    candidates = data.get('candidates') or []
    if not candidates:
        raise _GeminiHttpError(resp.status_code, 'Gemini returned no candidates', dict(resp.headers))
    parts = ((candidates[0].get('content') or {}).get('parts') or [])
    text = ''.join(str(p.get('text') or '') for p in parts if isinstance(p, dict))
    tokens = int((data.get('usageMetadata') or {}).get('totalTokenCount') or 0)
    return _extract_json_object(text), tokens, dict(resp.headers)


def _call_openai_compat_macro(key_row: Dict[str, Any], prompt: str) -> Tuple[Dict[str, Any], int, Dict[str, Any]]:
    provider = str(key_row.get('provider') or 'groq').lower()
    api_key = str(key_row.get('api_key') or '')
    model = str(key_row.get('model') or 'openai/gpt-oss-120b')
    url = 'https://api.groq.com/openai/v1/chat/completions' if provider == 'groq' else 'https://openrouter.ai/api/v1/chat/completions'
    headers = {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}
    payload: Dict[str, Any] = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        'temperature': 0.0,
        'top_p': 1.0,
        'max_tokens': 1600,
        'response_format': {'type': 'json_object'},
    }
    if provider == 'groq' and ('gpt-oss' in model or 'qwen' in model):
        payload['reasoning_effort'] = 'low'
    resp = requests.post(url, headers=headers, json=payload, timeout=15)
    if resp.status_code == 400 and 'json_validate_failed' in resp.text:
        payload.pop('response_format', None)
        resp = requests.post(url, headers=headers, json=payload, timeout=15)
    if resp.status_code >= 400:
        raise _GeminiHttpError(resp.status_code, f'HTTP {resp.status_code}: {resp.text[:240]}', dict(resp.headers))
    data = resp.json()
    text = str(((data.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
    tokens = int((data.get('usage') or {}).get('total_tokens') or 0)
    return _extract_json_object(text), tokens, dict(resp.headers)


def _run_keys_call_with_rotation(
    keys: List[Dict[str, Any]],
    prompt: str,
    start_idx: int,
    budget_sec: float = 28.0,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str], str, List[Dict[str, Any]]]:
    import time
    n = len(keys)
    last_err = ''
    events: List[Dict[str, Any]] = []
    deadline = time.monotonic() + budget_sec
    for offset in range(n):
        if offset > 0 and time.monotonic() >= deadline:
            last_err = last_err or 'LLM slot time budget exhausted'
            break
        k = keys[(start_idx + offset) % n]
        prov = str(k.get('provider') or '').lower()
        try:
            if prov == 'gemini':
                parsed, tokens, headers = _call_gemini_grounded(k, prompt)
            else:
                parsed, tokens, headers = _call_openai_compat_macro(k, prompt)
            events.append({'ok': True, 'key_id': int(k['id']), 'tokens': tokens, 'headers': headers})
            return parsed, prov, f"{prov}:{k.get('model')}", '', events
        except _GeminiHttpError as exc:
            last_err = str(exc)
            events.append({'ok': False, 'key_id': int(k['id']), 'status_code': exc.status_code, 'error': last_err, 'headers': exc.headers})
        except Exception as exc:
            last_err = str(exc)
            events.append({'ok': False, 'key_id': int(k['id']), 'status_code': None, 'error': last_err, 'headers': {}})
    return None, None, None, last_err, events


def _pick_primary_source(sources: List[Dict[str, str]], default_org: str, default_url: str) -> Tuple[str, str, str]:
    if sources:
        s0 = sources[0]
        return s0.get('organization') or default_org, s0.get('url') or default_url, s0.get('tier') or 'Tier 2'
    return default_org, default_url, classify_source_tier(default_url, default_org) or 'Tier 2'


def refresh_macro_regime_with_ai(force: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()
    conn = get_db()
    ensure_macro_table(conn)

    if not force:
        cached_row = conn.execute(
            "SELECT * FROM macro_regime_snapshots WHERE as_of_date = ? AND source IN ('official_grounded', 'ai_live') ORDER BY id DESC LIMIT 1",
            (today_str,),
        ).fetchone()
        if cached_row is not None:
            snap = _row_to_snapshot(cached_row)
            gemini_count = len([k for k in select_ordered_keys(is_image_only=False) if str(k.get('provider') or '').lower() == 'gemini'])
            return {
                'ai_available': True,
                'refreshed': False,
                'cached_today': True,
                'message': f'Returned locked {today_str} official snapshot (zero drift). Use Force Re-Fetch to re-query live sources.',
                'diagnostics': {
                    'gemini_keys_active': gemini_count,
                    'provider_used': 'cached_today',
                    'model_used': 'cached_today',
                    'evidence_items_fetched': 0,
                    'calls_succeeded': 4 if snap.get('source') == 'official_grounded' else 0,
                    'calls_total': 4,
                    'call_statuses': [],
                },
                'snapshot': snap,
            }

    # Non-destructive force refresh: NEVER delete cached macro_official_indicators before
    # fresh data succeeds. Only atomic upserts overwrite keys when valid live values arrive.
    indicators, _ = fetch_all_official_indicators(force_live=True)
    all_keys = select_ordered_keys(is_image_only=False)
    gemini_keys = [k for k in all_keys if str(k.get('provider') or '').lower() == 'gemini']
    other_keys = [k for k in all_keys if str(k.get('provider') or '').lower() != 'gemini']

    call_names = ['Monetary & Inflation', 'FX & Reserves', 'Fiscal & Political', 'Sectors & External']
    parsed_slots: List[Optional[Dict[str, Any]]] = [None, None, None, None]
    prov_slots: List[Optional[str]] = [None, None, None, None]
    model_slots: List[Optional[str]] = [None, None, None, None]
    err_slots: List[str] = ['', '', '', '']
    all_events: List[Dict[str, Any]] = []
    evidence_items_fetched = 0

    if gemini_keys:
        g_prompts = [
            _build_call_monetary_inflation_prompt(today_str),
            _build_call_fx_reserves_prompt(today_str),
            _build_call_fiscal_political_prompt(today_str),
            _build_call_sectors_external_prompt(today_str),
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_run_keys_call_with_rotation, gemini_keys, p, idx) for idx, p in enumerate(g_prompts)]
            g_res = [f.result() for f in futs]
        for idx, (p_obj, pv, md, er, evs) in enumerate(g_res):
            all_events.extend(evs)
            parsed_slots[idx] = p_obj
            prov_slots[idx] = pv
            model_slots[idx] = md
            err_slots[idx] = er

    direct_live_keys: set[str] = set()
    for dk in (
        'usd_lkr_spot',
        'cbsl_opr_pct',
        'cbsl_policy_stance',
        'cbsl_srr_pct',
        'ccpi_yoy_pct',
        'gross_reserves_usd_bn',
        'remittances_yoy_pct',
        'tourism_revenue_yoy_pct',
    ):
        d_obj = indicators.get(dk)
        if not isinstance(d_obj, dict):
            continue
        is_fx_live = (
            dk == 'usd_lkr_spot'
            and d_obj.get('source_org') in ('ExchangeRate-API', 'Currency-API')
            and d_obj.get('value') is not None
        )
        d_age = compute_staleness_days(str(d_obj.get('as_of_date') or ''), now_dt=now)
        is_cbsl_recent = (
            str(d_obj.get('source_url') or '').startswith('https://www.cbsl.gov.lk/')
            and (d_obj.get('value') is not None or d_obj.get('text_value') is not None)
            and d_age is not None
            and d_age <= 90
        )
        if is_fx_live or is_cbsl_recent:
            direct_live_keys.add(dk)

    missing_idxs = [i for i in range(4) if parsed_slots[i] is None]
    ev_texts: Dict[int, str] = {}
    ev_pack: Optional[Dict[str, Any]] = None
    _gap_keys = (
        'remittances_yoy_pct',
        'tourism_revenue_yoy_pct',
        'fuel_import_shock',
        'cbsl_awpr_pct',
        'cbsl_tbill_364d_pct',
        'gross_reserves_usd_bn',
        'political_regulatory_score',
    )
    has_missing_top10 = any(not isinstance(indicators.get(k), dict) or indicators[k].get('value') is None for k in _gap_keys)
    if (missing_idxs and other_keys) or has_missing_top10:
        try:
            ev_pack = fetch_live_sl_official_evidence()
            evidence_items_fetched = int(ev_pack.get('total_items') or 0)
        except Exception:
            ev_pack = None
    if missing_idxs and other_keys and ev_pack:
        buckets = ev_pack.get('buckets') or {}
        bucket_keys = ('monetary_inflation', 'fx_reserves', 'fiscal_political', 'sectors_external')
        for idx, b_key in enumerate(bucket_keys):
            ev_texts[idx] = _build_evidence_text(buckets.get(b_key), indicators)
        b_prompts = {
            0: _build_call_monetary_inflation_prompt(today_str, buckets.get('monetary_inflation'), indicators),
            1: _build_call_fx_reserves_prompt(today_str, buckets.get('fx_reserves'), indicators),
            2: _build_call_fiscal_political_prompt(today_str, buckets.get('fiscal_political'), indicators),
            3: _build_call_sectors_external_prompt(today_str, buckets.get('sectors_external'), indicators),
        }
        workers = max(1, min(len(other_keys), len(missing_idxs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs_b = {
                idx: pool.submit(_run_keys_call_with_rotation, other_keys, b_prompts[idx], idx)
                for idx in missing_idxs
            }
            for idx, fut in futs_b.items():
                p_obj, pv, md, er, evs = fut.result()
                all_events.extend(evs)
                if p_obj is not None:
                    parsed_slots[idx] = p_obj
                    prov_slots[idx] = pv
                    model_slots[idx] = md
                    err_slots[idx] = ''
                elif er:
                    err_slots[idx] = er

    for ev in all_events:
        if ev.get('ok'):
            record_key_success(ev['key_id'], tokens_used=ev.get('tokens', 0), headers=ev.get('headers'))
        else:
            record_key_error(ev['key_id'], ev.get('status_code'), ev.get('error', 'Unknown error'), ev.get('headers'))

    c_mon, c_fx, c_fis, c_sec = parsed_slots
    all_ai_sources: List[Dict[str, str]] = []

    mon_count = 0
    if c_mon:
        s1 = _filter_allowlisted_sources(c_mon.get('sources'))
        all_ai_sources.extend(s1)
        dt1 = str(c_mon.get('as_of_date') or today_str)[:16]
        org1, url1, tier1 = _pick_primary_source(s1, 'Central Bank of Sri Lanka', 'https://www.cbsl.gov.lk')
        q1 = c_mon.get('quotes') if isinstance(c_mon.get('quotes'), dict) else {}
        is_fb1 = prov_slots[0] not in (None, 'gemini')
        for key, lbl, raw_num, txt_v, unit in [
            ('cbsl_opr_pct', 'CBSL OPR', c_mon.get('cbsl_opr_pct'), None, '%'),
            ('cbsl_policy_stance', 'CBSL Policy Stance', None, c_mon.get('cbsl_policy_stance'), ''),
            ('cbsl_srr_pct', 'CBSL SRR', c_mon.get('cbsl_srr_pct'), None, '%'),
            ('cbsl_awpr_pct', 'CBSL AWPR', c_mon.get('cbsl_awpr_pct'), None, '%'),
            ('ccpi_yoy_pct', 'Monthly CCPI YoY', c_mon.get('ccpi_yoy_pct'), None, '%'),
        ]:
            if key in direct_live_keys:
                continue
            num_v = _safe_float(raw_num, key)
            if is_fb1:
                if num_v is not None and not _verify_against_evidence(num_v, q1.get(key), ev_texts.get(0, ''), is_numeric=True):
                    continue
                if txt_v is not None and str(txt_v).strip() and not _verify_against_evidence(txt_v, q1.get(key), ev_texts.get(0, ''), is_numeric=False):
                    continue
            if num_v is not None or (txt_v is not None and str(txt_v).strip()):
                mon_count += 1
                indicators[key] = save_official_indicator(
                    conn,
                    key=key,
                    label=lbl,
                    value=num_v,
                    text_value=str(txt_v) if txt_v is not None else None,
                    unit=unit,
                    as_of_date=dt1,
                    source_org=org1,
                    source_tier=tier1,
                    source_url=url1,
                )

    fx_count = 0
    if c_fx:
        s2 = _filter_allowlisted_sources(c_fx.get('sources'))
        all_ai_sources.extend(s2)
        dt2 = str(c_fx.get('as_of_date') or today_str)[:16]
        org2, url2, tier2 = _pick_primary_source(s2, 'Central Bank of Sri Lanka', 'https://www.cbsl.gov.lk')
        q2 = c_fx.get('quotes') if isinstance(c_fx.get('quotes'), dict) else {}
        is_fb2 = prov_slots[1] not in (None, 'gemini')
        for key, lbl, raw_num, unit in [
            ('usd_lkr_spot', 'USD/LKR Spot', c_fx.get('usd_lkr_spot'), 'LKR'),
            ('gross_reserves_usd_bn', 'Gross Official Reserves', c_fx.get('gross_reserves_usd_bn'), 'USD Bn'),
            ('remittances_yoy_pct', 'Worker Remittances YoY', c_fx.get('remittances_yoy_pct'), '%'),
            ('fuel_import_shock', 'Fuel/Energy Shock Score', c_fx.get('fuel_import_shock'), 'score'),
        ]:
            if key in direct_live_keys:
                continue
            num_v = _safe_float(raw_num, key)
            if num_v is not None and is_fb2 and not _verify_against_evidence(num_v, q2.get(key), ev_texts.get(1, ''), is_numeric=True):
                continue
            if num_v is not None:
                fx_count += 1
                indicators[key] = save_official_indicator(
                    conn,
                    key=key,
                    label=lbl,
                    value=num_v,
                    unit=unit,
                    as_of_date=dt2,
                    source_org=org2,
                    source_tier=tier2,
                    source_url=url2,
                )

    fis_count = 0
    if c_fis:
        s3 = _filter_allowlisted_sources(c_fis.get('sources'))
        all_ai_sources.extend(s3)
        org3, url3, tier3 = _pick_primary_source(s3, 'IMF', 'https://www.imf.org')
        q3 = c_fis.get('quotes') if isinstance(c_fis.get('quotes'), dict) else {}
        is_fb3 = prov_slots[2] not in (None, 'gemini')
        for key, lbl in [
            ('imf_eff_review', 'IMF EFF Review'),
            ('sovereign_rating', 'Sovereign Rating'),
        ]:
            val_txt = c_fis.get(key)
            if val_txt and str(val_txt).strip():
                if is_fb3 and not _verify_against_evidence(val_txt, q3.get(key), ev_texts.get(2, ''), is_numeric=False):
                    continue
                fis_count += 1
                indicators[key] = save_official_indicator(
                    conn,
                    key=key,
                    label=lbl,
                    text_value=str(val_txt),
                    as_of_date=today_str,
                    source_org=org3,
                    source_tier=tier3,
                    source_url=url3,
                )

    sec_count = 0
    if c_sec:
        s4 = _filter_allowlisted_sources(c_sec.get('sources'))
        all_ai_sources.extend(s4)
        org4, url4, tier4 = _pick_primary_source(s4, 'SLTDA / Tier-1', 'https://www.sltda.gov.lk')
        q4 = c_sec.get('quotes') if isinstance(c_sec.get('quotes'), dict) else {}
        is_fb4 = prov_slots[3] not in (None, 'gemini')
        for key, lbl, unit in [
            ('tourism_revenue_yoy_pct', 'Tourism Revenue YoY', '%'),
            ('private_credit_growth_pct', 'Private Credit Growth YoY', '%'),
        ]:
            v = _safe_float(c_sec.get(key), key)
            if v is not None and is_fb4 and not _verify_against_evidence(v, q4.get(key), ev_texts.get(3, ''), is_numeric=True):
                continue
            if v is not None:
                sec_count += 1
                indicators[key] = save_official_indicator(
                    conn,
                    key=key,
                    label=lbl,
                    value=v,
                    unit=unit,
                    as_of_date=today_str,
                    source_org=org4,
                    source_tier=tier4,
                    source_url=url4,
                )

    # Zero-hallucination deterministic extraction for any Top-10 keys still missing after Tier-0/AI
    if ev_pack and isinstance(ev_pack.get('buckets'), dict):
        flat_ev: List[Dict[str, Any]] = []
        for b_list in (ev_pack.get('buckets') or {}).values():
            if isinstance(b_list, list):
                flat_ev.extend(b_list)
        ev_extracted = extract_missing_top10_from_evidence(flat_ev)
        ev_labels = {
            'remittances_yoy_pct': ('Worker Remittances YoY', '%'),
            'tourism_revenue_yoy_pct': ('Tourism Arrivals/Revenue YoY', '%'),
            'cbsl_awpr_pct': ('CBSL AWPR', '%'),
            'cbsl_tbill_364d_pct': ('CBSL 364D T-Bill', '%'),
            'gross_reserves_usd_bn': ('Gross Official Reserves', 'USD Bn'),
            'brent_crude_usd': ('Brent Crude Spot', 'USD/bbl'),
            'fuel_import_shock': ('Fuel/Energy Import Shock', 'score'),
            'political_regulatory_score': ('Political & Regulatory Score', 'score'),
        }
        for e_key, e_obj in ev_extracted.items():
            if e_key in direct_live_keys:
                continue
            existing = indicators.get(e_key)
            if isinstance(existing, dict) and existing.get('value') is not None and existing.get('as_of_date') == today_str:
                continue
            if e_obj.get('value') is None:
                continue
            e_lbl, e_unit = ev_labels.get(e_key, (e_key, ''))
            e_src = str(e_obj.get('source_org') or 'Official Feed')
            e_url = str(e_obj.get('source_url') or 'https://www.cbsl.gov.lk')
            indicators[e_key] = save_official_indicator(
                conn,
                key=e_key,
                label=e_lbl,
                value=float(e_obj['value']),
                unit=e_unit,
                as_of_date=str(e_obj.get('as_of_date') or today_str)[:16],
                source_org=e_src,
                source_tier=classify_source_tier(e_url, e_src) or 'Tier 3',
                source_url=e_url,
            )

    # Derive and persist deterministic political_regulatory_score from grounded IMF/sovereign/rubric signals
    pol_derived = derive_political_regulatory_score(indicators, c_fis_obj=c_fis)
    if pol_derived is not None:
        pol_val, pol_src, pol_url, pol_dt = pol_derived
        indicators['political_regulatory_score'] = save_official_indicator(
            conn,
            key='political_regulatory_score',
            label='Political & Regulatory Score',
            value=pol_val,
            unit='score',
            as_of_date=pol_dt or today_str,
            source_org=pol_src,
            source_tier=classify_source_tier(pol_url, pol_src) or 'Tier 2',
            source_url=pol_url,
        )

    conn.commit()
    det_factors = compute_deterministic_macro_factors(indicators)

    blended_input: Dict[str, Dict[str, Any]] = {}
    for k in ('interest_rates_cbsl', 'fx_lkr_stability', 'inflation_purchasing_power', 'external_tourism_commodities'):
        det = det_factors[k]
        blended_input[k] = {
            'score': float(det['score']),
            'confidence': det['confidence'],
            'trend': det['trend'],
            'rationale': det['rationale'],
            'method': 'Official Math',
        }

    eff_rev_txt = str((indicators.get('imf_eff_review') or {}).get('text_value') or '').lower()
    imf_completed = bool(eff_rev_txt) and any(
        w in eff_rev_txt for w in ('complet', 'approv', 'board', 'staff-level', 'on track', 'review')
    ) and not any(w in eff_rev_txt for w in ('stall', 'suspend', 'delay', 'fail', 'cancel'))

    for k in ('fiscal_imf_tax_policy', 'political_stability'):
        fb = next((x for x in DEFAULT_BASELINE_FACTORS if x['key'] == k), {})
        ai_obj = c_fis.get(k) if (c_fis and isinstance(c_fis.get(k), dict)) else {}
        if ai_obj and ai_obj.get('score') is not None:
            rubric_sc = snap_rubric_tier(ai_obj.get('score'))
            rat_txt = str(ai_obj.get('rationale') or fb.get('rationale', ''))[:260]
            trend_txt = str(ai_obj.get('trend') or ('Supportive' if rubric_sc > 0 else 'Headwind' if rubric_sc < 0 else 'Neutral'))[:40]
            if k == 'fiscal_imf_tax_policy' and rubric_sc < 0.0 and imf_completed:
                low_r = rat_txt.lower()
                if not any(w in low_r for w in ('stall', 'suspend', 'miss', 'delay', 'default')):
                    rubric_sc = 0.0
                    trend_txt = 'Mixed / IMF On Track'
            blended_input[k] = {
                'score': rubric_sc,
                'confidence': clamp(float(ai_obj.get('confidence') or 0.85), 0.2, 1.0),
                'trend': trend_txt,
                'rationale': rat_txt,
                'method': 'Grounded Rubric (Temp 0)',
            }
        else:
            blended_input[k] = {
                'score': 0.0,
                'confidence': 0.45,
                'trend': 'Neutral',
                'rationale': 'Qualitative rubric unavailable; defaulted to neutral (0.00).',
                'method': 'Baseline',
            }

    factors = _normalize_factors(blended_input)
    overall, vol_mult, derived_label = _derive_regime_metrics(factors)

    stance_val = str((indicators.get('cbsl_policy_stance') or {}).get('text_value') or '').lower()
    rate_factor_sc = next((float(f['score']) for f in factors if f.get('key') == 'interest_rates_cbsl'), 0.0)
    final_regime_label = str((c_sec or {}).get('regime_label') or derived_label)[:60]
    if ('tight' in stance_val or rate_factor_sc < -0.15) and any(w in final_regime_label.lower() for w in ('easing', 'cut', 'accommodative')):
        final_regime_label = derived_label
        if any(w in final_regime_label.lower() for w in ('easing', 'cut', 'accommodative')):
            final_regime_label = 'Tightening / Inflation Watch'

    raw_tilts = (c_sec or {}).get('sector_tilts') if isinstance((c_sec or {}).get('sector_tilts'), dict) else {}
    sector_tilts: Dict[str, float] = {}
    for sk, sv in raw_tilts.items():
        if sv is None:
            continue
        try:
            sector_tilts[normalize_sector(str(sk))] = round(clamp(float(sv), -0.25, 0.25), 3)
        except (TypeError, ValueError):
            continue
    raw_scats = (c_sec or {}).get('sector_catalysts') if isinstance((c_sec or {}).get('sector_catalysts'), dict) else {}
    sector_catalysts = {normalize_sector(str(sk)): str(sv)[:160] for sk, sv in raw_scats.items() if sv is not None and str(sv).strip()}

    forward_risks: List[str] = []
    if c_mon and c_mon.get('forward_monetary_outlook'):
        forward_risks.append(str(c_mon['forward_monetary_outlook'])[:180])
    if c_fis and isinstance(c_fis.get('forward_fiscal_milestones'), list):
        forward_risks.extend([str(x)[:180] for x in c_fis['forward_fiscal_milestones'][:2] if str(x).strip()])
    if c_sec and isinstance(c_sec.get('forward_risks'), list):
        forward_risks.extend([str(x)[:180] for x in c_sec['forward_risks'][:3] if str(x).strip()])

    official_sources = build_source_badges(indicators)
    seen_u = {s.get('url') for s in official_sources if s.get('url')}
    merged_sources = official_sources + [s for s in all_ai_sources if s.get('url') and s.get('url') not in seen_u]

    ai_ok = any(x is not None for x in parsed_slots)
    calls_succeeded = sum(1 for x in parsed_slots if x is not None)
    used_provs = sorted({p for p in prov_slots if p})
    provider_used = '+'.join(used_provs) if used_provs else None
    used_models = [m for m in model_slots if m]
    used_model = used_models[0] if used_models else None
    last_err = next((e for e in err_slots if e), 'No active AI key' if not all_keys else '')

    raw_summary = str((c_sec or {}).get('summary') or '')[:500]
    ccpi_ind = indicators.get('ccpi_yoy_pct') if isinstance(indicators.get('ccpi_yoy_pct'), dict) else None
    imf_cpi_ind = indicators.get('imf_cpi_yoy_pct') if isinstance(indicators.get('imf_cpi_yoy_pct'), dict) else None
    if raw_summary and ccpi_ind and ccpi_ind.get('value') is not None:
        ccpi_v = float(ccpi_ind['value'])
        ccpi_dt = str(ccpi_ind.get('as_of_date') or '')[:10]
        if imf_cpi_ind and imf_cpi_ind.get('value') is not None:
            imf_v = float(imf_cpi_ind['value'])
            raw_summary = re.sub(
                r'\bCPI inflation of\s+' + re.escape(f'{imf_v:.1f}') + r'%',
                f'IMF projected annual CPI of {imf_v:.1f}% (latest monthly CBSL CCPI YoY: {ccpi_v:.2f}% as of {ccpi_dt})',
                raw_summary,
                flags=re.I,
            )
            if f'{ccpi_v:.2f}%' not in raw_summary and f'{ccpi_v:.1f}%' not in raw_summary:
                raw_summary = f"{raw_summary} Latest monthly CCPI YoY: {ccpi_v:.2f}% ({ccpi_dt})."[:500]
    if not raw_summary:
        parts_s = [f'Deterministic CBSL/IMF/World Bank macro assessment ({overall:+.1f}/100).']
        if ccpi_ind and ccpi_ind.get('value') is not None:
            parts_s.append(f"Monthly CCPI YoY {float(ccpi_ind['value']):.2f}% ({str(ccpi_ind.get('as_of_date') or '')[:10]}).")
        if imf_cpi_ind and imf_cpi_ind.get('value') is not None:
            parts_s.append(f"IMF projected annual CPI {float(imf_cpi_ind['value']):.1f}% ({imf_cpi_ind.get('as_of_date') or ''}).")
        raw_summary = ' '.join(parts_s)[:500]

    snap = {
        'as_of_date': today_str,
        'source': 'official_grounded',
        'regime_label': final_regime_label[:60],
        'overall_macro_score': overall,
        'volatility_multiplier': vol_mult,
        'factors': factors,
        'sector_tilts': sector_tilts,
        'summary': raw_summary,
        'catalysts': forward_risks[:5],
        'official_indicators': indicators,
        'sources': merged_sources[:15],
        'forward_risks': forward_risks[:6],
        'sector_catalysts': sector_catalysts,
        'created_at': now.isoformat(),
    }
    has_explicit_tilts = any(abs(float(v)) > 1e-6 for v in sector_tilts.values())
    if not has_explicit_tilts:
        snap['_derived_sector_tilts'] = True
        snap['top10_macro'] = compute_top10_macro_score(indicators, event_overlays=list_active_event_overlays(conn))
        snap['sector_tilts'] = derive_sector_tilts_from_impacts(snap)
    else:
        for c_sec_name in CANONICAL_20_CSE_SECTORS:
            snap['sector_tilts'].setdefault(c_sec_name, 0.0)
    saved = _save_snapshot(conn, snap)
    if not has_explicit_tilts:
        saved['_derived_sector_tilts'] = True
        saved['top10_macro'] = snap['top10_macro']
    sync_scores_macro_impact(saved)

    extracted_counts = [mon_count, fx_count, fis_count + (2 if c_fis else 0), sec_count + len(sector_tilts)]
    diagnostics = {
        'gemini_keys_active': len(gemini_keys),
        'provider_used': provider_used,
        'model_used': used_model,
        'evidence_items_fetched': evidence_items_fetched,
        'calls_succeeded': calls_succeeded,
        'calls_total': 4,
        'call_statuses': [
            {
                'name': call_names[i],
                'status': 'ok' if parsed_slots[i] is not None else 'failed',
                'extracted_count': extracted_counts[i],
                'error': '' if parsed_slots[i] is not None else err_slots[i][:180],
            }
            for i in range(4)
        ],
    }
    return {
        'ai_available': ai_ok,
        'refreshed': True,
        'cached_today': False,
        'provider_model': used_model,
        'diagnostics': diagnostics,
        'message': (
            f'Refreshed Sri Lanka macro regime ({calls_succeeded}/4 OK via {used_model}{" + Live Official RSS" if evidence_items_fetched else ""}).'
            if ai_ok
            else f'Updated from World Bank/IMF/CSE deterministic data (AI unavailable{": " + last_err[:120] if last_err else ""}).'
        ),
        'snapshot': saved,
    }
