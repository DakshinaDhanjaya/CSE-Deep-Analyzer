from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.extraction.tier3_ai import Tier3ExtractionPayload
from server.services import cloud_sync
from server.services.math_utils import to_fixed
from server.services.ratios import _has_leak_check, _pick_effective_reports


def test_to_fixed_ts_parity_matches_ieee754() -> None:
    # Matches JS/TS Number.toFixed() parity fixture expectations
    assert to_fixed(1.234, 2) == 1.23
    assert to_fixed(1.236, 2) == 1.24


def test_ratios_has_leak_check_fails_safe_on_corrupt_json(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert _has_leak_check({'id': 42, 'symbol': 'TEST.N0000', 'extraction_checks_json': '{bad-json'}) is True
    assert any('Malformed extraction_checks_json' in rec.message for rec in caplog.records)
    assert _has_leak_check({'id': 43, 'symbol': 'TEST.N0000', 'extraction_checks_json': '{"code":"q4_annual_leak"}'}) is True


def test_ratios_non_contiguous_quarters_fall_back_to_annual() -> None:
    reports = [
        {'id': 1, 'status': 'valid', 'level': 'Group', 'fiscal_year': 2026, 'period': 'Q3', 'period_end_date': '2026-12-31'},
        {'id': 2, 'status': 'valid', 'level': 'Group', 'fiscal_year': 2026, 'period': 'Q2', 'period_end_date': '2026-09-30'},
        # Skipped Q1 2026 and Q4 2025 -> non-contiguous!
        {'id': 3, 'status': 'valid', 'level': 'Group', 'fiscal_year': 2025, 'period': 'Q3', 'period_end_date': '2025-12-31'},
        {'id': 4, 'status': 'valid', 'level': 'Group', 'fiscal_year': 2025, 'period': 'Q2', 'period_end_date': '2025-09-30'},
        {'id': 5, 'status': 'valid', 'level': 'Group', 'fiscal_year': 2025, 'period': 'Annual', 'period_end_date': '2026-03-31'},
    ]
    bs_rep, flow_reps, label = _pick_effective_reports(reports)
    assert bs_rep is not None
    assert bs_rep['period'] == 'Annual'
    assert len(flow_reps) == 1
    assert 'Annual' in label


def test_cloud_sync_invalidate_table_cols_cache_picks_up_new_column() -> None:
    db = create_database(':memory:')
    cols_before = cloud_sync._table_cols(db, 'companies')
    assert 'extra_test_col' not in cols_before
    db.execute('ALTER TABLE companies ADD COLUMN extra_test_col TEXT')
    # Still cached until invalidated
    assert 'extra_test_col' not in cloud_sync._table_cols(db, 'companies')
    cloud_sync.invalidate_table_cols_cache()
    assert 'extra_test_col' in cloud_sync._table_cols(db, 'companies')


def test_spa_fallback_blocks_path_traversal_and_returns_500_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist_dir = tmp_path / 'dist'
    dist_dir.mkdir()
    (dist_dir / 'index.html').write_text('<html>ok</html>', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        app = create_app(serve_static=True)

        @app.get('/api/_boom')
        async def _boom():
            raise RuntimeError('secret internal detail')

        # Move /api/_boom ahead of the catch-all SPA fallback route
        boom_route = app.router.routes.pop()
        app.router.routes.insert(0, boom_route)

        client = TestClient(app, raise_server_exceptions=False)
        resp_trav = client.get('/%2e%2e/server/app.py')
        assert resp_trav.status_code == 200
        assert resp_trav.text == '<html>ok</html>'

        resp_500 = client.get('/api/_boom')
        assert resp_500.status_code == 500
        assert resp_500.json() == {'error': 'Internal server error'}
    finally:
        set_db_for_tests(None)


def test_tier3_payload_validation_warnings_captured() -> None:
    payload = Tier3ExtractionPayload(unit_multiplier='Rs. Bn', period_months='annual')
    assert any('unit_multiplier_unrecognized' in w for w in payload.validation_warnings)
    assert any('period_months_invalid' in w for w in payload.validation_warnings)
