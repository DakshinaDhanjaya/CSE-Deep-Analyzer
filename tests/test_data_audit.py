import sqlite3
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import set_db_for_tests
from server.services.data_audit import run_data_quality_audit


def _build_test_db() -> sqlite3.Connection:
    conn = sqlite3.connect(':memory:', check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        '''
        CREATE TABLE companies (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            sector TEXT,
            is_sp_sl20 INTEGER DEFAULT 0,
            quantity_issued REAL
        );
        CREATE TABLE reports (
            id TEXT PRIMARY KEY,
            symbol TEXT,
            fiscal_year INTEGER,
            period TEXT,
            level TEXT,
            revenue REAL,
            gross_profit REAL,
            net_profit REAL,
            profit_attributable_to_parent REAL,
            total_assets REAL,
            total_liabilities REAL,
            total_equity REAL,
            eps REAL,
            shares_outstanding REAL,
            status TEXT,
            extraction_status TEXT,
            units_multiplier INTEGER,
            extraction_checks_json TEXT
        );
        CREATE TABLE computed_ratios (
            symbol TEXT PRIMARY KEY,
            sector TEXT,
            pe_ttm REAL,
            pb REAL,
            roe REAL
        );
        CREATE TABLE merged_fundamentals (
            cse_symbol TEXT PRIMARY KEY,
            price_earnings_ttm REAL,
            price_book_fq REAL,
            return_on_equity REAL
        );
        '''
    )
    conn.executemany(
        'INSERT INTO companies VALUES (?, ?, ?, ?, ?)',
        [
            ('CLEAN.N0000', 'Clean PLC', 'Capital Goods', 1, 100_000_000),
            ('BADBS.N0000', 'Bad BS PLC', 'Consumer Durables', 0, 50_000_000),
            ('BANK.N0000', 'Bank PLC', 'Banks', 1, 200_000_000),
        ],
    )
    conn.executemany(
        'INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        [
            # Clean FY2024 & FY2025 Annual (op_gt_gp / fair-value style should NOT flag)
            ('c24', 'CLEAN.N0000', 2024, 'Annual', 'Group', 10e9, 3e9, 1e9, 1e9, 20e9, 8e9, 12e9, 10.0, 100e6, 'valid', 'auto_verified', 1000, '[]'),
            ('c25', 'CLEAN.N0000', 2025, 'Annual', 'Group', 11e9, 3.2e9, 1.1e9, 1.1e9, 22e9, 9e9, 13e9, 11.0, 100e6, 'valid', 'auto_verified', 1000, '[]'),
            # CRITICAL: bs_imbalance
            ('b1', 'BADBS.N0000', 2025, 'Annual', 'Group', 5e9, 2e9, 0.5e9, 0.5e9, 10e9, 2e9, 5e9, 10.0, 50e6, 'needs_review', 'needs_review', 1000, '[]'),
            # CRITICAL: unit_scale_jump (1000x smaller than FY2025)
            ('b2', 'BADBS.N0000', 2026, 'Annual', 'Group', 5e6, 2e6, 0.5e6, 0.5e6, 10e6, 4e6, 6e6, 0.01, 50e6, 'valid', 'auto_verified', 1, '[]'),
            # HIGH: gp_gt_revenue (non-financial)
            ('b3', 'BADBS.N0000', 2025, 'Q2', 'Group', 1e9, 1.5e9, 0.1e9, 0.1e9, 10e9, 4e9, 6e9, 2.0, 50e6, 'valid', 'auto_verified', 1000, '[]'),
            # Bank with GP > Revenue should NOT flag gp_gt_revenue
            ('bk1', 'BANK.N0000', 2025, 'Annual', 'Group', 10e9, 12e9, 2e9, 2e9, 100e9, 85e9, 15e9, 10.0, 200e6, 'valid', 'auto_verified', 1000, '[]'),
        ],
    )
    conn.execute('INSERT INTO computed_ratios VALUES (?, ?, ?, ?, ?)', ('CLEAN.N0000', 'Capital Goods', 10.0, 1.2, 12.0))
    conn.execute('INSERT INTO merged_fundamentals VALUES (?, ?, ?, ?)', ('CLEAN.N0000', 10.2, 1.15, 11.8))
    conn.execute('INSERT INTO computed_ratios VALUES (?, ?, ?, ?, ?)', ('BADBS.N0000', 'Consumer Durables', 100.0, 1.0, 5.0))
    conn.execute('INSERT INTO merged_fundamentals VALUES (?, ?, ?, ?)', ('BADBS.N0000', 10.0, 1.0, 5.0))
    conn.commit()
    return conn


def test_data_quality_audit_rules_and_no_false_positives():
    conn = _build_test_db()
    res = run_data_quality_audit(conn)
    summary = res['summary']

    assert summary['total_reports'] == 6
    assert summary['clean_reports'] == 3  # c24, c25, bk1
    assert summary['clean_accuracy_pct'] == 50.0
    assert summary['by_issue_type']['bs_imbalance'] == 1
    assert summary['by_issue_type']['unit_scale_jump'] == 1
    assert summary['by_issue_type']['gp_gt_revenue'] == 1
    assert summary['by_issue_type']['tv_extreme_outlier'] == 1
    assert 'op_gt_gp' not in summary['by_issue_type']
    assert 'pbt_np_sign_flip' not in summary['by_issue_type']

    # Verify sorting: CRITICAL first
    assert res['flagged_rows'][0]['severity'] == 'CRITICAL'
    assert [o['symbol'] for o in res['tv_outliers']] == ['BADBS.N0000']
    assert summary['tv_cross_check']['pe_ttm']['within_5_pct'] == 50.0
    conn.close()


def test_data_quality_audit_endpoint(monkeypatch):
    conn = _build_test_db()
    set_db_for_tests(conn)
    app = create_app()
    client = TestClient(app)
    resp = client.get('/api/audit/data-quality')
    assert resp.status_code == 200
    body = resp.json()
    assert 'summary' in body
    assert 'flagged_rows' in body
    assert 'tv_outliers' in body
    assert body['summary']['total_reports'] == 6
    assert body['summary']['by_issue_type']['bs_imbalance'] == 1


def test_ratios_pick_effective_reports_skips_q4_annual_leak_in_ttm():
    import json
    from server.services.ratios import _pick_effective_reports

    reports = [
        {
            'fiscal_year': 2026, 'period': 'Annual', 'level': 'Group', 'status': 'valid',
            'revenue': 100.0, 'net_profit': 10.0, 'total_equity': 50.0,
        },
        {
            'fiscal_year': 2026, 'period': 'Q1', 'level': 'Group', 'status': 'valid',
            'revenue': 25.0, 'net_profit': 2.5,
        },
        {
            'fiscal_year': 2026, 'period': 'Q2', 'level': 'Group', 'status': 'valid',
            'revenue': 25.0, 'net_profit': 2.5,
        },
        {
            'fiscal_year': 2026, 'period': 'Q3', 'level': 'Group', 'status': 'valid',
            'revenue': 25.0, 'net_profit': 2.5,
        },
        {
            'fiscal_year': 2026, 'period': 'Q4', 'level': 'Group', 'status': 'valid',
            'revenue': 100.0, 'net_profit': 10.0,
            'extraction_checks_json': json.dumps([{'code': 'q4_annual_leak', 'severity': 'error', 'message': 'leak'}]),
        },
        {
            'fiscal_year': 2027, 'period': 'Q1', 'level': 'Group', 'status': 'valid',
            'revenue': 27.0, 'net_profit': 2.8,
        },
    ]
    bs, flows, label = _pick_effective_reports(reports)
    assert label == 'TTM to FY2027 Q1'
    # Q4 with q4_annual_leak must NOT be included in TTM sum
    assert all(not (r['fiscal_year'] == 2026 and r['period'] == 'Q4') for r in flows)


def test_data_audit_never_skips_manual_rows():
    conn = _build_test_db()
    conn.execute(
        'INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        ('m1', 'CLEAN.N0000', 2026, 'Annual', 'Group', 10e9, 3e9, 1e9, 1e9, 20e9, 2e9, 5e9, 10.0, 100e6, 'valid', 'manual', 1000, '[]'),
    )
    conn.commit()
    res = run_data_quality_audit(conn)
    assert any(r['report_id'] == 'm1' and r['issue_type'] == 'bs_imbalance' for r in res['flagged_rows'])
    conn.close()


def test_cumulative_ytd_leak_and_presplit_eps_guardrails():
    from server.extraction.validate import run_validation_suite
    from server.models import ReportRecord
    from server.services.ratios import _compute_row_for_company

    stored = [
        ReportRecord(
            id='q1', symbol='SPLIT.N0000', fiscal_year=2026, period='Q1', level='Group',
            revenue=10e9, net_profit=1e9, total_assets=50e9, total_equity=20e9, total_liabilities=30e9,
            status='valid', extraction_status='auto_verified', units_multiplier=1000,
        ),
    ]
    issues, _ = run_validation_suite(
        group_current={
            'revenue': 22e9, 'profit_for_period': 2.2e9, 'eps_basic': 20.0,
            'total_assets': 52e9, 'total_equity': 21e9, 'total_liabilities': 31e9,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=1_000_000_000.0,
        fiscal_year=2026,
        period='Q2',
        level='Group',
        stored_reports=stored,
    )
    codes = {i.code for i in issues if i.severity == 'error'}
    assert 'cumulative_ytd_leak' in codes
    assert 'pre_split_eps_mismatch' in codes

    # Split-safe P/E: price=20, shares=1B (mcap=20B), TTM profit=2B -> true P/E = 10.0
    # Even if raw summed EPS is 10x pre-split (20.0), P/E must NOT be 1.0x!
    company = {'symbol': 'SPLIT.N0000', 'sector': 'Capital Goods', 'quantity_issued': 1_000_000_000.0, 'market_cap': 20e9}
    reps = [
        {'fiscal_year': 2026, 'period': 'Annual', 'level': 'Group', 'status': 'valid',
         'revenue': 40e9, 'net_profit': 2e9, 'profit_attributable_to_parent': 2e9,
         'eps': 20.0, 'total_equity': 20e9, 'shares_outstanding': 1_000_000_000.0},
    ]
    out = _compute_row_for_company(
        company=company,
        reports=reps,
        latest_price=20.0,
        latest_price_date='2026-12-22',
        week_52_high=25.0,
        week_52_low=15.0,
        merged_row=None,
        now_iso='2026-12-23T00:00:00Z',
    )
    assert out['pe_ttm'] == 10.0
    assert out['pe_reason'] == 'split_adjusted_from_profit'


