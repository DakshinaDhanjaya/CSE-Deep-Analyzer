import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from ..db.connection import get_db
from ..extraction.key_pool import list_api_keys_masked
from ..extraction.qualitative_scanner import (
    get_qualitative_with_normalized_for_ticker,
    scan_report_qualitative,
)

router = APIRouter(prefix='/api/qualitative')

_qual_lock = threading.Lock()
_qual_stop_event = threading.Event()
_qual_status: Dict[str, Any] = {
    'state': 'idle',
    'running': False,
    'processed': 0,
    'total': 0,
    'completed': 0,
    'errors': 0,
    'current_ticker': None,
    'last_error': None,
    'updated_at': None,
}


def stop_qualitative_batch() -> Dict[str, Any]:
    _qual_stop_event.set()
    with _qual_lock:
        if _qual_status['running']:
            _qual_status['state'] = 'stopping'
            _qual_status['updated_at'] = _now_iso()
        return dict(_qual_status)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def get_qualitative_batch_status() -> Dict[str, Any]:
    with _qual_lock:
        return dict(_qual_status)


def _run_qual_top_worker(limit: int, force: bool) -> None:
    try:
        db = get_db()
        rows = db.execute(
            """
            SELECT s.symbol
            FROM scores s
            INNER JOIN (
                SELECT symbol, MAX(computed_at) AS max_dt
                FROM scores
                GROUP BY symbol
            ) ls ON s.symbol = ls.symbol AND s.computed_at = ls.max_dt
            WHERE EXISTS (
                SELECT 1 FROM reports r
                WHERE r.symbol = s.symbol AND r.extraction_status = 'auto_verified' AND r.pdf_path IS NOT NULL AND r.pdf_path != ''
            )
            ORDER BY COALESCE(s.composite, -1) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        tickers: List[str] = [str(r['symbol']) for r in rows]
        with _qual_lock:
            _qual_status['total'] = len(tickers)
            _qual_status['updated_at'] = _now_iso()

        for idx, sym in enumerate(tickers, 1):
            if _qual_stop_event.is_set():
                with _qual_lock:
                    _qual_status['state'] = 'stopped'
                    _qual_status['updated_at'] = _now_iso()
                break
            with _qual_lock:
                _qual_status['current_ticker'] = sym
                _qual_status['updated_at'] = _now_iso()
            try:
                scan_report_qualitative(sym, force=force)
                with _qual_lock:
                    _qual_status['completed'] += 1
            except Exception as exc:
                with _qual_lock:
                    _qual_status['errors'] += 1
                    _qual_status['last_error'] = f'{sym}: {str(exc)[:140]}'
            finally:
                with _qual_lock:
                    _qual_status['processed'] = idx
                    _qual_status['updated_at'] = _now_iso()
    except Exception as exc:
        with _qual_lock:
            _qual_status['errors'] += 1
            _qual_status['last_error'] = str(exc)[:180]
    finally:
        was_stopped = _qual_stop_event.is_set()
        with _qual_lock:
            _qual_status['running'] = False
            _qual_status['state'] = 'stopped' if was_stopped else 'completed'
            _qual_status['current_ticker'] = None
            _qual_status['updated_at'] = _now_iso()
        if not was_stopped:
            try:
                from ..services.sync_scheduler import notify_data_updated
                notify_data_updated('qual_scan_top25')
            except Exception:
                pass


@router.get('/status')
async def qualitative_status():
    return get_qualitative_batch_status()


@router.post('/stop')
async def qualitative_stop():
    return {'ok': True, 'status': stop_qualitative_batch()}


@router.post('/scan-top')
async def qualitative_scan_top(
    limit: int = Query(default=25, ge=1, le=100),
    force: bool = Query(default=False),
):
    keys = list_api_keys_masked()
    if not any(k['enabled'] and k['last_status'] != 'invalid_key' for k in keys):
        return JSONResponse(
            status_code=400,
            content={'started': False, 'error': 'No active API keys configured in API Key Pool.'},
        )
    with _qual_lock:
        if _qual_status['running']:
            return {'started': False, 'status': dict(_qual_status)}
        _qual_stop_event.clear()
        _qual_status.update(
            {
                'state': 'running',
                'running': True,
                'processed': 0,
                'total': 0,
                'completed': 0,
                'errors': 0,
                'current_ticker': None,
                'last_error': None,
                'updated_at': _now_iso(),
            }
        )
    t = threading.Thread(target=_run_qual_top_worker, args=(limit, force), daemon=True)
    t.start()
    return {'started': True, 'status': get_qualitative_batch_status()}


@router.post('/scan/{ticker}')
async def qualitative_scan_single(
    ticker: str,
    report_id: Optional[str] = Query(default=None),
    force: bool = Query(default=False),
):
    try:
        return scan_report_qualitative(ticker, report_id=report_id, force=force)
    except ValueError as exc:
        return JSONResponse(status_code=404, content={'error': str(exc)})
    except Exception as exc:
        return JSONResponse(status_code=500, content={'error': str(exc)})


@router.get('/{ticker}')
async def qualitative_get(ticker: str):
    return get_qualitative_with_normalized_for_ticker(ticker)
