from server.models import (
    AppSettings,
    CompanyRecord,
    PriceBar,
    ReportRecord,
    ScoringInput,
)
from server.services.scoring import compute_stock_score
from server.services.validators import _synthesize_ttm_report


def _make_prices(count: int = 250, close: float = 100.0) -> list[PriceBar]:
    bars: list[PriceBar] = []
    for i in range(count):
        day = (i % 28) + 1
        month = ((i // 28) % 12) + 1
        year = 2025 + (i // (28 * 12))
        bars.append(
            PriceBar(
                symbol='TEST.N0000',
                date=f'{year:04d}-{month:02d}-{day:02d}',
                open=close,
                high=close * 1.02,
                low=close * 0.98,
                close=close,
                volume=10000,
                turnover=10000 * close,
            )
        )
    return bars


def test_parent_equity_and_profit_used_for_bvps_pb_roe():
    company = CompanyRecord(
        symbol='TEST.N0000',
        name='Test Holding PLC',
        sector='Capital Goods',
        market_cap=10_000_000_000.0,
        quantity_issued=100_000_000.0,
    )
    report = ReportRecord(
        id='r1',
        symbol='TEST.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=5_000_000_000.0,
        gross_profit=2_000_000_000.0,
        ebit=1_000_000_000.0,
        interest_expense=100_000_000.0,
        profit_before_tax=900_000_000.0,
        income_tax_expense=270_000_000.0,
        net_profit=800_000_000.0,
        profit_attributable_to_parent=600_000_000.0,
        eps=6.0,
        shares_outstanding=100_000_000.0,
        total_assets=12_000_000_000.0,
        current_assets=4_000_000_000.0,
        inventories=500_000_000.0,
        total_equity=6_000_000_000.0,
        equity_attributable_to_parent=5_000_000_000.0,
        non_controlling_interest=1_000_000_000.0,
        retained_earnings=3_000_000_000.0,
        current_liabilities=2_000_000_000.0,
        non_current_liabilities=4_000_000_000.0,
        total_liabilities=6_000_000_000.0,
        short_term_debt=500_000_000.0,
        long_term_debt=1_500_000_000.0,
        total_debt=2_000_000_000.0,
        depreciation_amortization=200_000_000.0,
        operating_cash_flow=950_000_000.0,
        capex=150_000_000.0,
        free_cash_flow=800_000_000.0,
        cash_at_end=1_000_000_000.0,
        dividends_paid=200_000_000.0,
        dividends_per_share=2.0,
        status='valid',
        units_source='extracted',
    )
    score = compute_stock_score(
        ScoringInput(
            company=company,
            reports=[report],
            prices=_make_prices(close=100.0),
            settings=AppSettings(),
            nowIso='2026-12-14T00:00:00Z',
        )
    )
    assert score.drivers.metrics.parent_pb == 2.0
    assert score.drivers.metrics.pb == 2.0
    assert score.drivers.metrics.roe == 12.0
    assert score.drivers.metrics.ev_ebit == 12.0
    assert score.drivers.metrics.ev_ebitda == 10.0
    assert score.drivers.metrics.fcf_yield == 8.0
    assert score.drivers.metrics.dividend_coverage == 4.0
    assert score.drivers.metrics.roic is not None and score.drivers.metrics.roic == 10.0
    assert score.drivers.metrics.roce == 10.0
    assert score.drivers.metrics.current_ratio == 2.0
    assert score.drivers.metrics.quick_ratio == 1.75
    assert score.drivers.sector_model == 'capital_goods_general'
    assert score.drivers.safety_grade == 'Safe'


def test_ttm_ytd_cashflow_double_count_guard():
    q1 = ReportRecord(
        id='q1', symbol='TEST.N0000', fiscal_year=2026, period='Q1', level='Group',
        revenue=100.0, net_profit=10.0, eps=1.0, operating_cash_flow=25.0, capex=5.0,
        months_covered=3, status='valid', units_source='extracted',
    )
    q2 = ReportRecord(
        id='q2', symbol='TEST.N0000', fiscal_year=2026, period='Q2', level='Group',
        revenue=110.0, net_profit=12.0, eps=1.2, operating_cash_flow=55.0, capex=12.0,
        months_covered=6, status='valid', units_source='extracted',
    )
    q3 = ReportRecord(
        id='q3', symbol='TEST.N0000', fiscal_year=2026, period='Q3', level='Group',
        revenue=120.0, net_profit=14.0, eps=1.4, operating_cash_flow=90.0, capex=20.0,
        months_covered=9, status='valid', units_source='extracted',
    )
    q4 = ReportRecord(
        id='q4', symbol='TEST.N0000', fiscal_year=2026, period='Q4', level='Group',
        revenue=130.0, net_profit=16.0, eps=1.6, operating_cash_flow=130.0, capex=30.0,
        months_covered=12, status='valid', units_source='extracted',
    )
    ttm_q4 = _synthesize_ttm_report([q1, q2, q3, q4])
    assert ttm_q4 is not None
    assert ttm_q4.revenue == 460.0
    assert ttm_q4.operating_cash_flow == 130.0
    assert ttm_q4.capex == 30.0
    assert ttm_q4.free_cash_flow == 100.0

    q2_next = ReportRecord(
        id='q2_next', symbol='TEST.N0000', fiscal_year=2027, period='Q2', level='Group',
        revenue=125.0, net_profit=15.0, eps=1.5, operating_cash_flow=70.0, capex=15.0,
        months_covered=6, status='valid', units_source='extracted',
    )
    q1_next = ReportRecord(
        id='q1_next', symbol='TEST.N0000', fiscal_year=2027, period='Q1', level='Group',
        revenue=115.0, net_profit=13.0, eps=1.3, operating_cash_flow=30.0, capex=7.0,
        months_covered=3, status='valid', units_source='extracted',
    )
    ttm_q2 = _synthesize_ttm_report([q2_next, q1_next, q4, q3, q2, q1])
    assert ttm_q2 is not None
    assert ttm_q2.operating_cash_flow == 145.0
    assert ttm_q2.capex == 33.0
    assert ttm_q2.free_cash_flow == 112.0


def test_paper_profit_trap_and_interest_coverage_cap_rating_at_hold():
    company = CompanyRecord(
        symbol='TRAP.N0000',
        name='Paper Profit PLC',
        sector='Real Estate',
        market_cap=2_000_000_000.0,
        quantity_issued=100_000_000.0,
    )
    report = ReportRecord(
        id='r_trap',
        symbol='TRAP.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=500_000_000.0,
        ebit=100_000_000.0,
        interest_expense=120_000_000.0,
        profit_before_tax=1_000_000_000.0,
        fair_value_gains=750_000_000.0,
        net_profit=900_000_000.0,
        eps=9.0,
        shares_outstanding=100_000_000.0,
        total_assets=10_000_000_000.0,
        total_equity=6_000_000_000.0,
        total_liabilities=4_000_000_000.0,
        operating_cash_flow=50_000_000.0,
        status='valid',
        units_source='extracted',
    )
    score = compute_stock_score(
        ScoringInput(
            company=company,
            reports=[report],
            prices=_make_prices(close=20.0),
            settings=AppSettings(),
            nowIso='2026-12-14T00:00:00Z',
        )
    )
    assert 'Paper-Profit Trap' in score.flags
    assert 'Interest Coverage < 1.0x' in score.flags
    assert score.composite is not None and score.composite <= 49.0
    assert score.rating in ('Hold', 'Sell', 'Strong Sell')
    assert score.drivers.safety_grade == 'High Risk'


def test_negative_equity_score_cap_and_guards():
    comp = CompanyRecord(symbol='NEG.N0000', name='Neg Eq PLC', sector='Diversified Financials')
    rep = ReportRecord(
        id='r_neg', symbol='NEG.N0000', fiscal_year=2025, period='Annual', level='Group',
        revenue=1000.0, net_interest_income=800.0, net_profit=300.0, eps=3.0,
        shares_outstanding=100.0, total_assets=5000.0, total_equity=-200.0, total_liabilities=5200.0,
        period_end_date='2025-03-31', status='valid', units_source='extracted',
    )
    score = compute_stock_score(
        ScoringInput(
            company=comp,
            reports=[rep],
            prices=_make_prices(close=20.0),
            settings=AppSettings(),
            nowIso='2026-12-14T00:00:00Z',
            tv_pe_ttm=15.0,
            tv_div_yield=4.5,
        )
    )
    assert 'Negative Equity' in score.flags
    assert score.composite is not None and score.composite <= 35.0
    assert score.rating in ('Sell', 'Strong Sell')
    assert score.drivers.metrics.dividend_yield == 4.5
    assert score.drivers.cross_check_warning is not None
    assert score.drivers.stale_filing_warning is not None
    assert score.drivers.extraction_method == 'Rule'


def test_tier2_fallback_imports_and_empty_handling():
    from server.extraction.tier2_fallback import extract_rows_with_pdfplumber, is_rapidocr_available

    assert isinstance(is_rapidocr_available(), bool)
    assert extract_rows_with_pdfplumber('nonexistent.pdf', [], 'comprehensive_income') == []


def test_three_way_sector_models():
    bank = CompanyRecord(symbol='BANK.N0000', name='Bank PLC', sector='Banks')
    lfc_mid = CompanyRecord(symbol='LFCM.N0000', name='Mid LFC PLC', sector='Diversified Financials')
    ins = CompanyRecord(symbol='INSU.N0000', name='Insurance PLC', sector='Insurance')
    rep = ReportRecord(
        id='r_fin', symbol='BANK.N0000', fiscal_year=2026, period='Annual', level='Group',
        revenue=1000.0, net_interest_income=800.0, impairment_charges=80.0, ebit=420.0,
        net_profit=220.0, eps=2.2, shares_outstanding=100.0, total_assets=10000.0,
        total_equity=1500.0, total_liabilities=8500.0, operating_cash_flow=250.0,
        status='valid', units_source='extracted',
    )
    bank_score = compute_stock_score(
        ScoringInput(company=bank, reports=[rep], prices=_make_prices(close=30.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    lfc_rep = rep.model_copy(update={'symbol': 'LFCM.N0000', 'total_equity': 1250.0, 'net_profit': 180.0})
    lfc_score = compute_stock_score(
        ScoringInput(company=lfc_mid, reports=[lfc_rep], prices=_make_prices(close=30.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    ins_score = compute_stock_score(
        ScoringInput(company=ins, reports=[rep.model_copy(update={'symbol': 'INSU.N0000'})], prices=_make_prices(close=30.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert bank_score.drivers.sector_model == 'bank'
    assert bank_score.drivers.metrics.impairment_to_nii == 10.0
    assert bank_score.drivers.safety_grade == 'Safe'
    assert 'Basel III Capital Buffer (>=7.5% Eq/Assets)' in bank_score.drivers.green_flags
    assert 'Strong Bank ROE (>=14%)' in bank_score.drivers.green_flags
    assert lfc_score.drivers.sector_model == 'finance_lfc'
    assert lfc_score.drivers.safety_grade == 'Moderate'
    assert ins_score.drivers.sector_model == 'insurance'
    assert ins_score.drivers.safety_grade == 'Safe'
    assert 'Strong Insurance ROE (>=12%)' in ins_score.drivers.green_flags


def test_telecom_negative_working_capital_and_div_yield_fallback():
    tel = CompanyRecord(
        symbol='TEL.N0000',
        name='Telecom PLC',
        sector='Telecommunication Services',
        market_cap=10_000_000_000.0,
        quantity_issued=100_000_000.0,
    )
    rep = ReportRecord(
        id='r_tel', symbol='TEL.N0000', fiscal_year=2026, period='Annual', level='Group',
        revenue=8_000_000_000.0, ebit=2_000_000_000.0, interest_expense=300_000_000.0,
        profit_before_tax=1_700_000_000.0, net_profit=1_200_000_000.0, eps=12.0,
        shares_outstanding=100_000_000.0, total_assets=15_000_000_000.0,
        current_assets=2_000_000_000.0, current_liabilities=4_000_000_000.0,
        total_equity=6_000_000_000.0, total_liabilities=9_000_000_000.0,
        operating_cash_flow=2_500_000_000.0, dividends_paid=500_000_000.0,
        status='valid', units_source='extracted',
    )
    score = compute_stock_score(
        ScoringInput(company=tel, reports=[rep], prices=_make_prices(close=100.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert score.drivers.sector_model == 'telecom_utilities'
    assert 'Tight Liquidity (CR < 1.0x)' not in score.drivers.red_flags
    assert score.drivers.metrics.dividend_yield == 5.0


def test_step0_section_and_capex_normalization():
    from server.extraction.table_extract import _update_section
    from server.extraction.term_library import normalize_slfrs_label

    sec, is_hdr = _update_section('financial_position', 'total assets', 'current_assets')
    assert sec == 'current_assets'
    assert is_hdr is False

    cf_sec, cf_hdr = _update_section(
        'cash_flows', 'cash flows from/(used in) investing activities', 'operating'
    )
    assert cf_sec == 'investing'
    assert cf_hdr is True

    norm = normalize_slfrs_label(
        'Cash Flows From/(Used in) Investing Activities Acquisition of Property, Plant and Equipment'
    )
    assert norm == 'acquisition of property plant and equipment'


def test_recompute_financial_sectors_accrual_and_graham_ncavps_exclusions():
    from server.db.settings import get_settings
    from server.services.recompute import _finalize_scored_record

    def _run_for_sector(sym: str, sec: str):
        comp = CompanyRecord(symbol=sym, name=sym, sector=sec, quantity_issued=100_000_000.0, market_cap=10_000_000_000.0)
        rep = ReportRecord(
            id=f'{sym}-2026', symbol=sym, fiscal_year=2026, period='Annual', level='Group',
            revenue=15_000_000_000.0, net_profit=3_000_000_000.0,
            total_assets=100_000_000_000.0, total_equity=15_000_000_000.0, total_liabilities=85_000_000_000.0,
            current_assets=20_000_000_000.0, current_liabilities=10_000_000_000.0,
            operating_cash_flow=-5_000_000_000.0, eps=30.0,
            net_interest_income=8_000_000_000.0,
            status='valid', units_source='extracted',
        )
        prices = _make_prices(close=100.0)
        sc = compute_stock_score(
            ScoringInput(company=comp, reports=[rep], prices=prices, settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
        )
        return _finalize_scored_record(
            sc,
            company=comp,
            price=100.0,
            price_bars_count=len(prices),
            has_voting_sibling=False,
            tv={},
            usable_rep=rep.model_dump(),
            tech_sig=None,
            prev_tech_sig=None,
            qual_sum=None,
            macro_snap={},
            settings=get_settings(),
            prices=prices,
            aspi_prices=prices,
        )

    bank_sc = _run_for_sector('SAMP.N0000', 'Banks')
    lfc_sc = _run_for_sector('LOFC.N0000', 'Diversified Financials')
    ins_sc = _run_for_sector('CINS.N0000', 'Insurance')

    for sc in (bank_sc, lfc_sc):
        assert all('cash flow accrual quality' not in (d.label or '').lower() for d in sc.drivers.negative + sc.drivers.positive)
        assert all(
            'graham margin of safety' not in (d.label or '').lower() and 'ncavps' not in (d.label or '').lower()
            for d in sc.drivers.negative + sc.drivers.positive
        )
        total_w = sum(
            float(p.effective_weight)
            for k, p in sc.pillars.items()
            if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
        ) or 1.0
        weighted_sum = sum(
            float(p.score) * float(p.effective_weight)
            for k, p in sc.pillars.items()
            if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
        ) / total_w
        assert sc.composite is not None
        assert abs(float(sc.composite) - (weighted_sum - float(sc.drivers.liquidity_penalty or 0.0))) <= 6.5
        assert sc.composite < 90.0

    assert any('cash flow accrual quality' in (d.label or '').lower() for d in ins_sc.drivers.negative)
    assert all(
        'graham margin of safety' not in (d.label or '').lower() and 'ncavps' not in (d.label or '').lower()
        for d in ins_sc.drivers.negative + ins_sc.drivers.positive
    )


def test_non_voting_canonical_n0000_report_resolution():
    from server.services.recompute import _resolve_effective_reports

    stale_x = [
        ReportRecord(
            id='x-2024', symbol='NTB.X0000', fiscal_year=2024, period='Annual', level='Group',
            revenue=1_000_000_000.0, net_profit=100_000_000.0, eps=10.0, status='valid', units_source='extracted',
        )
    ]
    fresh_n = [
        ReportRecord(
            id='n-2026', symbol='NTB.N0000', fiscal_year=2026, period='Annual', level='Group',
            revenue=2_000_000_000.0, net_profit=250_000_000.0, eps=25.0, status='valid', units_source='extracted',
        )
    ]
    resolved = _resolve_effective_reports('NTB.X0000', stale_x, reports_cache={'NTB.N0000': fresh_n})
    assert any(r.id == 'n-2026' for r in resolved)
    assert any(r.id == 'x-2024' for r in resolved)
    assert max(r.fiscal_year for r in resolved) == 2026
    assert resolved[0].fiscal_year == 2026


def test_macro_headwind_exemption_for_high_conviction_safe_stocks():
    from server.services.calibration import apply_institutional_rating_gates

    rating_exempt, note_exempt = apply_institutional_rating_gates(
        composite=74.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=75.0,
        quality_score=72.0,
        momentum_score=52.0,
        mos_pct=25.0,
        macro_impact_score=-14.5,
        macro_stance='Headwind',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert rating_exempt == 'Buy'
    assert note_exempt != 'Capped at Hold: Macro Headwind'

    rating_low_mos, note_low_mos = apply_institutional_rating_gates(
        composite=74.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Safe',
        valuation_score=75.0,
        quality_score=72.0,
        momentum_score=52.0,
        mos_pct=15.0,
        macro_impact_score=-14.5,
        macro_stance='Headwind',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert rating_low_mos == 'Hold'
    assert note_low_mos == 'Capped at Hold: Macro Headwind'

    rating_caution, note_caution = apply_institutional_rating_gates(
        composite=74.0,
        rating_eligible=True,
        data_source='db',
        confidence='High',
        safety_tier='Caution',
        valuation_score=75.0,
        quality_score=72.0,
        momentum_score=52.0,
        mos_pct=25.0,
        macro_impact_score=-14.5,
        macro_stance='Headwind',
        flags=[],
        red_flags=[],
        scored_pillars=['valuation', 'quality', 'growth', 'momentum'],
    )
    assert rating_caution == 'Hold'


def test_paper_profit_trap_and_telecom_working_capital_nuance():
    plantation_comp = CompanyRecord(
        symbol='BALA.N0000', name='Balan Plantations', sector='Food, Beverage & Tobacco',
        quantity_issued=100_000_000.0, market_cap=5_000_000_000.0,
    )
    rep_strong_cfo = ReportRecord(
        id='bala-2026', symbol='BALA.N0000', fiscal_year=2026, period='Annual', level='Group',
        revenue=4_000_000_000.0, gross_profit=1_200_000_000.0, ebit=900_000_000.0,
        profit_before_tax=850_000_000.0, fair_value_gains=500_000_000.0,
        net_profit=700_000_000.0, eps=7.0, shares_outstanding=100_000_000.0,
        operating_cash_flow=665_000_000.0,
        total_assets=10_000_000_000.0, current_assets=2_200_000_000.0, current_liabilities=1_000_000_000.0,
        total_equity=7_000_000_000.0, retained_earnings=4_000_000_000.0, total_liabilities=3_000_000_000.0,
        total_debt=500_000_000.0, status='valid', units_source='extracted',
    )
    sc_strong = compute_stock_score(
        ScoringInput(company=plantation_comp, reports=[rep_strong_cfo], prices=_make_prices(close=50.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert 'Paper-Profit Trap' not in sc_strong.flags

    rep_weak_cfo = rep_strong_cfo.model_copy(update={'operating_cash_flow': 150_000_000.0})
    sc_weak = compute_stock_score(
        ScoringInput(company=plantation_comp, reports=[rep_weak_cfo], prices=_make_prices(close=50.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert 'Paper-Profit Trap' in sc_weak.flags

    telecom_comp = CompanyRecord(
        symbol='DIAL.N0000', name='Dialog Axiata', sector='Telecommunication Services',
        quantity_issued=1_000_000_000.0, market_cap=45_000_000_000.0,
    )
    rep_telecom = ReportRecord(
        id='dial-2026', symbol='DIAL.N0000', fiscal_year=2026, period='Annual', level='Group',
        revenue=100_000_000_000.0, gross_profit=40_000_000_000.0, ebit=15_000_000_000.0,
        interest_expense=3_000_000_000.0, profit_before_tax=12_000_000_000.0,
        net_profit=10_000_000_000.0, eps=10.0, shares_outstanding=1_000_000_000.0,
        operating_cash_flow=23_800_000_000.0,
        total_assets=120_000_000_000.0, current_assets=20_000_000_000.0, current_liabilities=40_000_000_000.0,
        total_equity=30_000_000_000.0, retained_earnings=5_000_000_000.0, total_liabilities=90_000_000_000.0,
        total_debt=28_000_000_000.0, status='valid', units_source='extracted',
    )
    sc_tel = compute_stock_score(
        ScoringInput(company=telecom_comp, reports=[rep_telecom], prices=_make_prices(close=45.0), settings=AppSettings(), nowIso='2026-12-14T00:00:00Z')
    )
    assert 'Altman Distress Zone' not in sc_tel.flags
    assert 'Tight Liquidity (CR < 1.0x)' not in sc_tel.drivers.red_flags


def test_pb_asset_floor_fallback_when_eps_negative():
    from server.db.pipelines import compute_fair_value_and_risk

    fv_n = compute_fair_value_and_risk(
        price=45.0,
        sector='Consumer Services',
        db_metrics={'debt_equity': 0.8},
        report={
            'symbol': 'HOTEL.N0000',
            'eps': -2.5,
            'total_equity': 10_000_000_000.0,
            'shares_outstanding': 100_000_000.0,
            'period': 'Annual',
            'period_type': 'annual',
        },
        tv={},
        symbol='HOTEL.N0000',
    )
    assert fv_n['fair_value'] == 60.0
    assert fv_n['valuation_models']['pb_asset_floor']['value'] == 60.0

    fv_x = compute_fair_value_and_risk(
        price=40.0,
        sector='Consumer Services',
        db_metrics={'debt_equity': 0.8},
        report={
            'symbol': 'HOTEL.X0000',
            'eps': -2.5,
            'total_equity': 10_000_000_000.0,
            'shares_outstanding': 100_000_000.0,
            'period': 'Annual',
            'period_type': 'annual',
        },
        tv={},
        symbol='HOTEL.X0000',
    )
    assert fv_x['fair_value'] == 51.0

    fv_high_de = compute_fair_value_and_risk(
        price=45.0,
        sector='Consumer Services',
        db_metrics={'debt_equity': 2.5},
        report={
            'symbol': 'HOTEL.N0000',
            'eps': -2.5,
            'total_equity': 10_000_000_000.0,
            'shares_outstanding': 100_000_000.0,
            'period': 'Annual',
            'period_type': 'annual',
        },
        tv={},
        symbol='HOTEL.N0000',
    )
    assert fv_high_de['fair_value'] is None
