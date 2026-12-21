import logging
from fastapi import APIRouter
from ..db.prices import get_prices_by_symbol
from ..db.settings import get_settings
from ..models import BacktestParams
from ..services.backtest import run_technical_backtest
from ..services.cse_client import get_aspi_data, get_company_chart_data
from ..services.symbols import canonicalize_symbol

router = APIRouter(prefix='/api/backtest')


@router.post('')
async def run_backtest(params: BacktestParams):
    symbol = canonicalize_symbol(params.symbol)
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

    settings = get_settings()
    tx_cost = params.transaction_cost_pct if params.transaction_cost_pct is not None else settings.transaction_cost_pct
    result = run_technical_backtest(
        params=params.model_copy(update={'symbol': symbol, 'transaction_cost_pct': tx_cost}),
        stock_bars=stock_bars,
        aspi_bars=aspi_bars,
        annual_risk_free=settings.risk_free_rate,
    )
    return result.model_dump()
