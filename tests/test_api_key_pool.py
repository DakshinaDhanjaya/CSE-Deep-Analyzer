"""Regression tests for API Key Pool restoration, 2D (Key x Model) isolation, telemetry, and routes."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import close_db, create_database, get_db, set_db_for_tests, transaction
from server.extraction import key_pool as kp
from server.services.ops_jobs import reset_ops_jobs_for_tests
import server.services.smart_recover as sr


@pytest.fixture()
def pool_db():
    kp._in_use_key_ids.clear()
    kp._last_key_request_mono.clear()
    kp._rr_cursor = 0
    kp.clear_shift_events_for_tests()
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        kp.clear_shift_events_for_tests()
        set_db_for_tests(None)
        db.close()


def _setup_file_db(monkeypatch, tmp_path: Path, name: str = 'pool_api.db'):
    kp._in_use_key_ids.clear()
    kp._last_key_request_mono.clear()
    kp._rr_cursor = 0
    kp.clear_shift_events_for_tests()
    db_file = tmp_path / name
    set_db_for_tests(None)
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    return get_db()


def test_2d_key_model_rpd_isolation_shifts_before_disabling(pool_db):
    k1 = kp.add_api_key(
        provider='gemini',
        label='Gemini Primary',
        api_key='AIzaSyTestPrimaryKey11111',
        model='gemini-3.1-flash-lite',
        priority=1,
    )
    free_models = list(kp.FREE_MODELS_BY_PROVIDER['gemini'])
    assert len(free_models) >= 2

    # Exhausting Model A shifts Key 1 to Model B while staying enabled & ready
    kp.record_key_error(k1['id'], 429, 'Quota exceeded for metric: requests per day (RPD)', model=free_models[0])
    state = kp.get_api_pool_status()
    item = next(x for x in state['items'] if x['id'] == k1['id'])
    assert item['enabled'] is True
    assert item['last_status'] == 'ready'
    assert item['model'] == free_models[1]
    assert item['auto_rotated_from'] == free_models[0]
    assert any(
        ev['event_type'] == 'model_shift' and ev['from_model'] == free_models[0] and ev['to_model'] == free_models[1]
        for ev in state['recent_shifts']
    )
    ms_map = {m['model']: m for m in item['model_states']}
    assert ms_map[free_models[0]]['status'] == 'quota_exhausted'
    assert item['id'] in [k['id'] for k in kp.select_ordered_keys(is_image_only=False)]

    # Exhaust remaining models -> now the entire key is marked quota_exhausted & disabled
    for mod in free_models[1:]:
        kp.record_key_error(k1['id'], 429, 'Exceeded your current quota (per day)', model=mod)

    after_all = next(x for x in kp.get_api_pool_status()['items'] if x['id'] == k1['id'])
    assert after_all['enabled'] is False
    assert after_all['last_status'] == 'quota_exhausted'
    assert kp.select_ordered_keys(is_image_only=False) == []
    assert any(ev['event_type'] == 'exhausted' for ev in kp.get_recent_shift_events(20))


def test_error_classification_and_cooldown_expiry_recovery(pool_db):
    k_rpm = kp.add_api_key(provider='groq', label='Groq RPM', api_key='gsk_RpmKey111111', priority=1)
    k_503 = kp.add_api_key(provider='groq', label='Groq 503', api_key='gsk_503Key222222', priority=2)
    k_bad = kp.add_api_key(provider='groq', label='Groq Bad', api_key='gsk_BadKey333333', priority=3)

    # RPM 429: stays enabled, short cooldown (20-90s), logs key_shift
    kp.record_key_error(k_rpm['id'], 429, 'Rate limit reached: requests per minute (try again in 15s)', model=k_rpm['model'])
    # Transient 503: stays enabled, short cooldown (~20s)
    kp.record_key_error(k_503['id'], 503, 'HTTP 503 Service Unavailable', model=k_503['model'])
    # Auth failure 401: invalid_key, never selected
    kp.record_key_error(k_bad['id'], 401, 'Invalid API key', model=k_bad['model'])

    items = {x['id']: x for x in kp.get_api_pool_status()['items']}
    assert items[k_rpm['id']]['enabled'] is True
    assert items[k_rpm['id']]['last_status'] == 'rate_limited'
    assert 0 < items[k_rpm['id']]['cooldown_remaining_sec'] <= 95
    assert items[k_503['id']]['enabled'] is True
    assert items[k_503['id']]['last_status'] == 'rate_limited'
    assert 0 < items[k_503['id']]['cooldown_remaining_sec'] <= 25
    assert items[k_bad['id']]['last_status'] == 'invalid_key'

    # Active model on k_rpm & k_503 is cooling down, while sibling Groq models remain ready (2D isolation!)
    assert kp.select_ordered_key_model_slots(is_image_only=False, model=k_rpm['model']) == []
    assert k_bad['id'] not in [x['id'] for x in kp.select_ordered_keys(is_image_only=False)]
    # Exhaust all Groq models on k_rpm & k_503 via cooldown -> now zero slots ready
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat().replace('+00:00', 'Z')
    future = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat().replace('+00:00', 'Z')
    for mod in kp.FREE_MODELS_BY_PROVIDER['groq']:
        kp.record_key_error(k_rpm['id'], 429, 'Rate limit reached: requests per minute (try again in 15s)', model=mod)
        kp.record_key_error(k_503['id'], 503, 'HTTP 503 Service Unavailable', model=mod)
    assert kp.select_ordered_keys(is_image_only=False) == []

    # Expire cooldowns -> RPM & 503 recover automatically; invalid stays excluded
    with transaction(pool_db):
        pool_db.execute(
            'UPDATE api_key_pool SET cooldown_until = ?, model_usage_json = REPLACE(model_usage_json, ?, ?) WHERE id IN (?, ?)',
            (past, future, past, k_rpm['id'], k_503['id']),
        )
        # Clear per-model cooldown timestamps directly
        import json as _json
        for kid in (k_rpm['id'], k_503['id']):
            raw = pool_db.execute('SELECT model_usage_json FROM api_key_pool WHERE id = ?', (kid,)).fetchone()[0]
            mu = _json.loads(raw or '{}')
            for mv in mu.values():
                if mv.get('cooldown_until'):
                    mv['cooldown_until'] = past
            pool_db.execute('UPDATE api_key_pool SET model_usage_json = ? WHERE id = ?', (_json.dumps(mu), kid))
    eligible_ids = [x['id'] for x in kp.select_ordered_keys(is_image_only=False)]
    assert k_rpm['id'] in eligible_ids
    assert k_503['id'] in eligible_ids
    assert k_bad['id'] not in eligible_ids


def test_token_and_request_accounting_split_and_fallback(pool_db):
    g1 = kp.add_api_key(provider='groq', label='Groq Usage', api_key='gsk_UsageKey12345', model='openai/gpt-oss-120b', priority=1)
    kp.record_key_success(
        g1['id'],
        tokens_used=1500,
        model='openai/gpt-oss-120b',
        prompt_tokens=1100,
        output_tokens=400,
    )
    kp.record_key_success(
        g1['id'],
        tokens_used=0,
        model='openai/gpt-oss-20b',
        prompt_tokens=300,
        output_tokens=150,
    )

    pool = kp.get_api_pool_status()
    item = next(x for x in pool['items'] if x['id'] == g1['id'])
    assert item['requests_today'] == 2
    assert item['requests_total'] == 2
    assert item['prompt_tokens_today'] == 1400
    assert item['output_tokens_today'] == 550
    assert item['tokens_today'] == 1950
    assert item['total_tokens'] == 1950

    ms_by_model = {m['model']: m for m in item['model_states']}
    assert ms_by_model['openai/gpt-oss-120b']['prompt_tokens_today'] == 1100
    assert ms_by_model['openai/gpt-oss-120b']['output_tokens_today'] == 400
    assert ms_by_model['openai/gpt-oss-20b']['tokens_today'] == 450

    summary = pool['summary']
    assert summary['requests_today'] == 2
    assert summary['prompt_tokens_today'] == 1400
    assert summary['output_tokens_today'] == 550
    assert summary['total_tokens_today'] == 1950
    assert summary['next_active']['id'] == g1['id']
    assert len(pool['per_model_summary']) == 2

    # extract_token_usage fallback when provider omits usage metadata
    p, o, t = kp.extract_token_usage({}, 'groq', fallback_prompt_chars=400, fallback_output_chars=80)
    assert p == 100 and o == 20 and t == 120


def test_reenable_all_and_background_verify_routes(monkeypatch, tmp_path):
    _setup_file_db(monkeypatch, tmp_path, 'pool_routes.db')
    reset_ops_jobs_for_tests()
    monkeypatch.setattr(kp, 'bootstrap_keys_from_env', lambda: 0)
    try:
        k_ex = kp.add_api_key(provider='gemini', label='Gem Ex', api_key='AIzaSySecretExKey11111', priority=1)
        k_bad = kp.add_api_key(provider='groq', label='Groq Bad', api_key='gsk_SecretBadKey22222', priority=2)
        for mod in kp.FREE_MODELS_BY_PROVIDER['gemini']:
            kp.record_key_error(k_ex['id'], 429, 'Quota exceeded per day', model=mod)
        kp.record_key_error(k_bad['id'], 401, 'Invalid API key', model=k_bad['model'])

        client = TestClient(create_app())

        # GET returns full pool telemetry without exposing raw secrets
        r_get = client.get('/api/extraction/ai-keys')
        assert r_get.status_code == 200
        body = r_get.json()
        assert 'summary' in body and 'per_model_summary' in body and 'recent_shifts' in body
        assert 'AIzaSySecretExKey11111' not in r_get.text
        assert 'gsk_SecretBadKey22222' not in r_get.text

        # Re-enable All (include_invalid=False) restores k_ex & keeps k_bad invalid
        r_re = client.post('/api/extraction/ai-keys/reenable-all', json={'include_invalid': False})
        assert r_re.status_code == 200
        re_data = r_re.json()
        assert re_data['reenabled_keys'] == 1
        assert re_data['cleared_model_cooldowns'] >= 1
        by_id = {x['id']: x for x in re_data['items']}
        assert by_id[k_ex['id']]['enabled'] is True
        assert by_id[k_ex['id']]['last_status'] == 'ready'
        assert by_id[k_bad['id']]['last_status'] == 'invalid_key'

        # Re-enable All (include_invalid=True) clears invalid key too
        r_re_all = client.post('/api/extraction/ai-keys/reenable-all', json={'include_invalid': True})
        assert r_re_all.status_code == 200
        assert next(x for x in r_re_all.json()['items'] if x['id'] == k_bad['id'])['last_status'] == 'ready'

        # Background verify-all returns 202 and completes non-blocking via ops_jobs
        def _fake_probe(tgt):
            if tgt['id'] == k_bad['id']:
                return {
                    'id': tgt['id'],
                    'provider': tgt['provider'],
                    'model': tgt['model'],
                    'ok': False,
                    'status_code': 401,
                    'error': 'Invalid API key',
                    'headers': {},
                    'latency_ms': 42,
                }
            return {
                'id': tgt['id'],
                'provider': tgt['provider'],
                'model': tgt['model'],
                'ok': True,
                'status_code': 200,
                'tokens_used': 5,
                'headers': {},
                'latency_ms': 88,
            }

        with patch.object(kp, '_probe_key_http', side_effect=_fake_probe):
            r_ver = client.post('/api/extraction/ai-keys/verify-all?background=true', json={'include_manual': True})
            assert r_ver.status_code == 202
            assert r_ver.json()['job_key'] == 'verify_all_keys'

            deadline = time.time() + 5.0
            snap = None
            while time.time() < deadline:
                st = client.get('/api/ops/jobs').json()
                snap = next((j for j in st.get('pipeline_jobs', []) if j['job_key'] == 'verify_all_keys'), None)
                if snap and not snap['running']:
                    break
                time.sleep(0.05)

            assert snap is not None and snap['state'] == 'completed'
            assert snap['processed'] == 2 and snap['total'] == 2
            final_items = {x['id']: x for x in client.get('/api/extraction/ai-pool/status').json()['items']}
            assert final_items[k_ex['id']]['last_status'] == 'ready'
            assert isinstance(final_items[k_ex['id']]['last_latency_ms'], int)
            assert final_items[k_ex['id']]['last_latency_ms'] >= 0
            assert final_items[k_bad['id']]['last_status'] == 'invalid_key'
    finally:
        reset_ops_jobs_for_tests()
        set_db_for_tests(None)
        close_db()


def test_smart_recover_does_not_abort_ai_when_pool_still_has_ready_keys(monkeypatch, tmp_path):
    db = _setup_file_db(monkeypatch, tmp_path, 'smart_recover_pool.db')
    monkeypatch.setattr(kp, 'bootstrap_keys_from_env', lambda: 0)
    monkeypatch.setattr(sr, 'get_settings', lambda: SimpleNamespace(offline_mode=False))
    try:
        p1 = tmp_path / 'a.pdf'
        p2 = tmp_path / 'b.pdf'
        p1.write_bytes(b'%PDF-1.4\ntest\n')
        p2.write_bytes(b'%PDF-1.4\ntest\n')
        with transaction(db):
            db.execute("INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('AAA.N0000', 'Alpha', 'Banks', 1)")
            db.execute("INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('BBB.N0000', 'Beta', 'Materials', 0)")
            db.execute(
                """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, created_at)
                   VALUES ('r1', 'AAA.N0000', 2025, 'Annual', 'Group', 'needs_review', 'needs_review', ?, '2026-01-01T00:00:00Z')""",
                (str(p1),),
            )
            db.execute(
                """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, created_at)
                   VALUES ('r2', 'BBB.N0000', 2025, 'Annual', 'Group', 'needs_review', 'needs_review', ?, '2026-01-01T00:00:00Z')""",
                (str(p2),),
            )

        # Two healthy keys exist -> single-key 429 on r1 MUST still allow AI attempt on r2!
        kp.add_api_key(provider='gemini', label='Gem 1', api_key='AIzaSyPoolTestKey11111', priority=1)
        kp.add_api_key(provider='gemini', label='Gem 2', api_key='AIzaSyPoolTestKey22222', priority=2)

        monkeypatch.setattr(
            sr,
            'extract_and_save_pdf',
            lambda *a, **kw: (
                SimpleNamespace(extraction_status='needs_review'),
                SimpleNamespace(status='needs_review', extraction_status='needs_review'),
            ),
        )
        ai_seen = []

        def _mock_ai(rid):
            ai_seen.append(rid)
            if rid == 'r1':
                return {'ok': False, 'error': 'HTTP 429 rate limit on key 1'}
            return {'ok': True, 'after_status': 'auto_verified', 'fields_updated': 2}

        monkeypatch.setattr(sr, 'retry_single_report_tier3', _mock_ai)
        monkeypatch.setattr(sr, 'recompute_all_scores', lambda: {'count': 2, 'failed': 0})

        res = sr.run_smart_recover_waterfall(report_ids=['r1', 'r2'], limit=5)
        assert ai_seen == ['r1', 'r2']
        assert res['ai_quota_exhausted'] is False
        assert res['fixed_by_ai'] == 1
        assert res['still_unresolved'] == 1
        assert res['ai_quota_skipped'] == 0
    finally:
        set_db_for_tests(None)
        close_db()
