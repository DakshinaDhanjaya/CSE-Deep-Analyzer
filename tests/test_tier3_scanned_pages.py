import pymupdf
from server.extraction.tier3_ai import select_statement_pages


def _make_blank_scanned_pdf(path, num_pages: int) -> None:
    doc = pymupdf.open()
    for _ in range(num_pages):
        doc.new_page(width=595, height=842)
    doc.save(str(path))
    doc.close()


def test_select_statement_pages_10_page_scanned_returns_all_pages(tmp_path):
    pdf = tmp_path / 'scanned_10p.pdf'
    _make_blank_scanned_pdf(pdf, 10)

    ctx = select_statement_pages(str(pdf), max_pages=8)
    assert ctx['is_image_only'] is True
    assert ctx['pages'] == list(range(10))
    assert len(ctx['page_images']) == 10


def test_select_statement_pages_16_page_scanned_caps_and_keeps_back_pages(tmp_path):
    pdf = tmp_path / 'scanned_16p.pdf'
    _make_blank_scanned_pdf(pdf, 16)

    ctx = select_statement_pages(str(pdf), max_pages=8)
    assert ctx['is_image_only'] is True
    assert len(ctx['pages']) == 12
    assert len(ctx['page_images']) == 12
    # Must include last 3 pages (Cash Flow / EPS notes)
    assert 13 in ctx['pages']
    assert 14 in ctx['pages']
    assert 15 in ctx['pages']
