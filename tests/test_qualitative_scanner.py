from unittest.mock import MagicMock, patch
import pymupdf
import pytest
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.extraction.key_pool import add_api_key, list_api_keys_masked
from server.extraction.qualitative_scanner import (
    CatalystItem,
    OneOffItem,
    QualitativeScanPayload,
    RedFlagItem,
    compute_normalized_metrics,
    ground_qualitative_payload,
    scan_report_qualitative,
    select_qualitative_pages,
)


@pytest.fixture()
def memory_db():
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def test_select_qualitative_pages_and_budgets(tmp_path):
    pdf_path = tmp_path / 'qual.pdf'
    doc = pymupdf.open()
    for i in range(10):
        p = doc.new_page()
        if i == 1:
            p.insert_text((50, 50), 'Independent Auditor Report\nGoing Concern emphasis of matter\n' + ('Note text 12345 ' * 120))
        elif i == 4:
            p.insert_text((50, 50), 'Other Income\nFair Value Gain on investment property Rs. 500 Mn\n' + ('Detail row 999 ' * 120))
        elif i == 7:
            p.insert_text((50, 50), 'Contingent Liabilities and Litigation\nPending tax appeal\n')
        else:
            p.insert_text((50, 50), f'Routine schedule page {i + 1}\n')
    doc.save(str(pdf_path))
    doc.close()

    ctx = select_qualitative_pages(str(pdf_path), max_pages=6)
    assert ctx['num_pages'] == 10
    assert 2 in ctx['pages']
    assert 5 in ctx['pages']
    assert 8 in ctx['pages']
    assert len(ctx['pages']) <= 6
    assert len(ctx['compact_text']) <= 9000
    assert len(ctx['large_text']) <= 20000


def test_verbatim_grounding_rejects_hallucinated_quotes_and_bad_pages():
    page_texts = {
        2: 'Independent Auditor Report. The Group has a material uncertainty related to Going Concern due to debt maturity.',
        5: 'Other income includes a one-off Fair Value Gain on investment property of Rs. 250,000,000.',
    }
    payload = QualitativeScanPayload(
        one_off_items=[
            OneOffItem(
                category='fair_value_gain',
                description='Investment property revaluation gain',
                amount_lkr=250_000_000.0,
                direction='gain',
                page=5,
                quote='Fair Value Gain on investment property of Rs. 250,000,000',
            ),
            OneOffItem(
                category='disposal',
                description='Hallucinated disposal',
                amount_lkr=999_000_000.0,
                direction='gain',
                page=99,
                quote='Made up quote not in PDF',
            ),
        ],
        red_flags=[
            RedFlagItem(
                severity='high',
                category='going_concern',
                summary='Going concern uncertainty',
                page=2,
                quote='material uncertainty related to going concern due to debt maturity',
            ),
            RedFlagItem(
                severity='high',
                category='litigation',
                summary='Fake lawsuit',
                page=2,
                quote='Nonexistent lawsuit quote',
            ),
        ],
        catalysts=[
            CatalystItem(summary='Fake catalyst', page=1, quote='Not present in text'),
        ],
        overall_risk_level='high_risk',
        summary_short='Audit flagged going concern; one-off fair value gain noted.',
    )

    grounded, total_net = ground_qualitative_payload(payload, page_texts, num_pages=6)
    assert len(grounded.one_off_items) == 1
    assert grounded.one_off_items[0].description == 'Investment property revaluation gain'
    assert total_net == 250_000_000.0
    assert len(grounded.red_flags) == 1
    assert grounded.red_flags[0].category == 'going_concern'
    assert len(grounded.catalysts) == 0
    assert grounded.overall_risk_level == 'high_risk'


def test_normalized_net_profit_and_pe_materiality():
    norm = compute_normalized_metrics(
        reported_net_profit=1_000_000_000.0,
        total_one_off_net_lkr=400_000_000.0,
        market_cap=6_000_000_000.0,
    )
    assert norm['has_material_one_off'] is True
    assert norm['one_off_impact_pct'] == 40.0
    assert norm['normalized_net_profit'] == 600_000_000.0
    assert norm['reported_pe'] == 6.0
    assert norm['normalized_pe'] == 10.0

    immaterial = compute_normalized_metrics(
        reported_net_profit=1_000_000_000.0,
        total_one_off_net_lkr=50_000_000.0,
        market_cap=6_000_000_000.0,
    )
    assert immaterial['has_material_one_off'] is False
    assert immaterial['normalized_pe'] is None


def test_qualitative_api_endpoints_screener_and_key_pool_resilience(memory_db, tmp_path):
    pdf_path = tmp_path / 'sample_qual.pdf'
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 50), 'Other Income\nGain on disposal of subsidiary Rs. 300,000,000 during the year.')
    doc.save(str(pdf_path))
    doc.close()

    now = '2026-12-14T00:00:00Z'
    memory_db.execute(
        "INSERT INTO companies (symbol, name, sector, market_cap, quantity_issued) VALUES ('QUAL.N0000', 'Qual PLC', 'Capital Goods', 5000000000, 100000000)"
    )
    memory_db.execute(
        """
        INSERT INTO reports (
            id, symbol, fiscal_year, period, level, pdf_path, extraction_status, net_profit, created_at
        ) VALUES ('rep-qual-1', 'QUAL.N0000', 2026, 'Annual', 'Group', ?, 'auto_verified', 1000000000.0, ?)
        """,
        (str(pdf_path), now),
    )
    memory_db.commit()

    k = add_api_key(provider='groq', label='Groq Qual', api_key='gsk_QualTest1234', priority=1)

    bad_resp = MagicMock()
    bad_resp.status_code = 200
    bad_resp.headers = {}
    bad_resp.json.return_value = {'usage': {'total_tokens': 10}, 'choices': [{'message': {'content': 'not json at all'}}]}

    with patch('server.extraction.qualitative_scanner.requests.post', return_value=bad_resp):
        with pytest.raises(RuntimeError):
            scan_report_qualitative('QUAL.N0000')
    key_row = next(x for x in list_api_keys_masked() if x['id'] == k['id'])
    assert key_row['last_status'] == 'ready'

    good_json = (
        '{"one_off_items":[{"category":"disposal","description":"Subsidiary disposal gain",'
        '"amount_lkr":300000000,"direction":"gain","page":1,'
        '"quote":"Gain on disposal of subsidiary Rs. 300,000,000 during the year"}],'
        '"red_flags":[],"catalysts":[],"overall_risk_level":"watch",'
        '"summary_short":"Material one-off disposal gain boosted reported profit."}'
    )
    good_resp = MagicMock()
    good_resp.status_code = 200
    good_resp.headers = {}
    good_resp.json.return_value = {'usage': {'total_tokens': 80}, 'choices': [{'message': {'content': good_json}}]}

    client = TestClient(create_app())
    with patch('server.extraction.qualitative_scanner.requests.post', return_value=good_resp):
        res = client.post('/api/qualitative/scan/QUAL.N0000?force=true')
        assert res.status_code == 200
        body = res.json()
        assert body['scan']['overall_risk_level'] == 'watch'
        assert body['normalized']['has_material_one_off'] is True
        assert body['normalized']['reported_pe'] == 5.0
        assert body['normalized']['normalized_pe'] == 7.14

    get_res = client.get('/api/qualitative/QUAL.N0000')
    assert get_res.status_code == 200
    assert get_res.json()['scan']['report_id'] == 'rep-qual-1'

    st_res = client.get('/api/qualitative/status')
    assert st_res.status_code == 200
    assert 'running' in st_res.json()

    scr_res = client.get('/api/screener')
    assert scr_res.status_code == 200
    qual_row = next(r for r in scr_res.json()['items'] if r['symbol'] == 'QUAL.N0000')
    assert qual_row['overall_risk_level'] == 'watch'
    assert qual_row['red_flag_count'] == 0
    assert qual_row['has_material_one_off'] is True


def test_phase15_fair_value_outlier_trimming_cap_and_mos_buy_guard():
    from server.db.pipelines import apply_valuation_and_core_guards, compute_fair_value_and_risk

    fv_trim = compute_fair_value_and_risk(
        price=100.0,
        sector='Capital Goods',
        db_metrics={'graham_number': 110.0, 'roe': 15.0, 'dividend_yield': 5.5},
        report={'eps': 10.0, 'total_equity': 1000.0, 'shares_outstanding': 10.0, 'current_assets': 500.0, 'total_liabilities': 100.0},
    )
    assert fv_trim['valuation_models']['ddm']['value'] < 100.0
    assert fv_trim['fair_value'] < 200.0

    fv_cap = compute_fair_value_and_risk(
        price=10.0,
        sector='Capital Goods',
        db_metrics={'graham_number': 200.0},
        report={'eps': 20.0, 'total_equity': 1000.0, 'shares_outstanding': 10.0},
    )
    assert fv_cap['fair_value'] == 50.0
    assert fv_cap['valuation_confidence'] == 'low'
    assert '5.0x' in (fv_cap['valuation_guard_reason'] or '')

    fv_overvalued = {'margin_of_safety_pct': -45.0, 'used_core_earnings': False}
    r, sg, fl, reason = apply_valuation_and_core_guards(
        rating='Buy',
        safety_grade='Safe',
        flags=[],
        fv=fv_overvalued,
    )
    assert r == 'Hold'
    assert sg == 'Safe'
    assert reason == 'Capped: Overvalued (MOS <= -30%)'
    assert 'Capped: Overvalued (MOS <= -30%)' in fl


def test_phase15_core_earnings_adjusts_fair_value_and_caps_negative_core():
    from server.db.pipelines import apply_valuation_and_core_guards, compute_fair_value_and_risk

    fv_core = compute_fair_value_and_risk(
        price=100.0,
        sector='Capital Goods',
        db_metrics={'graham_number': 250.0, 'roe': 20.0},
        report={'eps': 20.0, 'net_profit': 200_000_000.0, 'total_equity': 1_000_000_000.0, 'shares_outstanding': 10_000_000.0},
        qual_summary={'has_material_one_off': True, 'total_one_off_net_lkr': 150_000_000.0},
    )
    assert fv_core['used_core_earnings'] is True
    assert fv_core['implied_eps'] == 5.0
    assert fv_core['core_pe'] == 20.0
    assert fv_core['fair_value'] < 250.0

    fv_neg = compute_fair_value_and_risk(
        price=100.0,
        sector='Capital Goods',
        db_metrics={'graham_number': 250.0},
        report={'eps': 10.0, 'net_profit': 100_000_000.0, 'total_equity': 1_000_000_000.0, 'shares_outstanding': 10_000_000.0},
        qual_summary={'has_material_one_off': True, 'total_one_off_net_lkr': 120_000_000.0},
    )
    r, sg, fl, reason = apply_valuation_and_core_guards(
        rating='Buy',
        safety_grade='Safe',
        flags=[],
        fv=fv_neg,
    )
    assert r == 'Hold'
    assert sg == 'Caution'
    assert reason == 'Core earnings negative ex-one-off gain'


def test_p2_missing_quality_incomplete_pillars_and_low_confidence_cap() -> None:
    from server.db.pipelines import apply_valuation_and_core_guards
    from server.models import CompanyRecord, PriceBar, ReportRecord, ScoringInput
    from server.services.calibration import apply_overrides_to_rating
    from server.services.scoring import compute_stock_score

    r_missing_q, ov_missing_q = apply_overrides_to_rating(
        'Strong Buy',
        [],
        confidence='High',
        scored_pillars=['valuation', 'growth', 'momentum'],
    )
    assert r_missing_q == 'Hold'
    assert any('Quality pillar unscored' in o for o in ov_missing_q)

    r_incomplete, ov_incomplete = apply_overrides_to_rating(
        'Buy',
        [],
        confidence='Medium',
        scored_pillars=['valuation', 'quality'],
    )
    assert r_incomplete == 'Hold'
    assert any('Fewer than 3 scored pillars' in o for o in ov_incomplete)

    r_low_conf, ov_low_conf = apply_overrides_to_rating(
        'Strong Buy',
        [],
        confidence='Low',
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert r_low_conf == 'Hold'
    assert any('Low data confidence' in o for o in ov_low_conf)

    r_ok, ov_ok = apply_overrides_to_rating(
        'Buy',
        [],
        confidence='Medium',
        scored_pillars=['valuation', 'quality', 'momentum'],
    )
    assert r_ok == 'Buy'
    assert ov_ok == []

    prices = [PriceBar(symbol='TEST.N0000', date=f'2026-11-{d:02d}', close=50.0, volume=10000, turnover=500000.0) for d in range(1, 25)]
    report = ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=1_000_000_000.0,
        net_profit=200_000_000.0,
        total_assets=1_000_000_000.0,
        total_liabilities=200_000_000.0,
        total_equity=800_000_000.0,
        eps=10.0,
        operating_cash_flow=220_000_000.0,
        shares_outstanding=20_000_000.0,
        units_source='auto',
        units_multiplier=1,
        status='valid',
        extraction_status='auto_verified',
    )
    score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='TEST.N0000', name='Test Co', sector='Capital Goods', market_cap=1_000_000_000.0),
            reports=[report],
            prices=prices,
        )
    )
    assert score.confidence == 'Low'
    assert score.composite is not None and score.composite >= 60.0
    scored_pillars = [
        k
        for k, p in score.pillars.items()
        if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
    ]
    guarded_rating, _, guarded_flags, guard_reason = apply_valuation_and_core_guards(
        rating=score.rating,
        safety_grade=score.drivers.safety_grade,
        flags=list(score.flags),
        fv={'margin_of_safety_pct': 20.0, 'used_core_earnings': False},
        confidence=score.confidence,
        scored_pillars=scored_pillars,
    )
    assert guarded_rating == 'Hold'
    assert 'Low Data Confidence' in guarded_flags
    assert guard_reason is not None and 'Low data confidence' in guard_reason
