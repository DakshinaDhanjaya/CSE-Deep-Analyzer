r"""Idempotent deterministic math backfill for NULL fields in `reports`.

Fills ONLY NULL columns from existing non-NULL columns in the SAME row,
never overwriting existing or manual values. Records a lightweight audit
entry inside `extraction_checks_json` when applying changes.

Usage:
    .\.venv\Scripts\python.exe scripts\backfill_derived_fields.py --dry-run
    .\.venv\Scripts\python.exe scripts\backfill_derived_fields.py --apply
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DB_PATH = 'data/cse-analyst.db'


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _derive_row_updates(row: Dict[str, Any]) -> Tuple[Dict[str, float], List[str]]:
    """Compute safe same-row derivations strictly for NULL columns."""
    updates: Dict[str, float] = {}
    tags: List[str] = []

    def val(col: str) -> Optional[float]:
        if col in updates:
            return updates[col]
        raw = row.get(col)
        return float(raw) if _is_num(raw) else None

    # 1. results_from_operating_activities <- ebit
    if row.get('results_from_operating_activities') is None and _is_num(row.get('ebit')):
        updates['results_from_operating_activities'] = float(row['ebit'])
        tags.append('results_from_operating_activities=ebit')

    # 2. non_current_liabilities <- total_liabilities - current_liabilities (>= 0)
    if (
        row.get('non_current_liabilities') is None
        and _is_num(row.get('total_liabilities'))
        and _is_num(row.get('current_liabilities'))
    ):
        cand = float(row['total_liabilities']) - float(row['current_liabilities'])
        if math.isfinite(cand) and cand >= 0:
            updates['non_current_liabilities'] = round(cand, 4)
            tags.append('non_current_liabilities=total_liabilities-current_liabilities')

    # 3. current_liabilities <- total_liabilities - non_current_liabilities (>= 0)
    if (
        row.get('current_liabilities') is None
        and _is_num(row.get('total_liabilities'))
        and _is_num(row.get('non_current_liabilities'))
    ):
        cand = float(row['total_liabilities']) - float(row['non_current_liabilities'])
        if math.isfinite(cand) and cand >= 0:
            updates['current_liabilities'] = round(cand, 4)
            tags.append('current_liabilities=total_liabilities-non_current_liabilities')

    # 4. non_controlling_interest <- total_equity - equity_attributable_to_parent
    if (
        row.get('non_controlling_interest') is None
        and _is_num(row.get('total_equity'))
        and _is_num(row.get('equity_attributable_to_parent'))
    ):
        cand = float(row['total_equity']) - float(row['equity_attributable_to_parent'])
        if math.isfinite(cand):
            updates['non_controlling_interest'] = round(cand, 4)
            tags.append('non_controlling_interest=total_equity-equity_attributable_to_parent')

    # 5. equity_attributable_to_parent <- total_equity - non_controlling_interest
    if (
        row.get('equity_attributable_to_parent') is None
        and _is_num(row.get('total_equity'))
        and _is_num(row.get('non_controlling_interest'))
    ):
        cand = float(row['total_equity']) - float(row['non_controlling_interest'])
        if math.isfinite(cand):
            updates['equity_attributable_to_parent'] = round(cand, 4)
            tags.append('equity_attributable_to_parent=total_equity-non_controlling_interest')

    # 6. cost_of_sales <- revenue - gross_profit
    if (
        row.get('cost_of_sales') is None
        and _is_num(row.get('revenue'))
        and _is_num(row.get('gross_profit'))
    ):
        cand = float(row['revenue']) - float(row['gross_profit'])
        if math.isfinite(cand):
            updates['cost_of_sales'] = round(cand, 4)
            tags.append('cost_of_sales=revenue-gross_profit')

    # 7. gross_profit <- revenue - cost_of_sales
    if (
        row.get('gross_profit') is None
        and _is_num(row.get('revenue'))
        and _is_num(row.get('cost_of_sales'))
    ):
        cand = float(row['revenue']) - float(row['cost_of_sales'])
        if math.isfinite(cand):
            updates['gross_profit'] = round(cand, 4)
            tags.append('gross_profit=revenue-cost_of_sales')

    # 8. ebit <- profit_before_tax + interest_expense - COALESCE(finance_income, 0)
    if (
        row.get('ebit') is None
        and _is_num(row.get('profit_before_tax'))
        and _is_num(row.get('interest_expense'))
    ):
        fin_inc = float(row['finance_income']) if _is_num(row.get('finance_income')) else 0.0
        cand = float(row['profit_before_tax']) + abs(float(row['interest_expense'])) - fin_inc
        if math.isfinite(cand):
            updates['ebit'] = round(cand, 4)
            tags.append('ebit=pbt+interest_expense-finance_income')

    # 9. total_equity <- total_assets - total_liabilities
    if (
        row.get('total_equity') is None
        and _is_num(row.get('total_assets'))
        and _is_num(row.get('total_liabilities'))
    ):
        cand = float(row['total_assets']) - float(row['total_liabilities'])
        if math.isfinite(cand):
            updates['total_equity'] = round(cand, 4)
            tags.append('total_equity=total_assets-total_liabilities')

    # 10. total_debt <- sum of available debt components when at least one is present
    if row.get('total_debt') is None:
        parts = [val('short_term_debt'), val('long_term_debt'), val('lease_liabilities')]
        present = [p for p in parts if p is not None]
        if present:
            cand = sum(present)
            if math.isfinite(cand):
                updates['total_debt'] = round(cand, 4)
                tags.append('total_debt=sum(available_debt_components)')

    return updates, tags


def _append_checks_note(raw_checks: Optional[str], tags: List[str]) -> str:
    now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    note = {
        'severity': 'info',
        'code': 'derived_component',
        'message': 'derived_backfill: ' + ', '.join(tags),
        'at': now_iso,
    }
    if not raw_checks:
        return json.dumps([note])
    try:
        parsed = json.loads(raw_checks)
        if isinstance(parsed, list):
            parsed.append(note)
            return json.dumps(parsed)
        if isinstance(parsed, dict):
            arr = parsed.get('checks')
            if isinstance(arr, list):
                arr.append(note)
            else:
                parsed['derived_backfill'] = note
            return json.dumps(parsed)
    except Exception:
        pass
    return json.dumps([{'severity': 'info', 'code': 'legacy_raw', 'message': str(raw_checks)[:400]}, note])


def run(db_path: str, apply: bool) -> Dict[str, Any]:
    uri = f'file:{db_path}?mode=ro' if not apply else None
    conn = sqlite3.connect(uri, uri=True) if uri else sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute('SELECT * FROM reports')]
        col_counts: Counter[str] = Counter()
        rows_touched = 0
        pending_sql: List[Tuple[Dict[str, float], str, str]] = []

        for r in rows:
            updates, tags = _derive_row_updates(r)
            if not updates:
                continue
            rows_touched += 1
            for k in updates:
                col_counts[k] += 1
            if apply:
                new_checks = _append_checks_note(r.get('extraction_checks_json'), tags)
                pending_sql.append((updates, new_checks, r['id']))

        if apply and pending_sql:
            conn.execute('BEGIN')
            for updates, new_checks, rid in pending_sql:
                set_clauses = [f'{col} = ?' for col in updates]
                params: List[Any] = list(updates.values())
                set_clauses.append('extraction_checks_json = ?')
                params.append(new_checks)
                params.append(rid)
                conn.execute(
                    f"UPDATE reports SET {', '.join(set_clauses)} WHERE id = ?",
                    params,
                )
            conn.commit()

        return {
            'mode': 'apply' if apply else 'dry-run',
            'total_reports': len(rows),
            'rows_updated': rows_touched,
            'total_field_fills': sum(col_counts.values()),
            'by_column': dict(col_counts.most_common()),
        }
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description='Deterministic math backfill for NULL fields in reports.')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--dry-run', action='store_true', help='Preview counts without modifying DB.')
    group.add_argument('--apply', action='store_true', help='Apply derived field fills to DB.')
    parser.add_argument('--db', default=DB_PATH, help='Path to SQLite database.')
    args = parser.parse_args()

    result = run(args.db, apply=args.apply)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
