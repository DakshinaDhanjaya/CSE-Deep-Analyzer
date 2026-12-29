import asyncio
import pytest

from server.db.connection import create_database, set_db_for_tests
from server.db.downloader import create_download_job, list_download_items, retry_failed_download_items, update_download_item
from server.models import CompanyRecord, DownloadPreviewItem
from server.services import downloader as dl_svc
from server.services.job_runtime import PDF_EXTRACT_SEM


def test_classify_download_error_separates_upstream_blocked_and_retryable():
    assert dl_svc.classify_download_error("CDN HTTP 403 for cmt/upload_report_file/123.pdf") == "upstream_blocked"
    assert dl_svc.classify_download_error("CDN HTTP 404 for upload_report_file/999.pdf") == "upstream_blocked"
    assert dl_svc.classify_download_error("CDN HTTP 410 Gone") == "upstream_blocked"
    assert dl_svc.classify_download_error("list index out of range") == "retryable"
    assert dl_svc.classify_download_error("ReadTimeout: timed out") == "retryable"
    assert dl_svc.classify_download_error("CDN HTTP 503") == "retryable"
    assert dl_svc.classify_download_error(None) is None
    assert dl_svc.classify_download_error("") is None


def test_retry_failed_download_items_skips_403_by_default():
    conn = create_database(":memory:")
    set_db_for_tests(conn)
    try:
        items = [
            DownloadPreviewItem(
                key="k1",
                symbol="AAA.N0000",
                company_name="AAA",
                canonical_sector="Banks",
                report_path="cmt/a.pdf",
                file_text="AAA Q1 2025",
                report_type="Quarterly",
                fiscal_year=2025,
                fiscal_period="Q1",
                fiscal_period_label="FY2025 Q1",
                target_path="data/pdfs/AAA.N0000/FY2025/a.pdf",
                already_downloaded=False,
            ),
            DownloadPreviewItem(
                key="k2",
                symbol="BBB.N0000",
                company_name="BBB",
                canonical_sector="Banks",
                report_path="cmt/b.pdf",
                file_text="BBB Q2 2025",
                report_type="Quarterly",
                fiscal_year=2025,
                fiscal_period="Q2",
                fiscal_period_label="FY2025 Q2",
                target_path="data/pdfs/BBB.N0000/FY2025/b.pdf",
                already_downloaded=False,
            ),
        ]
        job = create_download_job(mode="download_and_extract", throttle_ms=500, items=items)
        job_items = list_download_items(job.id)
        item_403 = next(i for i in job_items if i.symbol == "AAA.N0000")
        item_retry = next(i for i in job_items if i.symbol == "BBB.N0000")
        update_download_item(item_403.id, status="failed", error="CDN HTTP 403 for cmt/a.pdf")
        update_download_item(item_retry.id, status="failed", error="list index out of range")

        # Default retry skips upstream-blocked 403
        cnt_default = retry_failed_download_items(job.id)
        assert cnt_default == 1
        after = {i.symbol: i.status for i in list_download_items(job.id)}
        assert after["AAA.N0000"] == "failed"
        assert after["BBB.N0000"] == "pending"

        # Explicit opt-in includes 403
        cnt_all = retry_failed_download_items(job.id, include_upstream_blocked=True)
        assert cnt_all == 1
        after2 = {i.symbol: i.status for i in list_download_items(job.id)}
        assert after2["AAA.N0000"] == "pending"
    finally:
        set_db_for_tests(None)
        conn.close()


def test_run_download_extraction_isolated_timeout_releases_semaphore(monkeypatch):
    async def _fake_timeout(*args, **kwargs):
        raise asyncio.TimeoutError("worker hung")

    monkeypatch.setattr(dl_svc, "run_pdf_task_async", _fake_timeout)
    comp = CompanyRecord(symbol="TST.N0000", name="Test Co", sector="Banks")

    before_val = PDF_EXTRACT_SEM._value
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(
            dl_svc.run_download_extraction_isolated(
                "dummy.pdf",
                company=comp,
                prices=[],
                fiscal_year_hint=2025,
                period_hint="Q1",
                timeout_sec=0.05,
            )
        )
    # Semaphore must always be released even on timeout/error
    assert PDF_EXTRACT_SEM._value == before_val
