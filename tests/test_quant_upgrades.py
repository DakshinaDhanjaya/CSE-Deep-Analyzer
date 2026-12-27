from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List

from server.services.calibration import (
    apply_institutional_rating_gates,
    compute_investor_trader_scores,
)
from server.services.macro_regime import apply_bounded_macro_rating_adjustment
from server.services.math_utils import (
    beneish_m_score_5,
    compute_bank_justified_pb,
    compute_cost_of_equity,
    detect_value_trap,
)
from server.services.trader_radar import classify_action_and_playbooks, compute_cse_trader_radar


def _make_bars(closes: List[float], vol: float = 50000.0, high_pad: float = 1.01, low_pad: float = 0.99) -> List[Dict]:
    start = date(2025, 1, 1)
    out = []
    for i, c in enumerate(closes):
        out.append({
            'date': (start + timedelta(days=i)).isoformat(),
            'open': c,
            'high': c * high_pad,
            'low': c * low_pad,
            'close': c,
            'volume': vol,
        })
    return out


def test_stage4_precedence_over_stage3() -> None:
    # Steady downtrend: P < SMA50 < SMA200 with heavy selling
    closes = [150.0 - i * 0.4 for i in range(260)]
    bars = _make_bars(closes, vol=100000.0)
    aspi = _make_bars([10000.0 + i * 2.0 for i in range(260)], vol=1.0)
    res = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Sell',
        safety_tier='Caution',
        data_source='db',
        fair_value=40.0,
        mos_pct=-10.0,
        quality=40.0,
        valuation=40.0,
        growth=30.0,
        momentum=25.0,
        liquidity=60.0,
        roe=5.0,
        roic=4.0,
        pe=20.0,
        div_yield_pct=0.0,
        peg_ratio=None,
        tech_signal='Bearish',
        illiquid=False,
        red_flags=[],
    )
    assert res['market_stage'] == 'Stage 4 (Downtrend)'


def test_overvalued_downtrend_has_no_fake_rr() -> None:
    closes = [150.0 - i * 0.35 for i in range(260)]
    bars = _make_bars(closes, vol=80000.0)
    aspi = _make_bars([10000.0 for _ in range(260)], vol=1.0)
    res = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Sell',
        safety_tier='High Risk',
        data_source='db',
        fair_value=20.0,  # far below current price (~59)
        mos_pct=-60.0,
        quality=30.0,
        valuation=20.0,
        growth=10.0,
        momentum=20.0,
        liquidity=50.0,
        roe=-5.0,
        roic=-5.0,
        pe=None,
        div_yield_pct=0.0,
        peg_ratio=None,
        tech_signal='Strong Bearish',
        illiquid=False,
        red_flags=[],
    )
    assert res['target_price'] is None
    assert res['net_rr_ratio'] is None
    assert res.get('rr_invalid_reason') == 'Sell'


def test_single_day_crossing_low_clv_does_not_trigger_accumulation() -> None:
    closes = [100.0 for _ in range(260)]
    bars = _make_bars(closes, vol=10000.0)
    # Huge 10x single-day volume spike closing near the low (CLV < 0)
    bars[-1]['high'] = 120.0
    bars[-1]['low'] = 98.0
    bars[-1]['close'] = 99.0
    bars[-1]['volume'] = 100000.0
    aspi = _make_bars([10000.0 for _ in range(260)], vol=1.0)
    res = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Hold',
        safety_tier='Moderate',
        data_source='db',
        fair_value=110.0,
        mos_pct=10.0,
        quality=55.0,
        valuation=55.0,
        growth=50.0,
        momentum=50.0,
        liquidity=60.0,
        roe=10.0,
        roic=8.0,
        pe=12.0,
        div_yield_pct=2.0,
        peg_ratio=None,
        tech_signal='Neutral',
        illiquid=False,
        red_flags=[],
    )
    assert res['smart_money_signal'] != 'Accumulation'


def test_beneish_m_score_blocks_buy_rating() -> None:
    prev = {'revenue': 1000.0, 'trade_receivables': 100.0, 'gross_profit': 400.0, 'current_assets': 500.0, 'ppe': 500.0, 'total_assets': 1000.0, 'net_profit': 100.0, 'operating_cash_flow': 110.0}
    curr = {'revenue': 1500.0, 'trade_receivables': 450.0, 'gross_profit': 300.0, 'current_assets': 600.0, 'ppe': 300.0, 'total_assets': 1400.0, 'net_profit': 300.0, 'operating_cash_flow': 10.0}
    m = beneish_m_score_5(curr, prev)
    assert m['flag'] is True
    rating, note = apply_institutional_rating_gates(
        composite=75.0,
        base_composite=75.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=75.0,
        quality_score=75.0,
        momentum_score=65.0,
        mos_pct=25.0,
        macro_impact_score=0.0,
        macro_stance='Neutral',
        flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
        beneish_flag=True,
    )
    assert rating == 'Hold'
    assert 'Beneish' in str(note or '')


def test_value_trap_detector_and_rating_cap() -> None:
    vt = detect_value_trap(
        mos_pct=30.0,
        pe=5.0,
        revenue_yoy_pct=-15.0,
        margin_or_roe_delta_bps=-450.0,
        market_stage='Stage 4 (Downtrend)',
        rs_rating=20,
    )
    assert vt['is_value_trap'] is True
    rating, note = apply_institutional_rating_gates(
        composite=72.0,
        base_composite=72.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=80.0,
        quality_score=68.0,
        momentum_score=50.0,
        mos_pct=30.0,
        macro_impact_score=0.0,
        macro_stance='Neutral',
        flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
        value_trap_flag=True,
    )
    assert rating == 'Hold'
    assert 'Value Trap' in str(note or '')


def test_dividend_fortress_rejects_unsustainable_yield_trap() -> None:
    out = classify_action_and_playbooks(
        {'market_stage': 'Stage 2 (Uptrend)', 'smart_money_signal': 'Neutral', 'rs_rating': 60, 'pct_from_52w_high': -5.0, 'vcp_tightness': 0.8, 'net_rr_ratio': 1.5},
        rating='Buy',
        safety_tier='Safe',
        data_source='db',
        mos_pct=10.0,
        quality=70.0,
        valuation=65.0,
        growth=50.0,
        momentum=60.0,
        liquidity=60.0,
        roe=15.0,
        roic=12.0,
        pe=8.0,
        div_yield_pct=32.0,  # Special dividend trap > 25%
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
    )
    assert 'Dividend Fortress' not in out['playbooks']


def test_bank_justified_pb_scales_inversely_with_tbill_rate() -> None:
    ke_low = compute_cost_of_equity(0.08, 1.0)['ke']
    ke_high = compute_cost_of_equity(0.18, 1.0)['ke']
    pb_low_rf = compute_bank_justified_pb(0.18, ke_low)
    pb_high_rf = compute_bank_justified_pb(0.18, ke_high)
    assert pb_low_rf is not None and pb_high_rf is not None
    assert pb_low_rf > pb_high_rf


def test_missing_pillars_and_macro_base_composite_exemption() -> None:
    # Missing 2 pillars (<3) must cap at Hold
    r_miss, _ = apply_institutional_rating_gates(
        composite=78.0,
        base_composite=78.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=80.0,
        quality_score=80.0,
        momentum_score=60.0,
        mos_pct=25.0,
        macro_impact_score=0.0,
        macro_stance='Neutral',
        flags=[],
        scored_pillars=['valuation', 'quality'],
    )
    assert r_miss == 'Hold'

    # Macro headwind exempt when base_composite >= 70.0 even if adjusted composite dropped below 70.0
    adj_comp, unchanged_rating = apply_bounded_macro_rating_adjustment(71.0, 'Buy', True, [], -40.0)
    assert adj_comp == 68.6
    assert unchanged_rating == 'Buy'
    r_exempt, _ = apply_institutional_rating_gates(
        composite=adj_comp,
        base_composite=71.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=72.0,
        quality_score=72.0,
        momentum_score=55.0,
        mos_pct=25.0,
        macro_impact_score=-15.0,
        macro_stance='Headwind',
        flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert r_exempt == 'Buy'


def test_investor_trader_subscores_bounded() -> None:
    scores = compute_investor_trader_scores(
        valuation_score=80.0,
        quality_score=85.0,
        growth_score=70.0,
        momentum_score=65.0,
        liquidity_score=75.0,
        safety_tier='Safe',
        mos_pct=25.0,
        rs_rating=82,
        market_stage='Stage 2 (Uptrend)',
        smart_money_signal='Accumulation',
        vcp_tightness=0.72,
        net_rr_ratio=2.4,
    )
    assert 0.0 <= scores['investor_conviction_score'] <= 100.0
    assert 0.0 <= scores['trader_setup_score'] <= 100.0
    assert scores['investor_conviction_score'] >= 75.0
    assert scores['trader_setup_score'] >= 75.0


def test_finalize_scored_record_wires_all_quant_overlays() -> None:
    from server.models import (
        AppSettings,
        CompanyRecord,
        PillarScore,
        ReportRecord,
        ScoreDriversMetrics,
        ScoreDriversPayload,
        ScoreRecord,
    )
    from server.services.recompute import _finalize_scored_record

    bars = _make_bars([100.0 + i * 0.25 for i in range(260)], vol=60000.0)
    aspi = _make_bars([10000.0 + i * 1.5 for i in range(260)], vol=1.0)
    company = CompanyRecord(symbol='TEST.N0000', name='Test Bank PLC', sector='Banks')
    reports = [
        ReportRecord(symbol='TEST.N0000', period='Annual', fiscal_year=2025, level='Group', status='valid', revenue=1000.0, net_profit=150.0, total_equity=1000.0, total_assets=5000.0),
        ReportRecord(symbol='TEST.N0000', period='Annual', fiscal_year=2026, level='Group', status='valid', revenue=1200.0, net_profit=200.0, total_equity=1150.0, total_assets=5500.0),
    ]
    sc = ScoreRecord(
        symbol='TEST.N0000',
        composite=72.0,
        rating='Buy',
        confidence='High',
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', role='fundamental', weight=30.0, effective_weight=30.0, score=72.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'quality': PillarScore(key='quality', label='Quality', role='fundamental', weight=30.0, effective_weight=30.0, score=78.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'growth': PillarScore(key='growth', label='Growth', role='fundamental', weight=20.0, effective_weight=20.0, score=68.0, coverage=1.0, metrics_used=3, metrics_total=3),
            'momentum': PillarScore(key='momentum', label='Momentum', role='market', weight=20.0, effective_weight=20.0, score=66.0, coverage=1.0, metrics_used=3, metrics_total=3),
        },
        drivers=ScoreDriversPayload(
            metrics=ScoreDriversMetrics(pe=6.5, pb=1.0, roe=17.5, dividend_yield=5.0),
            rating_eligible=True,
            safety_grade='Safe',
        ),
        flags=[],
        computed_at='2026-12-25T00:00:00Z',
    )
    macro_snap = {'official_indicators': {'cbsl_opr_pct': {'value': 9.0}}, 'factors': [], 'sector_tilts': {}}
    out = _finalize_scored_record(
        sc,
        company=company,
        price=bars[-1]['close'],
        price_bars_count=len(bars),
        has_voting_sibling=False,
        tv={'beta': 1.1},
        usable_rep=None,
        tech_sig=None,
        prev_tech_sig=None,
        qual_sum=None,
        macro_snap=macro_snap,
        settings=AppSettings(),
        prices=bars,
        aspi_prices=aspi,
        reports=reports,
    )
    assert out.drivers.tbill_rf_used == 0.09
    assert out.drivers.cost_of_equity is not None and 0.13 <= out.drivers.cost_of_equity <= 0.30
    assert out.drivers.earnings_yield_spread_vs_tbill is not None
    assert out.drivers.bank_justified_pb is not None
    assert out.drivers.investor_conviction_score is not None and 0.0 <= out.drivers.investor_conviction_score <= 100.0
    assert out.drivers.trader_setup_score is not None and 0.0 <= out.drivers.trader_setup_score <= 100.0
    assert out.drivers.max_drawdown_252d is not None
    assert out.drivers.zero_vol_ratio_60d is not None


def test_sell_high_risk_blocks_target_and_rr_even_with_high_mos() -> None:
    bars = _make_bars([10.0 + (i % 3) * 0.1 for i in range(100)], vol=50000.0)
    aspi = _make_bars([10000.0 for _ in range(100)], vol=1.0)
    res = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Sell',
        safety_tier='High Risk',
        data_source='db',
        fair_value=20.0,  # 2x current price
        mos_pct=50.0,
        quality=30.0,
        valuation=70.0,
        growth=10.0,
        momentum=30.0,
        liquidity=50.0,
        roe=-5.0,
        roic=-5.0,
        pe=None,
        div_yield_pct=0.0,
        peg_ratio=None,
        tech_signal='Neutral',
        illiquid=False,
        red_flags=[],
    )
    assert res['action_status'] == 'AVOID / EXIT'
    assert res['target_price'] is None
    assert res['net_rr_ratio'] is None
    assert res['net_upside_pct'] is None
    assert res['rr_invalid_reason'] == 'Sell'


def test_quiet_low_volume_drift_is_neutral_not_distribution() -> None:
    # Quiet stock with steady price and low recent volume (RVOL ~0.25x) must NOT be flagged Distribution
    closes = [100.0 + (0.05 if i % 2 == 0 else -0.05) for i in range(260)]
    bars = _make_bars(closes, vol=50000.0)
    # Drop last day volume to simulate quiet low-volume drift
    bars[-1]['volume'] = 10000.0
    aspi = _make_bars([10000.0 for _ in range(260)], vol=1.0)
    res = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
        data_source='db',
        fair_value=140.0,
        mos_pct=28.0,
        quality=75.0,
        valuation=75.0,
        growth=60.0,
        momentum=55.0,
        liquidity=60.0,
        roe=15.0,
        roic=12.0,
        pe=8.0,
        div_yield_pct=4.0,
        peg_ratio=None,
        tech_signal='Neutral',
        illiquid=False,
        red_flags=[],
    )
    assert res['smart_money_signal'] == 'Neutral'


def test_strong_fund_stage4_is_wait_for_breakout_not_avoid() -> None:
    out = classify_action_and_playbooks(
        {
            'market_stage': 'Stage 4 (Downtrend)',
            'smart_money_signal': 'Neutral',
            'rs_rating': 45,
            'pct_from_52w_high': -18.0,
            'vcp_tightness': 0.9,
            'net_rr_ratio': 2.0,
            'target_price': 150.0,
        },
        rating='Buy',
        safety_tier='Safe',
        data_source='db',
        mos_pct=25.0,
        quality=78.0,
        valuation=75.0,
        growth=65.0,
        momentum=40.0,
        liquidity=70.0,
        roe=18.0,
        roic=14.0,
        pe=7.0,
        div_yield_pct=5.0,
        peg_ratio=None,
        tech_signal='Bearish',
        illiquid=False,
        red_flags=[],
    )
    assert out['action_status'] == 'WAIT FOR BREAKOUT'
    assert out['target_price'] is None
    assert out['net_rr_ratio'] is None
    assert out['rr_invalid_reason'] == 'Stage 4'


def test_buy_now_blocked_on_distribution_or_cross_check_warning() -> None:
    base_radar = {
        'market_stage': 'Stage 2 (Uptrend)',
        'smart_money_signal': 'Distribution',
        'rs_rating': 80,
        'pct_from_52w_high': -4.0,
        'vcp_tightness': 0.8,
        'net_rr_ratio': 2.5,
    }
    out_dist = classify_action_and_playbooks(
        base_radar,
        rating='Strong Buy',
        safety_tier='Safe',
        data_source='db',
        mos_pct=25.0,
        quality=80.0,
        valuation=80.0,
        growth=70.0,
        momentum=70.0,
        liquidity=75.0,
        roe=18.0,
        roic=15.0,
        pe=7.0,
        div_yield_pct=5.0,
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
    )
    assert out_dist['action_status'] != 'BUY NOW (Aligned)'

    out_warn = classify_action_and_playbooks(
        dict(base_radar, smart_money_signal='Accumulation'),
        rating='Strong Buy',
        safety_tier='Safe',
        data_source='db',
        mos_pct=25.0,
        quality=80.0,
        valuation=80.0,
        growth=70.0,
        momentum=70.0,
        liquidity=75.0,
        roe=18.0,
        roic=15.0,
        pe=7.0,
        div_yield_pct=5.0,
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
        has_cross_check_warning=True,
    )
    assert out_warn['action_status'] != 'BUY NOW (Aligned)'


def test_subscore_ceilings_and_crash_guard() -> None:
    sell_scores = compute_investor_trader_scores(
        valuation_score=80.0,
        quality_score=80.0,
        growth_score=70.0,
        momentum_score=70.0,
        liquidity_score=75.0,
        safety_tier='Safe',
        mos_pct=30.0,
        rs_rating=80,
        market_stage='Stage 2 (Uptrend)',
        smart_money_signal='Accumulation',
        vcp_tightness=0.75,
        net_rr_ratio=2.5,
        rating='Sell',
        flags=[],
    )
    assert sell_scores['investor_conviction_score'] <= 35.0
    assert sell_scores['trader_setup_score'] <= 40.0

    crash_scores = compute_investor_trader_scores(
        valuation_score=80.0,
        quality_score=80.0,
        growth_score=70.0,
        momentum_score=70.0,
        liquidity_score=75.0,
        safety_tier='Moderate',
        mos_pct=20.0,
        rs_rating=60,
        market_stage='Stage 2 (Uptrend)',
        smart_money_signal='Neutral',
        vcp_tightness=0.9,
        net_rr_ratio=1.8,
        rating='Hold',
        max_drawdown_252d=80.0,
    )
    assert crash_scores['investor_conviction_score'] <= 40.0


def test_beneish_high_accrual_label_distinction() -> None:
    # Low M5 but high TATA (> 0.10) should produce High Accrual / Negative OCF Divergence
    prev = {'revenue': 1000.0, 'trade_receivables': 100.0, 'gross_profit': 400.0, 'current_assets': 500.0, 'ppe': 500.0, 'total_assets': 1000.0, 'net_profit': 100.0, 'operating_cash_flow': 100.0}
    curr = {'revenue': 1000.0, 'trade_receivables': 100.0, 'gross_profit': 400.0, 'current_assets': 500.0, 'ppe': 500.0, 'total_assets': 1000.0, 'net_profit': 200.0, 'operating_cash_flow': -50.0}
    m = beneish_m_score_5(curr, prev)
    assert m['flag'] is True
    assert m['flag_type'] == 'accrual'
    assert m['reason'] == 'High Accrual / Negative OCF Divergence'


def test_severe_stale_filing_caps_rating_safety_and_target() -> None:
    from server.models import (
        AppSettings,
        CompanyRecord,
        PillarScore,
        ReportRecord,
        ScoreDriversMetrics,
        ScoreDriversPayload,
        ScoreRecord,
    )
    from server.services.recompute import _finalize_scored_record

    bars = _make_bars([100.0 + i * 0.25 for i in range(260)], vol=60000.0)
    aspi = _make_bars([10000.0 + i * 1.5 for i in range(260)], vol=1.0)
    company = CompanyRecord(symbol='STALE.N0000', name='Stale PLC', sector='Banks')
    reports = [
        ReportRecord(symbol='STALE.N0000', period='Annual', fiscal_year=2023, period_end='2023-03-31', level='Group', status='valid', revenue=1000.0, net_profit=150.0, total_equity=1000.0, total_assets=5000.0),
    ]
    sc = ScoreRecord(
        symbol='STALE.N0000',
        composite=76.0,
        rating='Buy',
        confidence='High',
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', role='fundamental', weight=30.0, effective_weight=30.0, score=76.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'quality': PillarScore(key='quality', label='Quality', role='fundamental', weight=30.0, effective_weight=30.0, score=78.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'growth': PillarScore(key='growth', label='Growth', role='fundamental', weight=20.0, effective_weight=20.0, score=72.0, coverage=1.0, metrics_used=3, metrics_total=3),
            'momentum': PillarScore(key='momentum', label='Momentum', role='market', weight=20.0, effective_weight=20.0, score=70.0, coverage=1.0, metrics_used=3, metrics_total=3),
        },
        drivers=ScoreDriversPayload(
            metrics=ScoreDriversMetrics(pe=6.5, pb=1.0, roe=17.5, dividend_yield=5.0),
            rating_eligible=True,
            safety_grade='Safe',
        ),
        flags=[],
        computed_at='2026-12-25T00:00:00Z',
    )
    macro_snap = {'official_indicators': {'cbsl_opr_pct': {'value': 9.0}}, 'factors': [], 'sector_tilts': {}}
    out = _finalize_scored_record(
        sc,
        company=company,
        price=bars[-1]['close'],
        price_bars_count=len(bars),
        has_voting_sibling=False,
        tv={'beta': 1.0},
        usable_rep=None,
        tech_sig=None,
        prev_tech_sig=None,
        qual_sum=None,
        macro_snap=macro_snap,
        settings=AppSettings(),
        prices=bars,
        aspi_prices=aspi,
        reports=reports,
    )
    assert out.confidence == 'Low'
    assert out.safety_tier == 'Caution'
    assert out.rating == 'Hold'
    assert 'Severely stale filing (>18m)' in str(out.rating_note or '')
    assert out.target_price is None
    assert out.net_rr_ratio is None
    assert out.net_upside_pct is None


def test_dividend_fortress_excludes_above_18_pct() -> None:
    out = classify_action_and_playbooks(
        {'market_stage': 'Stage 2 (Uptrend)', 'smart_money_signal': 'Neutral', 'rs_rating': 60, 'pct_from_52w_high': -5.0, 'vcp_tightness': 0.8, 'net_rr_ratio': 1.5},
        rating='Buy',
        safety_tier='Safe',
        data_source='db',
        mos_pct=10.0,
        quality=70.0,
        valuation=65.0,
        growth=50.0,
        momentum=60.0,
        liquidity=60.0,
        roe=15.0,
        roic=12.0,
        pe=8.0,
        div_yield_pct=21.0,  # Special dividend yield > 18%
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
    )
    assert 'Dividend Fortress' not in out['playbooks']
