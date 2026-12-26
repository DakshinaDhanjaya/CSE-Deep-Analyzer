import asyncio
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from ..services.ops_jobs import start_ops_job
from ..db.settings import get_settings, save_settings
from ..models import StrictBase
from ..services.db_ops import backup_database
from ..services.error_logger import (
    clear_error_logs,
    export_error_logs,
    list_system_error_logs,
    resolve_error_log,
)
from ..services.system import PerformanceProfile, build_system_status

router = APIRouter(prefix='/api/system')


class SystemProfileUpdateRequest(StrictBase):
    performance_profile: PerformanceProfile


class OfflineModeUpdateRequest(StrictBase):
    offline_mode: bool


@router.get('/status')
async def system_status():
    settings = get_settings()
    return build_system_status(settings.performance_profile, offline_mode=settings.offline_mode).model_dump()


@router.put('/profile')
async def update_system_profile(body: SystemProfileUpdateRequest):
    updated = save_settings({'performance_profile': body.performance_profile})
    return build_system_status(updated.performance_profile, offline_mode=updated.offline_mode).model_dump()


@router.put('/offline')
async def update_offline_mode(body: OfflineModeUpdateRequest):
    updated = save_settings({'offline_mode': body.offline_mode})
    return build_system_status(updated.performance_profile, offline_mode=updated.offline_mode).model_dump()


@router.post('/backup')
async def system_backup(background: bool = False):
    def _do_backup():
        dest = backup_database()
        if dest is None:
            raise RuntimeError('Database file not found for backup')
        settings = get_settings()
        return {
            'success': True,
            'backup_path': dest,
            'message': f'Database backup created: {dest}',
            'status': build_system_status(settings.performance_profile, offline_mode=settings.offline_mode).model_dump(),
        }

    if background:
        started, job = start_ops_job('backup_db', 'Backup Database', _do_backup, stage='Copying SQLite WAL snapshot')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'backup_db', 'job': job})

    dest = await asyncio.to_thread(backup_database)
    if dest is None:
        raise HTTPException(status_code=404, detail='Database file not found for backup')
    settings = get_settings()
    return {
        'success': True,
        'backup_path': dest,
        'status': build_system_status(settings.performance_profile, offline_mode=settings.offline_mode).model_dump(),
    }


@router.get('/error-logs')
async def get_system_error_logs(
    source: Optional[str] = Query(default=None),
    error_type: Optional[str] = Query(default=None),
    ticker: Optional[str] = Query(default=None),
    unresolved_only: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=1000),
):
    return list_system_error_logs(
        source=source,
        error_type=error_type,
        ticker=ticker,
        unresolved_only=unresolved_only,
        limit=limit,
    )


@router.post('/error-logs/{log_id}/resolve')
async def mark_error_log_resolved(log_id: int):
    ok = resolve_error_log(log_id)
    if not ok:
        raise HTTPException(status_code=404, detail='Error log not found')
    return {'resolved': True, 'id': log_id}


@router.delete('/error-logs/clear')
async def clear_system_error_logs(resolved_only: bool = Query(default=True)):
    removed = clear_error_logs(resolved_only=resolved_only)
    return {'deleted': removed}


@router.get('/error-logs/export')
async def export_system_error_logs(
    format: str = Query(default='json'),
    source: Optional[str] = Query(default=None),
    error_type: Optional[str] = Query(default=None),
    ticker: Optional[str] = Query(default=None),
    unresolved_only: bool = Query(default=False),
):
    content = export_error_logs(
        fmt=format,
        source=source,
        error_type=error_type,
        ticker=ticker,
        unresolved_only=unresolved_only,
    )
    media = 'text/csv' if format.lower() == 'csv' else 'application/json'
    ext = 'csv' if format.lower() == 'csv' else 'json'
    return PlainTextResponse(
        content=content,
        media_type=media,
        headers={'Content-Disposition': f'attachment; filename="cse_error_logs.{ext}"'},
    )
