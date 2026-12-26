"""FastAPI router exposing unified status polling for background operational jobs."""
from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from ..services.ops_jobs import cancel_pipeline_job, get_ops_job, get_ops_job_log, list_ops_jobs

router = APIRouter(prefix='/api/ops', tags=['ops'])


@router.get('/jobs')
def api_list_ops_jobs():
    return list_ops_jobs()


@router.get('/jobs/{job_key}/log')
def api_get_ops_job_log(job_key: str, errors_only: bool = Query(default=False)):
    data = get_ops_job_log(job_key, errors_only=errors_only)
    if data is None:
        return JSONResponse(status_code=404, content={'error': f'Unknown ops job: {job_key}'})
    return data


@router.get('/jobs/{job_key}')
def api_get_ops_job(job_key: str):
    snap = get_ops_job(job_key)
    if snap is not None:
        return snap
    # Fall back to unified pipeline job lookup (supports tier3_backfill, extract_unlinked, local_reextract, download:<id>)
    all_jobs = list_ops_jobs().get('pipeline_jobs') or []
    for pj in all_jobs:
        if pj.get('job_key') == job_key:
            return pj
    return JSONResponse(status_code=404, content={'error': f'Unknown ops job: {job_key}'})


@router.post('/jobs/{job_key}/cancel')
def api_cancel_ops_job(job_key: str):
    ok, msg = cancel_pipeline_job(job_key)
    if not ok:
        return JSONResponse(status_code=409, content={'success': False, 'message': msg})
    return {'success': True, 'message': msg}
