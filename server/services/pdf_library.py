import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import pymupdf
from ..db.companies import list_companies
from ..db.connection import get_db, transaction
from ..db.downloader import get_downloaded_file_by_hash, list_downloaded_files
from ..extraction.locate import locate_statements
from ..extraction.period import (
    derive_fiscal_period,
    detect_fiscal_year_end_month,
    detect_months_covered_in_header,
    parse_period_end_date,
)
from ..models import CompanyRecord, StrictBase
from .cse_client import _memory_cache as cse_memory_cache
from .db_ops import backup_database
from .filings import classify_filing, extract_filing_period_info, is_amended_filing
from .pdf_cache import CSE_CDN_BASE, get_default_pdf_dir, is_valid_pdf_buffer
from .symbols import canonicalize_symbol

DEFAULT_PLAN_CSV = Path('data/reports/pdf_library_plan.csv')
DEFAULT_MANIFEST_JSON = Path('data/reports/pdf_library_manifest.json')
KNOWN_STOCK_ID_SYMBOLS: Dict[int, str] = {
    369: 'COMB.N0000',
    373: 'HNB.N0000',
    378: 'LOLC.N0000',
    389: 'DIAL.N0000',
    431: 'SAMP.N0000',
    505: 'HAYL.N0000',
    506: 'HHL.N0000',
    508: 'JKH.N0000',
    1074: 'VONE.N0000',
    1507: 'MELS.N0000',
}
_STOCK_ID_FROM_FLAT_RE = re.compile(r'^cmt__upload_report_file__(\d+)_')


class PdfPlanEntry(StrictBase):
    current_path: str
    current_name: str
    new_path: Optional[str] = None
    new_name: str = ''
    symbol: Optional[str] = None
    report_type: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    fiscal_year_label: str = ''
    period_end_date: Optional[str] = None
    is_amended: bool = False
    how_identified: str = 'unidentified'
    sha256: str
    file_size_bytes: int
    original_filename: str
    report_path: str = ''
    source_url: Optional[str] = None
    action: str = 'unidentified'


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_library_pdf_path(sha256: str, fallback_path: Optional[str] = None) -> str:
    try:
        hit = get_downloaded_file_by_hash(sha256)
        if hit is not None and Path(hit.local_path).exists():
            return hit.local_path
    except Exception:
        pass

    pdf_root = get_default_pdf_dir()
    if pdf_root.exists():
        for root, _, files in os.walk(pdf_root):
            for fn in sorted(files):
                if fn.lower().endswith('.pdf'):
                    cand = Path(root) / fn
                    try:
                        if compute_file_sha256(cand) == sha256:
                            return str(cand)
                    except OSError:
                        continue

    if fallback_path and Path(fallback_path).exists():
        return fallback_path
    raise FileNotFoundError(f'PDF with sha256={sha256} not found in library')


def _guess_report_rel_from_flat(filename: str) -> str:
    if '__' in filename:
        return filename.replace('__', '/')
    return filename


def _extract_stock_id(filename: str) -> Optional[int]:
    m = _STOCK_ID_FROM_FLAT_RE.match(filename)
    return int(m.group(1)) if m else None


def _find_in_feed_cache(report_rel: str) -> Optional[Dict[str, Any]]:
    target = report_rel.lstrip('/')
    for k, (val, _exp) in cse_memory_cache.items():
        if not str(k).startswith('finAnnFeed:'):
            continue
        items = val.get('reqFinancialAnnouncemnets') if isinstance(val, dict) else None
        if not isinstance(items, list):
            continue
        for item in items:
            p = str(item.get('path') or '').lstrip('/')
            if p == target:
                return item
    return None


def _read_first_pages_text(pdf_path: Path, max_pages: int = 10) -> str:
    doc = pymupdf.open(str(pdf_path))
    try:
        chunks = []
        for idx in range(min(max_pages, len(doc))):
            chunks.append(doc[idx].get_text('text') or '')
        return '\n'.join(chunks)
    finally:
        doc.close()


def classify_report_type_from_pdf(
    pdf_path: str,
    text_head: str = '',
) -> str:
    from ..extraction.columns import resolve_columns
    from ..extraction.table_extract import extract_statement_page_rows

    loc = locate_statements(pdf_path)
    primary_months: Optional[int] = None
    inc_pages = loc.comprehensive_income[:2]
    if inc_pages:
        try:
            _rows, raw_cols = extract_statement_page_rows(pdf_path, inc_pages, 'comprehensive_income')
            for pg in inc_pages:
                cols = resolve_columns(pdf_path, pg, 'comprehensive_income', raw_cols, is_annual_filing=False)
                for c in cols:
                    if c.period_role == 'current' and c.months_covered is not None:
                        primary_months = c.months_covered
                        break
                if primary_months is not None:
                    break
        except Exception:
            primary_months = None
        if primary_months is None:
            try:
                doc = pymupdf.open(pdf_path)
                inc_txt = '\n'.join(doc[pg - 1].get_text('text') or '' for pg in inc_pages if 1 <= pg <= len(doc))
                doc.close()
                primary_months = detect_months_covered_in_header(inc_txt, is_annual_filing=False)
            except Exception:
                primary_months = None

    if primary_months is None and text_head:
        primary_months = detect_months_covered_in_header(text_head[:3500], is_annual_filing=False)

    if primary_months is not None and primary_months < 12:
        return 'Quarterly'

    if primary_months == 12:
        has_annual_phrase = bool(
            re.search(r'\b(annual\s+report|year\s+ended|for\s+the\s+year)\b', text_head[:3500], re.IGNORECASE)
        )
        has_interim_title = bool(re.search(r'\binterim\b', text_head[:1500], re.IGNORECASE))
        if has_annual_phrase and not has_interim_title:
            return 'Annual'
        if not has_interim_title:
            return 'Annual'
        return 'Quarterly'

    has_interim = bool(
        re.search(
            r'\b(interim|(?:3|three|6|six|9|nine)\s+months?\s+ended|quarter\s+ended)\b',
            text_head[:3000],
            re.IGNORECASE,
        )
    )
    if has_interim:
        return 'Quarterly'
    has_ann = bool(re.search(r'\b(annual\s+report|year\s+ended)\b', text_head[:3000], re.IGNORECASE))
    if has_ann:
        return 'Annual'
    return classify_filing(text_head[:1500]) or 'Quarterly'


def _identify_pdf_file(
    file_path: Path,
    *,
    companies_by_symbol: Dict[str, CompanyRecord],
    symbol_by_stock_id: Dict[int, str],
) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[int], Optional[str], bool, str, str]:
    db = get_db()
    fname = file_path.name
    norm_rel = str(file_path).replace('\\', '/')
    rel_from_flat = _guess_report_rel_from_flat(fname)

    symbol: Optional[str] = None
    report_type: Optional[str] = None
    period_end: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    amended = False
    how = 'unidentified'
    report_path_found = rel_from_flat if fname.startswith('cmt__') else ''

    rep_row = db.execute(
        'SELECT symbol, fiscal_year, period, period_end_date, fiscal_year_end_month, months_covered FROM reports WHERE pdf_path = ? OR pdf_path = ? OR pdf_path LIKE ? LIMIT 1',
        (str(file_path), norm_rel, f'%/{fname}'),
    ).fetchone()
    if rep_row:
        symbol = rep_row['symbol']
        fiscal_year = rep_row['fiscal_year']
        fiscal_period = rep_row['period']
        period_end = rep_row['period_end_date']
        report_type = 'Annual' if str(rep_row['period']) == 'Annual' else 'Quarterly'
        how = 'db:reports'

    dl_row = db.execute(
        'SELECT * FROM downloaded_files WHERE local_path = ? OR local_path = ? OR original_filename = ? OR report_path = ? LIMIT 1',
        (str(file_path), norm_rel, fname, rel_from_flat),
    ).fetchone()
    if dl_row:
        symbol = symbol or dl_row['symbol']
        report_type = report_type or dl_row['report_type']
        if dl_row['period_end_date'] and (
            not period_end
            or (period_end >= '2027-01-01' and dl_row['period_end_date'] < period_end)
        ):
            period_end = dl_row['period_end_date']
        else:
            period_end = period_end or dl_row['period_end_date']
        fiscal_year = fiscal_year or dl_row['fiscal_year']
        fiscal_period = fiscal_period or dl_row['fiscal_period']
        amended = amended or bool(dl_row['is_amended'])
        report_path_found = dl_row['report_path'] or report_path_found
        if how == 'unidentified':
            how = 'db:downloaded_files'

    if not symbol:
        prov_row = db.execute(
            """SELECT r.symbol, r.fiscal_year, r.period, r.period_end_date
               FROM report_provenance p JOIN reports r ON r.id = p.report_id
               WHERE p.pdf_path = ? OR p.pdf_path = ? OR p.pdf_path LIKE ? LIMIT 1""",
            (str(file_path), norm_rel, f'%/{fname}'),
        ).fetchone()
        if prov_row:
            symbol = prov_row['symbol']
            fiscal_year = fiscal_year or prov_row['fiscal_year']
            fiscal_period = fiscal_period or prov_row['period']
            period_end = period_end or prov_row['period_end_date']
            report_type = report_type or ('Annual' if str(prov_row['period']) == 'Annual' else 'Quarterly')
            how = 'db:report_provenance'

    if not (symbol and report_type and period_end):
        di_row = db.execute(
            'SELECT symbol, report_type, is_amended, fiscal_year, fiscal_period, period_end_date, report_path FROM download_items WHERE target_path = ? OR target_path = ? OR report_path = ? LIMIT 1',
            (str(file_path), norm_rel, rel_from_flat),
        ).fetchone()
        if di_row:
            symbol = symbol or di_row['symbol']
            report_type = report_type or di_row['report_type']
            amended = amended or bool(di_row['is_amended'])
            fiscal_year = fiscal_year or di_row['fiscal_year']
            fiscal_period = fiscal_period or di_row['fiscal_period']
            period_end = period_end or di_row['period_end_date']
            report_path_found = di_row['report_path'] or report_path_found
            if how == 'unidentified':
                how = 'db:download_items'

    if not (symbol and report_type and period_end):
        ing_row = db.execute(
            'SELECT symbol, report_type, file_text, fiscal_year_hint, period_hint, report_path FROM ingestion_jobs WHERE report_path = ? LIMIT 1',
            (rel_from_flat,),
        ).fetchone()
        if ing_row:
            symbol = symbol or ing_row['symbol']
            report_type = report_type or ing_row['report_type']
            ft = str(ing_row['file_text'] or '')
            amended = amended or is_amended_filing(ft)
            period_end = period_end or parse_period_end_date(ft)
            fiscal_year = fiscal_year or ing_row['fiscal_year_hint']
            fiscal_period = fiscal_period or ing_row['period_hint']
            report_path_found = ing_row['report_path'] or report_path_found
            if how == 'unidentified':
                how = 'db:ingestion_jobs'

    if not symbol:
        sid = _extract_stock_id(fname)
        if sid is not None and sid in symbol_by_stock_id:
            symbol = symbol_by_stock_id[sid]
            if how == 'unidentified':
                how = 'filename:stock_id'

    if not (symbol and report_type and period_end) and report_path_found:
        cached_item = _find_in_feed_cache(report_path_found)
        if cached_item is not None:
            raw_sym = str(cached_item.get('symbol') or '').strip()
            if raw_sym and not symbol:
                symbol = canonicalize_symbol(raw_sym, companies_by_symbol.keys())
            ft = str(cached_item.get('fileText') or '')
            report_type = report_type or classify_filing(ft)
            amended = amended or is_amended_filing(ft)
            period_end = period_end or parse_period_end_date(ft)
            if how == 'unidentified':
                how = 'feed_cache'

    if not (symbol and report_type and period_end and fiscal_year):
        try:
            text_head = _read_first_pages_text(file_path, max_pages=10)
        except Exception:
            text_head = ''
        if text_head:
            if not symbol:
                low_head = text_head[:2500].lower()
                for sym_cand, comp in companies_by_symbol.items():
                    cname = comp.name.strip().lower()
                    if len(cname) >= 6 and cname in low_head:
                        symbol = sym_cand
                        break
            if not report_type:
                report_type = classify_report_type_from_pdf(str(file_path), text_head)
            if not amended:
                amended = is_amended_filing(text_head[:2000])
            if not period_end:
                period_end = parse_period_end_date(text_head)
            if period_end and symbol and symbol in companies_by_symbol:
                comp = companies_by_symbol[symbol]
                months_cov = detect_months_covered_in_header(text_head, is_annual_filing=(report_type == 'Annual'))
                fye = comp.fiscal_year_end_month or detect_fiscal_year_end_month(
                    fp_columns=[],
                    fp_text=text_head[:3500],
                    is_annual_filing=(report_type == 'Annual'),
                    period_end_month=int(period_end.split('-')[1]),
                )
                if fye:
                    fy_d, p_d = derive_fiscal_period(
                        period_end,
                        months_covered=months_cov,
                        fye_month=fye,
                        is_annual_filing=(report_type == 'Annual'),
                    )
                    fiscal_year = fiscal_year or fy_d
                    fiscal_period = fiscal_period or p_d
            if how == 'unidentified' and symbol and report_type and period_end:
                how = 'pdf:content'
            elif symbol and report_type and period_end and how == 'filename:stock_id':
                how = 'filename+pdf'

    if period_end and symbol and symbol in companies_by_symbol:
        comp = companies_by_symbol[symbol]
        fye = comp.fiscal_year_end_month
        if fye:
            fy_d, p_d = derive_fiscal_period(
                period_end,
                months_covered=12 if report_type == 'Annual' else 3,
                fye_month=fye,
                is_annual_filing=(report_type == 'Annual'),
            )
            fiscal_year = fy_d
            fiscal_period = 'Annual' if report_type == 'Annual' else p_d

    if period_end and not fiscal_year and symbol and symbol in companies_by_symbol:
        fye = companies_by_symbol[symbol].fiscal_year_end_month or 12
        fy_d, p_d = derive_fiscal_period(
            period_end,
            months_covered=12 if report_type == 'Annual' else 3,
            fye_month=fye,
            is_annual_filing=(report_type == 'Annual'),
        )
        fiscal_year = fy_d
        fiscal_period = 'Annual' if report_type == 'Annual' else p_d

    if not fiscal_year and report_type and period_end:
        try:
            fiscal_year = int(period_end.split('-')[0])
        except ValueError:
            pass

    return symbol, report_type, period_end, fiscal_year, fiscal_period, amended, how, report_path_found


def derive_folder_and_period_from_end_date(
    *,
    period_end_date: Optional[str],
    fye_month: Optional[int],
    report_type: str,
) -> Tuple[str, str]:
    eff_fye = fye_month if fye_month is not None else 12
    is_ann = report_type == 'Annual'
    if period_end_date:
        try:
            fy, fp = derive_fiscal_period(
                period_end_date,
                months_covered=12 if is_ann else 3,
                fye_month=eff_fye,
                is_annual_filing=is_ann,
            )
            if eff_fye != 12:
                fy_folder = f'FY{fy - 1}-{fy % 100:02d}'
            else:
                fy_folder = f'FY{fy}'
            return fy_folder, ('Annual' if is_ann else fp)
        except Exception:
            pass
    return 'FYunknown', ('Annual' if is_ann else 'Quarterly')


def format_fiscal_year_folder(fiscal_year: Optional[int], fye_month: Optional[int]) -> str:
    if not fiscal_year:
        return 'FYunknown'
    if fye_month is not None and fye_month != 12:
        start_yr = fiscal_year - 1
        end_2 = f'{fiscal_year % 100:02d}'
        return f'FY{start_yr}-{end_2}'
    return f'FY{fiscal_year}'


def format_report_filename_stem(
    *,
    report_type: str,
    fiscal_period: Optional[str],
    period_end_date: Optional[str],
    is_amended: bool = False,
    fallback_stem: str = 'report',
) -> str:
    end_seg = period_end_date or fallback_stem
    fp_clean = (fiscal_period or '').strip()
    if report_type == 'Annual' or fp_clean.lower() == 'annual':
        period_lbl = 'Annual'
    elif fp_clean in ('Q1', 'Q2', 'Q3', 'Q4'):
        period_lbl = fp_clean
    else:
        period_lbl = 'Quarterly'
    suffix = '_amended' if is_amended else ''
    return f'{end_seg}_{period_lbl}{suffix}'


def build_reorganization_plan(
    *,
    pdf_dir: Optional[Path] = None,
    plan_csv_path: Path = DEFAULT_PLAN_CSV,
    include_nested: bool = True,
) -> List[PdfPlanEntry]:
    root = pdf_dir or get_default_pdf_dir()
    if not root.exists():
        return []

    companies = list_companies()
    companies_by_symbol = {c.symbol: c for c in companies}
    symbol_by_stock_id = dict(KNOWN_STOCK_ID_SYMBOLS)
    for c in companies:
        if c.stock_id:
            symbol_by_stock_id[int(c.stock_id)] = c.symbol

    candidate_files: List[Path] = []
    for cur_root, _, files in os.walk(root):
        cur_p = Path(cur_root)
        if not include_nested and cur_p != root:
            continue
        for fn in sorted(files):
            if fn.lower().endswith('.pdf'):
                candidate_files.append(cur_p / fn)

    seen_hashes: Dict[str, Path] = {}
    reserved_targets: Set[str] = set()
    entries: List[PdfPlanEntry] = []

    for fpath in candidate_files:
        sha = compute_file_sha256(fpath)
        fsize = fpath.stat().st_size
        orig_name = fpath.name
        sym, rtype, p_end, fy, fp, amended, how, rel_rp = _identify_pdf_file(
            fpath,
            companies_by_symbol=companies_by_symbol,
            symbol_by_stock_id=symbol_by_stock_id,
        )
        src_url = f'{CSE_CDN_BASE}/{rel_rp.lstrip("/")}' if rel_rp else None

        if not sym or not rtype or not p_end:
            entries.append(
                PdfPlanEntry(
                    current_path=str(fpath),
                    current_name=orig_name,
                    new_path=None,
                    new_name='',
                    symbol=sym,
                    report_type=rtype,
                    fiscal_year=fy,
                    fiscal_period=fp,
                    fiscal_year_label=f'FY{fy}' if fy else '',
                    period_end_date=p_end,
                    is_amended=amended,
                    how_identified=how,
                    sha256=sha,
                    file_size_bytes=fsize,
                    original_filename=orig_name,
                    report_path=rel_rp,
                    source_url=src_url,
                    action='unidentified',
                )
            )
            continue

        comp_obj = companies_by_symbol.get(sym) if sym else None
        fye_month = comp_obj.fiscal_year_end_month if comp_obj else None
        fy_label, derived_fp = derive_folder_and_period_from_end_date(
            period_end_date=p_end,
            fye_month=fye_month,
            report_type=rtype,
        )
        fp = derived_fp
        base_stem = format_report_filename_stem(
            report_type=rtype,
            fiscal_period=derived_fp,
            period_end_date=p_end,
            is_amended=amended,
        )

        if sha in seen_hashes:
            canon_target = seen_hashes[sha]
            entries.append(
                PdfPlanEntry(
                    current_path=str(fpath),
                    current_name=orig_name,
                    new_path=str(canon_target),
                    new_name=canon_target.name,
                    symbol=sym,
                    report_type=rtype,
                    fiscal_year=fy,
                    fiscal_period=fp,
                    fiscal_year_label=fy_label,
                    period_end_date=p_end,
                    is_amended=amended,
                    how_identified=how,
                    sha256=sha,
                    file_size_bytes=fsize,
                    original_filename=orig_name,
                    report_path=rel_rp,
                    source_url=src_url,
                    action='deduplicate',
                )
            )
            continue

        target_dir = root / sym / fy_label
        candidate = target_dir / f'{base_stem}.pdf'
        conflict = False
        idx = 2
        while str(candidate) in reserved_targets:
            conflict = True
            candidate = target_dir / f'{base_stem}_v{idx}.pdf'
            idx += 1
        reserved_targets.add(str(candidate))
        seen_hashes[sha] = candidate

        if fpath.resolve() == candidate.resolve():
            action = 'keep'
        elif conflict:
            action = 'rename_conflict'
        else:
            action = 'move'

        entries.append(
            PdfPlanEntry(
                current_path=str(fpath),
                current_name=orig_name,
                new_path=str(candidate),
                new_name=candidate.name,
                symbol=sym,
                report_type=rtype,
                fiscal_year=fy,
                fiscal_period=fp,
                fiscal_year_label=fy_label,
                period_end_date=p_end,
                is_amended=amended,
                how_identified=how,
                sha256=sha,
                file_size_bytes=fsize,
                original_filename=orig_name,
                report_path=rel_rp,
                source_url=src_url,
                action=action,
            )
        )

    plan_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with plan_csv_path.open('w', newline='', encoding='utf-8') as fh:
        writer = csv.writer(fh)
        writer.writerow(['current_name', 'new_name', 'symbol', 'type', 'period_end', 'how_identified', 'action'])
        for e in entries:
            writer.writerow([
                e.current_name,
                e.new_name,
                e.symbol or '',
                e.report_type or '',
                e.period_end_date or '',
                e.how_identified,
                e.action,
            ])

    return entries


def _update_path_references(db: Any, old_p: str, new_p: str) -> None:
    old_slash = old_p.replace('\\', '/')
    old_back = old_p.replace('/', '\\')
    old_name = Path(old_p).name
    is_flat_old = Path(old_p).parent.name == 'pdfs'
    candidates = [old_p, old_slash, old_back]
    if is_flat_old:
        candidates.extend([f'data/pdfs/{old_name}', f'data\\pdfs\\{old_name}'])
    for candidate in dict.fromkeys(candidates):
        db.execute('UPDATE reports SET pdf_path = ? WHERE pdf_path = ?', (new_p, candidate))
        db.execute('UPDATE report_provenance SET pdf_path = ? WHERE pdf_path = ?', (new_p, candidate))
        db.execute('UPDATE download_items SET target_path = ? WHERE target_path = ?', (new_p, candidate))
        db.execute('UPDATE download_items SET deduped_from_path = ? WHERE deduped_from_path = ?', (new_p, candidate))
        db.execute('UPDATE unmapped_labels SET pdf_path = ? WHERE pdf_path = ?', (new_p, candidate))
        db.execute('UPDATE downloaded_files SET local_path = ? WHERE local_path = ?', (new_p, candidate))

    cache_rows = db.execute('SELECT cache_key, value_json FROM extraction_cache').fetchall()
    for cr in cache_rows:
        vj = str(cr['value_json'] or '')
        if old_slash in vj or old_back in vj:
            updated_vj = vj.replace(old_back, new_p).replace(old_slash, new_p)
            if updated_vj != vj:
                db.execute('UPDATE extraction_cache SET value_json = ? WHERE cache_key = ?', (updated_vj, cr['cache_key']))


def apply_reorganization_plan(
    *,
    pdf_dir: Optional[Path] = None,
    plan_csv_path: Path = DEFAULT_PLAN_CSV,
    manifest_json_path: Path = DEFAULT_MANIFEST_JSON,
    include_nested: bool = True,
) -> Dict[str, Any]:
    entries = build_reorganization_plan(
        pdf_dir=pdf_dir,
        plan_csv_path=plan_csv_path,
        include_nested=include_nested,
    )
    backup_path = backup_database()
    db = get_db()
    now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    copied_new_files: List[Path] = []
    manifest_entries: List[Dict[str, Any]] = []

    for e in entries:
        if e.action in ('move', 'rename_conflict') and e.new_path:
            src = Path(e.current_path)
            dst = Path(e.new_path)
            if src.resolve() != dst.resolve():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                copied_new_files.append(dst)
                dst_sha = compute_file_sha256(dst)
                if dst_sha != e.sha256:
                    raise RuntimeError(f'SHA-256 verification failed copying {src} -> {dst}')

    with transaction(db):
        for e in entries:
            if e.action == 'unidentified' or not e.new_path or not e.symbol or not e.report_type:
                continue
            _update_path_references(db, e.current_path, e.new_path)
            rel_key = e.report_path or f'local/{e.symbol}/{e.original_filename}'
            db.execute(
                """INSERT INTO downloaded_files (
                  id, symbol, report_path, report_type, is_amended,
                  fiscal_year, fiscal_period, period_end_date, filed_date,
                  local_path, content_hash, file_size_bytes,
                  original_filename, source_url, sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_path) DO UPDATE SET
                  local_path = excluded.local_path,
                  content_hash = excluded.content_hash,
                  sha256 = excluded.sha256,
                  original_filename = COALESCE(downloaded_files.original_filename, excluded.original_filename),
                  source_url = COALESCE(downloaded_files.source_url, excluded.source_url)""",
                (
                    str(uuid.uuid4()),
                    e.symbol,
                    rel_key,
                    e.report_type,
                    1 if e.is_amended else 0,
                    e.fiscal_year,
                    e.fiscal_period,
                    e.period_end_date,
                    e.new_path,
                    e.sha256,
                    e.file_size_bytes,
                    e.original_filename,
                    e.source_url,
                    e.sha256,
                    now,
                ),
            )
            manifest_entries.append(
                {
                    'old_path': e.current_path,
                    'new_path': e.new_path,
                    'sha256': e.sha256,
                    'action': e.action,
                    'symbol': e.symbol,
                    'original_filename': e.original_filename,
                    'source_url': e.source_url,
                }
            )

    for e in entries:
        if e.action in ('move', 'rename_conflict', 'deduplicate') and e.new_path:
            old_p = Path(e.current_path)
            new_p = Path(e.new_path)
            if (
                old_p.exists()
                and old_p.resolve() != new_p.resolve()
                and new_p.exists()
                and compute_file_sha256(new_p) == e.sha256
            ):
                old_p.unlink(missing_ok=True)

    root = pdf_dir or get_default_pdf_dir()
    if root.exists():
        for cur_root, _dirs, _files in os.walk(root, topdown=False):
            cp = Path(cur_root)
            if cp != root and not any(cp.iterdir()):
                try:
                    cp.rmdir()
                except OSError:
                    pass

    manifest_json_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_payload = {
        'created_at': now,
        'backup_path': backup_path,
        'entries': manifest_entries,
    }
    manifest_json_path.write_text(json.dumps(manifest_payload, indent=2), encoding='utf-8')

    return {
        'backup_path': backup_path,
        'plan_csv': str(plan_csv_path),
        'manifest_json': str(manifest_json_path),
        'total_scanned': len(entries),
        'moved': sum(1 for e in entries if e.action == 'move'),
        'deduplicated': sum(1 for e in entries if e.action == 'deduplicate'),
        'conflicts': sum(1 for e in entries if e.action == 'rename_conflict'),
        'kept': sum(1 for e in entries if e.action == 'keep'),
        'unidentified': [e.current_name for e in entries if e.action == 'unidentified'],
    }


def undo_reorganization(manifest_json_path: Path = DEFAULT_MANIFEST_JSON) -> Dict[str, Any]:
    if not manifest_json_path.exists():
        raise FileNotFoundError(f'Manifest not found: {manifest_json_path}')
    payload = json.loads(manifest_json_path.read_text(encoding='utf-8'))
    entries = payload.get('entries', [])
    db = get_db()
    restored = 0

    for item in entries:
        old_p = Path(item['old_path'])
        new_p = Path(item['new_path'])
        if old_p.resolve() == new_p.resolve():
            continue
        if new_p.exists():
            old_p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(new_p, old_p)
            if compute_file_sha256(old_p) != item['sha256']:
                raise RuntimeError(f'SHA-256 mismatch restoring {new_p} -> {old_p}')
            restored += 1

    with transaction(db):
        for item in entries:
            _update_path_references(db, item['new_path'], item['old_path'])

    for item in entries:
        if item.get('action') in ('move', 'rename_conflict'):
            new_p = Path(item['new_path'])
            old_p = Path(item['old_path'])
            if new_p.exists() and old_p.exists() and new_p.resolve() != old_p.resolve():
                new_p.unlink(missing_ok=True)

    return {'restored_files': restored, 'entries': len(entries)}


def open_library_file(path_str: str) -> str:
    pdf_root = get_default_pdf_dir().resolve()
    cand = Path(path_str).resolve()
    if not str(cand).startswith(str(pdf_root)) or not cand.is_file():
        raise ValueError('File must exist inside data/pdfs')
    if sys.platform == 'win32':
        os.startfile(str(cand))
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(cand)])
    else:
        subprocess.Popen(['xdg-open', str(cand)])
    return str(cand)


def get_library_tree() -> Dict[str, Any]:
    db = get_db()
    files = list_downloaded_files()
    companies_all = list_companies()
    companies = {c.symbol: c.name for c in companies_all}
    fye_by_symbol = {c.symbol: c.fiscal_year_end_month for c in companies_all}
    rep_rows = db.execute('SELECT pdf_path, extraction_status FROM reports WHERE pdf_path IS NOT NULL').fetchall()
    ext_by_path: Dict[str, str] = {}
    for r in rep_rows:
        ext_by_path[str(r['pdf_path'])] = str(r['extraction_status'] or 'unknown')
        ext_by_path[str(r['pdf_path']).replace('\\', '/')] = str(r['extraction_status'] or 'unknown')

    grouped: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    total_size = 0
    for f in files:
        total_size += int(f.file_size_bytes or 0)
        fy_lbl, _ = derive_folder_and_period_from_end_date(
            period_end_date=f.period_end_date,
            fye_month=fye_by_symbol.get(f.symbol),
            report_type=f.report_type,
        )
        lp_norm = f.local_path.replace('\\', '/')
        ext_stat = ext_by_path.get(f.local_path) or ext_by_path.get(lp_norm)
        grouped.setdefault(f.symbol, {}).setdefault(fy_lbl, []).append(
            {
                'id': f.id,
                'symbol': f.symbol,
                'filename': Path(f.local_path).name,
                'original_filename': f.original_filename or '',
                'report_type': f.report_type,
                'fiscal_year': f.fiscal_year,
                'fiscal_period': f.fiscal_period,
                'period_end_date': f.period_end_date,
                'file_size_bytes': f.file_size_bytes,
                'sha256': f.sha256 or f.content_hash,
                'local_path': f.local_path,
                'source_url': f.source_url or '',
                'extraction_status': ext_stat,
            }
        )

    company_nodes: List[Dict[str, Any]] = []
    for sym in sorted(grouped.keys()):
        years_map = grouped[sym]
        year_nodes = [
            {
                'fiscal_year_label': yl,
                'files': sorted(years_map[yl], key=lambda x: (x['period_end_date'] or '', x['filename']), reverse=True),
            }
            for yl in sorted(years_map.keys(), reverse=True)
        ]
        company_nodes.append(
            {
                'symbol': sym,
                'company_name': companies.get(sym, sym),
                'file_count': sum(len(y['files']) for y in year_nodes),
                'years': year_nodes,
            }
        )

    return {
        'companies': company_nodes,
        'total_files': len(files),
        'total_size_bytes': total_size,
    }
