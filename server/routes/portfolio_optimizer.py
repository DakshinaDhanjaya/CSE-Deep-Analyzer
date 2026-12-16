import json
from typing import Any, Dict, List, Literal, Optional, Tuple
import requests
from fastapi import APIRouter
from pydantic import BaseModel, Field
from ..db.settings import get_settings
from ..extraction.key_pool import record_key_error, record_key_success, select_ordered_keys
from ..services.portfolio_optimizer import OptimizerMode, RiskProfile, optimize_portfolio

router = APIRouter(prefix='/api/portfolio-optimizer')


class CurrentHoldingInput(BaseModel):
    symbol: str
    quantity: Optional[float] = None
    avg_cost: Optional[float] = None
    value_lkr: Optional[float] = None


class PortfolioAnalyzeRequest(BaseModel):
    risk_profile: RiskProfile = 'balanced'
    mode: OptimizerMode = 'new_portfolio'
    investment_capital_lkr: float = Field(default=1_000_000.0, gt=0)
    new_capital_lkr: Optional[float] = None
    monthly_sip_lkr: float = Field(default=0.0, ge=0)
    horizon_years: float = Field(default=3.0, ge=0.5, le=15.0)
    risk_free_rate_pct: Optional[float] = Field(default=None, ge=0.0, le=40.0)
    max_sector_weight: Optional[float] = Field(default=None, ge=0.10, le=0.80)
    max_stock_weight: Optional[float] = Field(default=None, ge=0.05, le=0.50)
    target_holdings_count: Optional[int] = Field(default=None, ge=3, le=20)
    min_safety_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    exclude_illiquid: Optional[bool] = None
    min_confidence: Optional[Literal['Low', 'Medium', 'High']] = None
    current_holdings: List[CurrentHoldingInput] = Field(default_factory=list)
    use_saved_portfolio: bool = False
    include_cse_fees: bool = True
    fee_rate_pct: float = Field(default=1.12, ge=0.0, le=10.0)
    enable_macro_overlay: bool = True
    macro_override_factors: Optional[Dict[str, float]] = None
    dividend_wht_pct: float = Field(default=15.0, ge=0.0, le=50.0)
    reinvest_dividends: bool = True
    expected_inflation_pct: float = Field(default=5.5, ge=0.0, le=40.0)
    strict_buy_only: Optional[bool] = None


class PortfolioAiReviewRequest(BaseModel):
    analysis: Dict[str, Any]


def _extract_json_block(text: str) -> Dict[str, Any]:
    cleaned = (text or '').strip()
    if cleaned.startswith('```'):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        cleaned = '\n'.join(lines).strip()
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError('AI response was not a JSON object')
    return parsed


def _invoke_key_for_review(key_row: Dict[str, Any], prompt: str) -> Tuple[Dict[str, Any], int, Dict[str, Any]]:
    provider = str(key_row.get('provider') or 'gemini').lower()
    api_key = str(key_row.get('api_key') or '')
    model = str(key_row.get('model') or '')
    if provider == 'gemini':
        endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
        resp = requests.post(
            endpoint,
            headers={'x-goog-api-key': api_key, 'Content-Type': 'application/json'},
            json={
                'contents': [{'parts': [{'text': prompt}]}],
                'generationConfig': {
                    'responseMimeType': 'application/json',
                    'temperature': 0.2,
                    'maxOutputTokens': 2048,
                },
            },
            timeout=45,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f'HTTP {resp.status_code}: {resp.text[:240]}')
        data = resp.json()
        text = data['candidates'][0]['content']['parts'][0]['text']
        tokens = int((data.get('usageMetadata') or {}).get('totalTokenCount') or 0)
        return _extract_json_block(text), tokens, dict(resp.headers)

    if provider == 'groq':
        url = 'https://api.groq.com/openai/v1/chat/completions'
    else:
        url = 'https://openrouter.ai/api/v1/chat/completions'

    resp = requests.post(
        url,
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
        json={
            'model': model,
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': 0.2,
            'max_tokens': 2048,
            'response_format': {'type': 'json_object'},
        },
        timeout=45,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f'HTTP {resp.status_code}: {resp.text[:240]}')
    data = resp.json()
    text = data['choices'][0]['message']['content']
    tokens = int((data.get('usage') or {}).get('total_tokens') or 0)
    return _extract_json_block(text), tokens, dict(resp.headers)


@router.post('/analyze')
async def analyze_portfolio_endpoint(req: PortfolioAnalyzeRequest):
    eff_rf_pct = (
        float(req.risk_free_rate_pct)
        if req.risk_free_rate_pct is not None
        else round(float(get_settings().risk_free_rate) * 100.0, 2)
    )
    return optimize_portfolio(
        risk_profile=req.risk_profile,
        mode=req.mode,
        investment_capital_lkr=req.investment_capital_lkr,
        new_capital_lkr=req.new_capital_lkr,
        monthly_sip_lkr=req.monthly_sip_lkr,
        horizon_years=req.horizon_years,
        risk_free_rate_pct=eff_rf_pct,
        max_sector_weight=req.max_sector_weight,
        max_stock_weight=req.max_stock_weight,
        target_holdings_count=req.target_holdings_count,
        min_safety_score=req.min_safety_score,
        exclude_illiquid=req.exclude_illiquid,
        min_confidence=req.min_confidence,
        current_holdings=[h.model_dump() for h in req.current_holdings],
        use_saved_portfolio=req.use_saved_portfolio,
        include_cse_fees=req.include_cse_fees,
        fee_rate_pct=req.fee_rate_pct,
        enable_macro_overlay=req.enable_macro_overlay,
        macro_override_factors=req.macro_override_factors,
        dividend_wht_pct=req.dividend_wht_pct,
        reinvest_dividends=req.reinvest_dividends,
        expected_inflation_pct=req.expected_inflation_pct,
        strict_buy_only=req.strict_buy_only,
    )


@router.post('/ai-review')
async def ai_review_portfolio_endpoint(req: PortfolioAiReviewRequest):
    keys = select_ordered_keys(is_image_only=False)
    if not keys:
        return {
            'available': False,
            'message': 'No active AI API key configured in AI Key Pool. Add a Gemini, Groq, or OpenRouter key in Data Coverage / System to enable AI Strategy Reviews.',
            'review': None,
        }

    analysis = req.analysis or {}
    compact_payload = {
        'mode': analysis.get('mode'),
        'risk_profile': analysis.get('risk_profile'),
        'capital': analysis.get('capital'),
        'current_metrics': analysis.get('current_metrics'),
        'proposed_metrics': analysis.get('proposed_metrics'),
        'allocations': [
            {
                'symbol': a.get('symbol'),
                'sector': a.get('sector'),
                'action': a.get('action'),
                'current_weight_pct': a.get('current_weight_pct'),
                'target_weight_pct': a.get('target_weight_pct'),
                'action_lkr': a.get('action_lkr'),
                'rating': a.get('rating'),
                'safety_grade': a.get('safety_grade'),
                'mos_pct': a.get('mos_pct'),
                'div_yield_pct': a.get('div_yield_pct'),
                'expected_annual_return_pct': a.get('expected_annual_return_pct'),
            }
            for a in (analysis.get('allocations') or [])[:15]
        ],
        'forecast': {
            'horizon_years': (analysis.get('forecast') or {}).get('horizon_years'),
            'terminal_values': (analysis.get('forecast') or {}).get('terminal_values'),
            'terminal_cagr_pct': (analysis.get('forecast') or {}).get('terminal_cagr_pct'),
            'prob_beat_rf_pct': (analysis.get('forecast') or {}).get('prob_beat_rf_pct'),
        },
    }

    prompt = (
        'You are an institutional Sri Lankan Colombo Stock Exchange (CSE) portfolio strategist.\n'
        'Review ONLY the following structured quantitative portfolio optimization output and return a strict JSON object with keys:\n'
        '{\n'
        '  "executive_summary": "2-3 sentences summarizing diversification, safety, and return outlook",\n'
        '  "sector_rationale": "2-3 sentences explaining the sector weights and CSE macro fit",\n'
        '  "risk_warnings": ["concise risk warning 1", "concise risk warning 2", "concise risk warning 3"],\n'
        '  "execution_plan_tranches": ["Tranche 1 action", "Tranche 2 action", "Tranche 3 monitoring rule"]\n'
        '}\n'
        f'Data:\n{json.dumps(compact_payload, ensure_ascii=False)}'
    )

    last_err = ''
    for key_row in keys[:4]:
        key_id = int(key_row['id'])
        try:
            review_obj, tokens, headers = _invoke_key_for_review(key_row, prompt)
            record_key_success(key_id, tokens_used=tokens, headers=headers)
            return {
                'available': True,
                'provider_model': f"{key_row.get('provider')}:{key_row.get('model')}",
                'message': 'AI Strategy Review generated',
                'review': {
                    'executive_summary': str(review_obj.get('executive_summary') or ''),
                    'sector_rationale': str(review_obj.get('sector_rationale') or ''),
                    'risk_warnings': list(review_obj.get('risk_warnings') or []),
                    'execution_plan_tranches': list(review_obj.get('execution_plan_tranches') or []),
                },
            }
        except Exception as exc:
            last_err = str(exc)
            record_key_error(key_id, None, last_err)
            continue

    return {
        'available': False,
        'message': f'AI Strategy Review unavailable right now ({last_err[:160]}). Quantitative results remain valid.',
        'review': None,
    }
