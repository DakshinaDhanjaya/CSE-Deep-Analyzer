from typing import Dict, Optional
from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..services.macro_regime import (
    get_current_macro_regime,
    refresh_macro_regime_with_ai,
    reset_macro_regime_to_live,
    save_manual_macro_override,
)

router = APIRouter(prefix='/api/macro-regime')


class MacroOverrideRequest(BaseModel):
    factors: Dict[str, float] = Field(default_factory=dict)
    summary: Optional[str] = None
    regime_label: Optional[str] = None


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
