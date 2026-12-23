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
            total_assets REAL,
            total_liabilities REAL,
            total_equity REAL,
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
        'INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        [
            # Clean FY2024 & FY2025 Annual (op_gt_gp / fair-value style should NOT flag)
            ('c24', 'CLEAN.N0000', 2024, 'Annual', 'Group', 10e9, 3e9, 1e9, 20e9, 8e9, 12e9, 'valid', 'auto_verified', 1000, '[]'),
            ('c25', 'CLEAN.N0000', 2025, 'Annual', 'Group', 11e9, 3.2e9, 1.1e9, 22e9, 9e9, 13e9, 'valid', 'auto_verified', 1000, '[]'),
            # CRITICAL: bs_imbalance
            ('b1', 'BADBS.N0000', 2025, 'Annual', 'Group', 5e9, 2e9, 0.5e9, 10e9, 2e9, 5e9, 'needs_review', 'needs_review', 1000, '[]'),
            # CRITICAL: unit_scale_jump (1000x smaller than FY2025)
            ('b2', 'BADBS.N0000', 2026, 'Annual', 'Group', 5e6, 2e6, 0.5e6, 10e6, 4e6, 6e6, 'valid', 'auto_verified', 1, '[]'),
            # HIGH: gp_gt_revenue (non-financial)
            ('b3', 'BADBS.N0000', 2025, 'Q2', 'Group', 1e9, 1.5e9, 0.1e9, 10e9, 4e9, 6e9, 'valid', 'auto_verified', 1000, '[]'),
            # Bank with GP > Revenue should NOT flag gp_gt_revenue
            ('bk1', 'BANK.N0000', 2025, 'Annual', 'Group', 10e9, 12e9, 2e9, 100e9, 85e9, 15e9, 'valid', 'auto_verified', 1000, '[]'),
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
