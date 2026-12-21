import pymupdf
from server.extraction.key_pool import is_vision_capable_key
from server.extraction.tier3_ai import (
    Tier3ExtractedField,
    Tier3ExtractionPayload,
    merge_tier3_payloads,
    select_statement_pages,
)
from server.extraction.tier3_verifier import apply_deterministic_derivations
from server.extraction.units import auto_score_unit_candidates
from server.extraction.validate import run_validation_suite


def _make_pdf(path, page_texts):
    doc = pymupdf.open()
    for txt in page_texts:
        page = doc.new_page(width=595, height=842)
        if txt:
            page.insert_text((36, 72), txt, fontsize=9)
    doc.save(str(path))
    doc.close()


def test_auto_select_10p_scanned_returns_all_pages(tmp_path):
    pdf = tmp_path / 'auto_10p_scanned.pdf'
    _make_pdf(pdf, [''] * 10)
    ctx = select_statement_pages(str(pdf), max_pages=0)
    assert ctx['page_mode'] == 'auto'
    assert ctx['is_image_only'] is True
    assert ctx['needs_vision'] is True
    assert ctx['pages'] == list(range(10))
    assert len(ctx['page_images']) == 10


def test_auto_select_20p_interim_selects_statements_and_caps_16(tmp_path):
    pages = ['Cover page filler text ' * 40 for _ in range(20)]
    pages[3] = 'Consolidated Statement of Profit or Loss\nGroup Revenue 1,000 Profit for the period 200 Earnings per share 2.50\n' + ('x ' * 300)
    pages[4] = 'Consolidated Statement of Financial Position\nGroup Total Assets 5,000 Total Equity 3,000 Total Liabilities 2,000\n' + ('x ' * 300)
    pages[6] = 'Consolidated Statement of Cash Flows\nOperating activities net cash 300\n' + ('x ' * 300)
    pages[14] = 'Notes: Earnings per share and dividends per share\n' + ('x ' * 300)
    pdf = tmp_path / 'auto_20p_interim.pdf'
    _make_pdf(pdf, pages)

    ctx = select_statement_pages(str(pdf), max_pages=0)
    assert ctx['page_mode'] == 'auto'
    assert ctx['is_image_only'] is False
    assert len(ctx['pages']) <= 16
    assert 3 in ctx['pages']
    assert 4 in ctx['pages']
    assert 6 in ctx['pages']
    assert len(ctx['remaining_candidate_pages']) == 20 - len(ctx['pages'])


def test_auto_select_300p_annual_picks_key_statements_and_notes(tmp_path):
    pages = ['Annual report filler narrative text ' * 30 for _ in range(300)]
    pages[12] = 'Financial Highlights five year summary key performance indicators\n' + ('x ' * 300)
    pages[180] = 'Consolidated Statement of Profit or Loss\nGroup Revenue 10,000 Profit for the period 1,500\n' + ('x ' * 300)
    pages[182] = 'Consolidated Statement of Financial Position\nGroup Total Assets 50,000 Total Equity 20,000\n' + ('x ' * 300)
    pages[185] = 'Consolidated Statement of Cash Flows\nOperating activities 2,200\n' + ('x ' * 300)
    pages[240] = 'Note 34 Earnings per share and Capital Adequacy Ratio Stage 3 impaired loans\n' + ('x ' * 300)
    pdf = tmp_path / 'auto_300p_annual.pdf'
    _make_pdf(pdf, pages)

    ctx = select_statement_pages(str(pdf), max_pages=0)
    assert ctx['page_mode'] == 'auto'
    assert len(ctx['pages']) <= 16
    assert 180 in ctx['pages']
    assert 182 in ctx['pages']
    assert 185 in ctx['pages']
    assert 240 in ctx['pages']


def test_per_page_hybrid_scan_detection_and_vision_filter(tmp_path):
    pages = [
        'Statement of Profit or Loss\nGroup Revenue 1,000 Profit for the period 100\n' + ('word ' * 150),
        'Statement of Financial Position\nGroup Total Assets 5,000 Total Equity 3,000 Total Liabilities 2,000\n' + ('word ' * 150),
        '',  # scanned cash flow page
        'Notes filler ' * 150,
    ]
    pdf = tmp_path / 'hybrid_4p.pdf'
    _make_pdf(pdf, pages)

    ctx = select_statement_pages(str(pdf), max_pages=0)
    assert ctx['is_image_only'] is False
    assert 2 in ctx['zero_char_pages']
    assert 2 in ctx['low_text_pages']
    assert ctx['needs_vision'] is True
    assert 2 in ctx['page_images']

    assert is_vision_capable_key({'provider': 'gemini'}) is True
    assert is_vision_capable_key({'provider': 'groq'}) is False
    assert is_vision_capable_key({'provider': 'openrouter'}) is False


def test_merge_tier3_payloads_never_overwrites_existing_values():
    base = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=1000.0, raw_verbatim='1,000', label_verbatim='Revenue', page=3),
            'net_profit': Tier3ExtractedField(value=150.0, raw_verbatim='150', label_verbatim='Profit', page=3),
        },
    )
    supp = Tier3ExtractionPayload(
        reporting_level='Group',
        unit_multiplier=1000,
        period_months=3,
        fields={
            'revenue': Tier3ExtractedField(value=9999.0, raw_verbatim='9,999', label_verbatim='Wrong', page=9),
            'operating_cash_flow': Tier3ExtractedField(value=220.0, raw_verbatim='220', label_verbatim='OCF', page=7),
        },
    )
    merged = merge_tier3_payloads(base, supp)
    assert merged.fields['revenue'].value == 1000.0
    assert merged.fields['net_profit'].value == 150.0
    assert merged.fields['operating_cash_flow'].value == 220.0


def test_pre_gate_deterministic_derivations():
    vals = {
        'revenue': 1000.0,
        'cost_of_sales': 600.0,
        'total_assets': 5000.0,
        'total_equity': 3000.0,
        'current_liabilities': 800.0,
        'short_term_debt': 200.0,
        'long_term_debt': 500.0,
        'ebit': 250.0,
    }
    notes = apply_deterministic_derivations(vals)
    assert notes
    assert vals['gross_profit'] == 400.0
    assert vals['total_liabilities'] == 2000.0
    assert vals['non_current_liabilities'] == 1200.0
    assert vals['total_debt'] == 700.0
    assert vals['results_from_operating_activities'] == 250.0


def test_eps_consistency_warning_vs_error():
    # Balanced BS + same sign + plausible split/rights ratio (2.0x) -> warning
    issues_warn, _ = run_validation_suite(
        group_current={
            'total_assets': 10000.0,
            'total_equity': 6000.0,
            'total_liabilities': 4000.0,
            'profit_for_period': 1000.0,
            'eps_basic': 0.50,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=1000.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    eps_warn = [i for i in issues_warn if i.code == 'eps_consistency_mismatch']
    assert len(eps_warn) == 1
    assert eps_warn[0].severity == 'warning'

    # Extreme >20x mismatch -> error
    issues_err, _ = run_validation_suite(
        group_current={
            'total_assets': 10000.0,
            'total_equity': 6000.0,
            'total_liabilities': 4000.0,
            'profit_for_period': 1000.0,
            'eps_basic': 0.01,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=1000.0,
        fiscal_year=2026,
        period='Q1',
        level='Group',
    )
    eps_err = [i for i in issues_err if i.code == 'eps_consistency_mismatch']
    assert len(eps_err) == 1
    assert eps_err[0].severity == 'error'


def test_auto_score_unit_candidates():
    best, scores = auto_score_unit_candidates(
        net_profit=500000.0,
        total_equity=2000000.0,
        total_assets=5000000.0,
        eps=5.0,
        shares_ref=100_000_000.0,
        prior_total_assets=5_100_000_000.0,
        prior_total_equity=2_050_000_000.0,
    )
    assert best == 1000
    assert scores[1000] > scores[1]
    assert scores[1000] > scores[1000000]
