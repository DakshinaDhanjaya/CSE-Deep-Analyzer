import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Body, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from ..services.smart_recover import run_smart_recover_waterfall
from ..extraction.key_pool import (
    DuplicateApiKeyError,
    add_api_key,
    cleanup_disabled_keys,
    delete_api_key,
    enable_and_verify_all_keys,
    fetch_live_models_for_key,
    get_ai_control_settings,
    get_api_pool_status,
    list_api_keys_masked,
    reenable_all_keys,
    reenable_quota_exhausted_keys,
    save_ai_control_settings,
    test_api_key,
    update_api_key,
)
from ..services.ops_jobs import start_ops_job, update_ops_job
from ..services.tier3_backfill import (
    get_tier3_backfill_status,
    get_verification_summary,
    list_verification_reports,
    pause_extract_unlinked,
    pause_tier3_backfill,
    resume_extract_unlinked,
    resume_tier3_backfill,
    retry_single_report_tier3,
    start_extract_unlinked_async,
    get_extract_unlinked_status,
    start_tier3_backfill_async,
    stop_extract_unlinked,
    stop_tier3_backfill,
)

router = APIRouter(prefix='/api/extraction')
ai_keys_router = APIRouter(prefix='/api/ai')
keys_router = APIRouter(prefix='/api')


class AddApiKeyBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    provider: str
    label: str = ''
    api_key: str
    model: Optional[str] = None
    priority: int = 1
    daily_request_limit: Optional[int] = None
    rpm_limit: Optional[int] = None


class UpdateApiKeyBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    label: Optional[str] = None
    model: Optional[str] = None
    enabled: Optional[bool] = None
    priority: Optional[int] = None
    daily_request_limit: Optional[int] = None
    rpm_limit: Optional[int] = None


class EnableAndVerifyAllBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    include_manual: bool = True
    exhausted_only: bool = False


class AiSettingsBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    rotation_mode: Optional[str] = None
    provider_order: Optional[List[str]] = None
    smart_vision_routing: Optional[bool] = None
    multimodal_enabled: Optional[bool] = None
    max_pages: Optional[int] = None
    page_mode: Optional[str] = None
    request_delay_sec: Optional[float] = None
    retry_failed_with_stronger_model: Optional[bool] = None
    auto_recompute_after_batch: Optional[bool] = None
    concurrency: Optional[int] = None


@router.get('/ai-keys')
def get_ai_keys():
    return get_api_pool_status()


@router.get('/ai-pool/status')
def get_ai_pool_status_route():
    return get_api_pool_status()


@router.post('/ai-keys')
@ai_keys_router.post('/keys')
def create_ai_key(body: AddApiKeyBody):
    try:
        created = add_api_key(
            provider=body.provider,
            label=body.label,
            api_key=body.api_key,
            model=body.model,
            priority=body.priority,
            daily_request_limit=body.daily_request_limit,
            rpm_limit=body.rpm_limit,
        )
        return {'item': created}
    except DuplicateApiKeyError as exc:
        return JSONResponse(status_code=409, content={'error': str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})


@router.patch('/ai-keys/{key_id}')
@router.patch('/keys/{key_id}')
def patch_ai_key(key_id: int, body: UpdateApiKeyBody):
    updated = update_api_key(key_id, body.model_dump(exclude_none=True))
    if updated is None:
        return JSONResponse(status_code=404, content={'error': 'Key not found'})
    return {'item': updated}


@router.post('/ai-keys/reenable-exhausted')
@ai_keys_router.post('/keys/reenable-exhausted')
def reenable_exhausted():
    res = reenable_all_keys(include_invalid=False, exhausted_only=True)
    return {'reenabled': res['reenabled_keys'], **res}


class ReenableAllBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    include_invalid: bool = False


@router.post('/ai-keys/reenable-all')
@ai_keys_router.post('/keys/reenable-all')
def reenable_all_route(body: Optional[ReenableAllBody] = Body(default=None)):
    opts = body or ReenableAllBody()
    return reenable_all_keys(include_invalid=opts.include_invalid)


@keys_router.post('/keys/enable-and-verify-all')
@ai_keys_router.post('/keys/enable-and-verify-all')
@router.post('/ai-keys/enable-and-verify-all')
@router.post('/ai-keys/verify-all')
def bulk_enable_and_verify_keys(
    body: Optional[EnableAndVerifyAllBody] = Body(default=None),
    background: bool = Query(default=False),
):
    opts = body or EnableAndVerifyAllBody()

    def _do_verify():
        summary = enable_and_verify_all_keys(
            include_manual=opts.include_manual,
            exhausted_only=opts.exhausted_only,
            progress_cb=(
                (lambda done, tot, lbl: update_ops_job(
                    'verify_all_keys',
                    processed=done,
                    total=tot,
                    current_symbol=lbl,
                    progress_pct=round((done / max(1, tot)) * 100.0, 1),
                    message=f'Probed {done}/{tot} ({lbl})',
                ))
                if background
                else None
            ),
        )
        parts = [f"{summary.get('ready_count', 0)} healthy"]
        if summary.get('exhausted_count', 0) > 0:
            parts.append(f"{summary['exhausted_count']} quota-limited")
        if summary.get('invalid_count', 0) > 0:
            parts.append(f"{summary['invalid_count']} invalid")
        if summary.get('error_count', 0) > 0:
            parts.append(f"{summary['error_count']} error")
        msg = ' · '.join(parts)
        return {**summary, 'summary_text': msg, 'message': msg}

    if background:
        lbl = 'Re-check Exhausted AI Keys' if opts.exhausted_only else 'Enable & Verify All AI Keys'
        started, job = start_ops_job(
            'verify_all_keys',
            lbl,
            _do_verify,
            stage='Testing provider API keys',
            source_hub='coverage',
            job_type='key_verify',
        )
        return JSONResponse(
            status_code=202,
            content={'started': started, 'already_running': not started, 'job_key': 'verify_all_keys', 'job': job},
        )

    return _do_verify()


@router.get('/ai-keys/{key_id}/models')
@router.get('/keys/{key_id}/models')
def list_key_live_models(key_id: int):
    try:
        return fetch_live_models_for_key(key_id)
    except ValueError as exc:
        return JSONResponse(status_code=404, content={'error': str(exc)})


@router.delete('/ai-keys/cleanup-disabled')
@ai_keys_router.delete('/keys/cleanup-disabled')
def cleanup_keys(include_quota_exhausted: bool = Query(default=False)):
    removed = cleanup_disabled_keys(include_quota_exhausted=include_quota_exhausted)
    return {'deleted': removed, 'items': list_api_keys_masked()}


@router.delete('/ai-keys/{key_id}')
@ai_keys_router.delete('/keys/{key_id}')
def remove_ai_key(key_id: int):
    ok = delete_api_key(key_id)
    if not ok:
        return JSONResponse(status_code=404, content={'error': 'Key not found'})
    return {'deleted': True}


@router.post('/ai-keys/{key_id}/test')
@ai_keys_router.post('/keys/{key_id}/test')
def ping_ai_key(key_id: int):
    try:
        return test_api_key(key_id)
    except ValueError as exc:
        return JSONResponse(status_code=404, content={'error': str(exc)})


@router.get('/ai-settings')
def read_ai_settings():
    return get_ai_control_settings()


@router.put('/ai-settings')
def write_ai_settings(body: AiSettingsBody):
    return save_ai_control_settings(body.model_dump(exclude_none=True))


@router.get('/verification-summary')
def verification_summary():
    return get_verification_summary()


@router.get('/verification-reports')
def verification_reports(
    bucket: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    error_code: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return list_verification_reports(
        bucket=bucket,
        search=search,
        error_code=error_code,
        limit=limit,
        offset=offset,
    )


@router.post('/tier3-retry-single/{report_id}')
def retry_single(report_id: str, background: bool = Query(default=False)):
    if background:
        job_key = f'tier3_single:{report_id}'
        started, job = start_ops_job(
            job_key,
            f'AI Retry ({report_id[:8]})',
            lambda: retry_single_report_tier3(report_id),
            stage='Running Tier-3 math-verified extraction',
            source_hub='coverage',
            job_type='ai_retry_single',
        )
        return JSONResponse(
            status_code=202,
            content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job},
        )
    return retry_single_report_tier3(report_id)


@router.get('/tier3-backfill/status')
def tier3_backfill_status():
    return get_tier3_backfill_status()


@router.post('/tier3-backfill')
def trigger_tier3_backfill(
    limit: int = Query(default=100, ge=1, le=5000),
    retry_failed: bool = Query(default=False),
    target: str = Query(default='partial_first'),
    symbol: Optional[str] = Query(default=None),
    auto_recompute: bool = Query(default=True),
):
    keys = list_api_keys_masked()
    if not any(k['enabled'] and k['last_status'] != 'invalid_key' for k in keys):
        return {
            'started': False,
            'error': 'No active API keys configured in API Key Pool. Add a Gemini, Groq, or OpenRouter key below.',
            'status': get_tier3_backfill_status(),
        }
    started = start_tier3_backfill_async(
        limit=limit,
        retry_failed=retry_failed,
        target=target,
        symbol=symbol,
        recompute=auto_recompute,
    )
    return {
        'started': started,
        'status': get_tier3_backfill_status(),
    }


@router.post('/tier3-backfill/pause')
def pause_tier3():
    return {'status': pause_tier3_backfill()}


@router.post('/tier3-backfill/resume')
def resume_tier3():
    return {'status': resume_tier3_backfill()}


@router.post('/tier3-backfill/stop')
def stop_tier3():
    return {'status': stop_tier3_backfill()}


@router.get('/extract-unlinked/status')
def extract_unlinked_status():
    return get_extract_unlinked_status()


class ExtractUnlinkedPayload(BaseModel):
    model_config = ConfigDict(extra='ignore')
    job_id: Optional[str] = None
    limit: int = 1000


@router.post('/extract-unlinked')
def extract_unlinked(payload: Optional[ExtractUnlinkedPayload] = Body(default=None)):
    job_id = str(payload.job_id).strip() if (payload and payload.job_id) else None
    limit = max(1, min(2000, int((payload.limit if payload else None) or 1000)))
    started = start_extract_unlinked_async(job_id=job_id, limit=limit)
    return {
        'started': started,
        'already_running': not started,
        'status': get_extract_unlinked_status(),
    }


@router.post('/extract-unlinked/pause')
def extract_unlinked_pause():
    return {'status': pause_extract_unlinked()}


@router.post('/extract-unlinked/resume')
def extract_unlinked_resume():
    return {'status': resume_extract_unlinked()}


@router.post('/extract-unlinked/stop')
def extract_unlinked_stop():
    return {'status': stop_extract_unlinked()}


class SmartRecoverBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    mode: str = 'python_then_ai'
    scope: str = 'coverage'
    symbols: Optional[List[str]] = None
    report_ids: Optional[List[str]] = None
    bucket: Optional[str] = None
    error_code: Optional[str] = None
    search: Optional[str] = None
    limit: Optional[int] = 50
    auto_recompute: bool = True


@router.post('/smart-recover')
async def api_smart_recover(
    body: Optional[SmartRecoverBody] = Body(default=None),
    background: bool = Query(default=False),
):
    req = body or SmartRecoverBody()
    if req.report_ids and len(req.report_ids) == 1:
        job_key = f'smart_retry:{req.report_ids[0]}'
        label = f'Smart Retry ({req.report_ids[0][:8]})'
        hub = 'coverage'
    elif req.symbols and len(req.symbols) == 1:
        sym = req.symbols[0].strip().upper()
        job_key = f'smart_recover:{sym}'
        label = f'Smart Recover ({sym})'
        hub = 'coverage'
    elif req.scope == 'verification':
        job_key = 'smart_recover_verification'
        label = 'Smart Retry Batch (Python → AI)'
        hub = 'coverage'
    else:
        job_key = 'smart_recover_coverage'
        label = 'Smart Recover Batch (Python → AI)'
        hub = 'coverage'

    def _run():
        return run_smart_recover_waterfall(
            job_key if background else None,
            symbols=req.symbols,
            report_ids=req.report_ids,
            bucket=req.bucket,
            error_code=req.error_code,
            search=req.search,
            limit=req.limit,
            auto_recompute=req.auto_recompute,
        )

    if background:
        started, job = start_ops_job(
            job_key,
            label,
            _run,
            stage='python',
            source_hub=hub,
            job_type='smart_recover',
            current_symbol=req.symbols[0].strip().upper() if (req.symbols and len(req.symbols) == 1) else None,
        )
        return JSONResponse(
            status_code=202,
            content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job},
        )
    return await asyncio.to_thread(_run)


@router.get('/bulk-log')
def api_get_bulk_log(
    source: str = Query(default='tier3'),
    errors_only: bool = Query(default=False),
):
    src = (source or 'tier3').strip().lower()
    if src == 'local_reextract':
        from ..services.local_reextract import get_local_reextract_full_log
        return get_local_reextract_full_log(errors_only=errors_only)
    from ..services.tier3_backfill import get_tier3_full_log
    return get_tier3_full_log(errors_only=errors_only)


@router.post('/smart-retry-single/{report_id}')
async def api_smart_retry_single(report_id: str, background: bool = Query(default=False)):
    job_key = f'smart_retry:{report_id}'

    def _run():
        return run_smart_recover_waterfall(
            job_key if background else None,
            report_ids=[report_id],
            limit=1,
            auto_recompute=True,
        )

    if background:
        started, job = start_ops_job(
            job_key,
            f'Smart Retry ({report_id[:8]})',
            _run,
            stage='python',
            source_hub='coverage',
            job_type='smart_retry_single',
        )
        return JSONResponse(
            status_code=202,
            content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job},
        )
    return await asyncio.to_thread(_run)
