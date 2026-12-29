import asyncio
import calendar
import gc
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Set, Tuple
import httpx
from ..db.companies import get_company_by_symbol, list_companies
from ..db.connection import get_db
from .pdf_library import derive_folder_and_period_from_end_date, format_fiscal_year_folder, format_report_filename_stem
from .symbols import canonicalize_symbol
from ..db.downloader import (
    append_download_job_log,
    cancel_pending_download_items,
    create_download_job,
    get_download_job,
    get_downloaded_file_by_hash,
    get_downloaded_file_by_original_filename,
    get_downloaded_file_by_report_path,
    get_next_pending_download_item,
    list_download_items,
    list_downloaded_files,
    recompute_download_job_counts,
    reset_stale_download_jobs,
    retry_failed_download_items,
    update_download_item,
    update_download_job_status,
    upsert_downloaded_file,
)
from ..db.prices import get_prices_by_symbol
from ..db.reports import list_reports_by_symbol
from ..extraction.pipeline import extract_and_save_pdf
from ..models import (
    CompanyRecord,
    DownloadItemRecord,
    DownloadJobCreateRequest,
    DownloadJobRecord,
    DownloadPreviewItem,
    DownloadScopeConfig,
    PriceBar,
    ReportRecord,
)
from .cse_client import get_financial_announcements_feed
from .cse_client import ensure_online_mode
from .filings import ClassifiedAnnouncement, classify_announcement_record
from .pdf_cache import CSE_CDN_BASE, get_default_pdf_dir, get_pdf_cache_path, is_valid_pdf_buffer
from .recompute import recompute_all_scores
from .job_runtime import (
    JobControl,
    PDF_EXTRACT_SEM,
    get_async_download_semaphore,
    register_job,
    unregister_job,
)
from .worker_pool import run_pdf_task_async

DOWNLOAD_EXTRACT_TIMEOUT_SEC = 180.0


def classify_download_error(error: Optional[str]) -> Optional[str]:
    """Classify a download/extraction failure into 'upstream_blocked' vs 'retryable'."""
    if not error or not str(error).strip():
        return None
    el = str(error).lower()
    if 'http 403' in el or 'http 404' in el or 'http 410' in el:
        return 'upstream_blocked'
    return 'retryable'


def _worker_extract_and_save_pdf(
    pdf_path: str,
    company_dict: Dict[str, Any],
    prices_dicts: List[Dict[str, Any]],
    fiscal_year_hint: Optional[int],
    period_hint: Optional[str],
    gemini_fallback: bool,
) -> Dict[str, Any]:
    """Top-level picklable worker executing PDF extraction in an isolated ProcessPoolExecutor.

    Prevents PyMuPDF / pdfplumber from holding the FastAPI process's CPython GIL.
    Uses plain dicts for Windows `spawn` picklability and closes its own SQLite connection cleanly.
    """
    from ..db.connection import close_db
    from ..extraction.pipeline import extract_and_save_pdf as _extract_and_save
    from ..models import CompanyRecord as _CompanyRecord, PriceBar as _PriceBar

    try:
        comp = _CompanyRecord(**company_dict)
        prices = [_PriceBar(**p) for p in prices_dicts]
        ext_res, saved_rep = _extract_and_save(
            pdf_path,
            company=comp,
            prices=prices,
            fiscal_year_hint=fiscal_year_hint,
            period_hint=period_hint,
            recompute=False,
            gemini_fallback=gemini_fallback,
        )
        return {
            'extraction_status': ext_res.extraction_status,
            'report_id': saved_rep.id if saved_rep is not None else None,
            'issues': [i.code for i in (ext_res.validation_issues or []) if i.severity == 'error'],
        }
    finally:
        close_db()


async def run_download_extraction_isolated(
    pdf_path: str,
    *,
    company: CompanyRecord,
    prices: List[PriceBar],
    fiscal_year_hint: Optional[int],
    period_hint: Optional[str],
    gemini_fallback: bool = False,
    timeout_sec: float = DOWNLOAD_EXTRACT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Run PDF extraction in a low-priority subprocess guarded by PDF_EXTRACT_SEM and timeout."""
    comp_dict = company.model_dump()
    price_dicts = [p.model_dump() for p in prices]

    def _acquire_sync() -> None:
        PDF_EXTRACT_SEM.acquire()

    await asyncio.to_thread(_acquire_sync)
    try:
        return await run_pdf_task_async(
            _worker_extract_and_save_pdf,
            pdf_path,
            comp_dict,
            price_dicts,
            fiscal_year_hint,
            period_hint,
            gemini_fallback,
            timeout=timeout_sec,
        )
    finally:
        PDF_EXTRACT_SEM.release()
from .sectors import expand_scope_to_companies, normalize_sector
from .symbols import base_symbol

MIN_THROTTLE_MS = 1500
FEED_CACHE_TTL_SEC = 300.0
LOW_DISK_WARNING_MB = 1024.0

_company_feed_cache: Dict[Tuple[str, str, str], Tuple[List[Dict[str, Any]], float]] = {}
_market_feed_cache: Dict[Tuple[str, str], Tuple[Dict[str, List[Dict[str, Any]]], float]] = {}
_scan_jobs: Dict[str, Dict[str, Any]] = {}
_active_job_tasks: Dict[str, asyncio.Task[None]] = {}
_scan_rate_lock = asyncio.Lock()
_download_rate_lock = asyncio.Lock()
_last_scan_request_at = 0.0
_last_download_request_at = 0.0

FeedFetcher = Callable[[str, str, str], Awaitable[List[Dict[str, Any]]]]
PdfDownloader = Callable[[str, int], Awaitable[bytes]]


def clear_downloader_caches() -> None:
    global _last_scan_request_at, _last_download_request_at
    _company_feed_cache.clear()
    _market_feed_cache.clear()
    _scan_jobs.clear()
    _last_scan_request_at = 0.0
    _last_download_request_at = 0.0


def compute_date_window(config: DownloadScopeConfig, ref_today: Optional[date] = None) -> Tuple[str, str]:
    today = ref_today or datetime.now(timezone.utc).date()
    to_dt = today
    if config.range_mode == 'date_range':
        if config.date_to:
            try:
                parsed_to = date.fromisoformat(config.date_to)
                if parsed_to > to_dt:
                    to_dt = parsed_to
            except ValueError:
                pass
        if config.date_from:
            try:
                start_dt = date.fromisoformat(config.date_from) - timedelta(days=90)
                return start_dt.strftime('%Y-%m-%d'), to_dt.strftime('%Y-%m-%d')
            except ValueError:
                pass
        return (today - timedelta(days=1095)).strftime('%Y-%m-%d'), to_dt.strftime('%Y-%m-%d')

    if config.range_mode == 'fy_range':
        fy_start = config.fy_from or (today.year - 2)
        start_dt = date(max(1995, fy_start - 1), 1, 1)
        return start_dt.strftime('%Y-%m-%d'), to_dt.strftime('%Y-%m-%d')

    if config.range_mode == 'last_n_years':
        days_back = max(365, config.last_n_years * 366 + 180)
        return (today - timedelta(days=days_back)).strftime('%Y-%m-%d'), to_dt.strftime('%Y-%m-%d')

    return (today - timedelta(days=730)).strftime('%Y-%m-%d'), to_dt.strftime('%Y-%m-%d')


def recover_interrupted_download_jobs() -> int:
    return reset_stale_download_jobs()


def build_date_chunks(from_date: str, to_date: str, max_chunk_days: int = 120) -> List[Tuple[str, str]]:
    try:
        start_dt = date.fromisoformat(from_date)
        end_dt = date.fromisoformat(to_date)
    except ValueError:
        return [(from_date, to_date)]
    if end_dt <= start_dt or (end_dt - start_dt).days <= max_chunk_days:
        return [(from_date, to_date)]
    chunks: List[Tuple[str, str]] = []
    cursor = start_dt
    step = max(1, int(max_chunk_days))
    while cursor <= end_dt:
        chunk_end = min(end_dt, cursor + timedelta(days=step - 1))
        chunks.append((cursor.strftime('%Y-%m-%d'), chunk_end.strftime('%Y-%m-%d')))
        cursor = chunk_end + timedelta(days=1)
    return chunks


async def _enforce_scan_throttle(min_interval_sec: float = MIN_THROTTLE_MS / 1000.0) -> None:
    global _last_scan_request_at
    async with _scan_rate_lock:
        now = time.monotonic()
        elapsed = now - _last_scan_request_at
        if _last_scan_request_at > 0 and elapsed < min_interval_sec:
            await asyncio.sleep(min_interval_sec - elapsed)
        _last_scan_request_at = time.monotonic()


async def fetch_company_announcements_cached(
    symbol: str,
    from_date: str,
    to_date: str,
    *,
    ttl_sec: float = FEED_CACHE_TTL_SEC,
    min_interval_sec: float = MIN_THROTTLE_MS / 1000.0,
    feed_fetcher: Optional[FeedFetcher] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    base = base_symbol(symbol).upper()
    cache_key = (base, from_date, to_date)
    now = time.monotonic()
    cached = _company_feed_cache.get(cache_key)
    if cached is not None and now < cached[1]:
        return cached[0], True

    if feed_fetcher is not None:
        await _enforce_scan_throttle(min_interval_sec=min_interval_sec)
        items = await feed_fetcher(symbol, from_date, to_date)
        _company_feed_cache[cache_key] = (items, time.monotonic() + ttl_sec)
        return items, False

    m_key = (from_date, to_date)
    m_cached = _market_feed_cache.get(m_key)
    if m_cached is not None and now < m_cached[1]:
        grouped = m_cached[0]
        comp_items = grouped.get(base, [])
        _company_feed_cache[cache_key] = (comp_items, time.monotonic() + ttl_sec)
        return comp_items, True

    chunks = build_date_chunks(from_date, to_date, max_chunk_days=120)
    grouped = {}
    seen_keys: Set[Tuple[str, str]] = set()
    for c_from, c_to in chunks:
        await _enforce_scan_throttle(min_interval_sec=min_interval_sec)
        feed = await get_financial_announcements_feed(c_from, c_to)
        for row in feed:
            raw_sym = str(row.get('symbol') or '').strip().upper()
            raw_path = str(row.get('path') or '').strip()
            dedupe_key = (raw_sym, raw_path)
            if raw_sym and dedupe_key not in seen_keys:
                seen_keys.add(dedupe_key)
                grouped.setdefault(raw_sym, []).append(row)
    expires = time.monotonic() + ttl_sec
    _market_feed_cache[m_key] = (grouped, expires)
    comp_items = grouped.get(base, [])
    _company_feed_cache[cache_key] = (comp_items, expires)
    return comp_items, False


def infer_company_fye_month(
    company: CompanyRecord,
    raw_items: Sequence[Dict[str, Any]],
    stored_reports: Sequence[ReportRecord],
) -> int:
    if company.fiscal_year_end_month and 1 <= company.fiscal_year_end_month <= 12:
        return int(company.fiscal_year_end_month)
    for rep in stored_reports:
        if rep.fiscal_year_end_month and 1 <= rep.fiscal_year_end_month <= 12:
            return int(rep.fiscal_year_end_month)
    for item in raw_items:
        ft = str(item.get('fileText') or '')
        classified = classify_announcement_record(company.symbol, item, fye_month=12)
        if classified and classified.report_type == 'Annual':
            if classified.period_end_date:
                try:
                    return int(classified.period_end_date.split('-')[1])
                except (IndexError, ValueError):
                    pass
            if '/' in ft:
                return 3
            return 12
    return 3


def filter_classified_filings(
    candidates: Sequence[ClassifiedAnnouncement],
    *,
    what: str,
    include_amended: bool,
    range_mode: str,
    last_n_years: int = 3,
    fy_from: Optional[int] = None,
    fy_to: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    ref_year: Optional[int] = None,
) -> List[ClassifiedAnnouncement]:
    allowed_types: Set[str]
    if what == 'annual':
        allowed_types = {'Annual'}
    elif what == 'quarterly':
        allowed_types = {'Quarterly'}
    else:
        allowed_types = {'Annual', 'Quarterly'}

    filtered: List[ClassifiedAnnouncement] = []
    seen_paths: Set[str] = set()
    for c in candidates:
        if c.report_path in seen_paths:
            continue
        if c.report_type not in allowed_types:
            continue
        if not include_amended and c.is_amended:
            continue
        seen_paths.add(c.report_path)
        filtered.append(c)

    filtered.sort(
        key=lambda c: (c.period_end_date or '', 1 if c.is_amended else 0, c.sort_ts),
        reverse=True,
    )

    if include_amended:
        deduped: List[ClassifiedAnnouncement] = []
        seen_period: Set[Tuple[str, int, str]] = set()
        for c in filtered:
            if c.fiscal_year is not None and c.fiscal_period is not None:
                pkey = (c.report_type, c.fiscal_year, c.fiscal_period)
                if pkey in seen_period:
                    continue
                seen_period.add(pkey)
            deduped.append(c)
        filtered = deduped

    if range_mode == 'latest':
        out: List[ClassifiedAnnouncement] = []
        seen_type: Set[str] = set()
        for c in filtered:
            if c.report_type in seen_type:
                continue
            seen_type.add(c.report_type)
            out.append(c)
        return out

    if range_mode == 'last_n_years':
        eff_ref = ref_year or datetime.now(timezone.utc).year
        min_fy = eff_ref - max(1, last_n_years) + 1
        cutoff_date = f'{min_fy - 1:04d}-04-01'
        out = []
        for c in filtered:
            if c.fiscal_year is not None:
                if c.fiscal_year >= min_fy:
                    out.append(c)
            elif c.period_end_date and c.period_end_date >= cutoff_date:
                out.append(c)
        return out

    if range_mode == 'fy_range':
        out = []
        for c in filtered:
            if c.fiscal_year is None:
                continue
            if fy_from is not None and c.fiscal_year < fy_from:
                continue
            if fy_to is not None and c.fiscal_year > fy_to:
                continue
            out.append(c)
        return out

    if range_mode == 'date_range':
        out = []
        for c in filtered:
            if not c.period_end_date:
                continue
            if date_from and c.period_end_date < date_from:
                continue
            if date_to and c.period_end_date > date_to:
                continue
            out.append(c)
        return out

    return filtered


def build_target_pdf_path(
    *,
    symbol: str,
    fiscal_year: Optional[int],
    report_type: str,
    period_end_date: Optional[str],
    is_amended: bool = False,
    report_path: str = '',
    fiscal_period: Optional[str] = None,
    fye_month: Optional[int] = None,
    reserved_paths: Optional[Set[str]] = None,
    base_dir: Optional[Path] = None,
) -> Path:
    root = base_dir or get_default_pdf_dir()
    resolved_fye = fye_month
    if resolved_fye is None:
        comp = get_company_by_symbol(symbol)
        resolved_fye = comp.fiscal_year_end_month if comp else None
    if period_end_date:
        fy_seg, derived_fp = derive_folder_and_period_from_end_date(
            period_end_date=period_end_date,
            fye_month=resolved_fye,
            report_type=report_type,
        )
    else:
        fy_seg = format_fiscal_year_folder(fiscal_year, resolved_fye)
        derived_fp = fiscal_period
    stem_fallback = re.sub(r'[^a-zA-Z0-9_-]', '_', Path(report_path).stem or 'report')[:48]
    base_name = format_report_filename_stem(
        report_type=report_type,
        fiscal_period=derived_fp,
        period_end_date=period_end_date,
        is_amended=False,
        fallback_stem=stem_fallback,
    )

    folder = root / symbol.strip().upper() / fy_seg
    if is_amended:
        existing_meta = get_downloaded_file_by_report_path(report_path) if report_path else None
        if existing_meta is not None:
            return Path(existing_meta.local_path)
        candidate = folder / f'{base_name}_amended.pdf'
    else:
        candidate = folder / f'{base_name}.pdf'

    idx = 2
    while reserved_paths is not None and str(candidate) in reserved_paths:
        stem_base = f'{base_name}_amended' if is_amended else base_name
        candidate = folder / f'{stem_base}_v{idx}.pdf'
        idx += 1

    if reserved_paths is not None:
        reserved_paths.add(str(candidate))
    return candidate


def _check_existing_downloaded(
    report_path: str,
    target_path: Path,
    legacy_report_paths: Dict[str, str],
) -> Tuple[bool, Optional[str]]:
    meta = get_downloaded_file_by_report_path(report_path)
    if meta is not None:
        lp = Path(meta.local_path)
        if lp.exists() and is_valid_pdf_buffer(lp.read_bytes()):
            return True, str(lp)

    legacy_flat = get_pdf_cache_path(report_path)
    orig_meta = get_downloaded_file_by_original_filename(legacy_flat.name)
    if orig_meta is not None:
        lp = Path(orig_meta.local_path)
        if lp.exists() and is_valid_pdf_buffer(lp.read_bytes()):
            return True, str(lp)

    if target_path.exists() and is_valid_pdf_buffer(target_path.read_bytes()):
        return True, str(target_path)

    if legacy_flat.exists() and is_valid_pdf_buffer(legacy_flat.read_bytes()):
        return True, str(legacy_flat)

    if report_path in legacy_report_paths:
        lp = Path(legacy_report_paths[report_path])
        if lp.exists():
            return True, str(lp)

    return False, None


def _get_disk_stats() -> Dict[str, Any]:
    pdf_dir = get_default_pdf_dir()
    pdf_dir.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(pdf_dir)
    free_mb = round(usage.free / (1024.0 * 1024.0), 1)
    free_gb = round(usage.free / (1024.0 * 1024.0 * 1024.0), 2)
    return {
        'free_disk_bytes': int(usage.free),
        'free_disk_mb': free_mb,
        'free_disk_gb': free_gb,
        'low_disk_warning': free_mb < LOW_DISK_WARNING_MB,
    }


def _load_legacy_report_pdf_map() -> Dict[str, str]:
    db = get_db()
    rows = db.execute('SELECT pdf_path FROM reports WHERE pdf_path IS NOT NULL').fetchall()
    out: Dict[str, str] = {}
    for r in rows:
        p = str(r['pdf_path'])
        name = Path(p).name
        if '__' in name:
            out[name.replace('__', '/')] = p
        out[p] = p
    return out


async def scan_filings_preview(
    config: DownloadScopeConfig,
    *,
    scan_id: Optional[str] = None,
    feed_fetcher: Optional[FeedFetcher] = None,
    only_new: bool = False,
) -> Dict[str, Any]:
    companies = list_companies()
    selected = expand_scope_to_companies(
        companies,
        who_mode=config.who_mode,
        symbols=config.symbols,
        sectors=config.sectors,
    )
    from_date, to_date = compute_date_window(config)
    total_companies = len(selected)
    if scan_id and scan_id in _scan_jobs:
        _scan_jobs[scan_id]['total'] = total_companies
        _scan_jobs[scan_id]['status'] = 'scanning'

    legacy_pdf_map = _load_legacy_report_pdf_map()
    reserved_paths: Set[str] = set()
    preview_items: List[DownloadPreviewItem] = []

    for idx, comp in enumerate(selected, start=1):
        if scan_id and scan_id in _scan_jobs:
            _scan_jobs[scan_id]['scanned'] = idx - 1
            _scan_jobs[scan_id]['current_symbol'] = comp.symbol
            _scan_jobs[scan_id]['progress_label'] = f'Scanning filings {idx} of {total_companies}'

        raw_items, _ = await fetch_company_announcements_cached(
            comp.symbol,
            from_date,
            to_date,
            feed_fetcher=feed_fetcher,
        )
        stored_reports = list_reports_by_symbol(comp.symbol)
        fye_month = infer_company_fye_month(comp, raw_items, stored_reports)

        classified: List[ClassifiedAnnouncement] = []
        for raw in raw_items:
            ann = classify_announcement_record(comp.symbol, raw, fye_month=fye_month)
            if ann is not None:
                classified.append(ann)

        filtered = filter_classified_filings(
            classified,
            what=config.what,
            include_amended=config.include_amended,
            range_mode=config.range_mode,
            last_n_years=config.last_n_years,
            fy_from=config.fy_from,
            fy_to=config.fy_to,
            date_from=config.date_from,
            date_to=config.date_to,
        )

        canon_sector = normalize_sector(comp.sector)
        for c in filtered:
            target = build_target_pdf_path(
                symbol=comp.symbol,
                fiscal_year=c.fiscal_year,
                report_type=c.report_type,
                period_end_date=c.period_end_date,
                is_amended=c.is_amended,
                report_path=c.report_path,
                fiscal_period=c.fiscal_period,
                fye_month=comp.fiscal_year_end_month,
                reserved_paths=reserved_paths,
            )
            already_dl, existing_path = _check_existing_downloaded(c.report_path, target, legacy_pdf_map)
            if only_new and already_dl:
                continue
            preview_items.append(
                DownloadPreviewItem(
                    key=f'{comp.symbol}::{c.report_path}',
                    symbol=comp.symbol,
                    company_name=comp.name,
                    canonical_sector=canon_sector,
                    report_path=c.report_path,
                    file_text=c.file_text,
                    report_type=c.report_type,
                    is_amended=c.is_amended,
                    fiscal_year=c.fiscal_year,
                    fiscal_period=c.fiscal_period,
                    fiscal_period_label=c.fiscal_period_label,
                    period_end_date=c.period_end_date,
                    filed_date=c.filed_date,
                    already_downloaded=already_dl,
                    existing_path=existing_path,
                    target_path=str(target),
                    fye_month=fye_month,
                )
            )

        if scan_id and scan_id in _scan_jobs:
            _scan_jobs[scan_id]['scanned'] = idx
            _scan_jobs[scan_id]['progress_label'] = f'Scanning filings {idx} of {total_companies}'

    new_files = sum(1 for item in preview_items if not item.already_downloaded)
    already_cnt = len(preview_items) - new_files
    eff_throttle_ms = max(MIN_THROTTLE_MS, int(config.throttle_ms))
    est_seconds = round(new_files * (eff_throttle_ms / 1000.0), 1)
    disk = _get_disk_stats()

    result = {
        'scan_id': scan_id,
        'status': 'completed',
        'scanned': total_companies,
        'total': total_companies,
        'current_symbol': None,
        'progress_label': f'Scanning filings {total_companies} of {total_companies}',
        'companies_matched': total_companies,
        'items': [item.model_dump() for item in preview_items],
        'summary': {
            'total_files': len(preview_items),
            'new_files': new_files,
            'already_downloaded_count': already_cnt,
            'estimated_seconds': est_seconds,
            'throttle_ms': eff_throttle_ms,
            **disk,
        },
        'error': None,
    }
    if scan_id and scan_id in _scan_jobs:
        _scan_jobs[scan_id].update(result)
    return result


def create_async_scan_job(
    config: DownloadScopeConfig,
    *,
    only_new: bool = False,
) -> str:
    scan_id = str(uuid.uuid4())
    _scan_jobs[scan_id] = {
        'scan_id': scan_id,
        'status': 'scanning',
        'scanned': 0,
        'total': 0,
        'current_symbol': None,
        'progress_label': 'Preparing scan...',
        'companies_matched': 0,
        'items': [],
        'summary': None,
        'error': None,
    }

    async def _runner() -> None:
        try:
            await scan_filings_preview(config, scan_id=scan_id, only_new=only_new)
        except Exception as exc:
            _scan_jobs[scan_id]['status'] = 'failed'
            _scan_jobs[scan_id]['error'] = str(exc)

    asyncio.create_task(_runner())
    return scan_id


def get_scan_job_state(scan_id: str) -> Optional[Dict[str, Any]]:
    return _scan_jobs.get(scan_id)


_active_job_controls: Dict[str, JobControl] = {}
DOWNLOAD_CHUNK_SIZE = 65536
MIN_PDF_BYTES = 100


def _cleanup_part_file(part_path: Path) -> None:
    try:
        if part_path.exists():
            part_path.unlink()
    except OSError:
        pass


def _write_pdf_atomic(target_path: Path, data: bytes) -> None:
    if not is_valid_pdf_buffer(data):
        raise ValueError('Downloaded file is not a valid PDF')
    target_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = target_path.with_name(f'{target_path.name}.part')
    try:
        part_path.write_bytes(data)
        os.replace(part_path, target_path)
    except Exception:
        _cleanup_part_file(part_path)
        raise


async def stream_download_pdf_to_file(
    url: str,
    target_path: Path,
    *,
    client: Optional[httpx.AsyncClient] = None,
    headers: Optional[Dict[str, str]] = None,
    job_control: Optional[JobControl] = None,
    chunk_size: int = DOWNLOAD_CHUNK_SIZE,
) -> Tuple[str, int]:
    """Stream PDF in 64KB chunks to `<target>.part`, validate %PDF-, atomically os.replace()."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = target_path.with_name(f'{target_path.name}.part')
    hasher = hashlib.sha256()
    total_bytes = 0
    header_buf = bytearray()
    owns_client = client is None
    active_client = client or httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0),
        follow_redirects=True,
    )
    try:
        async with active_client.stream('GET', url, headers=headers) as resp:
            if resp.status_code == 429 or resp.status_code >= 500:
                raise RuntimeError(f'CDN HTTP {resp.status_code}')
            if resp.status_code >= 400:
                raise ValueError(f'CDN HTTP {resp.status_code} for {url}')
            with part_path.open('wb') as fh:
                async for chunk in resp.aiter_bytes(chunk_size=chunk_size):
                    if job_control is not None and job_control.is_stopped():
                        raise asyncio.CancelledError('Download cancelled by stop signal')
                    if not chunk:
                        continue
                    if len(header_buf) < 5:
                        header_buf.extend(chunk[: 5 - len(header_buf)])
                    fh.write(chunk)
                    hasher.update(chunk)
                    total_bytes += len(chunk)
        if total_bytes < MIN_PDF_BYTES or not bytes(header_buf).startswith(b'%PDF-'):
            raise ValueError(f'Downloaded file is not a valid PDF ({url})')
        os.replace(part_path, target_path)
        return hasher.hexdigest(), total_bytes
    except BaseException:
        _cleanup_part_file(part_path)
        raise
    finally:
        if owns_client:
            await active_client.aclose()


async def _download_pdf_bytes_throttled(
    report_path: str,
    throttle_ms: int,
    *,
    job_control: Optional[JobControl] = None,
) -> bytes:
    global _last_download_request_at
    ensure_online_mode()
    normalized_rel = report_path.lstrip('/')
    # CSE CDN migrated legacy `upload_report_file/...` PDFs under `cmt/upload_report_file/...`.
    # Try the `cmt/` path on HTTP 403/404 automatically when not already prefixed.
    candidate_rels: List[str] = [normalized_rel]
    if normalized_rel.lower().startswith('upload_report_file/'):
        candidate_rels.insert(0, f'cmt/{normalized_rel}')
    min_delay_sec = max(MIN_THROTTLE_MS / 1000.0, throttle_ms / 1000.0)
    ctrl = job_control or JobControl('download_tmp')
    dl_sem = get_async_download_semaphore()

    last_err: Optional[Exception] = None
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0),
        follow_redirects=True,
    ) as client:
        for attempt in range(3):
            if ctrl.is_stopped():
                raise asyncio.CancelledError('Download stopped')
            try:
                async with dl_sem:
                    async with _download_rate_lock:
                        now = time.monotonic()
                        elapsed = now - _last_download_request_at
                        if _last_download_request_at > 0 and elapsed < min_delay_sec:
                            if await ctrl.interruptible_async_sleep(min_delay_sec - elapsed):
                                raise asyncio.CancelledError('Download stopped during throttle')
                        _last_download_request_at = time.monotonic()

                    last_http_err: Optional[Exception] = None
                    for rel_idx, cand_rel in enumerate(candidate_rels):
                        url = f'{CSE_CDN_BASE}/{cand_rel}'
                        chunks: List[bytes] = []
                        header_buf = bytearray()
                        total_bytes = 0
                        async with client.stream(
                            'GET',
                            url,
                            headers={
                                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
                                'Accept': 'application/pdf,*/*',
                                'Referer': 'https://www.cse.lk/',
                            },
                        ) as resp:
                            if resp.status_code == 429 or resp.status_code >= 500:
                                raise RuntimeError(f'CDN HTTP {resp.status_code}')
                            if resp.status_code in (403, 404) and rel_idx < len(candidate_rels) - 1:
                                last_http_err = ValueError(f'CDN HTTP {resp.status_code} for {cand_rel}')
                                continue
                            if resp.status_code >= 400:
                                raise ValueError(f'CDN HTTP {resp.status_code} for {normalized_rel}')
                            async for chunk in resp.aiter_bytes(chunk_size=DOWNLOAD_CHUNK_SIZE):
                                if ctrl.is_stopped():
                                    raise asyncio.CancelledError('Download stopped mid-stream')
                                if not chunk:
                                    continue
                                if len(header_buf) < 5:
                                    header_buf.extend(chunk[: 5 - len(header_buf)])
                                chunks.append(chunk)
                                total_bytes += len(chunk)

                        if total_bytes < MIN_PDF_BYTES or not bytes(header_buf).startswith(b'%PDF-'):
                            raise ValueError(f'Downloaded file is not a valid PDF ({normalized_rel})')
                        return b''.join(chunks)
                    if last_http_err is not None:
                        raise last_http_err
            except (ValueError, asyncio.CancelledError):
                raise
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    if await ctrl.interruptible_async_sleep((2 ** attempt) * 1.0):
                        raise asyncio.CancelledError('Download stopped during retry backoff')

    raise last_err if last_err is not None else RuntimeError('PDF download failed')


async def process_download_job(
    job_id: str,
    *,
    downloader_fn: Optional[PdfDownloader] = None,
    gemini_fallback: bool = False,
    reextract: bool = False,
) -> DownloadJobRecord:
    eff_throttle = max(MIN_THROTTLE_MS, (get_download_job(job_id).throttle_ms if get_download_job(job_id) else MIN_THROTTLE_MS))
    ctrl = _active_job_controls.setdefault(job_id, JobControl(f'download:{job_id}'))
    ctrl.reset(state='running')
    register_job(f'download:{job_id}', ctrl)
    update_download_job_status(job_id, 'running')
    append_download_job_log(job_id, 'Started download worker')
    extracted_any = False
    extracted_count = 0
    legacy_pdf_map = _load_legacy_report_pdf_map()

    try:
      while True:
        if ctrl.is_stopped():
            append_download_job_log(job_id, 'Worker stopped (cooperative cancel)')
            break
        if ctrl.is_paused():
            append_download_job_log(job_id, f'Worker paused ({ctrl.pause_reason or "manual"})')
            break
        job = get_download_job(job_id)
        if job is None:
            raise ValueError(f'Job not found: {job_id}')
        if job.status in ('paused', 'cancelled'):
            append_download_job_log(job_id, f'Worker stopped ({job.status})')
            break

        item = get_next_pending_download_item(job_id)
        if item is None:
            recomputed = recompute_download_job_counts(job_id)
            fail_cnt = recomputed.failed_items if recomputed else 0
            final_status = 'completed_with_errors' if fail_cnt > 0 else 'completed'
            update_download_job_status(job_id, final_status, finished=True)
            append_download_job_log(job_id, f'Job finished ({final_status})')
            break

        target_path = Path(
            item.target_path
            or str(
                build_target_pdf_path(
                    symbol=item.symbol,
                    fiscal_year=item.fiscal_year,
                    report_type=item.report_type,
                    period_end_date=item.period_end_date,
                    is_amended=bool(item.is_amended),
                    report_path=item.report_path,
                    fiscal_period=item.fiscal_period,
                )
            )
        )
        update_download_item(item.id, status='downloading', clear_error=True, increment_attempts=True)

        try:
            already_dl, existing_path = _check_existing_downloaded(item.report_path, target_path, legacy_pdf_map)
            if already_dl and existing_path:
                existing_bytes = await asyncio.to_thread(Path(existing_path).read_bytes)
                sha256 = await asyncio.to_thread(lambda: hashlib.sha256(existing_bytes).hexdigest())
                upsert_downloaded_file(
                    symbol=item.symbol,
                    report_path=item.report_path,
                    report_type=item.report_type,
                    is_amended=bool(item.is_amended),
                    fiscal_year=item.fiscal_year,
                    fiscal_period=item.fiscal_period,
                    period_end_date=item.period_end_date,
                    filed_date=item.filed_date,
                    local_path=existing_path,
                    content_hash=sha256,
                    file_size_bytes=len(existing_bytes),
                    original_filename=Path(get_pdf_cache_path(item.report_path)).name,
                    source_url=f'{CSE_CDN_BASE}/{item.report_path.lstrip("/")}',
                )
                ext_status: Optional[str] = None
                if job.mode == 'download_and_extract':
                    comp = get_company_by_symbol(item.symbol)
                    if comp is not None:
                        skip_extract = False
                        if not reextract:
                            existing_sym_reports = list_reports_by_symbol(item.symbol)
                            norm_existing_path = str(Path(existing_path).resolve()).lower()
                            target_period = 'Annual' if item.report_type == 'Annual' else item.fiscal_period
                            for er in existing_sym_reports:
                                same_pdf = bool(er.pdf_path and str(Path(er.pdf_path).resolve()).lower() == norm_existing_path)
                                same_period = (
                                    item.fiscal_year is not None
                                    and target_period is not None
                                    and er.fiscal_year == item.fiscal_year
                                    and er.period == target_period
                                )
                                if (same_pdf or same_period) and (er.units_source == 'manual' or er.extraction_status == 'auto_verified'):
                                    ext_status = er.extraction_status
                                    skip_extract = True
                                    break
                        if not skip_extract:
                            update_download_item(item.id, status='extracting')
                            prices = get_prices_by_symbol(item.symbol, 120)
                            ext_out = await run_download_extraction_isolated(
                                existing_path,
                                company=comp,
                                prices=prices,
                                fiscal_year_hint=item.fiscal_year,
                                period_hint='Annual' if item.report_type == 'Annual' else item.fiscal_period,
                                gemini_fallback=gemini_fallback,
                            )
                            ext_status = ext_out.get('extraction_status')
                            extracted_any = True

                update_download_item(
                    item.id,
                    status='skipped',
                    target_path=existing_path,
                    content_hash=sha256,
                    file_size_bytes=len(existing_bytes),
                    extraction_status=ext_status,
                )
                append_download_job_log(job_id, f'Skipped existing: {item.symbol} {item.fiscal_year or ""} {item.fiscal_period or ""}')
                recompute_download_job_counts(job_id)
                continue

            if downloader_fn is not None:
                async with _download_rate_lock:
                    global _last_download_request_at
                    now = time.monotonic()
                    min_delay = max(MIN_THROTTLE_MS / 1000.0, eff_throttle / 1000.0)
                    elapsed = now - _last_download_request_at
                    if _last_download_request_at > 0 and elapsed < min_delay:
                        if await ctrl.interruptible_async_sleep(min_delay - elapsed):
                            raise asyncio.CancelledError('Download stopped during throttle')
                    _last_download_request_at = time.monotonic()
                pdf_bytes = await downloader_fn(item.report_path, eff_throttle)
            else:
                pdf_bytes = await _download_pdf_bytes_throttled(item.report_path, eff_throttle, job_control=ctrl)

            if not is_valid_pdf_buffer(pdf_bytes):
                raise ValueError(f'Invalid PDF buffer for {item.report_path}')

            sha256 = hashlib.sha256(pdf_bytes).hexdigest()
            hash_hit = get_downloaded_file_by_hash(sha256)
            deduped_from: Optional[str] = None
            if hash_hit is not None and Path(hash_hit.local_path).exists():
                effective_path = hash_hit.local_path
                deduped_from = hash_hit.local_path
            else:
                _write_pdf_atomic(target_path, pdf_bytes)
                effective_path = str(target_path)

            upsert_downloaded_file(
                symbol=item.symbol,
                report_path=item.report_path,
                report_type=item.report_type,
                is_amended=bool(item.is_amended),
                fiscal_year=item.fiscal_year,
                fiscal_period=item.fiscal_period,
                period_end_date=item.period_end_date,
                filed_date=item.filed_date,
                local_path=effective_path,
                content_hash=sha256,
                file_size_bytes=len(pdf_bytes),
                original_filename=Path(get_pdf_cache_path(item.report_path)).name,
                source_url=f'{CSE_CDN_BASE}/{item.report_path.lstrip("/")}',
            )

            ext_status = None
            if job.mode == 'download_and_extract':
                comp = get_company_by_symbol(item.symbol)
                if comp is not None:
                    update_download_item(item.id, status='extracting')
                    prices = get_prices_by_symbol(item.symbol, 120)
                    ext_out = await run_download_extraction_isolated(
                        effective_path,
                        company=comp,
                        prices=prices,
                        fiscal_year_hint=item.fiscal_year,
                        period_hint='Annual' if item.report_type == 'Annual' else item.fiscal_period,
                        gemini_fallback=gemini_fallback,
                    )
                    ext_status = ext_out.get('extraction_status')
                    extracted_any = True
                    extracted_count += 1
                    if extracted_count % 15 == 0:
                        gc.collect()

            update_download_item(
                item.id,
                status='done',
                target_path=effective_path,
                content_hash=sha256,
                file_size_bytes=len(pdf_bytes),
                deduped_from_path=deduped_from,
                extraction_status=ext_status,
            )
            note = f' (deduped from {Path(deduped_from).name})' if deduped_from else ''
            ext_note = f' [extract={ext_status}]' if ext_status else ''
            append_download_job_log(
                job_id,
                f'Downloaded {item.symbol} {item.fiscal_year or ""} {item.fiscal_period or ""}{note}{ext_note}',
            )
        except asyncio.CancelledError:
            _cleanup_part_file(target_path.with_name(f'{target_path.name}.part'))
            update_download_item(item.id, status='pending')
            append_download_job_log(job_id, f'Cancelled mid-item {item.symbol} (re-queued pending)')
            recompute_download_job_counts(job_id)
            break
        except Exception as exc:
            err_msg = str(exc)
            update_download_item(item.id, status='failed', error=err_msg)
            append_download_job_log(job_id, f'FAILED {item.symbol} ({item.report_path}): {err_msg}')

        recompute_download_job_counts(job_id)
    finally:
        ctrl.mark_completed() if not (ctrl.is_stopped() or ctrl.is_paused()) else None
        unregister_job(f'download:{job_id}')
        _active_job_controls.pop(job_id, None)

    if extracted_any and not ctrl.is_stopped():
        await asyncio.to_thread(recompute_all_scores)

    final_job = get_download_job(job_id)
    assert final_job is not None
    return final_job


def start_download_job_async(req: DownloadJobCreateRequest) -> DownloadJobRecord:
    job = create_download_job(
        mode=req.mode,
        throttle_ms=max(MIN_THROTTLE_MS, req.throttle_ms),
        items=req.items,
        preset_id=req.preset_id,
    )
    task = asyncio.create_task(process_download_job(job.id))
    _active_job_tasks[job.id] = task
    task.add_done_callback(lambda _t, jid=job.id: _active_job_tasks.pop(jid, None))
    return job


def pause_download_job(job_id: str) -> Optional[DownloadJobRecord]:
    job = get_download_job(job_id)
    if job is None:
        return None
    ctrl = _active_job_controls.get(job_id)
    if ctrl is not None:
        ctrl.request_pause(reason='manual')
    append_download_job_log(job_id, 'Pause requested by user')
    return update_download_job_status(job_id, 'paused')


def resume_download_job(job_id: str) -> Optional[DownloadJobRecord]:
    job = get_download_job(job_id)
    if job is None:
        return None
    if job.status not in ('paused', 'pending', 'completed_with_errors'):
        return job
    ctrl = _active_job_controls.get(job_id)
    if ctrl is not None:
        ctrl.request_resume()
    if job_id not in _active_job_tasks or _active_job_tasks[job_id].done():
        append_download_job_log(job_id, 'Resumed by user')
        task = asyncio.create_task(process_download_job(job_id))
        _active_job_tasks[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: _active_job_tasks.pop(jid, None))
    return get_download_job(job_id)


def cancel_download_job(job_id: str) -> Optional[DownloadJobRecord]:
    job = get_download_job(job_id)
    if job is None:
        return None
    ctrl = _active_job_controls.get(job_id)
    if ctrl is not None:
        ctrl.request_stop()
    cancel_pending_download_items(job_id)
    recompute_download_job_counts(job_id)
    append_download_job_log(job_id, 'Cancelled by user')
    return update_download_job_status(job_id, 'cancelled', finished=True)


def retry_failed_download_job(
    job_id: str,
    auto_resume: bool = True,
    include_upstream_blocked: bool = False,
) -> Optional[DownloadJobRecord]:
    job = get_download_job(job_id)
    if job is None:
        return None
    retried = retry_failed_download_items(job_id, include_upstream_blocked=include_upstream_blocked)
    recompute_download_job_counts(job_id)
    scope_lbl = 'all failed' if include_upstream_blocked else 'retryable (excl. HTTP 403/404/410)'
    append_download_job_log(job_id, f'Re-queued {retried} {scope_lbl} item(s)')
    if retried > 0 and auto_resume:
        update_download_job_status(job_id, 'paused')
        return resume_download_job(job_id)
    return get_download_job(job_id)


_live_ext_cache: Tuple[float, Dict[str, str]] = (0.0, {})


def _fast_norm_path(p: str) -> str:
    return os.path.normcase(os.path.normpath(str(p).strip().replace('\\', '/')))


def _get_live_ext_map() -> Dict[str, str]:
    global _live_ext_cache
    now = time.monotonic()
    ts, cached = _live_ext_cache
    if cached and (now - ts) < 3.0:
        return cached
    out: Dict[str, str] = {}
    try:
        db = get_db()
        for r in db.execute(
            "SELECT pdf_path, extraction_status FROM reports WHERE pdf_path IS NOT NULL AND TRIM(pdf_path) != ''"
        ).fetchall():
            if r[0] and r[1]:
                norm_p = _fast_norm_path(r[0])
                # Prefer auto_verified over needs_review if dual-class rows share a PDF
                prev = out.get(norm_p)
                if prev != 'auto_verified':
                    out[norm_p] = str(r[1])
    except Exception:
        pass
    _live_ext_cache = (now, out)
    return out


def build_job_detail(job_id: str) -> Optional[Dict[str, Any]]:
    job = get_download_job(job_id)
    if job is None:
        return None
    items = list_download_items(job_id)
    # Fast in-memory cached live-join (zero filesystem Path.resolve syscalls)
    live_ext_by_path = _get_live_ext_map()

    by_company: Dict[str, Dict[str, Any]] = {}
    serialized_items: List[Dict[str, Any]] = []
    upstream_blocked_count = 0
    retryable_failed_count = 0
    for it in items:
        d = it.model_dump()
        if it.status == 'failed':
            cat = classify_download_error(it.error)
            d['failure_category'] = cat
            if cat == 'upstream_blocked':
                upstream_blocked_count += 1
            else:
                retryable_failed_count += 1
        if it.target_path:
            live_st = live_ext_by_path.get(_fast_norm_path(it.target_path))
            if live_st:
                d['extraction_status'] = live_st
        serialized_items.append(d)
        comp = by_company.setdefault(
            it.symbol,
            {
                'symbol': it.symbol,
                'company_name': it.company_name or it.symbol,
                'total': 0,
                'done': 0,
                'skipped': 0,
                'failed': 0,
                'pending': 0,
            },
        )
        comp['total'] += 1
        if it.status == 'done':
            comp['done'] += 1
        elif it.status == 'skipped':
            comp['skipped'] += 1
        elif it.status == 'failed':
            comp['failed'] += 1
        elif it.status in ('pending', 'downloading', 'extracting'):
            comp['pending'] += 1

    per_company = sorted(by_company.values(), key=lambda c: c['symbol'])
    job_payload = job.model_dump()
    job_payload['upstream_blocked_items'] = upstream_blocked_count
    job_payload['retryable_failed_items'] = retryable_failed_count
    ctrl = _active_job_controls.get(job_id)
    if ctrl is not None:
        job_payload['state'] = ctrl.state
        job_payload['pause_reason'] = ctrl.pause_reason
    else:
        status_to_state = {
            'pending': 'idle',
            'running': 'running',
            'paused': 'paused',
            'cancelled': 'stopped',
            'completed': 'completed',
            'completed_with_errors': 'completed',
            'failed': 'failed',
        }
        job_payload['state'] = status_to_state.get(job.status, 'idle')
        job_payload['pause_reason'] = None
    return {
        'job': job_payload,
        'items': serialized_items,
        'per_company': per_company,
    }


def open_download_folder(path_str: Optional[str] = None, symbol: Optional[str] = None) -> str:
    pdf_root = get_default_pdf_dir().resolve()
    pdf_root.mkdir(parents=True, exist_ok=True)
    if path_str:
        cand = Path(path_str).resolve()
        if cand.is_file():
            cand = cand.parent
    elif symbol:
        cand = (pdf_root / symbol.strip().upper()).resolve()
    else:
        cand = pdf_root

    if not str(cand).startswith(str(pdf_root)):
        raise ValueError('Folder path must stay inside data/pdfs')
    cand.mkdir(parents=True, exist_ok=True)

    if sys.platform == 'win32':
        os.startfile(str(cand))
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(cand)])
    else:
        subprocess.Popen(['xdg-open', str(cand)])
    return str(cand)


def export_items_to_folder(
    *,
    target_dir: str,
    job_id: Optional[str] = None,
    item_ids: Sequence[str] = (),
) -> Dict[str, Any]:
    dest_root = Path(target_dir).expanduser().resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    copied = 0
    missing = 0
    seen_files: Set[str] = set()

    if job_id:
        sources: List[DownloadItemRecord] = list_download_items(job_id)
        if item_ids:
            allowed = set(item_ids)
            sources = [s for s in sources if s.id in allowed]
        for s in sources:
            if not s.target_path or s.status not in ('done', 'skipped'):
                continue
            src_file = Path(s.target_path)
            if not src_file.exists():
                missing += 1
                continue
            rel_sub = Path(s.symbol) / str(s.fiscal_year or 'unknown') / src_file.name
            dest_file = dest_root / rel_sub
            if str(dest_file) in seen_files:
                continue
            seen_files.add(str(dest_file))
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            copied += 1
    else:
        lib_files = list_downloaded_files()
        if item_ids:
            allowed = set(item_ids)
            lib_files = [f for f in lib_files if f.id in allowed]
        for f in lib_files:
            src_file = Path(f.local_path)
            if not src_file.exists():
                missing += 1
                continue
            rel_sub = Path(f.symbol) / str(f.fiscal_year or 'unknown') / src_file.name
            dest_file = dest_root / rel_sub
            if str(dest_file) in seen_files:
                continue
            seen_files.add(str(dest_file))
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            copied += 1

    return {'copied': copied, 'missing': missing, 'target_dir': str(dest_root)}


def build_job_zip_bytes(job_id: str) -> bytes:
    items = list_download_items(job_id)
    buf = io.BytesIO()
    seen_arc: Set[str] = set()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        for it in items:
            if not it.target_path or it.status not in ('done', 'skipped'):
                continue
            src = Path(it.target_path)
            if not src.exists():
                continue
            arc_name = f"{it.symbol}/{it.fiscal_year or 'unknown'}/{src.name}"
            if arc_name in seen_arc:
                continue
            seen_arc.add(arc_name)
            zf.write(src, arcname=arc_name)
    return buf.getvalue()


def build_library_zip_bytes(symbol: Optional[str] = None) -> bytes:
    files = list_downloaded_files(symbol)
    buf = io.BytesIO()
    seen_arc: Set[str] = set()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            src = Path(f.local_path)
            if not src.exists():
                continue
            arc_name = f"{f.symbol}/{f.fiscal_year or 'unknown'}/{src.name}"
            if arc_name in seen_arc:
                continue
            seen_arc.add(arc_name)
            zf.write(src, arcname=arc_name)
    return buf.getvalue()


async def fetch_and_extract_latest_for_symbol(
    symbol: str,
    *,
    lookback_days: int = 365,
    downloader_fn: Optional[Callable[[str, int], Awaitable[bytes]]] = None,
) -> Dict[str, Any]:
    clean = canonicalize_symbol(symbol)
    comp = get_company_by_symbol(clean)
    if comp is None:
        raise ValueError(f'Unknown symbol: {clean}')

    today = datetime.now(timezone.utc).date()
    from_date = (today - timedelta(days=max(30, lookback_days))).strftime('%Y-%m-%d')
    to_date = today.strftime('%Y-%m-%d')

    raw_items, _ = await fetch_company_announcements_cached(clean, from_date, to_date)
    stored_reports = list_reports_by_symbol(clean)
    verified_dates = [
        r.period_end_date[:10]
        for r in stored_reports
        if r.period_end_date and (r.extraction_status == 'auto_verified' or r.status == 'valid')
    ]
    prior_latest_verified_date = max(verified_dates) if verified_dates else None
    fye_month = infer_company_fye_month(comp, raw_items, stored_reports)

    classified: List[ClassifiedAnnouncement] = []
    for item in raw_items:
        rec = classify_announcement_record(clean, item, fye_month=fye_month)
        if rec is not None:
            classified.append(rec)

    latest_filings = filter_classified_filings(
        classified,
        what='both',
        include_amended=True,
        range_mode='latest',
    )

    if not latest_filings:
        from ..db.scores import get_score_by_symbol
        cur_score = get_score_by_symbol(clean)
        cur_stale = cur_score.drivers.stale_filing_warning if cur_score else None
        cur_period = cur_score.report_period_used if cur_score else None
        return {
            'ok': True,
            'symbol': clean,
            'found_filings': 0,
            'downloaded': 0,
            'downloaded_count': 0,
            'extracted': 0,
            'extracted_count': 0,
            'auto_verified': 0,
            'verified_count': 0,
            'needs_review': 0,
            'review_count': 0,
            'newer_filing_found': False,
            'latest_verified_period': cur_period,
            'stale_filing_warning': cur_stale,
            'extraction_complete': cur_stale is None,
            'recomputed': False,
            'outcome': 'no_change',
            'summary': f'No new filings found ({lookback_days}d)',
            'before_status': 'current' if cur_stale is None else 'stale',
            'after_status': 'current' if cur_stale is None else 'stale',
            'fields_updated': 0,
            'error_reason': None,
            'message': f'No new financial filings found on CSE for {clean} in the last {lookback_days} days.',
        }

    newer_filing_found = any(
        (prior_latest_verified_date is None)
        or (bool(f.period_end_date) and str(f.period_end_date)[:10] > prior_latest_verified_date)
        for f in latest_filings
    )
    prices = get_prices_by_symbol(clean, 120)
    downloaded_count = 0
    extracted_count = 0
    auto_verified_count = 0
    needs_review_count = 0

    for filing in latest_filings:
        target_path = build_target_pdf_path(
            symbol=clean,
            fiscal_year=filing.fiscal_year,
            report_type=filing.report_type,
            period_end_date=filing.period_end_date,
            is_amended=bool(filing.is_amended),
            report_path=filing.report_path,
            fiscal_period=filing.fiscal_period,
        )
        effective_path = str(target_path)
        if not target_path.exists():
            if downloader_fn is not None:
                pdf_bytes = await downloader_fn(filing.report_path, 800)
            else:
                pdf_bytes = await _download_pdf_bytes_throttled(filing.report_path, 800)
            if not is_valid_pdf_buffer(pdf_bytes):
                continue
            sha256 = hashlib.sha256(pdf_bytes).hexdigest()
            hash_hit = get_downloaded_file_by_hash(sha256)
            if hash_hit is not None and Path(hash_hit.local_path).exists():
                effective_path = hash_hit.local_path
            else:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(pdf_bytes)
                effective_path = str(target_path)
                downloaded_count += 1
            upsert_downloaded_file(
                symbol=clean,
                report_path=filing.report_path,
                report_type=filing.report_type,
                is_amended=bool(filing.is_amended),
                fiscal_year=filing.fiscal_year,
                fiscal_period=filing.fiscal_period,
                period_end_date=filing.period_end_date,
                filed_date=filing.filed_date,
                local_path=effective_path,
                content_hash=sha256,
                file_size_bytes=len(pdf_bytes),
                original_filename=Path(get_pdf_cache_path(filing.report_path)).name,
                source_url=f'{CSE_CDN_BASE}/{filing.report_path.lstrip("/")}',
            )

        ext_meta = await run_download_extraction_isolated(
            effective_path,
            company=comp,
            prices=prices,
            fiscal_year_hint=filing.fiscal_year,
            period_hint='Annual' if filing.report_type == 'Annual' else filing.fiscal_period,
            gemini_fallback=False,
        )
        extracted_count += 1
        ext_status = ext_meta.get('extraction_status')
        if ext_status == 'auto_verified':
            auto_verified_count += 1
        elif ext_status == 'needs_review':
            needs_review_count += 1

    recomputed = False
    if extracted_count > 0:
        from .recompute import recompute_score_for_symbol
        await asyncio.to_thread(recompute_score_for_symbol, clean)
        recomputed = True

    from ..db.scores import get_score_by_symbol
    updated_score = get_score_by_symbol(clean)
    updated_reports = list_reports_by_symbol(clean)
    latest_verified_rep = next(
        (r for r in updated_reports if r.extraction_status == 'auto_verified' or r.status == 'valid'),
        None,
    )
    latest_verified_period = (
        updated_score.report_period_used
        if updated_score and updated_score.report_period_used
        else (
            f'{latest_verified_rep.fiscal_year} {latest_verified_rep.period} ({latest_verified_rep.level})'
            if latest_verified_rep
            else None
        )
    )
    stale_warning_after = updated_score.drivers.stale_filing_warning if updated_score else None
    extraction_complete = (auto_verified_count > 0 and needs_review_count == 0) or (
        extracted_count > 0 and stale_warning_after is None and needs_review_count == 0
    )

    if auto_verified_count > 0 and needs_review_count == 0:
        outcome = 'verified'
        summary = f'Verified {auto_verified_count} filing(s) · {downloaded_count} downloaded'
        if stale_warning_after is None:
            msg = f'Verified {latest_verified_period or clean} — filing is now current.'
        else:
            msg = f'Verified {auto_verified_count} filing(s) for {clean}; latest verified period remains stale.'
    elif needs_review_count > 0:
        outcome = 'updated'
        summary = f'Downloaded {downloaded_count} · {extracted_count} extracted ({needs_review_count} need review)'
        msg = f'Extracted {extracted_count} filing(s) for {clean}, but {needs_review_count} still require manual review (incomplete/unverified).'
    elif extracted_count > 0:
        outcome = 'updated'
        summary = f'Extracted {extracted_count} filing(s) · review needed'
        msg = f'Processed {extracted_count} filing(s) for {clean}; review required before verification.'
    else:
        outcome = 'no_change'
        summary = f'Checked · {downloaded_count} downloaded, no new extraction'
        msg = f'No valid new PDFs extracted for {clean}.'

    return {
        'ok': True,
        'symbol': clean,
        'found_filings': len(latest_filings),
        'downloaded': downloaded_count,
        'downloaded_count': downloaded_count,
        'extracted': extracted_count,
        'extracted_count': extracted_count,
        'auto_verified': auto_verified_count,
        'verified_count': auto_verified_count,
        'needs_review': needs_review_count,
        'review_count': needs_review_count,
        'newer_filing_found': newer_filing_found,
        'latest_verified_period': latest_verified_period,
        'stale_filing_warning': stale_warning_after,
        'extraction_complete': extraction_complete,
        'recomputed': recomputed,
        'outcome': outcome,
        'summary': summary,
        'before_status': 'stale_or_missing' if prior_latest_verified_date is None else 'has_prior',
        'after_status': 'auto_verified' if outcome == 'verified' else ('needs_review' if needs_review_count > 0 else 'unchanged'),
        'fields_updated': extracted_count,
        'error_reason': None,
        'message': msg,
    }
