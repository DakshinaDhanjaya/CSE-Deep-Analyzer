from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.extraction.tier3_ai import Tier3ExtractedField, Tier3ExtractionPayload, _build_extraction_prompt
from server.extraction.tier3_verifier import resolve_shares_outstanding_scale, verify_and_persist_tier3
from server.extraction.validate import run_validation_suite
from server.models import CompanyRecord


def _run_verifier_in_memory(company: CompanyRecord, payload: Tier3ExtractionPayload, fy: int, period: str):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        upsert_company(company)
        return verify_and_persist_tier3(
            pdf_path='',
            company=company,
            fiscal_year=fy,
            period=period,
            payload=payload,
            meta={'is_image_only': True, 'context': {'page_texts': {}, 'combined_text': ''}, '_repair_retried': True},
        )
    finally:
        set_db_for_tests(None)
        conn.close()


def test_rs_000_lioc_keeps_raw_shares_unscaled():
    co = CompanyRecord(symbol='LIOC.N0000', name='Lanka IOC PLC', sector='Energy', quantity_issued=532_465_705.0)
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        fields={
            'revenue': Tier3ExtractedField(value=263_568_721, raw_verbatim='263,568,721', page=0),
            'net_profit': Tier3ExtractedField(value=13_944_994, raw_verbatim='13,944,994', page=0),
            'eps_basic': Tier3ExtractedField(value=26.19, raw_verbatim='26.19', page=0),
            'shares_outstanding': Tier3ExtractedField(value=532_465_705, raw_verbatim='532,465,705', page=0),
            'total_assets': Tier3ExtractedField(value=100_000_000, raw_verbatim='100,000,000', page=0),
            'total_equity': Tier3ExtractedField(value=70_000_000, raw_verbatim='70,000,000', page=0),
            'total_liabilities': Tier3ExtractedField(value=30_000_000, raw_verbatim='30,000,000', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=15_000_000, raw_verbatim='15,000,000', page=0),
        },
    )
    ok, msg, rep_id = _run_verifier_in_memory(co, payload, 2024, 'Annual')
    assert ok is True, msg
    assert rep_id is not None


def test_rs_millions_sltl_keeps_raw_shares_unscaled():
    co = CompanyRecord(symbol='SLTL.N0000', name='Sri Lanka Telecom PLC', sector='Telecommunication Services', quantity_issued=1_804_860_000.0)
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1_000_000,
        period_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=29_479, raw_verbatim='29,479', page=0),
            'net_profit': Tier3ExtractedField(value=2_188, raw_verbatim='2,188', page=0),
            'eps_basic': Tier3ExtractedField(value=1.21, raw_verbatim='1.21', page=0),
            'shares_outstanding': Tier3ExtractedField(value=1_804_860_000, raw_verbatim='1,804,860,000', page=0),
            'total_assets': Tier3ExtractedField(value=250_000, raw_verbatim='250,000', page=0),
            'total_equity': Tier3ExtractedField(value=100_000, raw_verbatim='100,000', page=0),
            'total_liabilities': Tier3ExtractedField(value=150_000, raw_verbatim='150,000', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=6_000, raw_verbatim='6,000', page=0),
        },
    )
    ok, msg, rep_id = _run_verifier_in_memory(co, payload, 2025, 'Q3')
    assert ok is True, msg
    assert rep_id is not None


def test_shares_printed_in_thousands_scales_by_1000_when_verified():
    scaled, mult = resolve_shares_outstanding_scale(
        532_466.0,
        company_quantity_issued=532_465_705.0,
        attr_profit_scaled=13_944_994_000.0,
        eps_basic=26.19,
    )
    assert scaled == 532_466_000.0
    assert mult == 1000

    # Raw shares matching quantity_issued MUST remain unscaled (mult=1)
    unscaled, mult2 = resolve_shares_outstanding_scale(
        532_465_705.0,
        company_quantity_issued=532_465_705.0,
        attr_profit_scaled=13_944_994_000.0,
        eps_basic=26.19,
    )
    assert unscaled == 532_465_705.0
    assert mult2 == 1


def test_genuine_1000x_monetary_scale_error_still_blocked():
    # PARA-style: shares is accurate (1,000,280), EPS=0.79, but profit is off by 1000x
    co = CompanyRecord(symbol='PARA.N0000', name='Paragon PLC', sector='Commercial Services', quantity_issued=1_000_280.0)
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        fields={
            'revenue': Tier3ExtractedField(value=50_000, raw_verbatim='50,000', page=0),
            'net_profit': Tier3ExtractedField(value=794_954, raw_verbatim='794,954', page=0),  # 1000x too large!
            'eps_basic': Tier3ExtractedField(value=0.79, raw_verbatim='0.79', page=0),
            'shares_outstanding': Tier3ExtractedField(value=1_000_280, raw_verbatim='1,000,280', page=0),
            'total_assets': Tier3ExtractedField(value=1_000_000, raw_verbatim='1,000,000', page=0),
            'total_equity': Tier3ExtractedField(value=600_000, raw_verbatim='600,000', page=0),
            'total_liabilities': Tier3ExtractedField(value=400_000, raw_verbatim='400,000', page=0),
            'operating_cash_flow': Tier3ExtractedField(value=10_000, raw_verbatim='10,000', page=0),
        },
    )
    ok, msg, _ = _run_verifier_in_memory(co, payload, 2022, 'Annual')
    assert ok is False
    assert 'pre_split_eps_mismatch' in msg


def test_negative_revenue_allowed_only_for_financial_primary_dealers():
    base = {
        'total_assets': 50_000_000_000.0,
        'total_equity': 10_000_000_000.0,
        'total_liabilities': 40_000_000_000.0,
        'revenue': -73_606_000.0,
        'profit_for_period': -120_000_000.0,
        'eps_basic': -0.78,
        'operating_cash_flow': 500_000_000.0,
    }
    fin_issues, _ = run_validation_suite(
        group_current=base,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=153_600_000.0,
        fiscal_year=2022,
        period='Q2',
        level='Group',
        is_financial=True,
    )
    assert [i for i in fin_issues if i.severity == 'error'] == []
    assert any(i.severity == 'warning' and 'negative top-line' in i.message.lower() for i in fin_issues)

    op_issues, _ = run_validation_suite(
        group_current=base,
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=153_600_000.0,
        fiscal_year=2022,
        period='Q2',
        level='Group',
        is_financial=False,
    )
    assert any(i.severity == 'error' and 'Revenue cannot be negative' in i.message for i in op_issues)


def test_prompt_specifies_raw_shares_outstanding():
    prompt = _build_extraction_prompt('LIOC.N0000', 2024, 'Annual', 'text')
    assert 'EXACT raw count of ordinary shares' in prompt
