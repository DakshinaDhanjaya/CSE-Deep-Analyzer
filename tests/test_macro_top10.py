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
        assert body['macro_regime_version'] == 'top10_v1'
        assert 'top10_macro' in body
        assert 'calibration_meta' in body
        assert 'sector_macro_impacts' in body
    finally:
        set_db_for_tests(None)
        conn.close()


