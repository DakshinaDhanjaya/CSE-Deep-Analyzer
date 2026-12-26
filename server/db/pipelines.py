import math
import statistics
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from ..models import ReportRecord
from ..services.calibration import cap_rating_at, score_to_fixed_rating
from ..services.math_utils import clamp, linear_score
from ..services.symbols import base_symbol, is_ordinary_equity_symbol, ordinary_sibling_symbol
from ..services.validators import derive_report_shares, is_financial_sector, select_scoring_reports
from .connection import get_db, transaction
from .reports import SELECT_COLS


def upsert_technical_bars(rows: Iterable[Dict[str, Any]]) -> int:
    items = list(rows)
    if not items:
        return 0
    db = get_db()
    count = 0
    with transaction(db):
        for row in items:
            db.execute(
                """
                INSERT INTO technical_bars (
                    symbol, trade_date, open, high, low, close, volume, turnover, source, fetched_at
                ) VALUES (
                    :symbol, :trade_date, :open, :high, :low, :close, :volume, :turnover, :source, :fetched_at
                )
                ON CONFLICT(symbol, trade_date) DO UPDATE SET
                    open = COALESCE(excluded.open, technical_bars.open),
                    high = COALESCE(excluded.high, technical_bars.high),
                    low = COALESCE(excluded.low, technical_bars.low),
                    close = excluded.close,
                    volume = COALESCE(excluded.volume, technical_bars.volume),
                    turnover = COALESCE(excluded.turnover, technical_bars.turnover),
                    source = excluded.source,
                    fetched_at = excluded.fetched_at
                """,
                row,
            )
            count += 1
    return count


def list_technical_bars(symbol: str, limit: int = 260) -> List[Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT symbol, trade_date, open, high, low, close, volume, turnover, source, fetched_at
        FROM technical_bars
        WHERE symbol = ?
        ORDER BY trade_date DESC
        LIMIT ?
        """,
        (symbol.strip().upper(), limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def upsert_technical_signals(rows: Iterable[Dict[str, Any]]) -> int:
    items = list(rows)
    if not items:
        return 0
    db = get_db()
    count = 0
    with transaction(db):
        for row in items:
            db.execute(
                """
                INSERT INTO technical_signals (
                    symbol, trade_date, close, ema_9, ema_21, ema_50, ema_200,
                    rsi_14, macd, macd_hist, macd_signal, bb_lower, bb_mid, bb_upper,
                    atr_14, obv, signal_golden_cross, signal_golden_cross_entry,
                    signal_rsi_overbought, signal_rsi_oversold, signal_volume_spike, computed_at
                ) VALUES (
                    :symbol, :trade_date, :close, :ema_9, :ema_21, :ema_50, :ema_200,
                    :rsi_14, :macd, :macd_hist, :macd_signal, :bb_lower, :bb_mid, :bb_upper,
                    :atr_14, :obv, :signal_golden_cross, :signal_golden_cross_entry,
                    :signal_rsi_overbought, :signal_rsi_oversold, :signal_volume_spike, :computed_at
                )
                ON CONFLICT(symbol, trade_date) DO UPDATE SET
                    close = excluded.close,
                    ema_9 = excluded.ema_9,
                    ema_21 = excluded.ema_21,
                    ema_50 = excluded.ema_50,
                    ema_200 = excluded.ema_200,
                    rsi_14 = excluded.rsi_14,
                    macd = excluded.macd,
                    macd_hist = excluded.macd_hist,
                    macd_signal = excluded.macd_signal,
                    bb_lower = excluded.bb_lower,
                    bb_mid = excluded.bb_mid,
                    bb_upper = excluded.bb_upper,
                    atr_14 = excluded.atr_14,
                    obv = excluded.obv,
                    signal_golden_cross = excluded.signal_golden_cross,
                    signal_golden_cross_entry = excluded.signal_golden_cross_entry,
                    signal_rsi_overbought = excluded.signal_rsi_overbought,
                    signal_rsi_oversold = excluded.signal_rsi_oversold,
                    signal_volume_spike = excluded.signal_volume_spike,
                    computed_at = excluded.computed_at
                """,
                row,
            )
            count += 1
    return count


def list_technical_signals(symbol: str, limit: int = 120) -> List[Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT symbol, trade_date, close, ema_9, ema_21, ema_50, ema_200,
               rsi_14, macd, macd_hist, macd_signal, bb_lower, bb_mid, bb_upper,
               atr_14, obv, signal_golden_cross, signal_golden_cross_entry,
               signal_rsi_overbought, signal_rsi_oversold, signal_volume_spike, computed_at
        FROM technical_signals
        WHERE symbol = ?
        ORDER BY trade_date DESC
        LIMIT ?
        """,
        (symbol.strip().upper(), limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def upsert_merged_fundamentals(rows: Iterable[Dict[str, Any]]) -> int:
    items = list(rows)
    if not items:
        return 0
    db = get_db()
    count = 0
    with transaction(db):
        for row in items:
            db.execute(
                """
                INSERT INTO merged_fundamentals (
                    std_symbol, cse_symbol, cse_name, sector, cse_close, market_cap,
                    beta, week_52_high, week_52_low, quantity_issued, tv_ticker, tv_name,
                    tv_close, price_earnings_ttm, price_book_fq, return_on_equity,
                    return_on_assets, earnings_per_share_basic_ttm, debt_to_equity,
                    dividends_yield, fetched_at
                ) VALUES (
                    :std_symbol, :cse_symbol, :cse_name, :sector, :cse_close, :market_cap,
                    :beta, :week_52_high, :week_52_low, :quantity_issued, :tv_ticker, :tv_name,
                    :tv_close, :price_earnings_ttm, :price_book_fq, :return_on_equity,
                    :return_on_assets, :earnings_per_share_basic_ttm, :debt_to_equity,
                    :dividends_yield, :fetched_at
                )
                ON CONFLICT(std_symbol) DO UPDATE SET
                    cse_symbol = excluded.cse_symbol,
                    cse_name = excluded.cse_name,
                    sector = excluded.sector,
                    cse_close = excluded.cse_close,
                    market_cap = excluded.market_cap,
                    beta = excluded.beta,
                    week_52_high = excluded.week_52_high,
                    week_52_low = excluded.week_52_low,
                    quantity_issued = excluded.quantity_issued,
                    tv_ticker = excluded.tv_ticker,
                    tv_name = excluded.tv_name,
                    tv_close = excluded.tv_close,
                    price_earnings_ttm = excluded.price_earnings_ttm,
                    price_book_fq = excluded.price_book_fq,
                    return_on_equity = excluded.return_on_equity,
                    return_on_assets = excluded.return_on_assets,
                    earnings_per_share_basic_ttm = excluded.earnings_per_share_basic_ttm,
                    debt_to_equity = excluded.debt_to_equity,
                    dividends_yield = excluded.dividends_yield,
                    fetched_at = excluded.fetched_at
                """,
                row,
            )
            cols = {r[1] for r in db.execute('PRAGMA table_info(merged_fundamentals)').fetchall()}
            if 'sync_status' in cols:
                db.execute(
                    "UPDATE merged_fundamentals SET sync_status = 'pending', updated_at = ? WHERE std_symbol = ?",
                    (row.get('fetched_at') or datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'), row['std_symbol']),
                )
            count += 1
    return count


def list_merged_fundamentals(search: Optional[str] = None, limit: int = 350) -> List[Dict[str, Any]]:
    db = get_db()
    base_query = """
        WITH latest_px AS (
            SELECT p.symbol, p.close AS db_price, p.date AS db_price_date
            FROM prices p
            INNER JOIN (
                SELECT symbol, MAX(date) AS max_date
                FROM prices
                GROUP BY symbol
            ) m ON m.symbol = p.symbol AND m.max_date = p.date
        )
        SELECT
            mf.*,
            lp.db_price,
            lp.db_price_date,
            s.rating AS db_rating,
            CASE
                WHEN lp.db_price IS NOT NULL AND lp.db_price > 0 AND mf.tv_close IS NOT NULL
                THEN ROUND(((mf.tv_close - lp.db_price) / lp.db_price) * 100.0, 2)
                ELSE NULL
            END AS price_diff_pct
        FROM merged_fundamentals mf
        LEFT JOIN latest_px lp ON lp.symbol = mf.cse_symbol
        LEFT JOIN scores s ON s.symbol = mf.cse_symbol
    """
    if search and search.strip():
        like = f'%{search.strip()}%'
        rows = db.execute(
            base_query
            + """
            WHERE mf.std_symbol LIKE ? OR mf.cse_symbol LIKE ? OR COALESCE(mf.cse_name, '') LIKE ?
            ORDER BY COALESCE(mf.market_cap, 0) DESC, mf.std_symbol ASC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()
    else:
        rows = db.execute(
            base_query
            + """
            ORDER BY COALESCE(mf.market_cap, 0) DESC, mf.std_symbol ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_merged_fundamentals_map() -> Dict[str, Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT
            cse_symbol,
            tv_close,
            price_earnings_ttm AS tv_pe_ttm,
            price_book_fq AS tv_pb_fq,
            return_on_equity AS tv_roe,
            return_on_assets AS tv_roa,
            earnings_per_share_basic_ttm AS tv_eps_ttm,
            debt_to_equity AS tv_debt_to_equity,
            dividends_yield AS tv_div_yield,
            beta
        FROM merged_fundamentals
        """
    ).fetchall()
    return {str(r['cse_symbol']): dict(r) for r in rows if r['cse_symbol']}


def get_latest_technical_signals_map() -> Dict[str, Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT ts.*
        FROM technical_signals ts
        INNER JOIN (
            SELECT symbol, MAX(trade_date) AS max_date
            FROM technical_signals
            GROUP BY symbol
        ) latest ON latest.symbol = ts.symbol AND latest.max_date = ts.trade_date
        """
    ).fetchall()
    return {str(r['symbol']): dict(r) for r in rows if r['symbol']}


def get_technical_signals_pair_map() -> Dict[str, tuple[Dict[str, Any], Optional[Dict[str, Any]]]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT *
        FROM (
            SELECT ts.*,
                   ROW_NUMBER() OVER (PARTITION BY ts.symbol ORDER BY ts.trade_date DESC) AS rn
            FROM technical_signals ts
        ) ranked
        WHERE rn <= 2
        ORDER BY symbol ASC, rn ASC
        """
    ).fetchall()
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        sym = str(row['symbol'] or '')
        if not sym:
            continue
        item = dict(row)
        item.pop('rn', None)
        grouped.setdefault(sym, []).append(item)
    return {
        sym: (items[0], items[1] if len(items) > 1 else None)
        for sym, items in grouped.items()
        if items
    }


def compute_institutional_factors(
    tv: Dict[str, Any],
    sector: str,
    mom_score: Optional[float],
    liquidity_penalty: float,
    db_metrics: Optional[Dict[str, Any]] = None,
    db_flags: Optional[List[str]] = None,
    tech_sig: Optional[Dict[str, Any]] = None,
    rating_eligible: bool = False,
) -> Dict[str, Any]:
    metrics = db_metrics or {}
    flags = list(db_flags or [])
    financial = is_financial_sector(sector)

    pe = metrics.get('pe') if metrics.get('pe') is not None else tv.get('tv_pe_ttm')
    pb = metrics.get('pb') if metrics.get('pb') is not None else tv.get('tv_pb_fq')
    div_y = metrics.get('dividend_yield') if metrics.get('dividend_yield') is not None else tv.get('tv_div_yield')
    roe = metrics.get('roe') if metrics.get('roe') is not None else tv.get('tv_roe')
    roa = metrics.get('roa') if metrics.get('roa') is not None else tv.get('tv_roa')
    de = metrics.get('debt_equity') if metrics.get('debt_equity') is not None else tv.get('tv_debt_to_equity')
    cfo_np = metrics.get('cfo_to_net_profit')
    altman_z2 = metrics.get('altman_z2')
    piotroski_f = metrics.get('piotroski_f')

    val_parts: List[float] = []
    if isinstance(pe, (int, float)) and 0 < float(pe) <= 100.0:
        ey_pct = 100.0 / float(pe)
        val_parts.append(linear_score(float(pe), 25.0, 6.0))
        val_parts.append(linear_score(ey_pct, 4.0, 16.0))
    if isinstance(pb, (int, float)) and 0 < float(pb) <= 15.0:
        val_parts.append(linear_score(float(pb), 3.0, 0.6))
    if isinstance(div_y, (int, float)) and 0 <= float(div_y) <= 25.0:
        val_parts.append(linear_score(float(div_y), 0.0, 8.0))
    magic_value = round(sum(val_parts) / len(val_parts), 1) if val_parts else None

    eff_parts: List[float] = []
    roe_score: Optional[float] = None
    if isinstance(roe, (int, float)) and -50.0 <= float(roe) <= 100.0:
        roe_score = linear_score(float(roe), 0.0, 25.0)
        eff_parts.append(roe_score)
    if isinstance(roa, (int, float)) and -25.0 <= float(roa) <= 50.0:
        roa_cap = 2.5 if financial else 15.0
        eff_parts.append(linear_score(float(roa), 0.0, roa_cap))
    capital_efficiency = round(sum(eff_parts) / len(eff_parts), 1) if eff_parts else None

    solv_parts: List[float] = []
    if not financial and isinstance(de, (int, float)) and 0 <= float(de) <= 10.0:
        solv_parts.append(linear_score(float(de), 2.5, 0.25))
    if isinstance(cfo_np, (int, float)) and -2.0 <= float(cfo_np) <= 5.0:
        solv_parts.append(linear_score(float(cfo_np), 0.2, 1.25))
    if isinstance(altman_z2, (int, float)):
        solv_parts.append(linear_score(float(altman_z2), 1.1, 3.2))
    if isinstance(piotroski_f, (int, float)):
        solv_parts.append(clamp((float(piotroski_f) / 9.0) * 100.0, 0.0, 100.0))
    solvency_score = round(sum(solv_parts) / len(solv_parts), 1) if solv_parts else None

    trend_parts: List[float] = []
    if mom_score is not None:
        trend_parts.append(float(mom_score))
    if tech_sig:
        sig_pts = 50.0
        ema9 = tech_sig.get('ema_9')
        ema21 = tech_sig.get('ema_21')
        macd_hist = tech_sig.get('macd_hist')
        rsi14 = tech_sig.get('rsi_14')
        if tech_sig.get('signal_golden_cross') == 1:
            sig_pts += 15.0
        if isinstance(ema9, (int, float)) and isinstance(ema21, (int, float)):
            sig_pts += 10.0 if float(ema9) > float(ema21) else -10.0
        if isinstance(macd_hist, (int, float)):
            sig_pts += 10.0 if float(macd_hist) > 0 else -5.0
        if isinstance(rsi14, (int, float)):
            if 45.0 <= float(rsi14) <= 70.0:
                sig_pts += 10.0
            elif float(rsi14) > 75.0:
                sig_pts -= 10.0
        trend_parts.append(clamp(sig_pts, 0.0, 100.0))
    trend_score = round(sum(trend_parts) / len(trend_parts), 1) if trend_parts else None

    risk_flags: List[str] = []
    if 'Altman Distress Zone' in flags or (isinstance(altman_z2, (int, float)) and float(altman_z2) < 1.1):
        risk_flags.append('Low Solvency')
    if not financial and isinstance(de, (int, float)) and float(de) > 2.5:
        if 'Low Solvency' not in risk_flags:
            risk_flags.append('Low Solvency')
    if (isinstance(cfo_np, (int, float)) and float(cfo_np) < 0.4) or 'Weak Piotroski Score' in flags or (
        isinstance(piotroski_f, (int, float)) and float(piotroski_f) <= 2
    ):
        risk_flags.append('Accounting Caution')
    if (isinstance(roe, (int, float)) and float(roe) < 0) or (isinstance(roa, (int, float)) and float(roa) < 0):
        risk_flags.append('Negative Profitability')

    if risk_flags:
        conviction = 'Caution'
    elif rating_eligible and magic_value is not None and capital_efficiency is not None:
        conviction = 'High'
    elif magic_value is not None and capital_efficiency is not None:
        conviction = 'Medium'
    else:
        conviction = 'Low'

    return {
        'magic_value': magic_value,
        'capital_efficiency': capital_efficiency,
        'solvency': solvency_score,
        'trend': trend_score,
        'risk_flags': risk_flags,
        'conviction': conviction,
    }


def compute_tv_preview_scores(
    tv: Dict[str, Any],
    sector: str,
    mom_score: Optional[float],
    liquidity_penalty: float,
    tech_sig: Optional[Dict[str, Any]] = None,
    risk_flags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if not tv:
        return {'tv_val': None, 'tv_qual': None, 'tv_grw': None, 'tv_score': None, 'tv_rating': None}

    factors = compute_institutional_factors(
        tv=tv,
        sector=sector,
        mom_score=mom_score,
        liquidity_penalty=liquidity_penalty,
        tech_sig=tech_sig,
    )
    tv_val = factors['magic_value']

    qual_parts: List[float] = []
    if factors['capital_efficiency'] is not None:
        qual_parts.append(float(factors['capital_efficiency']))
    if factors['solvency'] is not None:
        qual_parts.append(float(factors['solvency']))
    tv_qual = round(sum(qual_parts) / len(qual_parts), 1) if qual_parts else None

    if tv_val is None and tv_qual is None:
        return {'tv_val': None, 'tv_qual': None, 'tv_grw': None, 'tv_score': None, 'tv_rating': None}

    grw_parts: List[float] = []
    roe = tv.get('tv_roe')
    if isinstance(roe, (int, float)) and -50.0 <= float(roe) <= 100.0:
        grw_parts.append(linear_score(float(roe), 0.0, 25.0))
    if factors['trend'] is not None:
        grw_parts.append(float(factors['trend']))
    tv_grw = round(sum(grw_parts) / len(grw_parts), 1) if grw_parts else None

    weighted_sum = 0.0
    weight_total = 0.0
    for val, w in ((tv_val, 30.0), (tv_qual, 30.0), (tv_grw, 15.0), (factors['trend'], 15.0)):
        if val is not None:
            weighted_sum += float(val) * w
            weight_total += w

    if weight_total <= 0.0:
        tv_score = None
    else:
        raw_score = (weighted_sum / weight_total) - max(0.0, float(liquidity_penalty or 0.0))
        tv_score = round(clamp(raw_score, 0.0, 100.0), 1)

    active_risks = risk_flags if risk_flags is not None else factors['risk_flags']
    if tv_score is not None and tv_val is not None and tv_qual is not None:
        tv_rating = score_to_fixed_rating(tv_score)
        if active_risks:
            tv_rating = cap_rating_at(tv_rating, 'Hold')
    else:
        tv_rating = None

    return {
        'tv_val': tv_val,
        'tv_qual': tv_qual,
        'tv_grw': tv_grw,
        'tv_score': tv_score,
        'tv_rating': tv_rating,
    }


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def get_latest_usable_reports_map() -> Dict[str, Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        f"""
        SELECT {SELECT_COLS}
        FROM reports
        WHERE extraction_status = 'auto_verified'
           OR (extraction_status IS NULL AND status = 'valid')
        ORDER BY
            symbol ASC,
            fiscal_year DESC,
            CASE period
                WHEN 'Annual' THEN 4
                WHEN 'Q4' THEN 4
                WHEN 'Q3' THEN 3
                WHEN 'Q2' THEN 2
                WHEN 'Q1' THEN 1
                ELSE 0
            END DESC,
            created_at DESC
        """
    ).fetchall()

    by_symbol: Dict[str, List[ReportRecord]] = {}
    for row in rows:
        rec = ReportRecord(**dict(row))
        by_symbol.setdefault(rec.symbol, []).append(rec)

    bundle_cache = {sym: select_scoring_reports(reps) for sym, reps in by_symbol.items()}

    candidate_symbols = set(by_symbol.keys())
    for sym in list(by_symbol.keys()):
        if is_ordinary_equity_symbol(sym):
            sib = ordinary_sibling_symbol(sym)
            if sib:
                candidate_symbols.add(sib)

    company_rows = db.execute('SELECT symbol FROM companies').fetchall()
    for crow in company_rows:
        csym = str(crow['symbol'])
        if is_ordinary_equity_symbol(csym):
            candidate_symbols.add(csym)

    out: Dict[str, Dict[str, Any]] = {}
    for sym in candidate_symbols:
        bundle = bundle_cache.get(sym)
        if is_ordinary_equity_symbol(sym):
            sib = ordinary_sibling_symbol(sym)
            if sym.endswith('.X0000') and sib and sib in bundle_cache and bundle_cache[sib].latest_annual_or_ttm is not None:
                bundle = bundle_cache[sib]
            elif (bundle is None or bundle.latest_annual_or_ttm is None) and sib and sib in bundle_cache and bundle_cache[sib].latest_annual_or_ttm is not None:
                bundle = bundle_cache[sib]
        if bundle is None:
            continue

        if bundle.latest_annual_or_ttm is not None:
            rep = bundle.latest_annual_or_ttm
            period_val = 'TTM' if bundle.is_ttm else rep.period
            period_type_val = 'ttm' if bundle.is_ttm else ('annual' if rep.period == 'Annual' else 'quarterly')
        elif bundle.quarterly_history:
            rep = bundle.quarterly_history[0]
            period_val = rep.period
            period_type_val = 'quarterly'
        else:
            continue

        eff_shares = rep.shares_outstanding if rep.shares_outstanding is not None else derive_report_shares(rep)
        out[sym] = {
            'symbol': sym,
            'eps': rep.eps,
            'total_equity': rep.total_equity,
            'shares_outstanding': eff_shares,
            'current_assets': rep.current_assets,
            'total_liabilities': rep.total_liabilities,
            'dividends_per_share': rep.dividends_per_share,
            'net_profit': rep.net_profit,
            'fiscal_year': rep.fiscal_year,
            'period': period_val,
            'period_type': period_type_val,
            'extraction_status': rep.extraction_status,
        }
    return out


INVESTMENT_TRUST_STEMS = {'CINV', 'GUAR', 'CARS', 'GREG'}


def _combine_sources(*sources: Optional[str]) -> str:
    clean = {s for s in sources if s}
    if not clean:
        return 'DB'
    if clean == {'DB'} or clean == {'DB (Core)'} or clean == {'DB', 'DB (Core)'}:
        return 'DB (Core)' if 'DB (Core)' in clean else 'DB'
    if clean == {'TV Est.'}:
        return 'TV Est.'
    return 'Mixed'


def _resolve_valuation_profile(sector: str, symbol: Optional[str], roe_pct: Optional[float]) -> str:
    s = (sector or '').strip().lower()
    stem = base_symbol(symbol) if symbol else ''
    if stem in INVESTMENT_TRUST_STEMS or any(k in s for k in ('investment trust', 'investment holding', 'closed-end')):
        return 'investment_trust'
    if any(k in s for k in ('real estate', 'property')):
        return 'real_estate'
    if 'insurance' in s:
        return 'insurance'
    if 'bank' in s:
        return 'bank'
    if is_financial_sector(sector):
        return 'finance_lfc'
    if roe_pct is not None and roe_pct >= 25.0:
        return 'asset_light_growth'
    return 'general_industrial'


def compute_mos_pct(fair_value: Optional[float], price: Optional[float]) -> Optional[float]:
    """Canonical Margin of Safety % shared across pipelines.py and recompute.py."""
    fv = _to_float(fair_value)
    px = _to_float(price)
    if fv is None or px is None or fv <= 0.0 or px <= 0.0:
        return None
    if fv >= px:
        return round(((fv - px) / fv) * 100.0, 2)
    return round(max(-99.9, ((fv - px) / px) * 100.0), 2)


def compute_fair_value_and_risk(
    price: Optional[float],
    sector: str,
    db_metrics: Optional[Dict[str, Any]] = None,
    report: Optional[Dict[str, Any]] = None,
    tv: Optional[Dict[str, Any]] = None,
    tech_sig: Optional[Dict[str, Any]] = None,
    qual_summary: Optional[Dict[str, Any]] = None,
    symbol: Optional[str] = None,
    risk_free_rate: Optional[float] = None,
    market_risk_premium: Optional[float] = None,
    cost_of_equity: Optional[float] = None,
    normalized_roe_pct: Optional[float] = None,
) -> Dict[str, Any]:
    metrics = db_metrics or {}
    rep = report or {}
    tv_data = tv or {}
    tech = tech_sig or {}
    eff_symbol = (symbol or rep.get('symbol') or '').strip().upper() or None

    px = _to_float(price)
    tv_px = _to_float(tv_data.get('tv_close'))
    ref_px = px if (px is not None and px > 0) else tv_px

    models: Dict[str, Dict[str, Any]] = {
        'graham': {'value': None, 'source': None},
        'ncavps': {'value': None, 'source': None},
        'lynch': {'value': None, 'source': None},
        'ddm': {'value': None, 'source': None},
    }

    db_graham = _to_float(metrics.get('graham_number'))
    rep_eps = _to_float(rep.get('eps'))
    rep_eq = _to_float(rep.get('total_equity'))
    rep_sh = _to_float(rep.get('shares_outstanding'))
    db_pe = _to_float(metrics.get('pe'))
    db_pb = _to_float(metrics.get('pb'))
    tv_pe = _to_float(tv_data.get('tv_pe_ttm'))
    tv_pb = _to_float(tv_data.get('tv_pb_fq'))

    tv_roe_pct_raw = _to_float(tv_data.get('tv_roe'))

    db_bvps_val: Optional[float] = (
        (rep_eq / rep_sh)
        if (rep_eq is not None and rep_sh is not None and rep_sh > 0)
        else (
            (ref_px / db_pb)
            if (db_pb is not None and db_pb > 0 and ref_px is not None and ref_px > 0)
            else None
        )
    )
    tv_bvps_val: Optional[float] = (
        (ref_px / tv_pb)
        if (tv_pb is not None and tv_pb > 0 and ref_px is not None and ref_px > 0)
        else None
    )

    if db_bvps_val is not None:
        eff_bvps: Optional[float] = db_bvps_val
        bvps_source: Optional[str] = 'DB'
    elif tv_bvps_val is not None:
        eff_bvps = tv_bvps_val
        bvps_source = 'TV Est.'
    else:
        eff_bvps = None
        bvps_source = None

    rep_period = str(rep.get('period') or '').strip().lower()
    rep_period_type = str(rep.get('period_type') or '').strip().lower()
    is_annual_or_ttm = rep_period in ('annual', 'ttm') or rep_period_type in ('annual', 'ttm')

    db_eps_val: Optional[float] = None
    if db_pe is not None and db_pe > 0 and ref_px is not None and ref_px > 0:
        db_eps_val = ref_px / db_pe
    elif is_annual_or_ttm and rep_eps is not None:
        db_eps_val = rep_eps

    tv_eps_raw = _to_float(tv_data.get('tv_eps_ttm'))
    tv_eps_val: Optional[float] = tv_eps_raw
    if tv_eps_val is None and tv_pe is not None and tv_pe > 0 and ref_px is not None and ref_px > 0:
        tv_eps_val = ref_px / tv_pe
    if tv_eps_val is None and tv_bvps_val is not None and tv_bvps_val > 0 and tv_roe_pct_raw is not None and tv_roe_pct_raw != 0:
        tv_eps_val = tv_bvps_val * (tv_roe_pct_raw / 100.0)

    if db_eps_val is not None:
        eff_eps: Optional[float] = db_eps_val
        eps_source: Optional[str] = 'DB'
    elif tv_eps_val is not None:
        eff_eps = tv_eps_val
        eps_source = 'TV Est.'
    else:
        eff_eps = None
        eps_source = None

    used_core_earnings = False
    core_net_profit: Optional[float] = None
    core_pe: Optional[float] = None
    if qual_summary and qual_summary.get('has_material_one_off') and qual_summary.get('total_one_off_net_lkr') is not None:
        rep_net = _to_float(rep.get('net_profit')) or _to_float(qual_summary.get('reported_net_profit'))
        if rep_net is not None:
            core_net_profit = rep_net - float(qual_summary['total_one_off_net_lkr'])
            eff_shares = rep_sh
            if (eff_shares is None or eff_shares <= 0) and rep_eps is not None and abs(rep_eps) > 1e-6:
                eff_shares = abs(rep_net / rep_eps)
            if eff_shares is not None and eff_shares > 0:
                eff_eps = core_net_profit / eff_shares
                eps_source = 'DB (Core)'
                db_graham = None
                used_core_earnings = True
                if ref_px is not None and ref_px > 0 and eff_eps > 0:
                    core_pe = round(ref_px / eff_eps, 2)

    db_roe = _to_float(metrics.get('roe'))
    db_roe_pct = (
        (db_roe * 100.0 if abs(db_roe) <= 1.5 else db_roe)
        if db_roe is not None
        else None
    )
    db_div = _to_float(metrics.get('dividend_yield'))
    db_div_pct = (
        (db_div * 100.0 if db_div <= 0.25 else db_div)
        if db_div is not None
        else None
    )
    if db_div_pct is not None and db_div_pct > 25.0:
        db_div_pct = 25.0

    rep_dps = _to_float(rep.get('dividends_per_share'))
    if db_div_pct is None and rep_dps is not None and rep_dps > 0 and ref_px is not None and ref_px > 0:
        db_div_pct = min(25.0, (rep_dps / ref_px) * 100.0)

    tv_roe_pct = _to_float(tv_data.get('tv_roe'))
    tv_div_pct = _to_float(tv_data.get('tv_div_yield'))

    eff_roe_pct = db_roe_pct if (db_roe_pct is not None and db_roe_pct > 0) else (
        tv_roe_pct if (tv_roe_pct is not None and tv_roe_pct > 0) else None
    )
    eff_roe_source = 'DB' if (db_roe_pct is not None and db_roe_pct > 0) else (
        'TV Est.' if (tv_roe_pct is not None and tv_roe_pct > 0) else None
    )
    eff_div_pct = db_div_pct if (db_div_pct is not None and db_div_pct >= 0) else (
        tv_div_pct if (tv_div_pct is not None and tv_div_pct >= 0) else 0.0
    )

    eff_pe_ratio = db_pe if (db_pe is not None and db_pe > 0) else (
        (ref_px / eff_eps) if (eff_eps is not None and eff_eps > 0 and ref_px is not None and ref_px > 0) else tv_pe
    )
    eff_pb_ratio = db_pb if (db_pb is not None and db_pb > 0) else (
        (ref_px / eff_bvps) if (eff_bvps is not None and eff_bvps > 0 and ref_px is not None and ref_px > 0) else tv_pb
    )

    val_profile = _resolve_valuation_profile(sector, eff_symbol, eff_roe_pct)

    db_dps = rep_dps if (rep_dps is not None and rep_dps > 0) else (
        (ref_px * (db_div_pct / 100.0)) if (db_div_pct is not None and db_div_pct > 0 and ref_px is not None and ref_px > 0) else None
    )
    tv_dps = (
        (ref_px * (tv_div_pct / 100.0))
        if (tv_div_pct is not None and tv_div_pct > 0 and ref_px is not None and ref_px > 0)
        else None
    )
    if risk_free_rate is None or market_risk_premium is None:
        try:
            from .settings import get_settings
            st_cfg = get_settings()
            if risk_free_rate is None:
                risk_free_rate = st_cfg.risk_free_rate
            if market_risk_premium is None:
                market_risk_premium = st_cfg.market_risk_premium
        except Exception:
            pass
    eff_rf = clamp(float(risk_free_rate if risk_free_rate is not None else 0.095), 0.02, 0.30)
    eff_mrp = clamp(float(market_risk_premium if market_risk_premium is not None else 0.05), 0.02, 0.15)
    req_return = clamp(eff_rf + max(0.04, eff_mrp * 0.9), 0.10, 0.28)
    fin_ke = (
        clamp(float(cost_of_equity), 0.13, 0.30)
        if cost_of_equity is not None and math.isfinite(float(cost_of_equity))
        else clamp(eff_rf + max(0.065, eff_mrp * 1.4), 0.13, 0.30)
    )
    eff_fin_roe_pct = (
        float(normalized_roe_pct)
        if (normalized_roe_pct is not None and math.isfinite(float(normalized_roe_pct)) and float(normalized_roe_pct) > 0)
        else eff_roe_pct
    )
    roe_for_g = db_roe_pct if (db_roe_pct is not None and db_roe_pct > 0) else tv_roe_pct
    g_ddm = clamp((roe_for_g * 0.35) / 100.0, 0.02, 0.08) if (roe_for_g is not None and roe_for_g > 0) else 0.03

    def _populate_ddm() -> None:
        if eff_div_pct < 5.0:
            return
        denom = max(0.03, req_return - g_ddm)
        if db_dps is not None and db_dps > 0:
            ddm_val = db_dps * (1.0 + g_ddm) / denom
            models['ddm'] = {'value': round(ddm_val, 2), 'source': 'DB'}
        elif tv_dps is not None and tv_dps > 0:
            ddm_val = tv_dps * (1.0 + g_ddm) / denom
            models['ddm'] = {'value': round(ddm_val, 2), 'source': 'TV Est.'}

    active_keys: tuple[str, ...]
    if val_profile in ('bank', 'finance_lfc'):
        valuation_method_label = 'Bank Justified P/B + P/E' if val_profile == 'bank' else 'Finance Justified P/B + P/E'
        if eff_bvps is not None and eff_bvps > 0 and eff_fin_roe_pct is not None and eff_fin_roe_pct > 0:
            roe_dec = eff_fin_roe_pct / 100.0
            g_bank = clamp(roe_dec * 0.35, 0.02, 0.06)
            justified_pb = clamp((roe_dec - g_bank) / max(0.04, fin_ke - g_bank), 0.25, 3.0)
            models['justified_pb'] = {
                'value': round(eff_bvps * justified_pb, 2),
                'source': _combine_sources(bvps_source, eff_roe_source),
            }
        if eff_eps is not None and eff_eps > 0:
            models['sector_pe'] = {
                'value': round(eff_eps * 6.5, 2),
                'source': eps_source or 'DB',
            }
        _populate_ddm()
        active_keys = ('justified_pb', 'sector_pe', 'ddm')
    elif val_profile == 'insurance':
        valuation_method_label = 'Insurance Justified P/B + P/E'
        if eff_bvps is not None and eff_bvps > 0 and eff_fin_roe_pct is not None and eff_fin_roe_pct > 0:
            roe_dec = eff_fin_roe_pct / 100.0
            g_ins = clamp(roe_dec * 0.35, 0.02, 0.06)
            justified_pb = clamp((roe_dec - g_ins) / max(0.04, fin_ke - g_ins), 0.25, 3.0)
            models['justified_pb'] = {
                'value': round(eff_bvps * justified_pb, 2),
                'source': _combine_sources(bvps_source, eff_roe_source),
            }
        if eff_eps is not None and eff_eps > 0:
            models['sector_pe'] = {
                'value': round(eff_eps * 7.5, 2),
                'source': eps_source or 'DB',
            }
        _populate_ddm()
        active_keys = ('justified_pb', 'sector_pe', 'ddm')
    elif val_profile in ('real_estate', 'investment_trust'):
        if val_profile == 'investment_trust':
            valuation_method_label = 'Investment Trust NAV + Core P/E'
            nav_mult = 0.75
        else:
            valuation_method_label = 'Real Estate NAV + Core P/E'
            nav_mult = 0.80
        if eff_bvps is not None and eff_bvps > 0:
            models['nav_discount'] = {
                'value': round(eff_bvps * nav_mult, 2),
                'source': bvps_source or 'DB',
            }
        if eff_eps is not None and eff_eps > 0:
            models['sector_pe'] = {
                'value': round(eff_eps * 8.0, 2),
                'source': eps_source or 'DB',
            }
        active_keys = ('nav_discount', 'sector_pe')
    elif val_profile == 'asset_light_growth':
        valuation_method_label = 'Asset-Light Growth'
        if eff_eps is not None and eff_eps > 0 and eff_roe_pct is not None and eff_roe_pct > 0:
            g_lynch = clamp(eff_roe_pct * 0.6, 0.0, 20.0)
            d_lynch = clamp(eff_div_pct, 0.0, 10.0)
            fair_pe = clamp(g_lynch + d_lynch, 6.0, 20.0)
            models['lynch'] = {
                'value': round(eff_eps * fair_pe, 2),
                'source': _combine_sources(eps_source, eff_roe_source),
            }
            growth_pct = clamp(eff_roe_pct * 0.4, 0.0, 20.0)
            ep_mult = clamp(8.0 + growth_pct * 0.5, 10.0, 18.0)
            models['earnings_power'] = {
                'value': round(eff_eps * ep_mult, 2),
                'source': _combine_sources(eps_source, eff_roe_source),
            }
        active_keys = ('lynch', 'earnings_power')
    else:
        valuation_method_label = 'Industrial Blend'
        if db_graham is not None and db_graham > 0:
            models['graham'] = {'value': round(db_graham, 2), 'source': 'DB'}
        elif eff_eps is not None and eff_eps > 0 and eff_bvps is not None and eff_bvps > 0:
            models['graham'] = {
                'value': round(math.sqrt(22.5 * eff_eps * eff_bvps), 2),
                'source': _combine_sources(eps_source, bvps_source),
            }
        curr_assets = _to_float(rep.get('current_assets'))
        tot_liab = _to_float(rep.get('total_liabilities'))
        if curr_assets is not None and tot_liab is not None and rep_sh is not None and rep_sh > 0:
            ncavps_val = (curr_assets - tot_liab) / rep_sh
            if ncavps_val > 0 and eff_pb_ratio is not None and eff_pb_ratio < 1.2:
                models['ncavps'] = {'value': round(ncavps_val, 2), 'source': 'DB'}
        if eff_eps is not None and eff_eps > 0 and eff_roe_pct is not None and eff_roe_pct > 0:
            g_lynch = clamp(eff_roe_pct * 0.6, 0.0, 20.0)
            d_lynch = clamp(eff_div_pct, 0.0, 10.0)
            fair_pe = clamp(g_lynch + d_lynch, 6.0, 22.0)
            models['lynch'] = {
                'value': round(eff_eps * fair_pe, 2),
                'source': _combine_sources(eps_source, eff_roe_source),
            }
        _populate_ddm()
        active_keys = ('graham', 'lynch', 'ddm', 'ncavps')

    contributing_pairs: List[tuple[float, str]] = []
    for key in active_keys:
        if key not in models:
            continue
        val = models[key]['value']
        src = models[key]['source']
        if val is not None and val > 0 and src is not None:
            contributing_pairs.append((float(val), str(src)))

    valuation_confidence = 'normal'
    valuation_guard_reason: Optional[str] = None
    if not contributing_pairs and eff_bvps is not None and eff_bvps > 0:
        de_ratio = _to_float(metrics.get('debt_equity'))
        if de_ratio is None and rep_eq is not None and rep_eq > 0:
            tot_liab = _to_float(rep.get('total_liabilities'))
            if tot_liab is not None:
                de_ratio = tot_liab / rep_eq
        if de_ratio is None or de_ratio < 2.0:
            pb_floor_val = round(eff_bvps * 0.60, 2)
            models['pb_asset_floor'] = {
                'value': pb_floor_val,
                'source': bvps_source or 'DB',
            }
            contributing_pairs.append((float(pb_floor_val), str(bvps_source or 'DB')))
            valuation_guard_reason = 'Normalized P/B Asset Floor (0.60x BVPS)'

    if len(contributing_pairs) >= 2:
        raw_med = float(statistics.median([p[0] for p in contributing_pairs]))
        trimmed = [p for p in contributing_pairs if p[0] <= 4.0 * raw_med]
        if trimmed:
            contributing_pairs = trimmed

    fair_value: Optional[float] = None
    fair_value_source: Optional[str] = None
    non_voting_discount_applied = False
    if contributing_pairs:
        fair_value = round(float(statistics.median([p[0] for p in contributing_pairs])), 2)
        if eff_symbol and eff_symbol.endswith('.X0000'):
            fair_value = round(fair_value * 0.85, 2)
            non_voting_discount_applied = True
        unique_sources = {p[1] for p in contributing_pairs}
        if unique_sources == {'DB'} or unique_sources == {'DB (Core)'}:
            fair_value_source = 'DB'
        elif unique_sources == {'TV Est.'}:
            fair_value_source = 'TV Est.'
        else:
            fair_value_source = 'Mixed'

    if fair_value is not None and ref_px is not None and ref_px > 0 and fair_value > 5.0 * ref_px:
        fair_value = round(5.0 * ref_px, 2)
        valuation_confidence = 'low'
        valuation_guard_reason = 'Fair value capped at 5.0x price (raw outlier > 5x)'

    has_pos_earnings = (
        (eff_roe_pct is not None and eff_roe_pct > 0)
        or (tv_data.get('tv_roe') is not None and float(tv_data.get('tv_roe')) > 0)
        or (_to_float(metrics.get('ebit')) is not None and float(_to_float(metrics.get('ebit')) or 0) > 0)
    )
    if (
        fair_value is not None
        and ref_px is not None
        and ref_px > 0
        and fair_value < ref_px * 0.02
        and has_pos_earnings
    ):
        fair_value = None
        valuation_confidence = 'low'
        valuation_guard_reason = 'Suspected USD/unit mismatch (FV < 2% of price)'

    margin_of_safety_pct: Optional[float] = None
    upside_pct: Optional[float] = None
    valuation_status = 'N/A'
    if fair_value is not None and fair_value > 0 and ref_px is not None and ref_px > 0:
        margin_of_safety_pct = compute_mos_pct(fair_value, ref_px)
        upside_pct = round(((fair_value - ref_px) / ref_px) * 100.0, 2)
        if margin_of_safety_pct is not None and margin_of_safety_pct >= 15.0:
            valuation_status = 'Undervalued'
        elif margin_of_safety_pct is not None and margin_of_safety_pct <= -15.0:
            valuation_status = 'Overvalued'
        else:
            valuation_status = 'Fairly Valued'

    atr_val = _to_float(tech.get('atr_14'))
    stop_loss_atr: Optional[float] = None
    risk_per_share: Optional[float] = None
    atr_14_out: Optional[float] = None
    if ref_px is not None and ref_px > 0 and atr_val is not None and atr_val > 0:
        atr_14_out = round(atr_val, 2)
        risk_per_share = round(2.0 * atr_val, 2)
        stop_loss_atr = round(max(0.0, ref_px - 2.0 * atr_val), 2)

    return {
        'fair_value': fair_value,
        'fair_value_source': fair_value_source,
        'margin_of_safety_pct': margin_of_safety_pct,
        'upside_pct': upside_pct,
        'valuation_status': valuation_status,
        'valuation_models': models,
        'implied_eps': round(eff_eps, 2) if eff_eps is not None else None,
        'implied_eps_source': eps_source,
        'implied_bvps': round(eff_bvps, 2) if eff_bvps is not None else None,
        'implied_bvps_source': bvps_source,
        'stop_loss_atr': stop_loss_atr,
        'risk_per_share': risk_per_share,
        'atr_14': atr_14_out,
        'used_core_earnings': used_core_earnings,
        'core_net_profit': round(core_net_profit, 2) if core_net_profit is not None else None,
        'core_pe': core_pe,
        'valuation_confidence': valuation_confidence,
        'valuation_guard_reason': valuation_guard_reason,
        'valuation_method_label': valuation_method_label,
        'non_voting_discount_applied': non_voting_discount_applied,
        'pe_ratio': round(eff_pe_ratio, 2) if eff_pe_ratio is not None else None,
        'pb_ratio': round(eff_pb_ratio, 2) if eff_pb_ratio is not None else None,
    }


def apply_valuation_and_core_guards(
    *,
    rating: str,
    safety_grade: Optional[str],
    flags: List[str],
    fv: Dict[str, Any],
    db_metrics: Optional[Dict[str, Any]] = None,
    confidence: Optional[str] = None,
    scored_pillars: Optional[List[str]] = None,
) -> tuple[str, Optional[str], List[str], Optional[str]]:
    out_rating = rating
    out_safety = safety_grade
    out_flags = list(flags)
    guard_reason: Optional[str] = fv.get('valuation_guard_reason')

    core_net = fv.get('core_net_profit')
    if fv.get('used_core_earnings') and core_net is not None and float(core_net) <= 0:
        if out_safety in (None, 'Safe', 'Moderate'):
            out_safety = 'Caution'
        if out_rating in ('Strong Buy', 'Buy'):
            out_rating = 'Hold'
        guard_reason = 'Core earnings negative ex-one-off gain'
        if guard_reason not in out_flags:
            out_flags.append(guard_reason)

    pe_ratio = _to_float(fv.get('pe_ratio'))
    if pe_ratio is None and db_metrics:
        pe_ratio = _to_float(db_metrics.get('pe'))
    pb_ratio = _to_float(fv.get('pb_ratio'))
    if pb_ratio is None and db_metrics:
        pb_ratio = _to_float(db_metrics.get('pb'))
    is_deep_value = (
        pe_ratio is not None
        and pe_ratio > 0
        and pe_ratio <= 10.0
        and pb_ratio is not None
        and pb_ratio > 0
        and pb_ratio <= 1.5
    )

    mos = fv.get('margin_of_safety_pct')
    if mos is not None and float(mos) <= -30.0 and out_rating in ('Strong Buy', 'Buy') and not is_deep_value:
        out_rating = 'Hold'
        guard_reason = 'Capped: Overvalued (MOS <= -30%)'
        if guard_reason not in out_flags:
            out_flags.append(guard_reason)

    p2_reasons: List[str] = []
    if scored_pillars is not None:
        if 'quality' not in scored_pillars:
            p2_reasons.append('Quality pillar unscored')
            if 'Missing Quality Pillar' not in out_flags:
                out_flags.append('Missing Quality Pillar')
        if len(scored_pillars) < 3 or 'valuation' not in scored_pillars:
            p2_reasons.append('Fewer than 3 scored pillars (requires Valuation + Quality)')
            if 'Incomplete Pillars (<3)' not in out_flags:
                out_flags.append('Incomplete Pillars (<3)')
    if confidence == 'Low':
        p2_reasons.append('Low data confidence')
        if 'Low Data Confidence' not in out_flags:
            out_flags.append('Low Data Confidence')

    if p2_reasons and out_rating in ('Strong Buy', 'Buy'):
        out_rating = 'Hold'
        guard_reason = f"Capped at Hold: {'; '.join(p2_reasons)}"

    return out_rating, out_safety, out_flags, guard_reason


def get_pipeline_reconciliation() -> Dict[str, Any]:
    db = get_db()
    companies_total = int(db.execute('SELECT COUNT(*) FROM companies').fetchone()[0])
    companies_with_prices = int(
        db.execute(
            'SELECT COUNT(DISTINCT p.symbol) FROM prices p INNER JOIN companies c ON c.symbol = p.symbol'
        ).fetchone()[0]
    )
    reports_total = int(db.execute('SELECT COUNT(*) FROM reports').fetchone()[0])
    reports_auto_verified = int(
        db.execute("SELECT COUNT(*) FROM reports WHERE extraction_status = 'auto_verified'").fetchone()[0]
    )
    reports_needs_review = int(
        db.execute("SELECT COUNT(*) FROM reports WHERE extraction_status = 'needs_review'").fetchone()[0]
    )
    technical_bars_count = int(db.execute('SELECT COUNT(*) FROM technical_bars').fetchone()[0])
    technical_signals_count = int(db.execute('SELECT COUNT(*) FROM technical_signals').fetchone()[0])
    merged_fundamentals_count = int(db.execute('SELECT COUNT(*) FROM merged_fundamentals').fetchone()[0])
    gemini_extractions_count = int(db.execute('SELECT COUNT(*) FROM gemini_extractions').fetchone()[0])
    latest_price_date = db.execute('SELECT MAX(date) FROM prices').fetchone()[0]
    latest_signal_date = db.execute('SELECT MAX(trade_date) FROM technical_signals').fetchone()[0]
    latest_fundamentals_at = db.execute('SELECT MAX(fetched_at) FROM merged_fundamentals').fetchone()[0]
    latest_score_at = db.execute('SELECT MAX(computed_at) FROM scores').fetchone()[0]
    price_discrepancies_count = int(
        db.execute(
            """
            WITH latest_px AS (
                SELECT p.symbol, p.close AS db_price
                FROM prices p
                INNER JOIN (
                    SELECT symbol, MAX(date) AS max_date FROM prices GROUP BY symbol
                ) m ON m.symbol = p.symbol AND m.max_date = p.date
            )
            SELECT COUNT(*)
            FROM merged_fundamentals mf
            INNER JOIN latest_px lp ON lp.symbol = mf.cse_symbol
            WHERE lp.db_price > 0 AND mf.tv_close IS NOT NULL
              AND ABS(mf.tv_close - lp.db_price) / lp.db_price > 0.02
            """
        ).fetchone()[0]
    )
    return {
        'companies_total': companies_total,
        'companies_with_prices': companies_with_prices,
        'companies_missing_prices': max(0, companies_total - companies_with_prices),
        'reports_total': reports_total,
        'reports_auto_verified': reports_auto_verified,
        'reports_needs_review': reports_needs_review,
        'technical_bars_count': technical_bars_count,
        'technical_signals_count': technical_signals_count,
        'merged_fundamentals_count': merged_fundamentals_count,
        'gemini_extractions_count': gemini_extractions_count,
        'latest_price_date': latest_price_date,
        'latest_signal_date': latest_signal_date,
        'latest_fundamentals_at': latest_fundamentals_at,
        'latest_score_at': latest_score_at,
        'price_discrepancies_count': price_discrepancies_count,
    }


def get_gemini_extraction_by_hash(content_hash: str) -> Optional[Dict[str, Any]]:
    db = get_db()
    row = db.execute(
        'SELECT * FROM gemini_extractions WHERE content_hash = ? LIMIT 1',
        (content_hash,),
    ).fetchone()
    return dict(row) if row else None


def upsert_gemini_extraction(row: Dict[str, Any]) -> None:
    db = get_db()
    with transaction(db):
        db.execute(
            """
            INSERT INTO gemini_extractions (
                symbol, file_text, report_period, filing_date, pdf_url, content_hash,
                units_scale, units_multiplier, revenue, gross_profit,
                operating_profit_ebit, finance_cost, profit_before_tax, net_profit,
                total_assets, total_liabilities, total_equity, basic_eps, extracted_at
            ) VALUES (
                :symbol, :file_text, :report_period, :filing_date, :pdf_url, :content_hash,
                :units_scale, :units_multiplier, :revenue, :gross_profit,
                :operating_profit_ebit, :finance_cost, :profit_before_tax, :net_profit,
                :total_assets, :total_liabilities, :total_equity, :basic_eps, :extracted_at
            )
            ON CONFLICT(symbol, pdf_url) DO UPDATE SET
                report_period = excluded.report_period,
                filing_date = excluded.filing_date,
                content_hash = excluded.content_hash,
                units_scale = excluded.units_scale,
                units_multiplier = excluded.units_multiplier,
                revenue = excluded.revenue,
                gross_profit = excluded.gross_profit,
                operating_profit_ebit = excluded.operating_profit_ebit,
                finance_cost = excluded.finance_cost,
                profit_before_tax = excluded.profit_before_tax,
                net_profit = excluded.net_profit,
                total_assets = excluded.total_assets,
                total_liabilities = excluded.total_liabilities,
                total_equity = excluded.total_equity,
                basic_eps = excluded.basic_eps,
                extracted_at = excluded.extracted_at
            """,
            row,
        )


def list_gemini_extractions(symbol: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    db = get_db()
    if symbol and symbol.strip():
        rows = db.execute(
            """
            SELECT * FROM gemini_extractions
            WHERE symbol LIKE ?
            ORDER BY extracted_at DESC, id DESC
            LIMIT ?
            """,
            (f'%{symbol.strip().upper()}%', limit),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT * FROM gemini_extractions
            ORDER BY extracted_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
