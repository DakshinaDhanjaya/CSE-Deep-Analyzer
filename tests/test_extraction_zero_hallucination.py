from __future__ import annotations

from pathlib import Path
from typing import Dict, List
from unittest.mock import patch

import pymupdf

from server.extraction.key_pool import select_ordered_keys
from server.extraction.locate import locate_secondary_pages
from server.extraction.secondary import extract_secondary_fields_deterministic
from server.extraction.term_library import is_non_review_noise_label
from server.extraction.tier3_ai import Tier3ExtractedField, Tier3ExtractionPayload
from server.extraction.tier3_verifier import strip_ungrounded_secondary_fields, verify_and_persist_tier3
from server.models import CompanyRecord, ReportRecord
from server.services.longitudinal import compute_longitudinal_profile
from server.services.recompute import _merge_dual_class_reports


def _rep(symbol: str, fy: int, period: str, status: str = 'valid', level: str = 'Group', div: float | None = None, dps: float | None = None, sh: float = 100.0) -> ReportRecord:
    return ReportRecord(
        symbol=symbol,
        fiscal_year=fy,
        period=period,
        level=level,
        status=status,
        period_end_date=f'{fy}-03-31',
        revenue=1000.0,
        gross_profit=400.0,
        ebit=200.0,
        net_profit=150.0,
        operating_cash_flow=180.0,
        free_cash_flow=140.0,
        total_equity=1000.0,
        total_assets=2000.0,
        shares_outstanding=sh,
        dividends_paid=div,
        dividends_per_share=dps,
    )


def test_dual_class_sibling_merge_preserves_fresher_x_reports() -> None:
    x_own = [
        _rep('CINS.X0000', 2025, 'Annual'),
        _rep('CINS.X0000', 2026, 'Q1'),
        _rep('CINS.X0000', 2026, 'Q2'),
        _rep('CINS.X0000', 2026, 'Q3'),
    ]
    n_sib = [
        _rep('CINS.N0000', 2021, 'Annual'),
        _rep('CINS.N0000', 2022, 'Annual'),
    ]
    merged = _merge_dual_class_reports(x_own, n_sib)
    keys = {(r.fiscal_year, r.period, r.symbol) for r in merged}
    # Keeps ALL of X0000's fresh 2025-2026 filings and inherits only missing 2021-2022 from N0000
    assert (2025, 'Annual', 'CINS.X0000') in keys
    assert (2026, 'Q3', 'CINS.X0000') in keys
    assert (2021, 'Annual', 'CINS.N0000') in keys
    assert len(merged) == 6


def test_negative_dividends_paid_count_in_longitudinal_and_aristocrat() -> None:
    reps = [
        _rep('TEST.N0000', 2021 + i, 'Annual', div=-50.0)
        for i in range(5)
    ]
    prof = compute_longitudinal_profile(reps, sector_model='capital_goods_general')
    assert prof['dividend_years_paid_5y'] == '5/5'
    assert prof['dividend_aristocrat'] is True
    assert prof['payout_ratio_5y_avg'] is not None and prof['payout_ratio_5y_avg'] > 0
    assert prof['fcf_div_coverage_5y'] is not None and prof['fcf_div_coverage_5y'] >= 2.0
    assert 'Dividend Aristocrat (5Y)' in prof['green_flags']


def test_alias_noise_suppression_for_cf_memo_lines() -> None:
    assert is_non_review_noise_label('Operating profit before working capital changes', statement_type='cash_flows') is True
    assert is_non_review_noise_label('Income tax paid', statement_type='cash_flows') is True
    assert is_non_review_noise_label('Interest paid', statement_type='cash_flows') is True
    assert is_non_review_noise_label('Trade and other payables', statement_type='cash_flows') is True


def test_locate_secondary_pages_and_deterministic_extraction(tmp_path: Path) -> None:
    pdf_file = tmp_path / 'sample_ar.pdf'
    doc = pymupdf.open()
    # Page 1: Highlights
    p1 = doc.new_page()
    p1.insert_text((50, 80), 'Financial Highlights\nDividend per share - Rs 12.50\n')
    # Page 2: SOCE
    p2 = doc.new_page()
    p2.insert_text((50, 80), "Statement of Changes in Equity\nRs. '000\nDividends paid (7,500,000)\n")
    # Page 3: Stated Capital
    p3 = doc.new_page()
    p3.insert_text((50, 80), 'Note 24 - Stated Capital\nNumber of ordinary shares in issue 598,615,120\n')
    doc.save(str(pdf_file))
    doc.close()

    sec = locate_secondary_pages(str(pdf_file))
    assert 1 in sec['highlights']
    assert 2 in sec['soce']
    assert 3 in sec['shares']

    found, _ = extract_secondary_fields_deterministic(
        str(pdf_file),
        unit_multiplier=1000,
        existing_values={'dividends_paid': None, 'dividends_per_share': None, 'shares_outstanding': None},
        reference_shares=600_000_000.0,
    )
    assert found['dividends_paid'] == 7_500_000_000.0
    assert found['dividends_per_share'] == 12.5
    assert found['shares_outstanding'] == 598_615_120.0


def test_full_schema_verbatim_grounding_strips_hallucinated_secondary_fields() -> None:
    payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        fields={
            'revenue': Tier3ExtractedField(value=1000.0, raw_verbatim='1,000', label_verbatim='Revenue', page=1),
            'dividends_paid': Tier3ExtractedField(value=99999.0, raw_verbatim='99,999', label_verbatim='Dividends paid', page=2),
            'capex': Tier3ExtractedField(value=250.0, raw_verbatim='250', label_verbatim='Purchase of PPE', page=2),
        },
    )
    page_texts = {
        1: 'Revenue 1,000\n',
        2: 'Cash flows\nPurchase of PPE 250\n',
    }
    stripped = strip_ungrounded_secondary_fields(payload, page_texts, is_image_only=False)
    assert any(s.startswith('dividends_paid:') for s in stripped)
    assert 'dividends_paid' not in payload.fields
    assert 'capex' in payload.fields
    assert 'revenue' in payload.fields


def test_one_shot_accounting_self_repair_runs_once_and_fails_closed(tmp_path: Path) -> None:
    pdf_file = tmp_path / 'repair.pdf'
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 80), 'Revenue 1,000\nProfit for the period 100\nTotal Assets 2,000\nTotal Equity 900\nTotal Liabilities 1,100\nOperating Cash Flow 120\nEPS 1.00\n')
    doc.save(str(pdf_file))
    doc.close()

    bad_payload = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=12,
        fields={
            'revenue': Tier3ExtractedField(value=1000.0, raw_verbatim='1,000', page=1),
            'net_profit': Tier3ExtractedField(value=100.0, raw_verbatim='100', page=1),
            'total_assets': Tier3ExtractedField(value=2000.0, raw_verbatim='2,000', page=1),
            'total_equity': Tier3ExtractedField(value=500.0, raw_verbatim='500', page=1),  # imbalance
            'total_liabilities': Tier3ExtractedField(value=1100.0, raw_verbatim='1,100', page=1),
            'operating_cash_flow': Tier3ExtractedField(value=120.0, raw_verbatim='120', page=1),
            'eps_basic': Tier3ExtractedField(value=1.0, raw_verbatim='1.00', page=1),
        },
    )
    page_texts = {
        1: 'Revenue 1,000\nProfit for the period 100\nTotal Assets 2,000\nTotal Equity 500\nTotal Liabilities 1,100\nOperating Cash Flow 120\nEPS 1.00\n',
    }
    company = CompanyRecord(symbol='REPR.N0000', name='Repair PLC', sector='Manufacturing', quantity_issued=100_000.0)
    with patch('server.extraction.tier3_verifier.repair_accounting_mismatch', return_value=(None, {'error': 'mock_fail'})) as mock_rep:
        ok, msg, _ = verify_and_persist_tier3(
            pdf_path=str(pdf_file),
            company=company,
            fiscal_year=2025,
            period='Annual',
            payload=bad_payload,
            meta={'context': {'page_texts': page_texts, 'combined_text': page_texts[1], 'pages': [1]}, 'provider': 'mock'},
        )
    assert ok is False
    assert mock_rep.call_count == 1
    assert 'ai_gate_failed' in msg


def test_scanned_pdf_routing_skips_text_only_providers(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / 'keypool.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    from server.db.connection import close_db, get_db
    close_db()
    db = get_db()
    db.execute(
        """
        INSERT INTO api_key_pool (provider, label, api_key, model, enabled, priority, daily_request_limit, rpm_limit, requests_today, tokens_today, last_status, usage_date, created_at)
        VALUES ('groq', 'Groq #1', 'gsk_test123', 'openai/gpt-oss-120b', 1, 1, 1000, 30, 0, 0, 'ready', '2026-12-25', '2026-12-25T00:00:00Z')
        """
    )
    db.execute(
        """
        INSERT INTO api_key_pool (provider, label, api_key, model, enabled, priority, daily_request_limit, rpm_limit, requests_today, tokens_today, last_status, usage_date, created_at)
        VALUES ('gemini', 'Gemini #1', 'AIza_test456', 'gemini-2.5-flash-lite', 1, 2, 1000, 10, 0, 0, 'ready', '2026-12-25', '2026-12-25T00:00:00Z')
        """
    )
    db.commit()

    scanned_keys = select_ordered_keys(is_image_only=True)
    assert all(k['provider'] != 'groq' for k in scanned_keys)
    assert any(k['provider'] == 'gemini' for k in scanned_keys)
    close_db()
