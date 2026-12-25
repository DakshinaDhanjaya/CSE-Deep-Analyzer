import sqlite3
import threading
import time

from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.db.settings import save_settings
from server.services.cloud_sync import mark_sync_pending, preview_sync
from server.services.sync_scheduler import (
    DEFAULT_HUB_CONFIG,
    get_hub_config,
    get_hub_status,
    run_task,
    set_custom_runner_for_tests,
    update_hub_config,
)


def _setup_db() -> sqlite3.Connection:
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    return conn


def test_hub_defaults_clamping_and_mute():
    conn = _setup_db()
    try:
        cfg = get_hub_config()
        assert cfg['tv_ratios']['enabled'] is False
        assert cfg['tv_ratios']['interval_hours'] == 24
        assert cfg['macro_values']['interval_hours'] == 168
        assert cfg['qual_scan_top25']['enabled'] is False
        assert cfg['qual_scan_top25']['interval_hours'] == 168
        assert cfg['quick_sync']['interval_hours'] == 6
        assert cfg['qual_muted'] is False

        # Verify clamping protects AI quota (qual_scan_top25 min 168h)
        updated = update_hub_config({
            'qual_scan_top25': {'enabled': True, 'interval_hours': 2},
            'tv_ratios': {'interval_hours': 1},
            'quick_sync': {'enabled': True, 'interval_hours': 6, 'trigger_after_recompute': True},
        })
        assert updated['qual_scan_top25']['interval_hours'] == 168
        assert updated['tv_ratios']['interval_hours'] == 6
        assert updated['quick_sync']['trigger_after_recompute'] is True

        # Mute blocks qualitative scan cleanly
        update_hub_config({'qual_muted': True})
        code, body = run_task('qual_scan_top25', background=False)
        assert code == 200
        assert body['started'] is False
        assert body['status'] == 'skipped_muted'
    finally:
        set_db_for_tests(None)
        conn.close()


def test_hub_offline_mode_skips_tasks():
    conn = _setup_db()
    called = {'flag': False}

    def _boom():
        called['flag'] = True
        return {'status': 'ok', 'message': 'should not run'}

    set_custom_runner_for_tests('tv_ratios', _boom)
    try:
        save_settings({'offline_mode': True})
        code, body = run_task('tv_ratios', background=False)
        assert code == 200
        assert body['started'] is False
        assert body['status'] == 'skipped_offline'
        assert called['flag'] is False
    finally:
        set_custom_runner_for_tests('tv_ratios', None)
        set_db_for_tests(None)
        conn.close()


def test_hub_single_flight_lock_returns_409():
    conn = _setup_db()
    started = threading.Event()
    release = threading.Event()

    def _slow_runner():
        started.set()
        release.wait(timeout=3.0)
        return {'status': 'ok', 'message': 'done'}

    set_custom_runner_for_tests('macro_values', _slow_runner)
    try:
        save_settings({'offline_mode': False})
        app = create_app()
        client = TestClient(app)

        r1 = client.post('/api/sync-hub/run/macro_values?background=true')
        assert r1.status_code == 202
        assert started.wait(timeout=2.0)

        r2 = client.post('/api/sync-hub/run/macro_values?background=true')
        assert r2.status_code == 409
        assert r2.json()['status'] == 'already_running'

        release.set()
        for _ in range(40):
            if not get_hub_status()['tasks']['macro_values']['running']:
                break
            time.sleep(0.05)
        time.sleep(0.05)
        assert get_hub_status()['tasks']['macro_values']['running'] is False
    finally:
        release.set()
        for _ in range(20):
            try:
                if not get_hub_status()['tasks']['macro_values']['running']:
                    break
            except Exception:
                break
            time.sleep(0.02)
        set_custom_runner_for_tests('macro_values', None)
        set_db_for_tests(None)
        conn.close()


def test_hub_api_status_config_and_mute():
    conn = _setup_db()
    try:
        app = create_app()
        client = TestClient(app)
        st = client.get('/api/sync-hub/status')
        assert st.status_code == 200
        data = st.json()
        assert data['config'] == DEFAULT_HUB_CONFIG
        assert data['tasks']['quick_sync']['verified_only'] is True

        m = client.post('/api/sync-hub/mute', json={'muted': True})
        assert m.status_code == 200
        assert m.json()['qual_muted'] is True

        c = client.put('/api/sync-hub/config', json={'quick_sync': {'enabled': True, 'interval_hours': 12}})
        assert c.status_code == 200
        assert c.json()['tasks']['quick_sync']['enabled'] is True
        assert c.json()['tasks']['quick_sync']['interval_hours'] == 12
    finally:
        set_db_for_tests(None)
        conn.close()


def test_verified_only_excludes_unverified_scores_and_reports():
    conn = _setup_db()
    try:
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('GOOD.N0000', 'Good PLC', 'Banks', 1000, 100, 1)"
        )
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued, is_sp_sl20) VALUES ('BAD.N0000', 'Bad PLC', 'Banks', 1000, 100, 0)"
        )
        conn.execute(
            "INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, created_at) VALUES ('rg', 'GOOD.N0000', 2026, 'Annual', 'Group', 'valid', 'auto_verified', '2026-12-21T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, created_at) VALUES ('rb', 'BAD.N0000', 2026, 'Annual', 'Group', 'needs_review', 'needs_review', '2026-12-21T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO scores (symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, computed_at) VALUES ('GOOD.N0000', 78.0, 'Buy', 'High', '{}', '{\"rating_eligible\": true}', '[]', '2026-12-21T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO scores (symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, computed_at) VALUES ('BAD.N0000', 50.0, 'Hold', 'Low', '{}', '{\"rating_eligible\": true}', '[]', '2026-12-21T00:00:00Z')"
        )
        mark_sync_pending(conn, 'scores', 'symbol', 'GOOD.N0000')
        mark_sync_pending(conn, 'scores', 'symbol', 'BAD.N0000')
        mark_sync_pending(conn, 'reports', 'id', 'rg')
        mark_sync_pending(conn, 'reports', 'id', 'rb')
        conn.commit()

        prev = preview_sync(scope='all_pending', tables=['reports', 'scores'], verified_only=True)
        rep_p = next(t for t in prev['tables'] if t['table'] == 'reports')
        sc_p = next(t for t in prev['tables'] if t['table'] == 'scores')
        assert rep_p['total'] == 1
        assert rep_p['to_skip'] == 1
        assert sc_p['total'] == 1
        assert sc_p['to_skip'] == 1
    finally:
        set_db_for_tests(None)
        conn.close()
