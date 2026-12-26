import pytest
from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.extraction.tier3_ai import Tier3ExtractedField, Tier3ExtractionPayload
from server.extraction.tier3_verifier import verify_and_persist_tier3
from server.models import AppSettings, CompanyRecord, PriceBar, ReportRecord, ScoringInput
from server.services.scoring import compute_stock_score


@pytest.fixture()
def memory_db():
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def _base_payload() -> Tier3ExtractionPayload:
    return Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        cf_months=12,
        statement_pages={'inc': 1, 'bs': 2, 'cf': 3},
        fields={
            'revenue': Tier3ExtractedField(value=1000000.0, raw_verbatim='1,000,000', label_verbatim='Revenue', page=1),
            'net_profit': Tier3ExtractedField(value=120000.0, raw_verbatim='120,000', label_verbatim='Profit for the year', page=1),
            'eps_basic': Tier3ExtractedField(value=1.20, raw_verbatim='1.20', label_verbatim='Basic EPS', page=1),
            'total_assets': Tier3ExtractedField(value=2000000.0, raw_verbatim='2,000,000', label_verbatim='Total assets', page=2),
            'total_equity': Tier3ExtractedField(value=1200000.0, raw_verbatim='1,200,000', label_verbatim='Total equity', page=2),
            'total_liabilities': Tier3ExtractedField(value=800000.0, raw_verbatim='800,000', label_verbatim='Total liabilities', page=2),
            'operating_cash_flow': Tier3ExtractedField(value=150000.0, raw_verbatim='150,000', label_verbatim='Net cash from operating activities', page=3),
        },
    )


def _page_texts() -> dict[int, str]:
    return {
        1: 'Statement of Profit or Loss\nGroup Company\nRevenue 1,000,000\nProfit for the year 120,000\nBasic EPS 1.20',
        2: 'Statement of Financial Position\nTotal assets 2,000,000\nTotal equity 1,200,000\nTotal liabilities 800,000',
        3: 'Statement of Cash Flows\nNet cash from operating activities 150,000',
    }


def test_gate1_rejects_hallucinated_number(memory_db):
    comp = CompanyRecord(symbol='AI1.N0000', name='AI Test 1', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    payload = _base_payload()
    payload.fields['revenue'] = Tier3ExtractedField(value=999999.0, raw_verbatim='999,999', label_verbatim='Revenue', page=1)
    ok, msg, _ = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Annual',
        payload=payload,
        meta={'provider': 'gemini:test', 'is_image_only': False, 'context': {'page_texts': _page_texts(), 'combined_text': '\n'.join(_page_texts().values())}},
    )
    assert ok is False
    assert 'verbatim_hallucination' in msg


def test_gate2_rejects_balance_sheet_imbalance(memory_db):
    comp = CompanyRecord(symbol='AI2.N0000', name='AI Test 2', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    payload = _base_payload()
    payload.fields['total_liabilities'] = Tier3ExtractedField(value=500000.0, raw_verbatim='500,000', label_verbatim='Total liabilities', page=2)
    texts = _page_texts()
    texts[2] = 'Total assets 2,000,000\nTotal equity 1,200,000\nTotal liabilities 500,000'
    ok, msg, _ = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Annual',
        payload=payload,
        meta={'provider': 'gemini:test', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
    )
    assert ok is False
    assert 'accounting_math(balance_sheet_imbalance' in msg


def test_gate4_rejects_company_when_group_exists(memory_db):
    comp = CompanyRecord(symbol='AI3.N0000', name='AI Test 3', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    payload = _base_payload()
    payload.reporting_level = 'Company'
    texts = _page_texts()
    ok, msg, _ = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Annual',
        payload=payload,
        meta={'provider': 'gemini:test', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
    )
    assert ok is False
    assert 'group_first_violation' in msg


def test_valid_ai_output_passes_all_gates_and_persists(memory_db):
    comp = CompanyRecord(symbol='AI4.N0000', name='AI Test 4', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    payload = _base_payload()
    texts = _page_texts()
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Annual',
        payload=payload,
        meta={'provider': 'gemini:gemini-2.5-flash', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
        period_end_date='2026-03-31',
    )
    assert ok is True
    assert rep_id is not None
    assert 'auto_verified' in msg
    row = memory_db.execute('SELECT extraction_status, extraction_checks_json FROM reports WHERE id = ?', (rep_id,)).fetchone()
    assert row['extraction_status'] == 'auto_verified'
    assert 'ai_math_verified' in row['extraction_checks_json']


def test_step0_interim_report_prevents_false_stale_warning():
    comp = CompanyRecord(symbol='HNB.N0000', name='HNB', sector='Banks', quantity_issued=100_000_000.0)
    annual = ReportRecord(
        id='a1', symbol='HNB.N0000', fiscal_year=2025, period='Annual', level='Group',
        net_interest_income=50_000_000_000.0, net_profit=15_000_000_000.0, eps=150.0,
        total_assets=1_000_000_000_000.0, total_equity=120_000_000_000.0, total_liabilities=880_000_000_000.0,
        period_end_date='2025-12-31', extraction_status='auto_verified', status='valid', units_source='extracted',
    )
    q3 = ReportRecord(
        id='q3', symbol='HNB.N0000', fiscal_year=2026, period='Q3', level='Group',
        net_interest_income=14_000_000_000.0, net_profit=4_500_000_000.0, eps=45.0,
        total_assets=1_050_000_000_000.0, total_equity=130_000_000_000.0, total_liabilities=920_000_000_000.0,
        period_end_date='2026-09-30', extraction_status='auto_verified', status='valid', units_source='extracted',
    )
    prices = [
        PriceBar(symbol='HNB.N0000', date=f'2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}', open=200, high=205, low=195, close=200, volume=10000, turnover=2000000)
        for i in range(250)
    ]
    score = compute_stock_score(
        ScoringInput(company=comp, reports=[annual, q3], prices=prices, settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert score.drivers.stale_filing_warning is None

    q2_stale = ReportRecord(
        id='q2s', symbol='HNB.N0000', fiscal_year=2026, period='Q2', level='Group',
        net_interest_income=14_000_000_000.0, net_profit=4_500_000_000.0, eps=45.0,
        total_assets=1_050_000_000_000.0, total_equity=130_000_000_000.0, total_liabilities=920_000_000_000.0,
        period_end_date='2026-08-11', extraction_status='auto_verified', status='valid', units_source='extracted',
    )
    score_q_stale = compute_stock_score(
        ScoringInput(company=comp, reports=[annual, q2_stale], prices=prices, settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert score_q_stale.drivers.stale_filing_warning == 'Latest verified quarterly filing is 125d old (>110d)'
    assert 'Stale Filing (>110d)' in score_q_stale.flags

    annual_fresh = ReportRecord(
        id='af1', symbol='HNB.N0000', fiscal_year=2026, period='Annual', level='Group',
        net_interest_income=50_000_000_000.0, net_profit=15_000_000_000.0, eps=150.0,
        total_assets=1_000_000_000_000.0, total_equity=120_000_000_000.0, total_liabilities=880_000_000_000.0,
        period_end_date='2026-03-31', extraction_status='auto_verified', status='valid', units_source='extracted',
    )
    score_a_fresh = compute_stock_score(
        ScoringInput(company=comp, reports=[annual_fresh], prices=prices, settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert score_a_fresh.drivers.stale_filing_warning is None

    annual_stale = ReportRecord(
        id='as1', symbol='HNB.N0000', fiscal_year=2025, period='Annual', level='Group',
        net_interest_income=50_000_000_000.0, net_profit=15_000_000_000.0, eps=150.0,
        total_assets=1_000_000_000_000.0, total_equity=120_000_000_000.0, total_liabilities=880_000_000_000.0,
        period_end_date='2025-10-30', extraction_status='auto_verified', status='valid', units_source='extracted',
    )
    score_a_stale = compute_stock_score(
        ScoringInput(company=comp, reports=[annual_stale], prices=prices, settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert score_a_stale.drivers.stale_filing_warning == 'Latest verified annual filing is 410d old (>390d)'
    assert 'Stale Filing (>390d)' in score_a_stale.flags


def test_compact_statement_budget_preserves_tail_and_caps_chars():
    from server.extraction.tier3_ai import _compact_statement_text, _truncate_preserving_tail

    raw = 'Company Registration PV 123\n\nRevenue   1,000,000\n' + ('Line item 123\n' * 300) + 'Basic EPS 2.50\n'
    compact = _compact_statement_text(raw)
    assert 'Company Registration PV 123' not in compact
    clipped = _truncate_preserving_tail(compact, 3200, head_ratio=0.55)
    assert len(clipped) <= 3200
    assert 'Basic EPS 2.50' in clipped


def test_partial_report_tier1_plus_tier3_merge(memory_db):
    comp = CompanyRecord(symbol='MRG1.N0000', name='Merge Test PLC', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    now = '2026-12-14T00:00:00Z'
    memory_db.execute(
        """
        INSERT INTO reports (
            id, symbol, fiscal_year, period, level, pdf_path, extraction_status,
            revenue, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow, created_at
        ) VALUES ('rep-mrg-1', 'MRG1.N0000', 2026, 'Q1', 'Group', 'dummy.pdf', 'needs_review',
                  NULL, NULL, 1.20, NULL, NULL, NULL, 150000000.0, ?)
        """,
        (now,),
    )
    memory_db.commit()

    payload = _base_payload()
    payload.period_months = 3
    payload.cf_months = 3
    del payload.fields['eps_basic']
    del payload.fields['operating_cash_flow']
    texts = _page_texts()
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Q1',
        payload=payload,
        meta={'provider': 'groq:openai/gpt-oss-120b', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
        existing_report_id='rep-mrg-1',
    )
    assert ok is True
    assert rep_id is not None
    row = memory_db.execute('SELECT extraction_status, eps, operating_cash_flow FROM reports WHERE id = ?', (rep_id,)).fetchone()
    assert row['extraction_status'] == 'auto_verified'
    assert row['eps'] == 1.20
    assert row['operating_cash_flow'] == 150000000.0


def test_cf_months_none_normalizes_to_period_months():
    p = Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=6, cf_months=None)
    assert p.cf_months == 6
    p2 = Tier3ExtractionPayload(reporting_level='Group', unit_multiplier=1000, period_months=12, cf_months=7)
    assert p2.cf_months == 12


def test_http_413_rotates_to_next_key_without_locking_out_groq(memory_db):
    from unittest.mock import patch
    from server.extraction.key_pool import add_api_key, list_api_keys_masked, save_ai_control_settings
    from server.extraction.tier3_ai import extract_with_tier3_ai

    save_ai_control_settings({'provider_order': ['groq', 'gemini', 'openrouter'], 'smart_vision_routing': False})
    g = add_api_key(provider='groq', label='Groq 413', api_key='gsk_413Key1234', priority=1)
    add_api_key(provider='gemini', label='Gemini Backup', api_key='AQ.Ab8RN6Backup413', model='gemini-2.5-flash-lite', priority=1)

    fake_ctx = {
        'pages': [0],
        'page_texts': {0: 'Revenue 100'},
        'combined_text': 'Revenue 100',
        'is_image_only': False,
        'page_images': {},
        'located': None,
    }

    def fail_413(*args, **kwargs):
        err = RuntimeError('HTTP 413: Payload Too Large')
        setattr(err, 'status_code', 413)
        raise err

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=fail_413), \
         patch('server.extraction.tier3_ai._call_gemini', return_value=(_base_payload(), 100, {})):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert meta['provider'] == 'gemini:gemini-2.5-flash-lite'
        groq_row = next(x for x in list_api_keys_masked() if x['id'] == g['id'])
        assert groq_row['last_status'] == 'ready'
        assert groq_row['cooldown_until'] is None


def test_gate4_violation_triggers_one_shot_group_retry(memory_db, tmp_path):
    from unittest.mock import patch

    pdf_file = tmp_path / 'sample.pdf'
    pdf_file.write_bytes(b'%PDF-1.4\n')
    comp = CompanyRecord(symbol='G4R.N0000', name='Gate4 Retry PLC', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    company_payload = _base_payload()
    company_payload.reporting_level = 'Company'
    group_payload = _base_payload()
    group_payload.reporting_level = 'Group'
    texts = _page_texts()
    ctx = {'page_texts': texts, 'combined_text': '\n'.join(texts.values()), 'is_image_only': False}

    with patch(
        'server.extraction.tier3_verifier.extract_with_tier3_ai',
        return_value=(group_payload, {'provider': 'gemini:gemini-2.5-flash-lite', 'context': ctx, 'is_image_only': False}),
    ) as retry_mock:
        ok, msg, rep_id = verify_and_persist_tier3(
            pdf_path=str(pdf_file),
            company=comp,
            fiscal_year=2026,
            period='Annual',
            payload=company_payload,
            meta={'provider': 'groq:openai/gpt-oss-120b', 'is_image_only': False, 'context': ctx},
        )
        assert retry_mock.call_count == 1
        assert retry_mock.call_args.kwargs['group_only_override'] is True
        assert ok is True
        assert rep_id is not None


def test_reporting_level_and_unit_multiplier_normalization():
    p1 = Tier3ExtractionPayload(reporting_level='Consolidated Group', unit_multiplier='1,000', period_months='6')
    assert p1.reporting_level == 'Group'
    assert p1.unit_multiplier == 1000
    assert p1.period_months == 6
    assert p1.cf_months == 6

    p2 = Tier3ExtractionPayload(reporting_level='standalone bank', unit_multiplier='mn', period_months=12)
    assert p2.reporting_level == 'Company'
    assert p2.unit_multiplier == 1000000

    p3 = Tier3ExtractionPayload(reporting_level='Group', unit_multiplier='000')
    assert p3.unit_multiplier == 1000


def test_groq_reasoning_effort_low_and_400_rotation(memory_db):
    from unittest.mock import MagicMock, patch
    from server.extraction.key_pool import add_api_key, list_api_keys_masked, save_ai_control_settings
    from server.extraction.tier3_ai import _call_openai_compat, extract_with_tier3_ai

    mock_ok = MagicMock()
    mock_ok.status_code = 200
    mock_ok.headers = {}
    mock_ok.json.return_value = {
        'usage': {'total_tokens': 50},
        'choices': [{'message': {'content': '{"reporting_level": "Group", "unit_multiplier": 1000, "period_months": 3}'}}],
    }
    with patch('server.extraction.tier3_ai.requests.post', return_value=mock_ok) as post_mock:
        _call_openai_compat(
            'https://api.groq.com/openai/v1/chat/completions',
            'gsk_test',
            'openai/gpt-oss-120b',
            'prompt',
        )
        sent_json = post_mock.call_args.kwargs['json']
        assert sent_json['reasoning_effort'] == 'low'
        assert sent_json['max_tokens'] == 3072

    save_ai_control_settings({'provider_order': ['groq', 'gemini', 'openrouter'], 'smart_vision_routing': False})
    g = add_api_key(provider='groq', label='Groq 400', api_key='gsk_400Key1234', priority=1)
    add_api_key(provider='gemini', label='Gemini Backup', api_key='AQ.Ab8RN6Backup400', model='gemini-2.5-flash-lite', priority=1)
    fake_ctx = {'pages': [0], 'page_texts': {0: 'Revenue 100'}, 'combined_text': 'Revenue 100', 'is_image_only': False, 'page_images': {}, 'located': None}

    def fail_400(*args, **kwargs):
        err = RuntimeError('HTTP 400: json_validate_failed failed_generation')
        setattr(err, 'status_code', 400)
        raise err

    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=fail_400), \
         patch('server.extraction.tier3_ai._call_gemini', return_value=(_base_payload(), 100, {})):
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1')
        assert payload is not None
        assert meta['provider'] == 'gemini:gemini-2.5-flash-lite'
        groq_row = next(x for x in list_api_keys_masked() if x['id'] == g['id'])
        assert groq_row['last_status'] == 'ready'


def test_gemini_no_thinking_config_and_response_mime_fallback():
    from unittest.mock import MagicMock, patch
    from server.extraction.tier3_ai import _call_gemini

    r_bad = MagicMock()
    r_bad.status_code = 400
    r_bad.headers = {}
    r_bad.text = 'Request contains an invalid argument.'

    r_ok = MagicMock()
    r_ok.status_code = 200
    r_ok.headers = {}
    r_ok.json.return_value = {
        'usageMetadata': {'totalTokenCount': 90},
        'candidates': [{'content': {'parts': [{'text': '{"reporting_level": "Group", "unit_multiplier": 1000, "period_months": 3}'}]}}],
    }

    with patch('server.extraction.tier3_ai.requests.post', side_effect=[r_bad, r_ok]) as post_mock:
        payload, toks, _ = _call_gemini('AQ.Test', 'gemini-2.5-flash-lite', 'prompt')
        assert payload.reporting_level == 'Group'
        assert toks == 90
        assert post_mock.call_count == 2
        first_cfg = post_mock.call_args_list[0].kwargs['json']['generationConfig']
        second_cfg = post_mock.call_args_list[1].kwargs['json']['generationConfig']
        assert 'thinkingConfig' not in first_cfg
        assert first_cfg['responseMimeType'] == 'application/json'
        assert first_cfg['maxOutputTokens'] == 4096
        assert 'responseMimeType' not in second_cfg


def test_fields_null_value_and_page_coerce_and_validation_error_keeps_key_ready(memory_db):
    from server.extraction.key_pool import add_api_key, list_api_keys_masked, record_key_error

    p = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        fields={
            'revenue': {'value': 500.0, 'raw_verbatim': '500', 'label_verbatim': 'Revenue', 'page': '2'},
            'cost_of_sales': {'value': None, 'raw_verbatim': None, 'label_verbatim': None, 'page': None},
            'capex': None,
            'eps_basic': {'value': 1.5, 'page': None},
        },
    )
    assert 'cost_of_sales' not in p.fields
    assert 'capex' not in p.fields
    assert p.fields['revenue'].page == 2
    assert p.fields['eps_basic'].page is None

    k = add_api_key(provider='groq', label='Groq Val', api_key='gsk_ValErr1234', priority=1)
    record_key_error(k['id'], None, '13 validation errors for Tier3ExtractionPayload')
    row = next(x for x in list_api_keys_masked() if x['id'] == k['id'])
    assert row['last_status'] == 'ready'
    assert row['cooldown_until'] is None


def test_deterministic_total_liabilities_derivation_when_omitted_or_ungrounded(memory_db):
    comp = CompanyRecord(symbol='DER1.N0000', name='Derived Liab PLC', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)
    payload = _base_payload()
    del payload.fields['total_liabilities']
    texts = {
        1: 'Group Company\nRevenue 1,000,000\nProfit for the year 120,000\nBasic EPS 1.20',
        2: 'Total assets 2,000,000\nTotal equity 1,200,000',
        3: 'Net cash from operating activities 150,000',
    }
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Annual',
        payload=payload,
        meta={'provider': 'gemini:gemini-2.5-flash-lite', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
    )
    assert ok is True
    assert rep_id is not None
    row = memory_db.execute('SELECT total_liabilities, extraction_status FROM reports WHERE id = ?', (rep_id,)).fetchone()
    assert row['extraction_status'] == 'auto_verified'
    assert row['total_liabilities'] == 800_000_000.0


def test_prefer_stronger_model_order_on_gate4_retry(memory_db):
    from unittest.mock import patch
    from server.extraction.key_pool import add_api_key, save_ai_control_settings
    from server.extraction.tier3_ai import extract_with_tier3_ai

    save_ai_control_settings({'provider_order': ['groq', 'gemini', 'openrouter'], 'smart_vision_routing': False})
    add_api_key(provider='groq', label='Groq 20B', api_key='gsk_20bKey1234', model='openai/gpt-oss-20b', priority=1)
    add_api_key(provider='gemini', label='Gemini 3.5', api_key='AQ.Ab8RN6Strong1234', model='gemini-2.5-flash-lite', priority=1)

    fake_ctx = {'pages': [0], 'page_texts': {0: 'Revenue 100'}, 'combined_text': 'Revenue 100', 'is_image_only': False, 'page_images': {}, 'located': None}
    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_gemini', return_value=(_base_payload(), 100, {})) as gem_mock, \
         patch('server.extraction.tier3_ai._call_openai_compat') as groq_mock:
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'TEST.N0000', 2026, 'Q1', group_only_override=True, prefer_stronger=True)
        assert payload is not None
        assert gem_mock.call_count == 1
        assert groq_mock.call_count == 0
        assert meta['provider'] == 'gemini:gemini-2.5-flash-lite'


def test_guaranteed_three_statement_page_selection_and_provider_budgets(tmp_path):
    from unittest.mock import patch
    import pymupdf
    from server.extraction.locate import LocatedStatements
    from server.extraction.tier3_ai import select_statement_pages

    pdf_path = tmp_path / 'three_stmt.pdf'
    doc = pymupdf.open()
    long_line = 'Operating line item description with comparative figures 100,000 200,000 300,000\n'
    for txt in (
        'Cover Page',
        'Statement of Profit or Loss\nGroup\nRevenue 1,000\n' + (long_line * 55),
        'Basic Earnings Per Share 1.20\nProfit attributable to owners 100',
        'Statement of Financial Position\nGroup\nTotal Assets 2,000\nTotal Equity 1,200\n' + (long_line * 55),
        'Statement of Cash Flows\nGroup\nNet cash from operating activities 150\n' + (long_line * 55),
    ):
        page = doc.new_page()
        page.insert_text((50, 50), txt)
    doc.save(str(pdf_path))
    doc.close()

    fake_loc = LocatedStatements(comprehensive_income=[2], financial_position=[4], cash_flows=[5])
    with patch('server.extraction.tier3_ai.locate_statements', return_value=fake_loc):
        ctx = select_statement_pages(str(pdf_path), max_pages=8)
        assert ctx['pages'] == [1, 2, 3, 4]
        assert len(ctx['combined_text']) <= 9500
        assert len(ctx['combined_text_large']) > len(ctx['combined_text'])
        assert len(ctx['combined_text_large']) <= 22000


def test_vision_fallback_on_missing_required(memory_db, tmp_path):
    from unittest.mock import patch

    pdf_file = tmp_path / 'vis.pdf'
    pdf_file.write_bytes(b'%PDF-1.4\n')
    comp = CompanyRecord(symbol='VIS1.N0000', name='Vision Fallback PLC', sector='Capital Goods', quantity_issued=100_000_000.0)
    upsert_company(comp)

    partial_payload = _base_payload()
    del partial_payload.fields['operating_cash_flow']
    full_payload = _base_payload()
    texts = _page_texts()
    ctx = {'page_texts': texts, 'combined_text': '\n'.join(texts.values()), 'is_image_only': False}

    with patch(
        'server.extraction.tier3_verifier.extract_with_tier3_ai',
        return_value=(full_payload, {'provider': 'gemini:gemini-2.5-flash-lite', 'context': ctx, 'is_image_only': True}),
    ) as vis_mock:
        ok, msg, rep_id = verify_and_persist_tier3(
            pdf_path=str(pdf_file),
            company=comp,
            fiscal_year=2026,
            period='Annual',
            payload=partial_payload,
            meta={'provider': 'groq:openai/gpt-oss-120b', 'is_image_only': False, 'context': ctx},
        )
        assert vis_mock.call_count == 1
        assert vis_mock.call_args.kwargs['force_vision'] is True
        assert ok is True
        assert rep_id is not None


def test_dash_placeholder_normalization_and_non_bank_finance_fallback(memory_db):
    p = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        fields={
            'revenue': {'value': 1000.0, 'raw_verbatim': '1,000', 'page': 1},
            'net_interest_income': {'value': '-', 'raw_verbatim': '-', 'page': 1},
            'net_profit': {'value': 120.0, 'raw_verbatim': '120', 'page': 1},
            'eps_basic': {'value': 1.20, 'raw_verbatim': '1.20', 'page': 1},
            'total_assets': {'value': 2000.0, 'raw_verbatim': '2,000', 'page': 2},
            'total_equity': {'value': 1200.0, 'raw_verbatim': '1,200', 'page': 2},
            'total_liabilities': {'value': 800.0, 'raw_verbatim': '800', 'page': 2},
            'operating_cash_flow': {'value': 150.0, 'raw_verbatim': '150', 'page': 3},
        },
    )
    assert 'net_interest_income' not in p.fields

    comp = CompanyRecord(symbol='FCT.N0000', name='First Capital Treasuries', sector='Diversified Financials', quantity_issued=100_000.0)
    upsert_company(comp)
    texts = {
        1: 'Group\nRevenue 1,000\nProfit for the period 120\nBasic EPS 1.20',
        2: 'Total assets 2,000\nTotal equity 1,200\nTotal liabilities 800',
        3: 'Net cash from operating activities 150',
    }
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2026,
        period='Q1',
        payload=p,
        meta={'provider': 'gemini:gemini-2.5-flash-lite', 'is_image_only': False, 'context': {'page_texts': texts, 'combined_text': '\n'.join(texts.values())}},
    )
    assert ok is True
    assert rep_id is not None


def test_groq_per_key_serialization_429_wait_retry_and_single_error_log(memory_db):
    import threading
    import time
    from unittest.mock import patch
    from server.extraction.key_pool import _parse_reset_seconds, acquire_key_slot, add_api_key
    from server.extraction.tier3_ai import extract_with_tier3_ai
    from server.services.error_logger import list_system_error_logs

    assert _parse_reset_seconds({}, 'Rate limit reached. Please try again in 26.4s.') == 28

    k = add_api_key(provider='groq', label='Groq Serial', api_key='gsk_Serial1234', priority=1)
    active = 0
    max_seen = 0
    guard = threading.Lock()

    def _worker():
        nonlocal active, max_seen
        with acquire_key_slot(k['id'], 'groq'):
            with guard:
                active += 1
                max_seen = max(max_seen, active)
            time.sleep(0.03)
            with guard:
                active -= 1

    threads = [threading.Thread(target=_worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max_seen == 1

    calls = 0

    def fake_groq(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            err = RuntimeError('HTTP 429: Please try again in 2.5s')
            setattr(err, 'status_code', 429)
            raise err
        return _base_payload(), 100, {}

    def fake_sleep(secs):
        memory_db.execute("UPDATE api_key_pool SET cooldown_until = NULL, last_status = 'ready'")
        memory_db.commit()

    fake_ctx = {'pages': [0], 'page_texts': {0: 'Revenue 100'}, 'combined_text': 'Revenue 100', 'is_image_only': False, 'page_images': {}, 'located': None}
    with patch('server.extraction.tier3_ai.select_statement_pages', return_value=fake_ctx), \
         patch('server.extraction.tier3_ai._call_openai_compat', side_effect=fake_groq), \
         patch('server.extraction.tier3_ai.time.sleep', side_effect=fake_sleep) as sleep_mock:
        payload, meta = extract_with_tier3_ai('dummy.pdf', 'LOG1.N0000', 2026, 'Q1', report_id='rep-log-1')
        assert payload is not None
        assert calls == 2
        assert sleep_mock.called

    logs = list_system_error_logs(ticker='LOG1.N0000', unresolved_only=False)['items']
    assert len(logs) == 1
    assert logs[0]['report_id'] == 'rep-log-1'
    assert logs[0]['key_label'] == 'Groq Serial'
    assert logs[0]['error_type'] == 'http_429'


def test_select_statement_pages_mixed_image_rgem_and_annual_scan(tmp_path):
    import pymupdf
    from server.extraction.tier3_ai import select_statement_pages

    mixed_pdf = tmp_path / 'mixed_pap.pdf'
    doc = pymupdf.open()
    p0 = doc.new_page()
    p0.insert_text((50, 50), 'PANASIAN POWER PLC\nINTERIM CONDENSED FINANCIAL STATEMENTS')
    doc.new_page()
    p2 = doc.new_page()
    p2.insert_text((50, 50), 'STATEMENT OF COMPREHENSIVE INCOME\nGroup\nRevenue 500,000\nCost of Sales (300,000)\nGross Profit 200,000\nOperating Profit 120,000\nProfit before tax 110,000\nProfit for the period 100,000\nEarnings per share 1.25')
    p3 = doc.new_page()
    p3.insert_text((50, 50), 'STATEMENT OF CASHFLOWS\nCash flows from operating activities\nOperating profit before working capital changes 120,000\nNet cash generated from operating activities 80,000\nCash at end of period 150,000')
    doc.save(str(mixed_pdf))
    doc.close()

    ctx_mixed = select_statement_pages(str(mixed_pdf), max_pages=6)
    assert 1 in ctx_mixed['pages']
    assert 1 in ctx_mixed['page_images']
    assert ctx_mixed['is_image_only'] is False

    rgem_pdf = tmp_path / 'rgem.pdf'
    doc2 = pymupdf.open()
    q0 = doc2.new_page()
    q0.insert_text((50, 50), 'COMPREHENSIVE INCOME STATEMENT\nRevenue 120,000\nProfit for the period 20,000')
    q1 = doc2.new_page()
    q1.insert_text((50, 50), 'FINANCIAL POSITION AS AT 31st December 2025\nTotal Assets 900,000\nTotal Equity 600,000\nTotal Liabilities 300,000')
    q2 = doc2.new_page()
    q2.insert_text((50, 50), 'STATEMENT OF CASH FLOWS\nOperating activities 40,000')
    doc2.save(str(rgem_pdf))
    doc2.close()

    ctx_rgem = select_statement_pages(str(rgem_pdf), max_pages=6)
    assert 1 in ctx_rgem['pages']
    assert 'total assets 900,000' in ctx_rgem['combined_text'].lower()

    annual_pdf = tmp_path / 'mfpe_annual.pdf'
    doc3 = pymupdf.open()
    for i in range(46):
        pg = doc3.new_page()
        if i == 10:
            pg.insert_text((50, 50), 'FINANCIAL HIGHLIGHTS - GROUP\nStatement of Profit or Loss summary\nRevenue 500,000')
        else:
            pg.insert_text((50, 50), f'Annual Report Narrative Page {i}')
    p46 = doc3.new_page()
    p46.insert_text((50, 50), 'STATEMENT OF PROFIT OR LOSS\nGroup\nRevenue 500,000\nProfit for the period 90,000\nEarnings per share 2.50')
    p47 = doc3.new_page()
    p47.insert_text((50, 50), 'STATEMENT OF FINANCIAL POSITION\nGroup\nTotal Assets 800,000\nTotal Equity 500,000\nTotal Liabilities 300,000')
    p48 = doc3.new_page()
    p48.insert_text((50, 50), 'STATEMENT OF CASH FLOWS\nGroup\nOperating activities 110,000')
    doc3.save(str(annual_pdf))
    doc3.close()

    ctx_ann = select_statement_pages(str(annual_pdf), max_pages=6)
    assert 46 in ctx_ann['pages']
    assert 47 in ctx_ann['pages']
    assert 48 in ctx_ann['pages']
    assert 10 not in ctx_ann['pages']


def test_dash_nil_grounding_and_partial_db_merge_fallback(memory_db):
    from server.extraction.tier3_ai import Tier3ExtractionPayload, Tier3ExtractedField
    from server.extraction.tier3_verifier import gate1_verbatim_grounding, verify_and_persist_tier3
    from server.models import CompanyRecord

    page_texts = {
        0: 'Group\nRevenue 500,000\nProfit for the period 80,000\nEarnings per share 1.60\nOperating activities 95,000'
    }
    payload_dash = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        cf_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=500000.0, raw_verbatim='500,000', label_verbatim='Revenue', page=0),
            'net_interest_income': Tier3ExtractedField(value=0.0, raw_verbatim='-', label_verbatim='Net interest income', page=0),
            'total_assets': Tier3ExtractedField(value=0.0, raw_verbatim='-', label_verbatim='Total assets', page=0),
        },
    )
    assert gate1_verbatim_grounding(payload_dash, page_texts, False, sector_profile='general') is None

    payload_bad = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        cf_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=999999.0, raw_verbatim='999,999', label_verbatim='Revenue', page=0),
        },
    )
    assert gate1_verbatim_grounding(payload_bad, page_texts, False, sector_profile='general') == 'verbatim_hallucination(revenue:999,999)'

    memory_db.execute(
        "INSERT INTO companies (symbol, name, sector, quantity_issued, market_cap) VALUES ('MRG.N0000', 'Merge Hotel PLC', 'Consumer Services', 50000000, 1000000000)"
    )
    memory_db.execute(
        """INSERT INTO reports (id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, total_equity, total_liabilities, eps, operating_cash_flow, extraction_status, status, units_source, created_at)
           VALUES ('rep-mrg-1', 'MRG.N0000', 2025, 'Q1', 'Group', NULL, NULL, 1200000000, 700000000, 500000000, NULL, NULL, 'needs_review', 'needs_review', 'auto', '2026-01-01T00:00:00Z')"""
    )
    memory_db.commit()

    payload_partial = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        cf_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=500000.0, raw_verbatim='500,000', label_verbatim='Revenue', page=0),
            'profit_for_period': Tier3ExtractedField(value=80000.0, raw_verbatim='80,000', label_verbatim='Profit for the period', page=0),
            'eps_basic': Tier3ExtractedField(value=1.60, raw_verbatim='1.60', label_verbatim='Earnings per share', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=95000.0, raw_verbatim='95,000', label_verbatim='Operating activities', page=0),
            'net_interest_income': Tier3ExtractedField(value=0.0, raw_verbatim='-', label_verbatim='Net interest income', page=0),
            'total_assets': Tier3ExtractedField(value=0.0, raw_verbatim='-', label_verbatim='Total assets', page=0),
        },
    )
    ok, msg, rid = verify_and_persist_tier3(
        pdf_path='nonexistent.pdf',
        company=CompanyRecord(symbol='MRG.N0000', name='Merge Hotel PLC', sector='Consumer Services', quantity_issued=50000000, market_cap=1000000000),
        fiscal_year=2025,
        period='Q1',
        payload=payload_partial,
        meta={'provider': 'gemini:gemini-2.5-flash-lite', 'is_image_only': False, 'context': {'page_texts': page_texts, 'combined_text': page_texts[0]}},
        existing_report_id=None,
    )
    assert ok is True, msg
    assert rid == 'rep-mrg-1'
