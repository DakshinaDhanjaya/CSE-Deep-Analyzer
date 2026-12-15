import argparse
from pathlib import Path
from typing import List, Optional

from scripts.extract_cse_technical import run_extraction
from scripts.merge_cse_tradingview import run_pipeline as run_merged_fundamentals
from scripts.technical_analysis import compute_signals_from_db
from server.db.connection import close_db, get_db


def run_fast_sync(
    offline_only: bool = False,
    stock_ids: Optional[List[int]] = None,
    period: str = '5',
    limit_fundamentals: Optional[int] = None,
) -> dict:
    summary = {
        'technical_files': [],
        'technical_signals_saved': 0,
        'fundamentals_files': {},
    }

    if not offline_only:
        tech_paths = run_extraction(
            stock_ids=stock_ids or [],
            period=period,
            output_dir=Path('data/exports/technical'),
            fmt='csv',
            include_today=True,
            include_indices=True,
            save_db=True,
        )
        summary['technical_files'] = [str(p) for p in tech_paths]

    try:
        get_db()
        summary['technical_signals_saved'] = compute_signals_from_db()
    finally:
        close_db()

    if not offline_only:
        fund_paths = run_merged_fundamentals(
            symbols=None,
            limit=limit_fundamentals,
            join_how='left',
            output_dir=Path('data/exports/fundamentals'),
            save_db=True,
        )
        summary['fundamentals_files'] = {k: str(v) for k, v in fund_paths.items()}

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description='Fast non-PDF technical and TradingView screener sync.')
    parser.add_argument('--offline', action='store_true', help='Compute technical signals from local DB prices only.')
    parser.add_argument('--stock-ids', type=int, nargs='*', default=[], help='Optional stock IDs for historical charts.')
    parser.add_argument('--period', type=str, default='5', help='Chart period code (default 5=1Y).')
    parser.add_argument('--limit-fundamentals', type=int, default=None, help='Optional limit for CSE companyInfo calls.')
    args = parser.parse_args()

    res = run_fast_sync(
        offline_only=args.offline,
        stock_ids=args.stock_ids,
        period=args.period,
        limit_fundamentals=args.limit_fundamentals,
    )
    print(res)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
