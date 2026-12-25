"""FastAPI router for the unified Data & Sync Hub + Auto-Refresh Scheduler."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from ..services.sync_scheduler import (
    TASK_IDS,
    get_hub_status,
    run_task,
    stop_task,
    update_hub_config,
)

router = APIRouter(prefix='/api/sync-hub', tags=['sync-hub'])


@router.get('/status')
def api_hub_status():
    return get_hub_status()


@router.put('/config')
def api_hub_update_config(payload: Dict[str, Any] = Body(default_factory=dict)):
    update_hub_config(payload)
    return get_hub_status()


@router.post('/mute')
def api_hub_toggle_mute(payload: Dict[str, Any] = Body(default_factory=dict)):
    muted = bool(payload.get('muted', True))
    update_hub_config({'qual_muted': muted})
    return get_hub_status()


@router.post('/run/{task_id}')
def api_hub_run_task(task_id: str, background: bool = True):
    if task_id not in TASK_IDS:
        return JSONResponse(status_code=400, content={'error': f'Unknown task: {task_id}'})
    code, body = run_task(task_id, background=background)
    return JSONResponse(status_code=code, content=body)


@router.post('/stop/{task_id}')
def api_hub_stop_task(task_id: str):
    if task_id not in TASK_IDS:
        return JSONResponse(status_code=400, content={'error': f'Unknown task: {task_id}'})
    return stop_task(task_id)
