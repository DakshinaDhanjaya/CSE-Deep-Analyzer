import argparse
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import httpx
import pandas as pd

from server.db.connection import close_db, get_db
from server.db.pipelines import upsert_merged_fundamentals
from server.services.cse_client import BROWSER_HEADERS, CSE_BASE_URL

try:
    from tradingview_screener import Query
except ImportError:
    Query = None

SL_TZ = timezone(timedelta(hours=5, minutes=30))
DEFAULT_HEADERS = {
    **BROWSER_HEADERS,
    'Content-Type': 'application/x-www-form-urlencoded',
}
TV_COLUMNS = [
    'name',
    'close',
    'price_earnings_ttm',
    'price_book_fq',
    'return_on_equity',
    'return_on_assets',
    'earnings_per_share_basic_ttm',
    'debt_to_equity',
    'dividends_yield',
]
CSE_SUFFIX_RE = re.compile(r'^([A-Z0-9_-]+)\.([A-Z])0+$')


class CSEFundamentalClient:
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

    def __enter__(self) -> 'CSEFundamentalClient':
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

    def fetch_universe_symbols(self) -> List[str]:
        raw = self.post_form('tradeSummary')
        items: List[Dict[str, Any]] = []
        if isinstance(raw, list):
            items = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict):
            for key in ('reqTradeSummery', 'reqTodaySharePrice', 'data'):
                if isinstance(raw.get(key), list):
                    items = [x for x in raw[key] if isinstance(x, dict)]
                    break
        if not items:
            raw = self.post_form('todaySharePrice')
            if isinstance(raw, dict) and isinstance(raw.get('reqTodaySharePrice'), list):
                items = [x for x in raw['reqTodaySharePrice'] if isinstance(x, dict)]
        symbols: List[str] = []
        seen = set()
        for item in items:
            sym = str(item.get('symbol') or '').strip().upper()
            if sym and sym not in seen:
                seen.add(sym)
                symbols.append(sym)
        return sorted(symbols)

    def fetch_company_info(self, symbol: str) -> Any:
        return self.post_form('companyInfoSummery', {'symbol': symbol})


def standardize_symbol(raw_symbol: Any) -> str:
    text = str(raw_symbol or '').strip().upper()
    if ':' in text:
        text = text.split(':', 1)[1].strip()
    match = CSE_SUFFIX_RE.match(text)
    if match:
        return f'{match.group(1)}.{match.group(2)}'
    return text


def _to_float(value: Any) -> Optional[float]:
    if value is None or value == '':
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _pick_first_float(sources: Iterable[Dict[str, Any]], keys: Iterable[str]) -> Optional[float]:
    for src in sources:
        if not isinstance(src, dict):
            continue
        for key in keys:
            val = _to_float(src.get(key))
            if val is not None:
                return val
    return None


def parse_cse_company_info(symbol: str, raw: Any) -> Dict[str, Any]:
    root = raw if isinstance(raw, dict) else {}
    sym_info = root.get('reqSymbolInfo') if isinstance(root.get('reqSymbolInfo'), dict) else root
    beta_info = root.get('reqSymbolBetaInfo') if isinstance(root.get('reqSymbolBetaInfo'), dict) else {}
    sources = (sym_info, beta_info, root)

    return {
        'cse_symbol': symbol.strip().upper(),
        'std_symbol': standardize_symbol(symbol),
        'cse_name': sym_info.get('name') or root.get('name'),
        'sector': sym_info.get('sectorName') or sym_info.get('sector') or root.get('sectorName'),
        'cse_close': _pick_first_float(sources, ('closingPrice', 'lastTradedPrice', 'price')),
        'market_cap': _pick_first_float(sources, ('marketCap', 'mktCap')),
        'beta': _pick_first_float(sources, ('beta', 'triASIBetaValue', 'betaValue', 'betaValueSpsl')),
        'week_52_high': _pick_first_float(sources, ('p12HiPrice', 'w52HiPrice', 'yearHigh', 'hi52Week')),
        'week_52_low': _pick_first_float(sources, ('p12LowPrice', 'w52LowPrice', 'yearLow', 'low52Week')),
        'quantity_issued': _pick_first_float(sources, ('quantityIssued', 'issuedQuantity', 'sharesIssued')),
    }


def fetch_tradingview_srilanka(limit: int = 1000) -> pd.DataFrame:
    if Query is not None:
        _total, df = (
            Query()
            .set_markets('srilanka')
            .select(*TV_COLUMNS)
            .limit(limit)
            .get_scanner_data()
        )
        if df is None or df.empty:
            return pd.DataFrame(columns=['tv_ticker', 'std_symbol', *TV_COLUMNS])
        df = df.copy()
    else:
        resp = httpx.post(
            'https://scanner.tradingview.com/srilanka/scan',
            json={'columns': TV_COLUMNS, 'range': [0, limit]},
            headers={'User-Agent': DEFAULT_HEADERS['User-Agent']},
            timeout=20.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get('data') if isinstance(payload, dict) else []
        rows: List[Dict[str, Any]] = []
        for item in data or []:
            if not isinstance(item, dict):
                continue
            vals = item.get('d') or []
            row: Dict[str, Any] = {'ticker': item.get('s')}
            for idx, col in enumerate(TV_COLUMNS):
                row[col] = vals[idx] if idx < len(vals) else None
            rows.append(row)
        df = pd.DataFrame(rows)
        if df.empty:
            return pd.DataFrame(columns=['tv_ticker', 'std_symbol', *TV_COLUMNS])

    if 'ticker' in df.columns:
        mask = df['ticker'].astype(str).str.upper().str.startswith('CSELK:')
        if mask.any():
            df = df[mask].copy()
        df = df.rename(columns={'ticker': 'tv_ticker'})
    else:
        df['tv_ticker'] = df['name'].astype(str)

    df['std_symbol'] = df['tv_ticker'].map(standardize_symbol)
    ordered_cols = ['tv_ticker', 'std_symbol', *[c for c in TV_COLUMNS if c in df.columns]]
    df = df[ordered_cols].drop_duplicates(subset=['std_symbol'], keep='first').reset_index(drop=True)
    return df


def merge_cse_and_tradingview(
    cse_df: pd.DataFrame,
    tv_df: pd.DataFrame,
    join_how: str,
    fetched_at: str,
) -> pd.DataFrame:
    merged = pd.merge(
        cse_df,
        tv_df,
        on='std_symbol',
        how=join_how,
        suffixes=('_cse', '_tv'),
    )
    merged['fetched_at'] = fetched_at
    if 'std_symbol' in merged.columns:
        merged = merged.sort_values('std_symbol').reset_index(drop=True)
    return merged


def _df_to_db_rows(df: pd.DataFrame) -> List[Dict[str, Any]]:
    clean_df = df.where(pd.notnull(df), None)
    rows: List[Dict[str, Any]] = []
    for rec in clean_df.to_dict(orient='records'):
        std = str(rec.get('std_symbol') or '').strip().upper()
        cse = str(rec.get('cse_symbol') or std).strip().upper()
        if not std:
            continue
        rows.append(
            {
                'std_symbol': std,
                'cse_symbol': cse,
                'cse_name': rec.get('cse_name'),
                'sector': rec.get('sector'),
                'cse_close': _to_float(rec.get('cse_close')),
                'market_cap': _to_float(rec.get('market_cap')),
                'beta': _to_float(rec.get('beta')),
                'week_52_high': _to_float(rec.get('week_52_high')),
                'week_52_low': _to_float(rec.get('week_52_low')),
                'quantity_issued': _to_float(rec.get('quantity_issued')),
                'tv_ticker': rec.get('tv_ticker'),
                'tv_name': rec.get('name'),
                'tv_close': _to_float(rec.get('close')),
                'price_earnings_ttm': _to_float(rec.get('price_earnings_ttm')),
                'price_book_fq': _to_float(rec.get('price_book_fq')),
                'return_on_equity': _to_float(rec.get('return_on_equity')),
                'return_on_assets': _to_float(rec.get('return_on_assets')),
                'earnings_per_share_basic_ttm': _to_float(rec.get('earnings_per_share_basic_ttm')),
                'debt_to_equity': _to_float(rec.get('debt_to_equity')),
                'dividends_yield': _to_float(rec.get('dividends_yield')),
                'fetched_at': str(rec.get('fetched_at') or ''),
            }
        )
    return rows


def run_pipeline(
    symbols: Optional[List[str]],
    limit: Optional[int],
    join_how: str,
    output_dir: Path,
    save_db: bool = False,
) -> Dict[str, Path]:
    now_sl = datetime.now(SL_TZ)
    fetched_at = now_sl.isoformat()
    stamp = now_sl.strftime('%Y%m%d_%H%M%S')

    with CSEFundamentalClient() as client:
        target_symbols = [s.strip().upper() for s in symbols if s.strip()] if symbols else client.fetch_universe_symbols()
        if limit is not None and limit > 0:
            target_symbols = target_symbols[:limit]

        cse_rows: List[Dict[str, Any]] = []
        for sym in target_symbols:
            try:
                raw_info = client.fetch_company_info(sym)
                cse_rows.append(parse_cse_company_info(sym, raw_info))
            except Exception:
                continue

    cse_df = pd.DataFrame(cse_rows)
    if cse_df.empty:
        cse_df = pd.DataFrame(
            columns=[
                'cse_symbol', 'std_symbol', 'cse_name', 'sector', 'cse_close',
                'market_cap', 'beta', 'week_52_high', 'week_52_low', 'quantity_issued',
            ]
        )

    tv_df = fetch_tradingview_srilanka()
    unified_df = merge_cse_and_tradingview(cse_df, tv_df, join_how=join_how, fetched_at=fetched_at)

    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / f'unified_screener_{stamp}.csv'
    json_path = output_dir / f'unified_screener_{stamp}.json'

    unified_df.to_csv(csv_path, index=False)
    records = unified_df.where(pd.notnull(unified_df), None).to_dict(orient='records')
    json_path.write_text(json.dumps(records, indent=2), encoding='utf-8')
    if save_db and not unified_df.empty:
        try:
            get_db()
            upsert_merged_fundamentals(_df_to_db_rows(unified_df))
        finally:
            close_db()
    return {'csv': csv_path, 'json': json_path}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Merge CSE company metadata with TradingView Sri Lanka ratios.')
    parser.add_argument('--symbols', nargs='*', default=None, help='Optional CSE symbols (e.g. AEL.N0000 COMB.N0000).')
    parser.add_argument('--limit', type=int, default=None, help='Optional cap on number of CSE symbols to fetch.')
    parser.add_argument('--join', choices=('inner', 'left'), default='left', help='Join type between CSE and TradingView.')
    parser.add_argument('--output-dir', type=Path, default=Path('data/exports/fundamentals'), help='Output directory.')
    parser.add_argument('--save-db', action='store_true', help='Persist merged fundamentals to data/cse-analyst.db.')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    outputs = run_pipeline(
        symbols=args.symbols,
        limit=args.limit,
        join_how=args.join,
        output_dir=args.output_dir,
        save_db=args.save_db,
    )
    print(outputs['csv'])
    print(outputs['json'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
