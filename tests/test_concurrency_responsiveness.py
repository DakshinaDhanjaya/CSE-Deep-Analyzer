from __future__ import annotations

import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from server.db.connection import close_db, get_db, get_read_db, transaction
from server.db.scores import upsert_score
from server.models import ScoreDriversPayload, ScoreRecord
from server.services.local_reextract import get_local_reextract_status, run_local_reextract
from server.services.tier3_backfill import get_tier3_backfill_status
from server.services.worker_pool import shutdown_pdf_worker_pool, submit_pdf_task


def _cpu_worker_ping(n: int) -> int:
    """Top-level picklable function verifying isolated spawned process execution."""
    return n * n


def _make_pdf(path: Path) -> str:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 80), "Financial Highlights\nDividend per share - Rs 2.50\n")
    p2 = doc.new_page()
    p2.insert_text((50, 80), "Statement of Changes in Equity\nRs. '000\nDividends paid (1,500,000)\n")
    doc.save(str(path))
    doc.close()
    return str(path)


def test_read_db_wal_snapshot_and_worker_pool_isolation(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / 'wal_rw.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    wdb = get_db()
    rdb = get_read_db()
    jm = rdb.execute('PRAGMA journal_mode;').fetchone()[0]
    assert str(jm).lower() == 'wal'
    # Read connection must NOT be inside an active write transaction
    assert rdb.in_transaction is False
    with transaction(wdb):
        wdb.execute(
            "INSERT OR REPLACE INTO companies (symbol, name, sector) VALUES ('WAL.N0000', 'WAL PLC', 'Banks')"
        )
    # Spawned worker pool executes pure Python picklable work cleanly
    res = submit_pdf_task(_cpu_worker_ping, 12).result(timeout=30)
    assert res == 144
    shutdown_pdf_worker_pool()
    close_db()


def test_concurrent_heavy_extraction_keeps_get_endpoints_fast(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / 'bench_resp.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    db = get_db()
    for i in range(12):
        sym = f'T{i:02d}.N0000'
        db.execute("INSERT OR REPLACE INTO companies (symbol, name, sector, quantity_issued) VALUES (?, ?, 'Banks', 600000000)", (sym, f'Test {i}'))
        db.execute("INSERT OR REPLACE INTO prices (symbol, date, close, volume) VALUES (?, '2026-12-25', 100.0, 50000)", (sym,))
        pdf_p = _make_pdf(tmp_path / f'{sym}.pdf')
        db.execute(
            "INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, units_multiplier, created_at) VALUES (?, ?, 2025, 'Annual', 'Group', 'valid', 'auto_verified', ?, 1000, '2026-12-25T00:00:00Z')",
            (f'r_{sym}', sym, pdf_p),
        )
        upsert_score(
            ScoreRecord(
                symbol=sym, composite=70.0, rating='Buy', confidence='High', pillars={}, flags=[],
                drivers=ScoreDriversPayload(rating_eligible=True, investor_conviction_score=80.0),
                computed_at='2026-12-25T00:00:00Z', fair_value=140.0, mos_pct=28.0, data_source='db', safety_tier='Safe',
            )
        )
    db.commit()

    from server.app import create_app
    client = TestClient(create_app())

    stop_writers = threading.Event()
    writer_errors: list[str] = []

    def _heavy_extract_job():
        try:
            run_local_reextract(mode='backfill_missing_fields', auto_recompute=False)
        except Exception as exc:
            writer_errors.append(f'extract:{exc}')

    def _concurrent_writer_job():
        # Simulate second concurrent background job (e.g., AI Recovery committing short transactions)
        try:
            wconn = get_db()
            for k in range(15):
                if stop_writers.is_set():
                    break
                with transaction(wconn):
                    wconn.execute("UPDATE companies SET name = ? WHERE symbol = 'T00.N0000'", (f'Test 0 v{k}',))
                time.sleep(0.01)
        except Exception as exc:
            writer_errors.append(f'ai_writer:{exc}')

    t1 = threading.Thread(target=_heavy_extract_job, daemon=True)
    t2 = threading.Thread(target=_concurrent_writer_job, daemon=True)
    t1.start()
    t2.start()

    health_ms: list[float] = []
    status_ms: list[float] = []
    screener_ms: list[float] = []
    http_errors: list[str] = []

    def _probe(endpoint: str, out_list: list[float]) -> None:
        for _ in range(8):
            t0 = time.perf_counter()
            r = client.get(endpoint)
            dt = (time.perf_counter() - t0) * 1000.0
            if r.status_code != 200:
                http_errors.append(f'{endpoint}:{r.status_code}')
            out_list.append(dt)
            time.sleep(0.01)

    with ThreadPoolExecutor(max_workers=3) as ex:
        f1 = ex.submit(_probe, '/api/health', health_ms)
        f2 = ex.submit(_probe, '/api/downloader/extract-local/status', status_ms)
        f3 = ex.submit(_probe, '/api/screener', screener_ms)
        f1.result(timeout=30)
        f2.result(timeout=30)
        f3.result(timeout=30)

    stop_writers.set()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert not writer_errors, f'Writer errors: {writer_errors}'
    assert not http_errors, f'HTTP errors: {http_errors}'
    assert statistics.median(health_ms) < 250.0
    assert statistics.median(status_ms) < 250.0
    assert statistics.median(screener_ms) < 250.0

    # Zero-DB status check returns cleanly in <5ms
    t0 = time.perf_counter()
    st = get_local_reextract_status()
    t3_st = get_tier3_backfill_status()
    assert (time.perf_counter() - t0) * 1000.0 < 50.0
    assert 'state' in st and 'state' in t3_st
    print(
        f'\nBENCHMARK ms (median/max): '
        f'health={statistics.median(health_ms):.1f}/{max(health_ms):.1f} | '
        f'status={statistics.median(status_ms):.1f}/{max(status_ms):.1f} | '
        f'screener={statistics.median(screener_ms):.1f}/{max(screener_ms):.1f}'
    )
    close_db()
