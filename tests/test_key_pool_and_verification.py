from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pytest
from server.db.connection import create_database, set_db_for_tests
from server.extraction.key_pool import (
    add_api_key,
    bootstrap_keys_from_env,
    fetch_live_models_for_key,
    list_api_keys_masked,
    record_key_error,
    record_key_success,
    save_ai_control_settings,
    select_ordered_keys,
    test_api_key as run_key_test,
    update_api_key,
)
from server.extraction.tier3_ai import _extract_json_object
from server.services.tier3_backfill import get_verification_summary


@pytest.fixture()
def memory_db():
    from server.extraction import key_pool as _kp
    _kp._in_use_key_ids.clear()
    _kp._last_key_request_mono.clear()
    _kp._rr_cursor = 0
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def test_multi_key_rotation_on_429_and_masked_serialization(memory_db):
    save_ai_control_settings({
        'provider_order': ['gemini', 'groq', 'openrouter'],
        'rotation_mode': 'exhaust_first',
        'smart_vision_routing': False,
    })
    k1 = add_api_key(provider='gemini', label='Gemini #1', api_key='AIzaSySecretKeyOne1111', priority=1)
    k2 = add_api_key(provider='gemini', label='Gemini #2', api_key='AIzaSySecretKeyTwo2222', priority=2)
    k3 = add_api_key(provider='groq', label='Groq #1', api_key='gsk_SecretGroqKey3333', priority=1)

    masked = list_api_keys_masked()
    assert len(masked) == 3
    for item in masked:
        assert 'api_key' not in item
        assert '****' in item['masked_key']

    ordered = select_ordered_keys(is_image_only=False)
    assert [k['label'] for k in ordered] == ['Gemini #1', 'Gemini #2', 'Groq #1']

    record_key_error(k1['id'], 429, '429 Too Many Requests')
    ordered_after_1 = select_ordered_keys(is_image_only=False)
    # Primary Model 1 on Gemini #2 is picked FIRST; Gemini #1 remains eligible via its fallback Model 2!
    assert ordered_after_1[0]['label'] == 'Gemini #2'
    assert ordered_after_1[0]['model'] == 'gemini-3.1-flash-lite'
    gem1_fb = next(k for k in ordered_after_1 if k['label'] == 'Gemini #1')
    assert gem1_fb['model'] != 'gemini-3.1-flash-lite'

    record_key_error(k2['id'], 429, 'RESOURCE_EXHAUSTED')
    # 2D (Key x Model) isolation shifts Gemini #2 to its next free model instead of disabling immediately
    k2_shifted = next(x for x in list_api_keys_masked() if x['id'] == k2['id'])
    assert k2_shifted['enabled'] is True
    assert k2_shifted['auto_rotated_from'] == 'gemini-3.1-flash-lite'
    for _ in range(5):
        cur_k2 = next(x for x in list_api_keys_masked() if x['id'] == k2['id'])
        if not cur_k2['enabled']:
            break
        record_key_error(k2['id'], 429, 'RESOURCE_EXHAUSTED')
    ordered_after_2 = select_ordered_keys(is_image_only=False)
    # Gemini #1 still has fallback models ready (2D isolation); cooling down all models on Gemini #1 moves to Groq #1
    assert ordered_after_2[0]['label'] == 'Gemini #1' and ordered_after_2[0]['model'] != 'gemini-3.1-flash-lite'
    for mod in ('gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemma-3-27b-it'):
        record_key_error(k1['id'], 429, '429 Too Many Requests', model=mod)
    assert [k['label'] for k in select_ordered_keys(is_image_only=False)] == ['Groq #1']

    record_key_error(k3['id'], 401, 'Invalid API key')
    assert select_ordered_keys(is_image_only=False) == []
    after_invalid = {x['id']: x for x in list_api_keys_masked()}
    assert after_invalid[k1['id']]['last_status'] == 'rate_limited'
    assert after_invalid[k3['id']]['last_status'] == 'invalid_key'


def test_groq_header_tracking_and_daily_counter_reset(memory_db):
    g1 = add_api_key(provider='groq', label='Groq Header Test', api_key='gsk_HeaderTestKey9999', priority=1)
    record_key_success(
        g1['id'],
        tokens_used=1250,
        headers={
            'x-ratelimit-remaining-requests': '980',
            'x-ratelimit-remaining-tokens': '490000',
            'x-ratelimit-limit-requests': '1000',
            'x-ratelimit-limit-tokens': '500000',
        },
    )
    row = next(x for x in list_api_keys_masked() if x['id'] == g1['id'])
    assert row['requests_today'] == 1
    assert row['tokens_today'] == 1250
    assert row['remaining_requests_header'] == 980
    assert row['limit_requests_header'] == 1000

    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y-%m-%d')
    memory_db.execute(
        "UPDATE api_key_pool SET usage_date = ?, last_status = 'rate_limited', cooldown_until = '2099-01-01T00:00:00Z' WHERE id = ?",
        (yesterday, g1['id']),
    )
    memory_db.commit()

    reset_row = next(x for x in list_api_keys_masked() if x['id'] == g1['id'])
    assert reset_row['requests_today'] == 0
    assert reset_row['tokens_today'] == 0
    assert reset_row['remaining_requests_header'] is None
    assert reset_row['last_status'] == 'ready'


def test_verification_summary_three_tier_partition(memory_db):
    memory_db.execute(
        "INSERT INTO companies (symbol, name, sector) VALUES (?, ?, ?)",
        ('TEST.N0000', 'Test PLC', 'Materials'),
    )

    now = '2026-12-14T00:00:00Z'
    memory_db.execute(
        """
        INSERT INTO reports (
            symbol, fiscal_year, period, level, pdf_path, extraction_status,
            revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow, created_at
        ) VALUES ('TEST.N0000', 2026, 'Annual', 'Group', 'p1.pdf', 'auto_verified', 100, 20, 15, 1.5, 500, 300, 200, 25, ?)
        """,
        (now,),
    )
    memory_db.execute(
        """
        INSERT INTO reports (
            symbol, fiscal_year, period, level, pdf_path, extraction_status,
            revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow, created_at
        ) VALUES ('TEST.N0000', 2026, 'Q1', 'Group', 'p2.pdf', 'auto_verified', 30, NULL, NULL, 0.3, 500, NULL, NULL, NULL, ?)
        """,
        (now,),
    )
    memory_db.execute(
        """
        INSERT INTO reports (
            symbol, fiscal_year, period, level, pdf_path, extraction_status,
            revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow, created_at
        ) VALUES ('TEST.N0000', 2025, 'Annual', 'Group', 'p3.pdf', 'needs_review', 90, 18, 12, 1.2, 480, 280, 200, 20, ?)
        """,
        (now,),
    )
    memory_db.execute(
        """
        INSERT INTO reports (
            symbol, fiscal_year, period, level, pdf_path, extraction_status,
            revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow, created_at
        ) VALUES ('TEST.N0000', 2025, 'Q2', 'Group', 'p4.pdf', 'needs_review', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, ?)
        """,
        (now,),
    )
    memory_db.commit()

    summary = get_verification_summary()
    assert summary['total_reports'] == 4
    assert summary['complete']['count'] == 2
    assert summary['partial']['count'] == 1
    assert summary['unverified']['count'] == 1
    assert (
        summary['complete']['count'] + summary['partial']['count'] + summary['unverified']['count']
        == summary['total_reports']
    )


def test_gemini_aq_key_header_transient_error_and_placeholder_skip(memory_db):
    with patch(
        'server.extraction.key_pool._read_dotenv_env',
        return_value={'GEMINI_API_KEY': 'your_gemini_key_here', 'GROQ_API_KEY': 'paste_groq_key'},
    ):
        assert bootstrap_keys_from_env() == 0

    aq = add_api_key(provider='gemini', label='Gemini AQ', api_key='AQ.Ab8RN6TestKeyValue1234', priority=1)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {}
    mock_resp.json.return_value = {'usageMetadata': {'totalTokenCount': 7}}

    with patch('server.extraction.key_pool.requests.post', return_value=mock_resp) as post_mock:
        res = run_key_test(aq['id'])
        assert res['ok'] is True
        called_url = post_mock.call_args.args[0]
        called_headers = post_mock.call_args.kwargs['headers']
        assert '?key=' not in called_url
        assert 'Authorization' not in called_headers
        assert called_headers['x-goog-api-key'] == 'AQ.Ab8RN6TestKeyValue1234'

    record_key_error(aq['id'], 503, 'HTTP 503: Service Unavailable')
    past = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat().replace('+00:00', 'Z')
    memory_db.execute('UPDATE api_key_pool SET cooldown_until = ? WHERE id = ?', (past, aq['id']))
    memory_db.commit()
    eligible = select_ordered_keys(is_image_only=False)
    assert [k['id'] for k in eligible] == [aq['id']]


def test_deprecated_model_migration_live_models_and_thinking_json_strip(memory_db):
    old_g = add_api_key(
        provider='gemini',
        label='Old Gemini',
        api_key='AQ.Ab8RN6OldGeminiKey1234',
        model='gemini-1.5-flash',
    )
    old_q = add_api_key(
        provider='groq',
        label='Old Groq',
        api_key='gsk_OldGroqKey1234',
        model='llama-3.3-70b-versatile',
    )
    record_key_error(old_g['id'], 404, 'Model not found')
    record_key_error(old_q['id'], 400, 'Model decommissioned')

    migrated = {x['id']: x for x in list_api_keys_masked()}
    assert migrated[old_g['id']]['model'] == 'gemini-3.1-flash-lite'
    assert migrated[old_g['id']]['last_status'] == 'ready'
    assert migrated[old_g['id']]['last_error'] is None
    assert migrated[old_q['id']]['model'] == 'openai/gpt-oss-120b'
    assert migrated[old_q['id']]['last_status'] == 'ready'

    updated = update_api_key(old_q['id'], {'model': 'openai/gpt-oss-20b'})
    assert updated['model'] == 'openai/gpt-oss-20b'

    mock_get = MagicMock()
    mock_get.status_code = 200
    mock_get.json.return_value = {
        'models': [
            {'name': 'models/gemini-2.5-flash-lite', 'supportedGenerationMethods': ['generateContent']},
            {'name': 'models/embedding-001', 'supportedGenerationMethods': ['embedContent']},
        ]
    }
    with patch('server.extraction.key_pool.requests.get', return_value=mock_get) as get_mock:
        live = fetch_live_models_for_key(old_g['id'])
        assert live['ok'] is True
        assert live['models'] == ['gemini-2.5-flash-lite']
        assert get_mock.call_args.kwargs['headers']['x-goog-api-key'] == 'AQ.Ab8RN6OldGeminiKey1234'

    parsed = _extract_json_object('<think>reasoning tokens</think>\n```json\n{"reporting_level": "Group"}\n```')
    assert parsed == {'reporting_level': 'Group'}


def test_groq_proactive_tpm_pacing_and_gemini_503_cooldown(memory_db):
    from server.extraction.key_pool import get_soonest_cooldown_info
    from server.services.tier3_backfill import _wait_for_cooldown_if_recoverable

    g1 = add_api_key(provider='groq', label='Groq Pacing', api_key='gsk_PacingKey1234', priority=1)
    record_key_success(
        g1['id'],
        tokens_used=2500,
        headers={
            'x-ratelimit-remaining-requests': '990',
            'x-ratelimit-remaining-tokens': '2100',
            'x-ratelimit-reset-tokens': '18.5s',
        },
    )
    row = next(x for x in list_api_keys_masked() if x['id'] == g1['id'])
    assert row['last_status'] == 'rate_limited'
    assert row['cooldown_until'] is not None
    cd = get_soonest_cooldown_info()
    assert cd is not None
    assert cd['wait_seconds'] <= 25

    gem = add_api_key(provider='gemini', label='Gemini 503', api_key='AQ.Ab8RN6Test503Key1234', priority=1)
    record_key_error(gem['id'], 503, 'HTTP 503: UNAVAILABLE high demand')
    gem_row = next(x for x in list_api_keys_masked() if x['id'] == gem['id'])
    assert gem_row['last_status'] == 'rate_limited'

    memory_db.execute("UPDATE api_key_pool SET cooldown_until = ? WHERE id = ?", (
        (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat().replace('+00:00', 'Z'),
        g1['id'],
    ))
    memory_db.execute("UPDATE api_key_pool SET cooldown_until = ? WHERE id = ?", (
        (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat().replace('+00:00', 'Z'),
        gem['id'],
    ))
    memory_db.commit()
    with patch('server.services.tier3_backfill.time.sleep'):
        assert _wait_for_cooldown_if_recoverable() is True


def test_gemini_503_same_key_backup_model_fallback(memory_db):
    from server.extraction.tier3_ai import extract_with_tier3_ai

    add_api_key(
        provider='gemini',
        label='Gemini Failover',
        api_key='AQ.Ab8RN6Failover1234',
        model='gemini-2.5-flash-lite',
        priority=1,
    )
    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }
    calls = []

    def fake_call_gemini(secret, model_name, prompt, page_images=None):
        calls.append(model_name)
        if model_name == 'gemini-2.5-flash-lite':
            err = RuntimeError('HTTP 503: UNAVAILABLE')
            setattr(err, 'status_code', 503)
            raise err
        from server.extraction.tier3_ai import Tier3ExtractionPayload
        return Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3), 120, {}

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_gemini', side_effect=fake_call_gemini):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert calls == ['gemini-2.5-flash-lite', 'gemini-3.1-flash-lite']
        assert meta['provider'] == 'gemini:gemini-3.1-flash-lite'


def test_tier3_backfill_endpoint_transitions_state_and_explains_empty_queue(tmp_path, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.connection import close_db

    set_db_for_tests(None)
    monkeypatch.setenv('CSE_DB_PATH', str(tmp_path / 'tier3_ep.db'))
    try:
        add_api_key(provider='groq', label='Groq Live', api_key='gsk_LiveTest1234', priority=1)
        client = TestClient(create_app())
        resp = client.post('/api/extraction/tier3-backfill?limit=5&target=partial_first')
        assert resp.status_code == 200
        body = resp.json()
        assert body['started'] is True
        assert body['status']['state'] in ('running', 'completed')

        for _ in range(40):
            st = client.get('/api/extraction/tier3-backfill/status').json()
            if not st['running']:
                break
            time.sleep(0.05)

        final_st = client.get('/api/extraction/tier3-backfill/status').json()
        assert final_st['running'] is False
        assert final_st['state'] == 'completed'
        assert '0 eligible PDFs' in (final_st['last_error'] or '')
    finally:
        close_db()


def test_read_timeout_short_cooldown_and_threadsafe_round_robin(memory_db):
    save_ai_control_settings({'rotation_mode': 'round_robin', 'concurrency': 4})
    assert save_ai_control_settings({})['concurrency'] == 4

    k1 = add_api_key(provider='gemini', label='Gem RR #1', api_key='AQ.Ab8RN6RR1111', priority=1)
    k2 = add_api_key(provider='gemini', label='Gem RR #2', api_key='AQ.Ab8RN6RR2222', priority=1)
    k3 = add_api_key(provider='gemini', label='Gem RR #3', api_key='AQ.Ab8RN6RR3333', priority=1)

    first_ids = [select_ordered_keys(is_image_only=False)[0]['id'] for _ in range(3)]
    assert len(set(first_ids)) == 3
    assert set(first_ids) == {k1['id'], k2['id'], k3['id']}

    record_key_error(k1['id'], None, 'HTTPSConnectionPool: Read timed out. (read timeout=60)')
    row = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    assert row['last_status'] == 'error'
    assert row['cooldown_until'] is not None


def test_parallel_backfill_executes_concurrently_and_recomputes_once(memory_db, tmp_path):
    import threading
    from server.extraction.tier3_ai import Tier3ExtractionPayload
    from server.services.tier3_backfill import run_tier3_ai_backfill

    save_ai_control_settings({'rotation_mode': 'round_robin', 'concurrency': 3})
    add_api_key(provider='gemini', label='Gem P1', api_key='AQ.Ab8RN6P1111', priority=1)
    add_api_key(provider='gemini', label='Gem P2', api_key='AQ.Ab8RN6P2222', priority=1)
    add_api_key(provider='gemini', label='Gem P3', api_key='AQ.Ab8RN6P3333', priority=1)

    memory_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('PAR1.N0000', 'Parallel PLC', 'Materials')")
    now = '2026-12-14T00:00:00Z'
    for idx, per in enumerate(('Q1', 'Q2', 'Q3'), 1):
        pfile = tmp_path / f'par_{idx}.pdf'
        pfile.write_bytes(b'%PDF-1.4\n')
        memory_db.execute(
            """
            INSERT INTO reports (
                id, symbol, fiscal_year, period, level, pdf_path, extraction_status, created_at
            ) VALUES (?, 'PAR1.N0000', 2026, ?, 'Group', ?, 'needs_review', ?)
            """,
            (f'par-rep-{idx}', per, str(pfile), now),
        )
    memory_db.commit()

    thread_ids = set()

    def fake_extract(pdf_path, symbol, fiscal_year, period, **kwargs):
        thread_ids.add(threading.get_ident())
        return Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3), {
            'provider': 'gemini:gemini-2.5-flash-lite',
            'key_label': 'Gem P1',
            'context': {'page_texts': {}, 'combined_text': '', 'is_image_only': False},
        }

    with patch('server.services.tier3_backfill.extract_with_tier3_ai', side_effect=fake_extract), \
         patch('server.services.tier3_backfill.verify_and_persist_tier3', return_value=(True, 'auto_verified', 'id')), \
         patch('server.services.tier3_backfill.recompute_all_scores') as recompute_mock:
        st = run_tier3_ai_backfill(limit=3, target='all_needs_review', recompute=True)
        assert st['processed'] == 3
        assert st['upgraded'] == 3
        assert st['state'] == 'completed'
        assert st['completion_pct'] == 100.0
        assert st['eta_seconds'] == 0
        assert recompute_mock.call_count == 1


def test_telemetry_completion_pct_eta_and_pause_exclusion(memory_db):
    from server.services import tier3_backfill as tb

    with tb._tier3_lock:
        tb._reset_telemetry_locked('2026-12-14T00:00:00Z')
        tb._started_mono = 100.0
        tb._ended_mono = None
        tb._paused_accum_sec = 0.0
        tb._pause_started_mono = None
        tb._completion_times = []
        tb._tier3_status.update({'running': True, 'paused': False, 'processed': 0, 'total': 10, 'active_workers': 4})

    with patch('server.services.tier3_backfill.time.monotonic', return_value=110.0):
        st0 = tb.get_tier3_backfill_status()
        assert st0['completion_pct'] == 0.0
        assert st0['eta_seconds'] is None
        assert st0['pdfs_per_min'] == 0.0
        assert st0['active_workers'] == 4

    with tb._tier3_lock:
        tb._tier3_status['processed'] = 5
        tb._paused_accum_sec = 30.0
    with patch('server.services.tier3_backfill.time.monotonic', return_value=140.0):
        st5 = tb.get_tier3_backfill_status()
        assert st5['elapsed_seconds'] == 10
        assert st5['completion_pct'] == 50.0
        assert st5['pdfs_per_min'] == 30.0
        assert st5['eta_seconds'] == 10

    with tb._tier3_lock:
        tb._tier3_status['running'] = False
        tb._tier3_status['processed'] = 0


def test_hard_quota_auto_disable_failover_and_reenable(memory_db):
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai

    save_ai_control_settings({'provider_order': ['gemini', 'groq', 'openrouter'], 'smart_vision_routing': False})
    k1 = add_api_key(provider='gemini', label='Gem Daily', api_key='AQ.Ab8RN6Daily1111', model='gemini-2.5-flash-lite', priority=1)
    k2 = add_api_key(provider='gemini', label='Gem Backup', api_key='AQ.Ab8RN6Backup2222', model='gemini-2.5-flash-lite', priority=2)
    k_tpm = add_api_key(provider='groq', label='Groq TPM', api_key='gsk_TpmOnly3333', priority=1)

    record_key_error(k_tpm['id'], 429, 'Rate limit reached for tokens per minute (TPM). Please try again in 12s.')
    tpm_row = next(x for x in list_api_keys_masked() if x['id'] == k_tpm['id'])
    assert tpm_row['enabled'] is True
    assert tpm_row['last_status'] == 'rate_limited'

    fake_ctx = {'pages': [0], 'page_texts': {0: 'Revenue 100'}, 'combined_text': 'Revenue 100', 'is_image_only': False, 'page_images': {}, 'located': None}

    def fake_gem(secret, model_name, prompt, page_images=None):
        if secret == 'AQ.Ab8RN6Daily1111':
            err = RuntimeError('HTTP 429: You exceeded your current quota, please check your plan and billing details.')
            setattr(err, 'status_code', 429)
            raise err
        return Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3), 80, {}

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_gemini', side_effect=fake_gem):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'FAIL.N0000', 2026, 'Q1')
        assert payload is not None
        assert meta['key_id'] == k2['id']

    k1_row = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    assert k1_row['enabled'] is False
    assert k1_row['last_status'] == 'quota_exhausted'

    client = TestClient(create_app())
    re_res = client.post('/api/ai/keys/reenable-exhausted')
    assert re_res.status_code == 200
    assert re_res.json()['reenabled'] == 1
    k1_after = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    assert k1_after['enabled'] is True
    assert k1_after['last_status'] == 'ready'


def test_key_deletion_cleanup_and_persistent_error_logs(memory_db):
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.services.error_logger import log_system_error, resolve_report_errors

    k1 = add_api_key(provider='groq', label='Delete Me', api_key='gsk_Del1111', priority=1)
    k2 = add_api_key(provider='groq', label='Disabled Me', api_key='gsk_Dis2222', priority=2)
    update_api_key(k2['id'], {'enabled': False})

    log_id = log_system_error(
        source='tier3_backfill',
        stage='gate_check',
        ticker='ERR.N0000',
        report_id='rep-err-1',
        period_label='2026 Q1',
        provider='groq',
        key_label='Delete Me',
        model='openai/gpt-oss-120b',
        error_message='ai_gate_failed:missing_required(operating_cash_flow)',
    )
    assert log_id is not None

    client = TestClient(create_app())
    del_res = client.delete(f'/api/ai/keys/{k1["id"]}')
    assert del_res.status_code == 200
    assert del_res.json()['deleted'] is True

    clean_res = client.delete('/api/ai/keys/cleanup-disabled')
    assert clean_res.status_code == 200
    assert clean_res.json()['deleted'] == 1

    logs_res = client.get('/api/system/error-logs?unresolved_only=true&error_type=missing_required')
    assert logs_res.status_code == 200
    assert len(logs_res.json()['items']) == 1
    assert logs_res.json()['summary_by_type']['missing_required'] == 1

    exp_res = client.get('/api/system/error-logs/export?format=json')
    assert exp_res.status_code == 200
    assert 'missing_required' in exp_res.text

    assert resolve_report_errors('rep-err-1', 'tier3_backfill') == 1
    logs_after = client.get('/api/system/error-logs?unresolved_only=true').json()
    assert logs_after['total_unresolved'] == 0

    clr_res = client.delete('/api/system/error-logs/clear?resolved_only=true')
    assert clr_res.status_code == 200
    assert clr_res.json()['deleted'] >= 1


def test_openrouter_deprecated_free_slug_migration_fetch_filter_and_404_fallback(memory_db):
    from unittest.mock import MagicMock, patch
    from server.extraction.key_pool import save_ai_control_settings
    from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai

    old_or = add_api_key(
        provider='openrouter',
        label='Legacy OpenRouter',
        api_key='sk-or-v1-test1234',
        model='meta-llama/llama-3.3-70b-instruct:free',
        priority=1,
    )
    record_key_error(old_or['id'], 404, 'This model is unavailable for free')
    migrated_or = next(x for x in list_api_keys_masked() if x['id'] == old_or['id'])
    assert migrated_or['model'] == 'openrouter/free'
    assert migrated_or['last_status'] == 'ready'

    mock_get = MagicMock()
    mock_get.status_code = 200
    mock_get.json.return_value = {
        'data': [
            {'id': 'openai/gpt-4o', 'pricing': {'prompt': '0.000005', 'completion': '0.000015'}},
            {'id': 'google/gemma-4-31b-it:free', 'pricing': {'prompt': '0', 'completion': '0'}},
            {'id': 'openrouter/free', 'pricing': {'prompt': '0', 'completion': '0'}},
        ]
    }
    with patch('server.extraction.key_pool.requests.get', return_value=mock_get):
        live = fetch_live_models_for_key(old_or['id'])
        assert live['ok'] is True
        assert live['models'][0] == 'openrouter/free'
        assert 'google/gemma-4-31b-it:free' in live['models']
        assert 'openai/gpt-4o' not in live['models']

    save_ai_control_settings({'provider_order': ['openrouter', 'groq', 'gemini'], 'smart_vision_routing': False})
    memory_db.execute(
        'UPDATE api_key_pool SET model = ? WHERE id = ?',
        ('some/retired-custom-model:free', old_or['id']),
    )
    memory_db.commit()

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }
    or_calls = []

    def fake_openai_compat(endpoint, secret, model_name, prompt, extra_headers=None):
        or_calls.append(model_name)
        if model_name == 'some/retired-custom-model:free':
            err = RuntimeError('HTTP 404: This model is unavailable for free')
            setattr(err, 'status_code', 404)
            raise err
        return Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3), 90, {}

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=fake_openai_compat):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert or_calls == ['some/retired-custom-model:free', 'openrouter/free']
        assert meta['provider'] == 'openrouter:openrouter/free'


def test_duplicate_key_409_auto_naming_intra_key_rotation_and_rpd_calibration(memory_db):
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.extraction.key_pool import DuplicateApiKeyError, save_ai_control_settings
    from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai

    k1 = add_api_key(provider='auto', label='', api_key='AIzaSyAutoDetectOne123', priority=1)
    assert k1['provider'] == 'gemini'
    assert k1['label'] == 'Gemini Key #1'
    assert k1['daily_request_limit'] == 1000

    k2 = add_api_key(provider='gemini', label='', api_key='AIzaSyAutoDetectTwo456', priority=2)
    assert k2['label'] == 'Gemini Key #2'

    try:
        add_api_key(provider='gemini', label='Dup', api_key='  AIzaSyAutoDetectOne123  ')
        raise AssertionError('Expected DuplicateApiKeyError')
    except DuplicateApiKeyError as exc:
        assert 'Gemini Key #1' in str(exc)

    client = TestClient(create_app())
    res_dup = client.post(
        '/api/extraction/ai-keys',
        json={'provider': 'gemini', 'label': '', 'api_key': 'AIzaSyAutoDetectOne123'},
    )
    assert res_dup.status_code == 409
    assert 'Gemini Key #1' in res_dup.json()['error']

    save_ai_control_settings({'provider_order': ['gemini', 'groq', 'openrouter'], 'smart_vision_routing': False})
    memory_db.execute('UPDATE api_key_pool SET enabled = 0 WHERE id = ?', (k2['id'],))
    memory_db.commit()

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }
    gem_calls = []

    def fake_gem_rotate(secret, model_name, prompt, page_images=None):
        gem_calls.append(model_name)
        if model_name == 'gemini-3.1-flash-lite':
            err = RuntimeError('HTTP 429: RESOURCE_EXHAUSTED quota exceeded')
            setattr(err, 'status_code', 429)
            raise err
        return (
            Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3),
            110,
            {'x-ratelimit-limit-requests-day': '1000'},
        )

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_gemini', side_effect=fake_gem_rotate):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert gem_calls == ['gemini-3.1-flash-lite', 'gemini-2.5-flash-lite']
        assert meta['provider'] == 'gemini:gemini-2.5-flash-lite'

    k1_after = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    assert k1_after['enabled'] is True
    assert k1_after['model'] == 'gemini-2.5-flash-lite'
    assert k1_after['auto_rotated_from'] == 'gemini-3.1-flash-lite'
    assert k1_after['daily_request_limit'] == 1000

    record_key_success(k1['id'], tokens_used=50, headers={})
    memory_db.execute('UPDATE api_key_pool SET requests_today = 1001 WHERE id = ?', (k1['id'],))
    memory_db.commit()
    record_key_success(k1['id'], tokens_used=50, headers={})
    k1_expanded = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    # Without a live header, daily_request_limit stays honest at provider/model limit (never fabricated upward!)
    assert k1_expanded['daily_request_limit'] == 1000
    assert k1_expanded['limit_source'] == 'header'


def test_bulk_enable_and_verify_all_keys_parallel_summary_and_manual_preservation(memory_db):
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.extraction.key_pool import enable_and_verify_all_keys

    k_auto = add_api_key(
        provider='gemini',
        label='Auto Exhausted Gemini',
        api_key='AIzaSyAutoExhaustedKey0001',
        model='gemini-2.5-flash',
    )
    memory_db.execute(
        "UPDATE api_key_pool SET auto_rotated_from = 'gemini-2.5-flash-lite' WHERE id = ?",
        (k_auto['id'],),
    )
    memory_db.commit()
    record_key_error(
        k_auto['id'],
        429,
        'You exceeded your current quota, please check your plan and billing details.',
    )

    k_manual = add_api_key(
        provider='openrouter',
        label='Manual Disabled OR',
        api_key='sk-or-v1-manualdisabled0002',
    )
    update_api_key(k_manual['id'], {'enabled': False})

    k_err = add_api_key(
        provider='groq',
        label='Broken Groq',
        api_key='gsk_brokengroqkey0003',
    )
    record_key_error(k_err['id'], 500, 'Upstream error')

    def fake_post(url, headers=None, json=None, timeout=20):
        resp = MagicMock()
        resp.headers = {}
        if 'generativelanguage.googleapis.com' in url:
            resp.status_code = 200
            resp.json.return_value = {'usageMetadata': {'totalTokenCount': 7}}
            return resp
        if 'api.groq.com' in url:
            resp.status_code = 401
            resp.json.return_value = {'error': {'message': 'Invalid API Key'}}
            resp.text = 'Invalid API Key'
            return resp
        resp.status_code = 200
        resp.json.return_value = {'usage': {'total_tokens': 5}}
        return resp

    def fake_get(url, headers=None, timeout=10):
        r = MagicMock()
        r.status_code = 200
        r.json.return_value = {'data': {'is_free_tier': True, 'limit': None, 'limit_remaining': None}}
        return r

    with patch('server.extraction.key_pool.requests.post', side_effect=fake_post), \
         patch('server.extraction.key_pool.requests.get', side_effect=fake_get):
        res_no_manual = enable_and_verify_all_keys(include_manual=False)
        assert res_no_manual['total_checked'] == 2
        assert res_no_manual['ready_count'] == 1
        assert res_no_manual['exhausted_count'] == 0
        assert res_no_manual['invalid_count'] == 1
        assert res_no_manual['error_count'] == 0

        all_after_1 = {x['id']: x for x in list_api_keys_masked()}
        assert all_after_1[k_auto['id']]['enabled'] is True
        assert all_after_1[k_auto['id']]['model'] == 'gemini-3.1-flash-lite'
        assert all_after_1[k_auto['id']]['auto_rotated_from'] is None
        assert all_after_1[k_auto['id']]['last_status'] == 'ready'
        assert all_after_1[k_auto['id']]['last_tested_at'] is not None

        assert all_after_1[k_manual['id']]['enabled'] is False
        assert all_after_1[k_manual['id']]['last_status'] == 'disabled'

        assert all_after_1[k_err['id']]['last_status'] == 'invalid_key'

        client = TestClient(create_app())
        http_res = client.post('/api/keys/enable-and-verify-all', json={'include_manual': True})
        assert http_res.status_code == 200
        body = http_res.json()
        assert body['total_checked'] == 3
        assert body['ready_count'] == 2
        assert body['invalid_count'] == 1
        assert body['error_count'] == 0
        all_after_2 = {x['id']: x for x in body['items']}
        assert all_after_2[k_manual['id']]['enabled'] is True
        assert all_after_2[k_manual['id']]['last_status'] == 'ready'


def test_next_utc_day_auto_wakeup_quota_disabled_keys_and_preserves_manual(memory_db):
    k_auto = add_api_key(
        provider='gemini',
        label='Yesterday Quota Gemini',
        api_key='AIzaSyYesterdayQuota0001',
        model='gemini-2.5-flash',
    )
    memory_db.execute(
        """
        UPDATE api_key_pool
        SET enabled = 0,
            last_status = 'quota_exhausted',
            last_error = 'HTTP 429 quota exceeded',
            auto_rotated_from = 'gemini-2.5-flash-lite',
            requests_today = 250,
            usage_date = '2020-01-01'
        WHERE id = ?
        """,
        (k_auto['id'],),
    )

    k_manual = add_api_key(
        provider='groq',
        label='Yesterday Manual Disabled',
        api_key='gsk_yesterdaymanual0002',
    )
    update_api_key(k_manual['id'], {'enabled': False})
    memory_db.execute("UPDATE api_key_pool SET usage_date = '2020-01-01' WHERE id = ?", (k_manual['id'],))
    memory_db.commit()

    keys = {x['id']: x for x in list_api_keys_masked()}
    assert keys[k_auto['id']]['enabled'] is True
    assert keys[k_auto['id']]['last_status'] == 'ready'
    assert keys[k_auto['id']]['last_error'] is None
    assert keys[k_auto['id']]['model'] == 'gemini-3.1-flash-lite'
    assert keys[k_auto['id']]['auto_rotated_from'] is None
    assert keys[k_auto['id']]['requests_today'] == 0

    assert keys[k_manual['id']]['enabled'] is False
    assert keys[k_manual['id']]['last_status'] == 'disabled'


def test_aq_prefix_probe_404_fallback_and_socket_reset_retry(memory_db):
    from server.extraction.key_pool import detect_provider_from_key, test_api_key

    assert detect_provider_from_key('AQ.Ab8RN6PrefixTest001') == 'gemini'
    assert detect_provider_from_key('AIzaSyPrefixTest001') == 'gemini'

    k_404 = add_api_key(
        provider='auto',
        label='',
        api_key='AQ.Ab8RN6FallbackTest001',
    )
    assert k_404['provider'] == 'gemini'
    assert k_404['model'] == 'gemini-3.1-flash-lite'
    assert k_404['label'] == 'Gemini Key #1'

    calls = []

    def fake_post_404_then_ok(url, headers=None, json=None, timeout=20):
        calls.append(url)
        r = MagicMock()
        r.headers = {}
        if 'gemini-3.1-flash-lite' in url:
            r.status_code = 404
            r.json.return_value = {'error': {'message': 'models/gemini-3.1-flash-lite is not found'}}
            r.text = 'not found'
            return r
        r.status_code = 200
        r.json.return_value = {'usageMetadata': {'totalTokenCount': 6}}
        return r

    with patch('server.extraction.key_pool.requests.post', side_effect=fake_post_404_then_ok):
        res = test_api_key(k_404['id'])
        assert res['ok'] is True
        assert res['key']['model'] == 'gemini-2.5-flash-lite'
        assert res['key']['last_status'] == 'ready'
        assert res['key']['last_error'] is None
        assert len(calls) == 2

    retry_calls = {'n': 0}

    def fake_post_socket_retry_then_ok(url, headers=None, json=None, timeout=20):
        retry_calls['n'] += 1
        if retry_calls['n'] == 1:
            raise ConnectionResetError(10054, 'An existing connection was forcibly closed by the remote host')
        r = MagicMock()
        r.headers = {}
        r.status_code = 200
        r.json.return_value = {'usageMetadata': {'totalTokenCount': 4}}
        return r

    with patch('server.extraction.key_pool.time.sleep'), \
         patch('server.extraction.key_pool.requests.post', side_effect=fake_post_socket_retry_then_ok):
        res_retry = test_api_key(k_404['id'])
        assert res_retry['ok'] is True
        assert retry_calls['n'] == 2

    def fake_post_persistent_socket_err(url, headers=None, json=None, timeout=20):
        raise ConnectionResetError(10054, 'An existing connection was forcibly closed by the remote host')

    with patch('server.extraction.key_pool.time.sleep'), \
         patch('server.extraction.key_pool.requests.post', side_effect=fake_post_persistent_socket_err):
        res_err = test_api_key(k_404['id'])
        assert res_err['ok'] is False
        assert res_err['key']['last_status'] == 'error'


def test_transient_rpm_20s_cooldown_and_failover_without_model_rotation(memory_db):
    from datetime import datetime, timezone
    from server.extraction.key_pool import save_ai_control_settings
    from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai

    k1 = add_api_key(provider='gemini', label='Gem RPM 1', api_key='AIzaSyRpmKey0001', priority=1)
    k2 = add_api_key(provider='gemini', label='Gem RPM 2', api_key='AIzaSyRpmKey0002', priority=2)
    save_ai_control_settings({'provider_order': ['gemini'], 'smart_vision_routing': False, 'request_delay_sec': 0.0})

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }
    used_secrets = []

    def fake_gemini_rpm(secret, model_name, prompt, page_images=None):
        used_secrets.append((secret, model_name))
        if secret == 'AIzaSyRpmKey0001':
            err = RuntimeError('HTTP 429: Rate limit exceeded: PerMinute RPM limit reached')
            setattr(err, 'status_code', 429)
            raise err
        return (
            Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3),
            80,
            {},
        )

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_gemini', side_effect=fake_gemini_rpm):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert used_secrets == [
            ('AIzaSyRpmKey0001', 'gemini-3.1-flash-lite'),
            ('AIzaSyRpmKey0002', 'gemini-3.1-flash-lite'),
        ]
        assert meta['key_id'] == k2['id']

    k1_after = next(x for x in list_api_keys_masked() if x['id'] == k1['id'])
    assert k1_after['enabled'] is True
    assert k1_after['last_status'] == 'rate_limited'
    assert k1_after['model'] == 'gemini-3.1-flash-lite'
    assert k1_after['auto_rotated_from'] is None
    cd_dt = datetime.fromisoformat(k1_after['cooldown_until'].replace('Z', '+00:00'))
    delta_s = (cd_dt - datetime.now(timezone.utc)).total_seconds()
    assert 5 <= delta_s <= 25


def test_verify_unit_mult_1_no_symbol_nameerror_and_reconcile_ytd_and_liabilities(memory_db):
    from server.db.companies import CompanyRecord
    from server.db.reports import get_report_by_id, upsert_report
    from server.extraction.tier3_ai import Tier3ExtractionPayload, _build_extraction_prompt
    from server.extraction.tier3_verifier import verify_and_persist_tier3

    comp = CompanyRecord(
        symbol='RECON.N0000',
        name='Reconcile PLC',
        sector='Telecommunication Services',
        quantity_issued=100,
        market_cap=1000.0,
    )
    upsert_report(
        {
            'id': 'RECON_2025_Q1',
            'symbol': 'RECON.N0000',
            'fiscal_year': 2025,
            'period': 'Q1',
            'period_end_date': '2025-06-30',
            'level': 'Group',
            'revenue': 100.0,
            'net_profit': 20.0,
            'total_assets': 1000.0,
            'total_equity': 400.0,
            'total_liabilities': 600.0,
            'eps': 0.20,
            'operating_cash_flow': 25.0,
            'extraction_status': 'auto_verified',
        }
    )
    upsert_report(
        {
            'id': 'RECON_2025_Q3',
            'symbol': 'RECON.N0000',
            'fiscal_year': 2025,
            'period': 'Q3',
            'period_end_date': '2025-12-31',
            'level': 'Group',
            'revenue': 110.0,
            'net_profit': 22.0,
            'total_assets': 1000.0,
            'total_equity': 400.0,
            'total_liabilities': 600.0,
            'eps': 0.22,
            'operating_cash_flow': 25.0,
            'extraction_status': 'auto_verified',
        }
    )
    upsert_report(
        {
            'id': 'RECON_2025_Q4',
            'symbol': 'RECON.N0000',
            'fiscal_year': 2025,
            'period': 'Q4',
            'period_end_date': '2026-03-31',
            'level': 'Group',
            'revenue': 120.0,
            'net_profit': 24.0,
            'total_assets': 1000.0,
            'total_equity': 400.0,
            'total_liabilities': 600.0,
            'eps': 0.24,
            'operating_cash_flow': 25.0,
            'extraction_status': 'auto_verified',
        }
    )
    upsert_report(
        {
            'id': 'RECON_2025_ANN',
            'symbol': 'RECON.N0000',
            'fiscal_year': 2025,
            'period': 'Annual',
            'period_end_date': '2026-03-31',
            'level': 'Group',
            'revenue': 435.0,
            'net_profit': 87.0,
            'total_assets': 1000.0,
            'total_equity': 400.0,
            'total_liabilities': 600.0,
            'eps': 0.87,
            'operating_cash_flow': 100.0,
            'extraction_status': 'auto_verified',
        }
    )

    prompt = _build_extraction_prompt('RECON.N0000', 2025, 'Q2', 'Revenue 205')
    assert '3-Month Standalone Period' in prompt
    assert 'BALANCE SHEET CHECK' in prompt

    page_text = (
        'Group Revenue 205 Profit for the period 41 '
        'Total Assets 1000 Total Equity 400 Total Liabilities 600 '
        'Non-current liabilities 200 EPS 0.21 Operating cash flow 25'
    )
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1,
        period_months=6,
        cf_months=6,
        fields={
            'revenue': {'value': 205.0, 'raw_verbatim': '205', 'label_verbatim': 'Revenue', 'page': 0},
            'profit_for_period': {'value': 41.0, 'raw_verbatim': '41', 'label_verbatim': 'Profit for the period', 'page': 0},
            'net_profit': {'value': 41.0, 'raw_verbatim': '41', 'label_verbatim': 'Profit for the period', 'page': 0},
            'total_assets': {'value': 1000.0, 'raw_verbatim': '1000', 'label_verbatim': 'Total Assets', 'page': 0},
            'total_equity': {'value': 400.0, 'raw_verbatim': '400', 'label_verbatim': 'Total Equity', 'page': 0},
            'total_liabilities': {'value': 600.0, 'raw_verbatim': '600', 'label_verbatim': 'Total Liabilities', 'page': 0},
            'non_current_liabilities': {'value': 200.0, 'raw_verbatim': '200', 'label_verbatim': 'Non-current liabilities', 'page': 0},
            'eps_basic': {'value': 0.21, 'raw_verbatim': '0.21', 'label_verbatim': 'EPS', 'page': 0},
            'operating_cash_flow': {'value': 25.0, 'raw_verbatim': '25', 'label_verbatim': 'Operating cash flow', 'page': 0},
        },
    )
    meta = {
        'provider': 'gemini:gemini-3.1-flash-lite',
        'context': {'page_texts': {0: page_text}, 'combined_text': page_text, 'is_image_only': False},
        'is_image_only': False,
    }
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2025,
        period='Q2',
        payload=payload,
        meta=meta,
        existing_report_id='RECON_2025_Q2',
        period_end_date='2025-09-30',
        fiscal_year_end_month=3,
    )
    assert ok is True, msg
    saved = get_report_by_id(rep_id or 'RECON_2025_Q2')
    assert saved is not None
    assert saved.revenue == 105.0
    assert saved.net_profit == 21.0
    assert saved.current_liabilities == 400.0


def test_delete_in_use_key_does_not_block_or_crash_worker(memory_db):
    import threading
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.extraction.key_pool import acquire_key_slot

    k = add_api_key(provider='openrouter', label='OR InUse', api_key='sk-or-v1-inusetest0001')
    entered = threading.Event()
    release = threading.Event()
    worker_err = []

    def fake_worker():
        try:
            with acquire_key_slot(k['id'], 'openrouter'):
                entered.set()
                release.wait(timeout=5)
                record_key_success(k['id'], tokens_used=42)
                record_key_error(k['id'], 500, 'late failure after delete')
        except Exception as exc:
            worker_err.append(exc)

    t = threading.Thread(target=fake_worker)
    t.start()
    try:
        assert entered.wait(timeout=5)
        client = TestClient(create_app())
        g = client.get('/api/extraction/ai-keys')
        assert g.status_code == 200
        d = client.delete(f"/api/ai/keys/{k['id']}")
        assert d.status_code == 200
        assert d.json() == {'deleted': True}
    finally:
        release.set()
        t.join(timeout=5)
    assert worker_err == []
    assert memory_db.execute('SELECT COUNT(*) FROM api_key_pool WHERE id = ?', (k['id'],)).fetchone()[0] == 0


def test_extract_json_hardened_and_openrouter_non_json_failover(memory_db):
    from server.extraction.key_pool import save_ai_control_settings
    from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai

    raw_think_prose = (
        '<think>Let me analyze this {not: json} table carefully</think>\n'
        'Here is the extracted result:\n'
        '```json\n'
        '{"reporting_level": "Group", "unit_multiplier": 1000}\n'
        '```\n'
        'Note: {ignored trailing brace}'
    )
    assert _extract_json_object(raw_think_prose) == {'reporting_level': 'Group', 'unit_multiplier': 1000}

    k_or = add_api_key(provider='openrouter', label='OR Free #1', api_key='sk-or-v1-nonjson0001', priority=1)
    k_gem = add_api_key(provider='gemini', label='Gem Backup #1', api_key='AIzaSyBackupNonJson0002', priority=1)
    save_ai_control_settings({'provider_order': ['openrouter', 'gemini'], 'smart_vision_routing': True, 'request_delay_sec': 0.0})

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }

    def fake_or_non_json(endpoint, secret, model_name, prompt, extra_headers=None):
        raise ValueError('openrouter/free returned non-JSON output')

    def fake_gem_ok(secret, model_name, prompt, page_images=None):
        return (
            Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3),
            90,
            {},
        )

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=fake_or_non_json), \
         patch('server.extraction.tier3_ai._call_gemini', side_effect=fake_gem_ok):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert meta['key_id'] == k_gem['id']

    or_after = next(x for x in list_api_keys_masked() if x['id'] == k_or['id'])
    assert or_after['enabled'] is True
    assert or_after['last_status'] == 'rate_limited'
    assert or_after['cooldown_until'] is not None

