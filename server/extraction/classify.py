import re
import pymupdf
from .models import PdfClassification

STATEMENT_HINT_RE = re.compile(
    r'(statement of financial position|comprehensive income|profit or loss|cash flows|total assets|revenue)',
    re.IGNORECASE,
)


def classify_pdf(pdf_path: str) -> PdfClassification:
    doc = pymupdf.open(pdf_path)
    try:
        page_count = len(doc)
        char_counts: list[int] = []
        text_pages = 0
        total_alnum = 0
        has_statement_hint = False

        for page in doc:
            txt = page.get_text('text') or ''
            stripped = re.sub(r'\s+', '', txt)
            alnum_count = sum(1 for ch in stripped if ch.isalnum())
            char_counts.append(len(stripped))
            total_alnum += alnum_count
            if len(stripped) >= 40 and alnum_count >= 20:
                text_pages += 1
                if not has_statement_hint and STATEMENT_HINT_RE.search(txt):
                    has_statement_hint = True

        scanned_pages = max(0, page_count - text_pages)
        min_text_threshold = min(3, max(1, int(page_count * 0.2)))
        has_text_layer = (
            page_count > 0
            and text_pages > 0
            and total_alnum >= 200
            and (text_pages >= min_text_threshold or has_statement_hint)
        )
        return PdfClassification(
            pdf_path=pdf_path,
            page_count=page_count,
            has_text_layer=has_text_layer,
            text_pages=text_pages,
            scanned_pages=scanned_pages,
            char_counts=char_counts,
        )
    finally:
        doc.close()
