"""Single source of truth for real-time Sri Lanka time (Asia/Colombo, UTC+05:30).

Sri Lanka does not observe Daylight Saving Time, so a fixed ``+05:30`` offset
never depends on OS ``tzdata`` availability on Windows while matching the exact
Sri Lanka wall clock at all times.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

SL_TZ = timezone(timedelta(hours=5, minutes=30), name='Asia/Colombo')
_DATE_ONLY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_NAIVE_DT_RE = re.compile(r'^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$')
_HAS_TZ_RE = re.compile(r'(?:[zZ]|[+-]\d{2}:?\d{2})$')


def now_sl() -> datetime:
    """Return current timezone-aware Sri Lanka wall-clock datetime (+05:30)."""
    return datetime.now(SL_TZ)


def now_sl_iso(timespec: str = 'seconds') -> str:
    """Return current Sri Lanka ISO-8601 timestamp with explicit ``+05:30`` offset."""
    return now_sl().isoformat(timespec=timespec)


def now_sl_hms() -> str:
    """Return current Sri Lanka clock formatted as ``HH:MM:SS`` for log prefixes."""
    return now_sl().strftime('%H:%M:%S')


def today_sl_str() -> str:
    """Return current Sri Lanka local date as ``YYYY-MM-DD``."""
    return now_sl().strftime('%Y-%m-%d')


def parse_ts_to_sl(raw: Any) -> Optional[datetime]:
    """Parse an ISO/SQLite timestamp into a timezone-aware ``+05:30`` datetime.

    Returns ``None`` for empty/null/zero/date-only inputs so callers never render
    epoch ``1970-01-01T05:30:00+05:30`` or append a fake ``05:30`` time.
    """
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=timezone.utc).astimezone(SL_TZ)
        return raw.astimezone(SL_TZ)
    if isinstance(raw, (int, float)):
        if raw <= 0:
            return None
        try:
            # Heuristic: epoch milliseconds vs seconds
            sec = raw / 1000.0 if raw > 1e11 else float(raw)
            return datetime.fromtimestamp(sec, tz=SL_TZ)
        except Exception:
            return None

    s = str(raw).strip()
    if not s or s == '0' or _DATE_ONLY_RE.match(s):
        return None

    if _NAIVE_DT_RE.match(s):
        iso = s.replace(' ', 'T') + '+00:00'
    else:
        iso = s.replace(' ', 'T')
        if iso.endswith(('Z', 'z')):
            iso = iso[:-1] + '+00:00'
        elif not _HAS_TZ_RE.search(iso):
            iso = iso + '+00:00'

    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(SL_TZ)
    except Exception:
        return None


def normalize_ts_to_sl(raw: Any) -> Optional[str]:
    """Normalize any timestamp to an explicit ``+05:30`` ISO string.

    - Preserves date-only ``YYYY-MM-DD`` untouched (no fake ``05:30`` time).
    - Preserves timestamps already in ``+05:30`` without double-shifting.
    - Converts UTC (``Z``, ``+00:00``) and legacy naive SQLite UTC strings to ``+05:30``.
    - Returns ``None`` for ``None``, ``""``, ``0``, ``"0"``, or unparseable values.
    """
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        dt = parse_ts_to_sl(raw)
        return dt.isoformat(timespec='seconds') if dt else None

    s = str(raw).strip()
    if not s or s == '0':
        return None
    if _DATE_ONLY_RE.match(s):
        return s

    dt = parse_ts_to_sl(s)
    if dt is None:
        return None
    return dt.isoformat(timespec='seconds')
