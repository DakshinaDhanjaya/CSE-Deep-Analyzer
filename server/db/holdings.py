import uuid
from typing import List, Optional
from ..models import HoldingRecord
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def list_holdings() -> List[HoldingRecord]:
    db = get_db()
    rows = db.execute(
        'SELECT id, symbol, quantity, buy_price, buy_date, last_seen_rating FROM holdings ORDER BY buy_date DESC'
    ).fetchall()
    return [HoldingRecord(**dict(r)) for r in rows]


def create_holding(
    symbol: str,
    quantity: float,
    buy_price: float,
    buy_date: str,
    last_seen_rating: Optional[str] = None,
) -> HoldingRecord:
    db = get_db()
    holding_id = str(uuid.uuid4())
    clean_symbol = canonicalize_symbol(symbol)
    with transaction(db):
        db.execute(
            """INSERT INTO holdings (id, symbol, quantity, buy_price, buy_date, last_seen_rating)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (holding_id, clean_symbol, quantity, buy_price, buy_date, last_seen_rating),
        )
    row = db.execute(
        'SELECT id, symbol, quantity, buy_price, buy_date, last_seen_rating FROM holdings WHERE id = ?',
        (holding_id,),
    ).fetchone()
    return HoldingRecord(**dict(row))


def update_holding_last_seen_rating(holding_id: str, rating: Optional[str]) -> None:
    db = get_db()
    with transaction(db):
        db.execute('UPDATE holdings SET last_seen_rating = ? WHERE id = ?', (rating, holding_id))


def delete_holding(holding_id: str) -> None:
    db = get_db()
    with transaction(db):
        db.execute('DELETE FROM holdings WHERE id = ?', (holding_id,))
