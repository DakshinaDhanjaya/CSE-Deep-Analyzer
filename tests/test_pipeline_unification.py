"""Regression tests for unified Data Coverage <-> Downloader pipeline backend."""
from __future__ import annotations

import time
from pathlib import Path
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import close_db, get_db, set_db_for_tests, transaction
import server.routes.downloader as dl_route
import server.routes.extraction_tier3 as t3_route
from server.services.ops_jobs import reset_ops_jobs_for_tests
from server.services.pipeline_counts import compute_file_extraction_metrics, normalize_pdf_path
import server.services.tier3_backfill as t3_svc


def _setup_temp_db(monkeypatch, tmp_path: Path):
    db_file = tmp_path / 'unify_test.db'
    set_db_for_tests(None)
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    db = get_db()
    pdf_linked = tmp_path / 'linked.pdf'
    pdf_linked.write_bytes(b'%PDF-1.4\nlinked\n')
    pdf_unlinked = tmp_path / 'unlinked.pdf'
    pdf_unlinked.write_bytes(b'%PDF-1.4\nunlinked\n')

    with transaction(db):
        db.execute(
            "INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('HNB.N0000', 'Hatton National Bank', 'Banks, Finance & Insurance', 1)"
        )
        db.execute(
            "INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('DIPD.N0000', 'Dipped Products', 'Materials', 0)"
        )
        # Non-common share class must be excluded everywhere
        db.execute(
            "INSERT INTO companies (symbol, name, sector, is_sp_sl20) VALUES ('TEST.R0000', 'Rights Test', 'Materials', 0)"
        )
        # Both Group & Company rows for same (symbol, fy, period) to verify dedupe
        db.execute(
            """INSERT INTO reports (
                id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path,
                revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow,
                created_at
            ) VALUES ('r1', 'HNB.N0000', 2025, 'Annual', 'Group', 'valid', 'auto_verified', ?,
                      100, 30, 20, 4.0, 500, 200, 300, 25, '2026-01-01T00:00:00Z')""",
            (str(pdf_linked),),
        )
        db.execute(
            """INSERT INTO reports (
                id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path,
                revenue, ebit, net_profit, eps, total_assets, total_equity, total_liabilities, operating_cash_flow,
                created_at
            ) VALUES ('r2', 'HNB.N0000', 2025, 'Annual', 'Company', 'needs_review', 'needs_review', ?,
                      90, 25, 18, 3.6, 480, 190, 290, 20, '2026-01-01T00:00:00Z')""",
            (str(pdf_linked),),
        )
        # Tracked downloaded files: 1 linked, 1 unlinked on disk, 1 missing on disk
        db.execute(
            """INSERT INTO downloaded_files (id, symbol, report_path, report_type, local_path, content_hash, file_size_bytes, created_at)
               VALUES ('d1', 'HNB.N0000', 'a.pdf', 'Annual', ?, 'h1', 10, '2026-01-01T00:00:00Z')""",
            (str(pdf_linked),),
        )
        db.execute(
            """INSERT INTO downloaded_files (id, symbol, report_path, report_type, local_path, content_hash, file_size_bytes, created_at)
               VALUES ('d2', 'DIPD.N0000', 'b.pdf', 'Annual', ?, 'h2', 10, '2026-01-01T00:00:00Z')""",
            (str(pdf_unlinked),),
        )
        db.execute(
            """INSERT INTO downloaded_files (id, symbol, report_path, report_type, local_path, content_hash, file_size_bytes, created_at)
               VALUES ('d3', 'DIPD.N0000', 'c.pdf', 'Annual', ?, 'h3', 10, '2026-01-01T00:00:00Z')""",
            (str(tmp_path / 'gone.pdf'),),
        )
    return db_file, pdf_linked, pdf_unlinked


def test_shared_counts_match_across_coverage_ingestion_and_downloader(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    try:
        client = TestClient(create_app())
        ver = client.get('/api/extraction/verification-summary')
        ing = client.get('/api/ingestion/status')
        dl = client.get('/api/downloader/jobs')
        assert ver.status_code == 200 and ing.status_code == 200 and dl.status_code == 200

        vr = ver.json()['reconciliation']
        ir = ing.json()['reconciliation']
        dr = dl.json()['pipeline_counts']

        for key in (
            'total_companies',
            'covered_companies',
            'missing_companies',
            'total_unique_reports',
            'complete_reports',
            'partial_reports',
            'unverified_reports',
            'unlinked_pdfs',
            'unlinked_missing_on_disk',
            'actionable_queue',
        ):
            assert vr[key] == ir[key] == dr[key], f'Mismatch on {key}: ver={vr[key]} ing={ir[key]} dl={dr[key]}'

        assert vr['total_companies'] == 2
        assert vr['covered_companies'] == 1
        assert vr['missing_companies'] == 1
        assert vr['total_unique_reports'] == 1
        assert vr['complete_reports'] == 1
        # Only existing unlinked PDF on disk counts as actionable unlinked_pdfs
        assert vr['unlinked_pdfs'] == 1
        assert vr['unlinked_missing_on_disk'] == 1
        assert vr['actionable_queue'] == 1

        # File-level extraction & clean-read metrics match across summary and ingestion routes
        for key in (
            'total_pdf_files_on_disk',
            'extracted_reports_count',
            'unlinked_pdfs_count',
            'verified_count',
            'partial_count',
            'failed_count',
            'files_extracted_pct',
            'verified_of_extracted_pct',
            'overall_clean_read_pct',
        ):
            assert vr[key] == ir[key], f'Mismatch on file metric {key}: ver={vr[key]} ing={ir[key]}'
            assert 0.0 <= float(vr[key]) <= 100.0 if key.endswith('_pct') else vr[key] >= 0

        # Sector normalization must match Downloader canonical sector names (no raw comma-separated string)
        hnb_row = next(r for r in ing.json()['coverage'] if r['symbol'] == 'HNB.N0000')
        assert hnb_row['sector'] in ('Banks', 'Diversified Financials')
    finally:
        set_db_for_tests(None)


def test_normalize_pdf_path_handles_relative_and_case_variants(tmp_path):
    f = tmp_path / 'Sample.PDF'
    f.write_bytes(b'%PDF-1.4\n')
    rel = Path('.').resolve()
    assert normalize_pdf_path(str(f)) == normalize_pdf_path(str(f).lower())
    assert normalize_pdf_path(None) == ''
    assert normalize_pdf_path('   ') == ''
    assert normalize_pdf_path(str(rel)) != ''


def test_coverage_and_downloader_heavy_routes_are_non_blocking_and_unified(tmp_path, monkeypatch):
    _setup_temp_db(monkeypatch, tmp_path)
    reset_ops_jobs_for_tests()
    try:
        client = TestClient(create_app())

        monkeypatch.setattr(
            t3_route,
            'retry_single_report_tier3',
            lambda rid: (time.sleep(0.35) or {'ok': True, 'message': f'Retried {rid}'}),
        )
        monkeypatch.setattr(
            t3_route,
            'enable_and_verify_all_keys',
            lambda include_manual=True, exhausted_only=False, progress_cb=None: (
                time.sleep(0.35) or {'ready_count': 2, 'total_checked': 2, 'exhausted_count': 0, 'error_count': 0}
            ),
        )
        monkeypatch.setattr(
            dl_route,
            'apply_reorganization_plan',
            lambda: (time.sleep(0.35) or {'moved': 1, 'deduplicated': 0, 'conflicts': 0}),
        )

        # Warm cached disk PDF count before measuring non-blocking HTTP latency
        client.get('/api/ingestion/status')

        t0 = time.monotonic()
        r1 = client.post('/api/extraction/tier3-retry-single/r2?background=true')
        r2 = client.post('/api/keys/enable-and-verify-all?background=true', json={'include_manual': True})
        r3 = client.post('/api/downloader/library/reorganize-apply?background=true')
        r_health = client.get('/api/health')
        r_ing = client.get('/api/ingestion/status')
        elapsed = time.monotonic() - t0

        assert r1.status_code == 202
        assert r2.status_code == 202
        assert r3.status_code == 202
        assert r_health.status_code == 200
        assert r_ing.status_code == 200
        # Combined mock worker sleeps = 1.05s; instant HTTP 202 + responsive health/status must return well under 0.6s
        assert elapsed < 0.60

        # All 3 must appear in unified pipeline_jobs with correct source_hub
        ops_resp = client.get('/api/ops/jobs').json()
        pipe_map = {p['job_key']: p for p in ops_resp['pipeline_jobs']}
        assert pipe_map['tier3_single:r2']['source_hub'] == 'coverage'
        assert pipe_map['verify_all_keys']['source_hub'] == 'coverage'
        assert pipe_map['library_reorg_apply']['source_hub'] == 'downloader'

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            cur = client.get('/api/ops/jobs').json()
            if cur['active_count'] == 0:
                break
            time.sleep(0.03)

        final_map = {p['job_key']: p for p in client.get('/api/ops/jobs').json()['pipeline_jobs']}
        assert final_map['tier3_single:r2']['state'] == 'completed'
        assert final_map['verify_all_keys']['state'] == 'completed'
        assert final_map['library_reorg_apply']['state'] == 'completed'
    finally:
        set_db_for_tests(None)


def test_extract_unlinked_pause_resume_and_unified_cancel(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    try:
        client = TestClient(create_app())
        r_pause = client.post('/api/extraction/extract-unlinked/pause')
        assert r_pause.status_code == 200
        assert r_pause.json()['status']['state'] == 'paused'

        r_resume = client.post('/api/extraction/extract-unlinked/resume')
        assert r_resume.status_code == 200
        assert r_resume.json()['status']['state'] == 'running'

        r_cancel = client.post('/api/ops/jobs/extract_unlinked/cancel')
        assert r_cancel.status_code == 200
        assert r_cancel.json()['success'] is True
        st = client.get('/api/extraction/extract-unlinked/status').json()
        assert st['state'] == 'stopping'
    finally:
        t3_svc._unlinked_ctrl.reset('idle')
        set_db_for_tests(None)


def test_retry_single_and_ops_job_surface_structured_outcome_summaries(monkeypatch, tmp_path):
    _setup_temp_db(monkeypatch, tmp_path)
    reset_ops_jobs_for_tests()
    try:
        # Mock AI extraction returning None -> clean structured failed outcome (never silent ok)
        monkeypatch.setattr(
            t3_svc,
            'extract_with_tier3_ai',
            lambda **kwargs: (None, {'error': 'quota_exhausted'}),
        )
        res_fail = t3_svc.retry_single_report_tier3('r2')
        assert res_fail['ok'] is False
        assert res_fail['outcome'] == 'failed'
        assert res_fail['before_status'] == 'needs_review'
        assert res_fail['after_status'] == 'needs_review'
        assert 'quota_exhausted' in res_fail['summary']
        assert res_fail['fields_updated'] == 0

        # Non-existent report returns structured failed outcome cleanly
        res_missing = t3_svc.retry_single_report_tier3('does_not_exist')
        assert res_missing['ok'] is False
        assert res_missing['outcome'] == 'failed'
        assert res_missing['error_reason']

        # When wrapped in background ops_jobs, ok=False must mark job state=failed and surface summary
        client = TestClient(create_app())
        r = client.post('/api/extraction/tier3-retry-single/r2?background=true')
        assert r.status_code == 202
        deadline = time.monotonic() + 3.0
        snap = None
        while time.monotonic() < deadline:
            pjs = client.get('/api/ops/jobs').json()['pipeline_jobs']
            snap = next((p for p in pjs if p['job_key'] == 'tier3_single:r2'), None)
            if snap and not snap['running']:
                break
            time.sleep(0.03)
        assert snap is not None
        assert snap['state'] == 'failed'
        assert snap['outcome'] == 'failed'
        assert 'quota_exhausted' in (snap['summary'] or '')
    finally:
        set_db_for_tests(None)


def test_file_extraction_metrics_zero_unlinked_and_clamp():
    # 0 files edge case (no ZeroDivisionError)
    z = compute_file_extraction_metrics(
        disk_pdfs=0,
        extracted_pdfs=0,
        unlinked_pdfs=0,
        verified_pdfs=0,
        partial_pdfs=0,
        failed_pdfs=0,
    )
    assert z['total_pdf_files_on_disk'] == 0
    assert z['files_extracted_pct'] == 0.0
    assert z['verified_of_extracted_pct'] == 0.0
    assert z['overall_clean_read_pct'] == 0.0
    assert z['unlinked_pdfs_count'] == 0

    # Real-world shape with non-zero unlinked PDFs
    live = compute_file_extraction_metrics(
        disk_pdfs=5650,
        extracted_pdfs=5441,
        unlinked_pdfs=209,
        verified_pdfs=4848,
        partial_pdfs=415,
        failed_pdfs=178,
    )
    assert live['total_pdf_files_on_disk'] == 5650
    assert live['verified_count'] + live['partial_count'] + live['failed_count'] == live['extracted_reports_count']
    assert live['extracted_reports_count'] + live['unlinked_pdfs_count'] == live['total_pdf_files_on_disk']
    assert live['files_extracted_pct'] == 96.3
    assert live['verified_of_extracted_pct'] == 89.1
    assert live['overall_clean_read_pct'] == 85.8

    # Overflow / inconsistent inputs must strictly clamp <= 100.0%
    clamped = compute_file_extraction_metrics(
        disk_pdfs=10,
        extracted_pdfs=100,
        unlinked_pdfs=0,
        verified_pdfs=150,
        partial_pdfs=50,
        failed_pdfs=25,
    )
    assert clamped['total_pdf_files_on_disk'] == 100
    assert clamped['verified_count'] == 100
    assert clamped['partial_count'] == 0
    assert clamped['failed_count'] == 0
    assert clamped['files_extracted_pct'] == 100.0
    assert clamped['verified_of_extracted_pct'] == 100.0
    assert clamped['overall_clean_read_pct'] == 100.0
    assert clamped['unlinked_pdfs_count'] == 0
