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


def compute_file_extraction_metrics(
    *,
    disk_pdfs: int,
    extracted_pdfs: int,
    unlinked_pdfs: int,
    verified_pdfs: int,
    partial_pdfs: int,
    failed_pdfs: int,
    duplicate_covered_pdfs: int = 0,
) -> Dict[str, Any]:
    """Compute strictly reconciled, <=100% clamped file-level extraction & read-quality metrics.

    ``duplicate_covered_pdfs`` counts alternate/re-downloaded PDFs on disk whose
    ``(symbol, fiscal_year, period)``, ``(symbol, period_end_date)``, or dual-class
    sibling period is already present in ``reports`` under a different ``pdf_path``.
    They are excluded from ``unlinked_pdfs_count`` so the actionable unlinked count
    always matches what ``Local Python Extract (N)`` genuinely processes.
    """
    ext = max(0, int(extracted_pdfs or 0))
    unl = max(0, int(unlinked_pdfs or 0))
    dup = max(0, int(duplicate_covered_pdfs or 0))
    ver = min(ext, max(0, int(verified_pdfs or 0)))
    part = min(max(0, ext - ver), max(0, int(partial_pdfs or 0)))
    fail = min(max(0, ext - ver - part), max(0, int(failed_pdfs or 0)))
    total_disk = max(0, int(disk_pdfs or 0), ext + dup + unl)
    eff_unlinked = unl
    covered_total = min(total_disk, ext + dup)

    def _pct(num: int, den: int) -> float:
        if den <= 0:
            return 0.0
        return min(100.0, max(0.0, round((num / den) * 100.0, 1)))

    return {
        'total_pdf_files_on_disk': total_disk,
        'extracted_reports_count': ext,
        'duplicate_covered_pdfs': dup,
        'unlinked_pdfs_count': eff_unlinked,
        'verified_count': ver,
        'partial_count': part,
        'failed_count': fail,
        'files_extracted_pct': _pct(covered_total, total_disk),
        'verified_of_extracted_pct': _pct(ver, ext),
        'overall_clean_read_pct': _pct(ver, total_disk),
        'partial_pct_of_disk': _pct(part, total_disk),
        'failed_pct_of_disk': _pct(fail, total_disk),
        'unlinked_pct_of_disk': _pct(eff_unlinked, total_disk),
    }


def _file_date_prefix(path_str: str) -> str:
    """Extract leading YYYY-MM-DD from a downloaded PDF filename if present."""
    name = os.path.basename(str(path_str or ''))
    if len(name) >= 10 and name[4] == '-' and name[7] == '-' and name[:4].isdigit() and name[5:7].isdigit() and name[8:10].isdigit():
        return name[:10]
    return ''


def _sibling_base(sym: str) -> Optional[str]:
    s = (sym or '').strip().upper()
    if s.endswith('.N0000') or s.endswith('.X0000'):
        return s[:-6]
    return None


def _is_covered_by_existing_report(
    *,
    sym: str,
    fy: Optional[int],
    per: Optional[str],
    local_path: str,
    rep_all_keys: set[Tuple[str, int, str]],
    rep_verified_period_ends: set[Tuple[str, str]],
    rep_sibling_keys: set[Tuple[str, int, str]],
) -> bool:
    """True when an unlinked disk PDF duplicates an already-extracted filing in ``reports``."""
    s_up = (sym or '').strip().upper()
    if s_up and fy is not None and per and (s_up, int(fy), str(per)) in rep_all_keys:
        return True
    base = _sibling_base(s_up)
    if base and fy is not None and per and (base, int(fy), str(per)) in rep_sibling_keys:
        return True
    dt_pref = _file_date_prefix(local_path)
    if s_up and dt_pref and (s_up, dt_pref) in rep_verified_period_ends:
        return True
    return False


def compute_pipeline_reconciliation(classified_items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Compute unified reconciliation & coverage metrics shared by all pipeline hubs."""
    db = get_db()
    pdf_dir = Path.cwd() / 'data' / 'pdfs'
    disk_pdfs = _count_disk_pdfs_cached(pdf_dir)

    rep_rows = db.execute(
        """
        SELECT id, symbol, fiscal_year, period, level, pdf_path, period_end_date,
               fiscal_year_end_month, extraction_status, units_source, extraction_checks_json,
               revenue, net_interest_income, ebit, net_profit, eps,
               total_assets, total_equity, total_liabilities, operating_cash_flow,
               free_cash_flow, total_debt
        FROM reports
        WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''
        """
    ).fetchall()
    rep_paths: set[str] = set()
    rep_all_keys: set[Tuple[str, int, str]] = set()
    rep_sibling_keys: set[Tuple[str, int, str]] = set()
    rep_verified_period_ends: set[Tuple[str, str]] = set()
    pdf_bucket_rank = {'complete': 0, 'partial': 1, 'unverified': 2}
    pdf_best_bucket: Dict[str, str] = {}
    for r in rep_rows:
        sym_up = str(r['symbol'] or '').strip().upper()
        if sym_up and r['fiscal_year'] is not None and r['period']:
            rep_all_keys.add((sym_up, int(r['fiscal_year']), str(r['period'])))
            base = _sibling_base(sym_up)
            if base:
                rep_sibling_keys.add((base, int(r['fiscal_year']), str(r['period'])))
        is_ver = (
            str(r['extraction_status'] or '') == 'auto_verified'
            or str(r['units_source'] or '').lower() == 'manual'
        )
        if is_ver and sym_up and r['period_end_date']:
            rep_verified_period_ends.add((sym_up, str(r['period_end_date'])[:10]))
        np = normalize_pdf_path(r['pdf_path'])
        if not np:
            continue
        rep_paths.add(np)
        bucket = classify_report_row(r)['bucket']
        prev = pdf_best_bucket.get(np)
        if prev is None or pdf_bucket_rank[bucket] < pdf_bucket_rank[prev]:
            pdf_best_bucket[np] = bucket

    verified_pdfs = sum(1 for b in pdf_best_bucket.values() if b == 'complete')
    partial_pdfs = sum(1 for b in pdf_best_bucket.values() if b == 'partial')
    failed_pdfs = sum(1 for b in pdf_best_bucket.values() if b == 'unverified')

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
    duplicate_covered = 0
    unlinked_missing = 0
    try:
        df_exists = bool(
            db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='downloaded_files'").fetchone()
        )
        if df_exists:
            dl_rows = db.execute(
                """
                SELECT local_path, symbol, fiscal_year, fiscal_period, report_type
                FROM downloaded_files
                WHERE local_path IS NOT NULL AND TRIM(local_path) != ''
                """
            ).fetchall()
            tracked = int(db.execute('SELECT COUNT(*) FROM downloaded_files').fetchone()[0] or 0)
            seen_dl: set[str] = set()
            for r in dl_rows:
                raw_p = str(r['local_path'])
                np = normalize_pdf_path(raw_p)
                if not np or np in seen_dl:
                    continue
                seen_dl.add(np)
                if np in rep_paths:
                    continue
                if not Path(raw_p).exists():
                    unlinked_missing += 1
                    continue
                sym = str(r['symbol'] or '').strip().upper()
                fy = int(r['fiscal_year']) if r['fiscal_year'] is not None else None
                rt = str(r['report_type'] or '')
                per = 'Annual' if rt == 'Annual' else (str(r['fiscal_period']) if r['fiscal_period'] else None)
                if _is_covered_by_existing_report(
                    sym=sym,
                    fy=fy,
                    per=per,
                    local_path=raw_p,
                    rep_all_keys=rep_all_keys,
                    rep_verified_period_ends=rep_verified_period_ends,
                    rep_sibling_keys=rep_sibling_keys,
                ):
                    duplicate_covered += 1
                else:
                    unlinked_existing += 1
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

    file_metrics = compute_file_extraction_metrics(
        disk_pdfs=disk_pdfs,
        extracted_pdfs=unique_report_pdfs,
        unlinked_pdfs=unlinked_existing,
        verified_pdfs=verified_pdfs,
        partial_pdfs=partial_pdfs,
        failed_pdfs=failed_pdfs,
        duplicate_covered_pdfs=duplicate_covered,
    )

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
        **file_metrics,
    }
