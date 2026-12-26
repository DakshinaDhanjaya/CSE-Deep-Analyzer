"""Regression tests for quota-safe Python -> AI Smart Recover waterfall."""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import close_db, get_db, set_db_for_tests, transaction
from server.services.job_runtime import JobControl
from server.services.ops_jobs import reset_ops_jobs_for_tests
import server.services.smart_recover as sr


def _setup_db(monkeypatch, tmp_path: Path):
    db_file = tmp_path / 'smart_recover.db'
    set_db_for_tests(None)
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    db = get_db()
    p1 = tmp_path / 'a.pdf'
    p2 = tmp_path / 'b.pdf'
    p3 = tmp_path / 'c.pdf'
    for p in (p1, p2, p3):
        p.write_bytes(b'%PDF-1.4\ntest\n')

    with transaction(db):
        db.execute("INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('AAA.N0000', 'Alpha PLC', 'Banks', 1)")
        db.execute("INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('BBB.N0000', 'Beta PLC', 'Materials', 0)")
        db.execute("INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('CCC.N0000', 'Gamma PLC', 'Energy', 0)")
        for rid, sym, pdf in (('rep1', 'AAA.N0000', p1), ('rep2', 'BBB.N0000', p2), ('rep3', 'CCC.N0000', p3)):
            db.execute(
                """INSERT INTO reports (
                    id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, created_at
                ) VALUES (?, ?, 2025, 'Annual', 'Group', 'needs_review', 'needs_review', ?, '2026-01-01T00:00:00Z')""",
                (rid, sym, str(pdf)),
            )
    monkeypatch.setattr(sr, 'get_settings', lambda: SimpleNamespace(offline_mode=False))
    from server.extraction import key_pool as kp
    monkeypatch.setattr(kp, 'bootstrap_keys_from_env', lambda: 0)
    return db


def test_python_succeeds_skips_ai_completely(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    ai_calls = []
    try:
        monkeypatch.setattr(
            sr,
            'extract_and_save_pdf',
            lambda *a, **kw: (
                SimpleNamespace(extraction_status='auto_verified'),
                SimpleNamespace(status='valid', extraction_status='auto_verified'),
            ),
        )
        monkeypatch.setattr(
            sr,
            'retry_single_report_tier3',
            lambda rid: (ai_calls.append(rid) or {'ok': True}),
        )
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 1, 'failed': 0})

        res = sr.run_smart_recover_waterfall(report_ids=['rep1'], limit=1)
        assert res['fixed_by_python'] == 1
        assert res['fixed_by_ai'] == 0
        assert res['ai_quota_skipped'] == 0
        assert res['still_unresolved'] == 0
        assert res['ai_quota_exhausted'] is False
        assert ai_calls == []
    finally:
        set_db_for_tests(None)


def test_python_unresolved_falls_back_to_ai(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    ai_calls = []
    try:
        monkeypatch.setattr(
            sr,
            'extract_and_save_pdf',
            lambda *a, **kw: (
                SimpleNamespace(extraction_status='needs_review'),
                SimpleNamespace(status='needs_review', extraction_status='needs_review'),
            ),
        )
        monkeypatch.setattr(
            sr,
            'retry_single_report_tier3',
            lambda rid: (
                ai_calls.append(rid)
                or {'ok': True, 'after_status': 'auto_verified', 'fields_updated': 3}
            ),
        )
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 1, 'failed': 0})

        res = sr.run_smart_recover_waterfall(report_ids=['rep2'], limit=1)
        assert res['fixed_by_python'] == 0
        assert res['fixed_by_ai'] == 1
        assert res['still_unresolved'] == 0
        assert ai_calls == ['rep2']
        assert res['fields_updated'] == 3
    finally:
        set_db_for_tests(None)


def test_ai_quota_exhausted_429_continues_python_only_without_crashing(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    py_seen = []
    ai_seen = []
    try:
        def _mock_py(pdf_path, company=None, **kw):
            py_seen.append(company.symbol)
            # Item 3 (CCC) succeeds in Python; Items 1 & 2 need AI
            if company.symbol == 'CCC.N0000':
                return (
                    SimpleNamespace(extraction_status='auto_verified'),
                    SimpleNamespace(status='valid', extraction_status='auto_verified'),
                )
            return (
                SimpleNamespace(extraction_status='needs_review'),
                SimpleNamespace(status='needs_review', extraction_status='needs_review'),
            )

        def _mock_ai(rid):
            ai_seen.append(rid)
            return {'ok': False, 'error': 'HTTP 429 RESOURCE_EXHAUSTED quota limit reached'}

        monkeypatch.setattr(sr, 'extract_and_save_pdf', _mock_py)
        monkeypatch.setattr(sr, 'retry_single_report_tier3', _mock_ai)
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 1, 'failed': 0})

        res = sr.run_smart_recover_waterfall(limit=10)
        assert res['processed'] == 3
        assert len(py_seen) == 3  # Python MUST run on all 3 items
        assert len(ai_seen) == 1  # Stops calling AI after first 429!
        assert res['ai_quota_exhausted'] is True
        assert res['fixed_by_python'] == 1
        assert res['fixed_by_ai'] == 0
        assert res['ai_quota_skipped'] == 2
        assert res['still_unresolved'] == 0
        assert '1 fixed by Python' in res['summary']
        assert '2 skipped (AI quota)' in res['summary']
    finally:
        set_db_for_tests(None)


def test_smart_recover_endpoints_non_blocking_202_and_cooperative_cancel(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    reset_ops_jobs_for_tests()
    try:
        # Test cooperative cancel directly between items
        ctrl = JobControl('test_cancel')
        ctrl.reset('running')
        seen = []

        def _mock_py_cancel(pdf_path, company=None, **kw):
            seen.append(company.symbol)
            ctrl.request_stop()
            return (
                SimpleNamespace(extraction_status='auto_verified'),
                SimpleNamespace(status='valid', extraction_status='auto_verified'),
            )

        monkeypatch.setattr(sr, 'extract_and_save_pdf', _mock_py_cancel)
        res_cancel = sr.run_smart_recover_waterfall(limit=10, ctrl=ctrl, auto_recompute=False)
        assert res_cancel['cancelled'] is True
        assert res_cancel['processed'] == 1
        assert len(seen) == 1

        # Test HTTP 202 non-blocking endpoints
        def _mock_py_slow(pdf_path, company=None, **kw):
            time.sleep(0.08)
            return (
                SimpleNamespace(extraction_status='auto_verified'),
                SimpleNamespace(status='valid', extraction_status='auto_verified'),
            )

        monkeypatch.setattr(sr, 'extract_and_save_pdf', _mock_py_slow)
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 1, 'failed': 0})

        client = TestClient(create_app())
        t0 = time.monotonic()
        r1 = client.post('/api/extraction/smart-recover?background=true', json={'scope': 'coverage', 'limit': 3})
        r2 = client.post('/api/extraction/smart-retry-single/rep1?background=true')
        r3 = client.post('/api/label-review/reevaluate?background=true', json={'mode': 'python_then_ai', 'limit': 2})
        elapsed = time.monotonic() - t0
        assert r1.status_code == 202
        assert r2.status_code == 202
        assert r3.status_code == 202
        assert elapsed < 0.50

        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            cur = client.get('/api/ops/jobs').json()
            if cur['active_count'] == 0:
                break
            time.sleep(0.04)

        pjs = {p['job_key']: p for p in client.get('/api/ops/jobs').json()['pipeline_jobs']}
        assert pjs['smart_recover_coverage']['state'] == 'completed'
        assert pjs['smart_recover_coverage']['fixed_by_python'] == 3
        assert pjs['smart_retry:rep1']['state'] == 'completed'
        assert pjs['smart_recover_verification']['state'] == 'completed'
    finally:
        set_db_for_tests(None)
