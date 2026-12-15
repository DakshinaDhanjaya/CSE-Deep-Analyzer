import re
from datetime import date
from typing import Dict, List, Optional, Tuple
import pymupdf
from .models import ColumnSpec
from .table_extract import _cluster_words_into_rows, _detect_first_data_row_y, _detect_note_col_band

MONTH_MAP = {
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

YEAR4_RE = re.compile(r'\b(20\d{2})\b')
DATE_SHORT_RE = re.compile(r'\b(\d{1,2})[./-](\d{1,2}|[a-z]{3,9})[./-](\d{2,4})\b', re.IGNORECASE)
PERCENT_HEADER_RE = re.compile(r'(?:^|\s)(%|variance|change|increase\s*/|increase/\(decrease\)|growth)(?:\s|$)', re.IGNORECASE)


def _extract_year_month(htext: str) -> Tuple[Optional[int], Optional[int]]:
    years4 = [int(m) for m in YEAR4_RE.findall(htext)]
    year: Optional[int] = years4[-1] if years4 else None
    month: Optional[int] = None

    for d_m in DATE_SHORT_RE.finditer(htext):
        m_part = d_m.group(2).lower()
        y_part = d_m.group(3)
        if m_part.isdigit():
            mv = int(m_part)
            if 1 <= mv <= 12:
                month = mv
        elif m_part in MONTH_MAP:
            month = MONTH_MAP[m_part]
        if year is None:
            yv = int(y_part)
            year = yv if yv >= 2000 else 2000 + yv

    if month is None:
        for tok in re.findall(r'[a-zA-Z]+', htext.lower()):
            if tok in MONTH_MAP:
                month = MONTH_MAP[tok]

    return year, month


_DATE_RANGE_RE = re.compile(
    r'(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})\s*(?:-|to|–|—)\s*'
    r'(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})',
    re.IGNORECASE,
)


def _parse_short_date(token: str) -> Optional[date]:
    parts = [int(p) for p in re.split(r'[./-]', token.strip())]
    if len(parts) != 3:
        return None
    if parts[0] > 1900:
        y, m, d = parts
    else:
        d, m, y = parts
        if y < 100:
            y += 2000
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _detect_column_months_covered(htext: str, page_text_lower: str) -> Optional[int]:
    lower = htext.lower()
    duration_groups = (
        (12, ('twelve months', '12 months', '12m', '12 mths', '12 mth', 'year ended', 'year 31', 'for the year')),
        (9, ('nine months', '9 months', '09 months', '9m', '09m', '9 mths', '09 mths', '9 mth', '09 mth')),
        (6, ('six months', '6 months', '06 months', '6m', '06m', '6 mths', '06 mths', '6 mth', '06 mth', 'half year', 'half-year')),
        (3, ('three months', '3 months', '03 months', '3m', '03m', '3 mths', '03 mths', '3 mth', '03 mth', 'quarter ended', 'for the quarter', 'quarter')),
    )
    best_pos = -1
    best_months: Optional[int] = None
    for months_val, keywords in duration_groups:
        for kw in keywords:
            pos = lower.rfind(kw)
            if pos > best_pos:
                best_pos = pos
                best_months = months_val
    if best_months is not None:
        return best_months
    m_range = _DATE_RANGE_RE.search(lower)
    if m_range:
        d1 = _parse_short_date(m_range.group(1))
        d2 = _parse_short_date(m_range.group(2))
        if d1 and d2 and d2 > d1:
            approx_months = (d2.year - d1.year) * 12 + (d2.month - d1.month) + (1 if d2.day >= 25 and d1.day <= 5 else 0)
            for target_m in (3, 6, 9, 12):
                if abs(approx_months - target_m) <= 1:
                    return target_m
    if 'cumulative' in lower:
        if 'nine months' in page_text_lower or '30th september' in page_text_lower or '30 september' in page_text_lower:
            return 9
        if 'six months' in page_text_lower or '30th june' in page_text_lower or '30 june' in page_text_lower:
            return 6
        return 12
    return None


def resolve_columns(
    pdf_path: str,
    page_index: int,
    columns: List[ColumnSpec],
    statement_type: str = '',
    is_annual_filing: bool = False,
) -> List[ColumnSpec]:
    if not columns:
        return []

    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_index - 1]
        page_text_lower = (page.get_text('text') or '').lower()
        words = page.get_text('words') or []
        raw_rows = _cluster_words_into_rows(words)
        note_band = _detect_note_col_band(raw_rows, 240.0)
        first_data_y = _detect_first_data_row_y(raw_rows, note_band)

        header_words = [
            (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip())
            for w in words
            if float(w[1]) < first_data_y - 1.0
        ]
        all_words = [
            (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip())
            for w in words
        ]
    finally:
        doc.close()

    min_col_x = min(c.x0 for c in columns) - 35.0
    entity_pool = header_words if any(
        w[4].lower() in ('group', 'company', 'bank', 'consolidated') and w[0] >= min_col_x
        for w in header_words
    ) else [w for w in all_words if w[0] >= min_col_x]

    group_xs = [
        (w[0] + w[2]) / 2.0
        for w in entity_pool
        if w[4].lower() in ('group', 'consolidated') and w[0] >= min_col_x
    ]
    company_xs = [
        (w[0] + w[2]) / 2.0
        for w in entity_pool
        if w[4].lower() in ('company', 'bank') and w[0] >= min_col_x
    ]

    page_is_consolidated = 'consolidated statement' in page_text_lower or 'consolidated income' in page_text_lower
    page_is_company = 'company statement' in page_text_lower or 'company income' in page_text_lower

    group_x = sum(group_xs) / len(group_xs) if group_xs else None
    company_x = sum(company_xs) / len(company_xs) if company_xs else None

    page_default_months: Optional[int] = None
    if re.search(r'(?:for\s+the\s+)?(?:three|3)\s+months\s+(?:ended|to)|(?:for\s+the\s+)?quarter\s+ended', page_text_lower) and not re.search(r'(?:six|nine|twelve|6|9|12)\s+months\s+(?:ended|to)|year\s+ended', page_text_lower):
        page_default_months = 3
    elif re.search(r'(?:for\s+the\s+)?(?:six|6)\s+months\s+(?:ended|to)', page_text_lower) and not re.search(r'(?:three|3)\s+months\s+(?:ended|to)|quarter\s+ended', page_text_lower):
        page_default_months = 6
    elif re.search(r'(?:for\s+the\s+)?(?:nine|9)\s+months\s+(?:ended|to)', page_text_lower) and not re.search(r'(?:three|3)\s+months\s+(?:ended|to)|quarter\s+ended', page_text_lower):
        page_default_months = 9
    elif re.search(r'(?:for\s+the\s+)?(?:twelve|12)\s+months\s+(?:ended|to)|(?:for\s+the\s+)?year\s+ended', page_text_lower) and not re.search(r'(?:three|3)\s+months\s+(?:ended|to)|quarter\s+ended', page_text_lower):
        page_default_months = 12

    resolved: List[ColumnSpec] = []
    for col in columns:
        col_words = [
            w for w in header_words
            if w[0] <= col.x1 + 5.0 and w[2] >= col.x0 - 5.0 and w[1] >= 15.0
        ]
        col_words.sort(key=lambda w: (w[1], w[0]))
        htext = ' '.join(w[4] for w in col_words)

        wide_words = [
            w for w in header_words
            if w[0] <= col.x1 + 35.0 and w[2] >= col.x0 - 35.0 and 20.0 <= w[1] < first_data_y - 12.0
        ]
        wide_words.sort(key=lambda w: (w[1], w[0]))
        wide_htext = ' '.join(w[4] for w in wide_words)

        col_own_tokens = [w[4].strip() for w in col_words]
        is_variance_col = (
            '%' in htext
            or any(t.lower() in ('variance', 'change', 'change%', 'variance%') for t in col_own_tokens)
        )

        entity_level: str = 'Unknown'
        if is_variance_col:
            entity_level = 'Unknown'
        elif group_xs and company_xs:
            min_g = min(abs(col.x_center - gx) for gx in group_xs)
            min_c = min(abs(col.x_center - cx) for cx in company_xs)
            entity_level = 'Group' if min_g <= min_c else 'Company'
        elif group_xs:
            entity_level = 'Group'
        elif company_xs:
            entity_level = 'Company'
        elif page_is_consolidated and not page_is_company:
            entity_level = 'Group'
        elif page_is_company and not page_is_consolidated:
            entity_level = 'Company'

        year, month = _extract_year_month(htext)
        if year is None and wide_htext:
            year, month_w = _extract_year_month(wide_htext)
            if month is None:
                month = month_w

        col_months = None
        if col_words:
            y_bands: List[Tuple[float, List[str]]] = []
            for w in sorted(col_words, key=lambda x: (x[1], x[0])):
                if y_bands and abs(w[1] - y_bands[-1][0]) <= 4.0:
                    y_bands[-1][1].append(w[4])
                else:
                    y_bands.append((w[1], [w[4]]))
            for take in (1, 2, 3):
                if len(y_bands) >= take:
                    local_htext = ' '.join(tok for _, toks in y_bands[-take:] for tok in toks)
                    col_months = _detect_column_months_covered(local_htext, page_text_lower)
                    if col_months is not None:
                        break
        if col_months is None:
            col_months = _detect_column_months_covered(htext, page_text_lower)
        if col_months is None:
            col_months = _detect_column_months_covered(wide_htext, page_text_lower)
        if col_months is None and statement_type == 'comprehensive_income':
            col_months = page_default_months

        resolved.append(
            col.model_copy(
                update={
                    'entity_level': entity_level,
                    'year': year,
                    'month': month,
                    'months_covered': col_months,
                    'header_text': htext,
                }
            )
        )

    non_var_idxs = [
        idx
        for idx, c in enumerate(resolved)
        if not (c.entity_level == 'Unknown' and bool(PERCENT_HEADER_RE.search(c.header_text)))
    ]
    if (
        len(group_xs) == 1
        and len(company_xs) == 1
        and len(non_var_idxs) >= 4
        and len(non_var_idxs) % 2 == 0
    ):
        half = len(non_var_idxs) // 2
        left_cols = [resolved[i] for i in non_var_idxs[:half]]
        right_cols = [resolved[i] for i in non_var_idxs[half:]]
        left_sig = [(c.year, c.month, c.months_covered) for c in left_cols]
        right_sig = [(c.year, c.month, c.months_covered) for c in right_cols]
        if left_sig == right_sig:
            left_ent = 'Group' if group_xs[0] < company_xs[0] else 'Company'
            right_ent = 'Company' if left_ent == 'Group' else 'Group'
            for i in non_var_idxs[:half]:
                resolved[i] = resolved[i].model_copy(update={'entity_level': left_ent})
            for i in non_var_idxs[half:]:
                resolved[i] = resolved[i].model_copy(update={'entity_level': right_ent})

    pos = 0
    while pos + 1 < len(non_var_idxs):
        ia, ib = non_var_idxs[pos], non_var_idxs[pos + 1]
        ca, cb = resolved[ia], resolved[ib]
        if (
            ca.entity_level == cb.entity_level
            and ca.year is not None
            and cb.year is not None
            and ca.year == cb.year + 1
            and (ca.months_covered is not None) != (cb.months_covered is not None)
        ):
            shared_m = ca.months_covered if ca.months_covered is not None else cb.months_covered
            resolved[ia] = ca.model_copy(update={'months_covered': shared_m})
            resolved[ib] = cb.model_copy(update={'months_covered': shared_m})
            pos += 2
        else:
            pos += 1

    by_entity: Dict[str, List[ColumnSpec]] = {}
    for c in resolved:
        if c.entity_level == 'Unknown' and bool(PERCENT_HEADER_RE.search(c.header_text)):
            continue
        by_entity.setdefault(c.entity_level, []).append(c)

    role_map: Dict[int, str] = {}
    for entity, cols in by_entity.items():
        if entity == 'Unknown' and any(k in by_entity for k in ('Group', 'Company')):
            continue
        three_m_cols = [c for c in cols if c.months_covered == 3]
        cum_cols = [c for c in cols if c.months_covered in (6, 9, 12)]

        if statement_type in ('comprehensive_income', 'cash_flows') and not is_annual_filing and three_m_cols:
            primary_cols = three_m_cols
            secondary_cols = cum_cols
        elif statement_type in ('comprehensive_income', 'cash_flows') and is_annual_filing and cum_cols:
            primary_cols = cum_cols
            secondary_cols = []
        else:
            primary_cols = cols
            secondary_cols = []

        if len(primary_cols) == 1:
            role_map[primary_cols[0].col_index] = 'current'
        else:
            sorted_p = sorted(
                primary_cols,
                key=lambda c: (c.year or 0, c.month or 0, -c.col_index),
                reverse=True,
            )
            role_map[sorted_p[0].col_index] = 'current'
            role_map[sorted_p[1].col_index] = 'comparative'

        if secondary_cols:
            if len(secondary_cols) == 1:
                role_map[secondary_cols[0].col_index] = 'cumulative_current'
            else:
                sorted_s = sorted(
                    secondary_cols,
                    key=lambda c: (c.year or 0, c.month or 0, -c.col_index),
                    reverse=True,
                )
                role_map[sorted_s[0].col_index] = 'cumulative_current'
                role_map[sorted_s[1].col_index] = 'cumulative_comparative'

    return [c.model_copy(update={'period_role': role_map.get(c.col_index, 'unknown')}) for c in resolved]
