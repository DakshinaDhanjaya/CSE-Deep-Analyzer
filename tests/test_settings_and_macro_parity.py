from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from server.app import create_app
from server.db.companies import upsert_company
from server.db.connection import close_db, create_database, set_db_for_tests
from server.db.prices import upsert_prices_bulk
from server.db.scores import get_score_by_symbol, upsert_score
from server.models import (
    CompanyRecord,
    PillarScore,
    PriceBar,
    ScoreDriversMetrics,
    ScoreDriversPayload,
    ScoreRecord,
)
from server.services.macro_regime import (
    _filter_allowlisted_sources,
    apply_bounded_macro_rating_adjustment,
    refresh_macro_regime_with_ai,
    snap_rubric_tier,
)
from server.services.macro_sources import compute_deterministic_macro_factors


@pytest.fixture
def parity_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / 'parity_test.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    set_db_for_tests(None)
    conn = create_database(str(db_file))
    set_db_for_tests(conn)

    upsert_company(CompanyRecord(symbol='HNB.N0000', name='Hatton National Bank', sector='Banks', quantity_issued=400_000_000.0))
    upsert_company(CompanyRecord(symbol='TRAP.N0000', name='Trap Holdings', sector='FOOD BEVERAGE & TOBACCO', quantity_issued=50_000_000.0))

    upsert_score(
        ScoreRecord(
            symbol='HNB.N0000',
            composite=74.0,
            rating='Buy',
            confidence='High',
            pillars={
                'valuation': PillarScore(key='valuation', label='Valuation', score=76.0, weight=0.3, effective_weight=0.3),
                'quality': PillarScore(key='quality', label='Quality', score=75.0, weight=0.3, effective_weight=0.3),
                'growth': PillarScore(key='growth', label='Growth', score=70.0, weight=0.2, effective_weight=0.2),
                'momentum': PillarScore(key='momentum', label='Momentum', score=65.0, weight=0.2, effective_weight=0.2),
            },
            drivers=ScoreDriversPayload(
                rating_eligible=True,
                safety_grade='Safe',
                liquidity_penalty=0.5,
                metrics=ScoreDriversMetrics(pe=5.5, pb=0.85, roe=18.0, dividend_yield=5.0, debt_equity=0.4),
            ),
            flags=[],
            computed_at='2026-12-15T00:00:00Z',
        )
    )
    upsert_score(
        ScoreRecord(
            symbol='TRAP.N0000',
            composite=32.0,
            rating='Sell',
            confidence='High',
            pillars={
                'valuation': PillarScore(key='valuation', label='Valuation', score=30.0, weight=0.3, effective_weight=0.3),
                'quality': PillarScore(key='quality', label='Quality', score=25.0, weight=0.3, effective_weight=0.3),
                'growth': PillarScore(key='growth', label='Growth', score=35.0, weight=0.2, effective_weight=0.2),
                'momentum': PillarScore(key='momentum', label='Momentum', score=40.0, weight=0.2, effective_weight=0.2),
            },
            drivers=ScoreDriversPayload(
                rating_eligible=True,
                safety_grade='High Risk',
                liquidity_penalty=4.0,
                metrics=ScoreDriversMetrics(pe=30.0, pb=3.0, roe=-5.0, dividend_yield=0.0, debt_equity=2.5),
                red_flags=['Negative Equity'],
            ),
            flags=['Negative Equity'],
            computed_at='2026-12-15T00:00:00Z',
        )
    )

    bars = []
    for sym, px in [('HNB.N0000', 400.0), ('TRAP.N0000', 25.0)]:
        for d in range(1, 31):
            bars.append(PriceBar(symbol=sym, date=f'2026-11-{d:02d}', close=px + d * 0.2, volume=10000, turnover=px * 10000))
    upsert_prices_bulk(bars)

    app = create_app()
    client = TestClient(app)
    yield client, db_file
    set_db_for_tests(None)
    close_db()


def test_settings_persistence_across_db_reconnect(parity_client) -> None:
    client, db_file = parity_client
    put_res = client.put(
        '/api/settings',
        json={
            'stale_filing_warn_days': 95,
            'optimizer_risk_profile': 'growth',
            'optimizer_capital_lkr': 250000.0,
            'optimizer_monthly_sip_lkr': 15000.0,
            'optimizer_horizon_years': 5.0,
            'optimizer_dividend_wht_pct': 15.0,
            'optimizer_expected_inflation_pct': 6.0,
            'optimizer_enable_macro_overlay': True,
        },
    )
    assert put_res.status_code == 200

    set_db_for_tests(None)
    close_db()
    reconnected = create_database(str(db_file))
    set_db_for_tests(reconnected)

    get_res = client.get('/api/settings')
    assert get_res.status_code == 200
    data = get_res.json()
    assert data['stale_filing_warn_days'] == 95
    assert data['optimizer_risk_profile'] == 'growth'
    assert data['optimizer_capital_lkr'] == 250000.0
    assert data['optimizer_monthly_sip_lkr'] == 15000.0
    assert data['optimizer_horizon_years'] == 5.0
    assert data['optimizer_expected_inflation_pct'] == 6.0


def test_macro_override_propagation_and_three_way_parity(parity_client) -> None:
    client, _ = parity_client

    ov_res = client.post(
        '/api/macro-regime/override',
        json={
            'factors': {
                'interest_rates_cbsl': 0.85,
                'fiscal_imf_tax_policy': 0.80,
                'political_stability': 0.70,
            },
            'summary': 'Strong easing & IMF stability',
        },
    )
    assert ov_res.status_code == 200
    assert ov_res.json()['source'] == 'manual_override'

    hnb_score_row = get_score_by_symbol('HNB.N0000')
    assert hnb_score_row is not None
    assert hnb_score_row.macro_impact_score is not None
    assert hnb_score_row.macro_stance is not None

    screener_res = client.get('/api/screener')
    assert screener_res.status_code == 200
    s_items = {r['symbol']: r for r in screener_res.json()['items']}
    hnb_scr = s_items['HNB.N0000']
    assert s_items['TRAP.N0000']['sector'] == 'Food, Beverage & Tobacco'

    sig_res = client.get('/api/signals/HNB.N0000')
    assert sig_res.status_code == 200
    hnb_sig = sig_res.json()['macro_impact']

    opt_res = client.post(
        '/api/portfolio-optimizer/analyze',
        json={
            'risk_profile': 'balanced',
            'mode': 'new_portfolio',
            'investment_capital_lkr': 200000.0,
            'target_holdings_count': 3,
            'enable_macro_overlay': True,
        },
    )
    assert opt_res.status_code == 200
    opt_allocs = {a['symbol']: a for a in opt_res.json()['allocations']}
    assert 'HNB.N0000' in opt_allocs
    hnb_opt = opt_allocs['HNB.N0000']

    assert hnb_scr['macro_impact_score'] == hnb_sig['macro_impact_score'] == hnb_opt['macro_impact_score']
    assert hnb_scr['macro_stance'] == hnb_sig['macro_stance'] == hnb_opt['macro_stance']
    assert hnb_scr['sector'] == sig_res.json()['company']['sector'] == hnb_opt['sector']

    reset_res = client.post('/api/macro-regime/reset')
    assert reset_res.status_code == 200
    assert reset_res.json()['source'] != 'manual_override'


def test_macro_never_turns_red_flagged_stock_into_buy() -> None:
    adj_comp, adj_rating = apply_bounded_macro_rating_adjustment(
        32.0,
        'Sell',
        True,
        ['Negative Equity'],
        95.0,
    )
    assert adj_comp == 37.7
    assert adj_rating == 'Sell'


def test_deterministic_macro_scoring_zero_drift_and_rubric_tiers(parity_client, monkeypatch: pytest.MonkeyPatch) -> None:
    sample_indicators = {
        'cbsl_opr_pct': {'key': 'cbsl_opr_pct', 'label': 'CBSL OPR', 'value': 8.0, 'unit': '%', 'as_of_date': '2026-12-15', 'source_org': 'Central Bank of Sri Lanka', 'source_url': 'https://www.cbsl.gov.lk'},
        'cbsl_ccpi_yoy_pct': {'key': 'cbsl_ccpi_yoy_pct', 'label': 'CBSL CCPI', 'value': 2.1, 'unit': '%', 'as_of_date': '2026-12-15', 'source_org': 'Central Bank of Sri Lanka', 'source_url': 'https://www.cbsl.gov.lk'},
        'wb_fx_reserves_usd': {'key': 'wb_fx_reserves_usd', 'label': 'Reserves', 'value': 6_100_000_000.0, 'unit': 'USD', 'as_of_date': '2026', 'source_org': 'World Bank', 'source_url': 'https://api.worldbank.org'},
        'imf_gdp_growth_pct': {'key': 'imf_gdp_growth_pct', 'label': 'IMF GDP', 'value': 4.2, 'unit': '%', 'as_of_date': '2026', 'source_org': 'IMF DataMapper', 'source_url': 'https://www.imf.org'},
    }
    sample_sources = [
        {'organization': 'Central Bank of Sri Lanka', 'title': 'CBSL', 'url': 'https://www.cbsl.gov.lk', 'date': '2026-12-15'},
        {'organization': 'IMF DataMapper', 'title': 'IMF', 'url': 'https://www.imf.org', 'date': '2026'},
    ]

    det1 = compute_deterministic_macro_factors(sample_indicators)
    det2 = compute_deterministic_macro_factors(sample_indicators)
    assert det1 == det2

    assert snap_rubric_tier(0.72) == 0.5
    assert snap_rubric_tier(-0.81) == -1.0
    assert snap_rubric_tier(0.12) == 0.0

    filtered_src = _filter_allowlisted_sources([
        {'organization': 'CBSL', 'title': 'OPR', 'url': 'https://www.cbsl.gov.lk/opr', 'date': '2026-12-15'},
        {'organization': 'Random Blog', 'title': 'Rumor', 'url': 'https://random-rumor-blog.xyz/post', 'date': '2026-12-15'},
    ])
    assert len(filtered_src) == 1
    assert filtered_src[0]['organization'] == 'CBSL'

    monkeypatch.setattr('server.services.macro_regime.fetch_all_official_indicators', lambda force_live=True: (sample_indicators, sample_sources))
    monkeypatch.setattr('server.services.macro_regime.select_ordered_keys', lambda is_image_only=False: [])

    r1 = refresh_macro_regime_with_ai(force=True)
    r2 = refresh_macro_regime_with_ai(force=False)
    r3 = refresh_macro_regime_with_ai(force=True)

    assert r1['snapshot']['source'] == 'official_grounded'
    assert r2['cached_today'] is True
    assert r1['snapshot']['overall_macro_score'] == r2['snapshot']['overall_macro_score'] == r3['snapshot']['overall_macro_score']
    assert r1['snapshot']['volatility_multiplier'] == r2['snapshot']['volatility_multiplier'] == r3['snapshot']['volatility_multiplier']
    assert r1['snapshot']['factors'] == r2['snapshot']['factors'] == r3['snapshot']['factors']
    assert 'cbsl_opr_pct' in r1['snapshot']['official_indicators']
    assert len(r1['snapshot']['sources']) == 3


def test_tightening_cbsl_and_elevated_ccpi_score_negative() -> None:
    empty_det = compute_deterministic_macro_factors({})
    for k in ('interest_rates_cbsl', 'fx_lkr_stability', 'inflation_purchasing_power', 'external_tourism_commodities'):
        assert empty_det[k]['score'] == 0.0

    tight_indicators = {
        'cbsl_opr_pct': {'value': 9.0},
        'cbsl_policy_stance': {'value': None, 'text_value': 'tightening'},
        'cbsl_srr_pct': {'value': 3.0},
        'ccpi_yoy_pct': {'value': 8.3},
        'imf_cpi_yoy_pct': {'value': 3.2},
    }
    tight_det = compute_deterministic_macro_factors(tight_indicators)
    assert tight_det['interest_rates_cbsl']['score'] < -0.25
    assert tight_det['interest_rates_cbsl']['trend'] == 'Tightening'
    assert tight_det['inflation_purchasing_power']['score'] < -0.35
    assert 'Monthly CCPI' in tight_det['inflation_purchasing_power']['rationale']


def test_multicall_gemini_only_pipeline_and_source_tiers(parity_client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr('server.services.macro_regime.fetch_all_official_indicators', lambda force_live=True: ({}, []))
    monkeypatch.setattr(
        'server.services.macro_regime.select_ordered_keys',
        lambda is_image_only=False: [
            {'id': 1, 'provider': 'groq', 'model': 'openai/gpt-oss-120b', 'api_key': 'gsk_skip'},
            {'id': 2, 'provider': 'gemini', 'model': 'gemini-3.5-flash-lite', 'api_key': 'AIza_test'},
        ],
    )
    called_providers = []
    seen_temps = []

    def _fake_gemini_call(key_row, prompt):
        called_providers.append(key_row['provider'])
        seen_temps.append(0.0)
        if 'cbsl_opr_pct' in prompt:
            return (
                {
                    'cbsl_opr_pct': 9.0,
                    'cbsl_policy_stance': 'tightening',
                    'cbsl_srr_pct': 3.0,
                    'ccpi_yoy_pct': 8.3,
                    'as_of_date': '2026-12-15',
                    'forward_monetary_outlook': 'CBSL hiked OPR and SRR to curb inflation.',
                    'sources': [
                        {'organization': 'CBSL', 'title': 'Policy Review', 'url': 'https://www.cbsl.gov.lk/mpr', 'date': '2026-12-15'},
                        {'organization': 'Fake Blog', 'title': 'Gossip', 'url': 'https://fake-blog.biz/1', 'date': '2026-12-15'},
                    ],
                },
                100,
                {},
            )
        if 'usd_lkr_spot' in prompt:
            return (
                {
                    'usd_lkr_spot': 312.0,
                    'gross_reserves_usd_bn': 6.0,
                    'remittances_yoy_pct': 10.0,
                    'as_of_date': '2026-12-15',
                    'sources': [
                        {'organization': 'CBSL', 'title': 'External Sector', 'url': 'https://www.cbsl.gov.lk/fx', 'date': '2026-12-15'},
                    ],
                },
                100,
                {},
            )
        if 'imf_eff_review' in prompt:
            return (
                {
                    'imf_eff_review': '5th Review Completed',
                    'sovereign_rating': 'Fitch CCC+ Stable',
                    'forward_fiscal_milestones': ['2028 external debt step-up'],
                    'fiscal_imf_tax_policy': {'score': 0.5, 'confidence': 0.85, 'trend': 'On Track', 'rationale': 'EFF intact'},
                    'political_stability': {'score': 0.5, 'confidence': 0.80, 'trend': 'Stable', 'rationale': 'Budget passed'},
                    'sources': [{'organization': 'IMF', 'title': 'EFF', 'url': 'https://www.imf.org/lka', 'date': '2026-12-01'}],
                },
                100,
                {},
            )
        return (
            {
                'tourism_revenue_yoy_pct': -6.0,
                'fuel_import_shock': -0.4,
                'regime_label': 'Tightening / Inflation Watch',
                'summary': 'CBSL tightened policy amid 8.3% CCPI.',
                'forward_risks': ['Fuel import pressure', 'Tourism slowdown'],
                'sector_tilts': {'Banks': 0.15, 'Consumer Services': -0.20},
                'sector_catalysts': {'Banks': 'Higher NIM', 'Consumer Services': 'Tourism dip'},
                'sources': [{'organization': 'SLTDA', 'title': 'Arrivals', 'url': 'https://www.sltda.gov.lk/stats', 'date': '2026-12-10'}],
            },
            100,
            {},
        )

    monkeypatch.setattr('server.services.macro_regime._call_gemini_grounded', _fake_gemini_call)
    monkeypatch.setattr('server.services.macro_regime.record_key_success', lambda *args, **kwargs: None)

    res = refresh_macro_regime_with_ai(force=True)
    assert res['ai_available'] is True
    assert len(called_providers) == 4
    assert all(p == 'gemini' for p in called_providers)
    assert all(t == 0.0 for t in seen_temps)
    assert res['diagnostics']['calls_succeeded'] == 4
    assert res['diagnostics']['calls_total'] == 4
    assert res['diagnostics']['provider_used'] == 'gemini'

    snap = res['snapshot']
    by_k = {f['key']: f for f in snap['factors']}
    assert by_k['interest_rates_cbsl']['score'] < -0.20
    assert by_k['inflation_purchasing_power']['score'] < -0.35
    assert snap['official_indicators']['cbsl_opr_pct']['source_tier'] == 'Tier 1'
    assert all('fake-blog.biz' not in s['url'] for s in snap['sources'])
    assert len(snap['forward_risks']) >= 2
    assert snap['sector_catalysts']['Banks'] == 'Higher NIM'


def test_macro_429_gemini_failover_to_groq_with_live_evidence(parity_client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr('server.services.macro_regime.fetch_all_official_indicators', lambda force_live=True: ({}, []))
    monkeypatch.setattr(
        'server.services.macro_regime.select_ordered_keys',
        lambda is_image_only=False: [
            {'id': 1, 'provider': 'gemini', 'model': 'gemini-3.5-flash-lite', 'api_key': 'AIza_quota_hit'},
            {'id': 2, 'provider': 'groq', 'model': 'openai/gpt-oss-120b', 'api_key': 'gsk_active_test'},
        ],
    )
    monkeypatch.setattr(
        'server.services.macro_regime.fetch_live_sl_official_evidence',
        lambda max_per_bucket=6: {
            'buckets': {
                'monetary_inflation': [
                    {
                        'title': 'CBSL holds OPR at 7.75% as CCPI eases to 2.1%',
                        'snippet': 'Central Bank maintained policy stance.',
                        'url': 'https://www.cbsl.gov.lk/news/opr-775',
                        'published_date': '2026-12-10',
                        'source_name': 'CBSL',
                        'source_tier': 'Tier 1',
                    }
                ],
                'fx_reserves': [
                    {
                        'title': 'Sri Lanka gross reserves rise to USD 6.4 bn',
                        'snippet': 'USD/LKR spot steady at 296.5.',
                        'url': 'https://economynext.com/reserves-64bn',
                        'published_date': '2026-12-11',
                        'source_name': 'EconomyNext',
                        'source_tier': 'Tier 3',
                    }
                ],
                'fiscal_political': [
                    {
                        'title': 'IMF completes EFF review for Sri Lanka',
                        'snippet': 'Program remains on track.',
                        'url': 'https://www.imf.org/en/News/lka-eff',
                        'published_date': '2026-12-08',
                        'source_name': 'IMF',
                        'source_tier': 'Tier 1',
                    }
                ],
                'sectors_external': [
                    {
                        'title': 'Tourism earnings grow 14% YoY in November',
                        'snippet': 'Arrivals continue strong pace.',
                        'url': 'https://www.sltda.gov.lk/tourism-nov',
                        'published_date': '2026-12-09',
                        'source_name': 'SLTDA',
                        'source_tier': 'Tier 1',
                    }
                ],
            },
            'total_items': 4,
            'unique_urls': 4,
        },
    )

    def _quota_hit_gemini(key_row, prompt):
        raise RuntimeError('HTTP 429: You exceeded your current quota')

    groq_calls = []

    def _fake_groq_call(key_row, prompt):
        groq_calls.append(key_row['provider'])
        if 'cbsl_opr_pct' in prompt:
            return (
                {
                    'cbsl_opr_pct': 7.75,
                    'cbsl_policy_stance': 'accommodative',
                    'cbsl_srr_pct': 2.0,
                    'ccpi_yoy_pct': 2.1,
                    'as_of_date': '2026-12-10',
                    'forward_monetary_outlook': 'CBSL steady at 7.75% with low inflation.',
                    'quotes': {
                        'cbsl_opr_pct': 'CBSL holds OPR at 7.75%',
                        'ccpi_yoy_pct': 'CCPI eases to 2.1%',
                    },
                    'sources': [{'organization': 'CBSL', 'title': 'OPR Hold', 'url': 'https://www.cbsl.gov.lk/news/opr-775', 'date': '2026-12-10'}],
                },
                150,
                {},
            )
        if 'usd_lkr_spot' in prompt:
            return (
                {
                    'usd_lkr_spot': 296.5,
                    'gross_reserves_usd_bn': 6.4,
                    'remittances_yoy_pct': 11.2,
                    'as_of_date': '2026-12-11',
                    'quotes': {
                        'usd_lkr_spot': 'USD/LKR spot steady at 296.5',
                        'gross_reserves_usd_bn': 'gross reserves rise to USD 6.4 bn',
                    },
                    'sources': [{'organization': 'EconomyNext', 'title': 'Reserves', 'url': 'https://economynext.com/reserves-64bn', 'date': '2026-12-11'}],
                },
                140,
                {},
            )
        if 'imf_eff_review' in prompt:
            return (
                {
                    'imf_eff_review': 'EFF Review Completed',
                    'sovereign_rating': 'Fitch CCC+ Stable',
                    'forward_fiscal_milestones': ['2028 debt service step-up'],
                    'fiscal_imf_tax_policy': {'score': 0.55, 'confidence': 0.85, 'trend': 'On Track', 'rationale': 'IMF EFF on track'},
                    'political_stability': {'score': 0.45, 'confidence': 0.80, 'trend': 'Stable', 'rationale': 'Policy continuity'},
                    'quotes': {'imf_eff_review': 'IMF completes EFF review for Sri Lanka'},
                    'sources': [{'organization': 'IMF', 'title': 'EFF Review', 'url': 'https://www.imf.org/en/News/lka-eff', 'date': '2026-12-08'}],
                },
                130,
                {},
            )
        return (
            {
                'tourism_revenue_yoy_pct': 14.0,
                'fuel_import_shock': 0.2,
                'regime_label': 'Accommodative Recovery',
                'summary': 'Low inflation and rising reserves support recovery.',
                'forward_risks': ['2028 debt step-up'],
                'sector_tilts': {'Banks': 0.25, 'Consumer Services': 0.30},
                'sector_catalysts': {'Banks': 'Credit growth', 'Consumer Services': 'Tourism arrivals'},
                'quotes': {'tourism_revenue_yoy_pct': 'Tourism earnings grow 14% YoY in November'},
                'sources': [{'organization': 'SLTDA', 'title': 'Tourism', 'url': 'https://www.sltda.gov.lk/tourism-nov', 'date': '2026-12-09'}],
            },
            145,
            {},
        )

    monkeypatch.setattr('server.services.macro_regime._call_gemini_grounded', _quota_hit_gemini)
    monkeypatch.setattr('server.services.macro_regime._call_openai_compat_macro', _fake_groq_call)
    monkeypatch.setattr('server.services.macro_regime.record_key_success', lambda *args, **kwargs: None)
    monkeypatch.setattr('server.services.macro_regime.record_key_error', lambda *args, **kwargs: None)

    res1 = refresh_macro_regime_with_ai(force=True)
    res2 = refresh_macro_regime_with_ai(force=True)
    assert res1['ai_available'] is True
    assert len(groq_calls) == 8
    assert res1['diagnostics']['provider_used'] == 'groq'
    assert res1['diagnostics']['model_used'] == 'groq:openai/gpt-oss-120b'
    assert res1['diagnostics']['calls_succeeded'] == 4
    assert res1['diagnostics']['calls_total'] == 4
    assert res1['diagnostics']['evidence_items_fetched'] == 4
    assert res1['snapshot']['overall_macro_score'] == res2['snapshot']['overall_macro_score']
    ind = res1['snapshot']['official_indicators']
    assert ind['cbsl_opr_pct']['value'] == 7.75
    assert ind['usd_lkr_spot']['value'] == 296.5
    assert 'sovereign_rating' not in ind
    assert 'remittances_yoy_pct' not in ind


def test_macro_anti_hallucination_and_direct_feed_protection(parity_client, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timezone
    today_iso = datetime.now(timezone.utc).date().isoformat()
    direct_indicators = {
        'usd_lkr_spot': {
            'key': 'usd_lkr_spot',
            'label': 'USD/LKR Spot',
            'value': 333.15,
            'unit': 'LKR',
            'as_of_date': today_iso,
            'source_org': 'ExchangeRate-API',
            'source_tier': 'Tier 1',
            'source_url': 'https://open.er-api.com/v6/latest/USD',
        },
        'cbsl_opr_pct': {
            'key': 'cbsl_opr_pct',
            'label': 'CBSL OPR',
            'value': 9.0,
            'unit': '%',
            'as_of_date': today_iso,
            'source_org': 'Central Bank of Sri Lanka',
            'source_tier': 'Tier 1',
            'source_url': 'https://www.cbsl.gov.lk/en/news/monetary-policy-review-no-6-of-2026',
        },
        'cbsl_policy_stance': {
            'key': 'cbsl_policy_stance',
            'label': 'CBSL Policy Stance',
            'text_value': 'tightening',
            'unit': '',
            'as_of_date': today_iso,
            'source_org': 'Central Bank of Sri Lanka',
            'source_tier': 'Tier 1',
            'source_url': 'https://www.cbsl.gov.lk/en/news/monetary-policy-review-no-6-of-2026',
        },
        'ccpi_yoy_pct': {
            'key': 'ccpi_yoy_pct',
            'label': 'Monthly CCPI YoY',
            'value': 9.4,
            'unit': '%',
            'as_of_date': today_iso,
            'source_org': 'Central Bank of Sri Lanka',
            'source_tier': 'Tier 1',
            'source_url': 'https://www.cbsl.gov.lk/en/news/ccpi-inflation-november-2026',
        },
    }
    monkeypatch.setattr(
        'server.services.macro_regime.fetch_all_official_indicators',
        lambda force_live=True: (dict(direct_indicators), []),
    )
    monkeypatch.setattr(
        'server.services.macro_regime.select_ordered_keys',
        lambda is_image_only=False: [
            {'id': 2, 'provider': 'groq', 'model': 'openai/gpt-oss-120b', 'api_key': 'gsk_active_test'},
        ],
    )
    monkeypatch.setattr(
        'server.services.macro_regime.fetch_live_sl_official_evidence',
        lambda: {
            'buckets': {
                'monetary_inflation': [
                    {
                        'title': 'CBSL raises OPR by 25 bps to 9.00%',
                        'snippet': 'CCPI accelerated to 9.4% in November.',
                        'url': 'https://www.cbsl.gov.lk/en/news/monetary-policy-review-no-6-of-2026',
                        'published_date': today_iso,
                        'source_name': 'Central Bank of Sri Lanka',
                        'source_tier': 'Tier 1',
                    }
                ],
                'fx_reserves': [
                    {
                        'title': 'Foreign exchange reserves steady above USD 6 bn',
                        'snippet': 'No exact decimal figure given here.',
                        'url': 'https://economynext.com/fx-update',
                        'published_date': today_iso,
                        'source_name': 'EconomyNext',
                        'source_tier': 'Tier 3',
                    }
                ],
                'fiscal_political': [
                    {
                        'title': 'IMF EFF review talks continue',
                        'snippet': 'Fiscal discipline maintained under budget.',
                        'url': 'https://www.imf.org/en/News/lka',
                        'published_date': today_iso,
                        'source_name': 'IMF',
                        'source_tier': 'Tier 1',
                    }
                ],
                'sectors_external': [
                    {
                        'title': 'Tourism earnings grow 14% YoY in November',
                        'snippet': 'Strong arrivals recovery.',
                        'url': 'https://www.sltda.gov.lk/tourism-nov',
                        'published_date': today_iso,
                        'source_name': 'SLTDA',
                        'source_tier': 'Tier 1',
                    }
                ],
            },
            'total_items': 4,
            'unique_urls': 4,
        },
    )

    def _hallucinating_groq(key_row, prompt):
        if 'cbsl_opr_pct' in prompt:
            return (
                {
                    'cbsl_opr_pct': 7.5,
                    'ccpi_yoy_pct': 2.0,
                    'quotes': {'cbsl_opr_pct': 'fabricated quote'},
                    'sources': [],
                },
                100,
                {},
            )
        if 'usd_lkr_spot' in prompt:
            return (
                {
                    'usd_lkr_spot': 295.0,
                    'gross_reserves_usd_bn': 6.2,
                    'quotes': {'usd_lkr_spot': 'USD/LKR 295.0', 'gross_reserves_usd_bn': 'reserves 6.2 bn'},
                    'sources': [],
                },
                100,
                {},
            )
        if 'imf_eff_review' in prompt:
            return (
                {
                    'sovereign_rating': 'Fitch BBB- Stable',
                    'imf_eff_review': 'EFF review talks continue',
                    'fiscal_imf_tax_policy': {'score': 0.5, 'confidence': 0.8, 'trend': 'On Track', 'rationale': 'Budget'},
                    'political_stability': {'score': 0.0, 'confidence': 0.7, 'trend': 'Neutral', 'rationale': 'Steady'},
                    'quotes': {
                        'sovereign_rating': 'Fitch BBB- Stable',
                        'imf_eff_review': 'IMF EFF review talks continue',
                    },
                    'sources': [],
                },
                100,
                {},
            )
        return (
            {
                'tourism_revenue_yoy_pct': 14.0,
                'regime_label': 'Accommodative Easing Cycle',
                'summary': 'Tightening CBSL stance.',
                'quotes': {'tourism_revenue_yoy_pct': 'Tourism earnings grow 14% YoY in November'},
                'sources': [],
            },
            100,
            {},
        )

    monkeypatch.setattr('server.services.macro_regime._call_openai_compat_macro', _hallucinating_groq)
    monkeypatch.setattr('server.services.macro_regime.record_key_success', lambda *args, **kwargs: None)
    monkeypatch.setattr('server.services.macro_regime.record_key_error', lambda *args, **kwargs: None)

    res = refresh_macro_regime_with_ai(force=True)
    snap = res['snapshot']
    ind = snap['official_indicators']
    assert ind['usd_lkr_spot']['value'] == 333.15
    assert ind['cbsl_opr_pct']['value'] == 9.0
    assert ind['ccpi_yoy_pct']['value'] == 9.4
    assert 'gross_reserves_usd_bn' not in ind
    assert 'sovereign_rating' not in ind
    assert ind['imf_eff_review']['text_value'] == 'EFF review talks continue'
    assert ind['tourism_revenue_yoy_pct']['value'] == 14.0
    assert 'easing' not in snap['regime_label'].lower()
    assert 'accommodative' not in snap['regime_label'].lower()


def test_partial_settings_merge_and_rf_valuation_flow(parity_client) -> None:
    client, _ = parity_client
    r1 = client.put(
        '/api/settings',
        json={
            'optimizer_capital_lkr': 2500000,
            'optimizer_risk_profile': 'growth',
            'optimizer_dividend_wht_pct': 10.0,
        },
    )
    assert r1.status_code == 200
    r2 = client.put(
        '/api/settings',
        json={
            'risk_free_rate': 0.14,
            'stale_filing_warn_days': 95,
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2['risk_free_rate'] == 0.14
    assert d2['stale_filing_warn_days'] == 95
    assert d2['optimizer_capital_lkr'] == 2500000
    assert d2['optimizer_risk_profile'] == 'growth'
    assert d2['optimizer_dividend_wht_pct'] == 10.0

    from server.db.pipelines import compute_fair_value_and_risk

    fv_low_rf = compute_fair_value_and_risk(
        price=100.0,
        sector='Banks',
        db_metrics={'roe': 18.0, 'pb': 1.0, 'pe': 6.0, 'dividend_yield': 7.0},
        risk_free_rate=0.08,
        market_risk_premium=0.05,
    )
    fv_high_rf = compute_fair_value_and_risk(
        price=100.0,
        sector='Banks',
        db_metrics={'roe': 18.0, 'pb': 1.0, 'pe': 6.0, 'dividend_yield': 7.0},
        risk_free_rate=0.16,
        market_risk_premium=0.05,
    )
    assert fv_low_rf['fair_value'] > fv_high_rf['fair_value']


def test_forward_sector_tilts_and_sync_rating_idempotency(parity_client) -> None:
    client, _ = parity_client
    from server.db.connection import get_db
    from server.services.macro_regime import (
        compute_symbol_macro_impact,
        ensure_macro_table,
        get_current_macro_regime,
        sync_scores_macro_impact,
    )

    conn = get_db()
    ensure_macro_table(conn)
    conn.execute(
        '''
        INSERT INTO macro_regime_snapshots (
            as_of_date, source, regime_label, overall_macro_score,
            volatility_multiplier, factors_json, sector_tilts_json,
            summary, catalysts_json, official_indicators_json, sources_json,
            forward_risks_json, sector_catalysts_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            '2026-12-15',
            'official_grounded',
            'Neutral',
            0.0,
            1.0,
            '[]',
            '{}',
            'Catalyst tilt test',
            '[]',
            '{}',
            '[]',
            '[]',
            '{"Banks": {"tilt": 0.22, "catalyst": "Credit expansion"}}',
            '2026-12-15T00:00:00Z',
        ),
    )
    conn.commit()
    snap = get_current_macro_regime()
    assert snap['sector_tilts']['Banks'] == 0.22
    m_score, m_stance, _, _ = compute_symbol_macro_impact(sector='Banks', macro_snap=snap)
    assert m_score > 15.0
    assert 'Tailwind' in m_stance

    conn.execute(
        "UPDATE scores SET composite = 76.0, base_composite = 76.0, rating = 'Strong Buy', base_rating = 'Strong Buy', base_mos_pct = 0.0 WHERE symbol = 'HNB.N0000'"
    )
    conn.commit()
    r_ov = client.post(
        '/api/macro-regime/override',
        json={
            'factors': {
                'interest_rates_cbsl': -1.0,
                'fx_lkr_stability': -1.0,
                'inflation_purchasing_power': -1.0,
                'fiscal_imf_tax_policy': -1.0,
                'political_stability': -1.0,
                'external_tourism_commodities': -1.0,
            }
        },
    )
    assert r_ov.status_code == 200
    row_after_ov = conn.execute("SELECT composite, rating, macro_impact_score FROM scores WHERE symbol = 'HNB.N0000'").fetchone()
    assert row_after_ov['macro_impact_score'] <= -35.0
    assert row_after_ov['rating'] == 'Buy'
    assert row_after_ov['composite'] < 76.0

    comp_before_repeat = row_after_ov['composite']
    sync_scores_macro_impact(get_current_macro_regime())
    row_after_repeat = conn.execute("SELECT composite, rating FROM scores WHERE symbol = 'HNB.N0000'").fetchone()
    assert row_after_repeat['composite'] == comp_before_repeat
    assert row_after_repeat['rating'] == 'Buy'
