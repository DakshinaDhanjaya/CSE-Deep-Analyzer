import argparse
import json
from server.services.tier3_backfill import run_tier3_ai_backfill


def main() -> int:
    parser = argparse.ArgumentParser(description='Run resumable Tier-3 free-tier AI verified recovery.')
    parser.add_argument('--limit', type=int, default=50, help='Maximum needs_review PDFs to attempt.')
    parser.add_argument('--retry-failed', action='store_true', help='Retry previously attempted PDFs.')
    parser.add_argument('--recompute', action='store_true', help='Recompute universe scores after upgrades.')
    args = parser.parse_args()

    res = run_tier3_ai_backfill(
        limit=args.limit,
        retry_failed=args.retry_failed,
        recompute=args.recompute,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
