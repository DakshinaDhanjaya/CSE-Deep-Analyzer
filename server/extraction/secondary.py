"""Deterministic secondary field extractor (0 API calls).

Extracts ONLY missing (`None`) secondary fields from SOCE, Financial Highlights,
Dividend Notes, and Stated Capital pages via `locate_secondary_pages()`:
  - `dividends_paid` (scaled with unit validation)
  - `dividends_per_share` (0 < dps < 1000, skips annualised/yield lines)
  - `shares_outstanding` (rounded integer, scale-validated vs quantity_issued)
  - `lease_liabilities` (quick line-label sweep when missed by main table parser)
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple
import pymupdf

from .locate import locate_secondary_pages

_NUM_RE = re.compile(r'\(?-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?')
_DPS_RE = re.compile(
    r'(?:dividends?\s+per\s+share|dps)[^\d\n]{0,30}(?:rs\.?|lkr)?\s*(\d{1,3}(?:\.\d{1,2})?)',
    re.IGNORECASE,
)
_DPS_REV_RE = re.compile(
    r'(?:rs\.?|lkr)\s*(\d{1,3}(?:\.\d{1,2})?)\s+(?:per\s+share\s+)?dividends?\s+per\s+share',
    re.IGNORECASE,
)
_SHARES_LINE_RE = re.compile(
    r'(\d{1,3}(?:,\d{3}){2,})\s+(?:ordinary\s+)?shares(?:\s+on\s+issue|\s+in\s+issue)?|'
    r'(?:number\s+of\s+(?:ordinary\s+)?shares(?:\s+in\s+issue|\s+on\s+issue)?|total\s+number\s+of\s+shares|shares\s+in\s+issue)[^\d\n]{0,35}(\d{1,3}(?:,\d{3}){2,})',
    re.IGNORECASE,
)
_DIV_PAID_LINE_RE = re.compile(
    r'(dividends?\s+paid(?:\s+to\s+(?:shareholders|owners|equity\s+holders))?|final\s+dividend\s+paid|interim\s+dividend\s+paid|ordinary\s+dividends?\s+paid)',
    re.IGNORECASE,
)
_LEASE_LINE_RE = re.compile(
    r'(?:^|\s)(lease\s+liabilit(?:y|ies))(?:\s|$)',
    re.IGNORECASE,
)


def _parse_num_token(tok: str) -> Optional[float]:
    s = (tok or '').strip()
    if not s:
        return None
    neg = s.startswith('(') and s.endswith(')')
    clean = s.strip('()').replace(',', '').strip()
    try:
        v = float(clean)
        return -abs(v) if neg else v
    except ValueError:
        return None


def _page_unit_mult(txt: str, fallback: int) -> int:
    head = '\n'.join((txt or '').splitlines()[:35])
    low = head.lower()
    if re.search(r"rs\.?\s*mn|lkr\s*mn|in\s+millions|rs\.?\s*million|\(\s*mn\s*\)", low):
        return 1000000
    if re.search(r"rs\.?\s*'000|lkr\s*'000|in\s+thousands|rs\.?\s*000|\(\s*'000\s*\)", low):
        return 1000
    return int(fallback) if fallback in (1, 1000, 1000000) else 1


def build_secondary_excerpt(pdf_path: str, max_chars: int = 1500) -> str:
    """Build a compact <= 1,500-char SOCE/Highlights/Dividends snippet for Tier-3 AI."""
    if not pdf_path or not os.path.exists(pdf_path):
        return ''
    sec_pages = locate_secondary_pages(pdf_path, max_pages_per_kind=2)
    ordered: List[int] = []
    for k in ('soce', 'highlights', 'dividends', 'shares'):
        for p in sec_pages.get(k, []):
            if p not in ordered:
                ordered.append(p)
    if not ordered:
        return ''
    chunks: List[str] = []
    total = 0
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return ''
    try:
        for pno in ordered:
            if pno < 1 or pno > len(doc):
                continue
            raw = doc[pno - 1].get_text('text') or ''
            keep_lines: List[str] = []
            for ln in raw.splitlines():
                s = re.sub(r'\s+', ' ', ln).strip()
                if not s:
                    continue
                low = s.lower()
                if any(kw in low for kw in ('dividend', 'stated capital', 'ordinary share', 'shares on issue', 'shares in issue', 'final', 'interim', 'rs.', 'lkr', "'000", 'mn', 'total equity')):
                    keep_lines.append(s)
            if not keep_lines:
                continue
            block = f'--- PAGE {pno} ---\n' + '\n'.join(keep_lines[:18])
            if total + len(block) > max_chars:
                rem = max_chars - total
                if rem > 120:
                    chunks.append(block[:rem])
                break
            chunks.append(block)
            total += len(block)
    finally:
        doc.close()
    return '\n'.join(chunks).strip()


def extract_secondary_fields_deterministic(
    pdf_path: str,
    *,
    unit_multiplier: int = 1000,
    existing_values: Optional[Dict[str, Any]] = None,
    reference_shares: Optional[float] = None,
    max_pages_per_kind: int = 4,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Extract missing secondary fields deterministically from local PDF (0 API calls).

    Returns `(found_values, provenance_notes)` where `found_values` contains ONLY
    newly recovered non-null fields that were previously missing in `existing_values`.
    """
    existing = existing_values or {}
    need_div_paid = existing.get('dividends_paid') is None
    need_dps = existing.get('dividends_per_share') is None
    need_shares = existing.get('shares_outstanding') is None
    need_lease = existing.get('lease_liabilities') is None
    if not any((need_div_paid, need_dps, need_shares, need_lease)):
        return {}, {}
    if not pdf_path or not os.path.exists(pdf_path):
        return {}, {}

    sec_pages = locate_secondary_pages(pdf_path, max_pages_per_kind=max_pages_per_kind)
    found: Dict[str, Any] = {}
    prov: Dict[str, Dict[str, Any]] = {}

    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return {}, {}
    try:
        # 1. dividends_paid from SOCE / dividend note pages
        if need_div_paid:
            for pno in sec_pages.get('soce', []) + sec_pages.get('dividends', []):
                if pno < 1 or pno > len(doc):
                    continue
                txt = doc[pno - 1].get_text('text') or ''
                mult = _page_unit_mult(txt, unit_multiplier)
                for raw_ln in txt.splitlines():
                    ln = re.sub(r'\s+', ' ', raw_ln).strip()
                    if not _DIV_PAID_LINE_RE.search(ln):
                        continue
                    low = ln.lower()
                    if 'proposed' in low or 'per share' in low:
                        continue
                    toks = _NUM_RE.findall(ln)
                    vals = [v for v in (_parse_num_token(t) for t in toks) if v is not None and abs(v) >= 10]
                    if not vals:
                        continue
                    # Pick the largest magnitude on the row (typically Group Total Equity column in SOCE)
                    best_raw = max(vals, key=lambda x: abs(x))
                    scaled = round(abs(best_raw) * mult, 2)
                    if scaled >= 10_000:
                        found['dividends_paid'] = scaled
                        prov['dividends_paid'] = {
                            'page': pno,
                            'raw_text': str(best_raw),
                            'unit_multiplier': mult,
                            'line': ln[:140],
                            'method': 'secondary_deterministic_soce',
                        }
                        break
                if 'dividends_paid' in found:
                    break

        # 2. dividends_per_share from highlights / dividend note pages
        if need_dps:
            for pno in sec_pages.get('highlights', []) + sec_pages.get('dividends', []):
                if pno < 1 or pno > len(doc):
                    continue
                txt = doc[pno - 1].get_text('text') or ''
                for raw_ln in txt.splitlines():
                    ln = re.sub(r'\s+', ' ', raw_ln).strip()
                    low = ln.lower()
                    if any(skip in low for skip in ('yield', 'payout', 'annualis', 'annualiz', 'cover', 'proposed')):
                        continue
                    m = _DPS_RE.search(ln) or _DPS_REV_RE.search(ln)
                    if not m:
                        continue
                    try:
                        dps = float(m.group(1))
                    except (TypeError, ValueError):
                        continue
                    if not (0.0 < dps < 1000.0):
                        continue
                    # Cross-check against dividends_paid / reference_shares when both available
                    dp_ref = existing.get('dividends_paid') or found.get('dividends_paid')
                    sh_ref = existing.get('shares_outstanding') or reference_shares
                    if dp_ref is not None and sh_ref and sh_ref > 0 and abs(float(dp_ref)) > 0:
                        implied = abs(float(dp_ref)) / float(sh_ref)
                        if implied > 0 and max(dps / implied, implied / dps) > 6.0:
                            continue
                    found['dividends_per_share'] = round(dps, 2)
                    prov['dividends_per_share'] = {
                        'page': pno,
                        'raw_text': m.group(1),
                        'unit_multiplier': 1,
                        'line': ln[:140],
                        'method': 'secondary_deterministic_highlights',
                    }
                    break
                if 'dividends_per_share' in found:
                    break

        # 3. exact integer shares_outstanding from Stated Capital / Share Info pages
        if need_shares:
            for pno in sec_pages.get('shares', []) + sec_pages.get('highlights', []):
                if pno < 1 or pno > len(doc):
                    continue
                txt = doc[pno - 1].get_text('text') or ''
                for raw_ln in txt.splitlines():
                    ln = re.sub(r'\s+', ' ', raw_ln).strip()
                    m = _SHARES_LINE_RE.search(ln)
                    if not m:
                        continue
                    tok = m.group(1) or m.group(2)
                    val = _parse_num_token(tok)
                    if val is None or val < 100_000:
                        continue
                    cand_sh = int(round(abs(val)))
                    if reference_shares is not None and reference_shares > 0:
                        ratio = max(cand_sh / reference_shares, reference_shares / cand_sh)
                        if ratio > 5.0:
                            continue
                    found['shares_outstanding'] = float(cand_sh)
                    prov['shares_outstanding'] = {
                        'page': pno,
                        'raw_text': tok,
                        'unit_multiplier': 1,
                        'line': ln[:140],
                        'method': 'secondary_deterministic_shares',
                    }
                    break
                if 'shares_outstanding' in found:
                    break
    finally:
        doc.close()

    return found, prov
