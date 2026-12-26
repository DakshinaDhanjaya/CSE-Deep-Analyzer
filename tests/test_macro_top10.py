from datetime import datetime, timedelta, timezone

from server.services.macro_regime import apply_bounded_macro_rating_adjustment
from server.services.macro_sources import (
    TOP10_MACRO_WEIGHTS,
    compute_top10_freshness_mult,
    compute_top10_macro_score,
    should_skip_ttl_fetch,
)


def test_top10_weights_sum_to_one_and_political_capped():
    assert abs(sum(TOP10_MACRO_WEIGHTS.values()) - 1.0) < 1e-9
    assert len(TOP10_MACRO_WEIGHTS) == 10
    assert TOP10_MACRO_WEIGHTS['political_regulatory'] == 0.05


def test_top10_freshness_decay_floor_and_ttl():
    assert compute_top10_freshness_mult('fx_usd_lkr', 2) == 1.0
    assert compute_top10_freshness_mult('fx_usd_lkr', 30) < 1.0
    assert compute_top10_freshness_mult('fx_usd_lkr', 999) == 0.20

    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    fresh = {'fetched_at': (now - timedelta(hours=2)).isoformat()}
    stale = {'fetched_at': (now - timedelta(hours=48)).isoformat()}
    assert should_skip_ttl_fetch(fresh, ttl_hours=24, force=False, now_dt=now) is True
    assert should_skip_ttl_fetch(fresh, ttl_hours=24, force=True, now_dt=now) is False
    assert should_skip_ttl_fetch(stale, ttl_hours=24, force=False, now_dt=now) is False


def test_top10_piecewise_score_coverage_and_event_clamp():
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    inds_bad = {
        'cbsl_opr_pct': {'value': 14.0, 'as_of_date': '2026-12-24'},
        'ccpi_yoy_pct': {'value': 15.0, 'as_of_date': '2026-12-10'},
        'usd_lkr_spot': {'value': 360.0, 'as_of_date': '2026-12-25'},
    }
    res_bad = compute_top10_macro_score(inds_bad, now_dt=now)
    assert res_bad['base_score'] < -50.0
    assert res_bad['low_confidence'] is True  # only 3 of 10 categories populated
    assert res_bad['coverage'] < 0.60

    inds_good = {
        'cbsl_opr_pct': {'value': 7.5, 'as_of_date': '2026-12-24'},
        'ccpi_yoy_pct': {'value': 4.8, 'as_of_date': '2026-12-10'},
        'usd_lkr_spot': {'value': 295.0, 'as_of_date': '2026-12-25'},
    }
    events = [
        {'id': 'g1', 'effective_from': '2026-12-01', 'expires_at': '2027-03-01', 'score_delta': 10.0, 'confidence': 1.0},
        {'id': 'g2', 'effective_from': '2026-12-01', 'expires_at': '2027-03-01', 'score_delta': 10.0, 'confidence': 1.0},
        {'id': 'exp', 'effective_from': '2024-01-01', 'expires_at': '2025-01-01', 'score_delta': -10.0, 'confidence': 1.0},
        {'id': 'sec', 'effective_from': '2026-12-01', 'expires_at': '2027-03-01', 'sectors': ['Banks'], 'score_delta': -10.0, 'confidence': 1.0},
    ]
    res_good = compute_top10_macro_score(inds_good, event_overlays=events, now_dt=now)
    assert res_good['base_score'] > 30.0
    assert res_good['event_overlay_pts'] == 15.0  # clamped to +15; expired & sector events excluded
    assert res_good['active_global_events'] == 2


def test_top10_composite_adjustment_cap():
    adj, rating = apply_bounded_macro_rating_adjustment(75.0, 'Strong Buy', True, [], -100.0)
    assert adj == 69.0
    assert rating == 'Buy'


def test_evidence_gate_rejects_ungrounded_and_extracts_verified():
    from server.services.macro_sources import (
        extract_missing_top10_from_evidence,
        validate_ai_claim_against_evidence,
    )
    from server.services.macro_regime import compute_sector_macro_impacts

    evidence = [
        {
            'title': 'Workers remittances up 14.2% YoY in November',
            'snippet': 'CBSL data shows remittances rose 14.2% YoY.',
            'url': 'https://www.cbsl.gov.lk/en/news/remit-nov',
            'source_name': 'CBSL',
            'published_date': '2026-12-20',
        },
        {
            'title': 'Fitch affirms Sri Lanka sovereign rating',
            'snippet': 'Outlook stable following IMF review.',
            'url': 'https://www.fitchratings.com/research/lka-2026',
            'source_name': 'Fitch',
            'published_date': '2026-12-18',
        },
    ]
    assert validate_ai_claim_against_evidence(
        source_url='https://www.cbsl.gov.lk/en/news/remit-nov',
        numeric_value=14.2,
        evidence_items=evidence,
    ) is True
    assert validate_ai_claim_against_evidence(
        source_url='https://www.cbsl.gov.lk/en/news/remit-nov',
        numeric_value=99.9,  # hallucinated number
        evidence_items=evidence,
    ) is False
    assert validate_ai_claim_against_evidence(
        source_url='https://random-blog.example.com/fake',
        numeric_value=14.2,
        evidence_items=evidence,
    ) is False

    ext = extract_missing_top10_from_evidence(evidence)
    assert ext['remittances_yoy_pct']['value'] == 14.2
    assert ext['political_regulatory_score']['value'] == 0.35
    assert 'tourism_revenue_yoy_pct' not in ext  # never invented

    # Sector differentiation: FX depreciation hurts Retailing more than Consumer Services (tourism FX earner)
    fx_shock_snap = {
        'factors': [
            {'key': 'fx_lkr_stability', 'score': -0.8, 'confidence': 0.9, 'short_label': 'FX / LKR'},
            {'key': 'interest_rates_cbsl', 'score': 0.0, 'confidence': 0.9, 'short_label': 'CBSL Rates'},
        ],
        'active_event_overlays': [],
    }
    impacts = {x['sector']: x['macro_impact_score'] for x in compute_sector_macro_impacts(fx_shock_snap)}
    assert impacts['Consumer Services'] > impacts['Retailing']


def test_all_20_canonical_cse_sectors_in_top10_betas_and_tilts():
    from server.services.macro_regime import (
        CANONICAL_20_CSE_SECTORS,
        SECTOR_TOP10_BETAS,
        compute_sector_macro_impacts,
        derive_sector_tilts_from_impacts,
    )

    assert len(CANONICAL_20_CSE_SECTORS) == 20
    for sec in CANONICAL_20_CSE_SECTORS:
        assert sec in SECTOR_TOP10_BETAS, f'Missing SECTOR_TOP10_BETAS key: {sec}'
    assert SECTOR_TOP10_BETAS['Consumer Durables & Apparel']['fx_usd_lkr'] < 0
    assert SECTOR_TOP10_BETAS['Software & Services']['fx_usd_lkr'] < 0
    assert SECTOR_TOP10_BETAS['Real Estate Management & Development'] == SECTOR_TOP10_BETAS['Real Estate']

    snap = {
        'top10_macro': {
            'categories': [
                {'key': 'rates_curve', 'label': 'Rates', 'score': -0.40, 'weight': 0.15, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'inflation', 'label': 'Inflation', 'score': -0.35, 'weight': 0.12, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'fx_usd_lkr', 'label': 'USD/LKR', 'score': -0.50, 'weight': 0.12, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'fiscal_tax', 'label': 'Fiscal', 'score': -0.20, 'weight': 0.10, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'gdp_credit', 'label': 'GDP/Credit', 'score': 0.15, 'weight': 0.10, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
            ]
        },
        'sector_tilts': {},
        'active_event_overlays': [],
    }
    impacts = compute_sector_macro_impacts(snap)
    impact_secs = {x['sector'] for x in impacts}
    for sec in CANONICAL_20_CSE_SECTORS:
        assert sec in impact_secs, f'compute_sector_macro_impacts missing {sec}'

    tilts = derive_sector_tilts_from_impacts(snap)
    assert len(tilts) == 20
    assert any(abs(v) > 0.01 for v in tilts.values())
    for sec, val in tilts.items():
        assert -0.25 <= val <= 0.25



def test_shrinkage_calibration_walk_forward_and_api_meta():
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.connection import create_database, set_db_for_tests
    from server.services.macro_regime import DEFAULT_SECTOR_MACRO_BETAS, compute_shrinkage_calibrated_betas

    features = [{'interest_rates_cbsl': (0.4 if i % 2 == 0 else -0.4), 'fx_lkr_stability': 0.1} for i in range(12)]
    targets = [(0.12 if i % 2 == 0 else -0.10) for i in range(12)]
    res = compute_shrinkage_calibrated_betas(DEFAULT_SECTOR_MACRO_BETAS, features, targets, shrinkage_alpha=0.70)
    assert res['calibration_meta']['status'] == 'calibrated'
    assert res['calibration_meta']['train_count'] > 0
    assert res['calibration_meta']['test_count'] > 0
    for v in res['calibrated_betas'].values():
        assert -1.25 <= v <= 1.25

    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        client = TestClient(create_app())
        r = client.get('/api/macro-regime/current')
        assert r.status_code == 200
        body = r.json()
        assert body['macro_regime_version'] == 'top10_v2_calibrated'
        assert 'top10_macro' in body
        assert 'interactions' in body
        assert 'calibration_meta' in body
        assert 'sector_macro_impacts' in body
    finally:
        set_db_for_tests(None)
        conn.close()


def test_macro_interactions_all_four_regimes():
    from server.services.macro_regime import compute_macro_interactions

    def _snap(scores):
        return {
            'top10_macro': {
                'categories': [{'key': k, 'score': v} for k, v in scores.items()],
            }
        }

    # Stagflation + FX Import Shock + Sovereign Stress
    stress = compute_macro_interactions(
        _snap({
            'rates_curve': -0.5,
            'inflation': -0.6,
            'fx_usd_lkr': -0.7,
            'reserves_cover': -0.4,
            'imf_debt': -0.5,
            'fiscal_tax': -0.6,
            'gdp_credit': -0.3,
        })
    )
    assert stress['stagflation_squeeze']['active'] is True
    assert stress['stagflation_squeeze']['intensity'] > 0.0
    assert stress['fx_import_shock']['active'] is True
    assert stress['sovereign_fiscal_stress']['active'] is True
    assert stress['credit_easing_tailwind']['active'] is False

    # Credit Easing Tailwind
    ease = compute_macro_interactions(
        _snap({
            'rates_curve': 0.6,
            'gdp_credit': 0.5,
            'inflation': 0.3,
            'fx_usd_lkr': 0.2,
            'reserves_cover': 0.4,
            'imf_debt': 0.2,
            'fiscal_tax': 0.1,
        })
    )
    assert ease['credit_easing_tailwind']['active'] is True
    assert ease['credit_easing_tailwind']['intensity'] > 0.0
    assert ease['stagflation_squeeze']['active'] is False
    assert ease['fx_import_shock']['active'] is False
    assert ease['sovereign_fiscal_stress']['active'] is False


def test_asymmetric_price_band_quality_gate_and_downgrade():
    from server.services.macro_regime import (
        apply_bounded_macro_rating_adjustment,
        compute_stock_macro_price_band,
    )

    stress_snap = {
        'factors': [
            {'key': 'interest_rates_cbsl', 'score': -0.8, 'confidence': 0.9},
            {'key': 'inflation_purchasing_power', 'score': -0.7, 'confidence': 0.9},
            {'key': 'fx_lkr_stability', 'score': -0.8, 'confidence': 0.9},
            {'key': 'fiscal_imf_tax_policy', 'score': -0.6, 'confidence': 0.9},
            {'key': 'political_stability', 'score': -0.5, 'confidence': 0.9},
            {'key': 'external_tourism_commodities', 'score': -0.4, 'confidence': 0.9},
        ],
        'top10_macro': {
            'categories': [
                {'key': 'rates_curve', 'score': -0.8},
                {'key': 'inflation', 'score': -0.7},
                {'key': 'fx_usd_lkr', 'score': -0.8},
                {'key': 'reserves_cover', 'score': -0.6},
                {'key': 'imf_debt', 'score': -0.6},
                {'key': 'fiscal_tax', 'score': -0.6},
            ]
        },
        'active_event_overlays': [],
    }
    relief_snap = {
        'factors': [
            {'key': 'interest_rates_cbsl', 'score': 0.8, 'confidence': 0.9},
            {'key': 'inflation_purchasing_power', 'score': 0.7, 'confidence': 0.9},
            {'key': 'fx_lkr_stability', 'score': 0.8, 'confidence': 0.9},
            {'key': 'fiscal_imf_tax_policy', 'score': 0.6, 'confidence': 0.9},
            {'key': 'political_stability', 'score': 0.5, 'confidence': 0.9},
            {'key': 'external_tourism_commodities', 'score': 0.4, 'confidence': 0.9},
        ],
        'top10_macro': {
            'categories': [
                {'key': 'rates_curve', 'score': 0.8},
                {'key': 'gdp_credit', 'score': 0.7},
            ]
        },
        'active_event_overlays': [],
    }

    band_stress = compute_stock_macro_price_band(
        price=100.0,
        sector='Retailing',
        macro_snap=stress_snap,
        fair_value=110.0,
        base_annual_vol=0.25,
        debt_to_equity=1.5,
        interest_coverage=1.8,
        roe_pct=12.0,
    )
    band_relief = compute_stock_macro_price_band(
        price=100.0,
        sector='Retailing',
        macro_snap=relief_snap,
        fair_value=110.0,
        base_annual_vol=0.25,
        debt_to_equity=0.3,
        interest_coverage=8.0,
        roe_pct=18.0,
    )

    assert band_stress['macro_price_bear'] < band_stress['macro_price_base'] < band_stress['macro_price_bull']
    assert band_stress['downside_vol_mult'] > band_stress['upside_vol_mult']
    assert band_stress['macro_downside_risk_pct'] > band_relief['macro_downside_risk_pct']
    assert -6.0 <= band_stress['macro_return_shift_pct'] <= 4.5
    assert -6.0 <= band_relief['macro_return_shift_pct'] <= 4.5

    # Research Prior #5 Quality Gate: negative ROE / severe distress caps positive tailwind <= 25%
    band_distressed = compute_stock_macro_price_band(
        price=100.0,
        sector='Retailing',
        macro_snap=relief_snap,
        fair_value=110.0,
        base_annual_vol=0.25,
        roe_pct=-12.0,
        flags=['Negative Equity'],
    )
    assert band_distressed['quality_gated'] is True
    assert band_distressed['macro_impact_score'] <= band_relief['macro_impact_score'] * 0.25 + 0.2

    # Downgrade gate: Strong Buy -> Buy on High risk OR R:R < 0.85
    _, r_high = apply_bounded_macro_rating_adjustment(
        82.0, 'Strong Buy', True, [], -5.0, macro_risk_level='High', macro_risk_reward_ratio=1.5
    )
    assert r_high == 'Buy'
    _, r_rr = apply_bounded_macro_rating_adjustment(
        82.0, 'Strong Buy', True, [], -5.0, macro_risk_level='Moderate', macro_risk_reward_ratio=0.70
    )
    assert r_rr == 'Buy'


def test_calibrate_sector_betas_small_sample_shrinkage_and_sign_guard():
    from server.services.macro_regime import DEFAULT_SECTOR_MACRO_BETAS, calibrate_sector_betas_from_history

    # Small sample n=12 (<24) with noisy opposite-signed returns
    features = [{'interest_rates_cbsl': (0.6 if i % 2 == 0 else -0.6)} for i in range(12)]
    targets = [(-0.20 if i % 2 == 0 else 0.20) for i in range(12)]
    res = calibrate_sector_betas_from_history(
        DEFAULT_SECTOR_MACRO_BETAS,
        features,
        targets,
        shrinkage_alpha=0.40,  # should be raised to >= 0.75 for n < 24
        realized_downside_vols=[0.22 + 0.01 * (i % 3) for i in range(12)],
    )
    meta = res['calibration_meta']
    assert meta['calibration_version'] == 'top10_v2_calibrated'
    assert meta['shrinkage_alpha'] >= 0.75
    assert 'oos_rank_ic' in meta
    assert 'oos_directional_hit_rate' in meta
    assert 'oos_vol_calibration_error' in meta
    # Sign guard keeps beta positive matching economic prior
    assert res['calibrated_betas']['interest_rates_cbsl'] > 0.0


def test_top10_drives_stock_overlay_and_skips_missing():
    from server.services.macro_regime import compute_stock_macro_overlay

    # Legacy 6-factor dict says strongly POSITIVE, while Top-10 says strongly NEGATIVE (with missing categories skipped)
    snap_neg = {
        'source': 'official_grounded',
        'factors': [{'key': 'interest_rates_cbsl', 'score': 0.9, 'confidence': 0.9}],
        'top10_macro': {
            'categories': [
                {'key': 'rates_curve', 'label': 'CBSL Rates', 'weight': 0.20, 'score': -0.7, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'inflation', 'label': 'Inflation', 'weight': 0.12, 'score': -0.6, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'remittances_tourism', 'label': 'Remit', 'weight': 0.08, 'score': None, 'confidence': 0.0, 'freshness_mult': 0.0, 'status': 'missing'},
            ]
        },
        'active_event_overlays': [],
    }
    snap_pos = {
        'source': 'official_grounded',
        'factors': [{'key': 'interest_rates_cbsl', 'score': -0.9, 'confidence': 0.9}],
        'top10_macro': {
            'categories': [
                {'key': 'rates_curve', 'label': 'CBSL Rates', 'weight': 0.20, 'score': 0.7, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'inflation', 'label': 'Inflation', 'weight': 0.12, 'score': 0.6, 'confidence': 0.9, 'freshness_mult': 1.0, 'status': 'ok'},
                {'key': 'remittances_tourism', 'label': 'Remit', 'weight': 0.08, 'score': None, 'confidence': 0.0, 'freshness_mult': 0.0, 'status': 'missing'},
            ]
        },
        'active_event_overlays': [],
    }
    s_neg, stance_neg, _, _ = compute_stock_macro_overlay(sector='Banks', macro_snap=snap_neg)
    s_pos, stance_pos, _, _ = compute_stock_macro_overlay(sector='Banks', macro_snap=snap_pos)
    assert s_neg < -20.0
    assert s_pos > 20.0
    assert stance_neg in ('Headwind', 'Strong Headwind')
    assert stance_pos in ('Tailwind', 'Strong Tailwind')


def test_mos_helper_screener_stale_unmasked_signals_v2_and_optimizer_eligibility():
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.companies import upsert_company
    from server.db.connection import create_database, set_db_for_tests
    from server.db.pipelines import compute_mos_pct
    from server.db.prices import upsert_prices_bulk
    from server.db.scores import upsert_score
    from server.models import CompanyRecord, PillarScore, PriceBar, ScoreDriversMetrics, ScoreDriversPayload, ScoreRecord
    from server.services.portfolio_optimizer import evaluate_optimizer_eligibility

    assert compute_mos_pct(120.0, 100.0) == 16.67
    assert compute_mos_pct(80.0, 100.0) == -20.0
    assert compute_mos_pct(None, 100.0) is None

    excl = evaluate_optimizer_eligibility({
        'rating': 'Strong Buy',
        'confidence': 'High',
        'safety_tier': 'Safe',
        'market_stage': 'Stage 4 (Downtrend)',
        'flags': [],
        'red_flags': [],
    })
    assert excl['optimizer_eligible'] is False
    assert 'Stage 4' in (excl['optimizer_exclusion_reason'] or '')

    ok = evaluate_optimizer_eligibility({
        'rating': 'Buy',
        'confidence': 'High',
        'safety_tier': 'Safe',
        'market_stage': 'Stage 2 (Uptrend)',
        'flags': [],
        'red_flags': [],
    })
    assert ok['optimizer_eligible'] is True
    assert ok['optimizer_exclusion_reason'] is None

    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        upsert_company(CompanyRecord(symbol='STALE.N0000', name='Stale Co', sector='Banks'))
        upsert_company(CompanyRecord(symbol='FRESH.N0000', name='Fresh Co', sector='Banks'))
        upsert_prices_bulk([PriceBar(symbol='STALE.N0000', date='2026-12-20', close=100.0, volume=5000, turnover=500000)])
        upsert_prices_bulk([PriceBar(symbol='FRESH.N0000', date='2026-12-20', close=100.0, volume=5000, turnover=500000)])
        pillars = {
            'valuation': PillarScore(key='valuation', label='Valuation', score=75.0, weight=30, effective_weight=30),
            'quality': PillarScore(key='quality', label='Quality', score=75.0, weight=30, effective_weight=30),
            'growth': PillarScore(key='growth', label='Growth', score=65.0, weight=15, effective_weight=15),
            'momentum': PillarScore(key='momentum', label='Momentum', score=60.0, weight=15, effective_weight=15),
        }
        upsert_score(ScoreRecord(
            symbol='STALE.N0000', composite=72.0, base_composite=72.0, rating='Strong Buy', base_rating='Strong Buy',
            confidence='High', pillars=pillars, drivers=ScoreDriversPayload(rating_eligible=True, safety_grade='Safe', metrics=ScoreDriversMetrics(pe=5.0, pb=0.8, roe=18.0)),
            flags=[], computed_at='2026-12-20T00:00:00Z', data_source='db', market_stage='Stage 4 (Downtrend)',
            macro_regime_version=None,
        ))
        upsert_score(ScoreRecord(
            symbol='FRESH.N0000', composite=71.0, base_composite=73.5, rating='Buy', base_rating='Strong Buy',
            confidence='High', pillars=pillars, drivers=ScoreDriversPayload(rating_eligible=True, safety_grade='Safe', metrics=ScoreDriversMetrics(pe=5.0, pb=0.8, roe=18.0)),
            flags=[], computed_at='2026-12-25T00:00:00Z', data_source='db', market_stage='Stage 2 (Uptrend)',
            macro_regime_version='top10_v2_calibrated', macro_impact_score=-41.5, macro_stance='Strong Headwind',
            macro_drivers='CBSL Rates (-0.8)', macro_adjustment_pts=-2.5, macro_price_bear=80.0, macro_price_base=98.0,
            macro_price_bull=120.0, macro_risk_level='High', macro_risk_reward_ratio=0.72,
        ))
        client = TestClient(create_app())
        sc_res = client.get('/api/screener').json()
        assert sc_res['macro_context']['stale_macro_rows_count'] == 1
        assert 'active_event_overlays' in sc_res['macro_context']
        by_sym = {r['symbol']: r for r in sc_res['items']}
        assert by_sym['STALE.N0000']['macro_regime_version'] is None
        assert by_sym['STALE.N0000']['macro_regime_stale'] is True
        assert by_sym['STALE.N0000']['optimizer_eligible'] is False
        assert by_sym['FRESH.N0000']['macro_regime_stale'] is False
        assert by_sym['FRESH.N0000']['optimizer_eligible'] is True

        # GET /api/signals/{symbol} must preserve persisted v2 macro fields instead of overwriting with legacy 6-factor
        sig_res = client.get('/api/signals/FRESH.N0000').json()
        assert sig_res['score']['macro_impact_score'] == -41.5
        assert sig_res['macro_impact']['macro_impact_score'] == -41.5
        assert sig_res['macro_impact']['macro_price_base'] == 98.0
        assert sig_res['macro_impact']['macro_risk_level'] == 'High'
        assert 'net_rr_block_reason' in sig_res['trader_radar']
        assert 'net_rr_block_reason' in by_sym['FRESH.N0000']
    finally:
        set_db_for_tests(None)
        conn.close()


def test_net_rr_restoration_and_block_reasons():
    from server.models import PillarScore, ScoreDriversMetrics, ScoreDriversPayload, ScoreRecord
    from server.services.trader_radar import compute_cse_trader_radar, compute_net_rr_block_reason

    # Build 60 ascending daily bars so EMA/ATR/Stage math runs cleanly
    bars = [
        {'date': f'2026-10-{1 + (i % 28):02d}', 'open': 98.0 + i * 0.03, 'high': 101.0 + i * 0.03, 'low': 97.5 + i * 0.03, 'close': 100.0, 'volume': 50000, 'turnover': 5000000}
        for i in range(60)
    ]
    # FV = 104.0 (> 1.023 * 100, previously blocked by 1.05x guard) -> restores target_price & net_rr_ratio
    restored = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=bars,
        rating='Buy',
        safety_tier='Safe',
        data_source='db',
        fair_value=104.0,
        mos_pct=3.85,
        quality=70.0,
        valuation=65.0,
        growth=60.0,
        momentum=60.0,
        liquidity=70.0,
        roe=15.0,
        roic=12.0,
        pe=8.0,
        div_yield_pct=4.0,
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
    )
    assert restored['target_price'] == 104.0
    assert restored['net_rr_ratio'] is not None and restored['net_rr_ratio'] > 0

    # FV = 102.0 (<= 1.023 * 100) -> blocked with concise 'FV < Px'
    too_tight = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=bars,
        rating='Hold',
        safety_tier='Safe',
        data_source='db',
        fair_value=102.0,
        mos_pct=1.96,
        quality=60.0,
        valuation=50.0,
        growth=50.0,
        momentum=50.0,
        liquidity=70.0,
        roe=12.0,
        roic=10.0,
        pe=10.0,
        div_yield_pct=3.0,
        peg_ratio=None,
        tech_signal='Neutral',
        illiquid=False,
        red_flags=[],
    )
    assert too_tight['target_price'] is None
    assert too_tight['rr_invalid_reason'] == 'FV < Px'

    pillars = {
        'valuation': PillarScore(key='valuation', label='Valuation', score=60.0, weight=100, effective_weight=100),
    }

    def _mk(rating='Hold', safety='Safe', flags=None, stage='Stage 2 (Uptrend)', fv=120.0, rr=None, red_flags=None, beneish=False, vt=False, action=None):
        return ScoreRecord(
            symbol='TST.N0000',
            composite=55.0,
            rating=rating,
            confidence='High',
            pillars=pillars,
            drivers=ScoreDriversPayload(
                rating_eligible=True,
                safety_grade=safety,
                red_flags=red_flags or [],
                beneish_flag=beneish,
                value_trap_flag=vt,
                metrics=ScoreDriversMetrics(),
            ),
            flags=flags or [],
            computed_at='2026-12-25T00:00:00Z',
            market_stage=stage,
            action_status=action,
            safety_tier=safety,
            fair_value=fv,
            net_rr_ratio=rr,
        )

    assert compute_net_rr_block_reason(None, 100.0) == 'No Data'
    assert compute_net_rr_block_reason(_mk(rating='Insufficient data'), 100.0) == 'No Data'
    assert compute_net_rr_block_reason(_mk(rating='Sell'), 100.0) == 'Sell'
    assert compute_net_rr_block_reason(_mk(safety='High Risk'), 100.0) == 'High Risk'
    assert compute_net_rr_block_reason(_mk(flags=['Severely stale filing (>18m)']), 100.0) == 'Stale >18m'
    assert compute_net_rr_block_reason(_mk(vt=True), 100.0) == 'Value Trap'
    assert compute_net_rr_block_reason(_mk(stage='Stage 4 (Downtrend)', safety='Caution', beneish=True), 100.0) == 'Stage 4'
    assert compute_net_rr_block_reason(_mk(stage='Stage 4 (Downtrend)', safety='Safe', action='AVOID / EXIT'), 100.0) == 'Stage 4'
    assert compute_net_rr_block_reason(_mk(fv=101.0), 100.0) == 'FV < Px'
    assert compute_net_rr_block_reason(_mk(stage='Stage 1 (Basing)', fv=None), 100.0) == 'No FV'
    assert compute_net_rr_block_reason(_mk(fv=120.0, rr=1.8), 100.0) is None


def test_unscored_equity_not_flagged_stale_macro():
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.companies import upsert_company
    from server.db.connection import create_database, set_db_for_tests
    from server.models import CompanyRecord

    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        upsert_company(CompanyRecord(symbol='FVH.N0000', name='Falcon Valley Hydro', sector='Utilities'))
        client = TestClient(create_app())
        sc = client.get('/api/screener').json()
        assert sc['macro_context']['stale_macro_rows_count'] == 0
        row = next(r for r in sc['items'] if r['symbol'] == 'FVH.N0000')
        assert row['macro_regime_stale'] is False
    finally:
        set_db_for_tests(None)
        conn.close()


def test_stage4_strong_buy_gate_specific_notes_and_conviction_curve():
    from server.services.calibration import (
        apply_institutional_rating_gates,
        compress_conviction_score,
        compute_investor_trader_scores,
    )

    # Stage 4 (Downtrend) blocks Strong Buy -> Buy with explicit note
    r_s4, n_s4 = apply_institutional_rating_gates(
        composite=72.0,
        base_composite=72.5,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=80.0,
        quality_score=80.0,
        momentum_score=50.0,
        mos_pct=30.0,
        macro_impact_score=-5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
        market_stage='Stage 4 (Downtrend)',
    )
    assert r_s4 == 'Buy'
    assert n_s4 == 'Capped at Buy: Stage 4 (Downtrend)'

    # ALLI-like: Moderate safety + Macro Headwind (-17.2) -> exact failed reasons
    r_alli, n_alli = apply_institutional_rating_gates(
        composite=79.1,
        base_composite=80.1,
        rating_eligible=True,
        data_source='db',
        confidence='Medium',
        safety_tier='Moderate',
        valuation_score=85.8,
        quality_score=86.5,
        momentum_score=52.6,
        mos_pct=44.7,
        macro_impact_score=-17.2,
        macro_stance='Headwind',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
        market_stage='Stage 1 (Basing)',
    )
    assert r_alli == 'Buy'
    assert n_alli is not None
    assert 'Safety Moderate' in n_alli
    assert 'Macro Headwind (-17.2)' in n_alli

    # Smooth upper-tail compression prevents 100.0 pile-ups and preserves strict ordering
    s1 = compress_conviction_score(92.0)
    s2 = compress_conviction_score(100.0)
    s3 = compress_conviction_score(108.0)
    assert 88.0 < s1 < s2 < s3 < 100.0

    inv_a = compute_investor_trader_scores(
        valuation_score=82.0, quality_score=82.0, growth_score=75.0, momentum_score=55.0,
        liquidity_score=85.0, safety_tier='Safe', mos_pct=30.0, rs_rating=70,
        market_stage='Stage 1 (Basing)', smart_money_signal='Neutral', vcp_tightness=0.8,
        net_rr_ratio=2.5, rating='Strong Buy', longitudinal_bonus=0.0,
    )['investor_conviction_score']
    inv_b = compute_investor_trader_scores(
        valuation_score=90.0, quality_score=92.0, growth_score=85.0, momentum_score=55.0,
        liquidity_score=90.0, safety_tier='Safe', mos_pct=40.0, rs_rating=70,
        market_stage='Stage 1 (Basing)', smart_money_signal='Neutral', vcp_tightness=0.8,
        net_rr_ratio=2.5, rating='Strong Buy', longitudinal_bonus=3.0,
    )['investor_conviction_score']
    assert inv_a < inv_b < 100.0


def test_brent_to_fuel_import_shock_objective_bounds():
    from server.services.macro_sources import compute_fuel_import_shock_from_brent

    relief = compute_fuel_import_shock_from_brent(60.0, pct_change_3m=-20.0)
    neutral = compute_fuel_import_shock_from_brent(78.0, pct_change_3m=0.0)
    shock = compute_fuel_import_shock_from_brent(105.0, pct_change_3m=30.0)
    extreme_hi = compute_fuel_import_shock_from_brent(180.0, pct_change_3m=90.0)
    extreme_lo = compute_fuel_import_shock_from_brent(35.0, pct_change_3m=-50.0)

    assert relief > neutral > shock
    assert shock < -0.5
    assert relief > 0.3
    assert -1.0 <= extreme_hi <= 1.0
    assert -1.0 <= extreme_lo <= 1.0


def test_force_refresh_non_destructive_and_wires_evidence_and_political(tmp_path, monkeypatch):
    import sqlite3
    from datetime import datetime, timezone
    import server.services.macro_regime as mr
    import server.services.macro_sources as ms

    db_path = tmp_path / 'macro_test.db'
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    mr.ensure_macro_table(conn)
    mr.ensure_event_overlays_table(conn)
    ms.ensure_official_indicators_table(conn)
    # Create minimal scores table so sync_scores_macro_impact does not error
    conn.execute('CREATE TABLE IF NOT EXISTS scores (symbol TEXT PRIMARY KEY)')
    conn.execute('CREATE TABLE IF NOT EXISTS companies (symbol TEXT PRIMARY KEY, sector TEXT)')

    # Seed existing cached indicators (must NOT be wiped on force=True when live fetch returns nothing)
    ms.save_official_indicator(
        conn,
        key='cbsl_awpr_pct',
        label='CBSL AWPR',
        value=9.85,
        unit='%',
        as_of_date='2026-12-20',
        source_org='Central Bank of Sri Lanka',
        source_url='https://www.cbsl.gov.lk',
    )
    ms.save_official_indicator(
        conn,
        key='imf_eff_review',
        label='IMF EFF Review',
        text_value='Fourth review approved by IMF board; on track',
        as_of_date='2026-12-18',
        source_org='IMF',
        source_url='https://www.imf.org',
    )
    conn.commit()

    monkeypatch.setattr(mr, 'get_db', lambda: conn)
    monkeypatch.setattr(ms, 'get_db', lambda: conn)
    monkeypatch.setattr(mr, 'select_ordered_keys', lambda is_image_only=False: [])
    monkeypatch.setattr(mr, 'sync_scores_macro_impact', lambda snap: 0)

    # Simulate failed Tier-0 network fetches returning only cached rows
    monkeypatch.setattr(
        mr,
        'fetch_all_official_indicators',
        lambda force_live=True: (ms.load_cached_official_indicators(conn), []),
    )
    # Provide allowlisted evidence items covering remittances, tourism, brent, and rating
    today_iso = datetime.now(timezone.utc).date().isoformat()
    monkeypatch.setattr(
        mr,
        'fetch_live_sl_official_evidence',
        lambda: {
            'total_items': 4,
            'unique_urls': 4,
            'buckets': {
                'fx_reserves': [
                    {
                        'title': 'Sri Lanka remittances rise 18.4% YoY in November',
                        'snippet': 'CBSL reports worker remittances up 18.4% while Brent crude stood at $71.50.',
                        'url': 'https://www.cbsl.gov.lk/en/news/remittances-nov',
                        'published_date': today_iso,
                        'source_name': 'Central Bank of Sri Lanka',
                    }
                ],
                'sectors_external': [
                    {
                        'title': 'Tourism revenue grows 24.5% YoY',
                        'snippet': 'SLTDA confirms tourism earnings increased 24.5% YoY.',
                        'url': 'https://www.sltda.gov.lk/en/statistics',
                        'published_date': today_iso,
                        'source_name': 'SLTDA',
                    }
                ],
                'fiscal_political': [
                    {
                        'title': 'Fitch affirms Sri Lanka sovereign rating with positive outlook',
                        'snippet': 'Rating upgrade momentum continues.',
                        'url': 'https://www.fitchratings.com/research/sovereigns/sri-lanka',
                        'published_date': today_iso,
                        'source_name': 'Fitch Ratings',
                    }
                ],
                'monetary_inflation': [],
            },
        },
    )

    out = mr.refresh_macro_regime_with_ai(force=True)
    assert out['refreshed'] is True
    cached_after = ms.load_cached_official_indicators(conn)
    # Cached AWPR survived force=True!
    assert cached_after['cbsl_awpr_pct']['value'] == 9.85
    # Evidence extraction + political score derivation populated missing Top-10 keys!
    assert cached_after['remittances_yoy_pct']['value'] == 18.4
    assert cached_after['tourism_revenue_yoy_pct']['value'] == 24.5
    assert cached_after['brent_crude_usd']['value'] == 71.5
    assert cached_after['fuel_import_shock']['value'] is not None
    assert cached_after['political_regulatory_score']['value'] > 0
    conn.close()


def test_macro_event_overlays_full_crud_and_validation(tmp_path, monkeypatch):
    import sqlite3
    from fastapi.testclient import TestClient
    from server.app import create_app
    import server.routes.macro_regime as mr_route
    import server.services.macro_regime as mr_svc

    db_path = tmp_path / 'events_test.db'
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    mr_svc.ensure_event_overlays_table(conn)

    monkeypatch.setattr(mr_route, 'get_db', lambda: conn)
    monkeypatch.setattr(mr_svc, 'get_db', lambda: conn)

    client = TestClient(create_app())

    # Invalid date range rejected with 400
    r_bad = client.post(
        '/api/macro-regime/events',
        json={
            'title': 'Bad Window',
            'effective_from': '2026-12-31',
            'expires_at': '2026-01-01',
            'score_delta': 2.0,
        },
    )
    assert r_bad.status_code == 400

    # Create valid event using alias fields (affected_sectors, impact_score)
    r_create = client.post(
        '/api/macro-regime/events',
        json={
            'title': 'IMF 4th Review Approval',
            'event_type': 'imf_debt',
            'impact_score': 4.0,
            'affected_sectors': ['Banks'],
            'effective_from': '2026-01-01',
            'expires_at': '2027-12-31',
            'notes': 'Tranche unlocked',
        },
    )
    assert r_create.status_code == 200
    ev_id = r_create.json()['event']['id']
    assert r_create.json()['event']['score_delta'] == 4.0
    assert r_create.json()['event']['is_active'] is True

    # List all & active_only
    r_list = client.get('/api/macro-regime/events')
    assert r_list.status_code == 200
    assert r_list.json()['count'] == 1
    assert r_list.json()['active_count'] == 1

    # PATCH deactivate
    r_patch = client.patch(f'/api/macro-regime/events/{ev_id}', json={'is_active': False, 'score_delta': 2.5})
    assert r_patch.status_code == 200
    assert r_patch.json()['event']['is_active'] is False
    assert r_patch.json()['event']['score_delta'] == 2.5

    r_active = client.get('/api/macro-regime/events?active_only=true')
    assert r_active.status_code == 200
    assert r_active.json()['count'] == 0

    # DELETE event + 404 on repeat
    r_del = client.delete(f'/api/macro-regime/events/{ev_id}')
    assert r_del.status_code == 200
    r_del2 = client.delete(f'/api/macro-regime/events/{ev_id}')
    assert r_del2.status_code == 404
    conn.close()





