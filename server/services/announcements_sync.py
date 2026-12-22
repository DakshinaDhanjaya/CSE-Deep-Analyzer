import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..db.announcements import list_announcements_by_symbol, upsert_announcements_bulk
from ..db.companies import list_companies
from ..models import AnnouncementCategory, AnnouncementRecord
from .cse_client import get_financial_announcements_raw
from .symbols import canonicalize_symbol, is_equity_symbol

logger = logging.getLogger(__name__)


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


async def sync_and_classify_announcements(
    symbol: str,
    limit_per_symbol: int = 15,
    *,
    raise_on_error: bool = False,
) -> List[AnnouncementRecord]:
    clean_symbol = canonicalize_symbol(symbol)
    try:
        raw = await get_financial_announcements_raw(clean_symbol)
    except Exception as exc:
        logger.warning('Announcement fetch failed for %s: %s', clean_symbol, exc)
        if raise_on_error:
            raise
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
    for a in items[: max(1, int(limit_per_symbol))]:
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

    # Only upsert truly new or changed records so unchanged rows stay 'synced'
    to_write = [
        rec for rec in records
        if rec.id not in existing_map or existing_map[rec.id].category != rec.category
    ]
    if to_write:
        upsert_announcements_bulk(to_write)
    return list_announcements_by_symbol(clean_symbol)


async def sync_all_announcements(
    limit_per_symbol: int = 15,
    symbols: Optional[List[str]] = None,
    concurrency: int = 4,
    delay_s: float = 0.08,
) -> Dict[str, Any]:
    if symbols:
        target_symbols = sorted({canonicalize_symbol(s) for s in symbols if str(s).strip()})
    else:
        target_symbols = sorted({c.symbol for c in list_companies() if is_equity_symbol(c.symbol)})

    sem = asyncio.Semaphore(max(1, min(8, int(concurrency))))
    checked = 0
    failed = 0
    new_or_updated = 0
    errors: List[str] = []

    async def _worker(sym: str) -> None:
        nonlocal checked, failed, new_or_updated
        async with sem:
            before_ids = {a.id: a.category for a in list_announcements_by_symbol(sym)}
            try:
                after = await sync_and_classify_announcements(
                    sym,
                    limit_per_symbol=limit_per_symbol,
                    raise_on_error=True,
                )
                changed = sum(
                    1 for a in after
                    if a.id not in before_ids or before_ids[a.id] != a.category
                )
                new_or_updated += changed
            except Exception as exc:
                failed += 1
                if len(errors) < 5:
                    errors.append(f'{sym}: {str(exc)[:140]}')
            finally:
                checked += 1
                if delay_s > 0:
                    await asyncio.sleep(delay_s)

    await asyncio.gather(*(_worker(sym) for sym in target_symbols))
    return {
        'symbols_checked': checked,
        'symbols_failed': failed,
        'new_or_updated': new_or_updated,
        'errors': errors,
    }
