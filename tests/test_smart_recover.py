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


def test_round_robin_even_rotation_across_3_ready_keys(monkeypatch, tmp_path):
    from server.extraction import key_pool as kp

    _setup_db(monkeypatch, tmp_path)
    kp._in_use_key_ids.clear()
    kp._rr_cursor = 0
    try:
        kp.save_ai_control_settings({
            'rotation_mode': 'round_robin',
            'provider_order': ['gemini', 'groq', 'openrouter'],
            'smart_vision_routing': True,
        })
        k1 = kp.add_api_key(provider='groq', label='Groq 1', api_key='gsk_Rotate11111', priority=1)
        k2 = kp.add_api_key(provider='groq', label='Groq 2', api_key='gsk_Rotate22222', priority=1)
        k3 = kp.add_api_key(provider='groq', label='Groq 3', api_key='gsk_Rotate33333', priority=1)

        first_picks = [kp.select_ordered_keys(is_image_only=False)[0]['id'] for _ in range(3)]
        assert first_picks == [k1['id'], k2['id'], k3['id']]
    finally:
        set_db_for_tests(None)


def test_transient_rpm_cooldown_waits_and_recovers_and_stops_on_cancel(monkeypatch, tmp_path):
    import threading
    from datetime import timedelta
    from server.extraction import key_pool as kp
    from server.utils.time_utils import now_sl

    db = _setup_db(monkeypatch, tmp_path)
    try:
        import json as _json
        k1 = kp.add_api_key(provider='groq', label='Groq Short CD', api_key='gsk_ShortCd11111', priority=1)
        cd_ts = (now_sl() + timedelta(seconds=1)).isoformat(timespec='seconds')
        mu = {
            m: {'status': 'rate_limited', 'cooldown_until': cd_ts, 'usage_date': now_sl().strftime('%Y-%m-%d')}
            for m in kp.FREE_MODELS_BY_PROVIDER['groq']
        }
        with transaction(db):
            db.execute(
                "UPDATE api_key_pool SET last_status = 'rate_limited', cooldown_until = ?, model_usage_json = ? WHERE id = ?",
                (cd_ts, _json.dumps(mu), k1['id']),
            )

        monkeypatch.setattr(
            sr,
            'extract_and_save_pdf',
            lambda *a, **kw: (
                SimpleNamespace(extraction_status='needs_review'),
                SimpleNamespace(status='needs_review', extraction_status='needs_review'),
            ),
        )
        attempts = []

        def _mock_ai(rid):
            attempts.append(rid)
            if len(attempts) == 1:
                avail = kp.get_pool_availability(task='tier3', is_image_only=False)
                return {
                    'ok': False,
                    'error': 'no_eligible_api_keys',
                    'requires_vision': False,
                    'pool_availability': avail,
                }
            return {'ok': True, 'after_status': 'auto_verified', 'fields_updated': 2}

        monkeypatch.setattr(sr, 'retry_single_report_tier3', _mock_ai)
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 1, 'failed': 0})

        res = sr.run_smart_recover_waterfall(report_ids=['rep1'], limit=1)
        assert len(attempts) == 2
        assert res['fixed_by_ai'] == 1
        assert res['ai_quota_skipped'] == 0
        assert res['ai_quota_exhausted'] is False

        # Verify interruptible stop aborts cooldown wait immediately
        attempts.clear()
        cd_ts_long = (now_sl() + timedelta(seconds=40)).isoformat(timespec='seconds')
        mu_long = {
            m: {'status': 'rate_limited', 'cooldown_until': cd_ts_long, 'usage_date': now_sl().strftime('%Y-%m-%d')}
            for m in kp.FREE_MODELS_BY_PROVIDER['groq']
        }
        with transaction(db):
            db.execute(
                "UPDATE api_key_pool SET last_status = 'rate_limited', cooldown_until = ?, model_usage_json = ? WHERE id = ?",
                (cd_ts_long, _json.dumps(mu_long), k1['id']),
            )
        ctrl = JobControl('test_cd_cancel')
        ctrl.reset('running')
        t0 = time.monotonic()
        stopper = threading.Timer(0.15, ctrl.request_stop)
        stopper.start()
        try:
            res_cancel = sr.run_smart_recover_waterfall(report_ids=['rep1'], limit=1, ctrl=ctrl)
        finally:
            stopper.cancel()
        assert (time.monotonic() - t0) < 2.0
        assert res_cancel['cancelled'] is True
    finally:
        set_db_for_tests(None)


def test_filter_matched_vision_exhaustion_preserves_text_keys(monkeypatch, tmp_path):
    from server.extraction import key_pool as kp

    db = _setup_db(monkeypatch, tmp_path)
    try:
        g1 = kp.add_api_key(provider='gemini', label='Gem Ex', api_key='AIzaSyVisionEx11111', priority=1)
        q1 = kp.add_api_key(provider='groq', label='Groq Ready', api_key='gsk_TextReady22222', priority=1)
        # Real RPD exhaustion on all 3 vision-capable Gemini models (gemma-3 remains text-only!)
        for vm in ('gemini-3.1-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash'):
            kp.record_key_error(g1['id'], 429, 'Quota exceeded: requests per day (RPD)', model=vm)

        vis_avail = kp.get_pool_availability(task='tier3', is_image_only=True)
        txt_avail = kp.get_pool_availability(task='tier3', is_image_only=False)
        assert vis_avail['eligible_total'] == 1
        assert vis_avail['ready_now'] == 0
        assert vis_avail['rpd_exhausted'] == 3
        assert vis_avail['next_ready_in_sec'] is None
        assert txt_avail['ready_now'] >= 1

        monkeypatch.setattr(
            sr,
            'extract_and_save_pdf',
            lambda *a, **kw: (
                SimpleNamespace(extraction_status='needs_review'),
                SimpleNamespace(status='needs_review', extraction_status='needs_review'),
            ),
        )

        def _mock_ai(rid):
            if rid == 'rep1':
                return {
                    'ok': False,
                    'error': 'no_eligible_api_keys',
                    'requires_vision': True,
                    'pool_availability': vis_avail,
                }
            # rep2 is text-only and succeeds on Groq!
            return {'ok': True, 'after_status': 'auto_verified', 'fields_updated': 1}

        monkeypatch.setattr(sr, 'retry_single_report_tier3', _mock_ai)
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 2, 'failed': 0})

        res = sr.run_smart_recover_waterfall(report_ids=['rep1', 'rep2'], limit=2)
        assert res['ai_quota_skipped'] == 1
        assert res['fixed_by_ai'] == 1
        assert res['ai_quota_exhausted'] is False
        assert 'pool still has ready keys' not in res['summary']
        assert q1['id'] in [k['id'] for k in kp.select_ordered_keys(is_image_only=False)]
    finally:
        set_db_for_tests(None)


def test_model_shift_on_primary_exhaustion_is_immediately_ready(monkeypatch, tmp_path):
    from server.extraction import key_pool as kp

    _setup_db(monkeypatch, tmp_path)
    try:
        free_models = list(kp.FREE_MODELS_BY_PROVIDER['gemini'])
        k1 = kp.add_api_key(provider='gemini', label='Gem Shift', api_key='AIzaSyShiftKey11111', model=free_models[0], priority=1)
        kp.record_key_error(k1['id'], 429, 'Quota exceeded per day (RPD)', model=free_models[0])

        ordered = kp.select_ordered_keys(is_image_only=True)
        assert len(ordered) == 1
        assert ordered[0]['id'] == k1['id']
        assert ordered[0]['model'] == free_models[1]
        avail = kp.get_pool_availability(task='tier3', is_image_only=True)
        assert avail['ready_now'] == 2  # gemini-2.5-flash-lite + gemini-2.5-flash (gemma-3 skipped for vision)
        assert avail['next_ready_in_sec'] is None
    finally:
        set_db_for_tests(None)


def test_custom_batch_limits_10_200_and_all_are_respected(monkeypatch, tmp_path):
    db = _setup_db(monkeypatch, tmp_path)
    try:
        pdf = tmp_path / 'bulk.pdf'
        pdf.write_bytes(b'%PDF-1.4\nbulk\n')
        with transaction(db):
            # Insert 215 extra needs_review reports (total 218 > 200 > 50 > 10)
            for idx in range(215):
                db.execute(
                    """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, created_at)
                       VALUES (?, 'AAA.N0000', ?, 'Q1', 'Group', 'needs_review', 'needs_review', ?, '2026-01-01T00:00:00Z')""",
                    (f'bulk_{idx}', 1800 + idx, str(pdf)),
                )
            # Insert 1 verified report for bucket='complete' test
            db.execute(
                """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, created_at)
                   VALUES ('ver_ok_1', 'BBB.N0000', 2026, 'Annual', 'Group', 'valid', 'auto_verified', ?, '2026-01-01T00:00:00Z')""",
                (str(pdf),),
            )

        assert len(sr._select_waterfall_candidates(limit=10)) == 10
        assert len(sr._select_waterfall_candidates(limit=200)) == 200
        assert len(sr._select_waterfall_candidates(limit=0)) == 218
        assert len(sr._select_waterfall_candidates(limit=None)) == 218
        ver_cands = sr._select_waterfall_candidates(bucket='complete', limit=10, include_verified=True)
        assert [c['id'] for c in ver_cands] == ['ver_ok_1']
    finally:
        set_db_for_tests(None)
