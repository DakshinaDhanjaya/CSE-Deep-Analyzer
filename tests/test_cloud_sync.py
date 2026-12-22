import sqlite3

from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.db.migrations import apply_migrations
from server.services.cloud_sync import (
    get_sync_logs,
    get_sync_status,
    mark_sync_pending,
    preview_sync,
    push_sync,
    strip_tracking_cols,
)


def _seed_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('AAA.N0000', 'Alpha PLC', 'Capital Goods', 1000000000, 10000000, 1)"
    )
    conn.execute(
        "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('BBB.N0000', 'Beta PLC', 'Banks', 2000000000, 20000000, 0)"
    )
    conn.execute(
        """
        INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, total_equity, total_liabilities, status, extraction_status, pdf_path, created_at)
        VALUES ('rep-a1', 'AAA.N0000', 2026, 'Annual', 'Group', 1000, 100, 5000, 3000, 2000, 'valid', 'auto_verified', 'C:\\local\\secret.pdf', '2026-12-21T00:00:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, total_equity, total_liabilities, status, extraction_status, created_at)
        VALUES ('rep-b1', 'BBB.N0000', 2026, 'Q1', 'Group', 500, 50, 4000, 2000, 2000, 'needs_review', 'needs_review', '2026-12-21T00:00:00Z')
        """
    )
    conn.commit()


def test_migration_idempotent_and_defaults_existing_to_synced():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        # Re-applying migrations must be safe and idempotent
        ver1 = apply_migrations(conn)
        ver2 = apply_migrations(conn)
        assert ver1 == ver2 >= 22

        _seed_db(conn)
        st = get_sync_status()
        assert st['total_pending'] == 0
        assert st['total_failed'] == 0
        assert st['total_synced'] >= 4

        # sync_logs table exists
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_logs'").fetchone() is not None
    finally:
        set_db_for_tests(None)
        conn.close()


def test_mark_pending_preview_strip_and_partial_failure_push():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        _seed_db(conn)
        mark_sync_pending(conn, 'companies', 'symbol', 'AAA.N0000')
        mark_sync_pending(conn, 'companies', 'symbol', 'BBB.N0000')
        mark_sync_pending(conn, 'reports', 'id', 'rep-a1')
        mark_sync_pending(conn, 'reports', 'id', 'rep-b1')
        conn.commit()

        st = get_sync_status()
        assert st['total_pending'] == 4
        assert st['per_ticker']['AAA.N0000']['pending'] == 2

        # Preview with verified_only=True should skip unverified rep-b1
        prev = preview_sync(scope='all_pending', tables=['companies', 'reports'], verified_only=True)
        rep_prev = next(t for t in prev['tables'] if t['table'] == 'reports')
        assert rep_prev['total'] == 1
        assert rep_prev['to_skip'] == 1

        # Verify local-only tracking cols are stripped
        cleaned = strip_tracking_cols(
            {'id': 'rep-a1', 'symbol': 'AAA.N0000', 'sync_status': 'pending', 'last_synced_at': None, 'updated_at': 'x'},
            'reports',
        )
        assert 'sync_status' not in cleaned
        assert 'last_synced_at' not in cleaned
        assert 'updated_at' not in cleaned

        # Simulate batch failure on companies where BBB.N0000 fails per-row fallback while AAA.N0000 succeeds
        captured_payloads = []
        captured_tables = []
        def mock_poster(table_name, batch, conflict_mode):
            captured_tables.append(table_name)
            captured_payloads.extend(batch)
            if table_name == 'companies' and len(batch) > 1:
                return False, 'batch error simulated'
            if table_name == 'companies' and batch[0].get('symbol') == 'BBB.N0000':
                return False, 'row constraint error'
            return True, ''

        res = push_sync(
            scope='all_pending',
            tables=['companies', 'reports'],
            verified_only=True,
            conflict_mode='upsert',
            _poster=mock_poster,
        )
        assert res['synced'] == 2  # AAA company + rep-a1
        assert res['failed'] == 1  # BBB company
        assert res['skipped'] == 1  # unverified rep-b1
        assert 'sync_metadata' in captured_tables
        meta_sent = [row for row in captured_payloads if row.get('notes') == 'Updated via in-app Cloud Sync']
        assert len(meta_sent) == 1
        assert meta_sent[0]['id'] == 1
        assert meta_sent[0]['synced_at'] == res['synced_at']
        assert all('pdf_path' not in row for row in captured_payloads)
        assert all('sync_status' not in row for row in captured_payloads)

        # Verify BBB.N0000 marked failed & logged
        after_st = get_sync_status()
        assert after_st['per_ticker']['BBB.N0000']['failed'] == 1
        logs = get_sync_logs(status='failed')
        assert len(logs) == 1
        assert logs[0]['ticker'] == 'BBB.N0000'
    finally:
        set_db_for_tests(None)
        conn.close()


def test_sync_api_routes_and_forbidden_table_guard():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        _seed_db(conn)
        client = TestClient(create_app())

        assert client.get('/api/sync/status').status_code == 200
        assert client.get('/api/sync/logs').status_code == 200
        bad = client.post('/api/sync/preview', json={'tables': ['api_key_pool']})
        assert bad.status_code == 400
    finally:
        set_db_for_tests(None)
        conn.close()


def test_scores_and_ratios_recompute_mark_sync_pending():
    from server.db.scores import upsert_score, upsert_scores_bulk
    from server.models import PillarScore, ScoreDriversPayload, ScoreRecord
    from server.services.ratios import recompute_all_computed_ratios, recompute_computed_ratios_for_symbol

    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        _seed_db(conn)
        dummy_score = ScoreRecord(
            symbol='AAA.N0000',
            composite=72.5,
            rating='Buy',
            confidence='High',
            pillars={'valuation': PillarScore(key='valuation', label='Valuation', score=75.0, weight=0.25, effective_weight=0.25, metrics={})},
            drivers=ScoreDriversPayload(),
            flags=[],
            report_period_used='2026 Annual',
            computed_at='2026-12-22T03:00:00Z',
        )
        upsert_score(dummy_score)
        row = conn.execute("SELECT sync_status, updated_at FROM scores WHERE symbol = 'AAA.N0000'").fetchone()
        assert row['sync_status'] == 'pending'
        assert row['updated_at'] == '2026-12-22T03:00:00Z'

        conn.execute("UPDATE scores SET sync_status = 'synced' WHERE symbol = 'AAA.N0000'")
        conn.commit()
        upsert_scores_bulk([dummy_score])
        row = conn.execute("SELECT sync_status FROM scores WHERE symbol = 'AAA.N0000'").fetchone()
        assert row['sync_status'] == 'pending'

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS computed_ratios (
                symbol TEXT PRIMARY KEY,
                std_symbol TEXT,
                cse_name TEXT,
                sector TEXT,
                latest_price REAL,
                latest_price_date TEXT,
                market_cap REAL,
                beta REAL,
                week_52_high REAL,
                week_52_low REAL,
                quantity_issued REAL,
                pe_ttm REAL,
                pe_reason TEXT,
                pb REAL,
                pb_reason TEXT,
                roe REAL,
                roe_reason TEXT,
                debt_to_equity REAL,
                de_reason TEXT,
                div_yield REAL,
                div_yield_reason TEXT,
                net_margin REAL,
                net_margin_reason TEXT,
                report_period TEXT,
                source TEXT,
                computed_at TEXT,
                updated_at TEXT,
                last_synced_at TEXT,
                sync_status TEXT DEFAULT 'synced'
            )
            """
        )
        conn.commit()

        recompute_computed_ratios_for_symbol('AAA.N0000', db=conn)
        rrow = conn.execute("SELECT sync_status FROM computed_ratios WHERE symbol = 'AAA.N0000'").fetchone()
        assert rrow['sync_status'] == 'pending'

        conn.execute("UPDATE computed_ratios SET sync_status = 'synced'")
        conn.commit()
        recompute_all_computed_ratios(db=conn)
        pending_ratios = conn.execute(
            "SELECT COUNT(*) FROM computed_ratios WHERE sync_status = 'pending'"
        ).fetchone()[0]
        assert pending_ratios == 2
    finally:
        set_db_for_tests(None)
        conn.close()
