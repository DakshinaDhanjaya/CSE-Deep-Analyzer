import json
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.db.provenance import get_report_provenance
from server.db.reports import get_report_by_id, report_trust_rank, upsert_report
from server.extraction.models import ExtractionResult, LocatedStatements, PdfClassification, ValidationIssue
from server.extraction.pipeline import extract_and_save_pdf
from server.extraction.tier3_ai import Tier3ExtractionPayload
from server.extraction.tier3_verifier import verify_and_persist_tier3
from server.models import CompanyRecord
from server.services.tier3_backfill import (
    get_verification_summary,
    select_priority_needs_review_candidates,
)


@pytest.fixture()
def memory_db():
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def test_upsert_report_trust_rank_protection(memory_db):
    assert report_trust_rank(units_source='manual', extraction_status='needs_review') == 4
    assert report_trust_rank(extraction_status='auto_verified', extraction_checks_json='[{"code":"tier3_extraction_method"}]') == 3
    assert report_trust_rank(extraction_status='auto_verified', extraction_checks_json='[{"code":"tier2_extraction_method"}]') == 2
    assert report_trust_rank(extraction_status='auto_verified', extraction_checks_json='[]') == 1
    assert report_trust_rank(extraction_status='needs_review') == 0

    ai_rep, _ = upsert_report({
        'id': 'TRUST_AI_1',
        'symbol': 'TRST.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 500.0,
        'net_profit': 100.0,
        'status': 'valid',
        'extraction_status': 'auto_verified',
        'units_source': 'extracted',
        'extraction_checks_json': json.dumps([{'code': 'tier3_extraction_method', 'severity': 'warning', 'message': 'extraction_method=ai_math_verified'}]),
    })
    assert ai_rep.revenue == 500.0

    # Local rule re-run must NOT overwrite AI-Verified row
    after_rule, _ = upsert_report({
        'symbol': 'TRST.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 123.0,
        'status': 'needs_review',
        'extraction_status': 'needs_review',
        'units_source': 'extracted',
    })
    assert after_rule.revenue == 500.0
    assert after_rule.extraction_status == 'auto_verified'

    # Manual edit MUST succeed and take highest trust rank
    after_manual, _ = upsert_report({
        'symbol': 'TRST.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 555.0,
        'status': 'valid',
        'extraction_status': 'auto_verified',
        'units_source': 'manual',
    })
    assert after_manual.revenue == 555.0
    assert after_manual.units_source == 'manual'

    # AI-Verified must NOT overwrite manual row without force_overwrite=True
    after_ai_retry, _ = upsert_report({
        'symbol': 'TRST.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 999.0,
        'status': 'valid',
        'extraction_status': 'auto_verified',
        'units_source': 'extracted',
        'extraction_checks_json': json.dumps([{'code': 'tier3_extraction_method', 'severity': 'warning', 'message': 'extraction_method=ai_math_verified'}]),
    })
    assert after_ai_retry.revenue == 555.0
    assert after_ai_retry.units_source == 'manual'


def test_extract_and_save_pdf_persists_needs_review_stub_when_no_payload(memory_db):
    comp = CompanyRecord(symbol='STUB.N0000', name='Stub PLC', sector='Materials')
    upsert_company(comp)

    empty_res = ExtractionResult(
        pdf_path=r'data\pdfs\STUB.N0000\FY2025\stub_q3.pdf',
        classification=PdfClassification(
            pdf_path=r'data\pdfs\STUB.N0000\FY2025\stub_q3.pdf',
            page_count=1,
            has_text_layer=True,
            text_pages=1,
            scanned_pages=0,
        ),
        located=LocatedStatements(),
        symbol='STUB.N0000',
        fiscal_year=2025,
        period='Q3',
        extraction_status='needs_review',
        validation_issues=[ValidationIssue(code='statement_not_found', severity='error', message='No income statement found')],
        report_payload=None,
    )
    with patch('server.extraction.pipeline.extract_pdf', return_value=empty_res):
        _, saved = extract_and_save_pdf(
            r'data\pdfs\STUB.N0000\FY2025\stub_q3.pdf',
            company=comp,
            fiscal_year_hint=2025,
            period_hint='Q3',
            recompute=False,
        )
    assert saved is not None
    assert saved.extraction_status == 'needs_review'
    assert saved.pdf_path == r'data\pdfs\STUB.N0000\FY2025\stub_q3.pdf'
    assert 'statement_not_found' in (saved.extraction_checks_json or '')


def test_post_financials_preserves_omitted_extended_columns_and_skips_manual_in_ai_queue(memory_db):
    upsert_company(CompanyRecord(symbol='MANU.N0000', name='Manual PLC', sector='Banks'))
    upsert_report({
        'id': 'MANU_2025_ANN',
        'symbol': 'MANU.N0000',
        'fiscal_year': 2025,
        'period': 'Annual',
        'level': 'Group',
        'revenue': 1000.0,
        'cost_of_sales': 400.0,
        'total_debt': 250.0,
        'dividends_paid': 50.0,
        'pdf_path': 'data/pdfs/MANU.N0000/2025_Annual.pdf',
        'status': 'needs_review',
        'extraction_status': 'needs_review',
        'units_source': 'extracted',
    })

    client = TestClient(create_app())
    res = client.post('/api/financials', json={
        '_id': 'MANU_2025_ANN',
        'company_symbol': 'MANU.N0000',
        'fiscal_year': 2025,
        'period_type': 'Annual',
        'reporting_level': 'Group',
        'total_revenue': 1200.0,
        'units_multiplier': 1,
        'needs_review': True,
    })
    assert res.status_code == 200
    saved = get_report_by_id('MANU_2025_ANN')
    assert saved is not None
    assert saved.revenue == 1200.0
    assert saved.cost_of_sales == 400.0
    assert saved.total_debt == 250.0
    assert saved.dividends_paid == 50.0
    assert saved.units_source == 'manual'
    assert saved.extraction_status == 'needs_review'

    # AI recovery queue MUST skip units_source == 'manual'
    q = select_priority_needs_review_candidates(limit=50, retry_failed=True, target='symbol', symbol='MANU.N0000')
    assert q == []


def test_tier3_persists_derived_provenance_and_checks(memory_db):
    comp = CompanyRecord(
        symbol='PROV.N0000',
        name='Prov PLC',
        sector='Telecommunication Services',
        quantity_issued=100,
        market_cap=1000.0,
    )
    page_text = (
        'Group Revenue 100 Profit for the period 20 '
        'Total Assets 1000 Total Equity 400 Total Liabilities 600 '
        'Non-current liabilities 200 EPS 0.20 Operating cash flow 25'
    )
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1,
        period_months=3,
        cf_months=3,
        fields={
            'revenue': {'value': 100.0, 'raw_verbatim': '100', 'label_verbatim': 'Revenue', 'page': 0},
            'profit_for_period': {'value': 20.0, 'raw_verbatim': '20', 'label_verbatim': 'Profit for the period', 'page': 0},
            'net_profit': {'value': 20.0, 'raw_verbatim': '20', 'label_verbatim': 'Profit for the period', 'page': 0},
            'total_assets': {'value': 1000.0, 'raw_verbatim': '1000', 'label_verbatim': 'Total Assets', 'page': 0},
            'total_equity': {'value': 400.0, 'raw_verbatim': '400', 'label_verbatim': 'Total Equity', 'page': 0},
            'total_liabilities': {'value': 600.0, 'raw_verbatim': '600', 'label_verbatim': 'Total Liabilities', 'page': 0},
            'non_current_liabilities': {'value': 200.0, 'raw_verbatim': '200', 'label_verbatim': 'Non-current liabilities', 'page': 0},
            'eps_basic': {'value': 0.20, 'raw_verbatim': '0.20', 'label_verbatim': 'EPS', 'page': 0},
            'operating_cash_flow': {'value': 25.0, 'raw_verbatim': '25', 'label_verbatim': 'Operating cash flow', 'page': 0},
        },
    )
    meta = {
        'provider': 'gemini:gemini-3.1-flash-lite',
        'context': {'page_texts': {0: page_text}, 'combined_text': page_text, 'is_image_only': False},
        'is_image_only': False,
    }
    ok, msg, rep_id = verify_and_persist_tier3(
        pdf_path='dummy.pdf',
        company=comp,
        fiscal_year=2025,
        period='Q1',
        payload=payload,
        meta=meta,
        existing_report_id='PROV_2025_Q1',
        period_end_date='2025-06-30',
        fiscal_year_end_month=3,
    )
    assert ok is True, msg
    saved = get_report_by_id(rep_id or 'PROV_2025_Q1')
    assert saved is not None
    assert saved.current_liabilities == 400.0
    assert 'derived_component' in (saved.extraction_checks_json or '')
    prov_rows = get_report_provenance(saved.id)
    assert any(p['field_name'] == 'current_liabilities' and p['method'] == 'derived' for p in prov_rows)


def test_coverage_dedup_keeps_dual_class_and_mutually_exclusive_sub_buckets(memory_db):
    shared_pdf = 'data/pdfs/DUAL/2026_Q1.pdf'
    # Two distinct share classes sharing the same PDF
    for sym in ('DUAL.N0000', 'DUAL.X0000'):
        upsert_report({
            'symbol': sym,
            'fiscal_year': 2026,
            'period': 'Q1',
            'level': 'Group',
            'revenue': 100.0,
            'net_profit': 10.0,
            'total_assets': 500.0,
            'total_equity': 200.0,
            'total_liabilities': 300.0,
            'eps': 1.0,
            'operating_cash_flow': 15.0,
            'pdf_path': shared_pdf,
            'status': 'valid',
            'extraction_status': 'auto_verified',
        })
    # Overlapping partial & unverified rows
    upsert_report({
        'symbol': 'PART.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 100.0,
        'net_profit': 10.0,
        'total_assets': 500.0,
        'total_equity': 200.0,
        'total_liabilities': 300.0,
        'eps': 1.0,
        'pdf_path': 'data/pdfs/PART/2026_Q1.pdf',
        'status': 'needs_review',
        'extraction_status': 'needs_review',
        'extraction_checks_json': json.dumps([{'code': 'balance_sheet_imbalance', 'severity': 'error', 'message': 'diff'}]),
    })
    upsert_report({
        'symbol': 'UNV1.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'pdf_path': 'data/pdfs/UNV1/2026_Q1.pdf',
        'status': 'needs_review',
        'extraction_status': 'needs_review',
        'extraction_checks_json': json.dumps([
            {'code': 'statement_not_found', 'severity': 'error', 'message': 'missing'},
            {'code': 'tier3_gate_rejection', 'severity': 'warning', 'message': 'ai_gate_failed:missing_required|tier3_attempted:2026-01-01'},
        ]),
    })

    vs = get_verification_summary()
    assert vs['complete']['count'] == 2  # Both .N0000 and .X0000 preserved!
    assert sum(vs['complete']['methods'].values()) == vs['complete']['count']
    assert (
        vs['partial']['missing_1_2_fields']
        + vs['partial']['math_or_unit_only']
        + vs['partial']['other_partial']
    ) == vs['partial']['count']
    assert (
        vs['unverified']['scanned']
        + vs['unverified']['statement_not_found']
        + vs['unverified']['ai_gate_failed']
        + vs['unverified']['other']
    ) == vs['unverified']['count']
    assert 'reconciliation' in vs
