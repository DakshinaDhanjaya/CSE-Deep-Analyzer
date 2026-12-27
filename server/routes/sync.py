"""FastAPI router for local SQLite -> Supabase Cloud Sync."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..services.cloud_access import (
    CloudAccessError,
    add_allowed_email,
    list_allowed_emails,
    remove_allowed_email,
    set_allowed_email_status,
)
from ..services.cloud_sync import get_sync_logs, get_sync_status, preview_sync, push_sync
from ..services.ops_jobs import start_ops_job

router = APIRouter(prefix='/api/sync', tags=['sync'])
cloud_access_router = APIRouter(prefix='/api/cloud', tags=['cloud-access'])


class AllowedEmailBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    email: str
    label: Optional[str] = Field(default='Invited')


class AllowedEmailStatusBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    status: str


class SyncRequestBody(BaseModel):
    model_config = ConfigDict(extra='ignore')
    scope: str = Field(default='all_pending')
    tickers: List[str] = Field(default_factory=list)
    tables: Optional[List[str]] = None
    verified_only: bool = True
    conflict_mode: str = Field(default='upsert')


@router.get('/status')
def api_sync_status():
    return get_sync_status()


@router.post('/preview')
def api_sync_preview(body: SyncRequestBody):
    try:
        return preview_sync(
            scope=body.scope,
            tickers=body.tickers,
            tables=body.tables,
            verified_only=body.verified_only,
            conflict_mode=body.conflict_mode,
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})


@router.post('/push')
def api_sync_push(body: SyncRequestBody, background: bool = False):
    if background:
        job_key = 'cloud_full_sync' if body.scope == 'full' else 'cloud_quick_sync'
        lbl = 'Full Cloud Sync' if body.scope == 'full' else 'Quick Sync (Verified Only)'
        started, job = start_ops_job(
            job_key,
            lbl,
            lambda: push_sync(
                scope=body.scope,
                tickers=body.tickers,
                tables=body.tables,
                verified_only=body.verified_only,
                conflict_mode=body.conflict_mode,
            ),
            stage='Pushing rows to Supabase',
        )
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job})

    try:
        return push_sync(
            scope=body.scope,
            tickers=body.tickers,
            tables=body.tables,
            verified_only=body.verified_only,
            conflict_mode=body.conflict_mode,
        )
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})


@router.get('/logs')
def api_sync_logs(
    limit: int = Query(default=100, ge=1, le=500),
    status: Optional[str] = Query(default=None),
    ticker: Optional[str] = Query(default=None),
):
    return {'items': get_sync_logs(limit=limit, status=status, ticker=ticker)}


@cloud_access_router.get('/allowed-emails')
def api_cloud_list_allowed_emails():
    try:
        items = list_allowed_emails()
        return {'items': items, 'count': len(items)}
    except CloudAccessError as exc:
        return JSONResponse(status_code=exc.status_code, content={'error': exc.message})


@cloud_access_router.post('/allowed-emails')
def api_cloud_add_allowed_email(body: AllowedEmailBody):
    try:
        item = add_allowed_email(body.email, body.label)
        return {'item': item}
    except CloudAccessError as exc:
        return JSONResponse(status_code=exc.status_code, content={'error': exc.message})


@cloud_access_router.patch('/allowed-emails/{email:path}/status')
def api_cloud_set_allowed_email_status(email: str, body: AllowedEmailStatusBody):
    try:
        item = set_allowed_email_status(email, body.status)
        return {'item': item}
    except CloudAccessError as exc:
        return JSONResponse(status_code=exc.status_code, content={'error': exc.message})


@cloud_access_router.delete('/allowed-emails/{email:path}')
def api_cloud_remove_allowed_email(email: str):
    try:
        res = remove_allowed_email(email)
        return res
    except CloudAccessError as exc:
        return JSONResponse(status_code=exc.status_code, content={'error': exc.message})
