"""Regression tests for real-time Sri Lanka time (Asia/Colombo, UTC+05:30) utilities."""
from __future__ import annotations

import re
import time
from datetime import datetime

from server.services.ops_jobs import get_ops_job, reset_ops_jobs_for_tests, start_ops_job
from server.utils.time_utils import (
    SL_TZ,
    normalize_ts_to_sl,
    now_sl,
    now_sl_hms,
    now_sl_iso,
    parse_ts_to_sl,
    today_sl_str,
)


def test_now_sl_matches_os_wall_clock_with_explicit_offset():
    os_local = datetime.now().astimezone()
    sl_dt = now_sl()
    sl_iso = now_sl_iso()
    assert sl_iso.endswith('+05:30')
    assert abs((sl_dt - os_local).total_seconds()) < 2.0
    assert re.match(r'^\d{2}:\d{2}:\d{2}$', now_sl_hms())
    assert today_sl_str() == sl_dt.strftime('%Y-%m-%d')


def test_normalize_ts_to_sl_prevents_0530_and_double_shift():
    # Legacy naive SQLite UTC -> explicit +05:30 (NOT left as 05:39!)
    assert normalize_ts_to_sl('2026-12-26 05:39:00') == '2026-12-26T11:09:00+05:30'
    assert normalize_ts_to_sl('2026-12-26T05:39:00Z') == '2026-12-26T11:09:00+05:30'
    assert normalize_ts_to_sl('2026-12-26T05:39:00+00:00') == '2026-12-26T11:09:00+05:30'

    # Already +05:30 -> MUST NOT double-shift to 16:39!
    assert normalize_ts_to_sl('2026-12-26T11:09:00+05:30') == '2026-12-26T11:09:00+05:30'

    # Date-only string -> preserved untouched (no fake 05:30 time appended!)
    assert normalize_ts_to_sl('2026-12-26') == '2026-12-26'
    assert parse_ts_to_sl('2026-12-26') is None

    # Empty / null / zero -> None (NEVER epoch 1970-01-01T05:30!)
    for bad in (None, '', '   ', 0, '0', False):
        assert normalize_ts_to_sl(bad) is None
        assert parse_ts_to_sl(bad) is None


def test_ops_jobs_timestamps_and_logs_use_sri_lanka_time():
    reset_ops_jobs_for_tests()
    try:
        before_hms = now_sl().strftime('%H:%M')
        started, _ = start_ops_job('test_sl_clock', 'SL Clock Check', lambda: {'message': 'ok'})
        assert started is True
        deadline = time.time() + 3.0
        snap = None
        while time.time() < deadline:
            snap = get_ops_job('test_sl_clock')
            if snap and not snap['running']:
                break
            time.sleep(0.02)
        assert snap is not None and snap['state'] == 'completed'
        assert str(snap['started_at']).endswith('+05:30')
        assert str(snap['finished_at']).endswith('+05:30')
        assert str(snap['updated_at']).endswith('+05:30')
        assert any(ln.startswith(f'[{before_hms}:') or ln.startswith(f'[{now_sl().strftime("%H:%M")}:') for ln in snap['logs'])
        # Confirm SL parsed diff from now is near 0s (not 5h 30m behind!)
        parsed_start = parse_ts_to_sl(snap['started_at'])
        assert parsed_start is not None
        assert parsed_start.tzinfo == SL_TZ
        assert abs((now_sl() - parsed_start).total_seconds()) < 10.0
    finally:
        reset_ops_jobs_for_tests()
