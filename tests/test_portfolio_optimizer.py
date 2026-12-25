import asyncio
import sqlite3
from pathlib import Path
import pytest
from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.db.prices import upsert_prices_bulk
from server.db.scores import upsert_score
from server.routes.macro_regime import (
    MacroOverrideRequest,
    get_macro_regime_endpoint,
    override_macro_regime_endpoint,
    refresh_macro_regime_endpoint,
)
from server.services.portfolio_optimizer import (
    _CandidateStock,
    _build_execution_plan,
    _compute_stock_macro_overlay,
)
from server.models import (
    CompanyRecord,
    PillarScore,
    PriceBar,
    ScoreDriversMetrics,
    ScoreDriversPayload,
    ScoreRecord,
)
from server.routes.portfolio_optimizer import (
    PortfolioAiReviewRequest,
    PortfolioAnalyzeRequest,
    ai_review_portfolio_endpoint,
    analyze_portfolio_endpoint,
)
from server.services.portfolio_optimizer import optimize_portfolio


@pytest.fixture
def optimizer_db() -> sqlite3.Connection:
    conn = create_database(':memory:')
    set_db_for_tests(conn)

    sectors = [
        ('HNB.N0000', 'Hatton National Bank', 'Banks', 400.0, 72.0, 'Buy', 'Safe'),
        ('COMB.N0000', 'Commercial Bank', 'Banks', 210.0, 69.0, 'Buy', 'Safe'),
        ('DIAL.N0000', 'Dialog Axiata', 'Telecommunication Services', 46.0, 68.0, 'Buy', 'Safe'),
        ('JKH.N0000', 'John Keells', 'Capital Goods', 22.0, 65.0, 'Buy', 'Moderate'),
        ('LLUB.N0000', 'Chevron Lubricants', 'Materials', 140.0, 74.0, 'Strong Buy', 'Safe'),
        ('DIST.N0000', 'Distilleries', 'Food Beverage & Tobacco', 38.0, 71.0, 'Buy', 'Safe'),
        ('NTB.R0000', 'NTB Rights', 'Banks', 10.0, 80.0, 'Strong Buy', 'Safe'),
        ('TRAP.N0000', 'Trap Co', 'Materials', 15.0, 45.0, 'Hold', 'High Risk'),
    ]

    price_bars = []
    for idx, (sym, name, sec, base_px, comp_score, rating, safety) in enumerate(sectors):
        upsert_company(CompanyRecord(symbol=sym, name=name, sector=sec, quantity_issued=100_000_000.0))
        flags = ['Negative Equity'] if sym == 'TRAP.N0000' else []
        upsert_score(
            ScoreRecord(
                symbol=sym,
                composite=comp_score,
                rating=rating,
                confidence='High',
                pillars={
                    'valuation': PillarScore(key='valuation', label='Valuation', score=comp_score, weight=0.3, effective_weight=0.3),
                    'quality': PillarScore(key='quality', label='Quality', score=comp_score, weight=0.3, effective_weight=0.3),
                    'growth': PillarScore(key='growth', label='Growth', score=comp_score, weight=0.2, effective_weight=0.2),
                    'momentum': PillarScore(key='momentum', label='Momentum', score=60.0, weight=0.2, effective_weight=0.2),
                },
                drivers=ScoreDriversPayload(
                    rating_eligible=True,
                    safety_grade=safety,
                    liquidity_penalty=1.0,
                    metrics=ScoreDriversMetrics(pe=6.0 + idx, pb=0.9, roe=18.0, dividend_yield=4.5),
                ),
                flags=flags,
                computed_at='2026-12-15T00:00:00Z',
            )
        )
        if sym != 'DIAL.N0000':
            for d in range(1, 65):
                month = 10 if d <= 30 else 11
                day = d if d <= 30 else d - 30
                drift = 1.0 + 0.002 * d + (0.001 if idx % 2 == 0 else -0.0005) * (d % 5)
                price_bars.append(
                    PriceBar(
                        symbol=sym,
                        date=f'2026-{month:02d}-{day:02d}',
                        close=round(base_px * drift, 2),
                        volume=50000,
                        turnover=base_px * 50000,
                    )
                )
        else:
            for d in range(1, 6):
                price_bars.append(
                    PriceBar(symbol=sym, date=f'2026-11-{d:02d}', close=46.0, volume=10000, turnover=460000)
                )

    upsert_prices_bulk(price_bars)
    try:
        yield conn
    finally:
        set_db_for_tests(None)
        conn.close()


def test_portfolio_optimizer_sector_and_stock_caps(optimizer_db: sqlite3.Connection) -> None:
    res = optimize_portfolio(
        risk_profile='balanced',
        mode='new_portfolio',
        investment_capital_lkr=1_000_000.0,
        max_sector_weight=0.30,
        max_stock_weight=0.22,
        target_holdings_count=6,
    )
    allocs = res['allocations']
    syms = {a['symbol'] for a in allocs}
    assert 'NTB.R0000' not in syms
    assert 'TRAP.N0000' not in syms
    assert abs(sum(a['target_weight_pct'] for a in allocs) - 100.0) < 0.5
    for a in allocs:
        assert a['target_weight_pct'] <= 22.5
    for sec, w_pct in res['proposed_metrics']['sector_weights'].items():
        assert w_pct <= 30.5, f'Sector {sec} exceeded cap: {w_pct}%'


def test_portfolio_optimizer_fresh_capital_reduces_hhi(optimizer_db: sqlite3.Connection) -> None:
    res = optimize_portfolio(
        risk_profile='balanced',
        mode='fresh_capital',
        new_capital_lkr=1_000_000.0,
        current_holdings=[
            {'symbol': 'HNB.N0000', 'value_lkr': 900_000.0},
            {'symbol': 'COMB.N0000', 'value_lkr': 100_000.0},
        ],
    )
    assert res['current_metrics'] is not None
    assert res['current_metrics']['hhi_sector'] == pytest.approx(1.0)
    assert res['proposed_metrics']['hhi_sector'] < res['current_metrics']['hhi_sector']
    assert res['proposed_metrics']['effective_sectors'] > 1.5
    assert 0.0 <= res['proposed_metrics']['safety_score'] <= 100.0
    assert all(a['action'] in ('BUY', 'HOLD') for a in res['allocations'])


def test_portfolio_optimizer_multi_horizon_monte_carlo_and_sip(optimizer_db: sqlite3.Connection) -> None:
    for yrs, sip in [(1.0, 0.0), (2.0, 10_000.0), (3.0, 25_000.0), (5.0, 50_000.0)]:
        res = asyncio.run(
            analyze_portfolio_endpoint(
                PortfolioAnalyzeRequest(
                    risk_profile='growth',
                    mode='new_portfolio',
                    investment_capital_lkr=500_000.0,
                    monthly_sip_lkr=sip,
                    horizon_years=yrs,
                )
            )
        )
        tv = res['forecast']['terminal_values']
        assert tv['p10'] <= tv['p25'] <= tv['p50'] <= tv['p75'] <= tv['p90']
        assert res['forecast']['horizon_years'] == pytest.approx(yrs, abs=0.05)
        assert len(res['forecast']['trajectory']) >= 2


def test_portfolio_optimizer_ai_review_graceful_fallback(
    optimizer_db: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr('server.routes.portfolio_optimizer.select_ordered_keys', lambda is_image_only=False: [])
    res = asyncio.run(
        ai_review_portfolio_endpoint(
            PortfolioAiReviewRequest(analysis={'mode': 'new_portfolio', 'risk_profile': 'balanced'})
        )
    )
    assert res['available'] is False
    assert res['review'] is None
    assert 'No active AI API key' in res['message']


def test_execution_plan_fee_constraint_and_sector_parity(optimizer_db: sqlite3.Connection) -> None:
    res_with_fees = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=250_000.0,
                include_cse_fees=True,
                fee_rate_pct=1.12,
            )
        )
    )
    plan = res_with_fees['execution_plan']
    assert plan['include_cse_fees'] is True
    assert plan['fee_rate_pct'] == pytest.approx(1.12, abs=1e-4)
    assert plan['total_cash_required_lkr'] <= plan['planned_budget_lkr'] + 1e-6
    assert plan['unallocated_cash_lkr'] == pytest.approx(
        round(plan['planned_budget_lkr'] - plan['total_cash_required_lkr'], 2), abs=0.01
    )
    assert plan['estimated_fees_lkr'] > 0.0
    assert plan['total_sectors'] == len(plan['sectors'])

    sum_sec_cost = round(sum(s['sector_share_cost_lkr'] for s in plan['sectors']), 2)
    sum_sec_fees = round(sum(s['sector_fees_lkr'] for s in plan['sectors']), 2)
    sum_sec_cash = round(sum(s['sector_total_cash_lkr'] for s in plan['sectors']), 2)
    sum_sec_shares = sum(s['total_shares'] for s in plan['sectors'])
    sum_sec_stocks = sum(s['stock_count'] for s in plan['sectors'])
    assert sum_sec_cost == pytest.approx(plan['gross_share_cost_lkr'], abs=0.01)
    assert sum_sec_fees == pytest.approx(plan['estimated_fees_lkr'], abs=0.01)
    assert sum_sec_cash == pytest.approx(plan['total_cash_required_lkr'], abs=0.01)
    assert sum_sec_shares == plan['total_shares_to_buy']
    assert sum_sec_stocks == plan['total_buy_stocks']

    plan_shares = {}
    for sec in plan['sectors']:
        assert sec['sector_share_cost_lkr'] == pytest.approx(sum(st['share_cost_lkr'] for st in sec['stocks']), abs=0.01)
        assert sec['sector_fees_lkr'] == pytest.approx(sum(st['est_fees_lkr'] for st in sec['stocks']), abs=0.01)
        assert sec['sector_total_cash_lkr'] == pytest.approx(sum(st['total_cash_lkr'] for st in sec['stocks']), abs=0.01)
        assert sec['total_shares'] == sum(st['exact_shares'] for st in sec['stocks'])
        assert sec['stock_count'] == len(sec['stocks'])
        for st in sec['stocks']:
            assert isinstance(st['exact_shares'], int)
            assert st['exact_shares'] >= 0
            plan_shares[st['symbol']] = st['exact_shares']

    for alloc in res_with_fees['allocations']:
        if alloc['action'] == 'BUY':
            assert alloc['approx_shares'] == plan_shares[alloc['symbol']]

    res_no_fees = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=250_000.0,
                include_cse_fees=False,
                fee_rate_pct=1.12,
            )
        )
    )
    plan_no_fees = res_no_fees['execution_plan']
    assert plan_no_fees['include_cse_fees'] is False
    assert plan_no_fees['estimated_fees_lkr'] == 0.0
    assert plan_no_fees['total_cash_required_lkr'] == pytest.approx(plan_no_fees['gross_share_cost_lkr'], abs=0.01)
    assert plan_no_fees['total_cash_required_lkr'] <= 250_000.0 + 1e-6


def test_execution_plan_handles_zero_share_expensive_stock_and_leftover_sweep() -> None:
    allocations = [
        {
            'symbol': 'EXP.N0000',
            'name': 'Expensive Co',
            'sector': 'Banks',
            'price': 80_000.0,
            'action': 'BUY',
            'current_lkr': 0.0,
            'action_lkr': 25_000.0,
            'target_weight_pct': 25.0,
            'investability_score': 80.0,
        },
        {
            'symbol': 'AFF1.N0000',
            'name': 'Affordable Bank',
            'sector': 'Banks',
            'price': 100.0,
            'action': 'BUY',
            'current_lkr': 0.0,
            'action_lkr': 40_000.0,
            'target_weight_pct': 40.0,
            'investability_score': 78.0,
        },
        {
            'symbol': 'AFF2.N0000',
            'name': 'Affordable Food',
            'sector': 'Food, Beverage & Tobacco',
            'price': 250.0,
            'action': 'BUY',
            'current_lkr': 0.0,
            'action_lkr': 35_000.0,
            'target_weight_pct': 35.0,
            'investability_score': 75.0,
        },
    ]
    plan = _build_execution_plan(
        allocations,
        mode='new_portfolio',
        investment_capital_lkr=100_000.0,
        new_capital_lkr=None,
        deploy_capital=100_000.0,
        eff_max_stock=0.60,
        eff_max_sector=0.65,
        include_cse_fees=True,
        fee_rate_pct=1.12,
    )
    assert plan['total_cash_required_lkr'] <= 100_000.0 + 1e-6
    assert plan['unallocated_cash_lkr'] < 500.0
    by_sym = {st['symbol']: st for sec in plan['sectors'] for st in sec['stocks']}
    assert by_sym['EXP.N0000']['exact_shares'] == 0
    assert by_sym['EXP.N0000']['skipped_too_expensive'] is True
    assert by_sym['AFF1.N0000']['exact_shares'] > 400
    assert by_sym['AFF2.N0000']['exact_shares'] > 100


def test_execution_plan_50000_budget_zero_dead_rows(optimizer_db: sqlite3.Connection) -> None:
    upsert_company(
        CompanyRecord(
            symbol='EXPENSIVE.N0000',
            name='Expensive Bank PLC',
            sector='Banks',
            quantity_issued=3_333_333.0,
        )
    )
    upsert_score(
        ScoreRecord(
            symbol='EXPENSIVE.N0000',
            composite=95.0,
            rating='Strong Buy',
            confidence='High',
            pillars={
                'valuation': PillarScore(key='valuation', label='Valuation', score=95.0, weight=0.3, effective_weight=0.3),
                'quality': PillarScore(key='quality', label='Quality', score=92.0, weight=0.3, effective_weight=0.3),
                'growth': PillarScore(key='growth', label='Growth', score=88.0, weight=0.2, effective_weight=0.2),
                'momentum': PillarScore(key='momentum', label='Momentum', score=80.0, weight=0.2, effective_weight=0.2),
            },
            drivers=ScoreDriversPayload(
                rating_eligible=True,
                safety_grade='Safe',
                liquidity_penalty=0.0,
                metrics=ScoreDriversMetrics(pe=6.0, pb=0.8, roe=18.0, dividend_yield=6.0),
            ),
            flags=[],
            computed_at='2026-12-15T00:00:00Z',
        )
    )
    upsert_prices_bulk(
        [
            PriceBar(symbol='EXPENSIVE.N0000', date='2026-10-01', close=15_000.0, volume=1000, turnover=15_000_000.0),
            PriceBar(symbol='EXPENSIVE.N0000', date='2026-10-02', close=15_050.0, volume=1000, turnover=15_050_000.0),
            PriceBar(symbol='EXPENSIVE.N0000', date='2026-10-03', close=15_000.0, volume=1000, turnover=15_000_000.0),
        ]
    )

    res = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=50_000.0,
                include_cse_fees=True,
                fee_rate_pct=1.12,
            )
        )
    )
    plan = res['execution_plan']
    assert plan['planned_budget_lkr'] == pytest.approx(50_000.0, abs=0.01)
    assert plan['total_cash_required_lkr'] <= 50_000.0 + 1e-6
    assert abs((plan['total_cash_required_lkr'] + plan['unallocated_cash_lkr']) - 50_000.0) < 0.05
    assert plan['total_buy_stocks'] >= 3

    all_stocks = [st for sec in plan['sectors'] for st in sec['stocks']]
    assert all(st['exact_shares'] >= 1 for st in all_stocks)
    assert all(st['skipped_too_expensive'] is False for st in all_stocks)
    assert 'EXPENSIVE.N0000' not in {st['symbol'] for st in all_stocks}
    for st in all_stocks:
        assert st['last_price'] == st['price']
        assert st['gross_cost_lkr'] == st['share_cost_lkr']
        assert st['est_fee_lkr'] == st['est_fees_lkr']

    assert round(sum(s['sector_share_cost_lkr'] for s in plan['sectors']), 2) == pytest.approx(
        plan['gross_share_cost_lkr'], abs=0.01
    )
    assert round(sum(s['sector_fees_lkr'] for s in plan['sectors']), 2) == pytest.approx(
        plan['estimated_fees_lkr'], abs=0.01
    )
    assert round(sum(s['sector_total_cash_lkr'] for s in plan['sectors']), 2) == pytest.approx(
        plan['total_cash_required_lkr'], abs=0.01
    )
    assert sum(s['sector_total_shares'] for s in plan['sectors']) == plan['total_shares_to_buy']


def test_sector_normalization_merges_mixed_case_and_enforces_cap(optimizer_db: sqlite3.Connection) -> None:
    for sym, name, raw_sec, px in [
        ('FOODCAPS.N0000', 'Food Caps PLC', 'FOOD BEVERAGE & TOBACCO', 55.0),
        ('FOODCOMMA.N0000', 'Food Comma PLC', 'Food, Beverage & Tobacco', 65.0),
    ]:
        upsert_company(CompanyRecord(symbol=sym, name=name, sector=raw_sec, quantity_issued=50_000_000.0))
        upsert_score(
            ScoreRecord(
                symbol=sym,
                composite=78.0,
                rating='Strong Buy',
                confidence='High',
                pillars={
                    'valuation': PillarScore(key='valuation', label='Valuation', score=78.0, weight=0.3, effective_weight=0.3),
                    'quality': PillarScore(key='quality', label='Quality', score=76.0, weight=0.3, effective_weight=0.3),
                    'growth': PillarScore(key='growth', label='Growth', score=74.0, weight=0.2, effective_weight=0.2),
                    'momentum': PillarScore(key='momentum', label='Momentum', score=68.0, weight=0.2, effective_weight=0.2),
                },
                drivers=ScoreDriversPayload(
                    rating_eligible=True,
                    safety_grade='Safe',
                    liquidity_penalty=0.5,
                    metrics=ScoreDriversMetrics(pe=7.5, pb=1.1, roe=19.0, dividend_yield=5.0),
                ),
                flags=[],
                computed_at='2026-12-15T00:00:00Z',
            )
        )
        upsert_prices_bulk(
            [
                PriceBar(symbol=sym, date='2026-10-01', close=px, volume=10_000, turnover=px * 10_000),
                PriceBar(symbol=sym, date='2026-10-02', close=px * 1.01, volume=10_000, turnover=px * 10_000),
                PriceBar(symbol=sym, date='2026-10-03', close=px * 0.99, volume=10_000, turnover=px * 10_000),
            ]
        )

    res = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=150_000.0,
                max_sector_weight=0.30,
                target_holdings_count=5,
            )
        )
    )
    sector_weights = res['proposed_metrics']['sector_weights']
    food_keys = [k for k in sector_weights.keys() if 'food' in k.lower()]
    assert len(food_keys) <= 1
    for w in sector_weights.values():
        assert w <= 30.05

    plan_sectors = [s['sector'] for s in res['execution_plan']['sectors']]
    assert len([s for s in plan_sectors if 'food' in s.lower()]) <= 1
    assert len(plan_sectors) == len({s.lower() for s in plan_sectors})


def test_macro_sensitivity_leverage_and_fx_asymmetry() -> None:
    def _make_cand(sym: str, sec: str, de: float, is_nc: bool) -> _CandidateStock:
        return _CandidateStock(
            symbol=sym,
            stem=sym.split('.')[0],
            name=sym,
            sector=sec,
            price=100.0,
            rating='Buy',
            confidence='High',
            composite=72.0,
            safety_grade='Safe',
            stock_safety_score=80.0,
            investability_score=75.0,
            mos_pct=15.0,
            div_yield_pct=4.0,
            pe=8.0,
            roe_pct=16.0,
            tech_score=20.0,
            liquidity_penalty=1.0,
            illiquid=False,
            is_trap=False,
            expected_annual_return=0.14,
            div_component=0.04,
            growth_component=0.07,
            reversion_component=0.03,
            flags=[],
            red_flags=[],
            debt_to_equity=de,
            interest_coverage=1.8 if de > 1.0 else 12.0,
            is_net_cash=is_nc,
        )

    rate_shock_snap = {
        'factors': [
            {'key': 'interest_rates_cbsl', 'short_label': 'CBSL Rates', 'score': -0.8, 'confidence': 1.0},
            {'key': 'fx_lkr_stability', 'short_label': 'FX / LKR', 'score': 0.0, 'confidence': 1.0},
            {'key': 'inflation_purchasing_power', 'short_label': 'Inflation', 'score': 0.0, 'confidence': 1.0},
            {'key': 'fiscal_imf_tax_policy', 'short_label': 'IMF & Tax', 'score': 0.0, 'confidence': 1.0},
            {'key': 'political_stability', 'short_label': 'Political', 'score': -0.6, 'confidence': 1.0},
            {'key': 'external_tourism_commodities', 'short_label': 'Tourism & Trade', 'score': 0.0, 'confidence': 1.0},
        ],
        'sector_tilts': {},
    }
    high_debt = _make_cand('DEBT.N0000', 'Capital Goods', de=1.8, is_nc=False)
    net_cash = _make_cand('CASH.N0000', 'Capital Goods', de=0.05, is_nc=True)
    sc_debt, _, ret_debt, _ = _compute_stock_macro_overlay(high_debt, rate_shock_snap)
    sc_cash, _, ret_cash, _ = _compute_stock_macro_overlay(net_cash, rate_shock_snap)
    assert sc_debt < sc_cash
    assert ret_debt < ret_cash

    fx_shock_snap = {
        'factors': [
            {'key': 'interest_rates_cbsl', 'short_label': 'CBSL Rates', 'score': 0.0, 'confidence': 1.0},
            {'key': 'fx_lkr_stability', 'short_label': 'FX / LKR', 'score': -0.8, 'confidence': 1.0},
            {'key': 'inflation_purchasing_power', 'short_label': 'Inflation', 'score': 0.0, 'confidence': 1.0},
            {'key': 'fiscal_imf_tax_policy', 'short_label': 'IMF & Tax', 'score': 0.0, 'confidence': 1.0},
            {'key': 'political_stability', 'short_label': 'Political', 'score': 0.0, 'confidence': 1.0},
            {'key': 'external_tourism_commodities', 'short_label': 'Tourism & Trade', 'score': 0.4, 'confidence': 1.0},
        ],
        'sector_tilts': {},
    }
    hotel = _make_cand('HOTEL.N0000', 'Consumer Services', de=0.3, is_nc=False)
    retail = _make_cand('RETAIL.N0000', 'Retailing', de=0.3, is_nc=False)
    sc_hotel, _, ret_hotel, _ = _compute_stock_macro_overlay(hotel, fx_shock_snap)
    sc_retail, _, ret_retail, _ = _compute_stock_macro_overlay(retail, fx_shock_snap)
    assert sc_hotel > sc_retail
    assert ret_hotel > ret_retail


def test_macro_overlay_monte_carlo_and_api_fallback(
    optimizer_db: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline = asyncio.run(get_macro_regime_endpoint())
    assert len(baseline['factors']) == 6

    monkeypatch.setattr('server.services.macro_regime.select_ordered_keys', lambda is_image_only=False: [])
    monkeypatch.setattr('server.services.macro_regime.fetch_all_official_indicators', lambda force_live=True: ({}, []))
    refresh_res = asyncio.run(refresh_macro_regime_endpoint())
    assert refresh_res['ai_available'] is False
    assert refresh_res['snapshot']['regime_label']

    overridden = asyncio.run(
        override_macro_regime_endpoint(
            MacroOverrideRequest(
                factors={'interest_rates_cbsl': -0.7, 'political_stability': -0.8},
                summary='Stress scenario',
            )
        )
    )
    assert overridden['source'] == 'manual_override'
    assert overridden['volatility_multiplier'] > 1.0

    calm = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=250_000.0,
                enable_macro_overlay=True,
                macro_override_factors={
                    'interest_rates_cbsl': 0.7,
                    'fx_lkr_stability': 0.6,
                    'inflation_purchasing_power': 0.6,
                    'fiscal_imf_tax_policy': 0.6,
                    'political_stability': 0.7,
                    'external_tourism_commodities': 0.7,
                },
            )
        )
    )
    stressed = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=250_000.0,
                enable_macro_overlay=True,
                macro_override_factors={
                    'interest_rates_cbsl': -0.8,
                    'fx_lkr_stability': -0.7,
                    'inflation_purchasing_power': -0.6,
                    'fiscal_imf_tax_policy': -0.6,
                    'political_stability': -0.9,
                    'external_tourism_commodities': -0.5,
                },
            )
        )
    )
    assert stressed['macro_context']['volatility_multiplier'] > calm['macro_context']['volatility_multiplier']
    assert stressed['proposed_metrics']['annualized_volatility_pct'] > calm['proposed_metrics']['annualized_volatility_pct']
    assert stressed['proposed_metrics']['expected_cagr_pct'] < calm['proposed_metrics']['expected_cagr_pct']
    assert all('macro_impact_score' in a and 'macro_stance' in a for a in stressed['allocations'])


def test_per_stock_monte_carlo_wht_fees_real_and_xirr(optimizer_db: sqlite3.Connection) -> None:
    base_no_sip = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=100_000.0,
                monthly_sip_lkr=0.0,
                horizon_years=3.0,
                include_cse_fees=True,
                dividend_wht_pct=15.0,
                reinvest_dividends=True,
                expected_inflation_pct=5.5,
            )
        )
    )
    with_sip_wht15_fees = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=100_000.0,
                monthly_sip_lkr=25_000.0,
                horizon_years=3.0,
                include_cse_fees=True,
                dividend_wht_pct=15.0,
                reinvest_dividends=True,
                expected_inflation_pct=5.5,
            )
        )
    )
    with_sip_wht0_fees = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=100_000.0,
                monthly_sip_lkr=25_000.0,
                horizon_years=3.0,
                include_cse_fees=True,
                dividend_wht_pct=0.0,
                reinvest_dividends=True,
                expected_inflation_pct=5.5,
            )
        )
    )
    with_sip_wht15_nofees = asyncio.run(
        analyze_portfolio_endpoint(
            PortfolioAnalyzeRequest(
                risk_profile='balanced',
                mode='new_portfolio',
                investment_capital_lkr=100_000.0,
                monthly_sip_lkr=25_000.0,
                horizon_years=3.0,
                include_cse_fees=False,
                dividend_wht_pct=15.0,
                reinvest_dividends=True,
                expected_inflation_pct=5.5,
            )
        )
    )

    f = with_sip_wht15_fees['forecast']
    f0 = base_no_sip['forecast']
    assert len(f['stock_forecasts']) >= 3
    for sf in f['stock_forecasts']:
        assert sf['p10_price'] <= sf['p50_price'] <= sf['p90_price']
        assert sf['expected_final_shares_p50'] >= 1
    total_sh_sip = sum(sf['expected_final_shares_p50'] for sf in f['stock_forecasts'])
    total_sh_nosip = sum(sf['expected_final_shares_p50'] for sf in f0['stock_forecasts'])
    assert total_sh_sip > total_sh_nosip

    assert f['terminal_values']['p50'] < with_sip_wht0_fees['forecast']['terminal_values']['p50']
    assert f['terminal_values']['p50'] < with_sip_wht15_nofees['forecast']['terminal_values']['p50']
    assert f['real_terminal_values']['p50'] < f['terminal_values']['p50']
    assert f['net_exit_p50_lkr'] < f['terminal_values']['p50']
    assert -50.0 < f['xirr_p50_pct'] < 100.0
    assert f['xirr_p10_pct'] <= f['xirr_p50_pct'] <= f['xirr_p90_pct']


def test_optimizer_reuses_persisted_scores_fv_and_v2_macro(optimizer_db: sqlite3.Connection) -> None:
    from server.services.portfolio_optimizer import _apply_macro_overlay_to_universe, _build_candidate_universe
    from server.services.macro_regime import get_current_macro_regime

    upsert_company(CompanyRecord(symbol='SYNCX.N0000', name='Sync Parity Bank', sector='Banks', quantity_issued=100_000_000.0))
    upsert_prices_bulk([
        PriceBar(symbol='SYNCX.N0000', date=f'2026-11-{1 + (i % 28):02d}', close=100.0, volume=50000, turnover=5_000_000.0)
        for i in range(30)
    ])
    upsert_score(ScoreRecord(
        symbol='SYNCX.N0000',
        composite=74.0,
        base_composite=74.7,
        rating='Strong Buy',
        base_rating='Strong Buy',
        confidence='High',
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', score=82.0, weight=30, effective_weight=30),
            'quality': PillarScore(key='quality', label='Quality', score=80.0, weight=30, effective_weight=30),
            'growth': PillarScore(key='growth', label='Growth', score=70.0, weight=20, effective_weight=20),
            'momentum': PillarScore(key='momentum', label='Momentum', score=55.0, weight=20, effective_weight=20),
        },
        drivers=ScoreDriversPayload(rating_eligible=True, safety_grade='Safe', metrics=ScoreDriversMetrics(pe=5.0, pb=0.8, roe=18.0)),
        flags=[],
        computed_at='2026-12-25T00:00:00Z',
        fair_value=160.0,
        mos_pct=37.5,
        macro_regime_version='top10_v2_calibrated',
        macro_impact_score=-11.6,
        macro_stance='Neutral',
        macro_drivers='CBSL Rates (-0.3)',
        macro_return_shift_pct=-0.8,
        macro_price_bear=95.0,
        macro_price_base=118.0,
        macro_price_bull=145.0,
        macro_downside_risk_pct=18.2,
        macro_risk_level='Moderate',
        macro_risk_reward_ratio=3.15,
    ))
    snap = get_current_macro_regime()
    univ = _build_candidate_universe(3.0)
    _apply_macro_overlay_to_universe(univ, snap, has_override=False)
    c = univ['SYNCX.N0000']
    assert c.fair_value == 160.0
    assert c.mos_pct == 37.5
    assert c.macro_impact_score == -11.6
    assert c.macro_stance == 'Neutral'
    assert c.macro_price_bear == 95.0
    assert c.macro_price_base == 118.0
    assert c.macro_price_bull == 145.0
    assert c.macro_risk_level == 'Moderate'
    assert c.macro_risk_reward_ratio == 3.15
