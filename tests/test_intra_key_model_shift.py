"""Regression tests for true intra-key (Key x Model) shifting and honest auto limit sources."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest

from server.db.connection import create_database, set_db_for_tests, transaction
from server.extraction import key_pool as kp
from server.extraction.tier3_ai import Tier3ExtractionPayload, extract_with_tier3_ai
from server.utils.time_utils import now_sl, today_sl_str


@pytest.fixture()
def shift_db():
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


def test_single_gemini_key_shifts_all_4_text_models_and_skips_gemma_for_vision(shift_db):
    g1 = kp.add_api_key(
        provider='gemini',
        label='Gem Single',
        api_key='AIzaSySingleGemKey11111',
        model='gemini-3.1-flash-lite',
        priority=1,
    )
    models = list(kp.FREE_MODELS_BY_PROVIDER['gemini'])
    assert models == ['gemini-3.1-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemma-3-27b-it']

    # Exhaust Model 1 -> shifts to Model 2 on SAME key, NOT disabled
    kp.record_key_error(g1['id'], 429, 'Quota exceeded: GenerateRequestsPerDayPerProjectPerModel', model=models[0])
    s1 = kp.select_ordered_key_model_slots(is_image_only=True)
    assert s1[0]['id'] == g1['id'] and s1[0]['model'] == models[1]
    assert kp.get_pool_availability(is_image_only=True)['ready_now'] == 2  # models 2 & 3
    assert kp.get_pool_availability(is_image_only=False)['ready_now'] == 3  # models 2, 3 & gemma-3

    # Exhaust Model 2 -> shifts to Model 3
    kp.record_key_error(g1['id'], 429, 'requests per day (RPD) exceeded', model=models[1])
    s2 = kp.select_ordered_key_model_slots(is_image_only=True)
    assert s2[0]['id'] == g1['id'] and s2[0]['model'] == models[2]
    assert kp.get_pool_availability(is_image_only=True)['ready_now'] == 1

    # Exhaust Model 3 -> vision has 0 ready, text shifts cleanly to gemma-3-27b-it!
    kp.record_key_error(g1['id'], 429, 'Exceeded your current quota (per day)', model=models[2])
    vis_avail = kp.get_pool_availability(is_image_only=True)
    txt_avail = kp.get_pool_availability(is_image_only=False)
    assert vis_avail['ready_now'] == 0
    assert txt_avail['ready_now'] == 1
    txt_slot = kp.select_ordered_key_model_slots(is_image_only=False)[0]
    assert txt_slot['id'] == g1['id'] and txt_slot['model'] == 'gemma-3-27b-it'
    assert kp.model_supports_vision('gemini', 'gemma-3-27b-it') is False

    # Key is still enabled until ALL 4 models are exhausted
    row = next(x for x in kp.list_api_keys_masked() if x['id'] == g1['id'])
    assert row['enabled'] is True
    assert row['ready_model_count'] == 1


def test_single_groq_key_shifts_all_3_models_on_tpm_and_rpd(shift_db):
    q1 = kp.add_api_key(
        provider='groq',
        label='Groq Single',
        api_key='gsk_SingleGroqKey22222',
        model='openai/gpt-oss-120b',
        priority=1,
    )
    kp.save_ai_control_settings({
        'provider_order': ['groq'],
        'smart_vision_routing': True,
        'request_delay_sec': 0.0,
    })
    groq_models = list(kp.FREE_MODELS_BY_PROVIDER['groq'])
    assert len(groq_models) == 3

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'needs_vision': False,
        'page_images': {},
        'located': None,
    }
    seen_models = []

    def _fake_oai(url, secret, model_name, prompt, extra_headers=None):
        seen_models.append(model_name)
        if model_name in (groq_models[0], groq_models[1]):
            err = RuntimeError('HTTP 429: Rate limit reached for tokens per minute (TPM). Try again in 15s.')
            setattr(err, 'status_code', 429)
            raise err
        return Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=3, cf_months=3), 50, {
            'x-ratelimit-limit-requests': '100',
            'x-ratelimit-remaining-requests': '99',
        }

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=_fake_oai):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')

    assert payload is not None
    assert seen_models == groq_models
    assert meta['provider'] == f'groq:{groq_models[2]}'
    assert meta['key_id'] == q1['id']


def test_rpm_429_never_overwrites_daily_limit_or_blocks_sibling_models(shift_db):
    g1 = kp.add_api_key(
        provider='gemini',
        label='Gem RPM Safe',
        api_key='AIzaSyRpmSafeKey33333',
        model='gemini-3.1-flash-lite',
        priority=1,
    )
    orig_limit = g1['daily_request_limit']
    for _ in range(8):
        kp.record_key_success(g1['id'], tokens_used=100, model='gemini-3.1-flash-lite')

    # Hit RPM 429 at requests_today=8 -> MUST NOT clamp daily_request_limit to 8!
    kp.record_key_error(
        g1['id'],
        429,
        'Rate limit reached: requests per minute (PerMinute RPM). Please try again in 15s.',
        model='gemini-3.1-flash-lite',
    )
    after = next(x for x in kp.list_api_keys_masked() if x['id'] == g1['id'])
    assert after['daily_request_limit'] == orig_limit
    assert after['limit_source'] == 'default'
    assert after['enabled'] is True
    assert after['ready_model_count'] == 3  # Other 3 Gemini models stay ready!
    ms_map = {m['model']: m for m in after['model_states']}
    assert ms_map['gemini-3.1-flash-lite']['rpd_exhausted_date'] is None
    assert ms_map['gemini-3.1-flash-lite']['cooldown_remaining_sec'] > 0
    assert ms_map['gemini-2.5-flash-lite']['status'] == 'ready'


def test_header_limit_vs_observed_rpd_and_midnight_rollover(shift_db):
    q1 = kp.add_api_key(provider='groq', label='Groq Header', api_key='gsk_HdrKey44444', model='openai/gpt-oss-120b', priority=1)
    kp.record_key_success(
        q1['id'],
        tokens_used=200,
        model='openai/gpt-oss-120b',
        headers={
            'x-ratelimit-limit-requests': '100',
            'x-ratelimit-remaining-requests': '87',
            'x-ratelimit-limit-tokens': '8000',
            'x-ratelimit-remaining-tokens': '7500',
        },
    )
    q_row = next(x for x in kp.list_api_keys_masked() if x['id'] == q1['id'])
    assert q_row['limit_source'] == 'header'
    assert q_row['effective_daily_limit'] == 100
    assert q_row['daily_request_limit'] == 100

    # Gemini observed_rpd at requests_today=9 applies TODAY only, never permanently clamping tomorrow!
    g1 = kp.add_api_key(provider='gemini', label='Gem Obs', api_key='AIzaSyObsKey55555', model='gemini-3.1-flash-lite', priority=1)
    for _ in range(9):
        kp.record_key_success(g1['id'], tokens_used=100, model='gemini-3.1-flash-lite')
    kp.record_key_error(g1['id'], 429, 'Quota exceeded: requests per day (RPD)', model='gemini-3.1-flash-lite')
    g_today = next(x for x in kp.list_api_keys_masked() if x['id'] == g1['id'])
    ms_today = {m['model']: m for m in g_today['model_states']}
    assert ms_today['gemini-3.1-flash-lite']['limit_source'] == 'observed_rpd'
    assert ms_today['gemini-3.1-flash-lite']['model_daily_limit'] == 9
    assert ms_today['gemini-3.1-flash-lite']['rpd_exhausted_date'] == today_sl_str()

    # Roll forward to next Sri Lanka date -> observed_rpd clears cleanly!
    yesterday = (now_sl() - timedelta(days=1)).strftime('%Y-%m-%d')
    with transaction(shift_db):
        shift_db.execute(
            'UPDATE api_key_pool SET usage_date = ?, exhausted_models_date = ? WHERE id = ?',
            (yesterday, yesterday, g1['id']),
        )
    g_tomorrow = next(x for x in kp.list_api_keys_masked() if x['id'] == g1['id'])
    ms_tomorrow = {m['model']: m for m in g_tomorrow['model_states']}
    assert g_tomorrow['requests_today'] == 0
    assert g_tomorrow['daily_request_limit'] == kp.get_default_rpd_for_model('gemini', 'gemini-3.1-flash-lite')
    assert ms_tomorrow['gemini-3.1-flash-lite']['limit_source'] == 'default'
    assert ms_tomorrow['gemini-3.1-flash-lite']['rpd_exhausted_date'] is None
    assert ms_tomorrow['gemini-3.1-flash-lite']['status'] == 'ready'


def test_invalid_key_blocks_all_models_and_reenable_all_heals_stale_caps(shift_db):
    bad = kp.add_api_key(provider='gemini', label='Gem Bad', api_key='AIzaSyBadKey66666', priority=1)
    kp.record_key_error(bad['id'], 401, 'API_KEY_INVALID', model='gemini-3.1-flash-lite')
    bad_row = next(x for x in kp.list_api_keys_masked() if x['id'] == bad['id'])
    assert bad_row['last_status'] == 'invalid_key'
    assert bad_row['ready_model_count'] == 0
    assert kp.select_ordered_key_model_slots(is_image_only=False) == []

    stale = kp.add_api_key(provider='gemini', label='Gem Stale Cap', api_key='AIzaSyStaleCap7777', priority=2)
    with transaction(shift_db):
        # Simulate old corrupted auto-clamped low cap (e.g., 8)
        shift_db.execute(
            "UPDATE api_key_pool SET daily_request_limit = 8, enabled = 0, last_status = 'quota_exhausted', limit_source = 'default' WHERE id = ?",
            (stale['id'],),
        )
    res = kp.reenable_all_keys(include_invalid=False)
    assert res['reenabled_keys'] == 1
    healed = next(x for x in res['items'] if x['id'] == stale['id'])
    assert healed['enabled'] is True
    assert healed['last_status'] == 'ready'
    assert healed['daily_request_limit'] == kp.get_default_rpd_for_model('gemini', 'gemini-3.1-flash-lite')
    assert healed['ready_model_count'] == 4
