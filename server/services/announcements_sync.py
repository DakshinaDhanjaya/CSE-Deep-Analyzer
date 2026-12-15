import hashlib
import json
from datetime import datetime, timezone
from typing import List
from ..db.announcements import list_announcements_by_symbol, upsert_announcements_bulk
from ..models import AnnouncementCategory, AnnouncementRecord
from .cse_client import get_financial_announcements_raw
from .symbols import canonicalize_symbol


def heuristic_category(title: str) -> AnnouncementCategory:
    lower = title.lower()
    if (
        'going concern' in lower
        or 'qualified opinion' in lower
        or 'emphasis of matter' in lower
    ):
        return 'going_concern'
    if 'profit warning' in lower or 'loss warning' in lower:
        return 'profit_warning'
    if 'rights issue' in lower:
        return 'rights_issue'
    if 'dividend' in lower:
        return 'dividend'
    if 'merger' in lower or 'acquisition' in lower or 'amalgamation' in lower:
        return 'mergers_acquisition'
    return 'neutral'


async def sync_and_classify_announcements(symbol: str) -> List[AnnouncementRecord]:
    clean_symbol = canonicalize_symbol(symbol)
    try:
        raw = await get_financial_announcements_raw(clean_symbol)
    except Exception:
        return list_announcements_by_symbol(clean_symbol)

    items = (
        raw.get('reqFinancialFilings')
        if isinstance(raw, dict) and isinstance(raw.get('reqFinancialFilings'), list)
        else raw
        if isinstance(raw, list)
        else []
    )
    if not items:
        return list_announcements_by_symbol(clean_symbol)

    existing = list_announcements_by_symbol(clean_symbol)
    existing_map = {a.id: a for a in existing}

    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    records: List[AnnouncementRecord] = []
    for a in items[:15]:
        title = str(a.get('heading') or a.get('title') or a.get('subject') or 'Filing').strip()
        published_at = str(a.get('broadcastDate') or a.get('date') or today)
        item_id = hashlib.sha1(f'{clean_symbol}:{published_at}:{title}'.encode('utf-8')).hexdigest()
        category = existing_map[item_id].category if item_id in existing_map else heuristic_category(title)
        records.append(
            AnnouncementRecord(
                id=item_id,
                symbol=clean_symbol,
                published_at=published_at,
                title=title,
                category=category,
                raw_json=json.dumps(a),
            )
        )

    upsert_announcements_bulk(records)
    return list_announcements_by_symbol(clean_symbol)
