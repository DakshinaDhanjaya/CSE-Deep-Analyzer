import logging
import math
from datetime import date as _date
from typing import List, Optional
from ..models import PriceBar
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction

logger = logging.getLogger(__name__)


def _is_weekend_date(date_str: str) -> bool:
    """Return True if YYYY-MM-DD falls on Saturday (5) or Sunday (6)."""
    try:
        return _date.fromisoformat(str(date_str)[:10]).weekday() >= 5
    except ValueError:
        return False


def _row_to_bar(row) -> PriceBar:
    return PriceBar(
        symbol=row['symbol'],
        date=row['date'],
        open=row['open'],
        high=row['high'],
        low=row['low'],
        close=row['close'],
        volume=row['volume'],
        turnover=row['turnover'],
    )


def get_prices_by_symbol(symbol: str, limit: Optional[int] = None) -> List[PriceBar]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    if limit is not None and limit > 0:
        rows = db.execute(
            'SELECT symbol, date, open, high, low, close, volume, turnover FROM prices WHERE symbol = ? ORDER BY date DESC LIMIT ?',
            (canon, limit),
        ).fetchall()
        return [_row_to_bar(r) for r in reversed(rows)]
    rows = db.execute(
        'SELECT symbol, date, open, high, low, close, volume, turnover FROM prices WHERE symbol = ? ORDER BY date ASC',
        (canon,),
    ).fetchall()
    return [_row_to_bar(r) for r in rows]


def get_latest_price(symbol: str) -> Optional[PriceBar]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    row = db.execute(
        'SELECT symbol, date, open, high, low, close, volume, turnover FROM prices WHERE symbol = ? ORDER BY date DESC LIMIT 1',
        (canon,),
    ).fetchone()
    return _row_to_bar(row) if row else None


def upsert_prices_bulk(bars: List[PriceBar]) -> int:
    if not bars:
        return 0
    db = get_db()
    count = 0
    skipped_weekend = 0
    with transaction(db):
        for bar in bars:
            if not bar.symbol or not bar.date or not math.isfinite(bar.close):
                continue
            if _is_weekend_date(bar.date):
                skipped_weekend += 1
                continue
            db.execute(
                """INSERT INTO prices (symbol, date, open, high, low, close, volume, turnover)
                   VALUES (:symbol, :date, :open, :high, :low, :close, :volume, :turnover)
                   ON CONFLICT(symbol, date) DO UPDATE SET
                     open = COALESCE(excluded.open, prices.open),
                     high = COALESCE(excluded.high, prices.high),
                     low = COALESCE(excluded.low, prices.low),
                     close = excluded.close,
                     volume = COALESCE(excluded.volume, prices.volume),
                     turnover = COALESCE(excluded.turnover, prices.turnover)""",
                {
                    'symbol': canonicalize_symbol(bar.symbol),
                    'date': bar.date,
                    'open': bar.open,
                    'high': bar.high,
                    'low': bar.low,
                    'close': bar.close,
                    'volume': bar.volume,
                    'turnover': bar.turnover,
                },
            )
            count += 1
    if skipped_weekend > 0:
        logger.warning('Rejected %d weekend (Sat/Sun) price bar(s) at DB write boundary', skipped_weekend)
    return count


def get_price_symbols() -> List[str]:
    db = get_db()
    rows = db.execute('SELECT DISTINCT symbol FROM prices ORDER BY symbol ASC').fetchall()
    return [r['symbol'] for r in rows]
