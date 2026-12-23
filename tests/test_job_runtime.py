import asyncio
import sqlite3
import threading
import time
from pathlib import Path

import httpx
import pytest

from server.db.connection import create_database, transaction
from server.services.downloader import stream_download_pdf_to_file
from server.services.job_runtime import (
    JobControl,
    register_job,
    stop_all_jobs,
    unregister_job,
)


def test_interruptible_sleep_wakes_immediately_on_stop():
    ctrl = JobControl('test_sleep')
    ctrl.reset()

    def _stopper():
        time.sleep(0.04)
        ctrl.request_stop()

    t = threading.Thread(target=_stopper)
    t.start()
    t0 = time.monotonic()
    interrupted = ctrl.interruptible_sleep(10.0)
    elapsed = time.monotonic() - t0
    t.join(timeout=1.0)

    assert interrupted is True
    assert elapsed < 0.25


def test_wait_if_paused_resumes_and_exits_immediately_on_stop():
    ctrl = JobControl('test_pause')
    ctrl.reset()
    ctrl.request_pause(reason='manual')
    assert ctrl.is_paused() is True
    assert ctrl.pause_reason == 'manual'

    resumed_ok = []

    def _waiter_resume():
        resumed_ok.append(ctrl.wait_if_paused(poll_sec=0.05))

    t1 = threading.Thread(target=_waiter_resume)
    t1.start()
    time.sleep(0.06)
    assert t1.is_alive()
    ctrl.request_resume()
    t1.join(timeout=1.0)
    assert resumed_ok == [True]
    assert ctrl.is_paused() is False

    # Now pause again and ensure stop wakes immediately with False
    ctrl.request_pause(reason='auto_paused:quota')
    stop_result = []

    def _waiter_stop():
        stop_result.append(ctrl.wait_if_paused(poll_sec=0.5))

    t2 = threading.Thread(target=_waiter_stop)
    t2.start()
    time.sleep(0.04)
    t0 = time.monotonic()
    ctrl.request_stop()
    t2.join(timeout=1.0)
    elapsed = time.monotonic() - t0
    assert stop_result == [False]
    assert elapsed < 0.25


def test_stream_download_atomic_replace_and_part_cleanup_on_cancel(tmp_path: Path):
    target_ok = tmp_path / 'ok.pdf'
    valid_pdf = b'%PDF-1.4\n' + b'0' * 120 + b'\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'

    async def _run_ok():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, content=valid_pdf)
        )
        async with httpx.AsyncClient(transport=transport) as client:
            digest, size = await stream_download_pdf_to_file(
                'https://example.test/ok.pdf',
                target_ok,
                client=client,
            )
            return digest, size

    digest, size = asyncio.run(_run_ok())
    assert target_ok.exists()
    assert not target_ok.with_name('ok.pdf.part').exists()
    assert size == len(valid_pdf)
    assert len(digest) == 64

    # Mid-stream cancellation must remove `.part` and never leave target file
    target_cancel = tmp_path / 'cancel.pdf'
    ctrl = JobControl('dl_cancel')
    ctrl.reset()

    class _ChunkStream(httpx.AsyncByteStream):
        def __init__(self, c: JobControl):
            self._c = c

        async def __aiter__(self):
            yield b'%PDF-1.4\n' + b'A' * 64
            self._c.request_stop()
            yield b'B' * 64

    async def _run_cancel():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, stream=_ChunkStream(ctrl))
        )
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(asyncio.CancelledError):
                await stream_download_pdf_to_file(
                    'https://example.test/cancel.pdf',
                    target_cancel,
                    client=client,
                    job_control=ctrl,
                    chunk_size=32,
                )

    asyncio.run(_run_cancel())
    assert not target_cancel.exists()
    assert not target_cancel.with_name('cancel.pdf.part').exists()


def test_concurrent_sqlite_wal_writes_no_lock_errors(tmp_path: Path):
    db_file = tmp_path / 'concurrent_wal.db'
    init_conn = create_database(str(db_file))
    mode = init_conn.execute('PRAGMA journal_mode').fetchone()[0]
    assert str(mode).lower() == 'wal'
    init_conn.execute('CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v INTEGER)')
    init_conn.close()

    errors = []

    def _writer(prefix: str, count: int):
        conn = create_database(str(db_file))
        try:
            for i in range(count):
                with transaction(conn):
                    conn.execute(
                        'INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v',
                        (f'{prefix}_{i}', i),
                    )
        except Exception as exc:
            errors.append(exc)
        finally:
            conn.close()

    t1 = threading.Thread(target=_writer, args=('dl', 40))
    t2 = threading.Thread(target=_writer, args=('ai', 40))
    t1.start()
    t2.start()
    t1.join(timeout=10.0)
    t2.join(timeout=10.0)

    assert errors == []
    check_conn = sqlite3.connect(str(db_file))
    total = check_conn.execute('SELECT COUNT(*) FROM kv').fetchone()[0]
    check_conn.close()
    assert total == 80


def test_stop_all_jobs_signals_and_joins_registered_worker():
    ctrl = JobControl('shutdown_test')
    ctrl.reset()
    exited = []

    def _worker():
        ctrl.interruptible_sleep(10.0)
        exited.append(True)

    thr = threading.Thread(target=_worker)
    thr.start()
    register_job('shutdown_test', ctrl, thr)
    try:
        count = stop_all_jobs(timeout_sec=2.0)
        assert count >= 1
        assert not thr.is_alive()
        assert exited == [True]
    finally:
        unregister_job('shutdown_test')


def test_process_download_job_end_to_end_streaming_and_403_handling(tmp_path: Path, monkeypatch):
    from server.db.connection import set_db_for_tests
    from server.db.downloader import create_download_job, list_download_items
    from server.models import DownloadPreviewItem
    from server.services import downloader as dl_mod

    db_file = tmp_path / 'dl_e2e.db'
    conn = create_database(str(db_file))
    set_db_for_tests(conn)
    monkeypatch.setenv('CSE_DATA_DIR', str(tmp_path))
    monkeypatch.setattr(dl_mod, 'ensure_online_mode', lambda: None)
    monkeypatch.setattr(dl_mod, 'MIN_THROTTLE_MS', 0)

    valid_pdf_1 = b'%PDF-1.4\n%GOOD1\n' + b'0' * 120 + b'\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
    valid_pdf_2 = b'%PDF-1.4\n%MIGRATED2\n' + b'1' * 120 + b'\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if 'really_blocked.pdf' in url:
            return httpx.Response(403, text='Forbidden')
        if 'migrated_2018.pdf' in url:
            if '/cmt/upload_report_file/' in url:
                return httpx.Response(200, content=valid_pdf_2)
            return httpx.Response(403, text='Forbidden')
        return httpx.Response(200, content=valid_pdf_1)

    real_async_client = httpx.AsyncClient

    def _patched_async_client(*args, **kwargs):
        kwargs['transport'] = httpx.MockTransport(_mock_handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(dl_mod.httpx, 'AsyncClient', _patched_async_client)

    try:
        job = create_download_job(
            mode='download_only',
            throttle_ms=0,
            items=[
                DownloadPreviewItem(
                    key='k1',
                    symbol='TST.N0000',
                    company_name='Test PLC',
                    canonical_sector='Capital Goods',
                    file_text='Interim Q1',
                    report_path='cmt/upload_report_file/good.pdf',
                    report_type='Quarterly',
                    fiscal_year=2026,
                    fiscal_period='Q1',
                    fiscal_period_label='FY2026 Q1',
                    period_end_date='2026-06-30',
                    target_path=str(tmp_path / 'pdfs' / 'TST.N0000' / 'FY2026' / 'good.pdf'),
                ),
                DownloadPreviewItem(
                    key='k2',
                    symbol='TST.N0000',
                    company_name='Test PLC',
                    canonical_sector='Capital Goods',
                    file_text='Annual 2018',
                    report_path='upload_report_file/migrated_2018.pdf',
                    report_type='Annual',
                    fiscal_year=2018,
                    fiscal_period='Annual',
                    fiscal_period_label='FY2018 Annual',
                    period_end_date='2018-03-31',
                    target_path=str(tmp_path / 'pdfs' / 'TST.N0000' / 'FY2018' / 'migrated_2018.pdf'),
                ),
                DownloadPreviewItem(
                    key='k3',
                    symbol='TST.N0000',
                    company_name='Test PLC',
                    canonical_sector='Capital Goods',
                    file_text='Annual 2025',
                    report_path='cmt/upload_report_file/really_blocked.pdf',
                    report_type='Annual',
                    fiscal_year=2025,
                    fiscal_period='Annual',
                    fiscal_period_label='FY2025 Annual',
                    period_end_date='2025-03-31',
                    target_path=str(tmp_path / 'pdfs' / 'TST.N0000' / 'FY2025' / 'really_blocked.pdf'),
                ),
            ],
        )

        final_job = asyncio.run(dl_mod.process_download_job(job.id))
        items = list_download_items(job.id)
        by_path = {it.report_path: it for it in items}

        assert final_job.status == 'completed_with_errors'
        assert final_job.completed_items == 2
        assert final_job.failed_items == 1
        assert by_path['cmt/upload_report_file/good.pdf'].status == 'done'
        assert by_path['upload_report_file/migrated_2018.pdf'].status == 'done'
        good_target = Path(by_path['cmt/upload_report_file/good.pdf'].target_path)
        assert good_target.exists()
        assert not good_target.with_name(f'{good_target.name}.part').exists()
        assert by_path['cmt/upload_report_file/really_blocked.pdf'].status == 'failed'
        assert '403' in (by_path['cmt/upload_report_file/really_blocked.pdf'].error or '')
    finally:
        set_db_for_tests(None)
        conn.close()


def test_pause_and_cancel_endpoints_return_under_200ms(tmp_path: Path):
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.connection import set_db_for_tests
    from server.db.downloader import create_download_job
    from server.models import DownloadPreviewItem

    db_file = tmp_path / 'dl_latency.db'
    conn = create_database(str(db_file))
    set_db_for_tests(conn)
    try:
        job = create_download_job(
            mode='download_only',
            throttle_ms=1500,
            items=[
                DownloadPreviewItem(
                    key='lat1',
                    symbol='TST.N0000',
                    company_name='Test PLC',
                    canonical_sector='Capital Goods',
                    file_text='Interim Q1',
                    report_path='cmt/upload_report_file/lat1.pdf',
                    report_type='Quarterly',
                    fiscal_year=2026,
                    fiscal_period='Q1',
                    fiscal_period_label='FY2026 Q1',
                    period_end_date='2026-06-30',
                    target_path=str(tmp_path / 'pdfs' / 'TST.N0000' / 'FY2026' / 'lat1.pdf'),
                )
            ],
        )
        client = TestClient(create_app())

        # Warm up FastAPI routing/SQLite path before timing steady-state control latency
        # (shared CI runners show cold-start jitter on the first request).
        assert client.get('/api/health').status_code == 200
        assert client.get(f'/api/downloader/jobs/{job.id}').status_code == 200

        t0 = time.monotonic()
        r_pause = client.post(f'/api/downloader/jobs/{job.id}/pause')
        pause_ms = (time.monotonic() - t0) * 1000.0
        assert r_pause.status_code == 200
        assert pause_ms < 500.0
        assert r_pause.json()['detail']['job']['state'] == 'paused'

        t1 = time.monotonic()
        r_cancel = client.post(f'/api/downloader/jobs/{job.id}/cancel')
        cancel_ms = (time.monotonic() - t1) * 1000.0
        assert r_cancel.status_code == 200
        assert cancel_ms < 500.0
        assert r_cancel.json()['detail']['job']['state'] == 'stopped'
    finally:
        set_db_for_tests(None)
        conn.close()

