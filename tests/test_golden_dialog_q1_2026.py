import json
from pathlib import Path
import pytest
from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.db.prices import upsert_prices_bulk
from server.db.provenance import get_report_provenance
from server.extraction.pipeline import extract_and_save_pdf, extract_pdf
from server.models import CompanyRecord, PriceBar
from server.services.pdf_library import resolve_library_pdf_path

GOLDEN_PATH = Path(__file__).parent / 'golden' / 'dialog_q1_2026.json'


def test_golden_dialog_q1_2026_exact_fields_and_provenance() -> None:
    golden = json.loads(GOLDEN_PATH.read_text(encoding='utf-8'))
    try:
        pdf_path = resolve_library_pdf_path(golden['pdf_sha256'], golden.get('pdf_path'))
    except FileNotFoundError:
        pytest.skip('Local golden PDF not available in CI')
    mult = int(golden['unit_multiplier'])
    per_share = set(golden['per_share_fields'])

    company = CompanyRecord(
        symbol=golden['symbol'],
        name=golden['company_name'],
        sector='Telecommunication Services',
        market_cap=434_255_811_716.8,
        quantity_issued=float(golden['shares_outstanding']),
        is_sp_sl20=1,
    )
    prices = [
        PriceBar(symbol=golden['symbol'], date='2026-05-14', close=47.2, volume=100000.0, turnover=4720000.0)
    ]

    result = extract_pdf(
        pdf_path,
        company=company,
        prices=prices,
        symbol=golden['symbol'],
        fiscal_year_hint=golden['fiscal_year'],
        period_hint=golden['period'],
    )

    assert result.extraction_status == 'auto_verified'
    assert result.validation_issues == []
    assert result.unit_multiplier == mult
    assert result.unit_source == 'extracted'
    assert result.period_end_date == '2026-03-31'
    assert result.months_covered == 3
    assert result.fiscal_year_end_month == 12
    assert result.fiscal_year == 2026
    assert result.period == 'Q1'
    assert result.validator_inputs is not None
    assert result.validator_inputs.eps_diff_pct is not None and result.validator_inputs.eps_diff_pct < 1.0
    assert result.located.financial_position == [golden['pages']['financial_position']]
    assert result.located.comprehensive_income == [golden['pages']['comprehensive_income']]
    assert result.located.cash_flows == [golden['pages']['cash_flows']]

    for stmt_key, page_num in golden['pages'].items():
        assert result.located.printed_labels.get(page_num) == golden['printed_labels'][stmt_key]

    for field, raw_val in golden['group_current_thousands'].items():
        expected = float(raw_val) if field in per_share else float(raw_val * mult)
        assert result.group_current.get(field) == expected, f'group_current.{field}'
        prov = result.provenance.get(f'group.current.{field}')
        assert prov is not None, f'missing provenance for group.current.{field}'
        assert prov.pdf_path == pdf_path
        assert prov.page_index == golden['pages'][prov.statement_type]
        assert prov.printed_page_label == golden['printed_labels'][prov.statement_type]
        assert prov.source_line_text.strip() != ''
        assert len(prov.bbox) == 4
        assert prov.method == 'rule'
        assert prov.confidence >= 0.92

    for field, raw_val in golden['group_comparative_thousands'].items():
        expected = float(raw_val) if field in per_share else float(raw_val * mult)
        assert result.group_comparative.get(field) == expected, f'group_comparative.{field}'

    for field, raw_val in golden['company_current_thousands'].items():
        expected = float(raw_val) if field in per_share else float(raw_val * mult)
        assert result.company_current.get(field) == expected, f'company_current.{field}'

    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        upsert_company(company)
        upsert_prices_bulk(prices)
        saved_res, saved_report = extract_and_save_pdf(
            pdf_path,
            company=company,
            prices=prices,
            fiscal_year_hint=golden['fiscal_year'],
            period_hint=golden['period'],
            recompute=False,
        )
        assert saved_res.extraction_status == 'auto_verified'
        assert saved_report is not None
        assert saved_report.status == 'valid'
        assert saved_report.extraction_status == 'auto_verified'
        assert saved_report.profile_used == 'general'
        stored_prov = get_report_provenance(saved_report.id)
        assert len(stored_prov) == len(saved_res.provenance)
        assert all(p['method'] == 'rule' and len(p['bbox']) == 4 for p in stored_prov)
    finally:
        db.close()
        set_db_for_tests(None)
