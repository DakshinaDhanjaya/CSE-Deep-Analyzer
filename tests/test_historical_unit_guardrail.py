from server.db.connection import create_database, set_db_for_tests
from server.db.reports import list_reports_by_symbol, upsert_report
from server.extraction.units import apply_historical_unit_scale_guardrail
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
