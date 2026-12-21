import threading
import time
from unittest.mock import MagicMock, patch

import pymupdf

from server.db.connection import create_database, set_db_for_tests
from server.extraction.key_pool import add_api_key, save_ai_control_settings
from server.extraction.tier3_ai import extract_with_tier3_ai


def test_stop_event_interrupts_cooldown_backoff_immediately(tmp_path):
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        save_ai_control_settings({'provider_order': ['gemini'], 'request_delay_sec': 0.0, 'max_pages': 0})
        add_api_key(provider='gemini', label='GemStop', api_key='AIzaStopTestKey11111111111111111', model='gemini-3.1-flash-lite', priority=1)

        pdf = tmp_path / 'stop_test.pdf'
        doc = pymupdf.open()
        p = doc.new_page()
        p.insert_textbox(pymupdf.Rect(36, 36, 560, 800), 'Statement of Profit or Loss\n' + ('detail line 12345\n' * 40), fontsize=9)
        doc.save(str(pdf))
        doc.close()

        stop_ev = threading.Event()
        err_resp = MagicMock()
        err_resp.status_code = 429
        err_resp.headers = {}
        err_resp.text = 'Rate limit exceeded, try again in 30s'
        err_resp.json.return_value = {'error': {'message': 'Rate limit exceeded, try again in 30s'}}

        timer = threading.Timer(0.15, stop_ev.set)
        t0 = time.monotonic()
        timer.start()
        try:
            with patch('server.extraction.tier3_ai.requests.post', return_value=err_resp):
                payload, meta = extract_with_tier3_ai(
                    str(pdf), 'STOP.N0000', 2026, 'Q1', stop_event=stop_ev
                )
        finally:
            timer.cancel()
        elapsed = time.monotonic() - t0
        assert payload is None
        assert meta.get('stopped') is True
        assert elapsed < 2.0, f'Expected prompt stop (<2s), took {elapsed:.2f}s'
    finally:
        set_db_for_tests(None)
        db.close()
