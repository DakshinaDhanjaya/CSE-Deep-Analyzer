from unittest.mock import MagicMock

from server.extraction.locate import extract_printed_page_label


def test_extract_printed_page_label_handles_pymupdf_index_error():
    """Regression test: PyMuPDF page.get_label() can raise IndexError on malformed PageLabels."""
    fake_page = MagicMock()
    fake_page.get_label.side_effect = IndexError("list index out of range")
    fake_page.get_text.return_value = []
    fake_page.rect.height = 842.0

    # Must not crash; falls back gracefully to header/footer word extraction (None if empty)
    assert extract_printed_page_label(fake_page) is None
