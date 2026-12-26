"""Single source of truth for PDF path normalization and pipeline counts.

Shared identically by ``Data Coverage & AI Recovery`` (``tier3_backfill``,
``ingestion_queue``) and ``Downloader`` (``downloader``, ``local_reextract``)
so both hubs always report identical company, report, unlinked, and gap counts.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..db.connection import get_db
from .sectors import is_common_company

_disk_pdf_cache_lock = threading.Lock()
_disk_pdf_cache: Tuple[float, str, int] = (0.0, '', 0)
_DISK_PDF_CACHE_TTL_SEC = 15.0


def _count_disk_pdfs_cached(pdf_dir: Path) -> int:
    """Avoid blocking GET /status & /jobs on 5k+ file os.walk() on every call."""
    global _disk_pdf_cache
    dir_key = str(pdf_dir)
    now_m = time.monotonic()
    with _disk_pdf_cache_lock:
        ts, cached_dir, cached_cnt = _disk_pdf_cache
        if cached_dir == dir_key and (now_m - ts) < _DISK_PDF_CACHE_TTL_SEC and ts > 0:
            return cached_cnt
    cnt = 0
    if pdf_dir.exists():
        for _root, _dirs, files in os.walk(pdf_dir):
            for fn in files:
                if fn.lower().endswith('.pdf'):
                    cnt += 1
    with _disk_pdf_cache_lock:
        _disk_pdf_cache = (time.monotonic(), dir_key, cnt)
    return cnt


def normalize_pdf_path(path_str: Optional[str]) -> str:
    """Return a canonical case-insensitive absolute path key for cross-table matching."""
    if not path_str or not str(path_str).strip():
        return ''
    raw = str(path_str).strip()
    try:
        return str(Path(raw).resolve()).lower()
    except OSError:
        return os.path.normcase(os.path.abspath(raw)).lower()


def classify_report_row(r: Any) -> Dict[str, Any]:
    """Classify a SQLite ``reports`` row into complete / partial / unverified."""
    keys = set(r.keys()) if hasattr(r, 'keys') else set(r.keys() if isinstance(r, dict) else [])
    top_line = r['revenue'] if r['revenue'] is not None else r['net_interest_income']
    core_vals = (
        top_line,
        r['ebit'],
        r['net_profit'],
        r['eps'],
        r['total_assets'],
        r['total_equity'],
        r['total_liabilities'],
        r['operating_cash_flow'],
    )
    core_count = sum(1 for v in core_vals if v is not None)
    checks_raw = r['extraction_checks_json'] or '[]'
    try:
        checks = json.loads(checks_raw)
    except Exception:
        checks = []

    err_codes = [c.get('code') for c in checks if isinstance(c, dict) and c.get('severity') == 'error' and c.get('code')]
    gate_reason: Optional[str] = None
    last_attempted_at: Optional[str] = None
    method = 'Rule'
    for c in checks:
        if not isinstance(c, dict):
            continue
        code = c.get('code')
        msg = str(c.get('message') or '')
        if code == 'tier3_extraction_method' or 'ai_math_verified' in msg:
            method = 'AI-Verified'
        elif code == 'tier2_extraction_method' or 'extraction_method=pdfplumber' in msg:
            if method != 'AI-Verified':
                method = 'PDFPlumber'
        elif code == 'tier3_gate_rejection':
            parts = msg.split('|tier3_attempted:')
            gate_reason = parts[0]
            if len(parts) > 1:
                last_attempted_at = parts[1]

    if r['extraction_status'] == 'auto_verified':
        bucket = 'complete'
    elif (
        core_count >= 4
        and 'statement_not_found' not in err_codes
        and 'scanned_pdf_unsupported' not in err_codes
    ):
        bucket = 'partial'
    else:
        bucket = 'unverified'

    return {
        'id': r['id'],
        'symbol': r['symbol'],
        'fiscal_year': r['fiscal_year'],
        'period': r['period'],
        'level': r['level'],
        'pdf_path': r['pdf_path'],
        'period_end_date': r['period_end_date'],
        'fiscal_year_end_month': r['fiscal_year_end_month'],
        'extraction_status': r['extraction_status'],
        'units_source': r['units_source'] if 'units_source' in keys else None,
        'bucket': bucket,
        'core_fields_count': core_count,
        'extraction_method': method,
        'error_codes': err_codes,
        'ai_gate_reason': gate_reason,
        'last_attempted_at': last_attempted_at,
        'has_fcf_and_debt': (r['free_cash_flow'] is not None and r['total_debt'] is not None),
        'extraction_checks_json': checks_raw,
    }


def load_deduplicated_classified_reports() -> List[Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT id, symbol, fiscal_year, period, level, pdf_path, period_end_date,
               fiscal_year_end_month, extraction_status, units_source, extraction_checks_json,
               revenue, net_interest_income, ebit, net_profit, eps,
               total_assets, total_equity, total_liabilities, operating_cash_flow,
               free_cash_flow, total_debt
        FROM reports
        ORDER BY
          CASE WHEN units_source = 'manual' THEN 0
               WHEN extraction_status = 'auto_verified' THEN 1
               ELSE 2 END ASC,
          CASE WHEN level = 'Group' THEN 0 ELSE 1 END ASC,
          fiscal_year DESC
        """
    ).fetchall()
    seen_keys: set[Tuple[str, int, str]] = set()
    out: List[Dict[str, Any]] = []
    for r in rows:
        dedup_key = (str(r['symbol']).upper(), int(r['fiscal_year']), str(r['period']))
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        out.append(classify_report_row(r))
    return out


def compute_pipeline_reconciliation(classified_items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Compute unified reconciliation & coverage metrics shared by all pipeline hubs."""
    db = get_db()
    pdf_dir = Path.cwd() / 'data' / 'pdfs'
    disk_pdfs = _count_disk_pdfs_cached(pdf_dir)

    rep_rows = db.execute(
        "SELECT DISTINCT symbol, pdf_path FROM reports WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''"
    ).fetchall()
    rep_paths = {normalize_pdf_path(r[1]) for r in rep_rows if r[1]}
    rep_paths.discard('')

    all_rep_syms = {
        str(r[0]).strip().upper()
        for r in db.execute('SELECT DISTINCT symbol FROM reports WHERE symbol IS NOT NULL').fetchall()
    }

    common_syms = [
        str(r[0]).strip().upper()
        for r in db.execute('SELECT symbol FROM companies').fetchall()
        if is_common_company(str(r[0] or ''))
    ]
    total_companies = len(common_syms)
    covered_companies = sum(1 for s in common_syms if s in all_rep_syms)
    missing_companies = max(0, total_companies - covered_companies)

    tracked = 0
    unlinked_existing = 0
    unlinked_missing = 0
    try:
        df_exists = bool(
            db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='downloaded_files'").fetchone()
        )
        if df_exists:
            dl_rows = db.execute(
                "SELECT local_path FROM downloaded_files WHERE local_path IS NOT NULL AND TRIM(local_path) != ''"
            ).fetchall()
            tracked = int(db.execute('SELECT COUNT(*) FROM downloaded_files').fetchone()[0] or 0)
            seen_dl: set[str] = set()
            for r in dl_rows:
                raw_p = str(r[0])
                np = normalize_pdf_path(raw_p)
                if not np or np in seen_dl:
                    continue
                seen_dl.add(np)
                if np in rep_paths:
                    continue
                if Path(raw_p).exists():
                    unlinked_existing += 1
                else:
                    unlinked_missing += 1
    except Exception:
        pass

    linked_reports = int(db.execute('SELECT COUNT(*) FROM reports').fetchone()[0] or 0)
    unique_report_pdfs = len(rep_paths)

    dual_class_siblings = 0
    deduped_group_company = 0
    try:
        dual_class_siblings = int(
            db.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT pdf_path, COUNT(*) AS cnt
                    FROM reports
                    WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''
                    GROUP BY pdf_path
                    HAVING cnt > 1
                )
                """
            ).fetchone()[0]
            or 0
        )
        deduped_group_company = int(
            db.execute(
                """
                SELECT COALESCE(SUM(cnt - 1), 0) FROM (
                    SELECT symbol, fiscal_year, period, COUNT(*) AS cnt
                    FROM reports
                    GROUP BY symbol, fiscal_year, period
                    HAVING cnt > 1
                )
                """
            ).fetchone()[0]
            or 0
        )
    except Exception:
        pass

    active_dl_jobs = 0
    paused_dl_jobs = 0
    failed_dl_items = 0
    try:
        dj_exists = bool(
            db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='download_jobs'").fetchone()
        )
        if dj_exists:
            active_dl_jobs = int(
                db.execute("SELECT COUNT(*) FROM download_jobs WHERE status IN ('running', 'pending')").fetchone()[0] or 0
            )
            paused_dl_jobs = int(
                db.execute("SELECT COUNT(*) FROM download_jobs WHERE status = 'paused'").fetchone()[0] or 0
            )
            failed_dl_items = int(
                db.execute("SELECT COALESCE(SUM(failed_items), 0) FROM download_jobs").fetchone()[0] or 0
            )
    except Exception:
        pass

    items = classified_items if classified_items is not None else load_deduplicated_classified_reports()
    total_unique = len(items)
    complete_cnt = sum(1 for x in items if x['bucket'] == 'complete')
    partial_cnt = sum(1 for x in items if x['bucket'] == 'partial')
    unverified_cnt = sum(1 for x in items if x['bucket'] == 'unverified')
    ai_recovered_cnt = sum(1 for x in items if x['bucket'] == 'complete' and x['extraction_method'] == 'AI-Verified')

    return {
        'disk_pdfs': disk_pdfs,
        'tracked_downloaded_files': tracked,
        'unique_report_pdfs': unique_report_pdfs,
        'linked_reports': linked_reports,
        'unlinked_pdfs': unlinked_existing,
        'unlinked_missing_on_disk': unlinked_missing,
        'dual_class_sibling_rows': dual_class_siblings,
        'deduped_group_company_rows': deduped_group_company,
        'total_companies': total_companies,
        'covered_companies': covered_companies,
        'missing_companies': missing_companies,
        'total_unique_reports': total_unique,
        'complete_reports': complete_cnt,
        'complete_pct': round((complete_cnt / total_unique) * 100.0, 1) if total_unique else 0.0,
        'partial_reports': partial_cnt,
        'unverified_reports': unverified_cnt,
        'ai_recovered_reports': ai_recovered_cnt,
        'actionable_queue': partial_cnt + unverified_cnt + unlinked_existing,
        'active_download_jobs': active_dl_jobs,
        'paused_download_jobs': paused_dl_jobs,
        'failed_download_items': failed_dl_items,
    }
