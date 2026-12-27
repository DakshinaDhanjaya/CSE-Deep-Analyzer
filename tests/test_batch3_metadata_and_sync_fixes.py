import sqlite3
from datetime import datetime, timezone

from server.db.companies import reconcile_company_fiscal_year_end_months
from server.services.cloud_sync import count_verified_reports_for_sync
from server.services.cse_client import SL_SPECIAL_HOLIDAYS, resolve_cse_trading_date


def test_resolve_cse_trading_date_skips_fixed_sl_holidays():
    # Christmas Day 2026-12-25 (Fri) -> 2026-12-24 (Thu)
    assert resolve_cse_trading_date({"tradeDate": "2026-12-25"}) == "2026-12-24"
    # Sinhala & Tamil New Year 2026-04-14 (Tue) -> skips 04-13 (Mon), Sun 04-12, Sat 04-11 -> 2026-04-10 (Fri)
    assert resolve_cse_trading_date({"tradeDate": "2026-04-14"}) == "2026-04-10"
    # Independence Day 2026-02-04 (Wed) -> 2026-02-03 (Tue)
    assert resolve_cse_trading_date({"tradeDate": "2026-02-04"}) == "2026-02-03"
    # May Day 2026-05-01 (Fri) -> 2026-04-30 (Thu)
    assert resolve_cse_trading_date({"tradeDate": "2026-05-01"}) == "2026-04-30"
    # New Year's Day 2026-01-01 (Thu) -> 2025-12-31 (Wed)
    assert resolve_cse_trading_date({"tradeDate": "2026-01-01"}) == "2025-12-31"
    # Fallback now_dt on Christmas Day 2026-12-25 14:00 SL (+05:30)
    dt_xmas = datetime(2026, 12, 25, 8, 30, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=dt_xmas) == "2026-12-24"


def test_resolve_cse_trading_date_skips_special_holiday():
    SL_SPECIAL_HOLIDAYS.add("2026-12-29")
    try:
        assert resolve_cse_trading_date({"tradeDate": "2026-12-29"}) == "2026-12-28"
    finally:
        SL_SPECIAL_HOLIDAYS.discard("2026-12-29")


def test_reconcile_company_fye_updates_wrong_coalesce_locked_values():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE companies (symbol TEXT PRIMARY KEY, fiscal_year_end_month INTEGER, sync_status TEXT, updated_at TEXT)"
    )
    conn.execute(
        "CREATE TABLE reports (symbol TEXT, fiscal_year INTEGER, period TEXT, period_end_date TEXT, status TEXT, extraction_status TEXT)"
    )
    conn.executemany(
        "INSERT INTO companies VALUES (?, ?, 'synced', '2026-01-01T00:00:00Z')",
        [
            ("SAMP.N0000", 2),   # wrong, should become 12
            ("PLC.N0000", 12),   # wrong, should become 3
            ("KEEP.N0000", 3),   # already right
            ("ART.N0000", 3),    # parser 04-01 artifact must not overwrite 3 -> 4
        ],
    )
    conn.executemany(
        "INSERT INTO reports VALUES (?, ?, 'Annual', ?, ?, ?)",
        [
            ("SAMP.N0000", 2025, "2025-12-31", "valid", "auto_verified"),
            ("SAMP.N0000", 2024, "2024-12-31", "valid", "auto_verified"),
            ("PLC.N0000", 2025, "2025-03-31", "valid", "auto_verified"),
            ("PLC.N0000", 2024, "2024-03-31", "valid", "auto_verified"),
            ("KEEP.N0000", 2025, "2025-03-31", "valid", "auto_verified"),
            ("KEEP.N0000", 2024, "2024-03-31", "valid", "auto_verified"),
            ("ART.N0000", 2025, "2025-04-01", "valid", "auto_verified"),
            ("ART.N0000", 2024, "2024-04-01", "valid", "auto_verified"),
        ],
    )
    conn.commit()

    updated = reconcile_company_fiscal_year_end_months(conn)
    assert updated == 2
    rows = {r["symbol"]: (r["fiscal_year_end_month"], r["sync_status"]) for r in conn.execute("SELECT symbol, fiscal_year_end_month, sync_status FROM companies").fetchall()}
    assert rows["SAMP.N0000"] == (12, "pending")
    assert rows["PLC.N0000"] == (3, "pending")
    assert rows["KEEP.N0000"] == (3, "synced")
    assert rows["ART.N0000"] == (3, "synced")


def test_cloud_sync_reports_count_excludes_needs_review():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE reports (id INTEGER PRIMARY KEY, status TEXT, extraction_status TEXT)"
    )
    conn.executemany(
        "INSERT INTO reports (status, extraction_status) VALUES (?, ?)",
        [
            ("valid", "auto_verified"),
            ("valid", "auto_verified"),
            ("valid", "auto_verified"),
            ("needs_review", "needs_review"),
            ("valid", "needs_review"),
        ],
    )
    conn.commit()
    assert count_verified_reports_for_sync(conn) == 3
