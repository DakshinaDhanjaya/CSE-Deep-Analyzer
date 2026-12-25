from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..db.connection import get_db
from ..services.macro_regime import (
    get_current_macro_regime,
    list_active_event_overlays,
    refresh_macro_regime_with_ai,
    reset_macro_regime_to_live,
    save_manual_macro_override,
    upsert_event_overlay,
)

router = APIRouter(prefix='/api/macro-regime')


class MacroOverrideRequest(BaseModel):
    factors: Dict[str, float] = Field(default_factory=dict)
    summary: Optional[str] = None
    regime_label: Optional[str] = None


class MacroEventOverlayRequest(BaseModel):
    id: str
    title: str
    category: str = 'political_stability'
    effective_from: str
    expires_at: str
    sectors: List[str] = Field(default_factory=list)
    symbols: List[str] = Field(default_factory=list)
    score_delta: float = 0.0
    confidence: float = 0.75
    source_url: str = ''
    verified: bool = False


@router.get('/current')
async def get_macro_regime_endpoint():
    return get_current_macro_regime()


@router.post('/refresh')
async def refresh_macro_regime_endpoint(force: bool = False):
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
async def list_macro_events_endpoint():
    items = list_active_event_overlays()
    return {'count': len(items), 'items': items}


@router.post('/events')
async def upsert_macro_event_endpoint(req: MacroEventOverlayRequest):
    saved = upsert_event_overlay(get_db(), req.model_dump())
    return {'ok': True, 'event': saved}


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
