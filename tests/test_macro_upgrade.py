from datetime import datetime, timezone

from server.db.connection import create_database, set_db_for_tests
from server.services.macro_regime import (
    _derive_regime_metrics,
    apply_bounded_macro_rating_adjustment,
    compute_active_event_delta,
    compute_stock_macro_overlay,
    list_active_event_overlays,
    upsert_event_overlay,
)
from server.services.macro_sources import (
    MACRO_CATEGORY_WEIGHTS,
    compute_freshness_multiplier,
    compute_staleness_days,
    enrich_indicator_freshness,
)


def test_macro_category_weights_sum_to_one():
    assert abs(sum(MACRO_CATEGORY_WEIGHTS.values()) - 1.0) < 1e-9
    assert MACRO_CATEGORY_WEIGHTS['interest_rates_cbsl'] == 0.25
    assert MACRO_CATEGORY_WEIGHTS['fx_lkr_stability'] == 0.20
    assert MACRO_CATEGORY_WEIGHTS['political_stability'] == 0.15


def test_staleness_decay_and_degraded_flags():
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    assert compute_staleness_days('2026-12-25', now_dt=now) == 0
    assert compute_staleness_days('2026-12-10', now_dt=now) == 15
    assert compute_freshness_multiplier('fx_lkr_stability', 0) == 1.0
    assert compute_freshness_multiplier('fx_lkr_stability', 300) == 0.35
    assert compute_freshness_multiplier('interest_rates_cbsl', 60) < 1.0

    enriched, degraded, summary = enrich_indicator_freshness(
        {
            'usd_lkr_spot': {'value': 333.1, 'as_of_date': '2026-12-01'},
            'cbsl_opr_pct': {'value': 9.0, 'as_of_date': '2026-12-24'},
        },
        now_dt=now,
    )
    assert enriched['usd_lkr_spot']['degraded_source'] is True
    assert enriched['cbsl_opr_pct']['degraded_source'] is False
    assert degraded == ['usd_lkr_spot']
    assert summary['degraded_count'] == 1


def test_structural_weights_and_bounded_rating_cap():
    factors = [
        {'key': 'interest_rates_cbsl', 'score': -0.8, 'confidence': 0.9, 'staleness_days': 0},
        {'key': 'external_tourism_commodities', 'score': 0.8, 'confidence': 0.9, 'staleness_days': 0},
    ]
    overall, vol_mult, _ = _derive_regime_metrics(factors)
    # Rates (0.25) outweighs tourism (0.10), so overall score must be negative
    assert overall < 0.0
    assert 0.85 <= vol_mult <= 1.40

    adj_comp, adj_rating = apply_bounded_macro_rating_adjustment(80.0, 'Strong Buy', True, [], -90.0)
    assert adj_comp == 74.6  # capped at -5.4 / [-6, +6]
    assert adj_rating == 'Buy'  # Strong Buy downgrade guard


def test_time_boxed_event_overlays_ignore_expired_and_clamp():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        upsert_event_overlay(
            conn,
            {
                'id': 'ev-active-bank',
                'title': 'Temporary bank windfall levy',
                'category': 'fiscal_imf_tax_policy',
                'effective_from': '2026-12-01',
                'expires_at': '2027-06-01',
                'sectors': ['Banks'],
                'score_delta': -15.0,  # clamped to -10.0
                'confidence': 1.0,
                'verified': True,
            },
        )
        upsert_event_overlay(
            conn,
            {
                'id': 'ev-expired',
                'title': 'Old expired tariff',
                'category': 'political_stability',
                'effective_from': '2024-01-01',
                'expires_at': '2025-01-01',
                'sectors': ['Banks'],
                'score_delta': -10.0,
                'confidence': 1.0,
                'verified': True,
            },
        )
        now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        active = list_active_event_overlays(conn, now_dt=now)
        assert [e['id'] for e in active] == ['ev-active-bank']
        assert active[0]['score_delta'] == -10.0

        delta_bank = compute_active_event_delta(sector='Banks', event_overlays=active, now_dt=now)
        delta_telco = compute_active_event_delta(sector='Telecommunication Services', event_overlays=active, now_dt=now)
        assert delta_bank == -10.0
        assert delta_telco == 0.0

        snap = {'factors': [{'key': 'interest_rates_cbsl', 'score': 0.0, 'confidence': 0.9}], 'active_event_overlays': active}
        m_score, _, _, _ = compute_stock_macro_overlay(sector='Banks', macro_snap=snap)
        assert m_score == -10.0
    finally:
        set_db_for_tests(None)
        conn.close()
