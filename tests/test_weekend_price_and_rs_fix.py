from datetime import datetime, timezone

from server.db.connection import create_database, set_db_for_tests
from server.db.prices import get_prices_by_symbol, upsert_prices_bulk
from server.models import PriceBar
from server.services.cse_client import resolve_cse_trading_date
from server.services.trader_radar import _compute_shifted_window_return, _compute_window_return


def test_resolve_cse_trading_date_snaps_weekends_in_colombo():
    # Sunday 2026-12-27 12:00 UTC (17:30 SL) -> skips weekend + Christmas Day (2026-12-25) -> Thu 2026-12-24
    sun_utc = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=sun_utc) == '2026-12-24'

    # Saturday 2026-12-26 06:00 UTC (11:30 SL) -> skips Sat + Christmas Day (2026-12-25) -> Thu 2026-12-24
    sat_utc = datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=sat_utc) == '2026-12-24'

    # Monday 2026-12-28 02:00 UTC (07:30 SL, before 09:30 open) -> skips Sun/Sat + Christmas Day -> Thu 2026-12-24
    mon_early = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=mon_early) == '2026-12-24'

    # Monday 2026-12-28 05:00 UTC (10:30 SL, after 09:30 open) -> Monday 2026-12-28
    mon_open = datetime(2026, 12, 28, 5, 0, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=mon_open) == '2026-12-28'

    # Explicit API payload date wins (and still snaps past weekends & fixed/special SL holidays)
    assert resolve_cse_trading_date({'tradeDate': '2026-12-22'}) == '2026-12-22'
    assert resolve_cse_trading_date({'tradeDate': '2026-12-23'}) == '2026-12-22'
    assert resolve_cse_trading_date({'lastTradedTime': '2026-12-26T04:00:00Z'}) == '2026-12-24'


def test_upsert_prices_bulk_rejects_weekend_dates():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        written = upsert_prices_bulk([
            PriceBar(symbol='HNB.N0000', date='2026-12-25', close=394.75),  # Friday (keep)
            PriceBar(symbol='HNB.N0000', date='2026-12-26', close=394.75),  # Saturday (reject)
            PriceBar(symbol='HNB.N0000', date='2026-12-27', close=394.75),  # Sunday (reject)
        ])
        assert written == 1
        rows = get_prices_by_symbol('HNB.N0000')
        assert [r.date for r in rows] == ['2026-12-25']
    finally:
        set_db_for_tests(None)
        conn.close()


def test_trader_radar_aspi_nearest_prior_date_fallback():
    # Stock bar starts on 2026-10-04 (missing from ASPI), ASPI has 2026-10-02 (2 days prior)
    stock_bars = [{'date': '2026-10-04', 'close': 100.0}] + [
        {'date': f'2026-11-{d:02d}', 'close': 110.0} for d in range(1, 31)
    ] + [{'date': '2026-12-25', 'close': 120.0}]
    # Pad to >= 64 bars
    while len(stock_bars) < 64:
        stock_bars.insert(1, {'date': '2026-10-05', 'close': 101.0})
    aspi_by_date = {
        '2026-10-02': 10_000.0,
        '2026-12-24': 11_000.0,
    }
    rs_63 = _compute_window_return(stock_bars, aspi_by_date, [], 63)
    assert rs_63 is not None
    # Stock +20.0%, ASPI +10.0% -> +10.0% excess return
    assert abs(rs_63 - 10.0) < 0.01

    rs_shifted = _compute_shifted_window_return(stock_bars, aspi_by_date, lookback=63, skip_recent=0)
    assert rs_shifted is not None
    assert abs(rs_shifted - 10.0) < 0.01
