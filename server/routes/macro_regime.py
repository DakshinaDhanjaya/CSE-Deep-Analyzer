import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from ..services.ops_jobs import start_ops_job
from ..db.connection import get_db
from ..services.macro_regime import (
    build_macro_reference_payload,
    delete_event_overlay,
    get_current_macro_regime,
    list_active_event_overlays,
    list_all_event_overlays,
    refresh_macro_regime_with_ai,
    reset_macro_regime_to_live,
    save_manual_macro_override,
    update_event_overlay,
    upsert_event_overlay,
)

router = APIRouter(prefix='/api/macro-regime')


class MacroOverrideRequest(BaseModel):
    factors: Dict[str, float] = Field(default_factory=dict)
    summary: Optional[str] = None
    regime_label: Optional[str] = None


class MacroEventOverlayRequest(BaseModel):
    id: Optional[str] = None
    title: str = Field(min_length=1, max_length=160)
    category: Optional[str] = None
    event_type: Optional[str] = None
    effective_from: str = Field(min_length=10, max_length=32)
    expires_at: str = Field(min_length=10, max_length=32)
    sectors: Optional[List[str]] = None
    affected_sectors: Optional[List[str]] = None
    symbols: List[str] = Field(default_factory=list)
    score_delta: Optional[float] = Field(default=None, ge=-10.0, le=10.0)
    impact_score: Optional[float] = Field(default=None, ge=-10.0, le=10.0)
    confidence: float = Field(default=0.75, ge=0.1, le=1.0)
    source_url: str = ''
    verified: bool = False
    is_active: bool = True
    notes: str = ''


class MacroEventOverlayPatchRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    category: Optional[str] = None
    event_type: Optional[str] = None
    effective_from: Optional[str] = Field(default=None, min_length=10, max_length=32)
    expires_at: Optional[str] = Field(default=None, min_length=10, max_length=32)
    sectors: Optional[List[str]] = None
    affected_sectors: Optional[List[str]] = None
    symbols: Optional[List[str]] = None
    score_delta: Optional[float] = Field(default=None, ge=-10.0, le=10.0)
    impact_score: Optional[float] = Field(default=None, ge=-10.0, le=10.0)
    confidence: Optional[float] = Field(default=None, ge=0.1, le=1.0)
    source_url: Optional[str] = None
    verified: Optional[bool] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


@router.get('/current')
async def get_macro_regime_endpoint():
    return get_current_macro_regime()


@router.post('/refresh')
async def refresh_macro_regime_endpoint(force: bool = False, background: bool = False):
    def _do_refresh():
        try:
            return refresh_macro_regime_with_ai(force=force)
        except Exception as exc:
            snap = get_current_macro_regime()
            return {
                'ai_available': False,
                'refreshed': False,
                'cached_today': False,
                'diagnostics': {
                    'gemini_keys_active': 0,
                    'provider_used': None,
                    'calls_succeeded': 0,
                    'calls_total': 4,
                    'model_used': None,
                    'evidence_items_fetched': 0,
                    'call_statuses': [],
                },
                'message': f'Macro refresh encountered an error ({str(exc)[:180]}); kept existing snapshot.',
                'snapshot': snap,
            }

    if background:
        key = 'macro_refresh_force' if force else 'macro_refresh'
        lbl = 'Safe Force Re-Fetch Macro' if force else 'Check Official Macro'
        started, job = start_ops_job(key, lbl, _do_refresh, stage='Fetching CBSL / IMF / Brent / SLTDA')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': key, 'job': job})

    return await asyncio.to_thread(_do_refresh)


@router.post('/override')
async def override_macro_regime_endpoint(req: MacroOverrideRequest):
    return save_manual_macro_override(
        req.factors,
        summary=req.summary,
        regime_label=req.regime_label,
    )


@router.post('/reset')
async def reset_macro_regime_endpoint():
    return reset_macro_regime_to_live()


@router.get('/events')
async def list_macro_events_endpoint(active_only: bool = False):
    if active_only:
        items = list_active_event_overlays()
        return {'count': len(items), 'active_count': len(items), 'items': items}
    all_items = list_all_event_overlays()
    active_count = sum(1 for x in all_items if x.get('status') == 'active')
    return {'count': len(all_items), 'active_count': active_count, 'items': all_items}


@router.post('/events')
async def upsert_macro_event_endpoint(req: MacroEventOverlayRequest):
    try:
        saved = upsert_event_overlay(get_db(), req.model_dump())
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})
    return {'ok': True, 'event': saved}


@router.patch('/events/{event_id}')
async def patch_macro_event_endpoint(event_id: str, req: MacroEventOverlayPatchRequest):
    try:
        updated = update_event_overlay(get_db(), event_id, req.model_dump(exclude_none=True))
    except ValueError as exc:
        return JSONResponse(status_code=400, content={'error': str(exc)})
    if updated is None:
        return JSONResponse(status_code=404, content={'error': f'Macro event {event_id!r} not found.'})
    return {'ok': True, 'event': updated}


@router.delete('/events/{event_id}')
async def delete_macro_event_endpoint(event_id: str):
    deleted = delete_event_overlay(get_db(), event_id)
    if not deleted:
        return JSONResponse(status_code=404, content={'error': f'Macro event {event_id!r} not found.'})
    return {'ok': True, 'deleted_id': event_id}


@router.get('/top10')
async def get_macro_top10_endpoint():
    snap = get_current_macro_regime()
    return snap.get('top10_macro') or {}


@router.get('/sectors')
async def get_macro_sectors_endpoint():
    snap = get_current_macro_regime()
    return {
        'macro_regime_version': snap.get('macro_regime_version', 'top10_v1'),
        'macro_coverage': snap.get('macro_coverage'),
        'degraded_sources': snap.get('degraded_sources', []),
        'sectors': snap.get('sector_macro_impacts', []),
    }


@router.get('/reference')
async def get_macro_reference_endpoint():
    return build_macro_reference_payload()
