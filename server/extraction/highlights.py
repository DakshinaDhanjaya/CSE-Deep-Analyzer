"""Rule-only extractor for Sri Lankan CSE highlights/summary ratios.

Extracts `npl_ratio`, `capital_adequacy_ratio`, `dividends_per_share` (and
optionally flags `dividends_paid` matches) from PDF Highlights/Summary pages
using the canonical aliases in `term_library.py`. Applies strict sanity bounds
so page numbers, fiscal years, or unrelated figures are never captured.
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Optional

import pymupdf

from .term_library import SLFRS_SYNONYM_LIBRARY

_NUM_PCT_RE = re.compile(r'(?<!\d)(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)\s*(%|bps)?', re.I)
_YEAR_RE = re.compile(r'^(19|20)\d{2}$')


def _normalize_label(s: str) -> str:
    return ' '.join(re.sub(r'[^a-z0-9()%.\s]', ' ', (s or '').lower()).split())


def _extract_first_valid_number(
    tail: str,
    min_val: float,
    max_val: float,
    allow_bps: bool = False,
    require_pct_or_decimal: bool = False,
) -> Optional[float]:
    for m in _NUM_PCT_RE.finditer(tail):
        raw_num = m.group(1).replace(',', '')
        unit = (m.group(2) or '').lower()
        if _YEAR_RE.match(raw_num) and not unit:
            continue
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if unit == 'bps':
            if not allow_bps:
                continue
            val = val / 100.0
        if require_pct_or_decimal and not unit and '.' not in raw_num:
            # Avoid grabbing stray integer counts/notes (e.g. "Note 18", "Stage 3")
            continue
        if min_val <= val <= max_val:
            return round(val, 2)
    return None


def extract_ratios_from_text_lines(
    lines: List[str],
    is_bank_or_finance: bool = False,
) -> Dict[str, float]:
    """Pure text-line extractor (unit-testable without a PDF)."""
    out: Dict[str, float] = {}

    dps_aliases = sorted(
        [a.lower() for a in SLFRS_SYNONYM_LIBRARY.get('dividends_per_share', {}).get('aliases', [])],
        key=len,
        reverse=True,
    )
    npl_aliases = sorted(
        [a.lower() for a in SLFRS_SYNONYM_LIBRARY.get('npl_ratio', {}).get('aliases', [])],
        key=len,
        reverse=True,
    )
    car_aliases = sorted(
        [a.lower() for a in SLFRS_SYNONYM_LIBRARY.get('capital_adequacy_ratio', {}).get('aliases', [])],
        key=len,
        reverse=True,
    )

    # Strict exclusion phrases for NPL/CAR/DPS so we never grab coverage, regulatory minimums, or industry narrative
    prose_exclude = ("sector's", 'sector’s', "industry's", 'industry’s', 'peer average')
    npl_exclude = ('to stage 3 loans ratio', 'provision', 'coverage') + prose_exclude
    car_exclude = ('minimum', 'regulatory requirement', 'icaap', 'process', 'buffer') + prose_exclude
    dps_exclude = ('payout ratio', 'yield', 'note ', 'proposed and') + prose_exclude

    for raw_line in lines:
        clean = ' '.join((raw_line or '').split())
        if not clean or len(clean) > 140:
            continue
        low = clean.lower()

        if 'dividends_per_share' not in out and not any(ex in low for ex in dps_exclude):
            for alias in dps_aliases:
                idx = low.find(alias)
                if idx != -1:
                    tail = clean[idx + len(alias):]
                    # Also handle "LKR 7.00 Dividend per share" (value before alias)
                    head = clean[:idx]
                    val = _extract_first_valid_number(tail, 0.05, 500.0, require_pct_or_decimal=False)
                    if val is None and ('lkr' in head.lower() or 'rs' in head.lower()):
                        val = _extract_first_valid_number(head, 0.05, 500.0, require_pct_or_decimal=False)
                    if val is not None:
                        out['dividends_per_share'] = val
                        break

        if is_bank_or_finance:
            if 'npl_ratio' not in out and not any(ex in low for ex in npl_exclude):
                for alias in npl_aliases:
                    idx = low.find(alias)
                    if idx != -1:
                        tail = clean[idx + len(alias):]
                        val = _extract_first_valid_number(tail, 0.05, 45.0, allow_bps=True, require_pct_or_decimal=True)
                        if val is None:
                            # Handle "0.91% - Stage 3 ratio"
                            head = clean[:idx]
                            val = _extract_first_valid_number(head, 0.05, 45.0, allow_bps=True, require_pct_or_decimal=True)
                        if val is not None:
                            out['npl_ratio'] = val
                            break

            if 'capital_adequacy_ratio' not in out and not any(ex in low for ex in car_exclude):
                for alias in car_aliases:
                    idx = low.find(alias)
                    if idx != -1:
                        tail = clean[idx + len(alias):]
                        val = _extract_first_valid_number(tail, 5.0, 60.0, require_pct_or_decimal=True)
                        if val is not None:
                            out['capital_adequacy_ratio'] = val
                            break

        target_keys = ('dividends_per_share', 'npl_ratio', 'capital_adequacy_ratio') if is_bank_or_finance else ('dividends_per_share',)
        if all(k in out for k in target_keys):
            break

    return out


def extract_highlights_ratios_from_pdf(
    pdf_path: str,
    is_bank_or_finance: bool = False,
    max_pages: int = 40,
) -> Dict[str, float]:
    """Scan front Highlights/Summary pages of a PDF for NPL, CAR, and DPS."""
    if not pdf_path or not os.path.isfile(pdf_path):
        return {}
    lines: List[str] = []
    try:
        doc = pymupdf.open(pdf_path)
        limit = min(len(doc), max_pages)
        for pi in range(limit):
            txt = doc[pi].get_text('text') or ''
            if txt:
                lines.extend(txt.splitlines())
        doc.close()
    except Exception:
        return {}
    return extract_ratios_from_text_lines(lines, is_bank_or_finance=is_bank_or_finance)
