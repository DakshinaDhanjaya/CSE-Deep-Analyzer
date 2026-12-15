import argparse
import asyncio
import json
from typing import Any, Dict, List, Optional

from server.db.connection import close_db, get_db
from server.db.downloader import create_download_job, list_download_jobs
from server.models import DownloadPreviewItem, DownloadScopeConfig
from server.services.cse_client import ensure_online_mode
from server.services.downloader import (
    MIN_THROTTLE_MS,
    process_download_job,
    recover_interrupted_download_jobs,
    scan_filings_preview,
)


async def run_night_batch(
    *,
    scope: str = 'sp_sl20',
    symbols: Optional[List[str]] = None,
    sectors: Optional[List[str]] = None,
    years: int = 1,
    what: str = 'both',
    mode: str = 'download_and_extract',
    resume: Optional[str] = None,
    throttle_ms: int = MIN_THROTTLE_MS,
    only_new: bool = False,
    gemini_fallback: bool = False,
) -> Dict[str, Any]:
    get_db()
    try:
        ensure_online_mode()
        recovered = recover_interrupted_download_jobs()

        if resume:
            target_job_id = resume
            if resume.strip().lower() == 'latest':
                jobs = list_download_jobs(25)
                resumable = next(
                    (j for j in jobs if j.status in ('paused', 'pending', 'completed_with_errors')),
                    None,
                )
                if resumable is None:
                    return {'recovered_jobs': recovered, 'resumed': False, 'message': 'No resumable job found'}
                target_job_id = resumable.id
            final_job = await process_download_job(target_job_id, gemini_fallback=gemini_fallback)
            return {
                'recovered_jobs': recovered,
                'resumed': True,
                'job_id': final_job.id,
                'status': final_job.status,
                'completed_items': final_job.completed_items,
                'skipped_items': final_job.skipped_items,
                'failed_items': final_job.failed_items,
                'total_items': final_job.total_items,
            }

        who_mode = scope
        if symbols:
            who_mode = 'companies'
        elif sectors:
            who_mode = 'sector'

        config = DownloadScopeConfig(
            who_mode=who_mode,
            symbols=[s.strip().upper() for s in (symbols or []) if s.strip()],
            sectors=sectors or [],
            what=what,
            include_amended=True,
            range_mode='last_n_years',
            last_n_years=max(1, int(years)),
            throttle_ms=max(MIN_THROTTLE_MS, int(throttle_ms)),
        )
        preview = await scan_filings_preview(config, only_new=only_new)
        raw_items = preview.get('items', [])
        if not raw_items:
            return {
                'recovered_jobs': recovered,
                'job_id': None,
                'status': 'no_filings',
                'total_items': 0,
                'summary': preview.get('summary', {}),
            }

        job_items = [
            DownloadPreviewItem(
                key=item.get('key') or f"{item['symbol']}::{item['report_path']}",
                symbol=item['symbol'],
                company_name=item.get('company_name') or item['symbol'],
                canonical_sector=item.get('canonical_sector') or '',
                report_path=item['report_path'],
                file_text=item.get('file_text') or '',
                report_type=item['report_type'],
                is_amended=bool(item.get('is_amended')),
                fiscal_year=item.get('fiscal_year'),
                fiscal_period=item.get('fiscal_period'),
                fiscal_period_label=item.get('fiscal_period_label') or '',
                period_end_date=item.get('period_end_date'),
                filed_date=item.get('filed_date'),
                target_path=item.get('target_path'),
            )
            for item in raw_items
        ]
        job = create_download_job(
            mode=mode,
            throttle_ms=max(MIN_THROTTLE_MS, int(throttle_ms)),
            items=job_items,
        )
        final_job = await process_download_job(job.id, gemini_fallback=gemini_fallback)
        return {
            'recovered_jobs': recovered,
            'job_id': final_job.id,
            'status': final_job.status,
            'completed_items': final_job.completed_items,
            'skipped_items': final_job.skipped_items,
            'failed_items': final_job.failed_items,
            'total_items': final_job.total_items,
        }
    finally:
        close_db()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Nighttime CSE PDF download and extraction batch runner.')
    parser.add_argument('--scope', choices=('all', 'sp_sl20', 'sector', 'companies'), default='sp_sl20')
    parser.add_argument('--symbols', nargs='*', default=None)
    parser.add_argument('--sectors', nargs='*', default=None)
    parser.add_argument('--years', type=int, default=1)
    parser.add_argument('--what', choices=('both', 'annual', 'quarterly'), default='both')
    parser.add_argument('--mode', choices=('download_only', 'download_and_extract'), default='download_and_extract')
    parser.add_argument('--resume', type=str, default=None, help='Job ID or "latest" to resume.')
    parser.add_argument('--throttle-ms', type=int, default=MIN_THROTTLE_MS)
    parser.add_argument('--only-new', action='store_true')
    parser.add_argument('--gemini-fallback', action='store_true')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = asyncio.run(
        run_night_batch(
            scope=args.scope,
            symbols=args.symbols,
            sectors=args.sectors,
            years=args.years,
            what=args.what,
            mode=args.mode,
            resume=args.resume,
            throttle_ms=args.throttle_ms,
            only_new=args.only_new,
            gemini_fallback=args.gemini_fallback,
        )
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
