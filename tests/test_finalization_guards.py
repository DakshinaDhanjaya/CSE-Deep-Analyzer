from types import SimpleNamespace
from unittest.mock import patch

from server.db.connection import create_database, set_db_for_tests
from server.db.downloader import (
    create_download_job,
    list_download_items,
    update_download_item,
)
from server.extraction.pipeline import extract_and_save_pdf
from server.models import CompanyRecord, DownloadPreviewItem
from server.services import cloud_sync
from server.services import downloader as dl_svc
from server.services.pipeline_counts import normalize_pdf_path


def _make_ext_result(*, status: str, fye_month: int | None, symbol: str = 'SAMP.N0000'):
    return SimpleNamespace(
        symbol=symbol,
        fiscal_year=2025,
        period='Annual',
        period_end_date='2025-12-31',
        fiscal_year_end_month=fye_month,
        extraction_status=status,
        unit_multiplier=1000,
        unit_source='extracted',
        profile_used='test',
        report_payload={
            'symbol': symbol,
            'fiscal_year': 2025,
            'period': 'Annual',
            'level': 'Group',
            'status': 'valid' if status == 'auto_verified' else 'needs_review',
            'extraction_status': status,
            'revenue': 100.0,
            'net_profit': 10.0,
            'fiscal_year_end_month': fye_month,
            'period_end_date': '2025-12-31',
        },
        validation_issues=[],
        months_covered=12,
        extracted_fields={},
        provenance={},
        layout_snapshot={},
        reused_layout_ids=[],
    )


def test_pipeline_fye_guard_blocks_overwrite_and_non_quarter_end(tmp_path):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, fiscal_year_end_month) VALUES (?, ?, ?, ?)",
            ('SAMP.N0000', 'Sampath Bank', 'Banks', 12),
        )
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, fiscal_year_end_month) VALUES (?, ?, ?, ?)",
            ('NEWC.N0000', 'New Co', 'Banks', None),
        )
        conn.commit()
        dummy_pdf = tmp_path / 'dummy.pdf'
        dummy_pdf.write_bytes(b'%PDF-1.4\n%%EOF\n')

        # 1) Existing valid FYE=12 must NOT be overwritten by needs_review or non-quarter-end FYE=2
        comp_samp = CompanyRecord(symbol='SAMP.N0000', name='Sampath Bank', sector='Banks', fiscal_year_end_month=12)
        with patch('server.extraction.pipeline.extract_pdf', return_value=_make_ext_result(status='needs_review', fye_month=2)):
            extract_and_save_pdf(str(dummy_pdf), company=comp_samp, prices=[], fiscal_year_hint=2025, period_hint='Annual', recompute=False)
        assert conn.execute("SELECT fiscal_year_end_month FROM companies WHERE symbol='SAMP.N0000'").fetchone()[0] == 12

        # Even auto_verified single report must NOT overwrite an already-populated FYE (reconcile owns changes)
        with patch('server.extraction.pipeline.extract_pdf', return_value=_make_ext_result(status='auto_verified', fye_month=3)):
            extract_and_save_pdf(str(dummy_pdf), company=comp_samp, prices=[], fiscal_year_hint=2025, period_hint='Annual', recompute=False)
        assert conn.execute("SELECT fiscal_year_end_month FROM companies WHERE symbol='SAMP.N0000'").fetchone()[0] == 12

        # 2) Unset FYE=None ignores non-quarter-end (2) and needs_review (12), accepts auto_verified quarter-end (12)
        comp_new = CompanyRecord(symbol='NEWC.N0000', name='New Co', sector='Banks', fiscal_year_end_month=None)
        with patch('server.extraction.pipeline.extract_pdf', return_value=_make_ext_result(status='auto_verified', fye_month=2, symbol='NEWC.N0000')):
            extract_and_save_pdf(str(dummy_pdf), company=comp_new, prices=[], fiscal_year_hint=2025, period_hint='Annual', recompute=False)
        assert conn.execute("SELECT fiscal_year_end_month FROM companies WHERE symbol='NEWC.N0000'").fetchone()[0] is None

        with patch('server.extraction.pipeline.extract_pdf', return_value=_make_ext_result(status='needs_review', fye_month=12, symbol='NEWC.N0000')):
            extract_and_save_pdf(str(dummy_pdf), company=comp_new, prices=[], fiscal_year_hint=2025, period_hint='Annual', recompute=False)
        assert conn.execute("SELECT fiscal_year_end_month FROM companies WHERE symbol='NEWC.N0000'").fetchone()[0] is None

        with patch('server.extraction.pipeline.extract_pdf', return_value=_make_ext_result(status='auto_verified', fye_month=12, symbol='NEWC.N0000')):
            extract_and_save_pdf(str(dummy_pdf), company=comp_new, prices=[], fiscal_year_hint=2025, period_hint='Annual', recompute=False)
        assert conn.execute("SELECT fiscal_year_end_month FROM companies WHERE symbol='NEWC.N0000'").fetchone()[0] == 12
    finally:
        set_db_for_tests(None)
        conn.close()


def test_cloud_sync_quick_sync_preserves_latest_price_date_and_full_updates_it():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        conn.execute(
            "INSERT INTO companies (symbol, name, sector, sync_status) VALUES ('AAA.N0000', 'AAA', 'Banks', 'pending')"
        )
        conn.execute(
            "INSERT INTO prices (symbol, date, open, high, low, close, volume) VALUES ('AAA.N0000', '2026-12-29', 10, 11, 9, 10.5, 1000)"
        )
        conn.commit()

        posted_meta = []

        def fake_poster(table, batch, mode):
            if table == 'sync_metadata':
                posted_meta.extend(batch)
            return True, ''

        # Quick Sync (companies only — no prices_daily): must preserve remote '2026-12-24'
        cloud_sync.push_sync(
            scope='full_resync',
            tables=['companies'],
            _poster=fake_poster,
            _existing_meta_fetcher=lambda: '2026-12-24',
        )
        assert len(posted_meta) == 1
        assert posted_meta[0]['latest_price_date'] == '2026-12-24'

        # Quick Sync when remote latest_price_date is unavailable: omit key rather than writing local 2026-12-29
        posted_meta.clear()
        cloud_sync.push_sync(
            scope='full_resync',
            tables=['companies'],
            _poster=fake_poster,
            _existing_meta_fetcher=lambda: None,
        )
        assert len(posted_meta) == 1
        assert 'latest_price_date' not in posted_meta[0]

        # Full Sync including prices_daily: must advance latest_price_date to local MAX '2026-12-29'
        posted_meta.clear()
        cloud_sync.push_sync(
            scope='full_resync',
            tables=['companies', 'prices_daily'],
            _poster=fake_poster,
            _existing_meta_fetcher=lambda: '2026-12-24',
        )
        assert len(posted_meta) == 1
        assert posted_meta[0]['latest_price_date'] == '2026-12-29'
    finally:
        set_db_for_tests(None)
        conn.close()


def test_normalize_pdf_path_pure_string_case_insensitive():
    a = normalize_pdf_path(r'data\pdfs\HNB.N0000\FY2026\..\FY2026\2026-09-30_Q3.pdf')
    b = normalize_pdf_path('DATA/PDFS/hnb.n0000/fy2026/2026-09-30_q3.pdf')
    assert a == b
    assert normalize_pdf_path('') == ''
    assert normalize_pdf_path(None) == ''


def test_downloader_build_job_detail_exposes_failure_category_counts():
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        items = [
            DownloadPreviewItem(
                key='k1',
                symbol='AAA.N0000',
                company_name='AAA',
                canonical_sector='Banks',
                report_path='cmt/a.pdf',
                file_text='AAA Q1 2025',
                report_type='Quarterly',
                fiscal_year=2025,
                fiscal_period='Q1',
                fiscal_period_label='FY2025 Q1',
                target_path='data/pdfs/AAA.N0000/FY2025/a.pdf',
                already_downloaded=False,
            ),
            DownloadPreviewItem(
                key='k2',
                symbol='BBB.N0000',
                company_name='BBB',
                canonical_sector='Banks',
                report_path='cmt/b.pdf',
                file_text='BBB Q2 2025',
                report_type='Quarterly',
                fiscal_year=2025,
                fiscal_period='Q2',
                fiscal_period_label='FY2025 Q2',
                target_path='data/pdfs/BBB.N0000/FY2025/b.pdf',
                already_downloaded=False,
            ),
        ]
        job = create_download_job(mode='download_and_extract', throttle_ms=1500, items=items)
        job_items = list_download_items(job.id)
        for it in job_items:
            if it.symbol == 'AAA.N0000':
                update_download_item(it.id, status='failed', error='CDN HTTP 403 for cmt/a.pdf')
            else:
                update_download_item(it.id, status='failed', error='ReadTimeout: timed out')
        detail = dl_svc.build_job_detail(job.id)
        assert detail is not None
        assert detail['job']['upstream_blocked_items'] == 1
        assert detail['job']['retryable_failed_items'] == 1
        cats = {i['symbol']: i.get('failure_category') for i in detail['items']}
        assert cats == {'AAA.N0000': 'upstream_blocked', 'BBB.N0000': 'retryable'}
    finally:
        set_db_for_tests(None)
        conn.close()
