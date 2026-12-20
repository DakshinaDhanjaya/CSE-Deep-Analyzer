from server.extraction.highlights import extract_ratios_from_text_lines
from server.extraction.sector_rules import (
    ARCHETYPE_BANKS,
    ARCHETYPE_DIV_FINANCIALS,
    ARCHETYPE_INSURANCE,
    ARCHETYPE_ASSET_HEAVY_AGRI,
    ARCHETYPE_OPERATING_GENERAL,
    ARCHETYPE_UNITS_FUNDS,
    classify_sector_archetype,
    is_field_applicable,
    is_ratio_applicable,
)
from server.extraction.term_library import SLFRS_SYNONYM_LIBRARY
from server.services.ratios import _compute_row_for_company


def test_sector_archetype_classification():
    assert classify_sector_archetype('Banks', 'COMB.N0000') == ARCHETYPE_BANKS
    assert classify_sector_archetype('Diversified Financials', 'AFSL.N0000') == ARCHETYPE_DIV_FINANCIALS
    assert classify_sector_archetype('Insurance', 'ALLI.N0000') == ARCHETYPE_INSURANCE
    assert classify_sector_archetype('Real Estate Management & Development', 'CABO.N0000') == ARCHETYPE_ASSET_HEAVY_AGRI
    assert classify_sector_archetype('Capital Goods', 'JKH.N0000') == ARCHETYPE_OPERATING_GENERAL
    assert classify_sector_archetype('Diversified Financials', 'CALC.U0000') == ARCHETYPE_UNITS_FUNDS


def test_sector_na_rules():
    assert not is_field_applicable('gross_profit', 'Banks')
    assert not is_field_applicable('inventories', 'Banks')
    assert is_field_applicable('npl_ratio', 'Banks')
    assert not is_field_applicable('npl_ratio', 'Capital Goods')
    assert not is_field_applicable('capital_adequacy_ratio', 'Retailing')
    assert not is_ratio_applicable('debt_to_equity', 'Banks')
    assert not is_ratio_applicable('debt_to_equity', 'Insurance')
    assert is_ratio_applicable('debt_to_equity', 'Capital Goods')


def test_cross_archetype_aliases_registered():
    rev_aliases = SLFRS_SYNONYM_LIBRARY['revenue']['aliases']
    assert 'insurance revenue' in rev_aliases
    assert 'gross written premiums' in rev_aliases
    assert 'net earned premiums' in rev_aliases

    car_aliases = SLFRS_SYNONYM_LIBRARY['capital_adequacy_ratio']['aliases']
    assert 'core capital ratio (tier i)' in car_aliases
    assert 'total capital ratio (tier ii)' in car_aliases

    fvg_aliases = SLFRS_SYNONYM_LIBRARY['fair_value_gains']['aliases']
    assert 'fair value of investment properties' in fvg_aliases
    assert 'gain on change in fair value of biological assets' in fvg_aliases


def test_highlights_excludes_industry_prose():
    lines = [
        "The sector's total Capital Adequacy Ratio was 18.5%",
        "Core Capital Ratio (Tier I) - 14.20%",
        "Total Capital Ratio (Tier II) - 16.80%",
        "Non-Performing Loan ratio 3.15%",
    ]
    res = extract_ratios_from_text_lines(lines, is_bank_or_finance=True)
    assert res['capital_adequacy_ratio'] == 14.2
    assert res['npl_ratio'] == 3.15


def test_ratios_bank_de_na_and_annual_dps_fallback():
    company = {'symbol': 'TEST.N0000', 'name': 'Test Bank', 'sector': 'Banks', 'market_cap': 1e10, 'quantity_issued': 1e8}
    reports = [
        {'symbol': 'TEST.N0000', 'fiscal_year': 2025, 'period': 'Annual', 'level': 'Group', 'period_end_date': '2025-12-31',
         'status': 'valid', 'revenue': 1e9, 'net_profit': 2e8, 'eps': 2.0, 'total_equity': 1e9, 'total_debt': 5e8,
         'dividends_per_share': 5.0, 'dividends_paid': -5e8, 'shares_outstanding': 1e8},
        *[
            {'symbol': 'TEST.N0000', 'fiscal_year': 2026, 'period': f'Q{q}', 'level': 'Group', 'period_end_date': f'2026-0{q*3}-28',
             'status': 'valid', 'revenue': 3e8, 'net_profit': 6e7, 'eps': 0.6, 'total_equity': 1.1e9, 'total_debt': 5e8,
             'dividends_per_share': None, 'dividends_paid': -5e8, 'shares_outstanding': 1e8}
            for q in (1, 2, 3)
        ],
        {'symbol': 'TEST.N0000', 'fiscal_year': 2025, 'period': 'Q4', 'level': 'Group', 'period_end_date': '2025-12-31',
         'status': 'valid', 'revenue': 3e8, 'net_profit': 6e7, 'eps': 0.6, 'total_equity': 1.0e9, 'total_debt': 5e8,
         'dividends_per_share': None, 'dividends_paid': -5e8, 'shares_outstanding': 1e8},
    ]
    out = _compute_row_for_company(
        company=company,
        reports=reports,
        latest_price=100.0,
        latest_price_date='2026-12-20',
        week_52_high=120.0,
        week_52_low=80.0,
        merged_row=None,
        now_iso='2026-12-20T00:00:00Z',
    )
    assert out['debt_to_equity'] is None
    assert out['de_reason'] == 'banks_not_applicable'
    assert out['div_yield'] == 5.0
    assert out['div_yield_reason'] == 'annual_dps_fallback'


def test_ratios_ytd_div_paid_not_triple_counted():
    company = {'symbol': 'TEST2.N0000', 'name': 'Test Fin', 'sector': 'Diversified Financials', 'market_cap': 1e10, 'quantity_issued': 1e8}
    reports = [
        {'symbol': 'TEST2.N0000', 'fiscal_year': 2025, 'period': 'Annual', 'level': 'Group', 'period_end_date': '2025-12-31',
         'status': 'valid', 'revenue': 1e9, 'net_profit': 2e8, 'eps': 2.0, 'total_equity': 1e9, 'total_debt': 5e8,
         'dividends_per_share': None, 'dividends_paid': -6e8, 'shares_outstanding': 1e8},
        *[
            {'symbol': 'TEST2.N0000', 'fiscal_year': 2026, 'period': f'Q{q}', 'level': 'Group', 'period_end_date': f'2026-0{q*3}-28',
             'status': 'valid', 'revenue': 3e8, 'net_profit': 6e7, 'eps': 0.6, 'total_equity': 1.1e9, 'total_debt': 5e8,
             'dividends_per_share': None, 'dividends_paid': -6e8, 'shares_outstanding': 1e8}
            for q in (1, 2, 3)
        ],
    ]
    out = _compute_row_for_company(
        company=company,
        reports=reports,
        latest_price=100.0,
        latest_price_date='2026-12-20',
        week_52_high=120.0,
        week_52_low=80.0,
        merged_row=None,
        now_iso='2026-12-20T00:00:00Z',
    )
    # Must use Annual 6e8 / 1e8 / 100 = 6.0%, NOT summed 18.0%
    assert out['div_yield'] == 6.0
    assert out['div_yield_reason'] == 'estimated_from_annual_dividends_paid'
    assert out['debt_to_equity'] is not None
