import re
from typing import Dict, List, Optional, Tuple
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
    r"rs\.?\s*[.,]?\s*mn\b|lkr\s*[.,]?\s*mn\b|rs\.?\s*m\b|in\s+millions)",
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
