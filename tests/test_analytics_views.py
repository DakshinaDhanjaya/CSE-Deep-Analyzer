import csv
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List
from analytics.export_csv import VIEW_NAMES, export_views_to_csv
from server.db.connection import create_database


def _read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open('r', newline='', encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def _seed_sample_db(db_path: Path) -> None:
    conn = create_database(db_path)
    try:
        conn.execute(
            """INSERT INTO companies (symbol, name, sector, is_sp_sl20)
               VALUES ('TEST.N0000', 'Test Corp PLC', '45103010 - Application Software', 1),
                      ('SHORT.N0000', 'Short Corp PLC', '- Property & Casualty Insurance', 0),
                      ('FUND.U0000', 'Closed End Fund', 'Listed Equity', 0),
                      ('NTB.R0000', 'NTB Rights', 'Banks', 0),
                      ('TEST.W0000', 'Test Warrant', 'Banks', 0)"""
        )

        start = date(2026, 1, 1)
        prices_rows = []
        for i in range(80):
            d = (start + timedelta(days=i)).isoformat()
            close = 100.0 + float(i) if i < 30 else 130.0 - float(i - 30)
            prices_rows.append(('TEST.N0000', d, close, close, close, close, 1000.0, 100000.0))
        prices_rows.append(('TEST.N0000', '2026-03-27', 99.0, 99.0, 99.0, 99.0, 1000.0, 99000.0))
        for i in range(1, 81):
            td = (start + timedelta(days=i)).isoformat()
            prices_rows.append(('ASPI', td, 20000.0 + float(i * 10), 20000.0, 20000.0, 20000.0 + float(i * 10), 0.0, 0.0))
        for i in range(10):
            d = (start + timedelta(days=i)).isoformat()
            prices_rows.append(('SHORT.N0000', d, 50.0, 50.0, 50.0, 50.0, 100.0, 5000.0))
            prices_rows.append(('NTB.R0000', d, 10.0, 10.0, 10.0, 10.0, 100.0, 1000.0))
            prices_rows.append(('TEST.W0000', d, 5.0, 5.0, 5.0, 5.0, 100.0, 500.0))

        conn.executemany(
            'INSERT INTO prices (symbol, date, open, high, low, close, volume, turnover) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            prices_rows,
        )

        pillars = {
            'valuation': {'score': 75.5},
            'quality': {'score': 68.0},
            'growth': {'score': 55.2},
            'momentum': {'score': 61.4},
            'liquidity': {'score': 82.0},
        }
        conn.execute(
            """INSERT INTO scores (symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, report_period_used, computed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                'TEST.N0000',
                66.8,
                'Buy',
                'High',
                json.dumps(pillars),
                '[]',
                json.dumps(['Unit Unconfirmed', 'Low Volume']),
                'FY2026 Q2',
                '2026-12-06T00:00:00Z',
            ),
        )

        conn.execute(
            """INSERT INTO reports (id, symbol, fiscal_year, period, level, extraction_status, period_end_date, created_at)
               VALUES ('r1', 'TEST.N0000', 2026, 'Annual', 'Group', 'auto_verified', '2026-03-31', '2026-12-06T00:00:00Z'),
                      ('r2', 'TEST.N0000', 2027, 'Q2', 'Group', 'needs_review', '2026-09-30', '2026-12-06T00:00:00Z')"""
        )
        conn.commit()
    finally:
        conn.close()


def test_analytics_views_and_readonly_csv_export(tmp_path: Path) -> None:
    db_path = tmp_path / 'sample.db'
    out_dir = tmp_path / 'export'
    _seed_sample_db(db_path)

    counts = export_views_to_csv(
        db_path=db_path,
        views_path=Path('analytics/views.sql'),
        output_dir=out_dir,
    )
    assert set(counts.keys()) == set(VIEW_NAMES)
    for vn in VIEW_NAMES:
        assert (out_dir / f'{vn}.csv').exists()

    rows_ret = _read_csv(out_dir / 'v_daily_returns.csv')
    assert {r['symbol'] for r in rows_ret} == {'TEST.N0000'}
    assert len(rows_ret) >= 60
    assert len({(r['symbol'], r['trade_date']) for r in rows_ret}) == len(rows_ret)
    assert 'daily_return_t12m' in rows_ret[0]
    assert rows_ret[0]['date'] == '2026-01-01'
    assert rows_ret[0]['trade_date'] == '2026-01-02'
    assert rows_ret[1]['date'] == '2026-01-03'
    assert rows_ret[1]['trade_date'] == '2026-01-04'
    assert any(r['date'] == '2026-03-27' and r['trade_date'] == '2026-03-27' for r in rows_ret)

    rows_ma = _read_csv(out_dir / 'v_moving_averages.csv')
    assert 'trade_date' in rows_ma[0]
    assert all(r['ma_20d_t12m'] == '' for r in rows_ma[:19])
    expected_ma20 = sum(float(r['close']) for r in rows_ma[:20]) / 20.0
    assert abs(float(rows_ma[19]['ma_20d_t12m']) - expected_ma20) < 1e-9
    assert all(r['ma_50d_t12m'] == '' for r in rows_ma[:49])
    assert float(rows_ma[49]['ma_50d_t12m']) > 0

    rows_vol = _read_csv(out_dir / 'v_rolling_volatility.csv')
    assert 'trade_date' in rows_vol[0]
    assert float(rows_vol[29]['volatility_30d_t12m']) > 0
    assert float(rows_vol[29]['annualized_volatility_30d_t12m']) > float(rows_vol[29]['volatility_30d_t12m'])

    rows_dd = _read_csv(out_dir / 'v_max_drawdown.csv')
    assert len(rows_dd) == 1
    assert rows_dd[0]['symbol'] == 'TEST.N0000'
    assert float(rows_dd[0]['max_drawdown_t12m']) < 0

    rows_sec = _read_csv(out_dir / 'v_sector_performance.csv')
    sec_names = {r['sector_clean'] for r in rows_sec}
    assert 'Software & Services' in sec_names
    assert 'Insurance' in sec_names
    assert 'Closed-End Funds' not in sec_names
    app_sec = next(r for r in rows_sec if r['sector_clean'] == 'Software & Services')
    assert int(app_sec['verified_reports_count']) == 1

    rows_sc = _read_csv(out_dir / 'v_score_summary.csv')
    assert len(rows_sc) == 1
    assert rows_sc[0]['sector_clean'] == 'Software & Services'
    assert rows_sc[0]['sector_raw'] == '45103010 - Application Software'
    assert int(rows_sc[0]['is_sp_sl20']) == 1
    assert float(rows_sc[0]['valuation']) == 75.5
    assert float(rows_sc[0]['quality']) == 68.0
    assert float(rows_sc[0]['growth']) == 55.2
    assert float(rows_sc[0]['momentum']) == 61.4
    assert float(rows_sc[0]['liquidity_score']) == 82.0
    assert int(rows_sc[0]['flags_count']) == 2
    assert 'Unit Unconfirmed' in rows_sc[0]['flags_text']

    rows_dh = _read_csv(out_dir / 'v_data_health.csv')
    row_test = next(r for r in rows_dh if r['symbol'] == 'TEST.N0000')
    assert any(r['symbol'] == 'FUND.U0000' and r['sector_clean'] == 'Closed-End Funds' for r in rows_dh)
    assert int(row_test['total_reports']) == 2
    assert int(row_test['auto_verified_count']) == 1
    assert int(row_test['needs_review_count']) == 1
    assert float(row_test['needs_review_pct']) == 50.0
    assert all(r['symbol'] not in ('NTB.R0000', 'TEST.W0000', 'ASPI') for r in rows_dh)

    rows_sl20 = _read_csv(out_dir / 'v_sl20_scoring_coverage.csv')
    assert len(rows_sl20) == 1
    assert rows_sl20[0]['symbol'] == 'TEST.N0000'
    assert rows_sl20[0]['missing_pillars'] == ''
    assert int(rows_sl20[0]['auto_verified_count']) == 1
    assert int(rows_sl20[0]['needs_review_count']) == 1

    rows_aspi = _read_csv(out_dir / 'v_benchmark_aspi.csv')
    assert len(rows_aspi) == 80
    assert rows_aspi[0]['trade_date'] == '2026-01-02'
    assert float(rows_aspi[1]['daily_return']) > 0

    rows_rel = _read_csv(out_dir / 'v_relative_return.csv')
    assert len(rows_rel) > 0
    assert {r['symbol'] for r in rows_rel} == {'TEST.N0000'}
    sample_rel = next(r for r in rows_rel if r['daily_return'] != '' and r['aspi_return'] != '')
    assert abs(float(sample_rel['excess_return']) - (float(sample_rel['daily_return']) - float(sample_rel['aspi_return']))) < 1e-9
