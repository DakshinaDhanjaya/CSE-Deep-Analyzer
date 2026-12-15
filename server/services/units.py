import math
from typing import Any, Dict, List, Optional, Tuple
from ..models import CandidateCheckResult, UnitDetectionResult, UnitMultiplier
from .math_utils import js_round, to_fixed

MONETARY_FIELDS: Tuple[str, ...] = (
    'revenue',
    'net_profit',
    'total_assets',
    'total_liabilities',
    'total_equity',
    'operating_cash_flow',
    'cash_at_end',
    'current_assets',
    'current_liabilities',
    'long_term_debt',
    'interest_expense',
    'ebit',
    'retained_earnings',
    'gross_profit',
    'profit_attributable_to_parent',
    'results_from_operating_activities',
    'profit_before_tax',
    'investing_cash_flow',
    'financing_cash_flow',
    'capex',
    'free_cash_flow',
    'non_current_liabilities',
    'net_interest_income',
)


def unit_label_to_multiplier(label: Optional[str]) -> UnitMultiplier:
    if not label:
        return 1
    normalized = label.strip().lower()
    if 'mn' in normalized or 'million' in normalized:
        return 1000000
    if '000' in normalized or 'thousand' in normalized:
        return 1000
    return 1


def multiplier_to_unit_label(multiplier: Optional[int]) -> str:
    if multiplier == 1000000:
        return 'Rs. Mn'
    if multiplier == 1000:
        return "Rs. '000"
    return 'Rs.'


def snapshot_monetary_values(report: Dict[str, Any]) -> Dict[str, Optional[float]]:
    snap: Dict[str, Optional[float]] = {}
    for field in MONETARY_FIELDS:
        val = report.get(field)
        snap[field] = float(val) if isinstance(val, (int, float)) and math.isfinite(val) else None
    return snap


def scale_monetary_fields(report: Dict[str, Any], factor: float) -> Dict[str, Any]:
    if factor == 1:
        return dict(report)
    nxt = dict(report)
    for field in MONETARY_FIELDS:
        val = nxt.get(field)
        if isinstance(val, (int, float)) and math.isfinite(val):
            nxt[field] = val * factor
    return nxt


def detect_unit_multiplier(
    net_profit: Optional[float] = None,
    total_equity: Optional[float] = None,
    total_assets: Optional[float] = None,
    eps: Optional[float] = None,
    shares_outstanding: Optional[float] = None,
    quantity_issued: Optional[float] = None,
    market_cap: Optional[float] = None,
    last_price: Optional[float] = None,
    period: Optional[str] = None,
) -> UnitDetectionResult:
    if shares_outstanding and shares_outstanding > 0:
        ref_shares: Optional[float] = shares_outstanding
    elif quantity_issued and quantity_issued > 0:
        ref_shares = quantity_issued
    elif market_cap and market_cap > 0 and last_price and last_price > 0:
        ref_shares = market_cap / last_price
    else:
        ref_shares = None

    if market_cap and market_cap > 0:
        ref_market_cap: Optional[float] = market_cap
    elif ref_shares and last_price and last_price > 0:
        ref_market_cap = ref_shares * last_price
    else:
        ref_market_cap = None

    if (eps is None or eps == 0) and ref_shares is None and ref_market_cap is None:
        return UnitDetectionResult(
            status='legacy_unverified',
            multiplier=None,
            confidence='low',
            source='legacy_unverified',
            reason='Missing EPS and market cap / shares reference',
            candidates=[],
        )

    if (
        eps is None
        or eps == 0
        or net_profit is None
        or net_profit == 0
        or ref_shares is None
        or ref_shares <= 0
    ):
        return UnitDetectionResult(
            status='ambiguous',
            multiplier=None,
            confidence='low',
            source='legacy_unverified',
            reason='Missing EPS, net profit, or reference share count for share-implied check',
            candidates=[],
        )

    roa = net_profit / total_assets if total_assets is not None and total_assets > 0 else None
    roa_pct = to_fixed(roa * 100.0, 2) if roa is not None else None

    candidates_list: List[UnitMultiplier] = [1, 1000, 1000000]
    checked: List[CandidateCheckResult] = []

    for m in candidates_list:
        failure_reasons: List[str] = []
        implied_shares = (net_profit * m) / eps
        shares_diff_pct = (
            abs(implied_shares - ref_shares) / ref_shares if implied_shares > 0 else math.inf
        )

        if not math.isfinite(shares_diff_pct) or shares_diff_pct > 0.15:
            failure_reasons.append(
                f'implied_shares({js_round(implied_shares)}) differs {shares_diff_pct * 100:.1f}% from ref({js_round(ref_shares)})'
            )

        pb: Optional[float] = None
        if total_equity is not None and total_equity > 0 and ref_market_cap is not None and ref_market_cap > 0:
            pb = ref_market_cap / (total_equity * m)
            if pb < 0.05 or pb > 30:
                failure_reasons.append(f'pb({pb:.2f}) outside [0.05, 30]')

        if roa is not None and (roa < -0.5 or roa > 0.5):
            failure_reasons.append(f'roa({roa * 100:.1f}%) outside [-50%, 50%]')

        checked.append(
            CandidateCheckResult(
                multiplier=m,
                passed=len(failure_reasons) == 0,
                implied_shares=js_round(implied_shares) if math.isfinite(implied_shares) else None,
                reference_shares=js_round(ref_shares),
                shares_diff_pct=to_fixed(shares_diff_pct * 100.0, 2)
                if math.isfinite(shares_diff_pct)
                else None,
                pb=to_fixed(pb, 3) if pb is not None else None,
                roa_pct=roa_pct,
                failure_reasons=failure_reasons,
            )
        )

    passing = [c for c in checked if c.passed]
    if len(passing) == 1:
        p = passing[0]
        pct = p.shares_diff_pct
        pct_str = str(int(pct)) if pct is not None and pct == int(pct) else str(pct)
        return UnitDetectionResult(
            status='detected',
            multiplier=p.multiplier,
            confidence='high',
            source='auto',
            reason=f'Unambiguous match for x{p.multiplier} ({pct_str}% share variance)',
            candidates=checked,
        )

    return UnitDetectionResult(
        status='ambiguous',
        multiplier=None,
        confidence='low',
        source='legacy_unverified',
        reason=(
            'No candidate multiplier [1, 1000, 1000000] passed all sanity checks'
            if len(passing) == 0
            else f"Multiple candidates ({', '.join(str(p.multiplier) for p in passing)}) passed"
        ),
        candidates=checked,
    )
