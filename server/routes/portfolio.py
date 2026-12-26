import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from ..db.companies import get_company_by_symbol
from ..db.connection import get_db
from ..db.holdings import (
    create_holding,
    delete_holding,
    list_holdings,
    update_holding_last_seen_rating,
)
from ..db.prices import get_latest_price
from ..db.scores import get_score_by_symbol
from ..db.watchlist import add_to_watchlist, list_watchlist, remove_from_watchlist
from ..models import CreateHoldingRequest, WatchlistRequest
from ..services.cse_client import get_company_info_summary
from ..services.macro_regime import (
    compute_symbol_macro_impact,
    get_current_macro_regime,
    normalize_sector,
)
from ..services.math_utils import to_fixed
from ..services.recompute import recompute_score_for_symbol
from ..services.symbols import canonicalize_symbol
from ..services.trader_radar import compute_net_rr_block_reason

router = APIRouter(prefix='/api/portfolio')

CSE_FEE_RATE = 0.0112  # 1.12% per side (~2.23% round-trip)
VALID_TX_TYPES = {'BUY', 'SELL', 'DIVIDEND', 'SPLIT'}


class PortfolioTransactionRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=24)
    tx_type: str = Field(min_length=3, max_length=12)
    tx_date: str = Field(min_length=10, max_length=10)
    quantity: Optional[float] = Field(default=None, gt=0)
    price: Optional[float] = Field(default=None, ge=0)
    fee_lkr: float = Field(default=0.0, ge=0)
    notes: str = ''
    apply_to_holdings: bool = False


def ensure_portfolio_transactions_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS portfolio_transactions (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            tx_type TEXT NOT NULL,
            tx_date TEXT NOT NULL,
            quantity REAL,
            price REAL,
            fee_lkr REAL NOT NULL DEFAULT 0.0,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        '''
    )


def _compute_ledger_rollups(rows: List[sqlite3.Row]) -> Dict[str, Any]:
    """Chronological average-cost rollup returning realized P&L, dividends, fees & net cash flows."""
    tx_sorted = sorted(rows, key=lambda r: (str(r['tx_date']), str(r['created_at'] or '')))
    pos_qty: Dict[str, float] = {}
    pos_cost: Dict[str, float] = {}
    realized_pnl = 0.0
    total_dividends = 0.0
    total_fees_paid = 0.0

    for r in tx_sorted:
        sym = str(r['symbol']).upper()
        tx_type = str(r['tx_type']).upper()
        qty = float(r['quantity']) if r['quantity'] is not None else 0.0
        px = float(r['price']) if r['price'] is not None else 0.0
        fee = float(r['fee_lkr']) if r['fee_lkr'] is not None else 0.0
        total_fees_paid += fee

        if tx_type == 'BUY' and qty > 0:
            pos_qty[sym] = pos_qty.get(sym, 0.0) + qty
            pos_cost[sym] = pos_cost.get(sym, 0.0) + (qty * px) + fee
        elif tx_type == 'SELL' and qty > 0:
            cur_q = pos_qty.get(sym, 0.0)
            cur_c = pos_cost.get(sym, 0.0)
            if cur_q > 0:
                sell_q = min(qty, cur_q)
                avg_unit_cost = cur_c / cur_q
                realized_pnl += (sell_q * px - fee) - (sell_q * avg_unit_cost)
                pos_qty[sym] = max(0.0, cur_q - sell_q)
                pos_cost[sym] = max(0.0, cur_c - (sell_q * avg_unit_cost))
            else:
                realized_pnl += (qty * px - fee)
        elif tx_type == 'DIVIDEND':
            div_amt = qty * px if (qty > 0 and px > 0) else (px if px > 0 else qty)
            total_dividends += max(0.0, div_amt - fee)
        elif tx_type == 'SPLIT' and qty > 0:
            # qty represents split multiplier (e.g. 2.0 for 2-for-1 split); total cost basis unchanged
            if pos_qty.get(sym, 0.0) > 0:
                pos_qty[sym] = pos_qty[sym] * qty

    return {
        'realized_pnl_lkr': to_fixed(realized_pnl, 2),
        'total_dividends_lkr': to_fixed(total_dividends, 2),
        'total_fees_paid_lkr': to_fixed(total_fees_paid, 2),
    }


def _enrich_score_fields(score: Any, current_price: Optional[float], sector: str, macro_snap: Dict[str, Any]) -> Dict[str, Any]:
    if score and score.macro_impact_score is not None and score.macro_stance:
        m_score = score.macro_impact_score
        m_stance = score.macro_stance
        m_drivers = score.macro_drivers or ''
    else:
        m_score, m_stance, _, m_drivers = compute_symbol_macro_impact(
            sector=sector,
            macro_snap=macro_snap,
            db_metrics=score.drivers.metrics.model_dump() if score else {},
            green_flags=score.drivers.green_flags if score else [],
        )
    metrics = score.drivers.metrics if (score and score.drivers and score.drivers.metrics) else None
    pe_val = getattr(metrics, 'pe', None) if metrics else None
    div_val = getattr(metrics, 'dividend_yield', None) if metrics else None
    # scoring.py already persists drivers.metrics.dividend_yield in percentage points (e.g. 0.63 = 0.63%).
    div_pct = float(div_val) if div_val is not None else None
    return {
        'current_rating': score.rating if score else 'Insufficient data',
        'rating': score.rating if score else 'Insufficient data',
        'base_rating': score.base_rating if score else None,
        'composite': score.composite if score else None,
        'composite_score': score.composite if score else None,
        'fair_value': round(float(score.fair_value), 2) if (score and score.fair_value is not None) else None,
        'mos_pct': round(float(score.mos_pct), 1) if (score and score.mos_pct is not None) else None,
        'net_rr_ratio': round(float(score.net_rr_ratio), 2) if (score and score.net_rr_ratio is not None) else None,
        'net_rr_block_reason': compute_net_rr_block_reason(score, current_price) if score else None,
        'safety_tier': score.safety_tier if score else None,
        'market_stage': score.market_stage if score else None,
        'target_price': round(float(score.target_price), 2) if (score and score.target_price is not None) else None,
        'stop_loss': round(float(score.stop_loss), 2) if (score and score.stop_loss is not None) else None,
        'macro_impact_score': m_score,
        'macro_stance': m_stance,
        'macro_drivers': m_drivers,
        'macro_downside_risk_pct': round(float(score.macro_downside_risk_pct), 1) if (score and score.macro_downside_risk_pct is not None) else None,
        'macro_price_bear': round(float(score.macro_price_bear), 2) if (score and score.macro_price_bear is not None) else None,
        'macro_price_base': round(float(score.macro_price_base), 2) if (score and score.macro_price_base is not None) else None,
        'macro_price_bull': round(float(score.macro_price_bull), 2) if (score and score.macro_price_bull is not None) else None,
        'pe_ratio': round(float(pe_val), 2) if pe_val is not None else None,
        'dividend_yield_pct': round(float(div_pct), 2) if div_pct is not None else None,
    }


def _compute_concentration_warnings(enriched_holdings: List[Dict[str, Any]], total_market_value: float) -> List[str]:
    if total_market_value <= 0:
        return []
    by_sym: Dict[str, float] = {}
    by_sec: Dict[str, float] = {}
    for h in enriched_holdings:
        mv = float(h.get('market_value') or 0.0)
        by_sym[h['symbol']] = by_sym.get(h['symbol'], 0.0) + mv
        by_sec[h['sector']] = by_sec.get(h['sector'], 0.0) + mv
    warnings: List[str] = []
    for sym, mv in sorted(by_sym.items(), key=lambda x: -x[1]):
        pct = (mv / total_market_value) * 100.0
        if pct > 25.0:
            warnings.append(f'Single-stock concentration: {sym} is {pct:.1f}% (>25% cap).')
    for sec, mv in sorted(by_sec.items(), key=lambda x: -x[1]):
        pct = (mv / total_market_value) * 100.0
        if pct > 40.0:
            warnings.append(f'Sector concentration: {sec} is {pct:.1f}% (>40% cap).')
    return warnings


@router.get('')
async def get_portfolio():
    holdings = list_holdings()
    watchlist = list_watchlist()
    macro_snap = get_current_macro_regime()
    conn = get_db()
    ensure_portfolio_transactions_table(conn)
    tx_rows = conn.execute(
        'SELECT id, symbol, tx_type, tx_date, quantity, price, fee_lkr, notes, created_at FROM portfolio_transactions ORDER BY tx_date DESC, created_at DESC'
    ).fetchall()
    transactions = [dict(r) for r in tx_rows]
    ledger = _compute_ledger_rollups(tx_rows)

    enriched_holdings: List[Dict[str, Any]] = []
    total_gross_cost = 0.0
    total_market_value = 0.0
    total_net_cost = 0.0
    total_net_exit_value = 0.0
    total_est_rt_fees = 0.0

    w_comp_num = w_comp_den = 0.0
    w_pe_num = w_pe_den = 0.0
    w_div_num = w_div_den = 0.0
    w_mos_num = w_mos_den = 0.0
    w_mac_num = w_mac_den = 0.0

    for h in holdings:
        comp = get_company_by_symbol(h.symbol)
        canon_sector = normalize_sector(comp.sector if comp else 'Unknown')
        latest_price = get_latest_price(h.symbol)
        score = get_score_by_symbol(h.symbol)
        current_price = float(latest_price.close if latest_price else h.buy_price)

        cost_basis = h.quantity * h.buy_price
        market_value = h.quantity * current_price
        gross_pnl = market_value - cost_basis
        gross_pnl_pct = (gross_pnl / cost_basis) * 100.0 if cost_basis > 0 else 0.0

        # CSE 1.12% per side (~2.23% round-trip) fee-adjusted P&L & breakeven
        net_cost = cost_basis * (1.0 + CSE_FEE_RATE)
        net_exit_value = market_value * (1.0 - CSE_FEE_RATE)
        est_rt_fees = (cost_basis * CSE_FEE_RATE) + (market_value * CSE_FEE_RATE)
        net_pnl = net_exit_value - net_cost
        net_pnl_pct = (net_pnl / net_cost) * 100.0 if net_cost > 0 else 0.0
        breakeven_price = h.buy_price * ((1.0 + CSE_FEE_RATE) / (1.0 - CSE_FEE_RATE))

        total_gross_cost += cost_basis
        total_market_value += market_value
        total_net_cost += net_cost
        total_net_exit_value += net_exit_value
        total_est_rt_fees += est_rt_fees

        sc_fields = _enrich_score_fields(score, current_price, canon_sector, macro_snap)
        current_rating = sc_fields['current_rating']
        rating_changed = (
            bool(h.last_seen_rating)
            and h.last_seen_rating != current_rating
            and current_rating != 'Insufficient data'
        )

        if market_value > 0:
            if sc_fields['composite_score'] is not None:
                w_comp_num += market_value * float(sc_fields['composite_score'])
                w_comp_den += market_value
            if sc_fields['pe_ratio'] is not None and float(sc_fields['pe_ratio']) > 0:
                w_pe_num += market_value * float(sc_fields['pe_ratio'])
                w_pe_den += market_value
            if sc_fields['dividend_yield_pct'] is not None:
                w_div_num += market_value * float(sc_fields['dividend_yield_pct'])
                w_div_den += market_value
            if sc_fields['mos_pct'] is not None:
                w_mos_num += market_value * float(sc_fields['mos_pct'])
                w_mos_den += market_value
            if sc_fields['macro_impact_score'] is not None:
                w_mac_num += market_value * float(sc_fields['macro_impact_score'])
                w_mac_den += market_value

        enriched_holdings.append(
            {
                **h.model_dump(),
                'name': comp.name if comp else h.symbol,
                'sector': canon_sector,
                'current_price': round(current_price, 2),
                'cost_basis': to_fixed(cost_basis, 2),
                'gross_cost': to_fixed(cost_basis, 2),
                'market_value': to_fixed(market_value, 2),
                'pnl': to_fixed(gross_pnl, 2),
                'pnl_pct': to_fixed(gross_pnl_pct, 2),
                'gross_pnl': to_fixed(gross_pnl, 2),
                'gross_pnl_pct': to_fixed(gross_pnl_pct, 2),
                'net_cost': to_fixed(net_cost, 2),
                'net_exit_value': to_fixed(net_exit_value, 2),
                'est_round_trip_fees': to_fixed(est_rt_fees, 2),
                'net_pnl': to_fixed(net_pnl, 2),
                'net_pnl_pct': to_fixed(net_pnl_pct, 2),
                'breakeven_price': to_fixed(breakeven_price, 2),
                'rating_changed': rating_changed,
                **sc_fields,
            }
        )

    enriched_watchlist: List[Dict[str, Any]] = []
    for w in watchlist:
        comp = get_company_by_symbol(w.symbol)
        canon_sector = normalize_sector(comp.sector if comp else 'Unknown')
        latest_price = get_latest_price(w.symbol)
        score = get_score_by_symbol(w.symbol)
        px = float(latest_price.close) if latest_price else None
        sc_fields = _enrich_score_fields(score, px, canon_sector, macro_snap)
        enriched_watchlist.append(
            {
                **w.model_dump(),
                'name': comp.name if comp else w.symbol,
                'sector': canon_sector,
                'current_price': round(px, 2) if px is not None else None,
                **sc_fields,
            }
        )

    alerts = [
        {
            'holding_id': h['id'],
            'symbol': h['symbol'],
            'previous_rating': h['last_seen_rating'],
            'current_rating': h['current_rating'],
            'source': 'holding',
        }
        for h in enriched_holdings
        if h['rating_changed']
    ]

    net_unrealized = total_net_exit_value - total_net_cost
    gross_unrealized = total_market_value - total_gross_cost
    summary = {
        'total_gross_cost_lkr': to_fixed(total_gross_cost, 2),
        'total_market_value_lkr': to_fixed(total_market_value, 2),
        'total_net_cost_lkr': to_fixed(total_net_cost, 2),
        'total_net_exit_value_lkr': to_fixed(total_net_exit_value, 2),
        'gross_unrealized_pnl_lkr': to_fixed(gross_unrealized, 2),
        'gross_unrealized_pnl_pct': to_fixed((gross_unrealized / total_gross_cost) * 100.0, 2) if total_gross_cost > 0 else 0.0,
        'net_unrealized_pnl_lkr': to_fixed(net_unrealized, 2),
        'net_unrealized_pnl_pct': to_fixed((net_unrealized / total_net_cost) * 100.0, 2) if total_net_cost > 0 else 0.0,
        'est_round_trip_fees_lkr': to_fixed(total_est_rt_fees, 2),
        'realized_pnl_lkr': ledger['realized_pnl_lkr'],
        'total_dividends_lkr': ledger['total_dividends_lkr'],
        'total_fees_paid_lkr': ledger['total_fees_paid_lkr'],
        'total_net_return_lkr': to_fixed(net_unrealized + ledger['realized_pnl_lkr'] + ledger['total_dividends_lkr'], 2),
        'weighted_composite_score': to_fixed(w_comp_num / w_comp_den, 1) if w_comp_den > 0 else None,
        'weighted_pe': to_fixed(w_pe_num / w_pe_den, 1) if w_pe_den > 0 else None,
        'weighted_div_yield_pct': to_fixed(w_div_num / w_div_den, 2) if w_div_den > 0 else None,
        'weighted_mos_pct': to_fixed(w_mos_num / w_mos_den, 1) if w_mos_den > 0 else None,
        'weighted_macro_impact': to_fixed(w_mac_num / w_mac_den, 1) if w_mac_den > 0 else None,
        'fee_rate_per_side_pct': round(CSE_FEE_RATE * 100.0, 2),
    }

    return {
        'holdings': enriched_holdings,
        'watchlist': enriched_watchlist,
        'transactions': transactions,
        'summary': summary,
        'concentration_warnings': _compute_concentration_warnings(enriched_holdings, total_market_value),
        'alerts': alerts,
        'macro_context': {
            'regime_label': macro_snap.get('regime_label'),
            'overall_macro_score': macro_snap.get('overall_macro_score'),
            'as_of_date': macro_snap.get('as_of_date'),
        },
    }


@router.get('/transactions')
async def list_portfolio_transactions():
    conn = get_db()
    ensure_portfolio_transactions_table(conn)
    rows = conn.execute(
        'SELECT id, symbol, tx_type, tx_date, quantity, price, fee_lkr, notes, created_at FROM portfolio_transactions ORDER BY tx_date DESC, created_at DESC'
    ).fetchall()
    return {
        'count': len(rows),
        'items': [dict(r) for r in rows],
        'rollup': _compute_ledger_rollups(rows),
    }


@router.post('/transactions', status_code=201)
async def create_portfolio_transaction(body: PortfolioTransactionRequest):
    tx_type = body.tx_type.strip().upper()
    if tx_type not in VALID_TX_TYPES:
        return JSONResponse(status_code=400, content={'error': f'Invalid tx_type {tx_type!r}. Use BUY, SELL, DIVIDEND, or SPLIT.'})
    try:
        datetime.strptime(body.tx_date.strip()[:10], '%Y-%m-%d')
    except ValueError:
        return JSONResponse(status_code=400, content={'error': 'tx_date must be YYYY-MM-DD.'})

    symbol = canonicalize_symbol(body.symbol)
    conn = get_db()
    ensure_portfolio_transactions_table(conn)
    tx_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        '''
        INSERT INTO portfolio_transactions (id, symbol, tx_type, tx_date, quantity, price, fee_lkr, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (tx_id, symbol, tx_type, body.tx_date.strip()[:10], body.quantity, body.price, body.fee_lkr, body.notes.strip()[:300], now_iso),
    )
    conn.commit()

    if body.apply_to_holdings and tx_type == 'BUY' and body.quantity and body.price is not None:
        score = get_score_by_symbol(symbol)
        create_holding(
            symbol=symbol,
            quantity=body.quantity,
            buy_price=body.price,
            buy_date=body.tx_date.strip()[:10],
            last_seen_rating=score.rating if score else None,
        )

    return {
        'ok': True,
        'id': tx_id,
        'symbol': symbol,
        'tx_type': tx_type,
        'tx_date': body.tx_date.strip()[:10],
        'quantity': body.quantity,
        'price': body.price,
        'fee_lkr': body.fee_lkr,
        'notes': body.notes.strip()[:300],
        'created_at': now_iso,
    }


@router.delete('/transactions/{tx_id}')
async def delete_portfolio_transaction(tx_id: str):
    conn = get_db()
    ensure_portfolio_transactions_table(conn)
    cur = conn.execute('DELETE FROM portfolio_transactions WHERE id = ?', (tx_id,))
    conn.commit()
    if cur.rowcount == 0:
        return JSONResponse(status_code=404, content={'error': 'Transaction not found'})
    return {'success': True, 'deleted_id': tx_id}


@router.post('/holdings', status_code=201)
async def add_holding(body: CreateHoldingRequest):
    symbol = canonicalize_symbol(body.symbol)
    if get_latest_price(symbol) is None:
        try:
            await get_company_info_summary(symbol)
        except Exception:
            pass

    score = get_score_by_symbol(symbol)
    if score is None:
        score = recompute_score_for_symbol(symbol)

    created = create_holding(
        symbol=symbol,
        quantity=body.quantity,
        buy_price=body.buy_price,
        buy_date=body.buy_date,
        last_seen_rating=score.rating if score else None,
    )
    return created.model_dump()


@router.post('/holdings/{holding_id}/ack')
async def ack_holding(holding_id: str):
    holdings = list_holdings()
    target = next((h for h in holdings if h.id == holding_id), None)
    if target is None:
        return JSONResponse(status_code=404, content={'error': 'Holding not found'})
    score = get_score_by_symbol(target.symbol)
    update_holding_last_seen_rating(target.id, score.rating if score else target.last_seen_rating)
    return {'success': True}


@router.delete('/holdings/{holding_id}')
async def remove_holding(holding_id: str):
    delete_holding(holding_id)
    return {'success': True}


@router.post('/watchlist', status_code=201)
async def create_watchlist_item(body: WatchlistRequest):
    symbol = canonicalize_symbol(body.symbol)
    return add_to_watchlist(symbol).model_dump()


@router.delete('/watchlist/{symbol}')
async def delete_watchlist_item(symbol: str):
    remove_from_watchlist(symbol)
    return {'success': True}
