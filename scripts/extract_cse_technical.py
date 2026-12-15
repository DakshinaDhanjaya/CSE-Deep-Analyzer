import argparse
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import httpx
import pandas as pd

from server.db.connection import close_db, get_db
from server.db.pipelines import upsert_technical_bars
from server.services.cse_client import BROWSER_HEADERS, CSE_BASE_URL

SL_TZ = timezone(timedelta(hours=5, minutes=30))
DEFAULT_HEADERS = {
    **BROWSER_HEADERS,
    'Content-Type': 'application/x-www-form-urlencoded',
}


class CSETechnicalClient:
    def __init__(
        self,
        min_delay_sec: float = 1.5,
        timeout_sec: float = 20.0,
        max_retries: int = 4,
        backoff_base_sec: float = 1.5,
    ) -> None:
        self.min_delay_sec = min_delay_sec
        self.max_retries = max_retries
        self.backoff_base_sec = backoff_base_sec
        self._last_request_at = 0.0
        self._client = httpx.Client(
            timeout=timeout_sec,
            headers=DEFAULT_HEADERS,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> 'CSETechnicalClient':
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def _throttle(self) -> None:
        if self._last_request_at > 0:
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.min_delay_sec:
                time.sleep(self.min_delay_sec - elapsed)
        self._last_request_at = time.monotonic()

    def post_form(self, endpoint: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        url = f'{CSE_BASE_URL}/{endpoint.lstrip("/")}'
        form_data = {k: str(v) for k, v in (payload or {}).items()}
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries):
            try:
                self._throttle()
                response = self._client.post(url, data=form_data)
                if response.status_code == 429 or response.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f'CSE HTTP {response.status_code}',
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                return json.loads(response.text) if response.text else {}
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500 and exc.response.status_code != 429:
                    raise
                if attempt < self.max_retries - 1:
                    time.sleep(self.backoff_base_sec * (2 ** attempt))

        raise RuntimeError(f'Request failed for {url}: {last_error}')

    def fetch_today_share_price(self) -> Any:
        return self.post_form('todaySharePrice')

    def fetch_trade_summary(self) -> Any:
        return self.post_form('tradeSummary')

    def fetch_company_chart(self, stock_id: int | str, period: int | str = 5) -> Any:
        return self.post_form('companyChartDataByStock', {'stockId': stock_id, 'period': period})

    def fetch_aspi_data(self, period: int | str = 5) -> Any:
        return self.post_form('chartData', {'chartId': '1', 'period': period})

    def fetch_snp_data(self) -> Any:
        return self.post_form('snpData', {})


def _to_float(value: Any) -> Optional[float]:
    if value is None or value == '':
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _to_sl_datetime_str(raw: Any) -> Optional[str]:
    if isinstance(raw, (int, float)) and math.isfinite(raw):
        sec = raw / 1000.0 if raw > 1e12 else float(raw)
        return datetime.fromtimestamp(sec, tz=SL_TZ).strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        if text.isdigit():
            val = float(text)
            sec = val / 1000.0 if val > 1e12 else val
            return datetime.fromtimestamp(sec, tz=SL_TZ).strftime('%Y-%m-%d %H:%M:%S')
        try:
            iso = text[:-1] + '+00:00' if text.endswith('Z') else text
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=SL_TZ)
            return dt.astimezone(SL_TZ).strftime('%Y-%m-%d %H:%M:%S')
        except ValueError:
            return text
    return None


def normalize_today_share_price(raw: Any, fetched_at: str) -> pd.DataFrame:
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        items = [x for x in raw if isinstance(x, dict)]
    elif isinstance(raw, dict):
        for key in ('reqTodaySharePrice', 'reqTradeSummery', 'data'):
            candidate = raw.get(key)
            if isinstance(candidate, list):
                items = [x for x in candidate if isinstance(x, dict)]
                break

    rows: List[Dict[str, Any]] = []
    for item in items:
        symbol = str(item.get('symbol') or '').strip().upper()
        if not symbol:
            continue
        rows.append(
            {
                'stock_id': item.get('id'),
                'symbol': symbol,
                'name': item.get('name'),
                'open': _to_float(item.get('open')),
                'high': _to_float(item.get('high')),
                'low': _to_float(item.get('low')),
                'close': _to_float(
                    item.get('price')
                    if item.get('price') is not None
                    else item.get('closingPrice')
                    if item.get('closingPrice') is not None
                    else item.get('lastTradedPrice')
                ),
                'previous_close': _to_float(item.get('previousClose')),
                'change': _to_float(item.get('change')),
                'change_pct': _to_float(item.get('percentageChange')),
                'volume': _to_float(item.get('sharevolume') if item.get('sharevolume') is not None else item.get('qty')),
                'turnover': _to_float(item.get('turnover')),
                'trades': _to_float(item.get('tradevolume')),
                'market_cap': _to_float(item.get('marketCap')),
                'fetched_at': fetched_at,
            }
        )

    columns = [
        'stock_id', 'symbol', 'name', 'open', 'high', 'low', 'close',
        'previous_close', 'change', 'change_pct', 'volume', 'turnover',
        'trades', 'market_cap', 'fetched_at',
    ]
    df = pd.DataFrame(rows, columns=columns)
    if not df.empty:
        df = df.drop_duplicates(subset=['symbol'], keep='last').sort_values('symbol').reset_index(drop=True)
    return df


def normalize_chart_data(raw: Any, identifier: str, period: str, fetched_at: str) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []

    if isinstance(raw, dict) and isinstance(raw.get('priceList'), list):
        for entry in raw['priceList']:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            ts = _to_sl_datetime_str(entry[0])
            close = _to_float(entry[1])
            if ts is None or close is None:
                continue
            rows.append(
                {
                    'identifier': identifier,
                    'period': period,
                    'timestamp': ts,
                    'date': ts[:10],
                    'open': None,
                    'high': None,
                    'low': None,
                    'close': close,
                    'volume': _to_float(entry[2]) if len(entry) > 2 else None,
                    'turnover': _to_float(entry[3]) if len(entry) > 3 else None,
                    'fetched_at': fetched_at,
                }
            )
    else:
        items: List[Dict[str, Any]] = []
        if isinstance(raw, dict) and isinstance(raw.get('chartData'), list):
            items = [x for x in raw['chartData'] if isinstance(x, dict)]
        elif isinstance(raw, list):
            items = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict):
            for val in raw.values():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    items = [x for x in val if isinstance(x, dict)]
                    break

        for item in items:
            ts = _to_sl_datetime_str(item.get('d') or item.get('t') or item.get('date') or item.get('time'))
            close = _to_float(
                item.get('p')
                if item.get('p') is not None
                else item.get('y')
                if item.get('y') is not None
                else item.get('close')
                if item.get('close') is not None
                else item.get('value')
                if item.get('value') is not None
                else item.get('v')
            )
            if ts is None or close is None:
                continue
            vol = _to_float(item.get('q'))
            if vol is None and item.get('p') is not None:
                vol = _to_float(item.get('v'))
            rows.append(
                {
                    'identifier': identifier,
                    'period': period,
                    'timestamp': ts,
                    'date': ts[:10],
                    'open': _to_float(item.get('o')),
                    'high': _to_float(item.get('h')),
                    'low': _to_float(item.get('l')),
                    'close': close,
                    'volume': vol,
                    'turnover': _to_float(item.get('to')),
                    'fetched_at': fetched_at,
                }
            )

    columns = [
        'identifier', 'period', 'timestamp', 'date',
        'open', 'high', 'low', 'close', 'volume', 'turnover', 'fetched_at',
    ]
    df = pd.DataFrame(rows, columns=columns)
    if not df.empty:
        df = df.drop_duplicates(subset=['identifier', 'timestamp'], keep='last').sort_values('timestamp').reset_index(drop=True)
    return df


def save_dataframe(
    df: pd.DataFrame,
    name: str,
    output_dir: Path,
    stamp: str,
    fmt: str,
) -> List[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    if fmt in ('csv', 'both'):
        csv_path = output_dir / f'{name}_{stamp}.csv'
        df.to_csv(csv_path, index=False)
        written.append(csv_path)
    if fmt in ('parquet', 'both'):
        pq_path = output_dir / f'{name}_{stamp}.parquet'
        try:
            df.to_parquet(pq_path, index=False)
            written.append(pq_path)
        except ImportError as exc:
            if fmt == 'parquet':
                csv_fallback = output_dir / f'{name}_{stamp}.csv'
                df.to_csv(csv_fallback, index=False)
                written.append(csv_fallback)
                print(f'Parquet engine unavailable ({exc}); wrote CSV fallback: {csv_fallback}')
    return written


def _df_to_technical_bars(df: pd.DataFrame, symbol_col: str, date_col: str, source: str, fetched_at: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for rec in df.to_dict(orient='records'):
        close_val = _to_float(rec.get('close'))
        sym_val = str(rec.get(symbol_col) or '').strip().upper()
        date_val = str(rec.get(date_col) or '').strip()
        if not sym_val or not date_val or close_val is None or close_val <= 0:
            continue
        rows.append(
            {
                'symbol': sym_val,
                'trade_date': date_val[:10],
                'open': _to_float(rec.get('open')),
                'high': _to_float(rec.get('high')),
                'low': _to_float(rec.get('low')),
                'close': close_val,
                'volume': _to_float(rec.get('volume')),
                'turnover': _to_float(rec.get('turnover')),
                'source': source,
                'fetched_at': fetched_at,
            }
        )
    return rows


def run_extraction(
    stock_ids: Iterable[int],
    period: str,
    output_dir: Path,
    fmt: str,
    include_today: bool,
    include_indices: bool,
    save_db: bool = False,
) -> List[Path]:
    now_sl = datetime.now(SL_TZ)
    fetched_at = now_sl.isoformat()
    stamp = now_sl.strftime('%Y%m%d_%H%M%S')
    today_str = now_sl.strftime('%Y-%m-%d')
    outputs: List[Path] = []
    db_rows: List[Dict[str, Any]] = []

    with CSETechnicalClient() as client:
        if include_today:
            raw_trade = client.fetch_trade_summary()
            df_today = normalize_today_share_price(raw_trade, fetched_at)
            if df_today.empty:
                raw_today = client.fetch_today_share_price()
                df_today = normalize_today_share_price(raw_today, fetched_at)
            outputs.extend(save_dataframe(df_today, 'today_share_price', output_dir, stamp, fmt))
            if save_db and not df_today.empty:
                df_today_bars = df_today.assign(trade_date=today_str)
                db_rows.extend(_df_to_technical_bars(df_today_bars, 'symbol', 'trade_date', 'tradeSummary', fetched_at))

        stock_frames: List[pd.DataFrame] = []
        for sid in stock_ids:
            raw_chart = client.fetch_company_chart(sid, period=period)
            df_chart = normalize_chart_data(raw_chart, f'stock:{sid}', period, fetched_at)
            if not df_chart.empty:
                stock_frames.append(df_chart)
        if stock_frames:
            df_stocks = pd.concat(stock_frames, ignore_index=True)
            outputs.extend(save_dataframe(df_stocks, f'company_charts_p{period}', output_dir, stamp, fmt))
            if save_db:
                db_rows.extend(_df_to_technical_bars(df_stocks, 'identifier', 'date', 'companyChartDataByStock', fetched_at))

        if include_indices:
            raw_aspi = client.fetch_aspi_data(period=period)
            df_aspi = normalize_chart_data(raw_aspi, 'ASPI', period, fetched_at)
            outputs.extend(save_dataframe(df_aspi, f'index_aspi_p{period}', output_dir, stamp, fmt))
            if save_db and not df_aspi.empty:
                db_rows.extend(_df_to_technical_bars(df_aspi, 'identifier', 'date', 'chartData:ASPI', fetched_at))

            raw_snp = client.fetch_snp_data()
            df_snp = normalize_chart_data(raw_snp, 'SNP_SL20', period, fetched_at)
            outputs.extend(save_dataframe(df_snp, f'index_snp_p{period}', output_dir, stamp, fmt))
            if save_db and not df_snp.empty:
                db_rows.extend(_df_to_technical_bars(df_snp, 'identifier', 'date', 'snpData', fetched_at))

    if save_db and db_rows:
        try:
            get_db()
            upsert_technical_bars(db_rows)
        finally:
            close_db()

    return outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Extract real-time and historical technical data from CSE API.')
    parser.add_argument('--stock-ids', type=int, nargs='*', default=[], help='List of CSE stockId integers.')
    parser.add_argument('--period', type=str, default='5', help='Chart period code (e.g. 1=1D, 5=1Y).')
    parser.add_argument('--output-dir', type=Path, default=Path('data/exports/technical'), help='Output directory.')
    parser.add_argument('--format', choices=('csv', 'parquet', 'both'), default='csv', help='Output file format.')
    parser.add_argument('--skip-today', action='store_true', help='Skip tradeSummary/todaySharePrice snapshot.')
    parser.add_argument('--skip-indices', action='store_true', help='Skip ASPI and S&P SL20 index series.')
    parser.add_argument('--save-db', action='store_true', help='Persist OHLCV/index bars to data/cse-analyst.db.')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    written = run_extraction(
        stock_ids=args.stock_ids,
        period=args.period,
        output_dir=args.output_dir,
        fmt=args.format,
        include_today=not args.skip_today,
        include_indices=not args.skip_indices,
        save_db=args.save_db,
    )
    for path in written:
        print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
