from fastapi import APIRouter
from fastapi.responses import JSONResponse
from ..db.settings import get_settings, save_settings
from ..models import SettingsUpdateRequest
from ..services.recompute import recompute_all_scores

router = APIRouter(prefix='/api/settings')


@router.get('')
async def read_settings():
    return get_settings().model_dump()


_SCORING_SETTING_KEYS = {
    'risk_free_rate',
    'market_risk_premium',
    'transaction_cost_pct',
    'pillar_weights',
    'min_pillar_metrics',
    'shrinkage_full_coverage',
    'stale_filing_warn_days',
    'stale_filing_cap_days',
    'tv_divergence_threshold_pct',
}


@router.put('')
@router.post('')
async def update_settings(body: SettingsUpdateRequest):
    payload = body.model_dump(exclude_none=True)
    if body.pillar_weights is not None:
        total_w = (
            body.pillar_weights.valuation
            + body.pillar_weights.quality
            + body.pillar_weights.growth
            + body.pillar_weights.momentum
        )
        if total_w <= 0:
            return JSONResponse(
                status_code=400,
                content={'error': 'Composite pillar weights sum must be greater than 0.'},
            )
        payload['pillar_weights']['liquidity'] = 0

    updated = save_settings(payload)
    if any(k in _SCORING_SETTING_KEYS for k in payload):
        recompute_all_scores()
    return updated.model_dump()
