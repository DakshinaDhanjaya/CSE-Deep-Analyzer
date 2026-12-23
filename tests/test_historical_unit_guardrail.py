from server.db.connection import create_database, set_db_for_tests
from server.db.reports import list_reports_by_symbol, upsert_report
from server.extraction.units import apply_historical_unit_scale_guardrail
from server.extraction.validate import run_validation_suite
from server.models import ReportRecord


def test_historical_unit_scale_guardrail_promotes_1x_to_1000x():
    hist = [
        ReportRecord(
            id='h1',
            symbol='LIOC.N0000',
            fiscal_year=2026,
            period='Annual',
            level='Group',
            revenue=280_653_187_000.0,
            net_profit=10_562_551_000.0,
            total_assets=127_905_638_000.0,
            total_equity=92_041_302_000.0,
            total_liabilities=35_864_336_000.0,
            eps=19.84,
            status='valid',
            extraction_status='auto_verified',
            units_multiplier=1000,
        )
    ]
    incoming = {
        'revenue': 97_311_908.0,
        'net_profit': 962_513.0,
        'total_assets': 126_536_657.0,
        'total_equity': 91_868_783.0,
        'total_liabilities': 34_667_874.0,
        'eps': 1.81,
        'shares_outstanding': 528_264_792.0,
        'units_multiplier': 1,
        'units_source': 'extracted',
        'needs_unit_confirmation': 0,
    }
    out, new_mult, promoted = apply_historical_unit_scale_guardrail(incoming, hist, unit_multiplier=1)
    assert promoted is True
    assert new_mult == 1000
    assert out['units_multiplier'] == 1000
    assert out['units_source'] == 'auto'
    assert out['total_equity'] == 91_868_783_000.0
    assert out['total_assets'] == 126_536_657_000.0
    assert out['revenue'] == 97_311_908_000.0
    assert out['eps'] == 1.81
    assert out['shares_outstanding'] == 528_264_792.0


def test_historical_unit_scale_guardrail_skips_income_when_already_rupees():
    hist = [
        ReportRecord(
            id='s1',
            symbol='SIL.N0000',
            fiscal_year=2027,
            period='Q1',
            level='Group',
            revenue=913_686_000.0,
            net_profit=130_076_000.0,
            total_assets=1_993_040_000.0,
            total_equity=659_693_000.0,
            total_liabilities=1_333_347_000.0,
            status='valid',
            extraction_status='auto_verified',
            units_multiplier=1000,
        )
    ]
    incoming = {
        'revenue': 2_316_264_560.0,
        'net_profit': -294_584_119.0,
        'total_assets': 1_819_947.0,
        'total_equity': 573_044.0,
        'total_liabilities': 1_246_903.0,
        'units_multiplier': 1,
    }
    out, new_mult, promoted = apply_historical_unit_scale_guardrail(incoming, hist, unit_multiplier=1)
    assert promoted is True
    assert new_mult == 1000
    assert out['total_equity'] == 573_044_000.0
    assert out['revenue'] == 2_316_264_560.0
    assert out['net_profit'] == -294_584_119.0


def test_upsert_report_applies_historical_unit_guardrail(tmp_path):
    db = create_database(str(tmp_path / 'unit_guard.db'))
    set_db_for_tests(db)
    upsert_report(
        {
            'symbol': 'LIOC.N0000',
            'fiscal_year': 2026,
            'period': 'Annual',
            'level': 'Group',
            'revenue': 280_653_187_000.0,
            'net_profit': 10_562_551_000.0,
            'total_assets': 127_905_638_000.0,
            'total_equity': 92_041_302_000.0,
            'total_liabilities': 35_864_336_000.0,
            'eps': 19.84,
            'status': 'valid',
            'extraction_status': 'auto_verified',
            'units_multiplier': 1000,
        }
    )
    saved, _ = upsert_report(
        {
            'symbol': 'LIOC.N0000',
            'fiscal_year': 2027,
            'period': 'Q1',
            'level': 'Group',
            'revenue': 92_107_073.0,
            'net_profit': 1_527_296.0,
            'total_assets': 128_161_636.0,
            'total_equity': 93_568_598.0,
            'total_liabilities': 34_593_038.0,
            'eps': 2.87,
            'status': 'valid',
            'extraction_status': 'auto_verified',
            'units_multiplier': 1,
        }
    )
    assert saved.units_multiplier == 1000
    assert saved.total_equity == 93_568_598_000.0
    assert saved.eps == 2.87
    assert len(list_reports_by_symbol('LIOC.N0000')) == 2


def test_historical_unit_scale_guardrail_promotes_1x_to_1000000x():
    hist = [
        ReportRecord(
            id='a1',
            symbol='AGST.X0000',
            fiscal_year=2026,
            period='Annual',
            level='Group',
            revenue=10_500_000_000.0,
            net_profit=420_000_000.0,
            total_assets=15_540_000_000.0,
            total_equity=8_240_000_000.0,
            total_liabilities=7_300_000_000.0,
            status='valid',
            extraction_status='auto_verified',
            units_multiplier=1000,
        )
    ]
    incoming = {
        'revenue': 1_536.0,
        'net_profit': -55.41,
        'total_assets': 17_697.78,
        'total_equity': 8_380.41,
        'total_liabilities': 9_317.37,
        'eps': -0.11,
        'units_multiplier': 1,
        'units_source': 'extracted',
        'needs_unit_confirmation': 0,
    }
    out, new_mult, promoted = apply_historical_unit_scale_guardrail(incoming, hist, unit_multiplier=1)
    assert promoted is True
    assert new_mult == 1_000_000
    assert out['units_multiplier'] == 1_000_000
    assert out['total_assets'] == 17_697_780_000.0
    assert out['revenue'] == 1_536_000_000.0
    assert out['eps'] == -0.11


def test_validate_hard_guardrails_gp_assets_usd():
    issues, _ = run_validation_suite(
        group_current={
            'revenue': 15_812_034_000.0,
            'gross_profit': 26_616_655_000.0,
            'total_assets': 741.0,
            'total_equity': -20.0,
            'total_liabilities': 761.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=None,
        fiscal_year=2025,
        period='Q2',
        level='Group',
        is_financial=False,
        currency='USD',
    )
    codes = {i.code for i in issues if i.severity == 'error'}
    assert 'gross_profit_exceeds_revenue' in codes
    assert 'sign_and_range_sanity' in codes
    assert 'foreign_currency_usd' in codes

    fin_issues, _ = run_validation_suite(
        group_current={
            'revenue': 10_000_000_000.0,
            'gross_profit': 12_000_000_000.0,
            'total_assets': 50_000_000_000.0,
            'total_equity': 10_000_000_000.0,
            'total_liabilities': 40_000_000_000.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        fiscal_year=2025,
        period='Q2',
        level='Group',
        is_financial=True,
    )
    assert 'gross_profit_exceeds_revenue' not in {i.code for i in fin_issues}


def test_validate_hard_guardrails_q4_leak_and_scale_jump():
    stored = [
        ReportRecord(
            id='ann25',
            symbol='TEST.N0000',
            fiscal_year=2025,
            period='Annual',
            level='Group',
            revenue=10_000_000_000.0,
            net_profit=1_000_000_000.0,
            total_assets=20_000_000_000.0,
            total_equity=12_000_000_000.0,
            total_liabilities=8_000_000_000.0,
            status='valid',
            extraction_status='auto_verified',
            units_multiplier=1000,
        ),
        ReportRecord(
            id='ann24',
            symbol='TEST.N0000',
            fiscal_year=2024,
            period='Annual',
            level='Group',
            revenue=9_000_000_000.0,
            net_profit=900_000_000.0,
            total_assets=18_000_000_000.0,
            total_equity=11_000_000_000.0,
            total_liabilities=7_000_000_000.0,
            status='valid',
            extraction_status='auto_verified',
            units_multiplier=1000,
        ),
    ]
    q4_issues, _ = run_validation_suite(
        group_current={
            'revenue': 10_010_000_000.0,
            'profit_for_period': 1_002_000_000.0,
            'total_assets': 20_000_000_000.0,
            'total_equity': 12_000_000_000.0,
            'total_liabilities': 8_000_000_000.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        fiscal_year=2025,
        period='Q4',
        level='Group',
        stored_reports=stored,
    )
    assert 'q4_annual_leak' in {i.code for i in q4_issues if i.severity == 'error'}

    jump_issues, _ = run_validation_suite(
        group_current={
            'revenue': 10_000_000.0,
            'profit_for_period': 1_000_000.0,
            'total_assets': 20_000_000.0,
            'total_equity': 12_000_000.0,
            'total_liabilities': 8_000_000.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        fiscal_year=2026,
        period='Q1',
        level='Group',
        stored_reports=stored,
    )
    assert 'historical_scale_jump' in {i.code for i in jump_issues if i.severity == 'error'}
