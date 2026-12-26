import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import pandas as pd
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from scripts.merge_cse_tradingview import fetch_tradingview_srilanka, standardize_symbol
from scripts.technical_analysis import compute_signals_from_db
from ..db.companies import list_companies
from ..db.pipelines import (
    get_pipeline_reconciliation,
    list_gemini_extractions,
    list_merged_fundamentals,
    list_technical_bars,
    list_technical_signals,
    upsert_merged_fundamentals,
)
from ..services.cse_client import OfflineModeError, ensure_online_mode
from ..services.ops_jobs import start_ops_job
from ..services.symbols import canonicalize_symbol

router = APIRouter(prefix='/api/pipelines')


@router.get('/technical-bars/{symbol}')
async def get_pipeline_technical_bars(symbol: str, limit: int = Query(default=260, ge=1, le=2000)):
    clean = canonicalize_symbol(symbol)
    items = list_technical_bars(clean, limit=limit)
    return {'symbol': clean, 'count': len(items), 'items': items}


@router.get('/technical-signals/{symbol}')
async def get_pipeline_technical_signals(symbol: str, limit: int = Query(default=120, ge=1, le=2000)):
    clean = canonicalize_symbol(symbol)
    items = list_technical_signals(clean, limit=limit)
    latest = items[-1] if items else None
    return {'symbol': clean, 'count': len(items), 'latest': latest, 'items': items}


@router.get('/fundamentals')
async def get_pipeline_fundamentals(
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=350, ge=1, le=1000),
):
    items = list_merged_fundamentals(search=search, limit=limit)
    return {'count': len(items), 'items': items}


@router.get('/gemini-extractions')
async def get_pipeline_gemini_extractions(
    symbol: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    items = list_gemini_extractions(symbol=symbol, limit=limit)
    return {'count': len(items), 'items': items}


@router.post('/compute-technical')
async def post_compute_technical(background: bool = False):
    def _do_compute():
        saved = compute_signals_from_db()
        return {'saved': saved, 'message': f'Computed technical indicators for {saved} series.'}

    if background:
        started, job = start_ops_job('compute_technical', 'Compute Technical Signals', _do_compute, stage='Calculating EMA/RSI/MACD/BB')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'compute_technical', 'job': job})

    res = await asyncio.to_thread(_do_compute)
    return {'saved': res['saved']}


@router.get('/reconciliation')
async def get_pipelines_reconciliation():
    return get_pipeline_reconciliation()


def _sync_tradingview_worker() -> Dict[str, Any]:
    tv_df = fetch_tradingview_srilanka()
    if tv_df is None or tv_df.empty:
        return {'success': True, 'count': 0, 'fetched_at': None, 'message': 'No TradingView rows returned.'}

    sl_tz = timezone(timedelta(hours=5, minutes=30))
    fetched_at = datetime.now(sl_tz).isoformat()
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
    return {'success': True, 'count': saved, 'fetched_at': fetched_at, 'message': f'Updated {saved} TradingView fundamentals.'}


@router.post('/sync-tradingview')
async def post_sync_tradingview(background: bool = False):
    try:
        ensure_online_mode()
    except OfflineModeError as err:
        return JSONResponse(status_code=400, content={'error': str(err)})

    if background:
        started, job = start_ops_job('sync_tv', 'Sync TradingView Ratios', _sync_tradingview_worker, stage='Fetching TradingView Sri Lanka')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'sync_tv', 'job': job})

    try:
        return await asyncio.to_thread(_sync_tradingview_worker)
    except Exception as err:
        return JSONResponse(status_code=502, content={'error': f'TradingView sync failed: {err}'})
