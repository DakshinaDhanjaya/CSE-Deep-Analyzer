from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from server.db.connection import close_db, get_db
from server.services.local_reextract import (
    _collect_candidates,
    _control,
    run_local_reextract,
    stop_local_reextract,
)


def _setup_test_db(monkeypatch, tmp_path: Path):
    db_file = tmp_path / 'local_reextract.db'
    monkeypatch.setenv('CSE_DB_PATH', str(db_file))
    close_db()
    db = get_db()
    db.execute(
        "INSERT OR REPLACE INTO companies (symbol, name, sector, quantity_issued) VALUES ('TEST.N0000', 'Test PLC', 'Manufacturing', 600000000)"
    )
    db.commit()
    return db


def _make_ar_pdf(path: Path) -> str:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 80), 'Financial Highlights\nDividend per share - Rs 2.50\n')
    p2 = doc.new_page()
    p2.insert_text((50, 80), "Statement of Changes in Equity\nRs. '000\nDividends paid (1,500,000)\n")
    p3 = doc.new_page()
    p3.insert_text((50, 80), 'Note 24 - Stated Capital\nNumber of ordinary shares in issue 598,615,120\n')
    doc.save(str(path))
    doc.close()
    return str(path)


def test_modes_skip_valid_protect_manual_and_ai_verified(monkeypatch, tmp_path: Path) -> None:
    db = _setup_test_db(monkeypatch, tmp_path)
    pdf_path = _make_ar_pdf(tmp_path / 'sample.pdf')
    db.executemany(
        """
        INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, profile_used, extraction_checks_json, pdf_path, units_multiplier, dividends_paid, dividends_per_share, shares_outstanding, created_at)
        VALUES (?, 'TEST.N0000', ?, 'Annual', 'Group', ?, ?, ?, ?, ?, 1000, ?, ?, ?, '2026-12-25T00:00:00Z')
        """,
        [
            ('r_valid', 2025, 'valid', 'auto_verified', 'general', '[]', pdf_path, None, None, None),
            ('r_review', 2024, 'needs_review', 'needs_review', 'general', '[]', pdf_path, None, None, None),
            ('r_manual', 2023, 'manual', 'manual', 'manual', '[]', pdf_path, None, None, None),
            ('r_ai', 2022, 'valid', 'ai_verified', 'general', '[{"code":"tier3_extraction_method","message":"extraction_method=ai_math_verified"}]', pdf_path, None, None, None),
        ],
    )
    db.commit()

    # pending_and_review skips already-valid reports (and manual)
    p_cands = _collect_candidates('pending_and_review', symbols=['TEST.N0000'])
    assert [c['id'] for c in p_cands] == ['r_review']

    # force_all protects manual and AI-Verified by default
    f_cands = _collect_candidates('force_all', symbols=['TEST.N0000'], overwrite_ai=False)
    f_ids = {c['id'] for c in f_cands}
    assert 'r_valid' in f_ids
    assert 'r_review' in f_ids
    assert 'r_manual' not in f_ids
    assert 'r_ai' not in f_ids

    # backfill_missing_fields fills ONLY NULL secondary fields on valid rows
    st = run_local_reextract(mode='backfill_missing_fields', symbols=['TEST.N0000'], auto_recompute=False)
    assert st['fields_filled'] >= 3
    row = db.execute("SELECT dividends_paid, dividends_per_share, shares_outstanding FROM reports WHERE id = 'r_valid'").fetchone()
    assert row['dividends_paid'] == 1_500_000_000.0
    assert row['dividends_per_share'] == 2.5
    assert row['shares_outstanding'] == 598_615_120.0
    close_db()


def test_extract_local_endpoint_works_in_offline_mode(monkeypatch, tmp_path: Path) -> None:
    _setup_test_db(monkeypatch, tmp_path)
    from server.app import create_app

    client = TestClient(create_app())
    with patch('server.routes.downloader.ensure_online_mode', side_effect=AssertionError('must not require online mode')):
        with patch('server.services.local_reextract.start_local_reextract_async', return_value={'state': 'running', 'total': 0, 'processed': 0}):
            resp = client.post('/api/downloader/extract-local', json={'mode': 'pending_and_review', 'auto_recompute': False})
            assert resp.status_code == 200
            assert resp.json()['success'] is True

        st_resp = client.get('/api/downloader/extract-local/status')
        assert st_resp.status_code == 200
    close_db()


def test_cooperative_stop_halts_mid_batch(monkeypatch, tmp_path: Path) -> None:
    db = _setup_test_db(monkeypatch, tmp_path)
    pdf1 = _make_ar_pdf(tmp_path / 'p1.pdf')
    pdf2 = _make_ar_pdf(tmp_path / 'p2.pdf')
    db.executemany(
        """
        INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, pdf_path, units_multiplier, created_at)
        VALUES (?, 'TEST.N0000', ?, 'Annual', 'Group', 'valid', 'auto_verified', ?, 1000, '2026-12-25T00:00:00Z')
        """,
        [
            ('r1', 2025, pdf1),
            ('r2', 2024, pdf2),
        ],
    )
    db.commit()

    def _side_effect(*args, **kwargs):
        stop_local_reextract()
        return ({}, {})

    with patch('server.services.local_reextract.extract_secondary_fields_deterministic', side_effect=_side_effect):
        res = run_local_reextract(mode='backfill_missing_fields', symbols=['TEST.N0000'], auto_recompute=False)
    assert res['state'] == 'stopped'
    assert res['processed'] == 1
    _control.reset('idle')
    close_db()
