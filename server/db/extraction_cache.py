import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from .connection import get_db, transaction


def get_cached_value(cache_key: str) -> Optional[Dict[str, Any]]:
    db = get_db()
    row = db.execute(
        'SELECT value_json, created_at FROM extraction_cache WHERE cache_key = ?',
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    return {'value': json.loads(row['value_json']), 'created_at': row['created_at']}


def set_cached_value(cache_key: str, value: Any) -> None:
    db = get_db()
    now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    with transaction(db):
        db.execute(
            """INSERT INTO extraction_cache (cache_key, value_json, created_at)
               VALUES (?, ?, ?)
               ON CONFLICT(cache_key) DO UPDATE SET
                 value_json = excluded.value_json,
                 created_at = excluded.created_at""",
            (cache_key, json.dumps(value), now),
        )


def delete_cache_by_prefix(prefix: str) -> None:
    db = get_db()
    with transaction(db):
        db.execute('DELETE FROM extraction_cache WHERE cache_key LIKE ?', (f'{prefix}%',))
