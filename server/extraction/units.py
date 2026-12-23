import re
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple
import pymupdf
from ..models import UnitDetectionResult, UnitMultiplier
from ..services.units import detect_unit_multiplier, multiplier_to_unit_label

THOUSANDS_RE = re.compile(
    r"(sri\s+lanka\s+rupees\s+thousands|rupees\s+in\s+thousands|rupees\s+thousands|"
    r"(?:rs|lkr)\s*[.,]?\s*'?\s*000s?|rs\.?\s*\(\s*'?000'?s?\s*\)|"
    r"\(\s*'?000'?s?\s*\)|in\s+thousands)",
    re.IGNORECASE,
)
MILLIONS_RE = re.compile(
    r"(sri\s+lanka\s+rupees\s+millions|rupees\s+in\s+millions|rupees\s+millions|"
    r"(?:rs|lkr)\s*[.,]?\s*'?\s*mn\b|(?:rs|lkr)\.?\s*\(\s*'?\s*(?:mn|m|million|millions)\s*\)|"
    r"(?:rs|lkr)\.?\s*'?\s*m\b|(?:rs|lkr)\.?\s+millions?\b|in\s+millions?\b)",
    re.IGNORECASE,
)
RUPEES_BASE_RE = re.compile(
    r"(all\s+amounts\s+(?:are\s+)?in\s+(?:sri\s+lanka\s+)?rupees|in\s+(?:sri\s+lanka\s+)?rupees\b|\bin\s+rs\.?\b)",
    re.IGNORECASE,
)
BARE_RUPEES_COL_RE = re.compile(
    r"(?:^|[\s|])(rs\.?|lkr)(?=\s|$|\|)(?!\s*(?:[\',.]?\s*000|mn\b|million|bn\b|billion|m\b))",
    re.IGNORECASE,
)


def _normalize_unit_text(text: str) -> str:
    return (
        text.replace('\u2018', "'")
        .replace('\u2019', "'")
        .replace('\u2032', "'")
        .replace('`', "'")
        .replace('\u00b4', "'")
    )


def parse_header_unit(text: str) -> Tuple[Optional[UnitMultiplier], Optional[str]]:
    if not text:
        return None, None
    normalized = _normalize_unit_text(text)
    m_mn = MILLIONS_RE.search(normalized)
    if m_mn:
        return 1000000, m_mn.group(0)
    m_th = THOUSANDS_RE.search(normalized)
    if m_th:
        return 1000, m_th.group(0)
    m_base = RUPEES_BASE_RE.search(normalized)
    if m_base:
        return 1, m_base.group(0)
    bare_hits = BARE_RUPEES_COL_RE.findall(normalized)
    if len(bare_hits) >= 2:
        return 1, bare_hits[0]
    return None, None


def detect_pdf_header_unit(
    pdf_path: str,
    page_indices: List[int],
    statement_pages: Optional[Dict[str, List[int]]] = None,
) -> Tuple[Optional[UnitMultiplier], Optional[str]]:
    doc = pymupdf.open(pdf_path)
    try:
        counts: Dict[UnitMultiplier, int] = {}
        first_match: Dict[UnitMultiplier, str] = {}
        page_unit_map: Dict[int, Tuple[UnitMultiplier, str]] = {}

        for idx in page_indices:
            if idx < 1 or idx > len(doc):
                continue
            page = doc[idx - 1]
            pr = page.rect
            top_clip = pymupdf.Rect(pr.x0, pr.y0, pr.x1, pr.y0 + pr.height * 0.28)
            top_txt = page.get_text('text', clip=top_clip) or ''
            mult, raw = parse_header_unit(top_txt)
            if mult is None:
                full_txt = page.get_text('text') or ''
                mult, raw = parse_header_unit(full_txt)
            if mult is not None:
                lbl = raw or multiplier_to_unit_label(mult)
                counts[mult] = counts.get(mult, 0) + 1
                first_match.setdefault(mult, lbl)
                page_unit_map[idx] = (mult, lbl)

        if statement_pages and page_unit_map:
            stmt_votes: Dict[UnitMultiplier, int] = {}
            for _, p_list in statement_pages.items():
                stmt_mults = [page_unit_map[p][0] for p in p_list if p in page_unit_map]
                if stmt_mults:
                    dom = max(set(stmt_mults), key=stmt_mults.count)
                    stmt_votes[dom] = stmt_votes.get(dom, 0) + 1
            if stmt_votes:
                best_stmt_mult = max(stmt_votes.items(), key=lambda kv: kv[1])[0]
                return best_stmt_mult, first_match[best_stmt_mult]

        if not counts:
            return None, None
        best_mult = max(counts.items(), key=lambda kv: kv[1])[0]
        return best_mult, first_match[best_mult]
    finally:
        doc.close()


def _eps_share_scale_candidates(
    net_profit: Optional[float],
    eps: Optional[float],
    shares_ref: Optional[float],
) -> List[UnitMultiplier]:
    if net_profit is None or eps is None or shares_ref is None:
        return []
    if abs(net_profit) <= 0.0 or abs(eps) <= 0.005 or shares_ref <= 0.0:
        return []
    passed: List[UnitMultiplier] = []
    for scale in (1, 1000, 1000000):
        implied_shares = abs(float(net_profit) * float(scale)) / abs(float(eps))
        ratio = implied_shares / float(shares_ref)
        if 0.15 <= ratio <= 6.0:
            passed.append(scale)
    return passed


def _prior_assets_scale_candidates(
    total_assets: Optional[float],
    prior_total_assets: Optional[float],
) -> List[UnitMultiplier]:
    if total_assets is None or prior_total_assets is None:
        return []
    if total_assets <= 0.0 or prior_total_assets <= 0.0:
        return []
    passed: List[UnitMultiplier] = []
    for scale in (1, 1000, 1000000):
        ratio = (float(total_assets) * float(scale)) / float(prior_total_assets)
        if 0.1 <= ratio <= 10.0:
            passed.append(scale)
    return passed


def _pb_scale_candidates(
    total_equity: Optional[float],
    market_cap: Optional[float],
) -> List[UnitMultiplier]:
    if total_equity is None or market_cap is None:
        return []
    if total_equity <= 0.0 or market_cap <= 0.0:
        return []
    passed: List[UnitMultiplier] = []
    for scale in (1, 1000, 1000000):
        pb = float(market_cap) / (float(total_equity) * float(scale))
        if 0.05 <= pb <= 30.0:
            passed.append(scale)
    return passed


def auto_score_unit_candidates(
    *,
    net_profit: Optional[float] = None,
    total_equity: Optional[float] = None,
    total_assets: Optional[float] = None,
    eps: Optional[float] = None,
    shares_ref: Optional[float] = None,
    market_cap: Optional[float] = None,
    prior_total_assets: Optional[float] = None,
    prior_total_equity: Optional[float] = None,
) -> Tuple[Optional[UnitMultiplier], Dict[UnitMultiplier, int]]:
    """Score unit multipliers (1, 1000, 1000000) against prior verified reports and EPS*shares bounds."""
    scores: Dict[UnitMultiplier, int] = {1: 0, 1000: 0, 1000000: 0}
    eps_scales = _eps_share_scale_candidates(net_profit, eps, shares_ref)
    for s in eps_scales:
        scores[s] += 3
    asset_scales = _prior_assets_scale_candidates(total_assets, prior_total_assets)
    for s in asset_scales:
        scores[s] += 3
    eq_scales = _prior_assets_scale_candidates(total_equity, prior_total_equity)
    for s in eq_scales:
        scores[s] += 2
    pb_scales = _pb_scale_candidates(total_equity, market_cap)
    for s in pb_scales:
        scores[s] += 2
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if ranked[0][1] >= 3 and ranked[0][1] > ranked[1][1]:
        return ranked[0][0], scores
    return None, scores


def verify_units_with_anchors(
    header_multiplier: Optional[UnitMultiplier],
    header_label: Optional[str],
    net_profit: Optional[float],
    total_equity: Optional[float],
    total_assets: Optional[float],
    eps: Optional[float],
    shares_outstanding: Optional[float] = None,
    quantity_issued: Optional[float] = None,
    market_cap: Optional[float] = None,
    last_price: Optional[float] = None,
    prior_total_assets: Optional[float] = None,
) -> Tuple[Optional[UnitMultiplier], str, UnitDetectionResult, bool]:
    anchor = detect_unit_multiplier(
        net_profit=net_profit,
        total_equity=total_equity,
        total_assets=total_assets,
        eps=eps,
        shares_outstanding=shares_outstanding,
        quantity_issued=quantity_issued,
        market_cap=market_cap,
        last_price=last_price,
    )

    eps_scales = _eps_share_scale_candidates(net_profit, eps, shares_outstanding or quantity_issued)
    asset_scales = _prior_assets_scale_candidates(total_assets, prior_total_assets)
    pb_scales = _pb_scale_candidates(total_equity, market_cap)

    if header_multiplier is None:
        if anchor.status == 'detected' and anchor.multiplier is not None:
            return anchor.multiplier, 'auto', anchor, False
        if len(eps_scales) == 1:
            return eps_scales[0], 'auto', anchor, False
        if len(asset_scales) == 1 and not eps_scales:
            return asset_scales[0], 'auto', anchor, False
        if eps is None and len(pb_scales) == 1 and (not asset_scales or pb_scales[0] in asset_scales):
            return pb_scales[0], 'auto', anchor, False
        if eps_scales and asset_scales:
            both = [s for s in eps_scales if s in asset_scales]
            if len(both) == 1:
                return both[0], 'auto', anchor, False
        scored_mult, _ = auto_score_unit_candidates(
            net_profit=net_profit,
            total_equity=total_equity,
            total_assets=total_assets,
            eps=eps,
            shares_ref=shares_outstanding or quantity_issued,
            market_cap=market_cap,
            prior_total_assets=prior_total_assets,
        )
        if scored_mult is not None:
            return scored_mult, 'auto', anchor, False
        return None, 'unconfirmed', anchor, True

    if anchor.status == 'detected' and anchor.multiplier is not None:
        if anchor.multiplier == header_multiplier:
            return header_multiplier, 'extracted', anchor, False
        if (
            header_multiplier in (1, 1000)
            and header_multiplier not in eps_scales
            and len(eps_scales) == 1
            and eps_scales[0] == anchor.multiplier
            and (header_multiplier == 1 or eps_scales[0] == 1)
            and (not pb_scales or eps_scales[0] in pb_scales)
        ):
            return eps_scales[0], 'auto', anchor, False
        if header_multiplier in eps_scales or header_multiplier in asset_scales:
            return header_multiplier, 'extracted', anchor, False
        return header_multiplier, 'extracted', anchor, True

    if header_label and anchor.status == 'ambiguous':
        if (
            header_multiplier in (1, 1000)
            and header_multiplier not in eps_scales
            and len(eps_scales) == 1
            and (header_multiplier == 1 or eps_scales[0] == 1)
            and (not pb_scales or eps_scales[0] in pb_scales)
        ):
            return eps_scales[0], 'auto', anchor, False
        for cand in anchor.candidates:
            if cand.multiplier == header_multiplier and cand.passed:
                return header_multiplier, 'extracted', anchor, False
        if header_multiplier in eps_scales or header_multiplier in asset_scales:
            return header_multiplier, 'extracted', anchor, False
        if eps is None and header_multiplier in pb_scales:
            return header_multiplier, 'extracted', anchor, False
        if anchor.candidates and any(c.passed for c in anchor.candidates) and not any(
            c.multiplier == header_multiplier and c.passed for c in anchor.candidates
        ):
            return header_multiplier, 'extracted', anchor, True

    return header_multiplier, 'extracted', anchor, False


_GUARDRAIL_BS_CF_FIELDS = (
    'total_assets',
    'total_liabilities',
    'total_equity',
    'current_assets',
    'current_liabilities',
    'long_term_debt',
    'retained_earnings',
    'operating_cash_flow',
    'cash_at_end',
    'investing_cash_flow',
    'financing_cash_flow',
    'capex',
    'free_cash_flow',
    'non_current_liabilities',
    'equity_attributable_to_parent',
    'non_controlling_interest',
    'stated_capital',
    'short_term_debt',
    'lease_liabilities',
    'total_debt',
    'inventories',
    'trade_receivables',
)
_GUARDRAIL_IS_FIELDS = (
    'revenue',
    'net_profit',
    'profit_for_period',
    'interest_expense',
    'ebit',
    'operating_profit',
    'gross_profit',
    'profit_attributable_to_parent',
    'results_from_operating_activities',
    'profit_before_tax',
    'net_interest_income',
    'cost_of_sales',
    'income_tax_expense',
    'finance_income',
    'depreciation_amortization',
    'fair_value_gains',
    'dividends_paid',
    'impairment_charges',
)


def _rec_val(rec: Any, key: str) -> Any:
    if isinstance(rec, dict):
        return rec.get(key)
    return getattr(rec, key, None)


def apply_historical_unit_scale_guardrail(
    values: Dict[str, Any],
    stored_reports: Sequence[Any],
    unit_multiplier: Optional[int] = None,
) -> Tuple[Dict[str, Any], int, bool]:
    """Promote RS. (1x) extraction to RS. '000 (1000x) or Rs. Mn (1,000,000x) when equity/assets are ~1,000x/1,000,000x below historical median."""
    eff_mult = int(unit_multiplier if unit_multiplier is not None else (values.get('units_multiplier') or 1))
    if eff_mult != 1 or not stored_reports:
        return dict(values), eff_mult, False

    def _hist_median(field: str) -> Optional[float]:
        validated = [
            float(_rec_val(r, field))
            for r in stored_reports
            if (
                (_rec_val(r, 'status') == 'valid' or _rec_val(r, 'extraction_status') == 'auto_verified')
                and int(_rec_val(r, 'units_multiplier') or 1) >= 1000
                and _rec_val(r, field) is not None
                and float(_rec_val(r, field)) > 0
            )
        ]
        if validated:
            return statistics.median(validated)
        fallback = [
            float(_rec_val(r, field))
            for r in stored_reports
            if (
                int(_rec_val(r, 'units_multiplier') or 1) >= 1000
                and _rec_val(r, field) is not None
                and float(_rec_val(r, field)) > 0
            )
        ]
        return statistics.median(fallback) if fallback else None

    med_eq = _hist_median('total_equity')
    med_as = _hist_median('total_assets')
    med_rev = _hist_median('revenue')

    eq = values.get('total_equity')
    as_ = values.get('total_assets')
    eq_ratio = (med_eq / float(eq)) if (med_eq and eq is not None and float(eq) > 0) else None
    as_ratio = (med_as / float(as_)) if (med_as and as_ is not None and float(as_) > 0) else None

    promoted_mult: Optional[int] = None
    if (eq_ratio is not None and 400_000.0 <= eq_ratio <= 2_500_000.0) or (
        as_ratio is not None and 400_000.0 <= as_ratio <= 2_500_000.0
    ):
        promoted_mult = 1_000_000
    elif (eq_ratio is not None and 400.0 <= eq_ratio <= 2_500.0) or (
        as_ratio is not None and 400.0 <= as_ratio <= 2_500.0
    ):
        promoted_mult = 1_000

    if promoted_mult is None:
        return dict(values), eff_mult, False

    scale_f = float(promoted_mult)
    out = dict(values)
    for col in _GUARDRAIL_BS_CF_FIELDS:
        if out.get(col) is not None:
            out[col] = float(out[col]) * scale_f

    rev = out.get('revenue')
    scale_is = True
    is_threshold = 100_000.0 if promoted_mult == 1_000_000 else 100.0
    if med_rev and rev is not None and float(rev) > 0 and (med_rev / float(rev)) < is_threshold:
        scale_is = False
    if scale_is:
        for col in _GUARDRAIL_IS_FIELDS:
            if out.get(col) is not None:
                out[col] = float(out[col]) * scale_f

    if 'units_multiplier' in out:
        out['units_multiplier'] = promoted_mult
    if 'units_source' in out:
        out['units_source'] = 'auto'
    if 'needs_unit_confirmation' in out:
        out['needs_unit_confirmation'] = 0
    return out, promoted_mult, True
