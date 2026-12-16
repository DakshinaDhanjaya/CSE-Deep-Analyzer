from datetime import date, timedelta
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.db.pipelines import compute_fair_value_and_risk, upsert_merged_fundamentals
from server.models import CompanyRecord, PriceBar, ReportRecord, ScoringInput
from server.services.calibration import apply_institutional_rating_gates
from server.services.recompute import recompute_all_scores
from server.services.scoring import compute_stock_score
from server.services.symbols import normalize_sector_name


def _bars(symbol: str, count: int = 220, start: float = 100.0, step: float = 0.2, turnover: float = 5_000_000.0):
    d0 = date(2026, 1, 1)
    return [
        PriceBar(
            symbol=symbol,
            date=(d0 + timedelta(days=i)).isoformat(),
            open=start + i * step,
            high=start + i * step + 1.0,
            low=start + i * step - 1.0,
            close=start + i * step,
            volume=10000.0,
            turnover=turnover,
        )
        for i in range(count)
    ]


def test_canonical_sector_normalization_mappings() -> None:
    assert normalize_sector_name('Consumer Finance') == 'Diversified Financials'
    assert normalize_sector_name('Investment Banking & Brokerage') == 'Diversified Financials'
    assert normalize_sector_name('Multi-line Insurance') == 'Insurance'
    assert normalize_sector_name('Property & Casualty Insurance') == 'Insurance'
    assert normalize_sector_name('Banks Finance & Insurance') == 'Banks'
    assert normalize_sector_name('Food & Staples Retailing') == 'Retailing'
    assert normalize_sector_name('Independent Power Producers & Energy Traders') == 'Utilities'
    assert normalize_sector_name('Power and Energy') == 'Energy'
    assert normalize_sector_name('Real Estate') == 'Real Estate Management & Development'
    assert normalize_sector_name('Real Estate Development') == 'Real Estate Management & Development'
    assert normalize_sector_name('Trading') == 'Retailing'
    assert normalize_sector_name('Application Software') == 'Software & Services'
    assert normalize_sector_name('Industrials') == 'Capital Goods'
    assert normalize_sector_name('Services') == 'Commercial & Professional Services'


def test_growth_sustainable_proxy_and_liquidity_penalty() -> None:
    rep = ReportRecord(
        id='BANK-2026',
        symbol='NTB.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=20_000_000_000.0,
        net_profit=4_000_000_000.0,
        total_assets=150_000_000_000.0,
        total_liabilities=130_000_000_000.0,
        total_equity=20_000_000_000.0,
        operating_cash_flow=4_500_000_000.0,
        eps=15.0,
        dividends_per_share=3.0,
        shares_outstanding=260_000_000.0,
        status='valid',
        units_source='extracted',
        needs_unit_confirmation=0,
    )
    sc_liq = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='NTB.N0000', name='NTB', sector='Banks'),
            reports=[rep],
            prices=_bars('NTB.N0000', 220, start=100.0, step=0.1, turnover=200_000.0),
            aspiPrices=_bars('ASPI', 220, start=10_000.0, step=5.0),
            nowIso='2026-08-15T00:00:00Z',
        )
    )
    assert sc_liq.pillars['growth'].score is not None
    assert 'Illiquid' not in sc_liq.flags
    assert sc_liq.drivers.liquidity_penalty == 0.0

    sc_illiq = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='NTB.N0000', name='NTB', sector='Banks'),
            reports=[rep],
            prices=_bars('NTB.N0000', 220, start=100.0, step=0.1, turnover=10_000.0),
            aspiPrices=_bars('ASPI', 220, start=10_000.0, step=5.0),
            nowIso='2026-08-15T00:00:00Z',
        )
    )
    assert 'Illiquid' in sc_illiq.flags
    assert 1.0 <= (sc_illiq.drivers.liquidity_penalty or 0.0) <= 10.0


def test_institutional_rating_anti_trap_gates() -> None:
    r_sb, note_sb = apply_institutional_rating_gates(
        composite=74.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=68.0,
        quality_score=72.0,
        momentum_score=55.0,
        mos_pct=15.0,
        macro_impact_score=5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert r_sb == 'Strong Buy'
    assert note_sb is None

    r_tv, note_tv = apply_institutional_rating_gates(
        composite=76.0,
        rating_eligible=True,
        data_source='tv_estimate',
        confidence='Medium',
        safety_tier='Moderate',
        valuation_score=70.0,
        quality_score=75.0,
        momentum_score=55.0,
        mos_pct=15.0,
        macro_impact_score=5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert r_tv == 'Buy'
    assert note_tv == 'Capped at Buy: Unverified TV Estimate'

    r_mos, note_mos = apply_institutional_rating_gates(
        composite=72.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=65.0,
        quality_score=75.0,
        momentum_score=55.0,
        mos_pct=2.0,
        macro_impact_score=5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
    )
    assert r_mos == 'Hold'
    assert note_mos == 'Capped at Hold: Insufficient Margin of Safety'

    r_mom, note_mom = apply_institutional_rating_gates(
        composite=72.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=65.0,
        quality_score=75.0,
        momentum_score=34.0,
        mos_pct=20.0,
        macro_impact_score=5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
    )
    assert r_mom == 'Hold'
    assert note_mom == 'Capped at Hold: Weak Momentum'

    r_red, note_red = apply_institutional_rating_gates(
        composite=72.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Caution',
        valuation_score=65.0,
        quality_score=75.0,
        momentum_score=55.0,
        mos_pct=20.0,
        macro_impact_score=5.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=['Negative Profitability'],
    )
    assert r_red == 'Hold'
    assert note_red == 'Capped at Hold: Safety/Profitability Caution'

    r_mac, note_mac = apply_institutional_rating_gates(
        composite=72.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=65.0,
        quality_score=75.0,
        momentum_score=55.0,
        mos_pct=15.0,
        macro_impact_score=-14.0,
        macro_stance='Headwind',
        flags=[],
        red_flags=[],
    )
    assert r_mac == 'Hold'
    assert note_mac == 'Capped at Hold: Macro Headwind'


def test_recompute_tv_fallback_and_non_voting_discount(tmp_path) -> None:
    db_path = tmp_path / 'unified.db'
    db = create_database(str(db_path))
    set_db_for_tests(db)

    db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('TVCO.N0000', 'TV Estimate Co', 'Consumer Finance')")
    db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('DUAL.N0000', 'Dual Voting', 'Banks')")
    db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('DUAL.X0000', 'Dual Non-Voting', 'Banks')")
    db.commit()
    upsert_merged_fundamentals(
        [
            {
                'std_symbol': 'TVCO.N',
                'cse_symbol': 'TVCO.N0000',
                'cse_name': 'TV Estimate Co',
                'sector': 'Consumer Finance',
                'cse_close': 55.9,
                'market_cap': 1000000000.0,
                'beta': 1.0,
                'week_52_high': 60.0,
                'week_52_low': 45.0,
                'quantity_issued': 20000000.0,
                'tv_ticker': 'CSELK:TVCO.N0000',
                'tv_name': 'TVCO.N0000',
                'tv_close': 55.9,
                'price_earnings_ttm': 6.5,
                'price_book_fq': 0.85,
                'return_on_equity': 22.0,
                'return_on_assets': 5.0,
                'earnings_per_share_basic_ttm': 8.6,
                'debt_to_equity': 0.4,
                'dividends_yield': 5.0,
                'fetched_at': '2026-12-01T00:00:00Z',
            }
        ]
    )
    for sym in ('TVCO.N0000', 'DUAL.N0000', 'DUAL.X0000'):
        db.executemany(
            'INSERT INTO prices (symbol, date, open, high, low, close, volume, turnover) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            [
                (
                    sym,
                    (date(2026, 1, 1) + timedelta(days=i)).isoformat(),
                    50.0 + i * 0.1,
                    51.0 + i * 0.1,
                    49.0 + i * 0.1,
                    50.0 + i * 0.1,
                    10000.0,
                    5000000.0,
                )
                for i in range(60)
            ],
        )
    db.execute(
        """
        INSERT INTO reports (
            id, symbol, fiscal_year, period, level, revenue, net_profit,
            total_assets, total_liabilities, total_equity, operating_cash_flow,
            eps, shares_outstanding, status, units_source, needs_unit_confirmation, extraction_status, created_at
        ) VALUES (
            'DUAL-2026', 'DUAL.N0000', 2026, 'Annual', 'Group',
            10000000000.0, 2000000000.0, 80000000000.0, 68000000000.0, 12000000000.0,
            2200000000.0, 10.0, 200000000.0, 'valid', 'extracted', 0, 'auto_verified', '2026-12-01T00:00:00Z'
        )
        """
    )
    db.commit()

    recompute_all_scores()
    client = TestClient(create_app())
    res = client.get('/api/screener')
    assert res.status_code == 200
    items = {r['symbol']: r for r in res.json()['items']}

    tv_row = items['TVCO.N0000']
    assert tv_row['sector'] == 'Diversified Financials'
    assert tv_row['data_source'] == 'tv_estimate'
    assert tv_row['confidence'] in ('Medium', 'Low')
    assert tv_row['rating'] != 'Strong Buy'
    assert tv_row['composite'] is not None

    n_row = items['DUAL.N0000']
    x_row = items['DUAL.X0000']
    assert (x_row['composite'] or 0.0) < (n_row['composite'] or 0.0)

    res_act = client.get('/api/screener?sortBy=actionable&sortDir=desc')
    assert res_act.status_code == 200
    act_items = res_act.json()['items']
    assert len(act_items) >= 2
    assert tv_row['pe'] == round(float(tv_row['pe']), 2)
    assert tv_row['pb'] == round(float(tv_row['pb']), 2)

    set_db_for_tests(None)
    db.close()


def test_positive_mos_not_capped_and_bounded_negative_mos() -> None:
    r_lion, note_lion = apply_institutional_rating_gates(
        composite=61.4,
        rating_eligible=True,
        data_source='db',
        confidence='Medium',
        safety_tier='Safe',
        valuation_score=44.0,
        quality_score=83.0,
        momentum_score=56.1,
        mos_pct=15.0,
        macro_impact_score=0.0,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
    )
    assert r_lion == 'Buy'
    assert note_lion is None

    fv_mgt = compute_fair_value_and_risk(
        price=33.4,
        sector='Consumer Durables & Apparel',
        db_metrics={'roe': 14.0, 'ebit': 100.0},
        report={'eps': 0.005, 'bvps': 0.01, 'period_type': 'Annual', 'shares_outstanding': 1_000_000.0},
        tv={},
        tech_sig=None,
        symbol='MGT.N0000',
    )
    assert fv_mgt['fair_value'] is None
    assert fv_mgt['margin_of_safety_pct'] is None

    fv_over = compute_fair_value_and_risk(
        price=100.0,
        sector='Capital Goods',
        db_metrics={'roe': 10.0},
        report={'eps': 2.0, 'bvps': 10.0, 'period_type': 'Annual', 'shares_outstanding': 1_000_000.0},
        tv={},
        tech_sig=None,
        symbol='OVER.N0000',
    )
    assert fv_over['margin_of_safety_pct'] is not None
    assert fv_over['margin_of_safety_pct'] >= -99.9


def test_five_pillar_verified_db_confidence_not_locked_at_low() -> None:
    rep_valid = ReportRecord(
        id='LIOC-2026',
        symbol='LIOC.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=200_000_000_000.0,
        net_profit=15_000_000_000.0,
        total_assets=120_000_000_000.0,
        total_liabilities=50_000_000_000.0,
        total_equity=70_000_000_000.0,
        operating_cash_flow=16_000_000_000.0,
        eps=28.0,
        shares_outstanding=532_465_705.0,
        status='valid',
        units_source='extracted',
        needs_unit_confirmation=0,
    )
    rep_stale_unusable = ReportRecord(
        id='LIOC-OLD',
        symbol='LIOC.N0000',
        fiscal_year=2024,
        period='Q1',
        level='Group',
        status='needs_review',
        units_source='legacy_unverified',
        needs_unit_confirmation=1,
    )
    sc = compute_stock_score(
        ScoringInput(
            company=CompanyRecord(symbol='LIOC.N0000', name='Lanka IOC', sector='Energy'),
            reports=[rep_valid, rep_stale_unusable],
            prices=_bars('LIOC.N0000', 220, start=120.0, step=0.1, turnover=10_000_000.0),
            aspiPrices=_bars('ASPI', 220, start=10_000.0, step=5.0),
            nowIso='2026-08-15T00:00:00Z',
        )
    )
    assert sc.drivers.rating_eligible is True
    assert sc.confidence in ('Medium', 'High')


def test_macro_headwind_rounding_boundary_caps_at_hold():
    from server.services.calibration import apply_institutional_rating_gates

    rating, note = apply_institutional_rating_gates(
        composite=76.4,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=74.0,
        quality_score=76.0,
        momentum_score=72.0,
        mos_pct=15.0,
        macro_impact_score=-11.7,
        macro_stance='Neutral',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert rating == 'Hold'
    assert note == 'Capped at Hold: Macro Headwind'
