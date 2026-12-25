from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List

from server.models import (
    AppSettings,
    CompanyRecord,
    PillarScore,
    ReportRecord,
    ScoreDriversMetrics,
    ScoreDriversPayload,
    ScoreRecord,
)
from server.services.longitudinal import compute_longitudinal_profile
from server.services.recompute import _finalize_scored_record
from server.services.trader_radar import classify_action_and_playbooks, compute_cse_trader_radar


def _annual(
    fy: int,
    rev: float,
    gp: float,
    ebit: float,
    np_: float,
    ocf: float,
    capex: float,
    eq: float,
    ta: float,
    debt: float = 100.0,
    cash: float = 50.0,
    sh: float = 100.0,
    div: float = 0.0,
    dps: float = 0.0,
) -> ReportRecord:
    return ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=fy,
        period='Annual',
        level='Group',
        status='valid',
        period_end_date=f'{fy}-03-31',
        revenue=rev,
        gross_profit=gp,
        ebit=ebit,
        net_profit=np_,
        eps=round(np_ / sh, 4) if sh > 0 else None,
        operating_cash_flow=ocf,
        capex=capex,
        free_cash_flow=ocf - abs(capex),
        total_equity=eq,
        total_assets=ta,
        total_debt=debt,
        cash_at_end=cash,
        shares_outstanding=sh,
        dividends_paid=div,
        dividends_per_share=dps,
        interest_expense=10.0,
    )


def _quarter(fy: int, period: str, rev: float, np_: float) -> ReportRecord:
    q_month = {'Q1': '06-30', 'Q2': '09-30', 'Q3': '12-31', 'Q4': '03-31'}[period]
    return ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=fy,
        period=period,
        level='Group',
        status='valid',
        period_end_date=f'{fy}-{q_month}',
        revenue=rev,
        net_profit=np_,
    )


def _make_bars(dates: List[str], close: float = 100.0, vol: float = 50000.0) -> List[Dict]:
    return [{'date': d, 'open': close, 'high': close * 1.01, 'low': close * 0.99, 'close': close, 'volume': vol} for d in dates]


def test_10y_compounder_vs_snapshot_only() -> None:
    # 10Y steady compounder (~15% rev growth, strong GP/Assets, OCF > NP, rising IC)
    reps_10y = [
        _annual(
            fy=2017 + i,
            rev=1000.0 * (1.15 ** i),
            gp=400.0 * (1.15 ** i),
            ebit=200.0 * (1.15 ** i),
            np_=140.0 * (1.15 ** i),
            ocf=160.0 * (1.15 ** i),
            capex=40.0 * (1.15 ** i),
            eq=600.0 * (1.12 ** i),
            ta=1000.0 * (1.12 ** i),
            debt=100.0,
            cash=50.0,
            sh=100.0,
            div=40.0 * (1.12 ** i),
            dps=0.40 * (1.12 ** i),
        )
        for i in range(10)
    ]
    p10 = compute_longitudinal_profile(reps_10y, sector_model='capital_goods_general', sl_infl_5y=0.10)
    assert p10['timeline_tier'] == 'Full Cycle (8Y+)'
    assert p10['annual_years_count'] == 10
    assert p10['revenue_cagr_5y'] is not None and abs(p10['revenue_cagr_5y'] - 0.15) < 0.01
    assert p10['real_revenue_cagr_5y'] is not None and p10['real_revenue_cagr_5y'] > 0.03
    assert p10['ccr_5y_cum'] is not None and p10['ccr_5y_cum'] > 1.0
    assert p10['roiic_5y'] is not None and p10['roiic_5y'] > 0.20
    assert p10['gross_profit_to_assets'] is not None and p10['gross_profit_to_assets'] > 0.35
    assert p10['profitable_years_ratio'] == 1.0
    assert '5Y Compounder' in p10['green_flags']
    assert 'Strong 5Y Cash Conversion' in p10['green_flags']

    # 1Y snapshot only
    p1 = compute_longitudinal_profile([reps_10y[-1]], sector_model='capital_goods_general')
    assert p1['timeline_tier'] == 'Snapshot Only (<3Y)'
    assert p1['annual_years_count'] == 1
    assert p1['revenue_cagr_5y'] is None
    assert p1['ccr_5y_cum'] is None
    assert p1['roiic_5y'] is None


def test_sl_crisis_survival_score_survivor_vs_lossmaker() -> None:
    survivor = [
        _annual(2020, 1000, 400, 200, 120, 150, 30, 800, 1500, debt=200),
        _annual(2021, 1100, 440, 220, 140, 170, 35, 900, 1600, debt=200),
        _annual(2022, 1300, 500, 240, 150, 180, 40, 1000, 1800, debt=220),
        _annual(2023, 1400, 520, 250, 160, 190, 40, 1100, 1900, debt=200),
    ]
    ps = compute_longitudinal_profile(survivor, sector_model='capital_goods_general')
    assert ps['crisis_survival_score'] is not None and ps['crisis_survival_score'] >= 95.0
    assert 'SL Crisis Survivor (2020–2023)' in ps['green_flags']

    loser = [
        _annual(2020, 1000, 100, -50, -80, -40, 20, 200, 1500, debt=800),
        _annual(2021, 900, 80, -60, -100, -50, 10, 100, 1400, debt=900),
        _annual(2022, 800, 50, -120, -180, -90, 10, -50, 1300, debt=1000, sh=100),
        _annual(2023, 850, 60, -80, -120, -60, 10, -150, 1250, debt=1000, sh=180),
    ]
    pl = compute_longitudinal_profile(loser, sector_model='capital_goods_general')
    assert pl['crisis_survival_score'] is not None and pl['crisis_survival_score'] < 20.0
    assert 'SL Crisis Survivor (2020–2023)' not in pl['green_flags']


def test_share_dilution_vs_stock_split_protection() -> None:
    # Pure 2-for-1 stock split: shares double, equity barely changes (< 15%)
    split_reps = [
        _annual(2021, 1000, 300, 150, 100, 110, 20, 1000, 1500, sh=100.0),
        _annual(2022, 1050, 310, 155, 105, 115, 20, 1030, 1550, sh=100.0),
        _annual(2023, 1100, 320, 160, 110, 120, 20, 1060, 1600, sh=100.0),
        _annual(2024, 1150, 330, 165, 115, 125, 20, 1090, 1650, sh=200.0),
        _annual(2025, 1200, 340, 170, 120, 130, 20, 1120, 1700, sh=200.0),
    ]
    psplit = compute_longitudinal_profile(split_reps, sector_model='capital_goods_general')
    assert psplit['probable_stock_split'] is True
    assert psplit['share_dilution_5y_pct'] == 0.0
    assert 'Heavy Share Dilution (>25% / 5Y)' not in psplit['red_flags']

    # Genuine dilution: shares increase 60% with large equity jump from rights issue
    dil_reps = [
        _annual(2021, 1000, 300, 150, 100, 110, 20, 1000, 1500, sh=100.0),
        _annual(2022, 1050, 310, 155, 105, 115, 20, 1200, 1800, sh=120.0),
        _annual(2023, 1100, 320, 160, 110, 120, 20, 1400, 2000, sh=140.0),
        _annual(2024, 1150, 330, 165, 115, 125, 20, 1600, 2200, sh=160.0),
        _annual(2025, 1200, 340, 170, 120, 130, 20, 1800, 2400, sh=160.0),
    ]
    pdil = compute_longitudinal_profile(dil_reps, sector_model='capital_goods_general')
    assert pdil['probable_stock_split'] is False
    assert pdil['share_dilution_5y_pct'] == 60.0
    assert 'Heavy Share Dilution (>25% / 5Y)' in pdil['red_flags']


def test_quarterly_deterioration_blocks_buy_now() -> None:
    quarters = [
        _quarter(2025, 'Q1', 1000, 120),
        _quarter(2025, 'Q2', 1050, 130),
        _quarter(2025, 'Q3', 1100, 140),
        _quarter(2025, 'Q4', 1150, 150),
        _quarter(2026, 'Q1', 900, 80),   # Rev -10% YoY, NP -33.3% YoY
        _quarter(2026, 'Q2', 850, 75),   # Rev -19% YoY, NP -42.3% YoY
    ]
    pq = compute_longitudinal_profile(quarters, sector_model='capital_goods_general')
    assert pq['quarterly_deterioration_flag'] is True
    assert pq['q_np_yoy_pct'] is not None and pq['q_np_yoy_pct'] <= -30.0
    assert 'Quarterly Earnings Deterioration (YoY <= -30%)' in pq['red_flags']

    out = classify_action_and_playbooks(
        {
            'market_stage': 'Stage 2 (Uptrend)',
            'smart_money_signal': 'Accumulation',
            'rs_rating': 80,
            'pct_from_52w_high': -5.0,
            'vcp_tightness': 0.75,
            'net_rr_ratio': 2.5,
        },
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
        quarterly_deterioration_flag=True,
    )
    assert out['action_status'] != 'BUY NOW (Aligned)'


def test_dividend_aristocrat_vs_1y_fluke() -> None:
    aristocrat_reps = [
        _annual(2021 + i, 1000, 400, 200, 150, 180, 30, 1000, 1500, div=60.0, dps=0.60)
        for i in range(5)
    ]
    pa = compute_longitudinal_profile(aristocrat_reps, sector_model='capital_goods_general')
    assert pa['dividend_aristocrat'] is True
    assert pa['dividend_years_paid_5y'] == '5/5'
    assert 'Dividend Aristocrat (5Y)' in pa['green_flags']

    fluke_reps = [
        _annual(2021 + i, 1000, 400, 200, 150, 180, 30, 1000, 1500, div=(100.0 if i == 4 else 0.0), dps=(1.0 if i == 4 else 0.0))
        for i in range(5)
    ]
    pf = compute_longitudinal_profile(fluke_reps, sector_model='capital_goods_general')
    assert pf['dividend_aristocrat'] is False
    assert pf['dividend_years_paid_5y'] == '1/5'

    # 1-year fluke with 5Y history must NOT enter Dividend Fortress playbook
    out_fluke = classify_action_and_playbooks(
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
        div_yield_pct=8.0,
        peg_ratio=None,
        tech_signal='Bullish',
        illiquid=False,
        red_flags=[],
        dividend_aristocrat=False,
        dividend_years_paid_count=1,
        annual_years_count=5,
    )
    assert 'Dividend Fortress' not in out_fluke['playbooks']


def test_part_a_cins_effective_report_stale_guard() -> None:
    start = date(2025, 12, 1)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(260)]
    bars = _make_bars(dates, close=100.0, vol=50000.0)
    aspi = _make_bars(dates, close=10000.0, vol=1.0)
    company = CompanyRecord(symbol='CINS.X0000', name='Ceylinco Ins', sector='Insurance')
    sc = ScoreRecord(
        symbol='CINS.X0000',
        composite=72.0,
        rating='Buy',
        confidence='Medium',
        report_period_used='2021 Annual (Group)',
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', role='fundamental', weight=30.0, effective_weight=30.0, score=72.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'quality': PillarScore(key='quality', label='Quality', role='fundamental', weight=30.0, effective_weight=30.0, score=75.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'growth': PillarScore(key='growth', label='Growth', role='fundamental', weight=20.0, effective_weight=20.0, score=68.0, coverage=1.0, metrics_used=3, metrics_total=3),
            'momentum': PillarScore(key='momentum', label='Momentum', role='market', weight=20.0, effective_weight=20.0, score=65.0, coverage=1.0, metrics_used=3, metrics_total=3),
        },
        drivers=ScoreDriversPayload(
            metrics=ScoreDriversMetrics(pe=6.0, pb=0.9, roe=16.0, dividend_yield=4.0),
            rating_eligible=True,
            safety_grade='Safe',
        ),
        flags=[],
        computed_at='2026-12-25T00:00:00Z',
    )
    out = _finalize_scored_record(
        sc,
        company=company,
        price=100.0,
        price_bars_count=len(bars),
        has_voting_sibling=True,
        tv={},
        usable_rep={'period_end_date': '2021-12-31', 'fiscal_year': 2021},
        tech_sig=None,
        prev_tech_sig=None,
        qual_sum=None,
        macro_snap={'official_indicators': {'cbsl_opr_pct': {'value': 9.0}}, 'factors': [], 'sector_tilts': {}},
        settings=AppSettings(),
        prices=bars,
        aspi_prices=aspi,
        reports=[_annual(2025, 1000, 400, 200, 150, 150, 20, 1000, 5000)],
    )
    assert out.confidence == 'Low'
    assert out.safety_tier == 'Caution'
    assert out.rating == 'Hold'
    assert 'Severely stale filing (>18m)' in str(out.rating_note or '')
    assert out.target_price is None
    assert out.net_rr_ratio is None
    assert out.drivers.investor_conviction_score is not None and out.drivers.investor_conviction_score <= 45.0


def test_part_a_zero_vol_60d_filters_non_trading_aspi_dates() -> None:
    base = date(2026, 9, 1)
    market_dates = [(base + timedelta(days=i)).isoformat() for i in range(60)]
    holiday_dates = [(base + timedelta(days=60 + i)).isoformat() for i in range(5)]
    stock_bars = _make_bars(market_dates, close=100.0, vol=50000.0)
    aspi_bars = _make_bars(market_dates + holiday_dates, close=10000.0, vol=1.0)
    res = compute_cse_trader_radar(
        prices=stock_bars,
        aspi_prices=aspi_bars,
        valid_market_dates=set(market_dates),
    )
    assert res['zero_vol_ratio_60d'] == 0.0

    # Stale symbol with no recent bars keeps 1.0
    stale_bars = _make_bars([(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(10)], close=10.0, vol=5000.0)
    res_stale = compute_cse_trader_radar(
        prices=stale_bars,
        aspi_prices=aspi_bars,
        valid_market_dates=set(market_dates),
    )
    assert res_stale['zero_vol_ratio_60d'] == 1.0


def test_part_a_stage4_caution_forensic_blocks_rr() -> None:
    out = classify_action_and_playbooks(
        {
            'market_stage': 'Stage 4 (Downtrend)',
            'smart_money_signal': 'Neutral',
            'rs_rating': 13,
            'pct_from_52w_high': -45.0,
            'vcp_tightness': 1.1,
            'target_price': 23.40,
            'net_rr_ratio': 11.89,
            'net_upside_pct': 60.0,
            'max_drawdown_252d': 61.8,
        },
        rating='Hold',
        safety_tier='Caution',
        data_source='db',
        mos_pct=40.0,
        quality=45.0,
        valuation=65.0,
        growth=35.0,
        momentum=20.0,
        liquidity=60.0,
        roe=5.0,
        roic=4.0,
        pe=12.0,
        div_yield_pct=0.0,
        peg_ratio=None,
        tech_signal='Bearish',
        illiquid=False,
        red_flags=['High Accrual / Negative OCF Divergence'],
        beneish_flag=True,
    )
    assert out['target_price'] is None
    assert out['net_rr_ratio'] is None
    assert out['net_upside_pct'] is None
    assert out['rr_invalid_reason'] == 'Blocked: Stage 4 with Caution / Forensic Red Flag'
