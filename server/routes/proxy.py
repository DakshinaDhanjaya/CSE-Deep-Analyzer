from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from ..models import SymbolRequest
from ..services.cse_client import (
    OfflineModeError,
    get_all_sectors,
    get_aspi_data,
    get_company_chart_data,
    get_company_info_summary,
    get_daily_market_summary,
    get_financial_announcements_raw,
    get_snp_data,
    get_today_share_price,
    get_trade_summary,
)

router = APIRouter(prefix='/api/proxy')


def _cse_error(err: Exception) -> JSONResponse:
    if isinstance(err, OfflineModeError):
        return JSONResponse(status_code=409, content={'error': str(err), 'detail': str(err)})
    return JSONResponse(status_code=502, content={'error': 'Failed to fetch from CSE API', 'details': str(err)})


@router.get('/dailyMarketSummery')
async def daily_market_summary():
    try:
        return await get_daily_market_summary()
    except Exception as err:
        return _cse_error(err)


@router.get('/allSectors')
async def all_sectors():
    try:
        return await get_all_sectors()
    except Exception as err:
        return _cse_error(err)


@router.get('/tradeSummary')
async def trade_summary():
    try:
        return await get_trade_summary()
    except Exception as err:
        return _cse_error(err)


@router.get('/todaySharePrice')
async def today_share_price():
    try:
        return await get_today_share_price()
    except Exception as err:
        return _cse_error(err)


@router.get('/aspiData')
async def aspi_data():
    try:
        return await get_aspi_data()
    except Exception as err:
        return _cse_error(err)


@router.get('/snpData')
async def snp_data():
    try:
        return await get_snp_data()
    except Exception as err:
        return _cse_error(err)


@router.post('/companyInfoSummery')
async def company_info_summary(body: SymbolRequest = Body(default_factory=SymbolRequest)):
    try:
        return await get_company_info_summary(body.symbol)
    except Exception as err:
        return _cse_error(err)


@router.post('/companyChartDataByStock')
async def company_chart_data(body: SymbolRequest = Body(default_factory=SymbolRequest)):
    try:
        return await get_company_chart_data(body.symbol)
    except Exception as err:
        return _cse_error(err)


@router.post('/getFinancialAnnouncement')
async def financial_announcement(body: SymbolRequest = Body(default_factory=SymbolRequest)):
    try:
        return await get_financial_announcements_raw(body.symbol)
    except Exception as err:
        return _cse_error(err)
