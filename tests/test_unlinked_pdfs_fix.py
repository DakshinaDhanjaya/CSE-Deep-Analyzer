from server.db.companies import upsert_company
from server.db.connection import create_database, set_db_for_tests
from server.db.reports import upsert_report
from server.models import CompanyRecord
from server.services import pipeline_counts, tier3_backfill


def _ensure_downloaded_files_table(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS downloaded_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT,
            fiscal_year INTEGER,
            fiscal_period TEXT,
            report_type TEXT,
            local_path TEXT
        )
        """
    )
    conn.commit()


def test_file_metrics_excludes_duplicate_covered_from_unlinked_count():
    m = pipeline_counts.compute_file_extraction_metrics(
        disk_pdfs=5650,
        extracted_pdfs=5440,
        duplicate_covered_pdfs=175,
        unlinked_pdfs=35,
        verified_pdfs=4900,
        partial_pdfs=300,
        failed_pdfs=240,
    )
    assert m['total_pdf_files_on_disk'] == 5650
    assert m['extracted_reports_count'] == 5440
    assert m['duplicate_covered_pdfs'] == 175
    assert m['unlinked_pdfs_count'] == 35
    assert m['files_extracted_pct'] == 99.4  # (5440 + 175) / 5650


def test_reconciliation_and_extract_unlinked_align_and_decrement(monkeypatch, tmp_path):
    conn = create_database(':memory:')
    set_db_for_tests(conn)
    try:
        _ensure_downloaded_files_table(conn)
        upsert_company(CompanyRecord(symbol='AAA.N0000', name='Alpha PLC', sector='Banks'))
        upsert_company(CompanyRecord(symbol='BLU.N0000', name='Blue Voting', sector='Banks'))
        upsert_company(CompanyRecord(symbol='BLU.X0000', name='Blue NV', sector='Banks'))

        p_linked = tmp_path / '2024-12-31_Annual.pdf'
        p_dup_fy = tmp_path / '2024-03-31_Annual.pdf'
        p_dup_dt = tmp_path / '2025-12-31_Q4.pdf'
        p_dup_sib = tmp_path / 'blue_q1.pdf'
        p_action = tmp_path / '2026-09-30_Q3.pdf'
        for p in (p_linked, p_dup_fy, p_dup_dt, p_dup_sib, p_action):
            p.write_bytes(b'%PDF-1.4\n')

        # Existing verified report for AAA 2024 Annual (linked via slash-normalized variant)
        upsert_report({
            'symbol': 'AAA.N0000', 'fiscal_year': 2024, 'period': 'Annual', 'level': 'Group',
            'period_end_date': '2024-12-31', 'status': 'valid', 'extraction_status': 'auto_verified',
            'pdf_path': str(p_linked).replace('\\', '/'),
        })
        # Existing verified report matching p_dup_dt by (symbol, period_end_date)
        upsert_report({
            'symbol': 'AAA.N0000', 'fiscal_year': 2026, 'period': 'Q3', 'level': 'Group',
            'period_end_date': '2025-12-31', 'status': 'valid', 'extraction_status': 'auto_verified',
            'pdf_path': str(p_linked),
        })
        # Existing verified sibling BLU.X0000 2025 Q1
        upsert_report({
            'symbol': 'BLU.X0000', 'fiscal_year': 2025, 'period': 'Q1', 'level': 'Group',
            'period_end_date': '2025-03-31', 'status': 'valid', 'extraction_status': 'auto_verified',
            'pdf_path': str(tmp_path / 'other_blue.pdf'),
        })

        # Tracked files on disk: 1 linked + 3 duplicate/covered + 1 genuinely actionable unlinked
        conn.executemany(
            """
            INSERT INTO downloaded_files
            (id, symbol, report_path, report_type, fiscal_year, fiscal_period, local_path, content_hash, file_size_bytes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ('df-1', 'AAA.N0000', '/r/1', 'Annual', 2024, 'Annual', str(p_linked), 'h1', 10, '2026-12-26T00:00:00Z'),
                ('df-2', 'AAA.N0000', '/r/2', 'Annual', 2024, 'Q1', str(p_dup_fy), 'h2', 10, '2026-12-26T00:00:00Z'),
                ('df-3', 'AAA.N0000', '/r/3', 'Quarterly', 2025, 'Q4', str(p_dup_dt), 'h3', 10, '2026-12-26T00:00:00Z'),
                ('df-4', 'BLU.N0000', '/r/4', 'Quarterly', 2025, 'Q1', str(p_dup_sib), 'h4', 10, '2026-12-26T00:00:00Z'),
                ('df-5', 'AAA.N0000', '/r/5', 'Quarterly', 2026, 'Q2', str(p_action), 'h5', 10, '2026-12-26T00:00:00Z'),
            ],
        )
        conn.commit()

        monkeypatch.setattr(pipeline_counts, '_count_disk_pdfs_cached', lambda _: 5)

        before = pipeline_counts.compute_pipeline_reconciliation()
        assert before['unlinked_pdfs'] == 1
        assert before['unlinked_pdfs_count'] == 1
        assert before['duplicate_covered_pdfs'] == 3

        # Run worker: must process ONLY p_action (1 item), skipping the 3 duplicate/covered PDFs
        processed_paths = []

        def fake_extract(lp, company, prices, fiscal_year_hint=None, period_hint=None, recompute=False, gemini_fallback=False):
            processed_paths.append(lp)
            upsert_report({
                'symbol': company.symbol,
                'fiscal_year': fiscal_year_hint or 2026,
                'period': period_hint or 'Q2',
                'level': 'Group',
                'status': 'needs_review',
                'extraction_status': 'needs_review',
                'pdf_path': lp,
            })
            return type('Res', (), {'extraction_status': 'needs_review'})(), None

        monkeypatch.setattr('server.extraction.pipeline.extract_and_save_pdf', fake_extract)
        tier3_backfill._run_extract_unlinked_worker(job_id=None, limit=100)

        assert processed_paths == [str(p_action)]

        after = pipeline_counts.compute_pipeline_reconciliation()
        assert after['unlinked_pdfs'] == 0
        assert after['unlinked_pdfs_count'] == 0
        assert after['duplicate_covered_pdfs'] == 3
    finally:
        set_db_for_tests(None)
        conn.close()
