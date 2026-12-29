import re
import unicodedata
from typing import Dict, List, Optional, Tuple
import pymupdf
from .models import LocatedStatements

SIDEBAR_NOISE_RE = re.compile(
    r'^(overview|leadership|strategic\s+report|management\s+discussion|and\s+analysis|'
    r'governance\s+and|risk\s+management|financial\s+statements|supplementary\s+information)$',
    re.IGNORECASE,
)

REJECT_TOP_RE = re.compile(
    r'(notes\s+to\s+the(?:\s+\w+){0,4}\s+financial\s+statements|all\s+amounts\s+in\s+the\s+notes|'
    r'material\s+accounting\s+polic|significant\s+accounting\s+polic|'
    r'us\s+dollar\s+financial\s+statements|\(\s*us\s+dollars?\s*\)|in\s+us\$|in\s+usd|us\$|'
    r'for\s+information\s+purposes?\s+only|vertical\s+analysis|decade\s+at\s+a\s+glance|'
    r'five\s+year\s+summary|5\s+year\s+summary|investor\s+information|'
    r'statement\s+of\s+changes\s+in\s+equity|changes\s+in\s+equity|'
    r'segmental\s+information|segment\s+information|independent\s+auditor|report\s+on\s+review\s+of|'
    r'statement\s+of\s+directors)',
    re.IGNORECASE,
)

FP_HEADING_RE = re.compile(
    r'(?:consolidated\s+|company\s+)?(?:statements?\s+of\s+financial\s+position|balance\s+sheet)',
    re.IGNORECASE,
)
INC_HEADING_RE = re.compile(
    r'(?:consolidated\s+|company\s+)?(?:statements?\s+of\s+(?:comprehensive\s+income|profit\s+or\s+loss(?:\s+and\s+other\s+comprehensive\s+income)?|income)|income\s+statement)',
    re.IGNORECASE,
)
CF_HEADING_RE = re.compile(
    r'(?:consolidated\s+|company\s+)?(?:statements?\s+of\s+cash\s*flows?|cash\s*flow\s+statement)',
    re.IGNORECASE,
)

PAGE_WORD_RE = re.compile(r'\bpage\s+(\d{1,4})(?:\s+of\s+\d+)?\b', re.IGNORECASE)
PURE_INT_RE = re.compile(r'^\d{1,4}$')


def _norm_text(s: str) -> str:
    return unicodedata.normalize('NFKC', s or '')


def _clean_lines(text: str) -> List[str]:
    out: List[str] = []
    for raw in _norm_text(text).splitlines():
        s = raw.strip()
        if not s or SIDEBAR_NOISE_RE.match(s):
            continue
        out.append(s)
    return out


def extract_printed_page_label(page: pymupdf.Page) -> Optional[str]:
    try:
        pdf_label = (page.get_label() or '').strip()
    except (IndexError, ValueError, RuntimeError):
        pdf_label = ''
    if pdf_label:
        return pdf_label

    words = page.get_text('words') or []
    height = float(page.rect.height or 842.0)
    header_words = [w for w in words if float(w[1]) < 90.0]
    header_words.sort(key=lambda w: (float(w[1]), float(w[0])))
    header_text = ' '.join(_norm_text(str(w[4])) for w in header_words)
    m = PAGE_WORD_RE.search(header_text)
    if m:
        return m.group(1)

    for w in header_words:
        tok = _norm_text(str(w[4])).strip()
        if PURE_INT_RE.match(tok):
            return tok

    footer_words = [w for w in words if float(w[3]) > height - 60.0]
    footer_words.sort(key=lambda w: (float(w[1]), float(w[0])))
    footer_text = ' '.join(_norm_text(str(w[4])) for w in footer_words)
    m_foot = PAGE_WORD_RE.search(footer_text)
    if m_foot:
        return m_foot.group(1)
    for w in footer_words:
        tok = _norm_text(str(w[4])).strip()
        if PURE_INT_RE.match(tok):
            return tok
    return None


def _detect_income_period_mode(text: str) -> str:
    lower = _norm_text(text).lower()
    if re.search(r'(three\s+months|3\s+months|quarter)\s+(?:ended|to)', lower):
        return 'quarter'
    if re.search(r'(six|6|nine|9)\s+months\s+(?:ended|to)', lower):
        return 'ytd'
    if re.search(r'year\s+ended', lower):
        return 'annual'
    return 'unknown'


def _score_page(text: str, is_annual_filing: bool = False) -> Tuple[bool, float, float, float, float]:
    lines = _clean_lines(text)
    if not lines:
        return True, 0.0, 0.0, 0.0, 0.0

    top_lines = lines[:18]
    top_blob = '\n'.join(top_lines)
    full_text = '\n'.join(lines)
    full_lower = full_text.lower()

    if REJECT_TOP_RE.search(top_blob):
        return True, 0.0, 0.0, 0.0, 0.0
    if is_annual_filing and ('1st quarter' in top_blob.lower() or '2nd quarter' in top_blob.lower()):
        return True, 0.0, 0.0, 0.0, 0.0
    if ('to the financial statements' in full_lower[:600] or 'accounting policy' in top_blob.lower()) and not (
        FP_HEADING_RE.search(full_text) or INC_HEADING_RE.search(full_text) or CF_HEADING_RE.search(full_text)
    ):
        return True, 0.0, 0.0, 0.0, 0.0
    if re.search(r'^\s*note\s+\d+\b|\bdiscontinued operations\b', top_blob, re.IGNORECASE) and not (
        FP_HEADING_RE.search(full_text)
        or 'profit for the' in full_lower
        or 'earnings per share' in full_lower
    ):
        return True, 0.0, 0.0, 0.0, 0.0

    has_fp_head = bool(FP_HEADING_RE.search(full_text))
    has_inc_head = bool(INC_HEADING_RE.search(full_text))
    has_cf_head = bool(CF_HEADING_RE.search(full_text))

    amount_lines = sum(1 for ln in lines if re.search(r'\d{1,3}(?:,\d{3})+', ln))
    min_lines = 4 if (has_fp_head or has_inc_head or has_cf_head) else 6
    if amount_lines < min_lines:
        return False, 0.0, 0.0, 0.0, 0.0
    has_company_only = bool(re.search(r'\bcompany\s+(?:income\s+statement|statement\s+of)\b', full_lower))
    has_consolidated_head = bool(re.search(r'\bconsolidated\s+(?:income\s+statement|statement\s+of)\b', full_lower))

    fp_score = 70.0 if has_fp_head else 0.0
    for kw in (
        'non-current assets',
        'current assets',
        'total assets',
        'total equity',
        'non-current liabilities',
        'current liabilities',
        'total liabilities',
        'total equity and liabilities',
        'total liabilities and equity',
        'total liabilities & equity',
        'stated capital',
    ):
        if kw in full_lower:
            fp_score += 10.0

    inc_score = 70.0 if has_inc_head else 0.0
    if any(k in full_lower for k in ('revenue', 'net interest income', 'gross income', 'cost of sales', 'direct costs')):
        inc_score += 25.0
    for kw in (
        'revenue',
        'gross profit',
        'operating profit',
        'profit before',
        'profit for the',
        'income tax',
        'earnings per share',
        'interest income',
        'net interest income',
        'gross income',
        'gross written premium',
    ):
        if kw in full_lower:
            inc_score += 9.0
    if 'other comprehensive income' in full_lower[:500] and not any(
        k in full_lower for k in ('revenue', 'net interest income', 'gross income', 'cost of sales', 'direct costs')
    ):
        inc_score -= 30.0

    cf_score = 70.0 if has_cf_head else 0.0
    for kw in (
        'operating activities',
        'investing activities',
        'financing activities',
        'cash generated from operations',
        'net cash',
        'at beginning of the',
        'at end of the',
        'interest receipts',
    ):
        if kw in full_lower:
            cf_score += 10.0

    if has_consolidated_head:
        fp_score += 15.0 if has_fp_head else 0.0
        inc_score += 15.0 if has_inc_head else 0.0
        cf_score += 15.0 if has_cf_head else 0.0
    elif re.search(r'\bgroup\b', full_lower) and not has_company_only:
        if fp_score >= 50.0:
            fp_score += 15.0
        if inc_score >= 50.0:
            inc_score += 15.0
        if cf_score >= 50.0:
            cf_score += 15.0
    elif has_company_only:
        fp_score -= 10.0
        inc_score -= 10.0
        cf_score -= 10.0

    if has_fp_head and not has_inc_head:
        inc_score = min(inc_score, 35.0)
    if has_inc_head and not has_fp_head:
        fp_score = min(fp_score, 35.0)
    if has_cf_head and not has_fp_head:
        fp_score = min(fp_score, 35.0)
    if has_cf_head and not has_inc_head:
        inc_score = min(inc_score, 35.0)

    eps_score = 50.0 + inc_score * 0.5 if 'earnings per share' in full_lower else 0.0
    return False, fp_score, inc_score, cf_score, eps_score


def _has_fp_signature(text_lower: str) -> bool:
    return any(
        k in text_lower
        for k in ('total assets', 'total equity', 'total liabilities', 'non-current assets', 'current assets', 'liabilities')
    )


def _has_inc_signature(text_lower: str) -> bool:
    return any(
        k in text_lower
        for k in (
            'revenue',
            'turnover',
            'cost of sales',
            'gross profit',
            'operating profit',
            'interest income',
            'net interest income',
            'gross income',
            'profit before',
            'profit for the',
            'loss for the',
            'profit/(loss)',
        )
    )


def _has_cf_signature(text_lower: str) -> bool:
    return any(
        k in text_lower
        for k in ('operating activities', 'investing activities', 'financing activities', 'cash generated from operations')
    )


def _pick_colocated_cluster(
    fp_candidates: List[Tuple[int, float]],
    inc_candidates: List[Tuple[int, float]],
    cf_candidates: List[Tuple[int, float]],
    auditor_page: Optional[int],
) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    if not (fp_candidates and inc_candidates and cf_candidates):
        return (
            fp_candidates[0][0] if fp_candidates else None,
            inc_candidates[0][0] if inc_candidates else None,
            cf_candidates[0][0] if cf_candidates else None,
        )

    best_score = -1.0
    best_triplet: Tuple[Optional[int], Optional[int], Optional[int]] = (
        fp_candidates[0][0],
        inc_candidates[0][0],
        cf_candidates[0][0],
    )
    for fp_p, fp_s in fp_candidates[:10]:
        for inc_p, inc_s in inc_candidates[:10]:
            for cf_p, cf_s in cf_candidates[:10]:
                span = max(fp_p, inc_p, cf_p) - min(fp_p, inc_p, cf_p)
                if span > 24:
                    continue
                cluster_score = fp_s + inc_s + cf_s - span * 0.5
                if auditor_page is not None and auditor_page <= min(fp_p, inc_p, cf_p) <= auditor_page + 25:
                    cluster_score += 80.0
                if cluster_score > best_score:
                    best_score = cluster_score
                    best_triplet = (fp_p, inc_p, cf_p)
    return best_triplet


def locate_statements(
    pdf_path: str,
    period_hint: Optional[str] = None,
) -> LocatedStatements:
    is_annual = (period_hint or '').strip().lower() == 'annual'
    doc = pymupdf.open(pdf_path)
    try:
        printed_labels: Dict[int, str] = {}
        income_period_modes: Dict[int, str] = {}
        page_texts: Dict[int, str] = {}
        scores: Dict[int, Tuple[bool, float, float, float, float]] = {}
        auditor_page: Optional[int] = None

        for idx, page in enumerate(doc, start=1):
            txt = _norm_text(page.get_text('text') or '')
            page_texts[idx] = txt
            lbl = extract_printed_page_label(page)
            if lbl:
                printed_labels[idx] = lbl
            if auditor_page is None and re.search(r"independent\s+auditor['’]?s?\s+report", txt[:800], re.IGNORECASE):
                auditor_page = idx
            rejected, fp_s, inc_s, cf_s, eps_s = _score_page(txt, is_annual_filing=is_annual)
            scores[idx] = (rejected, fp_s, inc_s, cf_s, eps_s)
            if not rejected and inc_s >= 40.0:
                income_period_modes[idx] = _detect_income_period_mode(txt)

        fp_candidates = sorted(
            [
                (idx, sc[1])
                for idx, sc in scores.items()
                if not sc[0] and sc[1] >= 75.0 and _has_fp_signature(page_texts[idx].lower())
            ],
            key=lambda x: (-x[1], x[0]),
        )
        if not fp_candidates:
            fp_candidates = sorted(
                [
                    (idx, sc[1])
                    for idx, sc in scores.items()
                    if not sc[0] and sc[1] >= 40.0 and _has_fp_signature(page_texts[idx].lower())
                ],
                key=lambda x: (-x[1], x[0]),
            )
        inc_candidates = sorted(
            [
                (idx, sc[2])
                for idx, sc in scores.items()
                if not sc[0] and sc[2] >= 75.0 and _has_inc_signature(page_texts[idx].lower())
            ],
            key=lambda x: (-x[1], x[0]),
        )
        if not inc_candidates:
            inc_candidates = sorted(
                [
                    (idx, sc[2])
                    for idx, sc in scores.items()
                    if not sc[0] and sc[2] >= 40.0 and _has_inc_signature(page_texts[idx].lower())
                ],
                key=lambda x: (-x[1], x[0]),
            )
        cf_candidates = sorted(
            [
                (idx, sc[3])
                for idx, sc in scores.items()
                if not sc[0] and sc[3] >= 75.0 and _has_cf_signature(page_texts[idx].lower())
            ],
            key=lambda x: (-x[1], x[0]),
        )
        if not cf_candidates:
            cf_candidates = sorted(
                [
                    (idx, sc[3])
                    for idx, sc in scores.items()
                    if not sc[0] and sc[3] >= 40.0 and _has_cf_signature(page_texts[idx].lower())
                ],
                key=lambda x: (-x[1], x[0]),
            )

        if len(doc) > 30:
            best_fp, best_inc, best_cf = _pick_colocated_cluster(
                fp_candidates, inc_candidates, cf_candidates, auditor_page
            )
        else:
            best_fp = fp_candidates[0][0] if fp_candidates else None
            best_inc = inc_candidates[0][0] if inc_candidates else None
            best_cf = cf_candidates[0][0] if cf_candidates else None

        fp_pages: List[int] = []
        if best_fp is not None:
            if best_fp - 1 in scores and not scores[best_fp - 1][0]:
                prev_txt = page_texts[best_fp - 1].lower()
                if (
                    (FP_HEADING_RE.search(prev_txt) or ('total assets' in prev_txt and not INC_HEADING_RE.search(prev_txt) and not CF_HEADING_RE.search(prev_txt)))
                    and ('assets' in prev_txt)
                ):
                    fp_pages.append(best_fp - 1)
            fp_pages.append(best_fp)
            if best_fp + 1 in scores and not scores[best_fp + 1][0]:
                nxt_txt = page_texts[best_fp + 1].lower()
                nxt_top = '\n'.join(_clean_lines(page_texts[best_fp + 1])[:18])
                is_fp_cont = (
                    not REJECT_TOP_RE.search(nxt_top)
                    and not INC_HEADING_RE.search(nxt_txt)
                    and not CF_HEADING_RE.search(nxt_txt)
                    and any(
                        k in nxt_txt
                        for k in (
                            'non-current liabilities',
                            'current liabilities',
                            'total liabilities',
                            'total equity and liabilities',
                            'total liabilities and equity',
                            'total equity',
                        )
                    )
                )
                if is_fp_cont:
                    fp_pages.append(best_fp + 1)

        inc_pages: List[int] = []
        cum_inc_pages: List[int] = []
        if inc_candidates:
            if len(doc) > 30 and best_inc is not None:
                chosen_inc = best_inc
            else:
                q_pages = [idx for idx, _ in inc_candidates if income_period_modes.get(idx) == 'quarter']
                ytd_pages = [idx for idx, _ in inc_candidates if income_period_modes.get(idx) in ('ytd', 'annual')]
                if not is_annual and q_pages:
                    chosen_inc = q_pages[0]
                    if ytd_pages:
                        cum_inc_pages = [ytd_pages[0]]
                else:
                    chosen_inc = inc_candidates[0][0]
            inc_pages.append(chosen_inc)
            if chosen_inc + 1 in scores and not scores[chosen_inc + 1][0]:
                nxt_txt = page_texts[chosen_inc + 1].lower()
                nxt_top = '\n'.join(_clean_lines(page_texts[chosen_inc + 1])[:18])
                if (
                    not REJECT_TOP_RE.search(nxt_top)
                    and not FP_HEADING_RE.search(nxt_txt)
                    and not CF_HEADING_RE.search(nxt_txt)
                    and any(k in nxt_txt for k in ('other comprehensive income', 'profit for the', 'earnings per share'))
                ):
                    has_company_nxt = (
                        bool(re.search(r'\bcompany\b', nxt_txt[:700]))
                        and 'consolidated' not in nxt_txt[:700]
                        and 'group' not in nxt_txt[:700]
                    )
                    if not has_company_nxt and 'revenue' not in nxt_txt[:600] and 'gross income' not in nxt_txt[:600]:
                        inc_pages.append(chosen_inc + 1)
                    elif INC_HEADING_RE.search(nxt_txt) and income_period_modes.get(chosen_inc + 1) == income_period_modes.get(chosen_inc) and not has_company_nxt:
                        inc_pages.append(chosen_inc + 1)

        cf_pages: List[int] = []
        if best_cf is not None:
            cf_pages.append(best_cf)
            if best_cf + 1 in scores and not scores[best_cf + 1][0]:
                nxt_txt = page_texts[best_cf + 1].lower()
                nxt_top = '\n'.join(_clean_lines(page_texts[best_cf + 1])[:18])
                if (
                    not REJECT_TOP_RE.search(nxt_top)
                    and not FP_HEADING_RE.search(nxt_txt)
                    and not INC_HEADING_RE.search(nxt_txt)
                    and any(
                        k in nxt_txt
                        for k in (
                            'financing activities',
                            'at end of the',
                            'cash in hand',
                            'bank overdraft',
                            'cash and cash equivalents at the end',
                        )
                    )
                ):
                    cf_pages.append(best_cf + 1)

        eps_pages = [idx for idx in inc_pages if 'earnings per share' in page_texts.get(idx, '').lower()]
        if not eps_pages:
            eps_candidates = sorted(
                [(idx, sc[4]) for idx, sc in scores.items() if not sc[0] and sc[4] >= 40.0],
                key=lambda x: (-x[1], x[0]),
            )
            if eps_candidates:
                eps_pages = [eps_candidates[0][0]]

        company_name_hint: Optional[str] = None
        for idx in (fp_pages or inc_pages or [1]):
            for ln in _clean_lines(page_texts.get(idx, ''))[:8]:
                if 'plc' in ln.lower() and not REJECT_TOP_RE.search(ln):
                    company_name_hint = ln
                    break
            if company_name_hint:
                break

        return LocatedStatements(
            financial_position=fp_pages,
            comprehensive_income=inc_pages,
            cumulative_income=cum_inc_pages,
            cash_flows=cf_pages,
            eps_pages=eps_pages,
            printed_labels=printed_labels,
            income_period_modes=income_period_modes,
            company_name_hint=company_name_hint,
        )
    finally:
        doc.close()


_SOCE_RE = re.compile(
    r'(statement\s+of\s+changes\s+in\s+equity|changes\s+in\s+equity)',
    re.IGNORECASE,
)
_DIV_HIGHLIGHT_RE = re.compile(
    r'(dividends?\s+paid\s+and\s+proposed|dividend\s+per\s+share|dividends?\s+per\s+share|ordinary\s+dividend|interim\s+dividend|final\s+dividend)',
    re.IGNORECASE,
)
_STATED_CAPITAL_RE = re.compile(
    r'(stated\s+capital|number\s+of\s+ordinary\s+shares|shares\s+on\s+issue|shares\s+in\s+issue|weighted\s+average\s+number\s+of\s+(?:ordinary\s+)?shares)',
    re.IGNORECASE,
)
_HIGHLIGHTS_RE = re.compile(
    r'(financial\s+highlights|investor\s+information|key\s+financial\s+indicators|five\s+year\s+summary)',
    re.IGNORECASE,
)


def locate_secondary_pages(pdf_path: str, max_pages_per_kind: int = 4) -> Dict[str, List[int]]:
    """Locate SOCE, Financial Highlights, Dividend Notes, and Stated Capital pages WITHOUT polluting primary statement selection.

    Returns 1-indexed page numbers keyed by: 'soce', 'dividends', 'shares', 'highlights'.
    """
    out: Dict[str, List[int]] = {
        'soce': [],
        'dividends': [],
        'shares': [],
        'highlights': [],
    }
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return out
    try:
        for idx, page in enumerate(doc, start=1):
            txt = _norm_text(page.get_text('text') or '')
            if not txt:
                continue
            head = '\n'.join(txt.splitlines()[:20])
            if _SOCE_RE.search(head) and len(out['soce']) < max_pages_per_kind:
                out['soce'].append(idx)
            if _HIGHLIGHTS_RE.search(head) and len(out['highlights']) < max_pages_per_kind:
                out['highlights'].append(idx)
            low = txt.lower()
            if (
                _DIV_HIGHLIGHT_RE.search(txt)
                and ('dividend' in low)
                and re.search(r'\d', txt)
                and len(out['dividends']) < max_pages_per_kind
            ):
                # Prefer pages with concise dividend tables/highlights rather than dense prose
                if any(k in low for k in ('dividend per share', 'dividends paid', 'note 23', 'final dividend', 'interim dividend')):
                    out['dividends'].append(idx)
            if (
                _STATED_CAPITAL_RE.search(txt)
                and re.search(r'\d{1,3}(?:,\d{3}){2,}', txt)
                and len(out['shares']) < max_pages_per_kind
            ):
                out['shares'].append(idx)
        return out
    finally:
        doc.close()
