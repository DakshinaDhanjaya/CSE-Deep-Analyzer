import asyncio
import json
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from ..services.ops_jobs import start_ops_job
from ..services.pipeline_counts import compute_pipeline_reconciliation
from ..db.companies import list_companies
from ..db.downloader import (
    delete_download_preset,
    get_download_preset,
    list_download_jobs,
    list_download_presets,
    list_downloaded_files,
    save_download_preset,
)
from ..db.ingestion import clear_legacy_queue, get_queue_counts
from ..models import (
    ClearLegacyQueueRequest,
    DownloadJobCreateRequest,
    DownloadPresetCreateRequest,
    DownloadScopeConfig,
    ExportCopyRequest,
    OpenFolderRequest,
)
from ..services.cse_client import OfflineModeError, ensure_online_mode
from ..services.downloader import (
    build_job_detail,
    build_job_zip_bytes,
    build_library_zip_bytes,
    cancel_download_job,
    create_async_scan_job,
    export_items_to_folder,
    fetch_and_extract_latest_for_symbol,
    get_scan_job_state,
    open_download_folder,
    pause_download_job,
    resume_download_job,
    retry_failed_download_job,
    scan_filings_preview,
    start_download_job_async,
)
from ..services.pdf_library import (
    apply_reorganization_plan,
    build_reorganization_plan,
    get_library_tree,
    open_library_file,
)
from ..services.sectors import is_common_company, normalize_sector, summarize_canonical_sectors

router = APIRouter(prefix='/api/downloader')


def _require_online() -> None:
    try:
        ensure_online_mode()
    except OfflineModeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get('/lookup')
async def downloader_lookup():
    companies = [c for c in list_companies() if is_common_company(c.symbol)]
    companies.sort(key=lambda c: (-(int(c.is_sp_sl20 or 0)), -(c.market_cap or 0.0), c.symbol))
    sectors = summarize_canonical_sectors(companies)
    return {
        'companies': [
            {
                'symbol': c.symbol,
                'name': c.name,
                'sector': c.sector,
                'canonical_sector': normalize_sector(c.sector),
                'is_sp_sl20': int(c.is_sp_sl20 or 0) == 1,
                'market_cap': c.market_cap,
                'fiscal_year_end_month': c.fiscal_year_end_month,
            }
            for c in companies
        ],
        'sectors': sectors,
        'sp_sl20_count': sum(1 for c in companies if int(c.is_sp_sl20 or 0) == 1),
        'total_companies': len(companies),
    }


@router.post('/scan')
async def downloader_scan(
    config: DownloadScopeConfig,
    sync: bool = Query(default=False),
    only_new: bool = Query(default=False),
):
    _require_online()
    if sync:
        return await scan_filings_preview(config, only_new=only_new)
    scan_id = create_async_scan_job(config, only_new=only_new)
    return {'scan_id': scan_id, 'state': get_scan_job_state(scan_id)}


@router.get('/scan/{scan_id}')
async def downloader_scan_status(scan_id: str):
    state = get_scan_job_state(scan_id)
    if state is None:
        raise HTTPException(status_code=404, detail='Scan job not found')
    return state


@router.post('/preview')
async def downloader_preview(
    config: DownloadScopeConfig,
    only_new: bool = Query(default=False),
):
    _require_online()
    return await scan_filings_preview(config, only_new=only_new)


@router.get('/jobs')
async def downloader_list_jobs():
    def _load():
        jobs = list_download_jobs(25)
        return {
            'jobs': [j.model_dump() for j in jobs],
            'legacy_queue': get_queue_counts(),
            'downloaded_files_count': len(list_downloaded_files()),
            'pipeline_counts': compute_pipeline_reconciliation(),
        }
    return await asyncio.to_thread(_load)


@router.post('/jobs')
async def downloader_create_job(req: DownloadJobCreateRequest):
    _require_online()
    if not req.items:
        raise HTTPException(status_code=400, detail='Select at least one filing to download')
    job = start_download_job_async(req)
    detail = await asyncio.to_thread(build_job_detail, job.id)
    return {'success': True, 'job': job.model_dump(), 'detail': detail}


@router.post('/start')
async def downloader_start_job(req: DownloadJobCreateRequest):
    return await downloader_create_job(req)


@router.get('/jobs/{job_id}/stream')
async def downloader_job_stream(job_id: str):
    if build_job_detail(job_id) is None:
        raise HTTPException(status_code=404, detail='Download job not found')

    async def event_gen():
        while True:
            detail = build_job_detail(job_id)
            if detail is None:
                break
            yield f'data: {json.dumps(detail)}\n\n'
            status = detail['job']['status']
            if status in ('completed', 'completed_with_errors', 'cancelled', 'paused'):
                break
            await asyncio.sleep(0.75)

    return StreamingResponse(event_gen(), media_type='text/event-stream')


@router.get('/jobs/{job_id}')
async def downloader_job_detail(job_id: str):
    detail = await asyncio.to_thread(build_job_detail, job_id)
    if detail is None:
        raise HTTPException(status_code=404, detail='Download job not found')
    return detail


@router.post('/jobs/{job_id}/pause')
async def downloader_pause_job(job_id: str):
    job = pause_download_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail='Download job not found')
    detail = await asyncio.to_thread(build_job_detail, job_id)
    return {'success': True, 'detail': detail}


@router.post('/jobs/{job_id}/resume')
async def downloader_resume_job(job_id: str):
    _require_online()
    job = resume_download_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail='Download job not found')
    detail = await asyncio.to_thread(build_job_detail, job_id)
    return {'success': True, 'detail': detail}


@router.post('/jobs/{job_id}/cancel')
async def downloader_cancel_job(job_id: str):
    job = cancel_download_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail='Download job not found')
    detail = await asyncio.to_thread(build_job_detail, job_id)
    return {'success': True, 'detail': detail}


@router.post('/jobs/{job_id}/retry')
async def downloader_retry_job(
    job_id: str,
    include_upstream_blocked: bool = Query(default=False),
):
    _require_online()
    job = retry_failed_download_job(
        job_id,
        auto_resume=True,
        include_upstream_blocked=include_upstream_blocked,
    )
    if job is None:
        raise HTTPException(status_code=404, detail='Download job not found')
    detail = await asyncio.to_thread(build_job_detail, job_id)
    return {'success': True, 'detail': detail}


@router.get('/presets')
async def downloader_list_presets():
    return {'presets': [p.model_dump() for p in list_download_presets()]}


@router.post('/presets')
async def downloader_save_preset(req: DownloadPresetCreateRequest):
    preset = save_download_preset(req.name, req.config)
    return {'success': True, 'preset': preset.model_dump()}


@router.delete('/presets/{preset_id}')
async def downloader_delete_preset(preset_id: str):
    ok = delete_download_preset(preset_id)
    if not ok:
        raise HTTPException(status_code=404, detail='Preset not found')
    return {'success': True}


@router.post('/presets/{preset_id}/check-new')
async def downloader_check_preset_new(preset_id: str):
    _require_online()
    preset = get_download_preset(preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail='Preset not found')
    return await scan_filings_preview(preset.config, only_new=True)


@router.post('/presets/{preset_id}/run')
async def downloader_run_preset(preset_id: str):
    preset = get_download_preset(preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail='Preset not found')
    preview = await scan_filings_preview(preset.config, only_new=True)
    items = preview.get('items', [])
    if not items:
        return {'success': True, 'started': False, 'message': 'No new filings to download for this preset', 'preview': preview}
    req = DownloadJobCreateRequest(
        mode=preset.config.action_mode,
        throttle_ms=preset.config.throttle_ms,
        preset_id=preset.id,
        items=items,
    )
    job = start_download_job_async(req)
    detail = await asyncio.to_thread(build_job_detail, job.id)
    return {'success': True, 'started': True, 'job': job.model_dump(), 'detail': detail}


@router.post('/open-folder')
async def downloader_open_folder(req: OpenFolderRequest):
    try:
        opened = open_download_folder(path_str=req.path, symbol=req.symbol)
        return {'success': True, 'opened_path': opened}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post('/export-copy')
async def downloader_export_copy(req: ExportCopyRequest):
    return await asyncio.to_thread(
        export_items_to_folder,
        target_dir=req.target_dir,
        job_id=req.job_id,
        item_ids=req.item_ids,
    )


@router.get('/jobs/{job_id}/export-zip')
async def downloader_export_zip(job_id: str):
    data = await asyncio.to_thread(build_job_zip_bytes, job_id)
    return Response(
        content=data,
        media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="cse_reports_{job_id[:8]}.zip"'},
    )


@router.get('/files')
async def downloader_list_files(symbol: Optional[str] = Query(default=None)):
    files = await asyncio.to_thread(list_downloaded_files, symbol)
    return {'files': [f.model_dump() for f in files], 'count': len(files)}


@router.get('/files/export-zip')
async def downloader_export_library_zip(symbol: Optional[str] = Query(default=None)):
    data = await asyncio.to_thread(build_library_zip_bytes, symbol)
    return Response(
        content=data,
        media_type='application/zip',
        headers={'Content-Disposition': 'attachment; filename="cse_downloaded_library.zip"'},
    )


@router.get('/library-tree')
async def downloader_library_tree():
    return await asyncio.to_thread(get_library_tree)


@router.post('/library/open-file')
async def downloader_open_library_file(req: OpenFolderRequest):
    if not req.path:
        raise HTTPException(status_code=400, detail='File path required')
    try:
        opened = open_library_file(req.path)
        return {'success': True, 'opened_path': opened}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post('/library/reorganize-plan')
async def downloader_reorganize_plan(background: bool = Query(default=False)):
    def _do_plan():
        entries = build_reorganization_plan()
        return {
            'entries': [e.model_dump() for e in entries],
            'summary': {
                'total_scanned': len(entries),
                'to_move': sum(1 for e in entries if e.action == 'move'),
                'to_deduplicate': sum(1 for e in entries if e.action == 'deduplicate'),
                'conflicts': sum(1 for e in entries if e.action == 'rename_conflict'),
                'already_organized': sum(1 for e in entries if e.action == 'keep'),
                'unidentified': [e.current_name for e in entries if e.action == 'unidentified'],
            },
            'message': f'Scanned {len(entries)} PDF(s) for reorganization dry run.',
        }

    if background:
        started, job = start_ops_job(
            'library_reorg_plan',
            'Reorganize Library (Dry Run)',
            _do_plan,
            stage='Scanning local PDFs',
            source_hub='downloader',
            job_type='library_reorg',
        )
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'library_reorg_plan', 'job': job})
    return await asyncio.to_thread(_do_plan)


@router.post('/library/reorganize-apply')
async def downloader_reorganize_apply(background: bool = Query(default=False)):
    def _do_apply():
        res = apply_reorganization_plan()
        return {**res, 'message': f"Library organized: {res.get('moved', 0)} moved, {res.get('deduplicated', 0)} deduplicated."}

    if background:
        started, job = start_ops_job(
            'library_reorg_apply',
            'Apply Library Reorganization',
            _do_apply,
            stage='Backing up DB & organizing PDFs',
            source_hub='downloader',
            job_type='library_reorg',
        )
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'library_reorg_apply', 'job': job})
    return await asyncio.to_thread(apply_reorganization_plan)


@router.get('/legacy-queue')
async def downloader_legacy_queue():
    return get_queue_counts()


@router.post('/legacy-queue/clear')
async def downloader_clear_legacy_queue(req: ClearLegacyQueueRequest):
    if not req.confirm:
        raise HTTPException(status_code=400, detail='Confirmation required to clear legacy backfill queue')
    deleted = clear_legacy_queue()
    return {'success': True, 'deleted': deleted, 'counts': get_queue_counts()}


class FetchExtractSymbolRequest(BaseModel):
    symbol: str


@router.post('/fetch-extract-symbol')
async def downloader_fetch_extract_symbol(req: FetchExtractSymbolRequest, background: bool = Query(default=False)):
    _require_online()
    sym = req.symbol.strip().upper()
    if background:
        job_key = f'fetch_symbol:{sym}'
        started, job = start_ops_job(
            job_key,
            f'Fetch & Extract {sym}',
            lambda: fetch_and_extract_latest_for_symbol(sym),
            is_async_fn=True,
            stage=f'Downloading latest filing for {sym}',
            source_hub='downloader',
            job_type='fetch_symbol',
            current_symbol=sym,
        )
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job})
    try:
        return await fetch_and_extract_latest_for_symbol(sym)
    except OfflineModeError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=404, detail=str(err))


class LocalExtractRequest(BaseModel):
    mode: str = 'pending_and_review'
    symbols: Optional[list[str]] = None
    auto_recompute: bool = True
    overwrite_ai: bool = False


@router.post('/extract-local')
async def downloader_extract_local(req: LocalExtractRequest):
    """Run standalone 0-API local Python deterministic extraction (works in offline mode)."""
    from ..services.local_reextract import start_local_reextract_async
    valid_modes = {'pending_and_review', 'backfill_missing_fields', 'force_all'}
    mode = req.mode if req.mode in valid_modes else 'pending_and_review'
    status = start_local_reextract_async(
        mode=mode,  # type: ignore[arg-type]
        symbols=req.symbols,
        auto_recompute=req.auto_recompute,
        overwrite_ai=req.overwrite_ai,
    )
    return {'success': True, 'status': status}


@router.get('/extract-local/status')
async def downloader_extract_local_status():
    from ..services.local_reextract import get_local_reextract_status
    return get_local_reextract_status()


@router.post('/extract-local/pause')
async def downloader_extract_local_pause():
    from ..services.local_reextract import pause_local_reextract
    return {'success': True, 'status': pause_local_reextract()}


@router.post('/extract-local/resume')
async def downloader_extract_local_resume():
    from ..services.local_reextract import resume_local_reextract
    return {'success': True, 'status': resume_local_reextract()}


@router.post('/extract-local/stop')
async def downloader_extract_local_stop():
    from ..services.local_reextract import stop_local_reextract
    return {'success': True, 'status': stop_local_reextract()}
