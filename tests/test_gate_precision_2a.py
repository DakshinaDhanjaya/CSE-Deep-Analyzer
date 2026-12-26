from server.extraction.tier3_ai import (
    Tier3ExtractedField,
    Tier3ExtractionPayload,
    _build_extraction_prompt,
)
from server.extraction.tier3_verifier import (
    _token_in_page_text,
    gate1_verbatim_grounding,
    gate4_group_first,
    verify_and_persist_tier3,
)
from server.extraction.validate import run_validation_suite
from server.models import CompanyRecord


def _base_primary(**overrides):
    data = {
        'total_assets': 21_232_330_000.0,
        'total_equity': 16_086_122_000.0,
        'total_liabilities': 5_146_208_000.0,
        'non_current_liabilities': 1_979_177_000.0,
        'current_liabilities': 2_851_269_000.0,
        'revenue': 10_000_000_000.0,
        'profit_for_period': 2_000_000_000.0,
        'profit_attributable_owners': 2_000_000_000.0,
        'eps_basic': 10.0,
        'operating_cash_flow': 1_500_000_000.0,
    }
    data.update(overrides)
    return data


def test_bs_third_liability_section_warns_when_balanced_but_rejects_imbalance():
    # TILE-style: TA == TE + TL, while TL > NCL + CL by 315.8M (held-for-sale liabilities)
    issues, _ = run_validation_suite(
        group_current=_base_primary(),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=200_000_000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
    )
    blocking = [i for i in issues if i.severity == 'error']
    assert blocking == []
    comp_warns = [i for i in issues if i.code == 'component_sum_mismatch' and i.severity == 'warning']
    assert len(comp_warns) == 1
    assert '3rd liability section' in comp_warns[0].message

    # Unbalanced BS MUST still fail with error
    bad_issues, _ = run_validation_suite(
        group_current=_base_primary(total_assets=22_000_000_000.0),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=200_000_000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
    )
    assert any(i.severity == 'error' and i.code == 'balance_sheet_imbalance' for i in bad_issues)

    # NCL + CL > TL MUST still fail with error even if BS balances
    over_issues, _ = run_validation_suite(
        group_current=_base_primary(non_current_liabilities=4_000_000_000.0, current_liabilities=2_851_269_000.0),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=200_000_000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
    )
    assert any(i.severity == 'error' and i.code == 'component_sum_mismatch' for i in over_issues)


def test_historical_pre_split_eps_warns_while_1000x_scale_error_blocks():
    # JKH-style FY2022 historical pre-split EPS (15.13) vs post-split current shares (~13.28x)
    jkh_primary = _base_primary(
        total_assets=600_000_000_000.0,
        total_equity=300_000_000_000.0,
        total_liabilities=300_000_000_000.0,
        non_current_liabilities=150_000_000_000.0,
        current_liabilities=150_000_000_000.0,
        profit_for_period=20_212_968_000.0,
        profit_attributable_owners=20_212_968_000.0,
        eps_basic=15.13,
    )
    issues, _ = run_validation_suite(
        group_current=jkh_primary,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=17_742_162_059.0,
        fiscal_year=2022,
        period='Annual',
        level='Group',
    )
    assert [i for i in issues if i.severity == 'error'] == []
    assert any(i.code == 'historical_pre_split_eps_note' and i.severity == 'warning' for i in issues)

    # Prefer report's own extracted shares_outstanding over post-split company shares
    jkh_with_rep_shares = _base_primary(
        **{
            **jkh_primary,
            'shares_outstanding': 1_336_000_000.0,
        }
    )
    issues_rep, _ = run_validation_suite(
        group_current=jkh_with_rep_shares,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=17_742_162_059.0,
        fiscal_year=2022,
        period='Annual',
        level='Group',
    )
    assert [i for i in issues_rep if i.severity == 'error'] == []
    assert not any(i.code == 'historical_pre_split_eps_note' for i in issues_rep)

    # PARA-style 1005.99x unit/scale mistake MUST stay strictly rejected
    para_primary = _base_primary(
        total_assets=50_000_000.0,
        total_equity=30_000_000.0,
        total_liabilities=20_000_000.0,
        non_current_liabilities=10_000_000.0,
        current_liabilities=10_000_000.0,
        profit_for_period=794_954.0,
        profit_attributable_owners=794_954.0,
        eps_basic=0.79,
    )
    bad_issues, _ = run_validation_suite(
        group_current=para_primary,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=1_000_280_000.0,  # ~1000x mismatch
        fiscal_year=2022,
        period='Annual',
        level='Group',
    )
    assert any(i.severity == 'error' and i.code == 'pre_split_eps_mismatch' for i in bad_issues)


def test_verbatim_negative_parens_unicode_minus_and_derived_total_liabilities():
    assert _token_in_page_text('-15.90', 'Basic loss per share ( 15.90 )')
    assert _token_in_page_text('−15.90', 'Basic loss per share (15.90)')
    assert _token_in_page_text('(4,382,655,103)', 'Loss for the year \u22124,382,655,103')
    assert not _token_in_page_text('(15.90)', 'Continuing (15.65) Discontinued (0.25)')

    # Derived total_liabilities accepted when NCL + CL are verbatim and sum matches <= 1%
    page_txt = (
        'Total Assets 10,000\n'
        'Total Equity 4,000\n'
        'Total non-current liabilities 2,175,946\n'
        'Total current liabilities 29,277,654\n'
        'Net Profit (4,382,655,103)\n'
        'Basic EPS (15.65)\n'
        'Operating cash flow 500\n'
    )
    payload_ok = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1,
        period_months=12,
        fields={
            'total_assets': Tier3ExtractedField(value=10000, raw_verbatim='10,000', page=0),
            'total_equity': Tier3ExtractedField(value=4000, raw_verbatim='4,000', page=0),
            'non_current_liabilities': Tier3ExtractedField(value=2175946, raw_verbatim='2,175,946', page=0),
            'current_liabilities': Tier3ExtractedField(value=29277654, raw_verbatim='29,277,654', page=0),
            'total_liabilities': Tier3ExtractedField(value=31453600, raw_verbatim='31,453,600', page=0),
            'net_profit': Tier3ExtractedField(value=-4382655103, raw_verbatim='-4,382,655,103', page=0),
            'eps_basic': Tier3ExtractedField(value=-15.65, raw_verbatim='(15.65)', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=500, raw_verbatim='500', page=0),
        },
    )
    assert gate1_verbatim_grounding(payload_ok, {0: page_txt}, False, sector_profile='manufacturing') is None

    # Hallucinated total_liabilities that matches NEITHER NCL+CL NOR Assets-Equity MUST still be rejected
    payload_bad = payload_ok.model_copy(deep=True)
    payload_bad.fields['total_liabilities'] = Tier3ExtractedField(value=99999999, raw_verbatim='99,999,999', page=0)
    err = gate1_verbatim_grounding(payload_bad, {0: page_txt}, False, sector_profile='manufacturing')
    assert err == 'verbatim_hallucination(total_liabilities:99,999,999)'


def test_gate4_group_first_ignores_prose_but_catches_real_consolidated_headers():
    co_payload = Tier3ExtractionPayload(reporting_level='Company', unit_multiplier=1000, period_months=3)

    # Prose mentions in standalone-only filings (FCT / AAF / SIGV / ABL / BLI style)
    standalone_prose = """
    --- PAGE 1 ---
    First Capital Treasuries PLC — A Janashakthi Group Company
    A Finance Company with a Golden Heritage — Muthoot Group Company
    Director of a company within CFLB Group which has significant influence.
    --- PAGE 3 ---
    STATEMENT OF FINANCIAL POSITION
    As at 30.06.2026 | 31.03.2026
    Total Assets 50,508,715
    Total Equity 10,000,000
    """
    assert gate4_group_first(co_payload, standalone_prose) is None

    # Real Consolidated Statement header MUST trigger
    consol_text = """
    --- PAGE 2 ---
    Consolidated Statement of Financial Position
    As at 31 March 2025
    Total Assets 100,000
    """
    assert gate4_group_first(co_payload, consol_text) == 'group_first_violation(Company_returned_when_Group_exists)'

    # Side-by-side Group / Company column headers on a statement page MUST trigger
    dual_col_text = """
    --- PAGE 4 ---
    STATEMENT OF FINANCIAL POSITION
    Group
    2025
    Company
    2025
    Total Assets 100,000 80,000
    """
    assert gate4_group_first(co_payload, dual_col_text) == 'group_first_violation(Company_returned_when_Group_exists)'


def test_tier3_prompt_and_unclipped_accounting_error(monkeypatch):
    prompt = _build_extraction_prompt('SHL.N0000', 2023, 'Annual', 'text')
    assert 'Loss per share' in prompt
    assert 'NEGATIVE' in prompt
    assert 'held for sale' in prompt
    assert 'Shareholders Funds' in prompt

    # Verify >200-char accounting error message is NOT clipped at 80 chars in verify_and_persist_tier3
    long_msg = 'Non-current + current liabilities (4,000,000,000) != total liabilities (5,146,208,000) ' + ('x' * 160)
    assert len(long_msg) > 200
    monkeypatch.setattr(
        'server.extraction.tier3_verifier.list_reports_by_symbol',
        lambda sym: [],
    )
    monkeypatch.setattr(
        'server.extraction.tier3_verifier.get_latest_price',
        lambda sym: None,
    )
    monkeypatch.setattr(
        'server.extraction.tier3_verifier.get_db',
        lambda: type('DummyDB', (), {'execute': lambda *a, **kw: type('C', (), {'fetchone': lambda self: None, 'fetchall': lambda self: []})()})(),
    )
    from server.extraction.models import ValidationIssue
    monkeypatch.setattr(
        'server.extraction.tier3_verifier.run_validation_suite',
        lambda **kw: ([ValidationIssue(code='component_sum_mismatch', severity='error', message=long_msg)], None),
    )
    monkeypatch.setattr(
        'server.extraction.tier3_verifier.verify_units_with_anchors',
        lambda **kw: (1000, None, None, False),
    )
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        fields={
            'revenue': Tier3ExtractedField(value=1000, raw_verbatim='1,000', page=0),
            'net_profit': Tier3ExtractedField(value=200, raw_verbatim='200', page=0),
            'eps_basic': Tier3ExtractedField(value=2.0, raw_verbatim='2.00', page=0),
            'total_assets': Tier3ExtractedField(value=5000, raw_verbatim='5,000', page=0),
            'total_equity': Tier3ExtractedField(value=3000, raw_verbatim='3,000', page=0),
            'total_liabilities': Tier3ExtractedField(value=2000, raw_verbatim='2,000', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=150, raw_verbatim='150', page=0),
        },
    )
    company = CompanyRecord(symbol='TST.N0000', name='Test PLC', sector='Capital Goods', quantity_issued=100_000)
    ok, err, _ = verify_and_persist_tier3(
        pdf_path='',
        company=company,
        fiscal_year=2025,
        period='Annual',
        payload=payload,
        meta={'is_image_only': True, 'context': {'page_texts': {}, 'combined_text': ''}, '_repair_retried': True},
    )
    assert ok is False
    assert long_msg in err
