import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
import pdfplumber
import pymupdf
from .models import ColumnSpec, TableCell, TableRow
from .table_extract import _update_section, parse_numeric_token


def _clean_cell_text(val: Any) -> str:
    if val is None:
        return ''
    return unicodedata.normalize('NFKC', re.sub(r'\s+', ' ', str(val))).strip()


def extract_rows_with_pdfplumber(
    pdf_path: str,
    page_indices: List[int],
    statement_type: str,
    existing_cols: Optional[List[ColumnSpec]] = None,
) -> List[TableRow]:
    if not page_indices:
        return []
    out_rows: List[TableRow] = []
    seen_keys: set[Tuple[int, str]] = set()
    col_count = max(len(existing_cols or []), 2)

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pidx in page_indices[:6]:
                if pidx < 0 or pidx >= len(pdf.pages):
                    continue
                page = pdf.pages[pidx]
                tables: List[List[List[Optional[str]]]] = []
                for strat in (
                    {'vertical_strategy': 'text', 'horizontal_strategy': 'text', 'snap_tolerance': 3},
                    {'vertical_strategy': 'lines', 'horizontal_strategy': 'text'},
                ):
                    try:
                        found = page.extract_tables(strat) or []
                        tables.extend(found)
                        if len(found) > 0 and sum(len(t) for t in found) >= 5:
                            break
                    except Exception:
                        continue

                section: Optional[str] = None
                for tbl in tables:
                    for raw_row in tbl:
                        if not raw_row:
                            continue
                        cleaned = [_clean_cell_text(c) for c in raw_row]
                        non_empty = [c for c in cleaned if c]
                        if not non_empty:
                            continue

                        label_parts: List[str] = []
                        cells: List[TableCell] = []
                        col_idx = 0
                        for tok in cleaned:
                            if not tok:
                                continue
                            val, is_dash, is_num = parse_numeric_token(tok)
                            if (is_num or is_dash) and label_parts:
                                if col_idx < col_count or len(cells) < 8:
                                    cells.append(
                                        TableCell(
                                            col_index=col_idx,
                                            text=tok,
                                            value=val,
                                            is_note=False,
                                            is_dash=is_dash,
                                        )
                                    )
                                    col_idx += 1
                            elif not cells:
                                label_parts.append(tok)

                        label = ' '.join(label_parts).strip()
                        if not label:
                            continue
                        new_sec, is_hdr = _update_section(statement_type, label.lower(), section)
                        section = new_sec
                        if is_hdr and not cells:
                            continue
                        if not any(c.value is not None for c in cells):
                            continue
                        dedup_key = (pidx, label.lower())
                        if dedup_key in seen_keys:
                            continue
                        seen_keys.add(dedup_key)
                        out_rows.append(
                            TableRow(
                                page_index=pidx,
                                y0=0.0,
                                y1=0.0,
                                label=label,
                                section=section,
                                source_line_text=' '.join(non_empty),
                                cells=cells,
                            )
                        )
    except Exception:
        return []
    return out_rows


def is_rapidocr_available() -> bool:
    try:
        __import__('rapidocr_onnxruntime')
        return True
    except Exception:
        return False


def extract_text_with_rapidocr(
    pdf_path: str,
    page_indices: Optional[List[int]] = None,
    dpi: int = 200,
    max_pages: int = 12,
) -> Dict[int, str]:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        return {}

    results: Dict[int, str] = {}
    try:
        ocr = RapidOCR()
        doc = pymupdf.open(pdf_path)
    except Exception:
        return {}

    try:
        targets = page_indices if page_indices is not None else list(range(min(len(doc), max_pages)))
        for pidx in targets[:max_pages]:
            if pidx < 0 or pidx >= len(doc):
                continue
            pix = doc[pidx].get_pixmap(dpi=dpi)
            img_bytes = pix.tobytes('png')
            res, _ = ocr(img_bytes)
            if res:
                lines = [str(item[1]).strip() for item in res if len(item) >= 2 and str(item[1]).strip()]
                if lines:
                    results[pidx] = '\n'.join(lines)
    finally:
        doc.close()
    return results
