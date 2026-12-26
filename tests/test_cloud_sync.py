import json
import sqlite3

import httpx
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.db.migrations import apply_migrations
from server.services import cloud_sync
from server.services.cloud_sync import (
    _conflict_cols_for_table,
    _dedupe_batch_by_natural_key,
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


def test_natural_key_conflict_cols_and_batch_dedupe():
    assert _conflict_cols_for_table('reports') == 'symbol,fiscal_year,period,level'
    assert _conflict_cols_for_table('report_qualitative_scans') == 'report_id'
    assert _conflict_cols_for_table('companies') == 'symbol'

    rows = [
        {'id': 'r1', 'symbol': 'CSD.N0000', 'fiscal_year': 2024, 'period': 'Q4', 'level': 'Company', 'revenue': 100},
        {'id': 'r2', 'symbol': 'CSD.N0000', 'fiscal_year': 2024, 'period': 'Q4', 'level': 'Company', 'revenue': 250},
        {'id': 'r3', 'symbol': 'AAA.N0000', 'fiscal_year': 2025, 'period': 'Annual', 'level': 'Group', 'revenue': 900},
        # Row with None natural-key component must pass through untouched
        {'id': 'r4', 'symbol': 'BBB.N0000', 'fiscal_year': None, 'period': 'Q1', 'level': 'Group', 'revenue': 10},
        {'id': 'r5', 'symbol': 'BBB.N0000', 'fiscal_year': None, 'period': 'Q1', 'level': 'Group', 'revenue': 20},
    ]
    deduped, superseded = _dedupe_batch_by_natural_key('reports', rows)
    assert [r['id'] for r in deduped] == ['r2', 'r3', 'r4', 'r5']
    assert deduped[0]['revenue'] == 250
    key = ('CSD.N0000', 2024, 'Q4', 'Company')
    assert [r['id'] for r in superseded[key]] == ['r1']


def test_reports_http_409_patch_fallback_and_new_row_insert(monkeypatch):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('CSD.N0000', 'Ceylon Cold Stores', 'Food', 1000, 100, 0)"
        )
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('NEW.N0000', 'New Corp', 'Banks', 2000, 200, 0)"
        )
        conn.execute(
            """
            INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, total_equity, total_liabilities, status, extraction_status, created_at)
            VALUES ('rep-local-csd', 'CSD.N0000', 2024, 'Q4', 'Company', 555, 55, 1000, 600, 400, 'valid', 'auto_verified', '2026-12-21T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, total_equity, total_liabilities, status, extraction_status, created_at)
            VALUES ('rep-local-new', 'NEW.N0000', 2025, 'Annual', 'Group', 888, 88, 2000, 1200, 800, 'valid', 'auto_verified', '2026-12-21T00:00:00Z')
            """
        )
        mark_sync_pending(conn, 'reports', 'id', 'rep-local-csd')
        mark_sync_pending(conn, 'reports', 'id', 'rep-local-new')
        conn.commit()

        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8')) if request.content else None
            requests.append((request.method, str(request.url), dict(request.headers), body))
            if request.url.path == '/rest/v1/sync_metadata':
                return httpx.Response(201, json=[])
            if request.method == 'POST' and request.url.path == '/rest/v1/reports':
                if isinstance(body, list) and len(body) > 1:
                    return httpx.Response(
                        409,
                        json={
                            'code': '23505',
                            'details': 'Key (symbol, fiscal_year, period, level)=(CSD.N0000, 2024, Q4, Company) already exists.',
                            'message': 'duplicate key value violates unique constraint "reports_symbol_fiscal_year_period_level_key"',
                        },
                    )
                # Single-row insert retry for brand-new row must preserve `id`
                return httpx.Response(201, json=[])
            if request.method == 'PATCH' and request.url.path == '/rest/v1/reports':
                if request.url.params.get('symbol') == 'eq.CSD.N0000':
                    return httpx.Response(200, json=[{'id': 'remote-existing-id', 'symbol': 'CSD.N0000'}])
                # Brand-new row has no match on PATCH -> empty list triggers single-row POST insert
                return httpx.Response(200, json=[])
            return httpx.Response(500, text=f'Unexpected request: {request.method} {request.url}')

        transport = httpx.MockTransport(handler)
        real_client_cls = httpx.Client
        monkeypatch.setattr(cloud_sync, '_get_supabase_creds', lambda: ('https://example.supabase.co', 'svc-key'))
        monkeypatch.setattr(cloud_sync.httpx, 'Client', lambda *a, **kw: real_client_cls(transport=transport))

        res = push_sync(scope='all_pending', tables=['reports'], verified_only=True, conflict_mode='upsert')
        assert res['synced'] == 2
        assert res['failed'] == 0
        assert res['errors'] == []

        # 1) Initial batch POST uses natural key on_conflict and keeps `id` for inserts
        batch_method, batch_url, batch_hdrs, batch_body = requests[0]
        assert batch_method == 'POST'
        assert 'on_conflict=symbol,fiscal_year,period,level' in batch_url
        assert batch_hdrs.get('prefer') == 'resolution=merge-duplicates,return=minimal'
        assert all('id' in r for r in batch_body)

        # 2) PATCH fallback for colliding row omits `id` and uses return=representation
        csd_patches = [
            (u, h, b)
            for m, u, h, b in requests
            if m == 'PATCH' and 'symbol=eq.CSD.N0000' in u
        ]
        assert len(csd_patches) == 1
        p_url, p_hdrs, p_body = csd_patches[0]
        assert 'fiscal_year=eq.2024' in p_url
        assert 'period=eq.Q4' in p_url
        assert 'level=eq.Company' in p_url
        assert p_hdrs.get('prefer') == 'return=representation'
        assert 'id' not in p_body
        assert p_body['revenue'] == 555

        # 3) Brand-new row where PATCH returned [] retried single-row POST with `id` intact
        new_posts = [
            (u, b)
            for m, u, _, b in requests
            if m == 'POST' and '/rest/v1/reports' in u and isinstance(b, list) and len(b) == 1
        ]
        assert len(new_posts) == 1
        assert 'on_conflict=symbol,fiscal_year,period,level' in new_posts[0][0]
        assert new_posts[0][1][0]['id'] == 'rep-local-new'

        # Both local rows marked synced and recovery event logged
        statuses = dict(conn.execute("SELECT id, sync_status FROM reports").fetchall())
        assert statuses == {'rep-local-csd': 'synced', 'rep-local-new': 'synced'}
        logs = get_sync_logs(status='synced')
        assert any(l['action'] == 'upsert_patch' and l['ticker'] == 'CSD.N0000' for l in logs)
    finally:
        set_db_for_tests(None)
        conn.close()


def test_report_qualitative_scans_natural_key_and_409_patch(monkeypatch):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        conn.execute(
            """
            INSERT INTO report_qualitative_scans
            (id, report_id, ticker, scanned_at, status, one_off_items_json, red_flags_json, catalysts_json, overall_risk_level, summary_short)
            VALUES (10, 'rep-scan-1', 'AAA.N0000', '2026-12-21T00:00:00Z', 'completed', '[]', '[]', '[]', 'clean', 'Clean')
            """
        )
        mark_sync_pending(conn, 'report_qualitative_scans', 'id', 10)
        conn.commit()

        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8')) if request.content else None
            requests.append((request.method, str(request.url), dict(request.headers), body))
            if request.url.path == '/rest/v1/sync_metadata':
                return httpx.Response(201, json=[])
            if request.method == 'POST' and request.url.path == '/rest/v1/report_qualitative_scans':
                return httpx.Response(
                    409,
                    json={'code': '23505', 'message': 'duplicate key value violates unique constraint "report_qualitative_scans_report_id_key"'},
                )
            if request.method == 'PATCH' and request.url.path == '/rest/v1/report_qualitative_scans':
                return httpx.Response(200, json=[{'id': 99, 'report_id': 'rep-scan-1'}])
            return httpx.Response(500, text=f'Unexpected: {request.method} {request.url}')

        transport = httpx.MockTransport(handler)
        real_client_cls = httpx.Client
        monkeypatch.setattr(cloud_sync, '_get_supabase_creds', lambda: ('https://example.supabase.co', 'svc-key'))
        monkeypatch.setattr(cloud_sync.httpx, 'Client', lambda *a, **kw: real_client_cls(transport=transport))

        res = push_sync(scope='all_pending', tables=['report_qualitative_scans'], verified_only=True, conflict_mode='upsert')
        assert res['synced'] == 1
        assert res['failed'] == 0

        post_reqs = [(u, b) for m, u, _, b in requests if m == 'POST' and 'report_qualitative_scans' in u]
        assert post_reqs and 'on_conflict=report_id' in post_reqs[0][0]
        assert post_reqs[0][1][0]['id'] == 10

        patch_reqs = [(u, h, b) for m, u, h, b in requests if m == 'PATCH' and 'report_qualitative_scans' in u]
        assert len(patch_reqs) == 1
        assert 'report_id=eq.rep-scan-1' in patch_reqs[0][0]
        assert patch_reqs[0][1].get('prefer') == 'return=representation'
        assert 'id' not in patch_reqs[0][2]
    finally:
        set_db_for_tests(None)
        conn.close()


def test_push_sync_consolidates_duplicate_natural_keys_in_single_batch(monkeypatch):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        conn.execute(
            """
            INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, status, extraction_status, created_at)
            VALUES ('rep-dup-1', 'DUP.N0000', 2024, 'Q4', 'Company', 100, 'valid', 'auto_verified', '2026-12-21T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, status, extraction_status, created_at)
            VALUES ('rep-dup-2', 'DUP.N0000', 2024, 'Q4', 'Group', 200, 'valid', 'auto_verified', '2026-12-21T00:00:00Z')
            """
        )
        conn.commit()

        # Simulate two rows sharing the exact same natural key in one outbound batch
        monkeypatch.setattr(
            cloud_sync,
            '_select_rows_for_sync',
            lambda *a, **kw: (
                [
                    {'id': 'rep-dup-1', 'symbol': 'DUP.N0000', 'fiscal_year': 2024, 'period': 'Q4', 'level': 'Company', 'revenue': 100},
                    {'id': 'rep-dup-2', 'symbol': 'DUP.N0000', 'fiscal_year': 2024, 'period': 'Q4', 'level': 'Company', 'revenue': 300},
                ],
                0,
            ),
        )

        sent_batches = []

        def mock_poster(table_name, batch, conflict_mode):
            if table_name == 'reports':
                sent_batches.append(batch)
            return True, ''

        res = push_sync(scope='all_pending', tables=['reports'], _poster=mock_poster)
        assert res['synced'] == 2
        assert res['failed'] == 0
        assert len(sent_batches) == 1
        assert len(sent_batches[0]) == 1
        assert sent_batches[0][0]['id'] == 'rep-dup-2'
        assert sent_batches[0][0]['revenue'] == 300

        statuses = dict(conn.execute("SELECT id, sync_status FROM reports").fetchall())
        assert statuses == {'rep-dup-1': 'synced', 'rep-dup-2': 'synced'}
    finally:
        set_db_for_tests(None)
        conn.close()
