from pathlib import Path
import pymupdf
import pytest
from server.extraction.classify import classify_pdf
from server.extraction.models import ValueProvenance
from server.extraction.period import (
    derive_fiscal_period,
    detect_fiscal_year_end_month,
    detect_months_covered_in_header,
    parse_period_end_date,
)
from server.extraction.pipeline import extract_pdf, resolve_total_company_shares
from server.extraction.units import parse_header_unit, verify_units_with_anchors
from server.extraction.validate import run_validation_suite
from server.models import CompanyRecord, ReportRecord
from server.services.pdf_library import resolve_library_pdf_path

try:
    GOLDEN_PDF = resolve_library_pdf_path('150ba6a38f16a3c4f4268a5dd1146316978e4502be686d21542224f572a55959')
except FileNotFoundError:
    GOLDEN_PDF = None

_SKIP_NO_GOLDEN_PDF = pytest.mark.skipif(
    GOLDEN_PDF is None,
    reason='Local golden PDF library not present in CI environment',
)


def test_scanned_pdf_returns_needs_review_with_scanned_code(tmp_path: Path) -> None:
    scanned_path = tmp_path / 'scanned.pdf'
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page()
    doc.save(str(scanned_path))
    doc.close()

    cls = classify_pdf(str(scanned_path))
    assert cls.page_count == 3
    assert cls.has_text_layer is False

    res = extract_pdf(str(scanned_path), symbol='TEST.N0000')
    assert res.extraction_status == 'needs_review'
    assert [i.code for i in res.validation_issues] == ['scanned_pdf_unsupported']


def test_unit_detection_variants_and_anchor_agreement() -> None:
    assert parse_header_unit('(all amounts are in Sri Lanka Rupees thousands)') == (1000, 'Sri Lanka Rupees thousands')
    assert parse_header_unit("Rs. '000") == (1000, "Rs. '000")
    assert parse_header_unit('Amounts in Rs. Mn') == (1000000, 'Rs. Mn')
    assert parse_header_unit('(in Rupees millions)') == (1000000, 'Rupees millions')
    assert parse_header_unit('All amounts in Sri Lanka Rupees') == (1, 'All amounts in Sri Lanka Rupees')

    mult_ok, source_ok, anchor_ok, mismatch_ok = verify_units_with_anchors(
        header_multiplier=1000,
        header_label='Sri Lanka Rupees thousands',
        net_profit=9_186_092.0,
        total_equity=99_206_489.0,
        total_assets=280_417_244.0,
        eps=1.0,
        shares_outstanding=9_200_334_994.0,
        market_cap=434_255_811_716.8,
        last_price=47.2,
    )
    assert mult_ok == 1000
    assert source_ok == 'extracted'
    assert anchor_ok.status == 'detected'
    assert anchor_ok.multiplier == 1000
    assert mismatch_ok is False

    _, _, anchor_bad, mismatch_bad = verify_units_with_anchors(
        header_multiplier=1000000,
        header_label='Rs. Mn',
        net_profit=9_186_092.0,
        total_equity=99_206_489.0,
        total_assets=280_417_244.0,
        eps=1.0,
        shares_outstanding=9_200_334_994.0,
        market_cap=434_255_811_716.8,
        last_price=47.2,
    )
    assert anchor_bad.multiplier == 1000
    assert mismatch_bad is True


@_SKIP_NO_GOLDEN_PDF
def test_section_keyed_duplicate_labels_remain_distinct() -> None:
    comp = CompanyRecord(
        symbol='DIAL.N0000',
        name='DIALOG AXIATA PLC',
        sector='Telecommunication Services',
        market_cap=434_255_811_716.8,
        quantity_issued=9_200_334_994.0,
    )
    res = extract_pdf(GOLDEN_PDF, company=comp, fiscal_year_hint=2026, period_hint='Q1')
    assert res.group_current['non_current_borrowings'] == 21_601_680_000.0
    assert res.group_current['current_borrowings'] == 41_448_754_000.0
    assert res.group_current['non_current_contract_liabilities'] == 7_615_379_000.0
    assert res.group_current['current_contract_liabilities'] == 6_162_913_000.0
    assert res.group_current['non_current_other_financial_assets'] == 3_624_326_000.0
    assert res.group_current['current_other_financial_assets'] == 8_634_127_000.0
    assert res.group_current['non_current_lease_liabilities'] == 9_877_274_000.0
    assert res.group_current['current_lease_liabilities'] == 1_905_711_000.0
    assert res.group_current['non_current_other_financial_liabilities'] == 300_253_000.0
    assert res.group_current['current_other_financial_liabilities'] == 4_253_426_000.0


@_SKIP_NO_GOLDEN_PDF
def test_column_resolution_period_pairing_and_group_company_isolation() -> None:
    comp = CompanyRecord(
        symbol='DIAL.N0000',
        name='DIALOG AXIATA PLC',
        sector='Telecommunication Services',
        market_cap=434_255_811_716.8,
        quantity_issued=9_200_334_994.0,
    )
    res = extract_pdf(GOLDEN_PDF, company=comp, fiscal_year_hint=2026, period_hint='Q1')
    assert res.group_comparative['total_assets'] == 275_475_186_000.0
    assert res.group_comparative['revenue'] == 43_293_951_000.0
    assert res.company_current['total_assets'] == 239_904_302_000.0
    assert res.group_current['total_assets'] != res.company_current['total_assets']

    imbalanced_company = dict(res.company_current)
    imbalanced_company['total_assets'] = 999_000_000_000.0
    issues, _ = run_validation_suite(
        group_current=res.group_current,
        group_comparative=res.group_comparative,
        company_current=imbalanced_company,
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=9_200_334_994.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert [i.code for i in issues] == ['company_balance_sheet_imbalance']


def test_cash_flow_validator_fx_and_overdraft_reconciliation() -> None:
    base_group = {
        'total_assets': 280_417_244_000.0,
        'total_equity': 99_206_489_000.0,
        'total_liabilities': 181_210_755_000.0,
        'revenue': 47_292_196_000.0,
        'profit_for_period': 9_187_074_000.0,
        'profit_attributable_owners': 9_186_092_000.0,
        'profit_attributable_nci': 982_000.0,
        'eps_basic': 1.0,
        'operating_cash_flow': 19_818_356_000.0,
        'opening_cash': 3_245_397_000.0,
        'net_increase_in_cash': 7_860_770_000.0,
        'fx_effect_on_cash': 170_768_000.0,
        'cash_at_end_per_cash_flow_statement': 11_276_935_000.0,
        'balance_sheet_cash': 18_940_082_000.0,
    }
    no_od_issues, _ = run_validation_suite(
        group_current=base_group,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=9_200_334_994.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert no_od_issues == []

    with_od = {**base_group, 'bank_overdrafts': 7_663_147_000.0}
    with_od_issues, _ = run_validation_suite(
        group_current=with_od,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=9_200_334_994.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert with_od_issues == []

    broken_fx = {**with_od, 'fx_effect_on_cash': 0.0}
    broken_issues, _ = run_validation_suite(
        group_current=broken_fx,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=9_200_334_994.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert 'cash_flow_reconciliation_mismatch' in [i.code for i in broken_issues]


@_SKIP_NO_GOLDEN_PDF
def test_eps_ignores_net_assets_per_share_and_checks_consistency() -> None:
    comp = CompanyRecord(
        symbol='DIAL.N0000',
        name='DIALOG AXIATA PLC',
        sector='Telecommunication Services',
        market_cap=434_255_811_716.8,
        quantity_issued=9_200_334_994.0,
    )
    res = extract_pdf(GOLDEN_PDF, company=comp, fiscal_year_hint=2026, period_hint='Q1')
    assert res.group_current['eps_basic'] == 1.0
    assert res.group_current['eps_basic'] != 10.78

    bad_eps = {**res.group_current, 'eps_basic': 10.78}
    issues, _ = run_validation_suite(
        group_current=bad_eps,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=9_200_334_994.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert 'eps_consistency_mismatch' in [i.code for i in issues]


@_SKIP_NO_GOLDEN_PDF
def test_provenance_tracks_page_index_printed_label_line_and_bbox() -> None:
    comp = CompanyRecord(
        symbol='DIAL.N0000',
        name='DIALOG AXIATA PLC',
        sector='Telecommunication Services',
        market_cap=434_255_811_716.8,
        quantity_issued=9_200_334_994.0,
    )
    res = extract_pdf(GOLDEN_PDF, company=comp, fiscal_year_hint=2026, period_hint='Q1')
    ta_prov = res.provenance['group.current.total_assets']
    eps_prov = res.provenance['group.current.eps_basic']
    cf_prov = res.provenance['group.current.operating_cash_flow']

    assert ta_prov.page_index == 3 and ta_prov.printed_page_label == '2'
    assert 'Total assets' in ta_prov.source_line_text and '280,417,244' in ta_prov.source_line_text
    assert len(ta_prov.bbox) == 4 and ta_prov.bbox[2] > ta_prov.bbox[0]

    assert eps_prov.page_index == 4 and eps_prov.printed_page_label == '3'
    assert '1.00' in eps_prov.source_line_text

    assert cf_prov.page_index == 7 and cf_prov.printed_page_label == '6'
    assert '19,818,356' in cf_prov.source_line_text


def test_no_deprecated_fitz_import_in_server_or_tests() -> None:
    hits = []
    for folder in ('server', 'tests'):
        for pyfile in Path(folder).rglob('*.py'):
            txt = pyfile.read_text(encoding='utf-8')
            for idx, line in enumerate(txt.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith('import fitz') or stripped.startswith('from fitz'):
                    hits.append(f'{pyfile}:{idx}: {stripped}')
    assert hits == []


def test_validation_suite_catches_balance_attribution_comparative_qsum_and_missing_alias() -> None:
    prev_annual = ReportRecord(
        id='r-2025-ann',
        symbol='DIAL.N0000',
        fiscal_year=2025,
        period='Annual',
        level='Group',
        total_assets=200_000_000_000.0,
        total_equity=90_000_000_000.0,
        total_liabilities=110_000_000_000.0,
        status='valid',
        units_multiplier=1000,
        units_source='extracted',
    )
    curr_annual = ReportRecord(
        id='r-2026-ann',
        symbol='DIAL.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        revenue=100_000_000_000.0,
        net_profit=10_000_000_000.0,
        status='valid',
        units_multiplier=1000,
        units_source='extracted',
    )
    quarters = [
        ReportRecord(
            id=f'r-2026-{q}',
            symbol='DIAL.N0000',
            fiscal_year=2026,
            period=q,
            level='Group',
            revenue=20_000_000_000.0,
            net_profit=2_000_000_000.0,
            status='valid',
            units_multiplier=1000,
            units_source='extracted',
        )
        for q in ('Q2', 'Q3', 'Q4')
    ]

    issues, _ = run_validation_suite(
        group_current={
            'total_assets': 280_000_000_000.0,
            'total_equity': 90_000_000_000.0,
            'total_liabilities': 100_000_000_000.0,
            'revenue': 10_000_000_000.0,
            'profit_for_period': 5_000_000_000.0,
            'profit_attributable_owners': 4_000_000_000.0,
            'profit_attributable_nci': 100_000_000.0,
        },
        group_comparative={'total_assets': 275_000_000_000.0},
        company_current={},
        missing_required=['operating_cash_flow'],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        fiscal_year=2026,
        period='Q1',
        level='Group',
        stored_reports=[prev_annual, curr_annual, *quarters],
    )
    codes = {i.code for i in issues}
    assert 'alias_not_found' in codes
    assert 'balance_sheet_imbalance' in codes
    assert 'profit_attribution_mismatch' in codes
    assert 'comparative_mismatch' in codes
    assert 'q_sum_vs_annual_mismatch' in codes


def test_period_derivation_december_and_march_year_ends() -> None:
    dec_q1_hdr = 'Statement of comprehensive income\nFor the three months ended 31 March 2026'
    dec_notes = 'Read in conjunction with the audited financial statements for the year ended 31 December 2025.'
    dec_end = parse_period_end_date(dec_q1_hdr)
    assert dec_end == '2026-03-31'
    assert detect_months_covered_in_header(dec_q1_hdr) == 3
    dec_fye = detect_fiscal_year_end_month(fp_columns=[], fp_text='', notes_text=dec_notes)
    assert dec_fye == 12
    assert derive_fiscal_period(dec_end, 3, dec_fye, is_annual_filing=False) == (2026, 'Q1')
    assert derive_fiscal_period('2026-09-30', 3, 12, is_annual_filing=False) == (2026, 'Q3')
    assert derive_fiscal_period('2025-12-31', 12, 12, is_annual_filing=True) == (2025, 'Annual')

    mar_q4_hdr = 'CONSOLIDATED INCOME STATEMENT\nFor the three months ended 31st March 2026'
    mar_notes = 'Prepared in accordance with audited financial statements for the year ended 31 March 2025.'
    mar_end = parse_period_end_date(mar_q4_hdr)
    assert mar_end == '2026-03-31'
    assert detect_months_covered_in_header(mar_q4_hdr) == 3
    mar_fye = detect_fiscal_year_end_month(fp_columns=[], fp_text='', notes_text=mar_notes)
    assert mar_fye == 3
    assert derive_fiscal_period(mar_end, 3, mar_fye, is_annual_filing=False) == (2026, 'Q4')
    assert derive_fiscal_period(mar_end, 12, mar_fye, is_annual_filing=True) == (2026, 'Annual')
    assert derive_fiscal_period('2026-09-30', 3, 3, is_annual_filing=False) == (2027, 'Q2')
    assert derive_fiscal_period('2026-06-30', 3, 3, is_annual_filing=False) == (2027, 'Q1')
    assert derive_fiscal_period('2025-12-31', 3, 3, is_annual_filing=False) == (2026, 'Q3')


def test_period_column_ambiguous_flagged_when_3m_missing() -> None:
    issues, _ = run_validation_suite(
        group_current={
            'total_assets': 100_000_000_000.0,
            'total_equity': 40_000_000_000.0,
            'total_liabilities': 60_000_000_000.0,
            'revenue': 25_000_000_000.0,
            'profit_for_period': 3_000_000_000.0,
            'profit_attributable_owners': 3_000_000_000.0,
            'eps_basic': 1.5,
            'operating_cash_flow': 4_000_000_000.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=2_000_000_000.0,
        fiscal_year=2027,
        period='Q2',
        level='Group',
        months_covered=6,
        period_column_ambiguous=True,
    )
    assert 'period_column_ambiguous' in [i.code for i in issues]


def test_eps_5_percent_threshold_level_consistency_and_dual_class_shares() -> None:
    voting = CompanyRecord(
        symbol='HNB.N0000',
        name='HATTON NATIONAL BANK PLC',
        sector='Banks',
        market_cap=185_007_708_360.0,
    )
    non_voting = CompanyRecord(
        symbol='HNB.X0000',
        name='HATTON NATIONAL BANK PLC',
        sector='Banks',
        market_cap=40_137_392_572.5,
    )
    total_shares, breakdown = resolve_total_company_shares(
        company=voting,
        related_companies=[voting, non_voting],
        latest_prices_by_symbol={'HNB.N0000': 404.0, 'HNB.X0000': 344.5},
    )
    assert total_shares is not None
    assert len(breakdown) == 2
    assert 570_000_000 < total_shares < 580_000_000

    group_vals = {
        'total_assets': 100_000_000_000.0,
        'total_equity': 20_000_000_000.0,
        'total_liabilities': 80_000_000_000.0,
        'revenue': 10_000_000_000.0,
        'profit_for_period': 1_200_000_000.0,
        'profit_attributable_owners': 1_000_000_000.0,
        'eps_basic': 1.07,
        'operating_cash_flow': 1_500_000_000.0,
    }
    strict_issues, v_in = run_validation_suite(
        group_current=group_vals,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=1_000_000_000.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    assert 'eps_consistency_mismatch' in [i.code for i in strict_issues]
    assert v_in.eps_diff_pct is not None and v_in.eps_diff_pct > 5.0

    mixed_prov = {
        'group.current.profit_attributable_owners': ValueProvenance(
            field_name='profit_attributable_owners',
            value=1_000_000_000.0,
            raw_text='1,000,000',
            pdf_path='x.pdf',
            page_index=4,
            source_line_text='Owners 1,000,000',
            bbox=[100.0, 200.0, 150.0, 210.0],
            statement_type='comprehensive_income',
            period_role='company_current',
        ),
        'group.current.eps_basic': ValueProvenance(
            field_name='eps_basic',
            value=1.0,
            raw_text='1.00',
            pdf_path='x.pdf',
            page_index=4,
            source_line_text='Basic 1.00',
            bbox=[100.0, 220.0, 150.0, 230.0],
            statement_type='comprehensive_income',
            period_role='group_current',
        ),
    }
    lvl_issues, _ = run_validation_suite(
        group_current={**group_vals, 'eps_basic': 1.0},
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=1_000_000_000.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
        provenance=mixed_prov,
    )
    assert 'level_mismatch' in [i.code for i in lvl_issues]


def test_retained_earnings_and_quarter_comparative_fp_month_and_to_header() -> None:
    assert parse_period_end_date("Consolidated Unaudited 3 months to 30.09.26 Rs.'000") == '2026-09-30'

    stored_ann = ReportRecord(
        id='ann-2026',
        symbol='LOLC.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        total_assets=2_320_958_648_000.0,
        total_equity=654_627_362_000.0,
        total_liabilities=1_666_331_286_000.0,
        status='valid',
    )
    issues, _ = run_validation_suite(
        group_current={
            'total_assets': 2_529_414_298_000.0,
            'total_equity': 683_712_058_000.0,
            'total_liabilities': 1_845_702_240_000.0,
            'stated_capital': 475_200_000.0,
            'reserves': 146_089_986_000.0,
            'retained_earnings': 260_000_000_000.0,
            'non_controlling_interest': 277_146_872_000.0,
            'revenue': 127_459_778_000.0,
            'profit_for_period': 7_042_639_000.0,
            'profit_attributable_owners': 8_883_832_000.0,
            'profit_attributable_nci': -1_841_193_000.0,
            'eps_basic': 18.69,
            'operating_cash_flow': -10_115_284_000.0,
        },
        group_comparative={'total_assets': 2_132_059_839_000.0},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=474_620_134.0,
        fiscal_year=2027,
        period='Q2',
        level='Group',
        stored_reports=[stored_ann],
        comparative_fp_month=9,
        fye_month=3,
    )
    assert issues == []
