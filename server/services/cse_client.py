import asyncio
import json
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
import httpx

logger = logging.getLogger(__name__)

MAX_CACHE_ENTRIES = 512
RETRIABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
SL_TZ = timezone(timedelta(hours=5, minutes=30))
# Fixed Sri Lankan mercantile holidays observed by CSE (month, day).
SL_FIXED_HOLIDAYS = frozenset({
    (1, 1),    # New Year's Day (if declared/mercantile)
    (2, 4),    # Independence Day
    (4, 13),   # Sinhala & Tamil New Year Eve
    (4, 14),   # Sinhala & Tamil New Year Day
    (5, 1),    # May Day
    (12, 25),  # Christmas Day
})
# Extensible set of variable CSE/CDS closures (Poya days, special holidays) as 'YYYY-MM-DD'.
SL_SPECIAL_HOLIDAYS: Set[str] = {
    # Official 2026 CSE/CDS non-fixed market holidays
    '2026-01-15',  # Thai Pongal
    '2026-03-02',  # Medin Poya
    '2026-04-01',  # Bak Poya
    '2026-04-03',  # Good Friday
    '2026-05-28',  # Hadji
    '2026-06-29',  # Poson Poya
    '2026-07-29',  # Esala Poya
    '2026-08-26',  # Milad-un-Nabi
    '2026-08-27',  # Nikini Poya
    '2026-11-24',  # Il Poya
    '2026-12-23',  # Unduwap Poya
    # Official 2027 CSE/CDS non-fixed market holidays
    '2027-01-15',  # Thai Pongal
    '2027-01-22',  # Duruthu Poya
    '2027-03-10',  # Eid-ul-Fitr
    '2027-03-22',  # Medin Poya
    '2027-03-26',  # Good Friday
    '2027-04-20',  # Bak Poya
    '2027-05-17',  # Hadji
    '2027-05-19',  # Vesak Poya
    '2027-05-20',  # Day after Vesak
    '2027-06-18',  # Poson Poya
    '2027-08-16',  # Nikini Poya
    '2027-09-15',  # Binara Poya
    '2027-10-15',  # Vap Poya
    '2027-10-28',  # Deepawali
    '2027-12-13',  # Unduwap Poya
}
_TRADE_DATE_KEYS = ('tradeDate', 'marketDate', 'lastTradedDate', 'lastTradedTime', 'trade_date', 'sessionDate', 'date')
_shared_client: Optional[httpx.AsyncClient] = None


def _is_non_trading_day(d) -> bool:
    """Return True for weekends, fixed SL mercantile holidays, or special CSE closures."""
    return (
        d.weekday() >= 5
        or (d.month, d.day) in SL_FIXED_HOLIDAYS
        or d.isoformat() in SL_SPECIAL_HOLIDAYS
    )


def _snap_to_weekday(d) -> str:
    """Walk backward past weekends and Sri Lankan mercantile/special holidays."""
    for _ in range(14):
        if not _is_non_trading_day(d):
            break
        d = d - timedelta(days=1)
    return d.isoformat()


def _parse_payload_date(val: Any):
    """Parse CSE API date/timestamp values (ISO, epoch ms/s, DD/MM/YYYY) into an Asia/Colombo date."""
    if val is None:
        return None
    if isinstance(val, (int, float)) and math.isfinite(float(val)):
        ts = float(val)
        if ts > 1e12:
            ts /= 1000.0
        if ts > 1e9:
            return datetime.fromtimestamp(ts, tz=SL_TZ).date()
        return None
    s = str(val).strip()
    if not s:
        return None
    if s.isdigit():
        return _parse_payload_date(int(s))
    try:
        iso = s.replace('Z', '+00:00')
        if len(iso) == 10 and iso[4] == '-' and iso[7] == '-':
            return datetime.fromisoformat(iso).date()
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is not None:
            dt = dt.astimezone(SL_TZ)
        return dt.date()
    except ValueError:
        pass
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def resolve_cse_trading_date(
    payload: Optional[Dict[str, Any]] = None,
    *,
    now_dt: Optional[datetime] = None,
) -> str:
    """Resolve the CSE trading date (Mon-Fri, excl. SL holidays, YYYY-MM-DD) in Asia/Colombo (UTC+05:30).

    Prefers an explicit market/trade date from the CSE API payload when present.
    Otherwise snaps current Asia/Colombo time backward past weekends, fixed Sri Lankan
    mercantile holidays (01-01, 02-04, 04-13, 04-14, 05-01, 12-25), and SL_SPECIAL_HOLIDAYS
    (and before 09:30 SL open, steps back at least one calendar day first).
    """
    if isinstance(payload, dict):
        for key in _TRADE_DATE_KEYS:
            parsed = _parse_payload_date(payload.get(key))
            if parsed is not None:
                return _snap_to_weekday(parsed)

    now_utc = now_dt if now_dt is not None else datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    sl_now = now_utc.astimezone(SL_TZ)
    d = sl_now.date()
    if (sl_now.hour, sl_now.minute) < (9, 30) and d.weekday() == 0:
        d = d - timedelta(days=3)
    return _snap_to_weekday(d)


def _get_shared_client() -> httpx.AsyncClient:
    global _shared_client
    if _shared_client is None or getattr(_shared_client, 'is_closed', False):
        _shared_client = httpx.AsyncClient(timeout=20.0, follow_redirects=True)
    return _shared_client


async def close_shared_client() -> None:
    global _shared_client
    client = _shared_client
    _shared_client = None
    if client is not None and not getattr(client, 'is_closed', False) and hasattr(client, 'aclose'):
        await client.aclose()
from ..db.companies import get_company_by_symbol, list_companies, sync_companies_bulk
from ..db.prices import get_latest_price, get_prices_by_symbol, upsert_prices_bulk
from ..db.settings import get_settings
from ..models import CompanyRecord, PriceBar
from .recompute import recompute_all_scores
from .symbols import base_symbol, canonicalize_symbol

CSE_BASE_URL = 'https://www.cse.lk/api'
OFFLINE_MESSAGE = 'Offline mode is on. Turn it off in System to download.'
SHORT_TTL_SEC = 60.0
LONG_TTL_SEC = 12.0 * 60.0 * 60.0
MIN_REQUEST_INTERVAL_SEC = 1.5

_memory_cache: Dict[str, Tuple[Any, float]] = {}
_rate_lock = asyncio.Lock()
_last_request_at = 0.0

BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Origin': 'https://www.cse.lk',
    'Referer': 'https://www.cse.lk/',
}


class OfflineModeError(RuntimeError):
    pass


def ensure_online_mode() -> None:
    if get_settings().offline_mode:
        raise OfflineModeError(OFFLINE_MESSAGE)


def _get_cache(key: str) -> Optional[Any]:
    entry = _memory_cache.get(key)
    if entry is None:
        return None
    val, expires_at = entry
    if time.monotonic() > expires_at:
        _memory_cache.pop(key, None)
        return None
    return val


def _set_cache(key: str, value: Any, ttl_sec: float) -> None:
    now = time.monotonic()
    if len(_memory_cache) >= MAX_CACHE_ENTRIES:
        expired = [k for k, (_, exp) in _memory_cache.items() if now > exp]
        for k in expired:
            _memory_cache.pop(k, None)
        while len(_memory_cache) >= MAX_CACHE_ENTRIES:
            oldest_key = min(_memory_cache, key=lambda k: _memory_cache[k][1])
            _memory_cache.pop(oldest_key, None)
    _memory_cache[key] = (value, now + ttl_sec)


async def _throttle_cse() -> None:
    global _last_request_at
    async with _rate_lock:
        now = time.monotonic()
        elapsed = now - _last_request_at
        if _last_request_at > 0 and elapsed < MIN_REQUEST_INTERVAL_SEC:
            await asyncio.sleep(MIN_REQUEST_INTERVAL_SEC - elapsed)
        _last_request_at = time.monotonic()


async def fetch_cse_endpoint(
    endpoint: str,
    method: str = 'POST',
    form_body: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    ttl_sec: float = SHORT_TTL_SEC,
    cache_key: Optional[str] = None,
) -> Any:
    ensure_online_mode()
    key = cache_key or f'{method}:{endpoint}:{json.dumps(form_body or json_body or {}, sort_keys=True)}'
    cached = _get_cache(key)
    if cached is not None:
        return cached

    last_err: Optional[Exception] = None
    client = _get_shared_client()
    for attempt in range(3):
        try:
            await _throttle_cse()
            headers = dict(BROWSER_HEADERS)
            if method == 'GET':
                resp = await client.get(f'{CSE_BASE_URL}/{endpoint}', headers=headers)
            elif form_body is not None:
                headers['Content-Type'] = 'application/x-www-form-urlencoded'
                resp = await client.post(
                    f'{CSE_BASE_URL}/{endpoint}',
                    headers=headers,
                    data=form_body,
                )
            else:
                headers['Content-Type'] = 'application/json'
                resp = await client.post(
                    f'{CSE_BASE_URL}/{endpoint}',
                    headers=headers,
                    json=json_body,
                )

            if resp.status_code >= 400:
                err = RuntimeError(f'CSE HTTP {resp.status_code}')
                if resp.status_code not in RETRIABLE_STATUS_CODES:
                    raise err
                last_err = err
                if attempt < 2:
                    retry_after_raw = resp.headers.get('Retry-After')
                    delay = (2 ** attempt) * 0.7
                    if retry_after_raw:
                        try:
                            delay = max(delay, min(15.0, float(retry_after_raw)))
                        except ValueError:
                            pass
                    await asyncio.sleep(delay)
                    continue
                raise err

            text = resp.text
            parsed = json.loads(text) if text else {}
            _set_cache(key, parsed, ttl_sec)
            return parsed
        except (httpx.TransportError, httpx.TimeoutException, json.JSONDecodeError) as err:
            last_err = err
            if attempt < 2:
                await asyncio.sleep((2 ** attempt) * 0.7)
        except RuntimeError:
            raise

    raise last_err if last_err is not None else RuntimeError('CSE fetch failed')


def _safe_float(raw: Any) -> Optional[float]:
    if raw is None or raw == '':
        return None
    try:
        val = float(raw)
        return val if math.isfinite(val) else None
    except (TypeError, ValueError):
        return None


def _to_iso_date(raw: Any) -> Optional[str]:
    if isinstance(raw, (int, float)) and math.isfinite(raw):
        sec = raw / 1000.0 if raw > 1e12 else raw
        try:
            return datetime.fromtimestamp(sec, tz=timezone.utc).strftime('%Y-%m-%d')
        except (OverflowError, OSError, ValueError):
            logger.warning('Invalid numeric timestamp from CSE API: %r', raw)
            return None
    if isinstance(raw, str) and raw.strip():
        s = raw.strip()
        try:
            if s.endswith('Z'):
                s = s[:-1] + '+00:00'
            return datetime.fromisoformat(s).strftime('%Y-%m-%d')
        except ValueError:
            logger.warning('Unparseable date string from CSE API: %r', raw)
            return None
    return None


def parse_chart_bars(symbol: str, raw: Any) -> List[PriceBar]:
    clean = canonicalize_symbol(symbol)
    bars: List[PriceBar] = []

    if isinstance(raw, dict) and isinstance(raw.get('priceList'), list):
        for p in raw['priceList']:
            if not isinstance(p, list) or len(p) < 2:
                continue
            close = _safe_float(p[1])
            if close is None or close <= 0:
                continue
            dt = _to_iso_date(p[0])
            if dt is None:
                continue
            vol = _safe_float(p[2]) if len(p) > 2 else None
            bars.append(
                PriceBar(
                    symbol=clean,
                    date=dt,
                    close=close,
                    volume=vol,
                )
            )
    elif (isinstance(raw, dict) and isinstance(raw.get('chartData'), list)) or isinstance(raw, list):
        items = raw['chartData'] if isinstance(raw, dict) else raw
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_close = next(
                (item[k] for k in ('p', 'y', 'v', 'close', 'value') if item.get(k) is not None),
                None,
            )
            close = _safe_float(raw_close)
            if close is None or close <= 0:
                continue
            raw_dt = next(
                (item[k] for k in ('d', 't', 'date') if item.get(k) is not None),
                None,
            )
            dt = _to_iso_date(raw_dt)
            if dt is None:
                continue
            vol: Optional[float] = None
            if item.get('q') is not None:
                vol = _safe_float(item['q'])
            elif item.get('v') is not None and item.get('p') is not None:
                vol = _safe_float(item['v'])
            bars.append(
                PriceBar(
                    symbol=clean,
                    date=dt,
                    open=_safe_float(item.get('o')),
                    high=_safe_float(item.get('h')),
                    low=_safe_float(item.get('l')),
                    close=close,
                    volume=vol,
                    turnover=_safe_float(item.get('to')),
                )
            )
    return bars


async def get_daily_market_summary() -> Dict[str, Any]:
    try:
        data = await fetch_cse_endpoint('dailyMarketSummery', ttl_sec=SHORT_TTL_SEC)
        top_gainers: List[Dict[str, Any]] = []
        try:
            g_data = await fetch_cse_endpoint('topGainers', ttl_sec=SHORT_TTL_SEC)
            if isinstance(g_data, list):
                top_gainers = [
                    {
                        'symbol': g.get('symbol'),
                        'tradePrice': g.get('price'),
                        'percentageChange': (
                            f"{g['changePercentage']:.2f}"
                            if isinstance(g.get('changePercentage'), (int, float))
                            else g.get('changePercentage', '0.00')
                        ),
                    }
                    for g in g_data
                ]
        except Exception:
            top_gainers = []

        top_losers: List[Dict[str, Any]] = []
        try:
            l_data = await fetch_cse_endpoint('topLooses', ttl_sec=SHORT_TTL_SEC)
            if isinstance(l_data, list):
                top_losers = [
                    {
                        'symbol': item.get('symbol'),
                        'tradePrice': item.get('price'),
                        'percentageChange': (
                            f"{item['changePercentage']:.2f}"
                            if isinstance(item.get('changePercentage'), (int, float))
                            else item.get('changePercentage', '0.00')
                        ),
                    }
                    for item in l_data
                ]
        except Exception:
            top_losers = []

        today = data[0][0] if isinstance(data, list) and data and isinstance(data[0], list) and data[0] else {}
        prev = data[1][0] if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list) and data[1] else today
        asi_today = float(today.get('asi') or 0)
        asi_prev = float(prev.get('asi') or asi_today or 1)
        spp_today = float(today.get('spp') or 0)
        spp_prev = float(prev.get('spp') or spp_today or 1)
        turnover_val = float(today.get('marketTurnover') or 0)

        today_date = resolve_cse_trading_date(today)
        if asi_today > 0:
            upsert_prices_bulk(
                [
                    PriceBar(
                        symbol='ASPI',
                        date=today_date,
                        close=asi_today,
                        turnover=turnover_val or None,
                    )
                ]
            )

        return {
            'reqMarketSummery': [
                {
                    'id': 1,
                    'value': asi_today,
                    'change': asi_today - asi_prev,
                    'percentageChange': ((asi_today - asi_prev) / asi_prev) * 100.0 if asi_prev else 0.0,
                },
                {
                    'id': 2,
                    'value': spp_today,
                    'change': spp_today - spp_prev,
                    'percentageChange': ((spp_today - spp_prev) / spp_prev) * 100.0 if spp_prev else 0.0,
                },
            ],
            'reqTurnOver': [{'id': 1, 'value': turnover_val}],
            'reqTopGainerAndLoser': {'topGainers': top_gainers, 'topLosers': top_losers},
            'gainersCount': len(top_gainers),
            'losersCount': len(top_losers),
            'stale': False,
        }
    except Exception:
        aspi_latest = get_latest_price('ASPI')
        if aspi_latest:
            return {
                'reqMarketSummery': [
                    {'id': 1, 'value': aspi_latest.close, 'change': 0, 'percentageChange': 0},
                    {'id': 2, 'value': 0, 'change': 0, 'percentageChange': 0},
                ],
                'reqTurnOver': [{'id': 1, 'value': aspi_latest.turnover or 0}],
                'reqTopGainerAndLoser': {'topGainers': [], 'topLosers': []},
                'gainersCount': 0,
                'losersCount': 0,
                'stale': True,
            }
        raise


async def get_all_sectors() -> Dict[str, Any]:
    data = await fetch_cse_endpoint('allSectors', ttl_sec=SHORT_TTL_SEC)
    return {'reqSectors': data if isinstance(data, list) else data.get('reqSectors', [])}


async def get_trade_summary() -> Any:
    data = await fetch_cse_endpoint('tradeSummary', ttl_sec=SHORT_TTL_SEC)
    items = data.get('reqTradeSummery') if isinstance(data, dict) else None
    if isinstance(items, list) and items:
        today_date = resolve_cse_trading_date(data)
        bars: List[PriceBar] = []
        companies: List[CompanyRecord] = []
        for item in items:
            if not isinstance(item, dict) or not item.get('symbol'):
                continue
            clean = canonicalize_symbol(str(item['symbol']))
            companies.append(
                CompanyRecord(
                    symbol=clean,
                    name=item.get('name') or clean,
                    sector=item.get('sector') or 'Listed Equity',
                    stock_id=item['id'] if isinstance(item.get('id'), int) else None,
                    market_cap=float(item['marketCap']) if isinstance(item.get('marketCap'), (int, float)) else None,
                )
            )
            raw_close = item.get('price') or item.get('closingPrice') or item.get('lastTradedPrice') or 0
            close = float(raw_close)
            if math.isfinite(close) and close > 0:
                vol = item.get('sharevolume') if item.get('sharevolume') is not None else item.get('qty')
                bars.append(
                    PriceBar(
                        symbol=clean,
                        date=today_date,
                        open=float(item['open']) if item.get('open') is not None else None,
                        high=float(item['high']) if item.get('high') is not None else None,
                        low=float(item['low']) if item.get('low') is not None else None,
                        close=close,
                        volume=float(vol) if vol is not None else None,
                        turnover=float(item['turnover']) if item.get('turnover') is not None else None,
                    )
                )
        if companies:
            sync_companies_bulk(companies, preserve_spsl_default=True)
        if bars:
            upsert_prices_bulk(bars)
    return data


async def get_today_share_price() -> Any:
    return await fetch_cse_endpoint('todaySharePrice', ttl_sec=SHORT_TTL_SEC)


async def get_aspi_data() -> Any:
    data = await fetch_cse_endpoint(
        'chartData',
        form_body={'chartId': '1', 'period': '5'},
        ttl_sec=LONG_TTL_SEC,
        cache_key='chartData:ASPI:5',
    )
    bars = parse_chart_bars('ASPI', data)
    if bars:
        upsert_prices_bulk(bars)
    return data


async def get_snp_data() -> Any:
    return await fetch_cse_endpoint('snpData', ttl_sec=LONG_TTL_SEC)


async def _fetch_profile_sector(symbol: str) -> Optional[str]:
    try:
        clean = canonicalize_symbol(symbol)
        profile = await fetch_cse_endpoint(
            'companyProfile',
            form_body={'symbol': clean},
            ttl_sec=LONG_TTL_SEC,
            cache_key=f'companyProfile:{clean}',
        )
        info_list = profile.get('reqComSumInfo') if isinstance(profile, dict) else None
        if isinstance(info_list, list) and info_list:
            sector = info_list[0].get('sector')
            if isinstance(sector, str) and sector.strip():
                return sector.strip()
        return None
    except Exception:
        return None


async def get_company_info_summary(symbol: str) -> Dict[str, Any]:
    clean = canonicalize_symbol(symbol)
    try:
        data = await fetch_cse_endpoint(
            'companyInfoSummery',
            form_body={'symbol': clean},
            ttl_sec=SHORT_TTL_SEC,
            cache_key=f'companyInfo:{clean}',
        )
        info = data.get('reqSymbolInfo') if isinstance(data, dict) and isinstance(data.get('reqSymbolInfo'), dict) else (data if isinstance(data, dict) else {})
        price = float(info.get('closingPrice') or info.get('lastTradedPrice') or 0)
        existing = get_company_by_symbol(clean)
        resolved_sector = info.get('sectorName') or info.get('sector') or (existing.sector if existing else 'Unknown')
        if resolved_sector in ('Unknown', 'Listed Equity'):
            profile_sector = await _fetch_profile_sector(clean)
            if profile_sector:
                resolved_sector = profile_sector

        if any(info.get(k) is not None for k in ('name', 'sectorName', 'id', 'marketCap', 'quantityIssued')):
            sync_companies_bulk(
                [
                    CompanyRecord(
                        symbol=clean,
                        name=info.get('name') or (existing.name if existing else clean),
                        sector=resolved_sector,
                        isin=info.get('isin'),
                        stock_id=info['id'] if isinstance(info.get('id'), int) else (existing.stock_id if existing else None),
                        market_cap=(
                            float(info['marketCap'])
                            if isinstance(info.get('marketCap'), (int, float))
                            else (existing.market_cap if existing else None)
                        ),
                        quantity_issued=(
                            float(info['quantityIssued'])
                            if isinstance(info.get('quantityIssued'), (int, float))
                            else (existing.quantity_issued if existing else None)
                        ),
                    )
                ],
                preserve_spsl_default=True,
            )

        if math.isfinite(price) and price > 0:
            upsert_prices_bulk(
                [
                    PriceBar(
                        symbol=clean,
                        date=resolve_cse_trading_date(info),
                        open=float(info['open']) if info.get('open') is not None else None,
                        high=float(info['hiTrade']) if info.get('hiTrade') is not None else None,
                        low=float(info['lowTrade']) if info.get('lowTrade') is not None else None,
                        close=price,
                        volume=float(info['tdyShareVolume']) if info.get('tdyShareVolume') is not None else None,
                        turnover=float(info['tdyTurnover']) if info.get('tdyTurnover') is not None else None,
                    )
                ]
            )

        return {
            **(data if isinstance(data, dict) else {}),
            'reqSymbolInfo': {**info, 'sectorName': resolved_sector},
            'stale': False,
        }
    except Exception:
        comp = get_company_by_symbol(clean)
        latest_bar = get_latest_price(clean)
        if comp or latest_bar:
            return {
                'reqSymbolInfo': {
                    'symbol': clean,
                    'name': comp.name if comp else clean,
                    'sectorName': comp.sector if comp else 'Unknown',
                    'closingPrice': latest_bar.close if latest_bar else None,
                    'marketCap': comp.market_cap if comp else None,
                    'percentageChange': 0,
                },
                'stale': True,
            }
        raise


async def get_company_chart_data(symbol: str) -> Dict[str, Any]:
    clean = canonicalize_symbol(symbol)
    try:
        comp = get_company_by_symbol(clean)
        stock_id = comp.stock_id if comp else None
        if not stock_id:
            try:
                info = await get_company_info_summary(clean)
                stock_id = info.get('reqSymbolInfo', {}).get('id')
            except Exception:
                stock_id = None

        form_body = {'stockId': str(stock_id) if stock_id else clean, 'period': '5'}
        data = await fetch_cse_endpoint(
            'companyChartDataByStock',
            form_body=form_body,
            ttl_sec=LONG_TTL_SEC,
            cache_key=f"chart:{clean}:{stock_id or 'sym'}",
        )
        bars = parse_chart_bars(clean, data)
        if bars:
            upsert_prices_bulk(bars)
        return {**(data if isinstance(data, dict) else {'data': data}), 'stale': False}
    except Exception:
        stored = get_prices_by_symbol(clean)
        if stored:
            return {
                'priceList': [
                    [
                        int(datetime.fromisoformat(f'{b.date}T00:00:00+00:00').timestamp() * 1000),
                        b.close,
                        b.volume or 0,
                    ]
                    for b in stored
                ],
                'stale': True,
            }
        raise


async def get_all_security_codes() -> List[Dict[str, Any]]:
    data = await fetch_cse_endpoint(
        'allSecurityCode',
        method='GET',
        ttl_sec=LONG_TTL_SEC,
        cache_key='allSecurityCode',
    )
    return data if isinstance(data, list) else []


async def get_sp_sl20_symbols() -> Set[str]:
    data = await fetch_cse_endpoint('spsl', ttl_sec=LONG_TTL_SEC, cache_key='spsl')
    items = data.get('reqSNPIndices') if isinstance(data, dict) else []
    symbols: Set[str] = set()
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and item.get('symbol'):
                symbols.add(canonicalize_symbol(str(item['symbol'])))
    return symbols


async def get_financial_announcements_feed(from_date: str, to_date: str) -> List[Dict[str, Any]]:
    data = await fetch_cse_endpoint(
        'getFinancialAnnouncement',
        form_body={'fromDate': from_date, 'toDate': to_date},
        ttl_sec=LONG_TTL_SEC,
        cache_key=f'finAnnFeed:{from_date}:{to_date}',
    )
    items = data.get('reqFinancialAnnouncemnets') if isinstance(data, dict) else None
    return items if isinstance(items, list) else []


async def get_financial_announcements_raw(symbol: str) -> Dict[str, Any]:
    target_base = base_symbol(symbol).upper()
    now = datetime.now(timezone.utc)
    to_date = now.strftime('%Y-%m-%d')
    from_date = (now - timedelta(days=730)).strftime('%Y-%m-%d')
    items = await get_financial_announcements_feed(from_date, to_date)
    matched = [
        item
        for item in items
        if str(item.get('symbol') or '').strip().upper() == target_base
    ]
    return {
        'reqFinancialAnnouncemnets': matched,
        'reqFinancialFilings': [
            {
                'heading': item.get('fileText') or item.get('name') or 'Financial Filing',
                'broadcastDate': item.get('uploadedDate') or item.get('authorizedDate') or '',
                'path': item.get('path'),
                'id': item.get('id'),
            }
            for item in matched
        ],
    }


async def sync_daily_prices_for_all_companies() -> Dict[str, int]:
    ensure_online_mode()
    bars_upserted = 0
    zero_bar_skipped = 0
    missing_bars_count = 0
    try:
        await get_aspi_data()
    except Exception:
        try:
            await get_daily_market_summary()
        except Exception:
            pass

    trade_symbols: Set[str] = set()
    try:
        trade_data = await get_trade_summary()
        items = trade_data.get('reqTradeSummery') if isinstance(trade_data, dict) else []
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and item.get('symbol'):
                    trade_symbols.add(canonicalize_symbol(str(item['symbol'])))
    except Exception:
        try:
            await get_today_share_price()
        except Exception:
            pass

    companies = list_companies()
    for company in companies:
        try:
            existing_bars = get_prices_by_symbol(company.symbol, 20)
            if len(existing_bars) >= 20:
                continue
            if not existing_bars and trade_symbols and company.symbol not in trade_symbols:
                zero_bar_skipped += 1
                missing_bars_count += 1
                continue
            stock_id = company.stock_id
            if not stock_id:
                zero_bar_skipped += 1
                missing_bars_count += 1
                continue

            chart = await fetch_cse_endpoint(
                'companyChartDataByStock',
                form_body={'stockId': str(stock_id), 'period': '5'},
                ttl_sec=LONG_TTL_SEC,
                cache_key=f'chart:{company.symbol}:{stock_id}',
            )
            bars = parse_chart_bars(company.symbol, chart)
            if bars:
                bars_upserted += upsert_prices_bulk(bars)
            else:
                zero_bar_skipped += 1
                if not existing_bars:
                    missing_bars_count += 1
        except Exception:
            zero_bar_skipped += 1
            continue

    recompute_all_scores()
    return {
        'companiesSynced': len(companies),
        'barsUpserted': bars_upserted,
        'zeroBarSkipped': zero_bar_skipped,
        'missingBarsCount': missing_bars_count,
    }
