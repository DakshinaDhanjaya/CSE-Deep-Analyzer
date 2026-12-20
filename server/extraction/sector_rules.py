"""Shared sector-archetype classification & N/A field rules across CSE Deep Analyzer.

Maps all 20 CSE sectors into 6 logical financial-reporting archetypes so
extraction, completeness counts, and ratio guards treat sector-inapplicable
fields cleanly instead of flagging them as "missing".
"""

from __future__ import annotations

from typing import FrozenSet

ARCHETYPE_BANKS = 'banks'
ARCHETYPE_DIV_FINANCIALS = 'div_financials'
ARCHETYPE_INSURANCE = 'insurance'
ARCHETYPE_ASSET_HEAVY_AGRI = 'asset_heavy_agri'
ARCHETYPE_OPERATING_GENERAL = 'operating_general'
ARCHETYPE_UNITS_FUNDS = 'units_funds'


def classify_sector_archetype(sector: str | None, symbol: str = '') -> str:
    """Map a CSE company sector (and optional symbol) to its reporting archetype."""
    if (symbol or '').strip().upper().endswith('.U0000'):
        return ARCHETYPE_UNITS_FUNDS
    s = (sector or '').strip().lower()
    if s == 'banks' or s.startswith('bank'):
        return ARCHETYPE_BANKS
    if 'diversified financial' in s or 'finance' in s:
        return ARCHETYPE_DIV_FINANCIALS
    if 'insurance' in s:
        return ARCHETYPE_INSURANCE
    if any(k in s for k in ('real estate', 'plantation', 'utilit', 'energy', 'telecomm', 'food, beverage')):
        return ARCHETYPE_ASSET_HEAVY_AGRI
    return ARCHETYPE_OPERATING_GENERAL


def is_bank_or_finance_sector(sector: str | None, symbol: str = '') -> bool:
    return classify_sector_archetype(sector, symbol) in (ARCHETYPE_BANKS, ARCHETYPE_DIV_FINANCIALS)


def is_financial_sector(sector: str | None, symbol: str = '') -> bool:
    return classify_sector_archetype(sector, symbol) in (
        ARCHETYPE_BANKS,
        ARCHETYPE_DIV_FINANCIALS,
        ARCHETYPE_INSURANCE,
    )


NON_APPLICABLE_REPORT_FIELDS: dict[str, FrozenSet[str]] = {
    ARCHETYPE_BANKS: frozenset({
        'cost_of_sales',
        'gross_profit',
        'inventories',
        'trade_receivables',
        'current_assets',
        'current_liabilities',
        'non_current_liabilities',
        'short_term_debt',
        'long_term_debt',
        'total_debt',
        'fair_value_gains',
    }),
    ARCHETYPE_DIV_FINANCIALS: frozenset({
        'cost_of_sales',
        'gross_profit',
        'inventories',
    }),
    ARCHETYPE_INSURANCE: frozenset({
        'cost_of_sales',
        'gross_profit',
        'inventories',
        'current_assets',
        'current_liabilities',
        'non_current_liabilities',
        'npl_ratio',
    }),
    ARCHETYPE_ASSET_HEAVY_AGRI: frozenset({
        'net_interest_income',
        'npl_ratio',
        'capital_adequacy_ratio',
        'impairment_charges',
    }),
    ARCHETYPE_OPERATING_GENERAL: frozenset({
        'net_interest_income',
        'npl_ratio',
        'capital_adequacy_ratio',
        'impairment_charges',
    }),
    ARCHETYPE_UNITS_FUNDS: frozenset({
        'cost_of_sales',
        'gross_profit',
        'inventories',
        'trade_receivables',
        'net_interest_income',
        'npl_ratio',
        'capital_adequacy_ratio',
        'impairment_charges',
    }),
}

NON_APPLICABLE_RATIOS: dict[str, FrozenSet[str]] = {
    ARCHETYPE_BANKS: frozenset({'debt_to_equity'}),
    ARCHETYPE_INSURANCE: frozenset({'debt_to_equity'}),
}


def is_field_applicable(field: str, sector: str | None, symbol: str = '') -> bool:
    arch = classify_sector_archetype(sector, symbol)
    return field not in NON_APPLICABLE_REPORT_FIELDS.get(arch, frozenset())


def is_ratio_applicable(ratio_key: str, sector: str | None, symbol: str = '') -> bool:
    arch = classify_sector_archetype(sector, symbol)
    return ratio_key not in NON_APPLICABLE_RATIOS.get(arch, frozenset())
