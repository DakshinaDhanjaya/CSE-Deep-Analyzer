import asyncio
import hashlib
import io
import json
import sqlite3
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List
import pymupdf
import pytest
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.companies import sync_companies_bulk
from server.db.connection import create_database, set_db_for_tests
from server.db.downloader import (
    create_download_job,
    get_download_job,
    list_download_items,
    list_downloaded_files,
    reset_stale_download_jobs,
    update_download_item,
    update_download_job_status,
)
from server.db.ingestion import enqueue_jobs_bulk, get_queue_counts
from server.db.unmapped_labels import get_top_unmapped_labels
from server.extraction.pipeline import extract_and_save_pdf, extract_pdf
from server.models import (
    CompanyRecord,
    DownloadPreviewItem,
    DownloadScopeConfig,
)
from server.services import downloader as dl_service
from server.services.filings import classify_announcement_record, is_amended_filing
from server.services.sectors import expand_scope_to_companies, normalize_sector, summarize_canonical_sectors


def _make_sample_pdf_bytes(text_lines: List[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for line in text_lines:
        page.insert_text((50, y), line, fontsize=10)
        y += 16
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_tabular_statement_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), 'SAMPLE DIVERSIFIED PLC', fontsize=12)
    page.insert_text((50, 68), 'STATEMENT OF COMPREHENSIVE INCOME', fontsize=11)
    page.insert_text((50, 84), 'For the three months ended 31st March 2026', fontsize=10)
    page.insert_text((50, 100), 'Sri Lanka Rupees thousands', fontsize=9)
    page.insert_text((310, 118), 'Group', fontsize=9)
    page.insert_text((385, 118), 'Group', fontsize=9)
    page.insert_text((455, 118), 'Company', fontsize=9)
    page.insert_text((525, 118), 'Company', fontsize=9)
    page.insert_text((310, 132), '31.03.2026', fontsize=9)
    page.insert_text((385, 132), '31.03.2025', fontsize=9)
    page.insert_text((455, 132), '31.03.2026', fontsize=9)
    page.insert_text((525, 132), '31.03.2025', fontsize=9)
    rows = [
        ('Strange Unrecognized Revenue Line', ['120,000', '100,000', '90,000', '80,000']),
        ('Mystery Operating Outflow Line', ['(40,000)', '(30,000)', '(20,000)', '(15,000)']),
        ('Unusual Net Finance Result', ['15,000', '12,000', '10,000', '8,000']),
    ]
    y = 158
    for lbl, vals in rows:
        page.insert_text((50, y), lbl, fontsize=9)
        for x_pos, val in zip((310, 385, 455, 525), vals):
            page.insert_text((x_pos, y), val, fontsize=9)
        y += 18
    page.insert_text((50, 260), 'The notes form an integral part of these financial statements.', fontsize=8)
    buf = doc.tobytes()
    doc.close()
    return buf


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db: sqlite3.Connection = create_database(':memory:')
    set_db_for_tests(db)
    pdf_dir = tmp_path / 'pdfs'
    pdf_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(dl_service, 'get_default_pdf_dir', lambda: pdf_dir)
    monkeypatch.setattr('server.services.pdf_cache.get_default_pdf_dir', lambda: pdf_dir)
    dl_service.clear_downloader_caches()

    companies = [
        CompanyRecord(symbol='COMB.N0000', name='Commercial Bank', sector='Banks', is_sp_sl20=1, market_cap=100.0, fiscal_year_end_month=12),
        CompanyRecord(symbol='SAMP.N0000', name='Sampath Bank', sector='Banks', is_sp_sl20=1, market_cap=80.0, fiscal_year_end_month=12),
        CompanyRecord(symbol='LOLC.N0000', name='LOLC Holdings', sector='Diversified Financial', is_sp_sl20=1, market_cap=90.0, fiscal_year_end_month=3),
        CompanyRecord(symbol='CFIN.N0000', name='Central Finance', sector='Diversified Financials', is_sp_sl20=0, market_cap=50.0, fiscal_year_end_month=3),
        CompanyRecord(symbol='TKYO.N0000', name='Tokyo Cement', sector='Materials (1510)', is_sp_sl20=0, market_cap=40.0, fiscal_year_end_month=3),
        CompanyRecord(symbol='OSEA.N0000', name='Overseas Realty', sector='Real Estate (6010)', is_sp_sl20=0, market_cap=30.0, fiscal_year_end_month=12),
    ]
    sync_companies_bulk(companies)
    db.execute('UPDATE companies SET fiscal_year_end_month = 12 WHERE symbol IN (?, ?, ?)', ('COMB.N0000', 'SAMP.N0000', 'OSEA.N0000'))
    db.execute('UPDATE companies SET fiscal_year_end_month = 3 WHERE symbol IN (?, ?, ?)', ('LOLC.N0000', 'CFIN.N0000', 'TKYO.N0000'))
    db.commit()

    yield db, pdf_dir, companies

    dl_service.clear_downloader_caches()
    set_db_for_tests(None)
    db.close()


def test_sector_normalization_and_scope_expansion(isolated_env) -> None:
    _, _, companies = isolated_env
    assert normalize_sector('Diversified Financial') == 'Diversified Financials'
    assert normalize_sector('Diversified Financials') == 'Diversified Financials'
    assert normalize_sector('Materials (1510)') == 'Materials'
    assert normalize_sector('Real Estate (6010)') == 'Real Estate Management & Development'
    assert normalize_sector('45103010 - Application Software') == 'Software & Services'
    assert normalize_sector('- Property & Casualty Insurance') == 'Insurance'
    assert normalize_sector('FOOD BEVERAGE & TOBACCO') == 'Food, Beverage & Tobacco'
    assert normalize_sector('Capital Goods.') == 'Capital Goods'

    summaries = summarize_canonical_sectors(companies)
    by_name = {s['name']: s for s in summaries}
    assert by_name['Diversified Financials']['company_count'] == 2
    assert set(by_name['Diversified Financials']['symbols']) == {'LOLC.N0000', 'CFIN.N0000'}

    sector_expanded = expand_scope_to_companies(companies, who_mode='sectors', sectors=['Diversified Financial'])
    assert [c.symbol for c in sector_expanded] == ['LOLC.N0000', 'CFIN.N0000']

    spsl_expanded = expand_scope_to_companies(companies, who_mode='spsl20')
    assert {c.symbol for c in spsl_expanded} == {'COMB.N0000', 'LOLC.N0000', 'SAMP.N0000'}

    comp_expanded = expand_scope_to_companies(companies, who_mode='companies', symbols=['TKYO.N0000'])
    assert [c.symbol for c in comp_expanded] == ['TKYO.N0000']

    all_expanded = expand_scope_to_companies(companies, who_mode='all')
    assert len(all_expanded) == 6


def test_fiscal_period_labels_amended_and_range_filters() -> None:
    march_q4 = {
        'id': 1,
        'path': 'cmt/upload_report_file/lolc_q4_2026.pdf',
        'fileText': 'Interim Financial Statements for the Quarter ended 31st March 2026',
        'uploadedDate': '15 May 2026',
    }
    dec_q1 = dict(march_q4)
    ann_amended = {
        'id': 2,
        'path': 'cmt/upload_report_file/lolc_ann_2025_am.pdf',
        'fileText': 'Amended Annual Report 2024/2025 for the year ended 31st March 2025',
        'uploadedDate': '20 Jul 2025',
    }
    march_q2 = {
        'id': 3,
        'path': 'cmt/upload_report_file/lolc_q2_2027.pdf',
        'fileText': 'Interim Financial Statements for the Quarter ended 30th September 2026',
        'uploadedDate': '10 Nov 2026',
    }

    c_march = classify_announcement_record('LOLC.N0000', march_q4, fye_month=3)
    c_dec = classify_announcement_record('COMB.N0000', dec_q1, fye_month=12)
    c_ann = classify_announcement_record('LOLC.N0000', ann_amended, fye_month=3)
    c_q2 = classify_announcement_record('LOLC.N0000', march_q2, fye_month=3)

    assert c_march is not None and c_march.fiscal_year == 2026 and c_march.fiscal_period == 'Q4'
    assert c_dec is not None and c_dec.fiscal_year == 2026 and c_dec.fiscal_period == 'Q1'
    assert c_ann is not None and c_ann.fiscal_year == 2025 and c_ann.fiscal_period == 'Annual'
    assert c_ann.is_amended is True
    assert is_amended_filing('Revised Interim Financials Q1 2026') is True
    assert c_q2 is not None and c_q2.fiscal_year == 2027 and c_q2.fiscal_period == 'Q2'

    pool = [c_march, c_ann, c_q2]
    orig_ann = classify_announcement_record(
        'LOLC.N0000',
        {
            'id': 4,
            'path': 'cmt/upload_report_file/lolc_ann_2025_orig.pdf',
            'fileText': 'Annual Report 2024/2025 for the year ended 31st March 2025',
            'uploadedDate': '01 Jul 2025',
        },
        fye_month=3,
    )
    assert orig_ann is not None
    superseded = dl_service.filter_classified_filings(
        [orig_ann, c_ann, c_march],
        what='both',
        include_amended=True,
        range_mode='fy_range',
        fy_from=2025,
        fy_to=2027,
    )
    ann_hits = [x for x in superseded if x.report_type == 'Annual']
    assert len(ann_hits) == 1 and ann_hits[0].is_amended is True
    no_amend = dl_service.filter_classified_filings(
        pool,
        what='both',
        include_amended=False,
        range_mode='fy_range',
        fy_from=2025,
        fy_to=2027,
    )
    assert all(not x.is_amended for x in no_amend)
    assert [x.fiscal_period_label for x in no_amend] == ['FY2027 Q2', 'FY2026 Q4']

    latest = dl_service.filter_classified_filings(
        pool,
        what='both',
        include_amended=True,
        range_mode='latest',
    )
    assert [(x.report_type, x.fiscal_period_label) for x in latest] == [
        ('Quarterly', 'FY2027 Q2'),
        ('Annual', 'FY2025 Annual'),
    ]

    last2 = dl_service.filter_classified_filings(
        pool,
        what='both',
        include_amended=True,
        range_mode='last_n_years',
        last_n_years=2,
        ref_year=2026,
    )
    assert {x.fiscal_year for x in last2} == {2025, 2026, 2027}

    last1 = dl_service.filter_classified_filings(
        pool,
        what='both',
        include_amended=True,
        range_mode='last_n_years',
        last_n_years=1,
        ref_year=2026,
    )
    assert {x.fiscal_year for x in last1} == {2026, 2027}

    by_date = dl_service.filter_classified_filings(
        pool,
        what='both',
        include_amended=True,
        range_mode='date_range',
        date_from='2026-01-01',
        date_to='2026-06-30',
    )
    assert [x.period_end_date for x in by_date] == ['2026-03-31']


def test_throttle_enforcement_on_scan_and_download(isolated_env) -> None:
    calls: List[float] = []

    async def fake_feed(symbol: str, _f: str, _t: str) -> List[Dict[str, Any]]:
        calls.append(time.monotonic())
        return []

    async def _run_scan() -> None:
        await dl_service.fetch_company_announcements_cached(
            'COMB.N0000', '2025-01-01', '2026-12-01', min_interval_sec=1.5, feed_fetcher=fake_feed
        )
        await dl_service.fetch_company_announcements_cached(
            'SAMP.N0000', '2025-01-01', '2026-12-01', min_interval_sec=1.5, feed_fetcher=fake_feed
        )
        await dl_service.fetch_company_announcements_cached(
            'COMB.N0000', '2025-01-01', '2026-12-01', min_interval_sec=1.5, feed_fetcher=fake_feed
        )

    asyncio.run(_run_scan())
    assert len(calls) == 2
    assert calls[1] - calls[0] >= 1.45

    dl_times: List[float] = []
    pdf_a = _make_sample_pdf_bytes(['COMB Report A', 'Revenue 1,000'])
    pdf_b = _make_sample_pdf_bytes(['SAMP Report B', 'Revenue 2,000'])

    async def fake_download(report_path: str, _throttle: int) -> bytes:
        dl_times.append(time.monotonic())
        return pdf_a if 'comb' in report_path else pdf_b

    items = [
        DownloadPreviewItem(
            key='COMB.N0000::p1',
            symbol='COMB.N0000',
            company_name='Commercial Bank',
            canonical_sector='Banks',
            report_path='cmt/comb_q1.pdf',
            file_text='Quarter ended 31st March 2026',
            report_type='Quarterly',
            fiscal_year=2026,
            fiscal_period='Q1',
            fiscal_period_label='FY2026 Q1',
            period_end_date='2026-03-31',
            target_path=str(dl_service.build_target_pdf_path(
                symbol='COMB.N0000', fiscal_year=2026, report_type='Quarterly', period_end_date='2026-03-31'
            )),
        ),
        DownloadPreviewItem(
            key='SAMP.N0000::p2',
            symbol='SAMP.N0000',
            company_name='Sampath Bank',
            canonical_sector='Banks',
            report_path='cmt/samp_q1.pdf',
            file_text='Quarter ended 31st March 2026',
            report_type='Quarterly',
            fiscal_year=2026,
            fiscal_period='Q1',
            fiscal_period_label='FY2026 Q1',
            period_end_date='2026-03-31',
            target_path=str(dl_service.build_target_pdf_path(
                symbol='SAMP.N0000', fiscal_year=2026, report_type='Quarterly', period_end_date='2026-03-31'
            )),
        ),
    ]
    job = create_download_job(mode='download_only', throttle_ms=1500, items=items)
    res_job = asyncio.run(dl_service.process_download_job(job.id, downloader_fn=fake_download))
    assert res_job.status == 'completed'
    assert len(dl_times) == 2
    assert dl_times[1] - dl_times[0] >= 1.45


def test_dedupe_resume_retry_and_zip_export(isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
    _, pdf_dir, _ = isolated_env
    shared_pdf = _make_sample_pdf_bytes(['Identical PDF Content For Hash Dedupe', 'Total Assets 500,000'])
    expected_hash = hashlib.sha256(shared_pdf).hexdigest()
    from server.db.settings import save_settings
    save_settings({'offline_mode': False})
    monkeypatch.setattr(dl_service, 'MIN_THROTTLE_MS', 0)

    call_cnt = 0

    async def fake_dl(report_path: str, _t: int) -> bytes:
        nonlocal call_cnt
        call_cnt += 1
        if 'fail_once' in report_path and call_cnt == 2:
            raise RuntimeError('Simulated HTTP 502')
        return shared_pdf

    target_1 = dl_service.build_target_pdf_path(
        symbol='COMB.N0000', fiscal_year=2026, report_type='Quarterly', fiscal_period='Q1', period_end_date='2026-03-31'
    )
    target_2 = dl_service.build_target_pdf_path(
        symbol='COMB.N0000', fiscal_year=2026, report_type='Quarterly', fiscal_period='Q2', period_end_date='2026-06-30'
    )
    target_3 = dl_service.build_target_pdf_path(
        symbol='LOLC.N0000', fiscal_year=2026, report_type='Annual', fiscal_period='Annual', period_end_date='2026-03-31'
    )
    assert target_1 == pdf_dir / 'COMB.N0000' / 'FY2026' / '2026-03-31_Q1.pdf'
    assert target_3 == pdf_dir / 'LOLC.N0000' / 'FY2025-26' / '2026-03-31_Annual.pdf'

    items = [
        DownloadPreviewItem(
            key='k1',
            symbol='COMB.N0000',
            company_name='Commercial Bank',
            canonical_sector='Banks',
            report_path='cmt/dup_a.pdf',
            file_text='Q1',
            report_type='Quarterly',
            fiscal_year=2026,
            fiscal_period='Q1',
            fiscal_period_label='FY2026 Q1',
            period_end_date='2026-03-31',
            target_path=str(target_1),
        ),
        DownloadPreviewItem(
            key='k2',
            symbol='COMB.N0000',
            company_name='Commercial Bank',
            canonical_sector='Banks',
            report_path='cmt/fail_once_dup_b.pdf',
            file_text='Q2',
            report_type='Quarterly',
            fiscal_year=2026,
            fiscal_period='Q2',
            fiscal_period_label='FY2026 Q2',
            period_end_date='2026-06-30',
            target_path=str(target_2),
        ),
        DownloadPreviewItem(
            key='k3',
            symbol='LOLC.N0000',
            company_name='LOLC Holdings',
            canonical_sector='Diversified Financials',
            report_path='cmt/lolc_ann.pdf',
            file_text='Annual Report',
            report_type='Annual',
            fiscal_year=2026,
            fiscal_period='Annual',
            fiscal_period_label='FY2026 Annual',
            period_end_date='2026-03-31',
            target_path=str(target_3),
        ),
    ]

    job = create_download_job(mode='download_only', throttle_ms=1500, items=items)
    job_items = list_download_items(job.id)
    update_download_job_status(job.id, 'running')
    update_download_item(job_items[0].id, status='downloading')
    reset_stale_download_jobs()
    resumed_job = get_download_job(job.id)
    assert resumed_job is not None and resumed_job.status == 'paused'

    update_download_job_status(job.id, 'pending')
    res1 = asyncio.run(dl_service.process_download_job(job.id, downloader_fn=fake_dl))
    assert res1.status == 'completed_with_errors'
    assert res1.completed_items == 2
    assert res1.failed_items == 1

    from server.db.downloader import retry_failed_download_items
    assert retry_failed_download_items(job.id) == 1
    res2 = asyncio.run(dl_service.process_download_job(job.id, downloader_fn=fake_dl))
    assert res2.status == 'completed'
    assert res2.completed_items == 3

    saved_meta = list_downloaded_files('COMB.N0000')
    assert len(saved_meta) == 2
    assert all(m.content_hash == expected_hash for m in saved_meta)
    assert Path(saved_meta[0].local_path).exists()

    detail_items = list_download_items(job.id)
    deduped = [i for i in detail_items if i.deduped_from_path is not None]
    assert len(deduped) == 2

    zip_bytes = dl_service.build_job_zip_bytes(job.id)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
        names = zf.namelist()
        assert len(names) >= 1

    rerun_job = create_download_job(mode='download_only', throttle_ms=1500, items=[items[0]])
    rerun_res = asyncio.run(dl_service.process_download_job(rerun_job.id, downloader_fn=fake_dl))
    assert rerun_res.skipped_items == 1
    assert rerun_res.completed_items == 0


def test_presets_check_new_and_legacy_queue_untouched(isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.db.settings import save_settings
    save_settings({'offline_mode': False})
    monkeypatch.setattr(dl_service, 'MIN_THROTTLE_MS', 0)

    enqueue_jobs_bulk(
        [
            {
                'symbol': 'COMB.N0000',
                'report_path': 'cmt/old_pending_1.pdf',
                'report_type': 'Annual',
                'file_text': 'Annual Report 2024',
            },
            {
                'symbol': 'LOLC.N0000',
                'report_path': 'cmt/old_pending_2.pdf',
                'report_type': 'Quarterly',
                'file_text': 'Interim 2024',
            },
        ]
    )
    assert get_queue_counts()['pending'] == 2

    mock_feed = [
        {
            'id': 101,
            'symbol': 'COMB',
            'path': 'cmt/comb_q3_2026.pdf',
            'fileText': 'Interim Financial Statements for the Quarter ended 30th September 2026',
            'uploadedDate': '12 Nov 2026',
        },
        {
            'id': 102,
            'symbol': 'SAMP',
            'path': 'cmt/samp_ann_2025.pdf',
            'fileText': 'Annual Report 2025',
            'uploadedDate': '15 Mar 2026',
        },
    ]

    async def fake_global_feed(_from: str, _to: str) -> List[Dict[str, Any]]:
        return mock_feed

    monkeypatch.setattr(dl_service, 'get_financial_announcements_feed', fake_global_feed)

    app = create_app()
    with TestClient(app) as client:
        lk = client.get('/api/downloader/lookup')
        assert lk.status_code == 200
        assert lk.json()['sp_sl20_count'] == 3

        preset_cfg = DownloadScopeConfig(
            who_mode='sectors',
            sectors=['Banks'],
            what='both',
            range_mode='latest',
            throttle_ms=1500,
        ).model_dump()
        cr = client.post('/api/downloader/presets', json={'name': 'Banks latest', 'config': preset_cfg})
        assert cr.status_code == 200
        pid = cr.json()['preset']['id']

        lst = client.get('/api/downloader/presets')
        assert len(lst.json()['presets']) == 1

        chk = client.post(f'/api/downloader/presets/{pid}/check-new')
        assert chk.status_code == 200
        chk_data = chk.json()
        assert chk_data['summary']['total_files'] == 2
        assert chk_data['summary']['new_files'] == 2

        prev_saved = dl_service.build_target_pdf_path(
            symbol='COMB.N0000', fiscal_year=2026, report_type='Quarterly', fiscal_period='Q3', period_end_date='2026-09-30'
        )
        prev_saved.parent.mkdir(parents=True, exist_ok=True)
        prev_saved.write_bytes(_make_sample_pdf_bytes(['Already downloaded file']))

        chk2 = client.post(f'/api/downloader/presets/{pid}/check-new')
        assert chk2.status_code == 200
        assert chk2.json()['summary']['total_files'] == 1
        assert chk2.json()['items'][0]['symbol'] == 'SAMP.N0000'

        assert get_queue_counts()['pending'] == 2

        bad_clr = client.post('/api/downloader/legacy-queue/clear', json={'confirm': False})
        assert bad_clr.status_code == 400
        assert get_queue_counts()['pending'] == 2

        ok_clr = client.post('/api/downloader/legacy-queue/clear', json={'confirm': True})
        assert ok_clr.status_code == 200
        assert ok_clr.json()['deleted'] == 2
        assert get_queue_counts()['total'] == 0

        dl_del = client.delete(f'/api/downloader/presets/{pid}')
        assert dl_del.status_code == 200

        lib_res = client.get('/api/downloader/files')
        assert lib_res.status_code == 200
        assert lib_res.json()['count'] == 0

        lib_zip = client.get('/api/downloader/files/export-zip')
        assert lib_zip.status_code == 200
        assert lib_zip.headers['content-type'] == 'application/zip'

        st_bad = client.post('/api/downloader/start', json={'mode': 'download_only', 'throttle_ms': 1500, 'items': []})
        assert st_bad.status_code == 400


def test_needs_review_stores_unmapped_labels_deterministically(isolated_env) -> None:
    _, pdf_dir, _ = isolated_env
    pdf_path = pdf_dir / 'unmapped_test.pdf'
    pdf_path.write_bytes(_make_tabular_statement_pdf_bytes())
    comp = CompanyRecord(symbol='COMB.N0000', name='Commercial Bank', sector='Banks', fiscal_year_end_month=12)
    res = extract_pdf(str(pdf_path), company=comp, symbol='COMB.N0000')
    assert res.extraction_status == 'needs_review'
    issues_with_unmapped = [
        i for i in res.validation_issues
        if i.details and i.details.get('unmapped_labels')
    ]
    assert len(issues_with_unmapped) >= 1
    labels = issues_with_unmapped[0].details['unmapped_labels']
    assert any('Strange Unrecognized Revenue Line' in entry['label'] for entry in labels)
    sample_entry = labels[0]
    assert {'label', 'section', 'statement_type', 'page', 'line_number'} <= set(sample_entry.keys())

    _, saved = extract_and_save_pdf(str(pdf_path), company=comp, recompute=False)
    assert saved is not None
    top_unmapped = get_top_unmapped_labels(limit=10)
    assert any(u['label'] == 'Strange Unrecognized Revenue Line' and u['companies_count'] == 1 for u in top_unmapped)


def test_pdf_library_organize_dedupe_and_undo(isolated_env, tmp_path: Path) -> None:
    from server.db.reports import upsert_report
    from server.services.pdf_library import (
        apply_reorganization_plan,
        build_reorganization_plan,
        compute_file_sha256,
        get_library_tree,
        undo_reorganization,
    )

    _, pdf_dir, _ = isolated_env
    shared_bytes = _make_sample_pdf_bytes(['COMMERCIAL BANK OF CEYLON PLC', 'Annual Report 2025', 'For the year ended 31 December 2025'])
    flat_a = pdf_dir / 'cmt__upload_report_file__369_1001.pdf'
    flat_b = pdf_dir / 'cmt__upload_report_file__369_1002.pdf'
    flat_a.write_bytes(shared_bytes)
    flat_b.write_bytes(shared_bytes)
    upsert_report(
        {
            'symbol': 'COMB.N0000',
            'fiscal_year': 2025,
            'period': 'Annual',
            'level': 'Group',
            'status': 'valid',
            'extraction_status': 'auto_verified',
            'pdf_path': str(flat_a),
            'period_end_date': '2025-12-31',
        }
    )

    plan_csv = tmp_path / 'plan.csv'
    manifest_json = tmp_path / 'manifest.json'
    plan = build_reorganization_plan(pdf_dir=pdf_dir, plan_csv_path=plan_csv)
    assert plan_csv.exists()
    assert sum(1 for e in plan if e.action == 'move') == 1
    assert sum(1 for e in plan if e.action == 'deduplicate') == 1

    res = apply_reorganization_plan(pdf_dir=pdf_dir, plan_csv_path=plan_csv, manifest_json_path=manifest_json)
    assert res['moved'] == 1
    assert res['deduplicated'] == 1
    expected_new = pdf_dir / 'COMB.N0000' / 'FY2025' / '2025-12-31_Annual.pdf'
    assert expected_new.exists()
    assert not flat_a.exists()
    assert not flat_b.exists()
    assert compute_file_sha256(expected_new) == hashlib.sha256(shared_bytes).hexdigest()

    tree = get_library_tree()
    assert tree['total_files'] >= 1

    undo_res = undo_reorganization(manifest_json_path=manifest_json)
    assert undo_res['restored_files'] >= 1
    assert flat_a.exists()
