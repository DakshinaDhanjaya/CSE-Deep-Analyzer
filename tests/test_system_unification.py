from __future__ import annotations

from datetime import date, timedelta
from typing import List
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.models import (
    AppSettings,
    CompanyRecord,
    PillarScore,
    PriceBar,
    ReportRecord,
    ScoreDriversMetrics,
    ScoreDriversPayload,
    ScoreRecord,
    ScoringInput,
)
from server.services.recompute import _finalize_scored_record
from server.services.scoring import compute_stock_score


def _make_bars(symbol: str, start_px: float = 100.0, n: int = 260) -> List[PriceBar]:
    d0 = date(2025, 12, 1)
    return [
        PriceBar(
            symbol=symbol,
            date=(d0 + timedelta(days=i)).isoformat(),
            open=start_px + i * 0.1,
            high=(start_px + i * 0.1) * 1.01,
            low=(start_px + i * 0.1) * 0.99,
            close=start_px + i * 0.1,
            volume=50000.0,
        )
        for i in range(n)
    ]


def test_cins_fresh_2025_annual_is_not_false_flagged_stale() -> None:
    bars = _make_bars('CINS.X0000')
    aspi = _make_bars('ASPI', 10000.0)
    company = CompanyRecord(symbol='CINS.X0000', name='Ceylinco Ins', sector='Insurance')
    fresh_reports = [
        ReportRecord(
            symbol='CINS.X0000',
            fiscal_year=2025,
            period='Annual',
            level='Group',
            status='valid',
            period_end_date='2025-12-31',
            revenue=10000.0,
            net_profit=2000.0,
            total_equity=15000.0,
            total_assets=50000.0,
        ),
        ReportRecord(
            symbol='CINS.X0000',
            fiscal_year=2026,
            period='Q3',
            level='Group',
            status='valid',
            period_end_date='2026-09-30',
            revenue=3000.0,
            net_profit=600.0,
            total_equity=16000.0,
            total_assets=52000.0,
        ),
    ]
    sc = ScoreRecord(
        symbol='CINS.X0000',
        composite=72.0,
        rating='Buy',
        confidence='Medium',
        report_period_used='2025 Annual (Group)',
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
    # Intentionally pass a STALE usable_rep (2021-12-31) to prove it cannot overwrite fresh 2025 Annual
    out = _finalize_scored_record(
        sc,
        company=company,
        price=bars[-1].close,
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
        reports=fresh_reports,
    )
    assert out.confidence != 'Low'
    assert 'Severely stale filing (>18m)' not in str(out.rating_note or '')
    assert 'Severely stale filing (>18m)' not in out.flags


def test_quant_context_moves_pillars_and_composite() -> None:
    bars = _make_bars('COMP.N0000', 100.0, 220)
    aspi = _make_bars('ASPI', 10000.0, 220)
    comp = CompanyRecord(symbol='COMP.N0000', name='Compounder PLC', sector='Manufacturing', quantity_issued=100_000_000.0)
    reps = [
        ReportRecord(
            symbol='COMP.N0000',
            fiscal_year=2025,
            period='Annual',
            level='Group',
            status='valid',
            period_end_date='2025-03-31',
            revenue=10_000_000_000.0,
            gross_profit=4_000_000_000.0,
            ebit=2_000_000_000.0,
            net_profit=1_500_000_000.0,
            eps=15.0,
            operating_cash_flow=1_800_000_000.0,
            total_assets=12_000_000_000.0,
            total_equity=8_000_000_000.0,
            total_liabilities=4_000_000_000.0,
            shares_outstanding=100_000_000.0,
            units_source='extracted',
            verified_at='2025-06-01T00:00:00Z',
        ),
        ReportRecord(
            symbol='COMP.N0000',
            fiscal_year=2024,
            period='Annual',
            level='Group',
            status='valid',
            period_end_date='2024-03-31',
            revenue=9_000_000_000.0,
            gross_profit=3_400_000_000.0,
            ebit=1_600_000_000.0,
            net_profit=1_200_000_000.0,
            eps=12.0,
            operating_cash_flow=1_400_000_000.0,
            total_assets=11_000_000_000.0,
            total_equity=7_000_000_000.0,
            total_liabilities=4_000_000_000.0,
            shares_outstanding=100_000_000.0,
            units_source='extracted',
            verified_at='2024-06-01T00:00:00Z',
        ),
    ]
    base_sc = compute_stock_score(ScoringInput(company=comp, reports=reps, prices=bars, aspiPrices=aspi))
    ctx_sc = compute_stock_score(
        ScoringInput(
            company=comp,
            reports=reps,
            prices=bars,
            aspiPrices=aspi,
            quant_context={
                'tbill_rf': 0.08,
                'longitudinal': {
                    'gross_profit_to_assets': 0.35,
                    'ccr_5y_cum': 1.20,
                    'earnings_stability_score': 92.0,
                    'crisis_survival_score': 100.0,
                    'revenue_cagr_5y': 0.22,
                    'eps_cagr_5y': 0.25,
                },
            },
        )
    )
    assert base_sc.composite is not None and ctx_sc.composite is not None
    assert ctx_sc.composite != base_sc.composite
    assert (ctx_sc.pillars['quality'].score or 0) > (base_sc.pillars['quality'].score or 0)
    assert (ctx_sc.pillars['growth'].score or 0) > (base_sc.pillars['growth'].score or 0)


def test_screener_serves_persisted_fv_and_conviction_sorts(monkeypatch, tmp_path) -> None:
    db_file = tmp_path / 'scr_unify.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    from server.db.connection import close_db, get_db
    from server.db.scores import upsert_score
    close_db()
    db = get_db()
    db.executemany(
        "INSERT OR REPLACE INTO companies (symbol, name, sector, quantity_issued) VALUES (?, ?, 'Banks', 1000)",
        [('AAA.N0000', 'Alpha Bank'), ('BBB.N0000', 'Beta Bank')],
    )
    db.executemany(
        "INSERT OR REPLACE INTO prices (symbol, date, close, volume) VALUES (?, '2026-12-25', ?, 50000)",
        [('AAA.N0000', 100.0), ('BBB.N0000', 100.0)],
    )
    db.commit()
    upsert_score(ScoreRecord(
        symbol='AAA.N0000', composite=70.0, rating='Buy', confidence='High', pillars={}, flags=[],
        drivers=ScoreDriversPayload(rating_eligible=True, investor_conviction_score=60.0, trader_setup_score=90.0),
        computed_at='2026-12-25T00:00:00Z', fair_value=222.22, mos_pct=55.0, macro_impact_score=12.5, macro_stance='Tailwind',
        data_source='db', safety_tier='Safe',
    ))
    upsert_score(ScoreRecord(
        symbol='BBB.N0000', composite=65.0, rating='Buy', confidence='High', pillars={}, flags=[],
        drivers=ScoreDriversPayload(rating_eligible=True, investor_conviction_score=95.0, trader_setup_score=40.0),
        computed_at='2026-12-25T00:00:00Z', fair_value=333.33, mos_pct=70.0, macro_impact_score=20.0, macro_stance='Tailwind',
        data_source='db', safety_tier='Safe',
    ))

    from server.app import create_app
    client = TestClient(create_app())
    r_inv = client.get('/api/screener?sortBy=investor_conviction&sortDir=desc')
    assert r_inv.status_code == 200
    items_inv = r_inv.json()['items']
    assert [i['symbol'] for i in items_inv] == ['BBB.N0000', 'AAA.N0000']
    assert items_inv[0]['fair_value'] == 333.33
    assert items_inv[0]['macro_impact_score'] == 20.0

    r_trd = client.get('/api/screener?sortBy=trader_setup&sortDir=desc')
    assert r_trd.status_code == 200
    assert [i['symbol'] for i in r_trd.json()['items']] == ['AAA.N0000', 'BBB.N0000']
    close_db()


def test_portfolio_optimizer_excludes_new_trap_shields(monkeypatch, tmp_path) -> None:
    db_file = tmp_path / 'opt_unify.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    from server.db.connection import close_db, get_db
    from server.db.scores import upsert_score
    close_db()
    db = get_db()
    db.executemany(
        "INSERT OR REPLACE INTO companies (symbol, name, sector, quantity_issued) VALUES (?, ?, 'Manufacturing', 1000000)",
        [
            ('GOOD.N0000', 'Good PLC'),
            ('BEN.N0000', 'Beneish PLC'),
            ('TRAP.N0000', 'ValueTrap PLC'),
            ('ILLQ.N0000', 'Illiquid PLC'),
            ('STAL.N0000', 'Stale PLC'),
        ],
    )
    db.executemany(
        "INSERT OR REPLACE INTO prices (symbol, date, close, volume) VALUES (?, '2026-12-25', 100.0, 50000)",
        [(s,) for s in ('GOOD.N0000', 'BEN.N0000', 'TRAP.N0000', 'ILLQ.N0000', 'STAL.N0000')],
    )
    db.commit()
    for sym, drv, flg, note in [
        ('GOOD.N0000', ScoreDriversPayload(rating_eligible=True, investor_conviction_score=88.0, zero_vol_ratio_60d=0.05), [], None),
        ('BEN.N0000', ScoreDriversPayload(rating_eligible=True, investor_conviction_score=80.0, beneish_flag=True), [], None),
        ('TRAP.N0000', ScoreDriversPayload(rating_eligible=True, investor_conviction_score=80.0, value_trap_flag=True), [], None),
        ('ILLQ.N0000', ScoreDriversPayload(rating_eligible=True, investor_conviction_score=80.0, zero_vol_ratio_60d=0.60), [], None),
        ('STAL.N0000', ScoreDriversPayload(rating_eligible=True, investor_conviction_score=40.0), ['Severely stale filing (>18m)'], 'Severely stale filing (>18m)'),
    ]:
        upsert_score(ScoreRecord(
            symbol=sym, composite=75.0, rating='Buy', confidence='High', pillars={}, flags=flg,
            drivers=drv, computed_at='2026-12-25T00:00:00Z', fair_value=140.0, mos_pct=28.0,
            data_source='db', safety_tier='Safe', rating_note=note,
        ))

    from server.services.portfolio_optimizer import _build_candidate_universe
    univ = _build_candidate_universe(horizon_years=3.0, risk_free_rate_pct=9.0)
    assert univ['GOOD.N0000'].is_trap is False
    assert univ['BEN.N0000'].is_trap is True
    assert univ['TRAP.N0000'].is_trap is True
    assert univ['ILLQ.N0000'].is_trap is True
    assert univ['STAL.N0000'].is_trap is True
    close_db()


def test_blended_bank_fv_flows_into_target_and_clears_obsolete_mos_note() -> None:
    bars = _make_bars('BANK.N0000', 100.0, 220)
    aspi = _make_bars('ASPI', 10000.0, 220)
    company = CompanyRecord(symbol='BANK.N0000', name='Test Bank PLC', sector='Banks')
    reps = [
        ReportRecord(
            symbol='BANK.N0000',
            fiscal_year=2026,
            period='Annual',
            level='Group',
            status='valid',
            period_end_date='2026-03-31',
            revenue=10000.0,
            net_profit=2500.0,
            total_equity=12000.0,
            total_assets=100000.0,
        ),
    ]
    sc = ScoreRecord(
        symbol='BANK.N0000',
        composite=76.0,
        rating='Hold',
        rating_note='Capped at Hold: Insufficient Margin of Safety',
        confidence='High',
        report_period_used='2026 Annual (Group)',
        fair_value=140.0,
        mos_pct=13.0,
        pillars={
            'valuation': PillarScore(key='valuation', label='Valuation', role='fundamental', weight=30.0, effective_weight=30.0, score=76.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'quality': PillarScore(key='quality', label='Quality', role='fundamental', weight=30.0, effective_weight=30.0, score=80.0, coverage=1.0, metrics_used=4, metrics_total=4),
            'growth': PillarScore(key='growth', label='Growth', role='fundamental', weight=20.0, effective_weight=20.0, score=72.0, coverage=1.0, metrics_used=3, metrics_total=3),
            'momentum': PillarScore(key='momentum', label='Momentum', role='market', weight=20.0, effective_weight=20.0, score=68.0, coverage=1.0, metrics_used=3, metrics_total=3),
        },
        drivers=ScoreDriversPayload(
            metrics=ScoreDriversMetrics(pe=5.5, pb=0.75, roe=22.0, dividend_yield=5.0),
            rating_eligible=True,
            safety_grade='Safe',
        ),
        flags=[],
        computed_at='2026-12-25T00:00:00Z',
    )
    out = _finalize_scored_record(
        sc,
        company=company,
        price=bars[-1].close,
        price_bars_count=len(bars),
        has_voting_sibling=False,
        tv={},
        usable_rep={'period_end_date': '2026-03-31', 'fiscal_year': 2026},
        tech_sig=None,
        prev_tech_sig=None,
        qual_sum=None,
        macro_snap={'official_indicators': {'cbsl_opr_pct': {'value': 9.0}}, 'factors': [], 'sector_tilts': {}},
        settings=AppSettings(),
        prices=bars,
        aspi_prices=aspi,
        reports=reps,
    )
    # Target price must match final blended fair_value (NOT stale pre-blend value)
    if out.target_price is not None and out.fair_value is not None:
        assert abs(out.target_price - out.fair_value) < 0.05
    if out.rating in ('Buy', 'Strong Buy'):
        assert 'insufficient margin of safety' not in str(out.rating_note or '').lower()
