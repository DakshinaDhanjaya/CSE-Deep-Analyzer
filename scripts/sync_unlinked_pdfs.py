"""Idempotent one-time sync & backfill for unlinked PDFs and stale 404 markers.

Usage:
    python scripts/sync_unlinked_pdfs.py --dry-run
    python scripts/sync_unlinked_pdfs.py --apply
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.db.companies import get_company_by_symbol
from server.db.connection import get_db, transaction
from server.db.downloader import upsert_downloaded_file
from server.db.migrations import apply_migrations
from server.db.prices import get_prices_by_symbol
from server.db.reports import list_reports_by_symbol
from server.extraction.pipeline import extract_and_save_pdf
from server.services.pdf_cache import is_valid_pdf_buffer
from server.services.pipeline_counts import normalize_pdf_path
from server.services.tier3_backfill import get_verification_summary, select_priority_needs_review_candidates


def _snapshot(db: Any) -> Dict[str, Any]:
    pdf_dir = ROOT / 'data' / 'pdfs'
    disk_pdfs = sum(1 for p in pdf_dir.rglob('*.pdf')) if pdf_dir.exists() else 0
    dl_count = db.execute('SELECT COUNT(*) FROM downloaded_files').fetchone()[0]
    rep_count = db.execute('SELECT COUNT(*) FROM reports').fetchone()[0]
    rep_paths = {
        normalize_pdf_path(r[0])
        for r in db.execute("SELECT DISTINCT pdf_path FROM reports WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''").fetchall()
    }
    dl_paths = [
        normalize_pdf_path(r[0])
        for r in db.execute("SELECT local_path FROM downloaded_files WHERE local_path IS NOT NULL AND TRIM(local_path) != ''").fetchall()
    ]
    unlinked = sum(1 for p in dl_paths if p not in rep_paths)
    vs = get_verification_summary()
    q_false = len(select_priority_needs_review_candidates(limit=100000, retry_failed=False, target='all_needs_review'))
    q_true = len(select_priority_needs_review_candidates(limit=100000, retry_failed=True, target='all_needs_review'))
    return {
        'disk_pdfs': disk_pdfs,
        'downloaded_files': dl_count,
        'reports': rep_count,
        'unlinked_pdfs': unlinked,
        'coverage_total': vs['total_reports'],
        'complete': vs['complete']['count'],
        'partial': vs['partial']['count'],
        'partial_sub_sum': vs['partial']['missing_1_2_fields'] + vs['partial']['math_or_unit_only'] + vs['partial'].get('other_partial', 0),
        'unverified': vs['unverified']['count'],
        'unverified_sub_sum': vs['unverified']['scanned'] + vs['unverified']['statement_not_found'] + vs['unverified']['ai_gate_failed'] + vs['unverified']['other'],
        'queue_retry_false': q_false,
        'queue_retry_true': q_true,
    }


def _find_stale_llama_404_reports(db: Any) -> List[Dict[str, Any]]:
    rows = db.execute(
        "SELECT id, symbol, fiscal_year, period, extraction_checks_json FROM reports WHERE extraction_status = 'needs_review'"
    ).fetchall()
    hits = []
    for r in rows:
        raw = r['extraction_checks_json'] or ''
        if 'llama-3.3-70b-versatile' in raw and '404' in raw and 'tier3_attempted:' in raw:
            hits.append(dict(r))
    return hits


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--dry-run', action='store_true')
    group.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    os.chdir(str(ROOT))
    db = get_db()
    apply_migrations(db)

    before = _snapshot(db)
    print('=== BEFORE ===')
    print(json.dumps(before, indent=2))

    # 1. Check untracked HNB PDF
    hnb_pdf = ROOT / 'data' / 'pdfs' / 'HNB.N0000' / 'FY2026' / 'hnb_q3_2026_Q3.pdf'
    hnb_info = {'exists': hnb_pdf.exists()}
    if hnb_pdf.exists():
        raw_bytes = hnb_pdf.read_bytes()
        hnb_info['size'] = len(raw_bytes)
        hnb_info['header'] = raw_bytes[:64].decode('latin-1', errors='replace')
        hnb_info['is_valid_pdf'] = is_valid_pdf_buffer(raw_bytes)
        hnb_info['sha256'] = hashlib.sha256(raw_bytes).hexdigest()
        in_dl = db.execute(
            'SELECT COUNT(*) FROM downloaded_files WHERE LOWER(local_path) = ?',
            (str(hnb_pdf.resolve()).lower(),),
        ).fetchone()[0]
        hnb_info['in_downloaded_files'] = in_dl > 0
        if args.apply and not hnb_info['in_downloaded_files']:
            upsert_downloaded_file(
                symbol='HNB.N0000',
                report_path='local/hnb_q3_2026_Q3.pdf',
                report_type='Quarterly',
                is_amended=False,
                fiscal_year=2026,
                fiscal_period='Q3',
                period_end_date='2026-09-30',
                filed_date=None,
                local_path=str(hnb_pdf.resolve()),
                content_hash=hnb_info['sha256'],
                file_size_bytes=len(raw_bytes),
                original_filename=hnb_pdf.name,
                source_url='local:unregistered_disk_pdf',
            )
    print('\n=== HNB UNTRACKED PDF ===')
    print(json.dumps(hnb_info, indent=2))

    # 2. Find unlinked downloaded_files
    rep_paths = {
        str(Path(r[0]).resolve()).lower()
        for r in db.execute("SELECT DISTINCT pdf_path FROM reports WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''").fetchall()
    }
    dl_rows = db.execute('SELECT * FROM downloaded_files').fetchall()
    unlinked_rows = [
        dict(r) for r in dl_rows
        if r['local_path'] and str(Path(r['local_path']).resolve()).lower() not in rep_paths
    ]
    print(f'\nUnlinked downloaded_files rows to inspect: {len(unlinked_rows)}')

    stats = {'skipped_higher_trust_exists': 0, 'extracted_auto_verified': 0, 'extracted_needs_review_or_stub': 0, 'skipped_missing_or_invalid': 0, 'errors': 0}

    for r in unlinked_rows:
        lp = Path(r['local_path'])
        if not lp.exists():
            stats['skipped_missing_or_invalid'] += 1
            continue
        sym = r['symbol']
        comp = get_company_by_symbol(sym)
        if comp is None:
            stats['skipped_missing_or_invalid'] += 1
            continue
        fy = r['fiscal_year']
        per = 'Annual' if r['report_type'] == 'Annual' else (r['fiscal_period'] or 'Annual')
        existing_sym_reps = list_reports_by_symbol(sym)
        higher = next(
            (
                er for er in existing_sym_reps
                if fy is not None
                and er.fiscal_year == int(fy)
                and er.period == per
                and (er.units_source == 'manual' or er.extraction_status == 'auto_verified')
            ),
            None,
        )
        if higher is not None:
            stats['skipped_higher_trust_exists'] += 1
            continue
        if not args.apply:
            stats['extracted_needs_review_or_stub'] += 1
            continue
        try:
            prices = get_prices_by_symbol(sym, 120)
            res, saved = extract_and_save_pdf(
                str(lp.resolve()),
                company=comp,
                prices=prices,
                fiscal_year_hint=fy,
                period_hint=per,
                recompute=False,
                gemini_fallback=False,
            )
            if saved is not None and saved.extraction_status == 'auto_verified':
                stats['extracted_auto_verified'] += 1
            else:
                stats['extracted_needs_review_or_stub'] += 1
        except Exception as exc:
            stats['errors'] += 1
            print(f'  ERR {sym} {fy} {per} ({lp.name}): {exc}')

    print('\n=== UNLINKED BACKFILL STATS ===')
    print(json.dumps(stats, indent=2))

    # 3. Clear stale llama-3.3-70b-versatile 404 tier3_attempted markers
    stale_404 = _find_stale_llama_404_reports(db)
    print(f'\nStale llama-3.3-70b-versatile HTTP 404 reports found: {len(stale_404)}')
    if args.apply and stale_404:
        with transaction(db):
            for r in stale_404:
                try:
                    checks = json.loads(r['extraction_checks_json'] or '[]')
                except Exception:
                    checks = []
                cleaned = [
                    c for c in checks
                    if not (
                        isinstance(c, dict)
                        and c.get('code') == 'tier3_gate_rejection'
                        and 'llama-3.3-70b-versatile' in str(c.get('message') or '')
                        and '404' in str(c.get('message') or '')
                    )
                ]
                db.execute(
                    'UPDATE reports SET extraction_checks_json = ? WHERE id = ?',
                    (json.dumps(cleaned), r['id']),
                )

    if args.apply:
        after = _snapshot(db)
        print('\n=== AFTER ===')
        print(json.dumps(after, indent=2))


if __name__ == '__main__':
    main()
