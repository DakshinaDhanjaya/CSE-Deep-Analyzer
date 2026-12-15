from fastapi import APIRouter
from fastapi.responses import JSONResponse
from ..db.companies import get_company_by_symbol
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

router = APIRouter(prefix='/api/portfolio')


@router.get('')
async def get_portfolio():
    holdings = list_holdings()
    watchlist = list_watchlist()
    macro_snap = get_current_macro_regime()

    enriched_holdings = []
    for h in holdings:
        comp = get_company_by_symbol(h.symbol)
        canon_sector = normalize_sector(comp.sector if comp else 'Unknown')
        latest_price = get_latest_price(h.symbol)
        score = get_score_by_symbol(h.symbol)
        current_price = latest_price.close if latest_price else h.buy_price
        cost_basis = h.quantity * h.buy_price
        market_value = h.quantity * current_price
        pnl = market_value - cost_basis
        pnl_pct = (pnl / cost_basis) * 100.0 if cost_basis > 0 else 0.0
        current_rating = score.rating if score else 'Insufficient data'
        rating_changed = (
            bool(h.last_seen_rating)
            and h.last_seen_rating != current_rating
            and current_rating != 'Insufficient data'
        )
        if score and score.macro_impact_score is not None and score.macro_stance:
            m_score = score.macro_impact_score
            m_stance = score.macro_stance
            m_drivers = score.macro_drivers or ''
        else:
            m_score, m_stance, _, m_drivers = compute_symbol_macro_impact(
                sector=canon_sector,
                macro_snap=macro_snap,
                db_metrics=score.drivers.metrics.model_dump() if score else {},
                green_flags=score.drivers.green_flags if score else [],
            )
        enriched_holdings.append(
            {
                **h.model_dump(),
                'name': comp.name if comp else h.symbol,
                'sector': canon_sector,
                'current_price': current_price,
                'cost_basis': to_fixed(cost_basis, 2),
                'market_value': to_fixed(market_value, 2),
                'pnl': to_fixed(pnl, 2),
                'pnl_pct': to_fixed(pnl_pct, 2),
                'current_rating': current_rating,
                'composite': score.composite if score else None,
                'rating_changed': rating_changed,
                'macro_impact_score': m_score,
                'macro_stance': m_stance,
                'macro_drivers': m_drivers,
            }
        )

    enriched_watchlist = []
    for w in watchlist:
        comp = get_company_by_symbol(w.symbol)
        canon_sector = normalize_sector(comp.sector if comp else 'Unknown')
        latest_price = get_latest_price(w.symbol)
        score = get_score_by_symbol(w.symbol)
        if score and score.macro_impact_score is not None and score.macro_stance:
            m_score = score.macro_impact_score
            m_stance = score.macro_stance
            m_drivers = score.macro_drivers or ''
        else:
            m_score, m_stance, _, m_drivers = compute_symbol_macro_impact(
                sector=canon_sector,
                macro_snap=macro_snap,
                db_metrics=score.drivers.metrics.model_dump() if score else {},
                green_flags=score.drivers.green_flags if score else [],
            )
        enriched_watchlist.append(
            {
                **w.model_dump(),
                'name': comp.name if comp else w.symbol,
                'sector': canon_sector,
                'current_price': latest_price.close if latest_price else None,
                'current_rating': score.rating if score else 'Insufficient data',
                'composite': score.composite if score else None,
                'macro_impact_score': m_score,
                'macro_stance': m_stance,
                'macro_drivers': m_drivers,
            }
        )

    alerts = [
        {
            'holding_id': h['id'],
            'symbol': h['symbol'],
            'previous_rating': h['last_seen_rating'],
            'current_rating': h['current_rating'],
        }
        for h in enriched_holdings
        if h['rating_changed']
    ]

    return {
        'holdings': enriched_holdings,
        'watchlist': enriched_watchlist,
        'alerts': alerts,
        'macro_context': {
            'regime_label': macro_snap.get('regime_label'),
            'overall_macro_score': macro_snap.get('overall_macro_score'),
            'as_of_date': macro_snap.get('as_of_date'),
        },
    }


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
