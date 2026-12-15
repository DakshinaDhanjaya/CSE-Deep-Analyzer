import re
from datetime import datetime, timezone
from typing import Any, Dict, List
from ..db.companies import list_companies
from ..db.ingestion import get_daily_usage, get_queue_counts, list_failed_jobs
from ..db.reports import list_all_reports
from ..db.scores import list_all_scores
from ..db.settings import get_settings
from ..models import CompanyCoverageRow, ReportRecord
from .validators import select_scoring_reports

COMMON_SHARE_RE = re.compile(r'\.(N0000|X0000)$', re.IGNORECASE)


def is_common_share_symbol(symbol: str) -> bool:
    return bool(COMMON_SHARE_RE.search(symbol.strip()))


def get_data_coverage_rows() -> List[CompanyCoverageRow]:
    companies = list_companies()
    reports = list_all_reports()
    scores = list_all_scores()

    reports_by_sym: Dict[str, List[ReportRecord]] = {}
    for r in reports:
        reports_by_sym.setdefault(r.symbol, []).append(r)

    score_map = {s.symbol: s for s in scores}
    rows: List[CompanyCoverageRow] = []

    for company in companies:
        if not is_common_share_symbol(company.symbol):
            continue
        sym_reports = reports_by_sym.get(company.symbol, [])
        annual_count = sum(1 for r in sym_reports if r.period == 'Annual')
        quarterly_count = sum(1 for r in sym_reports if r.period in ('Q1', 'Q2', 'Q3', 'Q4'))
        units_confirmed = sum(
            1
            for r in sym_reports
            if r.needs_unit_confirmation == 0 and r.units_source != 'legacy_unverified'
        )
        valid_count = sum(1 for r in sym_reports if r.status == 'valid')
        review_count = sum(1 for r in sym_reports if r.status != 'valid')
        bundle = select_scoring_reports(sym_reports)
        ttm_available = bundle.is_ttm or (
            len(bundle.quarterly_history) >= 4
            and len({q.period for q in bundle.quarterly_history[:4]}) >= 4
        )
        score = score_map.get(company.symbol)

        rows.append(
            CompanyCoverageRow(
                symbol=company.symbol,
                name=company.name,
                sector=company.sector,
                is_sp_sl20=company.is_sp_sl20 == 1,
                market_cap=company.market_cap,
                annual_reports_saved=annual_count,
                quarterly_reports_saved=quarterly_count,
                ttm_available=ttm_available,
                units_confirmed_count=units_confirmed,
                valid_reports_count=valid_count,
                needs_review_count=review_count,
                rating_eligible=bool(score.drivers.rating_eligible) if score else False,
                technical_only=bool(score.drivers.technical_only) if score else False,
                rating=score.rating if score else 'Insufficient data',
                momentum_label=score.drivers.momentum_label if score else None,
            )
        )

    rows.sort(
        key=lambda r: (not r.is_sp_sl20, -(r.market_cap or 0), r.symbol)
    )
    return rows


def get_ingestion_status() -> Dict[str, Any]:
    settings = get_settings()
    coverage = get_data_coverage_rows()
    queue_counts = get_queue_counts()
    failed_jobs = list_failed_jobs(100)
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    requests_count = get_daily_usage(today)

    return {
        'worker': {
            'state': 'idle',
            'paused_reason': None,
            'current_symbol': None,
            'current_report_type': None,
        },
        'queue_counts': queue_counts,
        'daily_usage': {
            'date': today,
            'requests_count': requests_count,
            'daily_cap': settings.ingestion_daily_cap,
            'delay_ms': settings.ingestion_delay_ms,
        },
        'summary': {
            'total_companies': len(coverage),
            'annual_reports_saved': sum(r.annual_reports_saved for r in coverage),
            'quarterly_reports_saved': sum(r.quarterly_reports_saved for r in coverage),
            'ttm_available_companies': sum(1 for r in coverage if r.ttm_available),
            'units_confirmed_reports': sum(r.units_confirmed_count for r in coverage),
            'rating_eligible_companies': sum(1 for r in coverage if r.rating_eligible),
            'technical_only_companies': sum(1 for r in coverage if r.technical_only),
        },
        'coverage': [r.model_dump() for r in coverage],
        'failed_jobs': [j.model_dump() for j in failed_jobs],
    }
