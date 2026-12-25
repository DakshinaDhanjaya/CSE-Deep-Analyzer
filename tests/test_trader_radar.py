from datetime import date, timedelta
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.companies import upsert_company
from server.db.connection import close_db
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
from server.services.trader_radar import (
    CSE_ROUND_TRIP_FEE_PCT,
    assign_cse_rs_ratings,
    compute_cse_trader_radar,
)


def _make_bars(
    symbol: str,
    closes: list[float],
    volumes: list[float] | None = None,
    spread_pct: float = 0.015,
) -> list[PriceBar]:
    start = date(2026, 1, 1)
    bars: list[PriceBar] = []
    for idx, c in enumerate(closes):
        d = (start + timedelta(days=idx)).isoformat()
        v = volumes[idx] if volumes is not None else 50000.0
        bars.append(
            PriceBar(
                symbol=symbol,
                date=d,
                open=round(c * 0.995, 2),
                high=round(c * (1.0 + spread_pct), 2),
                low=round(c * (1.0 - spread_pct), 2),
                close=round(c, 2),
                volume=v,
            )
        )
    return bars


def test_cse_fee_deduction_in_net_rr_ratio():
    closes = [100.0 + i * 0.1 for i in range(60)]
    bars = _make_bars('FEE.N0000', closes, spread_pct=0.01)
    aspi = _make_bars('ASPI', [10000.0 for _ in range(60)])
    radar = compute_cse_trader_radar(
        prices=bars,
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
        fair_value=130.0,
        mos_pct=18.0,
    )
    price = bars[-1].close
    expected_up = round(((radar['target_price'] - price) / price) * 100.0 - CSE_ROUND_TRIP_FEE_PCT, 2)
    expected_risk = round(((price - radar['stop_loss']) / price) * 100.0 + CSE_ROUND_TRIP_FEE_PCT, 2)
    expected_rr = round(expected_up / expected_risk, 2)
    assert radar['net_upside_pct'] == expected_up
    assert radar['net_risk_pct'] == expected_risk
    assert radar['net_rr_ratio'] == expected_rr


def test_entry_timing_separation_buy_now_accumulate_and_trader_momentum():
    aspi = _make_bars('ASPI', [10000.0 for _ in range(210)])

    up_closes = [80.0 + i * 0.25 for i in range(210)]
    up_vols = [40000.0 if i % 2 == 0 else 85000.0 for i in range(210)]
    buy_now = compute_cse_trader_radar(
        prices=_make_bars('BUYN.N0000', up_closes, up_vols),
        aspi_prices=aspi,
        rating='Strong Buy',
        safety_tier='Safe',
        fair_value=up_closes[-1] * 1.45,
        mos_pct=31.0,
        quality=80.0,
        roe=18.0,
        momentum=70.0,
        tech_signal='Strong Bullish',
        rs_rating_override=88,
    )
    assert buy_now['market_stage'] == 'Stage 2 (Uptrend)'
    assert buy_now['action_status'] == 'BUY NOW (Aligned)'

    down_closes = [140.0 - i * 0.20 for i in range(210)]
    accumulate = compute_cse_trader_radar(
        prices=_make_bars('ACCU.N0000', down_closes),
        aspi_prices=aspi,
        rating='Strong Buy',
        safety_tier='Safe',
        fair_value=down_closes[-1] * 1.8,
        mos_pct=44.0,
        quality=82.0,
        roe=19.0,
        momentum=30.0,
        tech_signal='Bearish',
        rs_rating_override=25,
    )
    # Calibrated Fix #2: Strong fundamentals (Strong Buy + Safe) in Stage 4 wait for breakout instead of AVOID / EXIT
    assert accumulate['market_stage'] == 'Stage 4 (Downtrend)'
    assert accumulate['action_status'] == 'WAIT FOR BREAKOUT'
    assert accumulate['action_status'] != 'BUY NOW (Aligned)'

    accum_closes = [100.0 + i * 0.2 for i in range(210)]
    accum_vols = [10000.0 for _ in range(200)] + [90000.0 for _ in range(10)]
    trader_mom = compute_cse_trader_radar(
        prices=_make_bars('MOMT.N0000', accum_closes, accum_vols),
        aspi_prices=aspi,
        rating='Hold',
        safety_tier='Moderate',
        fair_value=120.0,
        mos_pct=-10.0,
        momentum=78.0,
        tech_signal='Bullish',
        rs_rating_override=85,
    )
    assert trader_mom['smart_money_signal'] == 'Accumulation'
    assert trader_mom['action_status'] == 'TRADER MOMENTUM'


def test_rs_rating_accumulation_distribution_and_all_four_playbooks():
    rs_map = assign_cse_rs_ratings({'A.N0000': -10.0, 'B.N0000': 5.0, 'C.N0000': 25.0, 'D.N0000': None})
    assert rs_map['A.N0000'] == 1
    assert rs_map['B.N0000'] == 50
    assert rs_map['C.N0000'] == 99
    assert rs_map['D.N0000'] is None

    aspi = _make_bars('ASPI', [10000.0 for _ in range(210)])
    leader_closes = [100.0 + i * 0.3 for i in range(200)] + [160.0 + (i % 2) * 0.2 for i in range(10)]
    leader_vols = [20000.0 for _ in range(200)] + [120000.0 if i % 2 == 1 else 20000.0 for i in range(10)]
    leader = compute_cse_trader_radar(
        prices=_make_bars('LEAD.N0000', leader_closes, leader_vols, spread_pct=0.005),
        aspi_prices=aspi,
        rating='Strong Buy',
        safety_tier='Safe',
        data_source='db',
        fair_value=leader_closes[-1] * 1.45,
        mos_pct=31.0,
        quality=82.0,
        valuation=78.0,
        growth=70.0,
        momentum=76.0,
        liquidity=75.0,
        roe=18.5,
        roic=15.0,
        pe=7.5,
        div_yield_pct=6.5,
        tech_signal='Strong Bullish',
        illiquid=False,
        red_flags=[],
        rs_rating_override=92,
    )
    assert leader['smart_money_signal'] == 'Accumulation'
    assert 'Buffett Moat' in leader['playbooks']
    assert 'Minervini Leader' in leader['playbooks']
    assert 'Lynch GARP' in leader['playbooks']
    assert 'Dividend Fortress' in leader['playbooks']

    dist_closes = [150.0 - i * 0.25 for i in range(210)]
    dist_vols = [100000.0 for _ in range(210)]
    dist_bars = _make_bars('DIST.N0000', dist_closes, dist_vols)
    # Give last 10 sessions closes near the low so CLV/CMF confirms genuine selling pressure
    for b in dist_bars[-10:]:
        b.high = b.close * 1.03
        b.low = b.close * 0.999
    dist = compute_cse_trader_radar(
        prices=dist_bars,
        aspi_prices=aspi,
        rating='Sell',
        safety_tier='High Risk',
        red_flags=['Negative Profitability'],
    )
    assert dist['smart_money_signal'] == 'Distribution'
    assert dist['action_status'] == 'AVOID / EXIT'
    assert dist['playbooks'] == []


def test_screener_signals_and_db_radar_parity(tmp_path, monkeypatch):
    db_file = tmp_path / 'radar_parity.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()

    app = create_app()
    upsert_company(CompanyRecord(symbol='RDR.N0000', name='Radar Test PLC', sector='Banks'))
    bars = _make_bars('RDR.N0000', [100.0 + i * 0.2 for i in range(80)])
    upsert_prices_bulk(bars)

    score = ScoreRecord(
        symbol='RDR.N0000',
        composite=74.2,
        rating='Buy',
        confidence='High',
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', weight=0.3, effective_weight=0.3, score=76.0, metrics={}),
            'quality': PillarScore(key='quality', label='Quality', weight=0.3, effective_weight=0.3, score=75.0, metrics={}),
            'growth': PillarScore(key='growth', label='Growth', weight=0.2, effective_weight=0.2, score=68.0, metrics={}),
            'momentum': PillarScore(key='momentum', label='Momentum', weight=0.1, effective_weight=0.1, score=70.0, metrics={}),
            'liquidity': PillarScore(key='liquidity', label='Liquidity', weight=0.1, effective_weight=0.1, score=72.0, metrics={}),
        },
        drivers=ScoreDriversPayload(
            metrics=ScoreDriversMetrics(pe=5.2, pb=0.8, roe=16.5, dividend_yield=6.2),
            rating_eligible=True,
            safety_grade='Safe',
        ),
        flags=[],
        report_period_used='2026-03-31',
        computed_at='2026-12-15T00:00:00Z',
        data_source='db',
        fair_value=145.0,
        mos_pct=20.0,
        safety_tier='Safe',
        rs_rating=84,
        rs_vs_aspi_63d_pct=14.25,
        rvol_20d=1.35,
        accum_ratio_10d=1.62,
        smart_money_signal='Accumulation',
        market_stage='Stage 2 (Uptrend)',
        pct_from_52w_high=-4.5,
        vcp_tightness=0.72,
        action_status='BUY NOW (Aligned)',
        action_reason='Buy fundamentals aligned with Stage 2 timing.',
        playbooks=['Buffett Moat', 'Dividend Fortress'],
        entry_zone_low=114.0,
        entry_zone_high=117.5,
        stop_loss=105.0,
        target_price=145.0,
        net_rr_ratio=2.35,
        net_upside_pct=23.5,
        net_risk_pct=10.0,
    )
    upsert_score(score)
    loaded = get_score_by_symbol('RDR.N0000')
    assert loaded is not None
    assert loaded.playbooks == ['Buffett Moat', 'Dividend Fortress']
    assert loaded.action_status == 'BUY NOW (Aligned)'

    client = TestClient(app)
    scr = client.get('/api/screener?playbook=Buffett+Moat&actionStatus=BUY+NOW+(Aligned)').json()
    assert len(scr['items']) == 1
    row = scr['items'][0]
    sig = client.get('/api/signals/RDR.N0000').json()
    radar = sig['trader_radar']

    for key in (
        'rs_rating',
        'rs_vs_aspi_63d_pct',
        'rvol_20d',
        'accum_ratio_10d',
        'smart_money_signal',
        'market_stage',
        'pct_from_52w_high',
        'vcp_tightness',
        'action_status',
        'action_reason',
        'playbooks',
        'entry_zone_low',
        'entry_zone_high',
        'stop_loss',
        'target_price',
        'net_rr_ratio',
        'net_upside_pct',
        'net_risk_pct',
    ):
        assert row[key] == radar[key]
    assert row['rating'] == sig['score']['rating']
    assert row['rating_note'] == sig['score']['rating_note']
    assert row['composite'] == sig['score']['composite']
    close_db()


def test_optimizer_inherits_settings_risk_free_rate(tmp_path, monkeypatch):
    from server.db.settings import save_settings

    db_file = tmp_path / 'opt_rf.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()

    app = create_app()
    save_settings({'risk_free_rate': 0.115})
    client = TestClient(app)
    res = client.post(
        '/api/portfolio-optimizer/analyze',
        json={
            'risk_profile': 'balanced',
            'mode': 'new_portfolio',
            'investment_capital_lkr': 100000.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data['constraints']['risk_free_rate_pct'] == 11.5
    close_db()


def test_bounded_accum_ratio_fallback_target_rr_and_buy_now_rs_gate():
    aspi = _make_bars('ASPI', [10000.0 for _ in range(100)])

    all_up_bars = _make_bars('UP10.N0000', [100.0 + i * 0.5 for i in range(60)], volumes=[50000.0 for _ in range(60)])
    up_res = compute_cse_trader_radar(
        prices=all_up_bars,
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
        fair_value=160.0,
        mos_pct=15.0,
        tech_signal='Bullish',
        rs_rating_override=70,
    )
    assert up_res['accum_ratio_10d'] == 10.0

    sparse_bars = _make_bars('SPRS.N0000', [100.0, 101.0, 102.0, 103.0], volumes=[1000.0, 2000.0, 3000.0, 4000.0])
    sparse_res = compute_cse_trader_radar(
        prices=sparse_bars,
        aspi_prices=aspi,
        rating='Hold',
        safety_tier='Moderate',
    )
    assert sparse_res['accum_ratio_10d'] == 10.0
    assert sparse_res['smart_money_signal'] == 'Neutral'

    crash_closes = [1000.0 for _ in range(40)] + [10.0 for _ in range(20)]
    crash_res = compute_cse_trader_radar(
        prices=_make_bars('CRSH.N0000', crash_closes, spread_pct=0.01),
        aspi_prices=aspi,
        rating='Hold',
        safety_tier='Moderate',
        fair_value=None,
    )
    # Phase 1.2: Crashed stock without FV returns None target (no fake 52W high bounce)
    assert crash_res['target_price'] is None or crash_res['target_price'] <= 20.0
    assert crash_res['net_rr_ratio'] is None or crash_res['net_rr_ratio'] <= 15.0

    lagging_stage1 = compute_cse_trader_radar(
        prices=_make_bars('LAGG.N0000', [100.0 for _ in range(60)]),
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
        fair_value=140.0,
        mos_pct=25.0,
        momentum=55.0,
        tech_signal='Neutral',
        rs_rating_override=33,
    )
    assert lagging_stage1['action_status'] != 'BUY NOW (Aligned)'
    assert lagging_stage1['action_status'] == 'ACCUMULATE (Value Dip)'


def test_cse_low_volume_consolidation_dampening_vs_breakout_accumulation():
    aspi = _make_bars('ASPI', [10000.0 for _ in range(70)])

    sideways_vols = [100000.0 for _ in range(50)] + [40000.0 for _ in range(19)] + [26000.0]
    sideways_closes = [100.0 for _ in range(60)] + [100.0 + i * 0.1 for i in range(10)]
    quiet = compute_cse_trader_radar(
        prices=_make_bars('QUIET.N0000', sideways_closes, sideways_vols),
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
    )
    assert quiet['accum_ratio_10d'] is not None
    assert quiet['accum_ratio_10d'] <= 2.50
    assert quiet['smart_money_signal'] != 'Accumulation'

    breakout_vols = [20000.0 for _ in range(50)] + [18000.0 for _ in range(10)] + [30000.0 for _ in range(9)] + [38000.0]
    breakout_closes = [100.0 for _ in range(60)] + [100.0 + i * 0.4 for i in range(10)]
    breakout = compute_cse_trader_radar(
        prices=_make_bars('BRKT.N0000', breakout_closes, breakout_vols),
        aspi_prices=aspi,
        rating='Buy',
        safety_tier='Safe',
    )
    assert breakout['rvol_20d'] >= 1.15
    assert breakout['accum_ratio_10d'] >= 1.50
    assert breakout['smart_money_signal'] == 'Accumulation'
