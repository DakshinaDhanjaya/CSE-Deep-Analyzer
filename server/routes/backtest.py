import logging
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from ..db.prices import get_prices_by_symbol
from ..db.settings import get_settings
from ..models import BacktestParams
from ..services.backtest import run_technical_backtest, validate_backtest_params
from ..services.cse_client import get_aspi_data, get_company_chart_data
from ..services.symbols import canonicalize_symbol

router = APIRouter(prefix='/api/backtest')


@router.post('')
async def run_backtest(params: BacktestParams):
    settings = get_settings()
    tx_cost = params.transaction_cost_pct if params.transaction_cost_pct is not None else settings.transaction_cost_pct
    symbol = canonicalize_symbol(params.symbol)
    eff_params = params.model_copy(update={'symbol': symbol, 'transaction_cost_pct': tx_cost})

    try:
        validate_backtest_params(eff_params)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})

    stock_bars = get_prices_by_symbol(symbol)
    if len(stock_bars) < 30:
        try:
            await get_company_chart_data(symbol)
        except Exception as exc:
            logging.getLogger(__name__).debug('Chart fetch skipped for %s: %s', symbol, exc)
        stock_bars = get_prices_by_symbol(symbol)

    aspi_bars = get_prices_by_symbol('ASPI')
    if len(aspi_bars) < 30:
        try:
            await get_aspi_data()
        except Exception as exc:
            logging.getLogger(__name__).debug('ASPI fetch skipped: %s', exc)
        aspi_bars = get_prices_by_symbol('ASPI')

    try:
        result = run_technical_backtest(
            params=eff_params,
            stock_bars=stock_bars,
            aspi_bars=aspi_bars,
            annual_risk_free=settings.risk_free_rate,
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})
    return result.model_dump()
