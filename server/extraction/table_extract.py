import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
import pymupdf
from .locate import extract_printed_page_label
from .models import ColumnSpec, ParsedStatementTable, TableCell, TableRow

DASH_RE = re.compile(r'^(?:-|–|—|--|nil|n/a)$', re.IGNORECASE)
PAREN_NUM_RE = re.compile(r'^\(\s*([\d,]+(?:\.\d+)?)\s*\)[*#†]?$')
PLAIN_NUM_RE = re.compile(r'^(-?[\d,]+(?:\.\d+)?)[*#†]?$')
FOOTER_STOP_RE = re.compile(
    r'^(the\s+notes\s+on\s+pages|i\s+certify\s+that|the\s+board\s+of\s+directors|'
    r'these\s+financial\s+statements)',
    re.IGNORECASE,
)
SIDEBAR_NOISE_TOKENS = {
    'overview',
    'leadership',
    'strategic',
    'management',
    'discussion',
    'governance',
    'supplementary',
    'information',
}


def parse_numeric_token(raw: str) -> Tuple[Optional[float], bool, bool]:
    s = raw.strip()
    if not s:
        return None, False, False
    if DASH_RE.match(s):
        return None, True, True
    if s.rstrip('*#†').endswith(','):
        return None, False, False
    m_neg = PAREN_NUM_RE.match(s)
    if m_neg:
        try:
            val = -float(m_neg.group(1).replace(',', ''))
            return val, False, True
        except ValueError:
            return None, False, False
    m_pos = PLAIN_NUM_RE.match(s)
    if m_pos:
        try:
            val = float(m_pos.group(1).replace(',', ''))
            return val, False, True
        except ValueError:
            return None, False, False
    return None, False, False


def _cluster_words_into_rows(words: List[Tuple[Any, ...]]) -> List[List[Tuple[Any, ...]]]:
    if not words:
        return []
    heights = [float(w[3]) - float(w[1]) for w in words if float(w[3]) > float(w[1])]
    med_h = sorted(heights)[len(heights) // 2] if heights else 9.0
    tol = max(2.8, min(5.0, med_h * 0.48))

    ordered = sorted(words, key=lambda w: ((float(w[1]) + float(w[3])) / 2.0, float(w[0])))
    rows: List[List[Tuple[Any, ...]]] = []
    cur_y = ((float(ordered[0][1]) + float(ordered[0][3])) / 2.0)
    cur_row: List[Tuple[Any, ...]] = []

    for w in ordered:
        ymid = (float(w[1]) + float(w[3])) / 2.0
        if abs(ymid - cur_y) <= tol:
            cur_row.append(w)
            cur_y = sum((float(x[1]) + float(x[3])) / 2.0 for x in cur_row) / len(cur_row)
        else:
            rows.append(sorted(cur_row, key=lambda x: float(x[0])))
            cur_row = [w]
            cur_y = ymid
    if cur_row:
        rows.append(sorted(cur_row, key=lambda x: float(x[0])))
    return rows


def _row_text(row_words: List[Tuple[Any, ...]]) -> str:
    return unicodedata.normalize('NFKC', ' '.join(str(w[4]) for w in row_words)).strip()


def _detect_note_col_band(rows: List[List[Tuple[Any, ...]]], header_limit_y: float) -> Optional[Tuple[float, float]]:
    note_x0: Optional[float] = None
    note_x1: Optional[float] = None
    for rw in rows:
        ymid = sum((float(w[1]) + float(w[3])) / 2.0 for w in rw) / len(rw)
        if ymid > header_limit_y:
            break
        for w in rw:
            tl = unicodedata.normalize('NFKC', str(w[4])).strip().lower()
            if tl in ('note', 'notes'):
                note_x0 = float(w[0]) - 18.0 if note_x0 is None else min(note_x0, float(w[0]) - 18.0)
                note_x1 = float(w[2]) + 12.0 if note_x1 is None else max(note_x1, float(w[2]) + 12.0)
            elif tl in ('page', 'no.') and note_x0 is not None and float(w[0]) <= (note_x1 or 0.0) + 45.0:
                note_x1 = max(note_x1 or 0.0, float(w[2]) + 10.0)
    if note_x0 is not None and note_x1 is not None:
        return (note_x0, note_x1)
    return None


def _is_in_note_band(x0: float, x1: float, band: Optional[Tuple[float, float]], tok: str = '') -> bool:
    if band is None:
        return False
    if tok and (',' in tok or (tok.startswith('(') and tok.endswith(')'))):
        return False
    xc = (x0 + x1) / 2.0
    return band[0] <= xc <= band[1]


def _detect_first_data_row_y(rows: List[List[Tuple[Any, ...]]], note_band: Optional[Tuple[float, float]]) -> float:
    for rw in rows:
        txt = _row_text(rw)
        if not txt or FOOTER_STOP_RE.match(txt):
            continue
        amount_hits = 0
        for w in rw:
            tok = str(w[4]).strip()
            if _is_in_note_band(float(w[0]), float(w[2]), note_band, tok):
                continue
            val, is_dash, is_num = parse_numeric_token(tok)
            if is_num and not is_dash and val is not None and (',' in tok or '.' in tok or (abs(val) >= 100 and not (1990 <= val <= 2035))):
                amount_hits += 1
        if amount_hits >= 2:
            return min(float(w[1]) for w in rw)
    return 180.0


def _detect_column_x_clusters(
    rows: List[List[Tuple[Any, ...]]],
    first_data_y: float,
    note_band: Optional[Tuple[float, float]],
) -> List[Tuple[float, float, float]]:
    candidates: List[Tuple[float, float, float, str, Optional[float]]] = []
    for rw in rows:
        txt = _row_text(rw)
        if not txt or FOOTER_STOP_RE.match(txt):
            if FOOTER_STOP_RE.match(txt):
                break
            continue
        ymid = sum((float(w[1]) + float(w[3])) / 2.0 for w in rw) / len(rw)
        if ymid < first_data_y - 2.0:
            continue
        row_label_words = [
            w for w in rw
            if any(ch.isalpha() for ch in str(w[4])) and not parse_numeric_token(str(w[4]).strip())[2]
        ]
        max_label_x1 = max((float(w[2]) for w in row_label_words), default=0.0)
        for w in rw:
            x0, _, x1, _ = float(w[0]), float(w[1]), float(w[2]), float(w[3])
            tok = unicodedata.normalize('NFKC', str(w[4])).strip()
            if x0 < 105.0 or x0 < max_label_x1 - 4.0 or _is_in_note_band(x0, x1, note_band, tok):
                continue
            val, is_dash, is_num = parse_numeric_token(tok)
            if not is_num:
                continue
            if not is_dash and val is not None and ',' not in tok and '.' not in tok and 0 <= abs(val) <= 999:
                continue
            candidates.append((x1, x0, x1, tok, val))

    if not candidates:
        return []

    candidates.sort(key=lambda c: c[0])
    clusters: List[List[Tuple[float, float, float, str, Optional[float]]]] = []
    for item in candidates:
        placed = False
        for cl in clusters:
            mean_x1 = sum(c[0] for c in cl) / len(cl)
            if abs(item[0] - mean_x1) <= 18.0:
                cl.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    valid_clusters: List[Tuple[float, float, float]] = []
    for cl in clusters:
        has_rich_num = any((',' in c[3] or '.' in c[3]) for c in cl)
        if len(cl) >= 3 or (len(cl) >= 2 and has_rich_num):
            x_right = sum(c[0] for c in cl) / len(cl)
            x_min = min(c[1] for c in cl)
            x_max = max(c[2] for c in cl)
            valid_clusters.append((x_right, x_min, x_max))

    valid_clusters.sort(key=lambda c: c[0])
    return valid_clusters


def _update_section(statement_type: str, label_lower: str, current: Optional[str]) -> Tuple[Optional[str], bool]:
    clean = re.sub(r'\s+', ' ', label_lower).strip()
    if statement_type == 'financial_position':
        if clean in ('assets', 'liabilities'):
            return current, True
        if clean == 'non-current assets' or clean == 'non - current assets' or clean.endswith('non-current assets'):
            return 'non_current_assets', True
        if clean == 'current assets' or clean.endswith(' current assets'):
            return 'current_assets', True
        if clean in ('equity', 'capital and reserves attributable to equity holders') or any(
            k in clean
            for k in (
                'equity and liabilities',
                'equity & liabilities',
                'equity attributable to',
                'capital and reserves',
                'shareholders funds',
            )
        ):
            return 'equity', True
        if (
            'non-controlling interest' in clean
            or 'non controlling interest' in clean
            or 'minority interest' in clean
        ):
            return 'equity', False
        if clean in ('non-current liabilities', 'non - current liabilities') or clean.endswith('non-current liabilities'):
            return 'non_current_liabilities', True
        if clean == 'current liabilities' or clean.endswith(' current liabilities'):
            return 'current_liabilities', True
    elif statement_type == 'comprehensive_income':
        if (
            'earnings per share' in clean
            or 'earning per share' in clean
            or 'loss per share' in clean
            or 'per share-basic' in clean
            or 'per share - basic' in clean
            or clean.startswith(('basic/diluted', 'basic / diluted', 'basic and diluted', 'basic (', 'basic -', 'diluted ('))
        ):
            is_standalone_header = clean in (
                'earnings per share',
                'earnings per share (rs.)',
                'earnings per share (eps)',
                'earnings per share - (rs.)',
                'basic/diluted earnings per share',
                'basic earnings per share',
                'diluted earnings per share',
                'earnings per share for continuing operations',
            )
            return 'eps', is_standalone_header
        if clean in ('basic (rs.)', 'basic - (rs.)', 'basic (lkr)', 'diluted (rs.)', 'diluted - (rs.)', 'diluted (lkr)', 'basic / diluted', 'basic/diluted') or clean.startswith('basic, profit') or clean.startswith('diluted, profit'):
            return 'eps', False
        if 'attributable to' in clean and 'comprehensive' not in clean and 'continuing operations' not in clean and 'discontinued operations' not in clean and not clean.startswith('basic') and not clean.startswith('diluted'):
            return 'attributable_profit', True
        if 'attributable to' in clean and 'comprehensive' in clean:
            return 'attributable_oci', True
        if clean.startswith('other comprehensive income'):
            return 'oci', True
    elif statement_type == 'cash_flows':
        if ('operating activities' in clean and 'cash flow' in clean) or clean == 'operating activities':
            return 'operating', True
        if ('investing activities' in clean and 'cash flow' in clean) or clean == 'investing activities':
            return 'investing', True
        if ('financing activities' in clean and 'cash flow' in clean) or clean == 'financing activities':
            return 'financing', True
        if 'movement in cash and cash equivalents' in clean or 'cash and cash equivalents at the beginning' in clean or 'cash & cash equivalents at the beginning' in clean or 'gross cash and cash equivalents' in clean:
            return 'movement', 'movement in cash' in clean
        if 'cash and cash equivalents at the end' in clean and 'consist of' in clean:
            return 'cash_breakdown', True
        if clean.startswith('note a') or clean.startswith('note b'):
            return 'cash_breakdown', False
    return current, False


def _merge_bracketed_minus(rw: List[Tuple[Any, ...]]) -> List[Tuple[Any, ...]]:
    return rw


def extract_statement_page_rows(
    pdf_path: str,
    page_indices: List[int],
    statement_type: str,
) -> Tuple[List[TableRow], List[ColumnSpec]]:
    doc = pymupdf.open(pdf_path)
    all_rows: List[TableRow] = []
    first_page_cols: List[ColumnSpec] = []
    try:
        section: Optional[str] = None
        for page_pos, page_idx in enumerate(page_indices):
            page = doc[page_idx - 1]
            printed_label = extract_printed_page_label(page)
            words = page.get_text('words') or []
            raw_rows = _cluster_words_into_rows(words)
            if not raw_rows:
                continue

            note_band = _detect_note_col_band(raw_rows, 220.0)
            first_data_y = _detect_first_data_row_y(raw_rows, note_band)
            col_bounds = _detect_column_x_clusters(raw_rows, first_data_y, note_band)
            if not col_bounds:
                continue

            page_cols = [
                ColumnSpec(
                    col_index=idx,
                    x_center=(xb[1] + xb[2]) / 2.0,
                    x_right=xb[0],
                    x0=xb[1],
                    x1=xb[2],
                )
                for idx, xb in enumerate(col_bounds)
            ]
            if page_pos == 0:
                first_page_cols = page_cols

            label_cutoff_x = min(c.x0 for c in page_cols) - 10.0
            pending_prefix: Optional[str] = None
            stopped = False

            for row_line_no, rw in enumerate(raw_rows, start=1):
                txt = _row_text(rw)
                if not txt:
                    continue
                if FOOTER_STOP_RE.match(txt):
                    stopped = True
                    break
                ymid = sum((float(w[1]) + float(w[3])) / 2.0 for w in rw) / len(rw)
                if ymid < first_data_y - 2.0:
                    if ymid >= first_data_y - 25.0:
                        sec_cand, is_hdr = _update_section(statement_type, txt.lower(), section)
                        if is_hdr:
                            section = sec_cand
                    continue

                row_y0 = min(float(w[1]) for w in rw)
                row_y1 = max(float(w[3]) for w in rw)

                if statement_type == 'cash_flows' and 'cash and cash equivalents at the end' in txt.lower():
                    section = 'cash_breakdown'
                    pending_prefix = None
                    continue

                if section == 'cash_breakdown' and any(k in txt.lower() for k in ('group', 'company', 'as at 31', '2026', '2025')):
                    has_amount = any(
                        parse_numeric_token(str(w[4]).strip())[2] and ',' in str(w[4])
                        for w in rw
                    )
                    if not has_amount:
                        continue

                label_words: List[Tuple[Any, ...]] = []
                cells_by_col: Dict[int, TableCell] = {}

                for w in rw:
                    x0, wy0, x1, wy1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
                    tok = str(w[4]).strip()
                    if _is_in_note_band(x0, x1, note_band, tok):
                        continue
                    val, is_dash, is_num = parse_numeric_token(tok)
                    assigned_col: Optional[int] = None
                    if is_num and x0 >= label_cutoff_x - 8.0:
                        best_idx = -1
                        best_dist = 9999.0
                        for col in page_cols:
                            dist = abs(x1 - col.x_right)
                            if dist <= 24.0 and dist < best_dist:
                                best_dist = dist
                                best_idx = col.col_index
                        if best_idx >= 0:
                            assigned_col = best_idx

                    if assigned_col is not None:
                        cells_by_col[assigned_col] = TableCell(
                            col_index=assigned_col,
                            text=tok,
                            value=val,
                            is_note=False,
                            is_dash=is_dash,
                            bbox=[round(x0, 2), round(wy0, 2), round(x1, 2), round(wy1, 2)],
                        )
                    elif x0 < label_cutoff_x:
                        if tok.lower() in SIDEBAR_NOISE_TOKENS and x0 < 95.0 and len(rw) == 1:
                            continue
                        if is_num and not label_words and (',' in tok or '.' in tok or is_dash or (val is not None and (val < 0 or tok.startswith('(')))):
                            continue
                        label_words.append(w)

                label = unicodedata.normalize('NFKC', ' '.join(str(w[4]).strip() for w in label_words)).strip()
                if not label and not cells_by_col:
                    continue

                candidate_header = f'{pending_prefix} {label}'.strip() if (pending_prefix and not cells_by_col) else label
                new_section, is_header_line = _update_section(statement_type, candidate_header.lower(), section)
                section = new_section
                if is_header_line and not cells_by_col:
                    low_hdr = candidate_header.lower().strip()
                    if new_section == 'eps' and (low_hdr.endswith('-') or low_hdr.endswith(':')):
                        pending_prefix = candidate_header.strip()
                    else:
                        pending_prefix = None
                    continue

                if label and not cells_by_col:
                    low_lbl = label.lower().strip()
                    if (
                        all_rows
                        and all_rows[-1].page_index == page_idx
                        and (row_y0 - all_rows[-1].y1) <= 14.0
                        and low_lbl
                        in (
                            'customers',
                            'the period',
                            'the year',
                            'operations',
                            'continuing operations',
                            'equity holders',
                            'of the parent',
                            'of the company',
                            'per share',
                            'basic/diluted',
                            'basic / diluted',
                            'from operating activities',
                            'used in operating activities',
                            'from operations',
                        )
                    ):
                        prev = all_rows[-1]
                        all_rows[-1] = prev.model_copy(
                            update={
                                'label': f'{prev.label} {label}'.strip(),
                                'source_line_text': f'{prev.source_line_text} {label}'.strip(),
                                'y1': round(row_y1, 2),
                            }
                        )
                        pending_prefix = None
                        continue
                    if any(k in low_lbl for k in ('capital and reserves', 'items that will not')):
                        pending_prefix = None
                    elif len(label) <= 95:
                        pending_prefix = f'{pending_prefix} {label}'.strip() if pending_prefix else label
                    else:
                        pending_prefix = None
                    continue

                if pending_prefix and not label and cells_by_col:
                    full_label = pending_prefix
                    pending_prefix = None
                elif pending_prefix and label and not label.startswith('-') and not label.lower().startswith('total '):
                    full_label = f'{pending_prefix} {label}'
                    pending_prefix = None
                elif not label and len(cells_by_col) >= 2 and section in (
                    'non_current_assets',
                    'current_assets',
                    'non_current_liabilities',
                    'current_liabilities',
                ):
                    section_label_map = {
                        'non_current_assets': 'Total non-current assets',
                        'current_assets': 'Total current assets',
                        'non_current_liabilities': 'Total non-current liabilities',
                        'current_liabilities': 'Total current liabilities',
                    }
                    full_label = section_label_map[section]
                    pending_prefix = None
                else:
                    full_label = label
                    if not label.startswith('-'):
                        pending_prefix = None

                if label_words:
                    lbbox = [
                        round(min(float(w[0]) for w in label_words), 2),
                        round(min(float(w[1]) for w in label_words), 2),
                        round(max(float(w[2]) for w in label_words), 2),
                        round(max(float(w[3]) for w in label_words), 2),
                    ]
                else:
                    lbbox = [0.0, round(row_y0, 2), round(label_cutoff_x, 2), round(row_y1, 2)]

                cells = [cells_by_col[k] for k in sorted(cells_by_col.keys())]
                all_rows.append(
                    TableRow(
                        page_index=page_idx,
                        printed_page_label=printed_label,
                        line_number=row_line_no,
                        y0=round(row_y0, 2),
                        y1=round(row_y1, 2),
                        label=full_label,
                        label_bbox=lbbox,
                        source_line_text=txt,
                        section=section,
                        cells=cells,
                    )
                )
            if stopped:
                continue
        return all_rows, first_page_cols
    finally:
        doc.close()


def extract_page_header_words(
    pdf_path: str,
    page_index: int,
    first_data_y: float,
) -> List[Tuple[float, float, float, float, str]]:
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_index - 1]
        words = page.get_text('words') or []
        return [
            (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
            for w in words
            if float(w[1]) < first_data_y
        ]
    finally:
        doc.close()
