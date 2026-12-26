"""FastAPI router exposing unified status polling for background operational jobs."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..services.ops_jobs import get_ops_job, list_ops_jobs

router = APIRouter(prefix='/api/ops', tags=['ops'])


@router.get('/jobs')
def api_list_ops_jobs():
    return list_ops_jobs()


@router.get('/jobs/{job_key}')
def api_get_ops_job(job_key: str):
    snap = get_ops_job(job_key)
    if snap is None:
        return JSONResponse(status_code=404, content={'error': f'Unknown ops job: {job_key}'})
    return snap
