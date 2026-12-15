import calendar
import re
from typing import List, Optional, Tuple
from .models import ColumnSpec

MONTH_NAME_MAP = {
    'january': 1,
    'jan': 1,
    'february': 2,
    'feb': 2,
    'march': 3,
    'mar': 3,
    'april': 4,
    'apr': 4,
    'may': 5,
    'june': 6,
    'jun': 6,
    'july': 7,
    'jul': 7,
    'august': 8,
    'aug': 8,
    'september': 9,
    'sep': 9,
    'sept': 9,
    'october': 10,
    'oct': 10,
    'november': 11,
    'nov': 11,
    'december': 12,
    'dec': 12,
}

DAY_MONTH_YEAR_RE = re.compile(
    r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|september|sep|sept|october|oct|november|nov|december|dec)\s*,?\s*(20\d{2})\b',
    re.IGNORECASE,
)
MONTH_DAY_YEAR_RE = re.compile(
    r'\b(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|september|sep|sept|october|oct|november|nov|december|dec)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(20\d{2})\b',
    re.IGNORECASE,
)
NUMERIC_DMY_RE = re.compile(r'\b(\d{1,2})[./-](\d{1,2}|[a-z]{3,9})[./-](\d{2,4})\b', re.IGNORECASE)
CONTEXT_ENDED_DM_RE = re.compile(
    r'(?:for\s+the\s+(?:three|six|nine|twelve|3|6|9|12)\s+months\s+ended|for\s+the\s+(?:quarter|period|year)\s+ended|as\s+at)\s+'
    r'(?:(\d{1,2})(?:st|nd|rd|th)?\s+)?(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|september|sep|sept|october|oct|november|nov|december|dec)(?:\s+(\d{1,2})(?:st|nd|rd|th)?)?',
    re.IGNORECASE,
)
FYE_PHRASE_RE = re.compile(
    r'(?:year|twelve\s+months|12\s+months|fy)\s+ended\s+(?:\d{1,2}(?:st|nd|rd|th)?\s+)?'
    r'(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|september|sep|sept|october|oct|november|nov|december|dec)',
    re.IGNORECASE,
)
FYE_MD_PHRASE_RE = re.compile(
    r'(?:year|twelve\s+months|12\s+months)\s+ended\s+'
    r'(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|september|sep|sept|october|oct|november|nov|december|dec)\s+\d{1,2}',
    re.IGNORECASE,
)


def _format_iso(year: int, month: int, day: Optional[int] = None) -> Optional[str]:
    if not (1990 <= year <= 2099 and 1 <= month <= 12):
        return None
    max_day = calendar.monthrange(year, month)[1]
    d = day if (day is not None and 1 <= day <= max_day) else max_day
    return f'{year:04d}-{month:02d}-{d:02d}'


def parse_period_end_date(text: str, fallback_year: Optional[int] = None) -> Optional[str]:
    if not text:
        return None

    head_flat = re.sub(r'\s*\n\s*', ' ', text[:3500])
    tail_flat = re.sub(r'\s*\n\s*', ' ', text[-2500:]) if len(text) > 2500 else ''
    scan_blobs = [text, head_flat] + ([tail_flat] if tail_flat else [])

    context_matches = []
    for blob in scan_blobs:
        for kw_re in (
            r'(?:quarter|three\s+months|3\s+months|six\s+months|6\s+months|nine\s+months|9\s+months|twelve\s+months|12\s+months|year|period)\s+(?:ended|to)\s+([^\n]{3,60})',
            r'as\s+at\s+([^\n]{3,60})',
        ):
            for m in re.finditer(kw_re, blob, re.IGNORECASE):
                context_matches.append(m.group(1))

    candidates: List[str] = []
    for snippet in context_matches:
        for m_dmy in DAY_MONTH_YEAR_RE.finditer(snippet):
            iso = _format_iso(int(m_dmy.group(3)), MONTH_NAME_MAP[m_dmy.group(2).lower()], int(m_dmy.group(1)))
            if iso:
                candidates.append(iso)
        for m_mdy in MONTH_DAY_YEAR_RE.finditer(snippet):
            iso = _format_iso(int(m_mdy.group(3)), MONTH_NAME_MAP[m_mdy.group(1).lower()], int(m_mdy.group(2)))
            if iso:
                candidates.append(iso)
        for m_num in NUMERIC_DMY_RE.finditer(snippet):
            p1, p2, p3 = int(m_num.group(1)), m_num.group(2).lower(), int(m_num.group(3))
            yr = p3 if p3 >= 2000 else 2000 + p3
            if p2.isdigit():
                m_val, d_val = int(p2), p1
                if m_val > 12 and 1 <= d_val <= 12:
                    m_val, d_val = d_val, m_val
            else:
                m_val = MONTH_NAME_MAP.get(p2, 0)
                d_val = p1
            iso = _format_iso(yr, m_val, d_val)
            if iso:
                candidates.append(iso)

    for m_ctx in CONTEXT_ENDED_DM_RE.finditer(text):
        m_val = MONTH_NAME_MAP[m_ctx.group(2).lower()]
        d_raw = m_ctx.group(1) or m_ctx.group(3)
        d_val = int(d_raw) if d_raw else None
        yr_after = re.search(r'\b(20\d{2})\b', text[m_ctx.end(): m_ctx.end() + 140])
        yr = int(yr_after.group(1)) if yr_after else fallback_year
        if yr:
            iso = _format_iso(yr, m_val, d_val)
            if iso:
                candidates.append(iso)

    if candidates:
        return max(candidates)

    safe_top = '\n'.join(text.splitlines()[:25])
    for m_dmy in DAY_MONTH_YEAR_RE.finditer(safe_top):
        iso = _format_iso(int(m_dmy.group(3)), MONTH_NAME_MAP[m_dmy.group(2).lower()], int(m_dmy.group(1)))
        if iso:
            candidates.append(iso)
    for m_num in NUMERIC_DMY_RE.finditer(safe_top):
        p1, p2, p3 = int(m_num.group(1)), m_num.group(2).lower(), int(m_num.group(3))
        yr = p3 if p3 >= 2000 else 2000 + p3
        if p2.isdigit():
            m_val, d_val = int(p2), p1
            if m_val > 12 and 1 <= d_val <= 12:
                m_val, d_val = d_val, m_val
        else:
            m_val = MONTH_NAME_MAP.get(p2, 0)
            d_val = p1
        iso = _format_iso(yr, m_val, d_val)
        if iso:
            candidates.append(iso)
    if candidates:
        return max(candidates)

    return None


def detect_months_covered_in_header(text: str, is_annual_filing: bool = False) -> Optional[int]:
    if not text:
        return 12 if is_annual_filing else None
    lower = text.lower()
    if re.search(r'(?:for\s+the\s+)?(?:twelve|12)\s+months\s+(?:ended|to)|(?:for\s+the\s+)?year\s+ended|annual\s+report', lower):
        if re.search(r'(?:three|3)\s+months\s+(?:ended|to)|quarter\s+(?:ended|to)', lower) and not is_annual_filing:
            return 3
        return 12
    if re.search(r'(?:for\s+the\s+)?(?:three|3)\s+months\s+(?:ended|to)|(?:for\s+the\s+)?quarter\s+(?:ended|to)', lower):
        return 3
    if re.search(r'(?:for\s+the\s+)?(?:six|6)\s+months\s+(?:ended|to)|half\s+year', lower):
        return 6
    if re.search(r'(?:for\s+the\s+)?(?:nine|9)\s+months\s+(?:ended|to)', lower):
        return 9
    return 12 if is_annual_filing else None


def detect_fiscal_year_end_month(
    *,
    fp_columns: List[ColumnSpec],
    fp_text: str,
    notes_text: str = '',
    is_annual_filing: bool = False,
    period_end_month: Optional[int] = None,
    company_fye_month: Optional[int] = None,
) -> Optional[int]:
    if is_annual_filing and period_end_month is not None:
        return period_end_month

    for blob in (notes_text, fp_text):
        m_fye = FYE_PHRASE_RE.search(blob or '')
        if m_fye:
            m_val = MONTH_NAME_MAP[m_fye.group(1).lower()]
            if m_val != period_end_month:
                return m_val
        m_fye_md = FYE_MD_PHRASE_RE.search(blob or '')
        if m_fye_md:
            m_val = MONTH_NAME_MAP[m_fye_md.group(1).lower()]
            if m_val != period_end_month:
                return m_val

    m_fp_aud = re.search(
        r'(?:as\s+at\s+)?(?:31st?\s+(december|march)|31[./-](12|03)[./-]20\d{2}|(?:december|march)\s+31,?\s+20\d{2})[^\n]{0,30}\(audited\)',
        fp_text or '',
        re.IGNORECASE,
    )
    if m_fp_aud:
        if m_fp_aud.group(1):
            return MONTH_NAME_MAP[m_fp_aud.group(1).lower()]
        if m_fp_aud.group(2):
            return int(m_fp_aud.group(2))

    for col in fp_columns:
        if 'audited' in col.header_text.lower() and col.month is not None and col.month != period_end_month:
            return col.month

    if company_fye_month is not None:
        return company_fye_month

    for col in fp_columns:
        if col.period_role == 'comparative' and col.month is not None and col.month != period_end_month:
            return col.month

    for m_fp_ref in re.finditer(
        r'(?:as\s+at\s+)?(?:31st?\s+(december|march)|31[./-](12|03)[./-]20\d{2}|(?:december|march)\s+31)',
        fp_text or '',
        re.IGNORECASE,
    ):
        m_cand = MONTH_NAME_MAP[m_fp_ref.group(1).lower()] if m_fp_ref.group(1) else int(m_fp_ref.group(2))
        if m_cand != period_end_month:
            return m_cand

    return None


def derive_fiscal_period(
    period_end_date: Optional[str],
    months_covered: Optional[int],
    fye_month: Optional[int],
    is_annual_filing: bool = False,
) -> Tuple[Optional[int], Optional[str]]:
    if not period_end_date or fye_month is None:
        return None, None
    try:
        parts = period_end_date.split('-')
        end_year = int(parts[0])
        end_month = int(parts[1])
    except (IndexError, ValueError):
        return None, None

    fiscal_year = end_year if end_month <= fye_month else end_year + 1
    offset = (end_month - fye_month) % 12

    if offset == 3:
        return fiscal_year, 'Q1'
    if offset == 6:
        return fiscal_year, 'Q2'
    if offset == 9:
        return fiscal_year, 'Q3'
    if offset == 0:
        return fiscal_year, ('Annual' if is_annual_filing else 'Q4')
    return fiscal_year, None
