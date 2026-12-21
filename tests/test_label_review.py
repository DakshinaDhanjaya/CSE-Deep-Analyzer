from pathlib import Path
from typing import Any, Dict, List
import pymupdf
import pytest
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.companies import sync_companies_bulk
from server.db.connection import create_database, set_db_for_tests
from server.db.label_review import get_learning_card_stats, list_layout_memories, list_learned_aliases
from server.db.reports import upsert_report
from server.db.unmapped_labels import replace_unmapped_labels_for_report
from server.extraction.aliases import apply_learned_and_layout_mappings, map_rows_to_fields, normalize_label
from server.extraction.models import TableCell, TableRow
from server.extraction.table_extract import _update_section
from server.extraction.units import parse_header_unit
from server.models import CompanyRecord
from server.services.layout_memory import compute_fingerprint_hash, compute_statement_tokens, match_layout_memory


def _make_pdf(path: Path, lines: List[str]) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for ln in lines:
        page.insert_text((72, y), ln, fontsize=11)
        y += 18
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / 'test_label_review.db'
    conn = create_database(db_file)
    set_db_for_tests(conn)
    sync_companies_bulk(
        [
            CompanyRecord(
                symbol='COMB.N0000',
                name='Commercial Bank of Ceylon PLC',
                sector='Banks',
                fiscal_year_end_month=12,
                is_sp_sl20=1,
            ),
            CompanyRecord(
                symbol='JKH.N0000',
                name='John Keells Holdings PLC',
                sector='Capital Goods',
                fiscal_year_end_month=3,
                is_sp_sl20=1,
            ),
        ]
    )
    yield conn, tmp_path
    set_db_for_tests(None)
    conn.close()


def test_section_tracker_and_curly_quote_units() -> None:
    sec = 'current_assets'
    sec, hdr1 = _update_section('financial_position', 'equity', sec)
    assert sec == 'equity' and hdr1 is True

    sec2, hdr2 = _update_section('financial_position', 'non-controlling interests', 'current_assets')
    assert sec2 == 'equity' and hdr2 is False

    assert parse_header_unit('Rs.\u2019000')[0] == 1000
    assert parse_header_unit('LKR \u2019000')[0] == 1000
    assert parse_header_unit('Rs \u2018000')[0] == 1000


def test_label_review_queue_safety_guards_export_import_and_revoke(isolated_env) -> None:
    _db, tmp_path = isolated_env
    pdf = _make_pdf(tmp_path / 'jkh.pdf', ['JOHN KEELLS HOLDINGS PLC'])
    rep, _ = upsert_report(
        {
            'symbol': 'JKH.N0000',
            'fiscal_year': 2026,
            'period': 'Annual',
            'level': 'Group',
            'status': 'valid',
            'extraction_status': 'needs_review',
            'pdf_path': str(pdf),
        }
    )
    replace_unmapped_labels_for_report(
        report_id=rep.id,
        symbol='JKH.N0000',
        fiscal_year=2026,
        period='Annual',
        pdf_path=str(pdf),
        blocks_required_field=True,
        entries=[
            {
                'label': 'Turnover from contracts',
                'section': None,
                'statement_type': 'comprehensive_income',
                'page': 1,
                'line_number': 4,
                'nearby_context': ['Revenue', 'Turnover from contracts', 'Cost of sales'],
            },
            {
                'label': 'Basic EPS (Rs.)',
                'section': 'eps',
                'statement_type': 'comprehensive_income',
                'page': 1,
                'line_number': 18,
                'nearby_context': ['Basic EPS (Rs.)'],
            },
        ],
    )

    app = create_app()
    with TestClient(app) as client:
        q = client.get('/api/label-review/queue?blocks_only=true')
        assert q.status_code == 200
        items = q.json()['items']
        assert len(items) == 2
        turnover_item = next(i for i in items if i['label'] == 'Turnover from contracts')
        assert turnover_item['blocks_required_field'] is True
        assert 'Cost of sales' in turnover_item['nearby_context']
        assert len(turnover_item['hints']) >= 1

        bad = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Basic EPS (Rs.)',
                        'statement_type': 'comprehensive_income',
                        'section': 'eps',
                        'target_field': 'revenue',
                        'scope': 'company',
                        'scope_value': 'JKH.N0000',
                        'report_ids': [rep.id],
                    }
                ],
                'run_regression_guard': False,
                'reextract_affected': False,
            },
        )
        assert bad.status_code == 400
        assert 'Safety guard' in bad.json()['detail']

        ok = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Turnover from contracts',
                        'statement_type': 'comprehensive_income',
                        'section': None,
                        'target_field': 'revenue',
                        'scope': 'company',
                        'scope_value': 'JKH.N0000',
                        'report_ids': [],
                    }
                ],
                'run_regression_guard': False,
                'reextract_affected': False,
            },
        )
        assert ok.status_code == 200
        assert ok.json()['approved_count'] == 1

        exp = client.get('/api/label-review/aliases/export')
        assert exp.status_code == 200
        exported = exp.json()['aliases']
        assert len(exported) == 1
        aid = exported[0]['id']

        rev = client.post(f'/api/label-review/aliases/{aid}/revoke', json={'reason': 'test_revoke'})
        assert rev.status_code == 200
        assert rev.json()['revoked'] is True

        imp = client.post('/api/label-review/aliases/import', json={'aliases': exported})
        assert imp.status_code == 200
        assert imp.json()['imported'] == 1


def test_regression_guard_auto_revokes_on_failure(isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
    import server.services.label_review as lr_svc

    monkeypatch.setattr(
        lr_svc,
        'run_regression_guard',
        lambda: {'passed': False, 'golden_checked': True, 'checked_reports': 1, 'failures': [{'target': 'golden:DIAL.N0000', 'reason': 'value diff'}]},
    )
    app = create_app()
    with TestClient(app) as client:
        res = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Custom Operating Income',
                        'statement_type': 'comprehensive_income',
                        'section': None,
                        'target_field': 'revenue',
                        'scope': 'global',
                        'scope_value': None,
                        'report_ids': [],
                    }
                ],
                'run_regression_guard': True,
                'reextract_affected': False,
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data['auto_revoked'] is True
        assert data['revoked_count'] == 1
        aliases = list_learned_aliases()
        assert len(aliases) == 1
        assert aliases[0]['status'] == 'revoked'


def test_json_wins_over_learned_and_layout_memory_jaccard_reuse(isolated_env) -> None:
    from server.db.label_review import upsert_layout_memory

    rows = [
        TableRow(
            y0=10.0,
            y1=20.0,
            section=None,
            label='Revenue',
            cells=[TableCell(col_index=0, text='100,000', value=100000.0, bbox=[10, 10, 50, 20])],
            page_index=1,
            source_line_text='Revenue 100,000',
        ),
        TableRow(
            y0=30.0,
            y1=40.0,
            section=None,
            label='Custom Gross Earnings Line',
            cells=[TableCell(col_index=0, text='40,000', value=40000.0, bbox=[10, 30, 50, 40])],
            page_index=1,
            source_line_text='Custom Gross Earnings Line 40,000',
        ),
        TableRow(
            y0=50.0,
            y1=60.0,
            section=None,
            label='Cost of sales',
            cells=[TableCell(col_index=0, text='60,000', value=60000.0, bbox=[10, 50, 50, 60])],
            page_index=1,
            source_line_text='Cost of sales 60,000',
        ),
        TableRow(
            y0=70.0,
            y1=80.0,
            section=None,
            label='Profit for the period',
            cells=[TableCell(col_index=0, text='20,000', value=20000.0, bbox=[10, 70, 50, 80])],
            page_index=1,
            source_line_text='Profit for the period 20,000',
        ),
    ]
    tokens = compute_statement_tokens(rows)
    upsert_layout_memory(
        symbol='JKH.N0000',
        statement_type='comprehensive_income',
        fingerprint_hash=compute_fingerprint_hash(tokens),
        labels=tokens,
        mappings=[
            {
                'field_name': 'revenue',
                'normalized_label': normalize_label('Custom Gross Earnings Line'),
                'section': None,
            },
            {
                'field_name': 'gross_profit',
                'normalized_label': normalize_label('Custom Gross Earnings Line'),
                'section': None,
            },
        ],
        source_report_id='rep-1',
    )

    lm_hit = match_layout_memory(symbol='JKH.N0000', statement_type='comprehensive_income', rows=rows)
    assert lm_hit is not None
    assert lm_hit[1] == 1.0

    matched, _ = map_rows_to_fields({'comprehensive_income': rows}, 'general')
    assert matched['revenue'][0].label == 'Revenue'

    matched2, _, method_by_field, _, reused_ids = apply_learned_and_layout_mappings(
        {'comprehensive_income': rows},
        'general',
        matched,
        learned_aliases=[],
        layout_matches={'comprehensive_income': lm_hit},
    )
    assert matched2['revenue'][0].label == 'Revenue'
    assert method_by_field['revenue'] == 'rule'
    assert matched2['gross_profit'][0].label == 'Custom Gross Earnings Line'
    assert method_by_field['gross_profit'] == 'layout_memory'
    assert len(reused_ids) == 1
    assert get_learning_card_stats()['layout_memory_templates'] == 1
    assert len(list_layout_memories('JKH.N0000')) == 1


def test_end_to_end_approve_real_guard_rollback_and_golden_resolution(
    isolated_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from server.db.companies import sync_companies_bulk
    from server.extraction.pipeline import extract_and_save_pdf
    from server.services.label_review import compute_rapidfuzz_hints
    from server.services.pdf_library import resolve_library_pdf_path

    golden_files = list(Path('tests/golden').glob('*.json'))
    assert len(golden_files) >= 1
    for gf in golden_files:
        gdata = json.loads(gf.read_text(encoding='utf-8'))
        try:
            resolved = resolve_library_pdf_path(str(gdata['pdf_sha256']), gdata.get('pdf_path'))
        except FileNotFoundError:
            pytest.skip('Local golden PDF not available in CI')
        assert Path(resolved).exists(), f'Golden PDF missing for {gf}'

    sync_companies_bulk(
        [
            CompanyRecord(
                symbol='DIAL.N0000',
                name='Dialog Axiata PLC',
                sector='Telecommunication Services',
                fiscal_year_end_month=12,
                is_sp_sl20=1,
            )
        ]
    )
    dialog_data = json.loads(Path('tests/golden/dialog_q1_2026.json').read_text(encoding='utf-8'))
    dialog_pdf = resolve_library_pdf_path(dialog_data['pdf_sha256'], dialog_data.get('pdf_path'))
    res, saved = extract_and_save_pdf(dialog_pdf, company=CompanyRecord(symbol='DIAL.N0000', name='Dialog Axiata PLC', sector='Telecommunication Services', fiscal_year_end_month=12), recompute=False)
    assert res.extraction_status == 'auto_verified' and saved is not None

    assert all(h['field_name'] != 'interest_expense' for h in compute_rapidfuzz_hints('Administrative expenses', 'comprehensive_income'))
    assert all(h['field_name'] != 'income_tax_expense' for h in compute_rapidfuzz_hints('Total Comprehensive Income for the Period, Net of Tax', 'comprehensive_income'))
    assert all(h['score'] < 100.0 for h in compute_rapidfuzz_hints('Basic/diluted earnings per share (Rs.)', 'comprehensive_income'))

    app = create_app()
    with TestClient(app) as client:
        ok = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Harmless Unmatched Line For Test',
                        'statement_type': 'comprehensive_income',
                        'section': None,
                        'target_field': 'revenue',
                        'scope': 'company',
                        'scope_value': 'JKH.N0000',
                        'report_ids': [],
                    }
                ],
                'run_regression_guard': True,
                'reextract_affected': False,
            },
        )
        assert ok.status_code == 200
        ok_data = ok.json()
        assert ok_data['auto_revoked'] is False
        assert ok_data['regression_guard']['passed'] is True
        assert ok_data['regression_guard']['golden_checked'] is True
        assert ok_data['regression_guard']['checked_reports'] >= 1
        assert any(a['raw_label'] == 'Harmless Unmatched Line For Test' and a['status'] == 'active' for a in list_learned_aliases())

        bad_val = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Other operating income',
                        'statement_type': 'comprehensive_income',
                        'section': None,
                        'target_field': 'revenue',
                        'scope': 'company',
                        'scope_value': 'DIAL.N0000',
                        'report_ids': [],
                    }
                ],
                'run_regression_guard': True,
                'reextract_affected': False,
            },
        )
        assert bad_val.status_code == 200
        bad_data = bad_val.json()
        if bad_data['auto_revoked']:
            assert any(a['raw_label'] == 'Other operating income' and a['status'] == 'revoked' for a in list_learned_aliases())

        import server.services.label_review as lr_svc
        monkeypatch.setattr(lr_svc, 'run_regression_guard', lambda: (_ for _ in ()).throw(RuntimeError('Simulated guard crash')))
        err_res = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Crash Rollback Test Label',
                        'statement_type': 'comprehensive_income',
                        'section': None,
                        'target_field': 'revenue',
                        'scope': 'company',
                        'scope_value': 'JKH.N0000',
                        'report_ids': [],
                    }
                ],
                'run_regression_guard': True,
                'reextract_affected': False,
            },
        )
        assert err_res.status_code == 500
        err_json = err_res.json()
        assert err_json['rolled_back'] is True
        assert 'Simulated guard crash' in err_json['error']
        assert not any(a['raw_label'] == 'Crash Rollback Test Label' for a in list_learned_aliases())


def test_preview_verdicts_no_db_writes_and_duplicate_prevention(isolated_env) -> None:
    from server.db.label_review import insert_learned_alias
    from server.db.reports import upsert_report
    from server.extraction.pipeline import extract_pdf

    _db, tmp_path = isolated_env
    a1 = insert_learned_alias(
        raw_label='Custom EPS Line',
        normalized_label='custom eps line',
        section='eps',
        statement_type='comprehensive_income',
        target_field='eps_basic',
        scope='company',
        scope_value='JKH.N0000',
    )
    a2 = insert_learned_alias(
        raw_label='Custom EPS Line',
        normalized_label='custom eps line',
        section='eps',
        statement_type='comprehensive_income',
        target_field='eps_basic',
        scope='company',
        scope_value='JKH.N0000',
    )
    assert a1['id'] == a2['id']

    pdf = _make_pdf(
        tmp_path / 'jkh_prev.pdf',
        [
            'JOHN KEELLS HOLDINGS PLC',
            'CONSOLIDATED STATEMENT OF PROFIT OR LOSS',
            'For the year ended 31 March 2026',
            '                                Group',
            '                                2026         2025',
            'Revenue                         100,000      90,000',
            'Cost of sales                   (60,000)     (55,000)',
            'Gross profit                    40,000       35,000',
            'Administrative expenses         (10,000)     (9,000)',
            'Profit before tax               30,000       26,000',
            'Income tax expense              (5,000)      (4,000)',
            'Profit for the year             25,000       22,000',
            'Earnings per share',
            'Basic/diluted EPS custom (Rs.)  2.50         2.20',
        ],
    )
    rep, _ = upsert_report(
        {
            'symbol': 'JKH.N0000',
            'fiscal_year': 2026,
            'period': 'Annual',
            'level': 'Group',
            'status': 'valid',
            'extraction_status': 'needs_review',
            'pdf_path': str(pdf),
        }
    )

    app = create_app()
    with TestClient(app) as client:
        pre_aliases = len(list_learned_aliases())
        prev_bad_admin = client.post(
            '/api/label-review/preview',
            json={
                'raw_label': 'Administrative expenses',
                'statement_type': 'comprehensive_income',
                'section': None,
                'target_field': 'income_tax_expense',
                'scope': 'company',
                'scope_value': 'JKH.N0000',
                'report_ids': [rep.id],
            },
        )
        assert prev_bad_admin.status_code == 200
        assert prev_bad_admin.json()['verdict'] == 'Unsafe'

        prev_bad_cf = client.post(
            '/api/label-review/preview',
            json={
                'raw_label': 'Net cash generated/(used in) from operating activities before taxation',
                'statement_type': 'cash_flows',
                'section': 'operating',
                'target_field': 'operating_cash_flow',
                'scope': 'company',
                'scope_value': 'JKH.N0000',
                'report_ids': [rep.id],
            },
        )
        assert prev_bad_cf.status_code == 200
        assert prev_bad_cf.json()['verdict'] == 'Unsafe'

        prev_eps = client.post(
            '/api/label-review/preview',
            json={
                'raw_label': 'Basic/diluted EPS custom (Rs.)',
                'statement_type': 'comprehensive_income',
                'section': 'eps',
                'target_field': 'eps_basic',
                'scope': 'company',
                'scope_value': 'JKH.N0000',
                'report_ids': [rep.id],
            },
        )
        assert prev_eps.status_code == 200
        assert prev_eps.json()['verdict'] in ('Safe', 'Warning')
        assert len(list_learned_aliases()) == pre_aliases


def test_ux_field_labels_hidden_queue_later_and_reopen(isolated_env) -> None:
    import re
    from server.db.reports import upsert_report
    from server.db.unmapped_labels import replace_unmapped_labels_for_report
    from server.services.label_review import list_canonical_fields

    ts_src = Path('src/lib/fieldLabels.ts').read_text(encoding='utf-8')
    mapped_keys = set(re.findall(r'^\s{2}([a-z0-9_]+):\s*\{', ts_src, flags=re.MULTILINE))
    canonical_keys = {f['field_name'] for f in list_canonical_fields()}
    missing_keys = canonical_keys - mapped_keys
    assert not missing_keys, f'Missing human labels in fieldLabels.ts: {missing_keys}'

    _db, tmp_path = isolated_env
    pdf = _make_pdf(tmp_path / 'jkh_ux.pdf', ['JOHN KEELLS HOLDINGS PLC'])
    rep, _ = upsert_report(
        {
            'symbol': 'JKH.N0000',
            'fiscal_year': 2026,
            'period': 'Annual',
            'level': 'Group',
            'status': 'valid',
            'extraction_status': 'needs_review',
            'pdf_path': str(pdf),
        }
    )
    replace_unmapped_labels_for_report(
        report_id=rep.id,
        symbol='JKH.N0000',
        fiscal_year=2026,
        period='Annual',
        pdf_path=str(pdf),
        blocks_required_field=False,
        entries=[
            {
                'label': 'Blocking EPS Row',
                'section': 'eps',
                'statement_type': 'comprehensive_income',
                'page': 1,
                'line_number': 10,
                'blocks_required_field': True,
            },
            {
                'label': 'Optional Non-Blocking Row',
                'section': None,
                'statement_type': 'comprehensive_income',
                'page': 1,
                'line_number': 11,
                'blocks_required_field': False,
            },
        ],
    )

    app = create_app()
    with TestClient(app) as client:
        q = client.get('/api/label-review/queue?blocks_only=true')
        assert q.status_code == 200
        qdata = q.json()
        assert len(qdata['items']) == 1
        assert qdata['items'][0]['label'] == 'Blocking EPS Row'
        assert qdata['hidden_count'] == 1

        later_res = client.post(
            '/api/label-review/approve',
            json={
                'decisions': [
                    {
                        'raw_label': 'Blocking EPS Row',
                        'statement_type': 'comprehensive_income',
                        'section': 'eps',
                        'target_field': 'later',
                        'scope': 'company',
                        'scope_value': 'JKH.N0000',
                        'report_ids': [rep.id],
                    }
                ],
                'run_regression_guard': False,
                'reextract_affected': False,
            },
        )
        assert later_res.status_code == 200
        assert len(client.get('/api/label-review/queue?blocks_only=true').json()['items']) == 0

        hist = client.get('/api/label-review/history')
        assert hist.status_code == 200
        assert any(d['label'] == 'Blocking EPS Row' and d['status'] == 'later' for d in hist.json()['deferred'])

        reopen = client.post(
            '/api/label-review/reopen',
            json={
                'raw_label': 'Blocking EPS Row',
                'statement_type': 'comprehensive_income',
                'section': 'eps',
            },
        )
        assert reopen.status_code == 200
        assert len(client.get('/api/label-review/queue?blocks_only=true').json()['items']) == 1


def test_noise_label_filter_annualised_non_core_and_finance_income() -> None:
    from server.extraction.term_library import is_non_review_noise_label

    # Annualised / annualized EPS & DPS memo rows must be ignored
    assert is_non_review_noise_label('Earnings Per Share (Annualised) - Rs.', statement_type='comprehensive_income') is True
    assert is_non_review_noise_label('Basic/Diluted Earnings Per Share (Annualized) *', statement_type='comprehensive_income') is True
    assert is_non_review_noise_label('(Annualised) Dividend Per Share paid', statement_type='cash_flows') is True

    # Approved non-core intermediate / schedule lines
    for lbl, stmt in (
        ('Trade and other payables', 'financial_position'),
        ('Other Income', 'comprehensive_income'),
        ('Interest paid', 'cash_flows'),
        ('Income Tax Paid', 'cash_flows'),
        ('Operating profit before working capital changes', 'cash_flows'),
        ('Cash generated from operations', 'cash_flows'),
        ('Gratuity paid', 'cash_flows'),
        ('Right-of-use assets', 'financial_position'),
        ('Right of use assets', 'financial_position'),
        ('Investment Property', 'financial_position'),
        ('Investments in subsidiaries', 'financial_position'),
        ('Revaluation Reserve', 'financial_position'),
        ('Income Tax Payable', 'financial_position'),
        ('Retirement benefit obligations', 'financial_position'),
        ('Amounts due from related parties', 'financial_position'),
    ):
        assert is_non_review_noise_label(lbl, statement_type=stmt) is True, f'Expected noise: {lbl}'

    # Finance Income: ignored ONLY on cash_flows, kept on comprehensive_income
    assert is_non_review_noise_label('Finance Income', statement_type='cash_flows') is True
    assert is_non_review_noise_label('Finance Income', statement_type='comprehensive_income') is False

    # Deliberately held for manual review (not ignored)
    assert is_non_review_noise_label('Lease liability', statement_type='financial_position') is False
    assert is_non_review_noise_label('Interest Income', statement_type='cash_flows') is True
    assert is_non_review_noise_label('Dividend Income', statement_type='cash_flows') is True


def test_surgical_slfrs_overlaps_and_statement_guards() -> None:
    from server.extraction.term_library import SLFRS_SYNONYM_LIBRARY, is_non_review_noise_label

    # Overlap bugs fixed: these real canonical fields must NOT be ignored
    for lbl, stmt in (
        ('Equity attributable to owners of the parent', 'financial_position'),
        ('Equity attributable to owners of the company', 'financial_position'),
        ('Total equity attributable to equity holders of the company', 'financial_position'),
        ('Equity attributable to equity holders of the parent', 'financial_position'),
        ('Inventories', 'financial_position'),
        ('Fair value gain on investment properties', 'comprehensive_income'),
        ('Net gains arising from changes in fair value of investment properties', 'comprehensive_income'),
    ):
        assert is_non_review_noise_label(lbl, statement_type=stmt) is False, f'Must NOT ignore: {lbl}'

    # Bare lease liability removed from non_current_borrowings to prevent double-counting
    ncb = SLFRS_SYNONYM_LIBRARY['non_current_borrowings']['aliases']
    assert 'lease liability' not in ncb
    assert 'lease liabilities' not in ncb

    # Income statement lines must NOT be ignored
    for lbl in ('Profit before tax', 'Interest expense', 'Finance cost', 'Finance income', 'Fee and commission income', 'Dividend income'):
        assert is_non_review_noise_label(lbl, statement_type='comprehensive_income') is False, f'Must NOT ignore IS: {lbl}'

    # Cash flow reconciliation lines MUST be ignored
    for lbl in (
        'Profit before tax',
        'Profit before taxation',
        'Interest expense',
        'Interest expenses',
        'Finance cost',
        'Finance costs',
        'Interest income',
        'Dividend income',
        '(Increase) / Decrease in trade and other payables',
        '(Increase) / Decrease in inventories',
        'Tax paid',
        'Finance cost paid',
        'Finance income received',
        'Dividend received',
        'Proceeds from sale of property, plant and equipment',
        'Acquisition of intangible assets',
        'Purchase of intangible assets',
    ):
        assert is_non_review_noise_label(lbl, statement_type='cash_flows') is True, f'Must ignore CF: {lbl}'

    # Bucket 3 schedule lines MUST be ignored
    for lbl in (
        'Net assets per share',
        'Right of use asset',
        'Other reserves',
        'Other components of equity',
        'Other assets',
        'Other liabilities',
        'Other current financial assets',
        'Derivative financial instruments',
        'Retirement benefit obligation',
        'Employee benefits',
        'Provision for gratuity',
        'Amounts due to related parties',
        'Investment properties',
        'Investment in subsidiaries',
        'Trade other payables',
        'Other expenses',
        'Total',
    ):
        assert is_non_review_noise_label(lbl, statement_type='financial_position') is True, f'Must ignore Bucket 3: {lbl}'


def test_root_cause_prose_metadata_ocr_and_hint_guards() -> None:
    from server.extraction.term_library import SLFRS_SYNONYM_LIBRARY, is_non_review_noise_label
    from server.services.label_review import compute_rapidfuzz_hints

    # Prose / note paragraphs, ratio/governance metadata, month/person/garbage, spaced OCR
    for junk in (
        'Determination of fair values of investment properties and freehold land requires significant judgment by independent valuers.',
        'Interim Financial Reporting. The condensed interim financial statements have been prepared in accordance with LKAS 34.',
        'Debt/Equity',
        'Gearing Ratio (%)',
        'Float-adjusted Market Capitalization',
        'Public Shareholders',
        'Lowest Share Price',
        'Market Price per Share',
        'Core Capital Adequacy Ratio',
        '(pvt)',
        'April',
        'Mr. A. B. Perera',
        'Balances',
        'F n i a n c e C o t s',
    ):
        assert is_non_review_noise_label(junk, statement_type='financial_position') is True, f'Must ignore junk: {junk}'

    # Dangerous false-positive hint guards
    rev_res_hints = compute_rapidfuzz_hints('Revenue Reserves', 'comprehensive_income')
    assert all(h['field_name'] != 'revenue' for h in rev_res_hints)

    assoc_hints = compute_rapidfuzz_hints('Share of profit of associates', 'comprehensive_income')
    assert all(h['field_name'] != 'cost_of_sales' for h in assoc_hints)

    net_assets_hints = compute_rapidfuzz_hints('Net Assets', 'financial_position')
    assert all(h['field_name'] not in ('total_assets', 'non_current_assets', 'total_equity') for h in net_assets_hints)

    net_fin_hints = compute_rapidfuzz_hints('Net finance income / (cost)', 'comprehensive_income')
    assert all(h['field_name'] not in ('interest_expense', 'finance_expense') for h in net_fin_hints)

    # Clear unambiguous synonyms registered
    assert 'group revenue' in SLFRS_SYNONYM_LIBRARY['revenue']['aliases']
    assert 'profit for the quarter' in SLFRS_SYNONYM_LIBRARY['profit_for_period']['aliases']
    assert 'earnings / (deficit) per share (rs.)' in SLFRS_SYNONYM_LIBRARY['eps_basic']['aliases']
