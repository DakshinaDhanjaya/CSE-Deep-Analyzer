"""0-API Local Deterministic Secondary Backfill Script.

Recovers missing (`NULL`) `dividends_paid`, `dividends_per_share`, and `shares_outstanding`
on existing `valid` reports in `data/cse-analyst.db` using local SOCE / Financial Highlights /
Stated Capital PDF parsing. NEVER overwrites existing non-null fields and makes ZERO API calls.

Usage:
    python scripts/backfill_secondary_deterministic.py --symbols HNB.N0000,DIPD.N0000 --dry-run
    python scripts/backfill_secondary_deterministic.py --symbols HNB.N0000,DIPD.N0000,AEL.N0000,ALLI.N0000,CINS.X0000,CINS.N0000
    python scripts/backfill_secondary_deterministic.py  # full universe
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.extraction.secondary import extract_secondary_fields_deterministic

DB_PATH = ROOT / 'data' / 'cse-analyst.db'


def run_backfill(
    symbols: Optional[List[str]] = None,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> Dict[str, int]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    comp_shares = {
        r['symbol']: r['quantity_issued']
        for r in conn.execute('SELECT symbol, quantity_issued FROM companies').fetchall()
    }

    where_extra = ''
    params: List[str] = []
    if symbols:
        clean = [s.strip().upper() for s in symbols if s.strip()]
        placeholders = ','.join('?' * len(clean))
        where_extra = f' AND symbol IN ({placeholders})'
        params.extend(clean)

    rows = conn.execute(
        f"""
        SELECT id, symbol, fiscal_year, period, level, pdf_path, units_multiplier,
               dividends_paid, dividends_per_share, shares_outstanding, lease_liabilities
        FROM reports
        WHERE LOWER(COALESCE(status, '')) = 'valid'
          AND pdf_path IS NOT NULL AND TRIM(pdf_path) != ''
          AND (dividends_paid IS NULL OR dividends_per_share IS NULL OR shares_outstanding IS NULL)
          {where_extra}
        ORDER BY symbol, fiscal_year DESC, period
        """,
        params,
    ).fetchall()

    stats = {
        'reports_scanned': 0,
        'pdfs_missing': 0,
        'reports_updated': 0,
        'dividends_paid_filled': 0,
        'dividends_per_share_filled': 0,
        'shares_outstanding_filled': 0,
    }

    for r in rows:
        stats['reports_scanned'] += 1
        pdf_path = str(r['pdf_path'])
        if not os.path.exists(pdf_path):
            stats['pdfs_missing'] += 1
            continue
        existing = {
            'dividends_paid': r['dividends_paid'],
            'dividends_per_share': r['dividends_per_share'],
            'shares_outstanding': r['shares_outstanding'],
            'lease_liabilities': r['lease_liabilities'],
        }
        found, prov = extract_secondary_fields_deterministic(
            pdf_path,
            unit_multiplier=int(r['units_multiplier'] or 1),
            existing_values=existing,
            reference_shares=comp_shares.get(r['symbol']),
        )
        # Never overwrite existing non-null columns
        updates = {k: v for k, v in found.items() if existing.get(k) is None and v is not None}
        if not updates:
            continue
        stats['reports_updated'] += 1
        for k, v in updates.items():
            stats[f'{k}_filled'] = stats.get(f'{k}_filled', 0) + 1
            p_info = prov.get(k) or {}
            print(
                f"  {'[DRY] ' if dry_run else ''}FILLED {r['symbol']} FY{r['fiscal_year']} {r['period']} "
                f"{k}={v} (p.{p_info.get('page')}, raw={p_info.get('raw_text')}, mult={p_info.get('unit_multiplier')})"
            )
        if not dry_run:
            set_clause = ', '.join(f'{k} = ?' for k in updates)
            vals = list(updates.values()) + [r['id']]
            conn.execute(f'UPDATE reports SET {set_clause} WHERE id = ?', vals)

    if not dry_run:
        conn.commit()
    conn.close()
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description='0-API deterministic secondary field backfill')
    ap.add_argument('--symbols', type=str, default='', help='Comma-separated symbols (default: full universe)')
    ap.add_argument('--dry-run', action='store_true', help='Preview without modifying SQLite')
    args = ap.parse_args()
    syms = [s.strip() for s in args.symbols.split(',') if s.strip()] if args.symbols else None
    stats = run_backfill(symbols=syms, dry_run=args.dry_run)
    print('\n=== BACKFILL SUMMARY ===')
    for k, v in stats.items():
        print(f'  {k}: {v}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
