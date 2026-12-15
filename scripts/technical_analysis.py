import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from server.db.connection import close_db, get_db
from server.db.pipelines import upsert_technical_signals

try:
    import pandas_ta as ta
except ImportError:
    ta = None

REQUIRED_COLUMNS: Tuple[str, ...] = ('date', 'open', 'high', 'low', 'close', 'volume')
EMA_LENGTHS: Tuple[int, ...] = (9, 21, 50, 200)


def validate_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f'Missing required OHLCV columns: {missing}')

    out = df.copy()
    out['date'] = pd.to_datetime(out['date'])
    for col in ('open', 'high', 'low', 'close', 'volume'):
        out[col] = pd.to_numeric(out[col], errors='coerce')
    out = out.dropna(subset=['close']).sort_values('date', ascending=True).reset_index(drop=True)
    out['open'] = out['open'].fillna(out['close'])
    out['high'] = out['high'].fillna(out['close'])
    out['low'] = out['low'].fillna(out['close'])
    return out


def _ema(series: pd.Series, length: int) -> pd.Series:
    if ta is not None:
        return ta.ema(series, length=length)
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def _rsi(series: pd.Series, length: int = 14) -> pd.Series:
    if ta is not None:
        return ta.rsi(series, length=length)
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    zero_loss = (avg_loss == 0.0) & avg_gain.notna()
    rsi = rsi.mask(zero_loss & (avg_gain > 0.0), 100.0)
    rsi = rsi.mask(zero_loss & (avg_gain == 0.0), 50.0)
    return rsi


def _macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
    if ta is not None:
        macd_df = ta.macd(series, fast=fast, slow=slow, signal=signal)
        if macd_df is not None and not macd_df.empty:
            return macd_df.iloc[:, 0], macd_df.iloc[:, 1], macd_df.iloc[:, 2]
    ema_fast = series.ewm(span=fast, adjust=False, min_periods=fast).mean()
    ema_slow = series.ewm(span=slow, adjust=False, min_periods=slow).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    hist = macd_line - signal_line
    return macd_line, hist, signal_line


def _bbands(series: pd.Series, length: int = 20, std: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]:
    if ta is not None:
        bb_df = ta.bbands(series, length=length, std=std)
        if bb_df is not None and not bb_df.empty:
            bw = bb_df.iloc[:, 3] if bb_df.shape[1] > 3 else pd.Series(np.nan, index=series.index)
            pct = bb_df.iloc[:, 4] if bb_df.shape[1] > 4 else pd.Series(np.nan, index=series.index)
            return bb_df.iloc[:, 0], bb_df.iloc[:, 1], bb_df.iloc[:, 2], bw, pct
    mid = series.rolling(window=length, min_periods=length).mean()
    sd = series.rolling(window=length, min_periods=length).std(ddof=0)
    upper = mid + (std * sd)
    lower = mid - (std * sd)
    bandwidth = ((upper - lower) / mid.replace(0.0, np.nan)) * 100.0
    percent_b = (series - lower) / (upper - lower).replace(0.0, np.nan)
    return lower, mid, upper, bandwidth, percent_b


def _atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    if ta is not None:
        return ta.atr(high, low, close, length=length)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1, skipna=False)
    return tr.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()


def _obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    clean_vol = volume.where(volume > 0, 0.0).fillna(0.0)
    if ta is not None:
        return ta.obv(close, clean_vol)
    direction = np.sign(close.diff().fillna(0.0))
    return (direction * clean_vol).cumsum()


def compute_indicators(
    df: pd.DataFrame,
    ema_lengths: Iterable[int] = EMA_LENGTHS,
    rsi_length: int = 14,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal: int = 9,
    bb_length: int = 20,
    bb_std: float = 2.0,
    atr_length: int = 14,
) -> pd.DataFrame:
    out = validate_ohlcv_df(df)

    for length in ema_lengths:
        out[f'ema_{length}'] = _ema(out['close'], length=length)

    out[f'rsi_{rsi_length}'] = _rsi(out['close'], length=rsi_length)

    macd_line, macd_hist, macd_sig = _macd(out['close'], fast=macd_fast, slow=macd_slow, signal=macd_signal)
    out['macd'] = macd_line
    out['macd_hist'] = macd_hist
    out['macd_signal'] = macd_sig

    bb_lower, bb_mid, bb_upper, bb_bw, bb_pct = _bbands(out['close'], length=bb_length, std=bb_std)
    out['bb_lower'] = bb_lower
    out['bb_mid'] = bb_mid
    out['bb_upper'] = bb_upper
    out['bb_bandwidth'] = bb_bw
    out['bb_percent'] = bb_pct

    out[f'atr_{atr_length}'] = _atr(out['high'], out['low'], out['close'], length=atr_length)
    out['obv'] = _obv(out['close'], out['volume'])
    return out


def generate_signals(
    df: pd.DataFrame,
    rsi_col: str = 'rsi_14',
    ema_fast_col: str = 'ema_50',
    ema_slow_col: str = 'ema_200',
    volume_window: int = 20,
    volume_spike_mult: float = 2.0,
) -> pd.DataFrame:
    out = df.copy()

    ema_fast = pd.to_numeric(out[ema_fast_col], errors='coerce')
    ema_slow = pd.to_numeric(out[ema_slow_col], errors='coerce')
    golden_cross = (ema_fast > ema_slow).fillna(False)
    prev_golden = golden_cross.shift(1, fill_value=False)

    out['signal_golden_cross'] = golden_cross
    out['signal_golden_cross_entry'] = golden_cross & (~prev_golden)

    rsi_vals = pd.to_numeric(out[rsi_col], errors='coerce')
    out['signal_rsi_overbought'] = (rsi_vals > 70.0).fillna(False)
    out['signal_rsi_oversold'] = (rsi_vals < 30.0).fillna(False)

    vol_clean = out['volume'].where(out['volume'] > 0)
    vol_sma = vol_clean.rolling(window=volume_window, min_periods=volume_window).mean()
    out['volume_sma_20'] = vol_sma
    out['signal_volume_spike'] = ((vol_clean > (volume_spike_mult * vol_sma)) & (vol_sma > 0)).fillna(False)

    return out


def analyze_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if 'identifier' in df.columns and df['identifier'].nunique() > 1:
        frames = [generate_signals(compute_indicators(group)) for _key, group in df.groupby('identifier', sort=False)]
        return pd.concat(frames, ignore_index=True)
    enriched = compute_indicators(df)
    return generate_signals(enriched)


def _to_opt_float(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    return float(val)


def save_signals_to_db(df: pd.DataFrame, default_symbol: Optional[str] = None) -> int:
    computed_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    rows: List[Dict[str, Any]] = []
    for rec in df.to_dict(orient='records'):
        sym = str(rec.get('symbol') or rec.get('identifier') or default_symbol or '').strip().upper()
        dt_val = rec.get('date')
        close_val = _to_opt_float(rec.get('close'))
        if not sym or dt_val is None or close_val is None:
            continue
        trade_date = dt_val.strftime('%Y-%m-%d') if hasattr(dt_val, 'strftime') else str(dt_val)[:10]
        rows.append(
            {
                'symbol': sym,
                'trade_date': trade_date,
                'close': close_val,
                'ema_9': _to_opt_float(rec.get('ema_9')),
                'ema_21': _to_opt_float(rec.get('ema_21')),
                'ema_50': _to_opt_float(rec.get('ema_50')),
                'ema_200': _to_opt_float(rec.get('ema_200')),
                'rsi_14': _to_opt_float(rec.get('rsi_14')),
                'macd': _to_opt_float(rec.get('macd')),
                'macd_hist': _to_opt_float(rec.get('macd_hist')),
                'macd_signal': _to_opt_float(rec.get('macd_signal')),
                'bb_lower': _to_opt_float(rec.get('bb_lower')),
                'bb_mid': _to_opt_float(rec.get('bb_mid')),
                'bb_upper': _to_opt_float(rec.get('bb_upper')),
                'atr_14': _to_opt_float(rec.get('atr_14')),
                'obv': _to_opt_float(rec.get('obv')),
                'signal_golden_cross': 1 if rec.get('signal_golden_cross') else 0,
                'signal_golden_cross_entry': 1 if rec.get('signal_golden_cross_entry') else 0,
                'signal_rsi_overbought': 1 if rec.get('signal_rsi_overbought') else 0,
                'signal_rsi_oversold': 1 if rec.get('signal_rsi_oversold') else 0,
                'signal_volume_spike': 1 if rec.get('signal_volume_spike') else 0,
                'computed_at': computed_at,
            }
        )
    if not rows:
        return 0
    get_db()
    return upsert_technical_signals(rows)


def compute_signals_from_db(symbols: Optional[List[str]] = None) -> int:
    get_db()
    db = get_db()
    if symbols:
        clean_syms = [s.strip().upper() for s in symbols if s.strip()]
        placeholders = ','.join('?' for _ in clean_syms)
        rows = db.execute(
            f"""
            SELECT symbol, date, open, high, low, close, volume
            FROM prices
            WHERE symbol IN ({placeholders})
            ORDER BY symbol ASC, date ASC
            """,
            clean_syms,
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT p.symbol, p.date, p.open, p.high, p.low, p.close, p.volume
            FROM prices p
            INNER JOIN companies c ON c.symbol = p.symbol
            WHERE p.symbol NOT LIKE '%.R%' AND p.symbol NOT LIKE '%.W%'
            ORDER BY p.symbol ASC, p.date ASC
            """
        ).fetchall()

    if not rows:
        return 0

    df = pd.DataFrame([dict(r) for r in rows])
    df = df.rename(columns={'symbol': 'identifier'})
    result_df = analyze_ohlcv(df)
    return save_signals_to_db(result_df)


def refresh_stale_technical_signals(symbols: Optional[List[str]] = None) -> int:
    db = get_db()
    if symbols:
        clean_syms = [s.strip().upper() for s in symbols if s and s.strip()]
        if not clean_syms:
            return 0
        placeholders = ','.join('?' for _ in clean_syms)
        rows = db.execute(
            f"""
            SELECT p.symbol
            FROM (SELECT symbol, MAX(date) AS max_p FROM prices WHERE symbol IN ({placeholders}) GROUP BY symbol) p
            LEFT JOIN (SELECT symbol, MAX(trade_date) AS max_t FROM technical_signals WHERE symbol IN ({placeholders}) GROUP BY symbol) t
              ON t.symbol = p.symbol
            WHERE t.max_t IS NULL OR p.max_p > t.max_t
            """,
            clean_syms + clean_syms,
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT p.symbol
            FROM (
                SELECT pr.symbol, MAX(pr.date) AS max_p
                FROM prices pr
                INNER JOIN companies c ON c.symbol = pr.symbol
                WHERE pr.symbol NOT LIKE '%.R%' AND pr.symbol NOT LIKE '%.W%'
                GROUP BY pr.symbol
            ) p
            LEFT JOIN (
                SELECT symbol, MAX(trade_date) AS max_t
                FROM technical_signals
                GROUP BY symbol
            ) t ON t.symbol = p.symbol
            WHERE t.max_t IS NULL OR p.max_p > t.max_t
            """
        ).fetchall()

    stale_syms = [str(r['symbol']) for r in rows if r['symbol']]
    if not stale_syms:
        return 0
    return compute_signals_from_db(symbols=stale_syms)


def main() -> int:
    parser = argparse.ArgumentParser(description='Compute technical indicators and signals on OHLCV CSV/Parquet or SQLite prices.')
    parser.add_argument('input_path', type=Path, nargs='?', default=None, help='Input CSV or Parquet file with OHLCV columns.')
    parser.add_argument('--from-db', action='store_true', help='Read OHLCV bars from prices table in data/cse-analyst.db.')
    parser.add_argument('--output', type=Path, default=None, help='Optional output CSV or Parquet path.')
    parser.add_argument('--symbol', type=str, default=None, help='Default symbol when saving to SQLite.')
    parser.add_argument('--save-db', action='store_true', help='Persist computed signals to data/cse-analyst.db.')
    args = parser.parse_args()

    if args.from_db:
        try:
            syms = [args.symbol] if args.symbol else None
            saved = compute_signals_from_db(symbols=syms)
            print(f'Saved {saved} signal rows from database prices.')
        finally:
            close_db()
        return 0

    if args.input_path is None:
        parser.error('Provide input_path or --from-db')

    if args.input_path.suffix.lower() == '.parquet':
        raw_df = pd.read_parquet(args.input_path)
    else:
        raw_df = pd.read_csv(args.input_path)

    result_df = analyze_ohlcv(raw_df)
    if args.save_db:
        saved = save_signals_to_db(result_df, default_symbol=args.symbol)
        print(f'Saved {saved} signal rows to database.')
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.suffix.lower() == '.parquet':
            result_df.to_parquet(args.output, index=False)
        else:
            result_df.to_csv(args.output, index=False)
        print(args.output)
    else:
        print(result_df.tail(5).to_string(index=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
