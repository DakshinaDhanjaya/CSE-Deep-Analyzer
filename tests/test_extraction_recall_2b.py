import json
import pymupdf

from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.db.reports import upsert_report
from server.extraction.tier3_ai import (
    _build_extraction_prompt,
    _distribute_scanned_pages,
    _is_highlights_page,
    select_statement_pages,
)
from server.extraction.tier3_verifier import (
    is_investment_trust_or_holding,
    required_core_fields_for_company,
)
from server.models import CompanyRecord
from server.services import smart_recover


def test_highlights_trap_vs_real_statement_with_notes_footnote(tmp_path):
    # Real statement whose text stream puts the bottom "The notes to the Financial Statements" footnote near the top
    real_bs = (
        'Beruwala Resorts PLC | Annual Report 2023/2024\n'
        'The notes to the Financial Statements from pages 32 to 60 form an integral part\n'
        'STATEMENT OF FINANCIAL POSITION\n'
        'Non-current assets 1,200,000\n'
        'Current assets 800,000\n'
        'Total assets 2,000,000\n'
        'Total equity 1,500,000\n'
        'Total liabilities 500,000\n'
    ).lower()
    assert _is_highlights_page(real_bs) is False

    # Actual TOC & Financial Highlights traps MUST be rejected
    toc = 'Table of Contents\nStatement of Profit or Loss 28\nStatement of Financial Position 29\nStatement of Cash Flows 31'
    hl = 'Financial Highlights\nRevenue 1,000,000\nTotal Assets 2,000,000\nBasic EPS 2.50'
    assert _is_highlights_page(toc.lower()) is True
    assert _is_highlights_page(hl.lower()) is True

    # Build a synthetic multi-page PDF mimicking BERU / GREG / LVEF + P&L EPS spillover onto p+1
    pdf_path = tmp_path / 'annual.pdf'
    doc = pymupdf.open()
    pages = [
        'Table of Contents\nFinancial Highlights 2\nStatement of Profit or Loss 5\nStatement of Financial Position 7\nStatement of Cash Flows 8',
        'Financial Highlights\nRevenue 9,000,000\nTotal Assets 20,000,000\nNet Profit 1,000,000',
        "Chairman's Review\nWe achieved net cash generated from operations of 1,234,567 during the year.",
        'Annual Report of the Board\nRevenue grew to 12,000,000 and total assets reached 25,000,000.',
        'Commentary\nNet cash generated from operating activities improved compared to prior year.',
        # p.5: Income statement (Group)
        (
            'Statement of Profit or Loss\nGroup\n2025\n'
            'The notes to the Financial Statements from pages 10 to 40 form an integral part.\n'
            'Revenue 12,345,000\nCost of sales (8,000,000)\nGross profit 4,345,000\n'
            'Profit before tax 2,100,000\nProfit for the year 1,600,000\n'
        ),
        # p.6: Continuation page carrying Basic EPS!
        'Statement of Profit or Loss (Contd.)\nBasic Earnings per Share 4.25\nDiluted Earnings per Share 4.25\n',
        # p.7: Balance sheet
        (
            'The notes to the Financial Statements from pages 10 to 40 form an integral part.\n'
            'Statement of Financial Position\nGroup\n'
            'Non-current assets 15,000,000\nCurrent assets 10,000,000\n'
            'Total assets 25,000,000\nTotal equity 18,000,000\nTotal liabilities 7,000,000\n'
        ),
        # p.8: Singular "Statement of Cash Flow"
        (
            'The notes to the Financial Statements from pages 10 to 40 form an integral part.\n'
            'Statement of Cash Flow\nGroup\n'
            'Operating activities 1,200,000\nWorking capital changes (200,000)\n'
            'Cash generated from operations 1,000,000\nNet cash generated from operating activities 950,000\n'
        ),
    ]
    # Pad to 18 pages so auto mode selects selectively instead of returning all pages
    for idx in range(9, 18):
        pages.append(f'Notes to the Financial Statements\nNote {idx}\nAccounting policy text without statements.')
    for txt in pages:
        pg = doc.new_page()
        pg.insert_text((40, 60), txt, fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    ctx = select_statement_pages(str(pdf_path), max_pages=None)
    picked = set(ctx['pages'])
    assert 5 in picked  # Income statement
    assert 6 in picked  # EPS continuation (inc_page + 1)
    assert 7 in picked  # Balance sheet (despite footnote!)
    assert 8 in picked  # Singular Statement of Cash Flow (beats prose p.2/p.4!)
    assert 0 not in picked  # TOC excluded
    assert 1 not in picked  # Highlights excluded


def test_distribute_scanned_pages_focuses_statement_band():
    picked = _distribute_scanned_pages(180, 12)
    assert len(picked) == 12
    # At least half of selections should land inside the 45%-85% annual statement band (81..153)
    in_band = [p for p in picked if 81 <= p <= 153]
    assert len(in_band) >= 6


def test_sector_schema_investment_trust_vs_bank_and_zero_revenue():
    guar = CompanyRecord(symbol='GUAR.N0000', name='CEYLON GUARDIAN INVESTMENT TRUST PLC', sector='Diversified Financials')
    cfi = CompanyRecord(symbol='CFI.N0000', name='COLOMBO FORT INVESTMENTS PLC', sector='Diversified Financials')
    abl = CompanyRecord(symbol='ABL.N0000', name='AMANA BANK PLC', sector='Banks')
    alhp = CompanyRecord(symbol='ALHP.N0000', name='ANILANA HOTELS AND PROPERTIES PLC', sector='Consumer Services')

    assert is_investment_trust_or_holding(guar) is True
    assert is_investment_trust_or_holding(cfi) is True
    assert is_investment_trust_or_holding(abl) is False

    # Investment trusts require `revenue`, NOT bank-style `net_interest_income`
    guar_req = required_core_fields_for_company(guar, 'finance', {'revenue': 500_000.0})
    assert 'revenue' in guar_req
    assert 'net_interest_income' not in guar_req

    # Banks MUST still require `net_interest_income`
    abl_req = required_core_fields_for_company(abl, 'bank', {'revenue': 500_000.0})
    assert 'net_interest_income' in abl_req

    # Genuine zero-revenue (0.0) is distinguished from missing extraction (None)
    alhp_req = required_core_fields_for_company(alhp, 'general', {'revenue': 0.0})
    assert [f for f in alhp_req if {'revenue': 0.0}.get(f) is None and f == 'revenue'] == []
    assert [f for f in alhp_req if {'revenue': None}.get(f) is None and f == 'revenue'] == ['revenue']


def test_prompt_covers_islamic_bank_zero_revenue_eps_and_interim_ocf():
    q_prompt = _build_extraction_prompt('ABL.N0000', 2025, 'Q2', 'text')
    assert 'Net Financing Income' in q_prompt
    assert 'Investment Income' in q_prompt
    assert 'genuine zero-revenue period' in q_prompt
    assert 'cf_months' in q_prompt
    assert 'Basic / Diluted EPS' in q_prompt


def test_dual_class_mirror_on_success_and_dedupe_on_failure(monkeypatch, tmp_path):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        pdf_ok = tmp_path / 'same_ok.pdf'
        pdf_ok.write_bytes(b'%PDF-1.4\n')
        pdf_fail = tmp_path / 'same_fail.pdf'
        pdf_fail.write_bytes(b'%PDF-1.4\n')

        upsert_company(CompanyRecord(symbol='SIB.N0000', name='Sibling PLC', sector='Banks', quantity_issued=100_000_000))
        upsert_company(CompanyRecord(symbol='SIB.X0000', name='Sibling PLC NV', sector='Banks', quantity_issued=50_000_000))

        # Pair 1: 2025 Q1 (both unresolved, same PDF -> .N succeeds, .X mirrored at 0 extra calls)
        upsert_report({
            'symbol': 'SIB.N0000', 'fiscal_year': 2025, 'period': 'Q1', 'level': 'Group',
            'status': 'needs_review', 'extraction_status': 'needs_review', 'pdf_path': str(pdf_ok),
        })
        upsert_report({
            'symbol': 'SIB.X0000', 'fiscal_year': 2025, 'period': 'Q1', 'level': 'Group',
            'status': 'needs_review', 'extraction_status': 'needs_review', 'pdf_path': str(pdf_ok),
        })
        # Pair 2: 2024 Q1 (both unresolved, same PDF -> .N fails, .X skipped without duplicate call)
        upsert_report({
            'symbol': 'SIB.N0000', 'fiscal_year': 2024, 'period': 'Q1', 'level': 'Group',
            'status': 'needs_review', 'extraction_status': 'needs_review', 'pdf_path': str(pdf_fail),
        })
        upsert_report({
            'symbol': 'SIB.X0000', 'fiscal_year': 2024, 'period': 'Q1', 'level': 'Group',
            'status': 'needs_review', 'extraction_status': 'needs_review', 'pdf_path': str(pdf_fail),
        })

        calls = []

        def fake_recover(cand, company, **kw):
            sym = cand['symbol']
            fy = cand['fiscal_year']
            calls.append((sym, fy))
            if sym == 'SIB.N0000' and fy == 2025:
                upsert_report({
                    'symbol': 'SIB.N0000', 'fiscal_year': 2025, 'period': 'Q1', 'level': 'Group',
                    'revenue': 1_234_000.0, 'net_profit': 200_000.0, 'eps': 2.0,
                    'total_assets': 9_000_000.0, 'total_equity': 5_000_000.0, 'total_liabilities': 4_000_000.0,
                    'operating_cash_flow': 300_000.0,
                    'status': 'valid', 'extraction_status': 'auto_verified', 'pdf_path': str(pdf_ok),
                })
                return {
                    'outcome': 'fixed_by_ai', 'resolved': True,
                    'trigger_quota_exhausted': False, 'trigger_vision_exhausted': False,
                    'before_status': 'needs_review', 'after_status': 'auto_verified',
                    'fields_updated': 7, 'summary': 'Fixed by AI', 'error_reason': None,
                }
            return {
                'outcome': 'still_unresolved', 'resolved': False,
                'trigger_quota_exhausted': False, 'trigger_vision_exhausted': False,
                'before_status': 'needs_review', 'after_status': 'needs_review',
                'fields_updated': 0, 'summary': 'Unresolved', 'error_reason': 'missing_required(eps_basic)',
            }

        monkeypatch.setattr(smart_recover, 'recover_item_python_then_ai', fake_recover)
        res = smart_recover.run_smart_recover_waterfall(limit=20, auto_recompute=False)

        # Only .N0000 should ever invoke recover_item_python_then_ai (2 calls, NOT 4!)
        assert calls == [('SIB.N0000', 2025), ('SIB.N0000', 2024)]
        assert res['processed'] == 4
        assert res['fixed_by_ai'] == 1
        assert res['fixed_by_python'] == 1  # mirrored .X0000 at 0 API cost
        assert res['still_unresolved'] == 2  # .N failed + .X deduped

        x_ok = conn.execute(
            "SELECT status, extraction_status, revenue, shares_outstanding, extraction_checks_json "
            "FROM reports WHERE symbol='SIB.X0000' AND fiscal_year=2025 AND period='Q1'"
        ).fetchone()
        assert x_ok['status'] == 'valid'
        assert x_ok['extraction_status'] == 'auto_verified'
        assert x_ok['revenue'] == 1_234_000.0
        assert x_ok['shares_outstanding'] == 50_000_000.0  # preserved .X share count
        checks = json.loads(x_ok['extraction_checks_json'])
        assert any(c.get('code') == 'mirrored_from_voting' for c in checks)
    finally:
        set_db_for_tests(None)
        conn.close()
