from datetime import date, timedelta
from typing import List
from server.models import (
    AppSettings,
    CompanyRecord,
    PillarWeights,
    PriceBar,
    ReportRecord,
    ScoringInput,
)
from server.services.calibration import calibrate_universe_ratings
from server.services.math_utils import to_fixed
from server.services.scoring import COMPOSITE_PILLARS, compute_stock_score

RATED_LABELS = {'Strong Buy', 'Buy', 'Sell', 'Strong Sell'}


def _make_price_bars(
    symbol: str,
    count: int,
    start_close: float = 100.0,
    daily_step: float = 0.4,
    turnover: float = 15_000_000.0,
    volume: float = 100_000.0,
) -> List[PriceBar]:
    start = date(2025, 10, 1)
    bars: List[PriceBar] = []
    for i in range(count):
        d = (start + timedelta(days=i)).isoformat()
        close = round(start_close + i * daily_step, 2)
        bars.append(
            PriceBar(
                symbol=symbol,
                date=d,
                open=close,
                high=round(close * 1.01, 2),
                low=round(close * 0.99, 2),
                close=close,
                volume=volume,
                turnover=turnover,
            )
        )
    return bars


def _make_full_reports(symbol: str) -> List[ReportRecord]:
    reports: List[ReportRecord] = []
    for idx, yr in enumerate((2022, 2023, 2024, 2025)):
        scale = 1.25 ** idx
        reports.append(
            ReportRecord(
                id=f'{symbol}-{yr}',
                symbol=symbol,
                fiscal_year=yr,
                period='Annual',
                level='Group',
                revenue=1_000_000_000.0 * scale,
                gross_profit=450_000_000.0 * scale,
                net_profit=220_000_000.0 * scale,
                total_assets=2_000_000_000.0 * scale,
                total_liabilities=700_000_000.0 * scale,
                total_equity=1_300_000_000.0 * scale,
                current_assets=900_000_000.0 * scale,
                current_liabilities=300_000_000.0 * scale,
                long_term_debt=250_000_000.0 * scale,
                interest_expense=15_000_000.0,
                ebit=300_000_000.0 * scale,
                retained_earnings=600_000_000.0 * scale,
                operating_cash_flow=260_000_000.0 * scale,
                eps=22.0 * scale,
                dividends_per_share=6.0,
                shares_outstanding=10_000_000.0,
                status='valid',
                units_source='extracted',
                needs_unit_confirmation=0,
            )
        )
    return reports


def test_momentum_only_stock_gets_no_rating() -> None:
    prices = _make_price_bars('MOM.N0000', 220)
    aspi = _make_price_bars('ASPI', 220, start_close=10_000.0, daily_step=10.0)
    score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='MOM.N0000', name='Momentum Only PLC', sector='Manufacturing'),
            reports=[],
            prices=prices,
            aspiPrices=aspi,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    assert score.pillars['momentum'].score is not None
    assert score.pillars['liquidity'].score is not None
    assert score.pillars['valuation'].score is None
    assert score.pillars['quality'].score is None
    assert score.pillars['growth'].score is None
    assert score.composite is None
    assert score.rating == 'Insufficient data'
    assert score.rating not in RATED_LABELS
    assert score.drivers.rating_eligible is False
    assert score.drivers.technical_only is True


def test_growth_and_momentum_without_valuation_or_quality_gets_no_rating() -> None:
    prices = _make_price_bars('GRW.N0000', 220)
    aspi = _make_price_bars('ASPI', 220, start_close=10_000.0, daily_step=10.0)
    revenue_only_reports = [
        ReportRecord(
            id=f'GRW-{yr}',
            symbol='GRW.N0000',
            fiscal_year=yr,
            period='Annual',
            level='Group',
            revenue=1_000_000_000.0 * (1.3 ** idx),
            status='valid',
            units_source='extracted',
            needs_unit_confirmation=0,
        )
        for idx, yr in enumerate((2022, 2023, 2024, 2025))
    ]
    score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='GRW.N0000', name='Growth Only PLC', sector='Manufacturing'),
            reports=revenue_only_reports,
            prices=prices,
            aspiPrices=aspi,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    assert score.pillars['growth'].score is not None
    assert score.pillars['momentum'].score is not None
    assert score.pillars['valuation'].score is None
    assert score.pillars['quality'].score is None
    assert score.composite is None
    assert score.rating == 'Insufficient data'
    assert score.rating not in RATED_LABELS
    assert score.drivers.rating_eligible is False


def test_single_scored_pillar_gets_no_rating() -> None:
    single_bar = _make_price_bars('ONE.N0000', 1, start_close=100.0)
    quality_only_report = ReportRecord(
        id='ONE-Q-2025',
        symbol='ONE.N0000',
        fiscal_year=2025,
        period='Annual',
        level='Group',
        revenue=1_000_000_000.0,
        net_profit=200_000_000.0,
        total_assets=1_500_000_000.0,
        total_liabilities=500_000_000.0,
        total_equity=1_000_000_000.0,
        operating_cash_flow=240_000_000.0,
        status='valid',
        units_source='extracted',
        needs_unit_confirmation=0,
    )
    q_score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='ONE.N0000', name='Single Pillar Quality PLC', sector='Manufacturing'),
            reports=[quality_only_report],
            prices=single_bar,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    assert q_score.pillars['quality'].score is not None
    assert q_score.pillars['valuation'].score is None
    assert q_score.pillars['growth'].score is None
    assert q_score.pillars['momentum'].score is None
    assert q_score.composite is None
    assert q_score.rating == 'Insufficient data'
    assert q_score.rating not in RATED_LABELS
    assert q_score.drivers.rating_eligible is False

    valuation_only_report = ReportRecord(
        id='ONE-V-2025',
        symbol='ONE.N0000',
        fiscal_year=2025,
        period='Annual',
        level='Group',
        total_equity=1_000_000_000.0,
        eps=15.0,
        dividends_per_share=5.0,
        shares_outstanding=10_000_000.0,
        status='valid',
        units_source='extracted',
        needs_unit_confirmation=0,
    )
    v_score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='ONE.N0000', name='Single Pillar Valuation PLC', sector='Manufacturing'),
            reports=[valuation_only_report],
            prices=single_bar,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    assert v_score.pillars['valuation'].score is not None
    assert v_score.pillars['quality'].score is None
    assert v_score.pillars['growth'].score is None
    assert v_score.pillars['momentum'].score is None
    assert v_score.composite is None
    assert v_score.rating == 'Insufficient data'
    assert v_score.rating not in RATED_LABELS
    assert v_score.drivers.rating_eligible is False


def test_liquidity_never_raises_composite() -> None:
    prices_liquid = _make_price_bars('LIQ.N0000', 220, turnover=80_000_000.0)
    prices_illiquid = _make_price_bars('LIQ.N0000', 220, turnover=20_000.0)
    aspi = _make_price_bars('ASPI', 220, start_close=10_000.0, daily_step=10.0)
    reports = _make_full_reports('LIQ.N0000')

    custom_settings = AppSettings(
        pillar_weights=PillarWeights(valuation=30, quality=30, growth=15, momentum=15, liquidity=50)
    )
    liquid_score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='LIQ.N0000', name='Liquid PLC', sector='Manufacturing'),
            reports=reports,
            prices=prices_liquid,
            aspiPrices=aspi,
            settings=custom_settings,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    illiquid_score = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='LIQ.N0000', name='Liquid PLC', sector='Manufacturing'),
            reports=reports,
            prices=prices_illiquid,
            aspiPrices=aspi,
            settings=custom_settings,
            nowIso='2026-06-01T00:00:00Z',
        )
    )

    assert liquid_score.pillars['liquidity'].score is not None
    assert liquid_score.pillars['liquidity'].weight == 0.0
    assert liquid_score.pillars['liquidity'].effective_weight == 0.0
    assert liquid_score.drivers.liquidity_penalty == 0.0
    assert liquid_score.composite is not None

    weighted_four_pillar = sum(
        float(liquid_score.pillars[k].score or 0.0) * (liquid_score.pillars[k].effective_weight / 100.0)
        for k in COMPOSITE_PILLARS
    )
    assert liquid_score.composite == to_fixed(weighted_four_pillar, 1)
    assert liquid_score.pillars['liquidity'].score > liquid_score.composite

    assert illiquid_score.drivers.liquidity_penalty > 0.0
    assert illiquid_score.composite is not None
    assert illiquid_score.composite < liquid_score.composite


def test_calibration_enforces_rating_eligibility_and_fundamental_anchor() -> None:
    prices = _make_price_bars('ELG.N0000', 220)
    aspi = _make_price_bars('ASPI', 220, start_close=10_000.0, daily_step=10.0)
    eligible = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='ELG.N0000', name='Eligible PLC', sector='Manufacturing'),
            reports=_make_full_reports('ELG.N0000'),
            prices=prices,
            aspiPrices=aspi,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    mom_only = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='MOM.N0000', name='Momentum Only PLC', sector='Manufacturing'),
            reports=[],
            prices=prices,
            aspiPrices=aspi,
            nowIso='2026-06-01T00:00:00Z',
        )
    )
    tampered_ineligible = mom_only.model_copy(
        update={
            'composite': 98.0,
            'rating': 'Buy',
            'drivers': mom_only.drivers.model_copy(update={'rating_eligible': False}),
        }
    )

    universe = [eligible.model_copy(update={'symbol': f'ELG{i}.N0000'}) for i in range(6)]
    universe.append(tampered_ineligible)

    calibrated, _ = calibrate_universe_ratings(universe, '2026-06-01T00:00:00Z')
    for s in calibrated:
        if s.rating in RATED_LABELS:
            has_fundamental = (
                s.pillars['valuation'].score is not None or s.pillars['quality'].score is not None
            )
            scored_pillars = sum(1 for k in COMPOSITE_PILLARS if s.pillars[k].score is not None)
            assert has_fundamental
            assert scored_pillars >= 2
    assert calibrated[-1].rating == 'Insufficient data'
    assert calibrated[-1].composite is None
