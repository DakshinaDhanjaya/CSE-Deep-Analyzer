from datetime import datetime, timezone
from typing import List
from ..models import WatchlistRecord
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def list_watchlist() -> List[WatchlistRecord]:
    db = get_db()
    rows = db.execute('SELECT symbol, added_at FROM watchlist ORDER BY added_at DESC').fetchall()
    return [WatchlistRecord(symbol=r['symbol'], added_at=r['added_at']) for r in rows]


def add_to_watchlist(symbol: str) -> WatchlistRecord:
    db = get_db()
    clean_symbol = canonicalize_symbol(symbol)
    added_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    with transaction(db):
        db.execute(
            'INSERT INTO watchlist (symbol, added_at) VALUES (?, ?) ON CONFLICT(symbol) DO NOTHING',
            (clean_symbol, added_at),
        )
    row = db.execute('SELECT symbol, added_at FROM watchlist WHERE symbol = ?', (clean_symbol,)).fetchone()
    return WatchlistRecord(symbol=row['symbol'], added_at=row['added_at'])


def remove_from_watchlist(symbol: str) -> None:
    db = get_db()
    with transaction(db):
        db.execute('DELETE FROM watchlist WHERE symbol = ?', (canonicalize_symbol(symbol),))
