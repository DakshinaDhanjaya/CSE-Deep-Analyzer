import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Set
from ..db.companies import list_companies
from ..db.prices import get_latest_price
from ..db.reports import list_verified_reports
from ..db.sector_benchmarks import replace_sector_benchmarks
from ..models import ReportRecord, SectorBenchmarkRecord
from .math_utils import median
from .validators import (
    derive_report_liabilities,
    derive_report_shares,
    is_valid_valuation_ratio,
    select_scoring_reports,
)


@dataclass
class _Bucket:
    pe: List[float] = field(default_factory=list)
    pb: List[float] = field(default_factory=list)
    roe: List[float] = field(default_factory=list)
    net_margin: List[float] = field(default_factory=list)
    debt_equity: List[float] = field(default_factory=list)
    symbols: Set[str] = field(default_factory=set)


def recompute_sector_benchmarks() -> List[SectorBenchmarkRecord]:
    companies = list_companies()
    reports = list_verified_reports()
    company_map = {c.symbol: c for c in companies}

    reports_by_symbol: Dict[str, List[ReportRecord]] = {}
    for r in reports:
        reports_by_symbol.setdefault(r.symbol, []).append(r)

    sector_buckets: Dict[str, _Bucket] = {}
    market_bucket = _Bucket()

    for symbol, sym_reports in reports_by_symbol.items():
        bundle = select_scoring_reports(sym_reports)
        r = bundle.latest_annual_or_ttm
        if r is None:
            continue

        comp = company_map.get(symbol)
        sector = comp.sector if comp and comp.sector else 'Unknown'
        if sector not in sector_buckets:
            sector_buckets[sector] = _Bucket()
        bucket = sector_buckets[sector]
        bucket.symbols.add(symbol)
        market_bucket.symbols.add(symbol)

        latest_bar = get_latest_price(symbol)
        price = latest_bar.close if latest_bar else None

        if price is not None and price > 0 and r.eps is not None and r.eps > 0:
            pe = price / r.eps
            if is_valid_valuation_ratio('pe', pe):
                bucket.pe.append(pe)
                market_bucket.pe.append(pe)

        shares = derive_report_shares(r)
        if (
            price is not None
            and price > 0
            and r.total_equity is not None
            and r.total_equity > 0
            and shares is not None
            and shares > 0
        ):
            bvps = r.total_equity / shares
            if bvps > 0:
                pb = price / bvps
                if is_valid_valuation_ratio('pb', pb):
                    bucket.pb.append(pb)
                    market_bucket.pb.append(pb)

        if r.net_profit is not None and r.total_equity is not None and r.total_equity > 0:
            roe = r.net_profit / r.total_equity
            if is_valid_valuation_ratio('roe', roe):
                bucket.roe.append(roe)
                market_bucket.roe.append(roe)

        if r.net_profit is not None and r.revenue is not None and r.revenue > 0:
            margin = r.net_profit / r.revenue
            if math.isfinite(margin) and -2 <= margin <= 2:
                bucket.net_margin.append(margin)
                market_bucket.net_margin.append(margin)

        liab = derive_report_liabilities(r)
        if liab is not None and r.total_equity is not None and r.total_equity > 0:
            de = liab / r.total_equity
            if math.isfinite(de) and 0 <= de <= 20:
                bucket.debt_equity.append(de)
                market_bucket.debt_equity.append(de)

    now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    benchmarks: List[SectorBenchmarkRecord] = []

    for sector, b in sector_buckets.items():
        benchmarks.append(
            SectorBenchmarkRecord(
                sector=sector,
                median_pe=median(b.pe),
                median_pb=median(b.pb),
                median_roe=median(b.roe),
                median_net_margin=median(b.net_margin),
                median_debt_equity=median(b.debt_equity),
                sample_size=len(b.symbols),
                computed_at=now_iso,
            )
        )

    if market_bucket.symbols:
        benchmarks.append(
            SectorBenchmarkRecord(
                sector='__MARKET__',
                median_pe=median(market_bucket.pe),
                median_pb=median(market_bucket.pb),
                median_roe=median(market_bucket.roe),
                median_net_margin=median(market_bucket.net_margin),
                median_debt_equity=median(market_bucket.debt_equity),
                sample_size=len(market_bucket.symbols),
                computed_at=now_iso,
            )
        )

    replace_sector_benchmarks(benchmarks)
    return benchmarks
