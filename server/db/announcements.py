from typing import List
from ..models import AnnouncementRecord
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def list_announcements_by_symbol(symbol: str) -> List[AnnouncementRecord]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    rows = db.execute(
        'SELECT id, symbol, published_at, title, category, raw_json FROM announcements WHERE symbol = ? ORDER BY published_at DESC LIMIT 30',
        (canon,),
    ).fetchall()
    return [AnnouncementRecord(**dict(r)) for r in rows]


def upsert_announcements_bulk(items: List[AnnouncementRecord]) -> int:
    if not items:
        return 0
    db = get_db()
    with transaction(db):
        for item in items:
            db.execute(
                """INSERT INTO announcements (id, symbol, published_at, title, category, raw_json)
                   VALUES (:id, :symbol, :published_at, :title, :category, :raw_json)
                   ON CONFLICT(id) DO UPDATE SET
                     category = excluded.category,
                     raw_json = excluded.raw_json""",
                {
                    'id': item.id,
                    'symbol': canonicalize_symbol(item.symbol),
                    'published_at': item.published_at,
                    'title': item.title,
                    'category': item.category,
                    'raw_json': item.raw_json,
                },
            )
    return len(items)
