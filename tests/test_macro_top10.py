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
