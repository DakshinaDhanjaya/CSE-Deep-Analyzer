import argparse
import csv
import sqlite3
from pathlib import Path
from typing import Dict, List

try:
    import pandas as pd
except ImportError:
    pd = None

VIEW_NAMES: List[str] = [
    'v_daily_returns',
    'v_moving_averages',
    'v_rolling_volatility',
    'v_max_drawdown',
    'v_sector_performance',
    'v_score_summary',
    'v_data_health',
    'v_sl20_scoring_coverage',
    'v_benchmark_aspi',
    'v_relative_return',
]


def load_views_sql(views_path: Path) -> str:
    raw = views_path.read_text(encoding='utf-8')
    return raw.replace('CREATE VIEW IF NOT EXISTS', 'CREATE TEMP VIEW IF NOT EXISTS')


def export_views_to_csv(
    *,
    db_path: Path = Path('data/cse-analyst.db'),
    views_path: Path = Path('analytics/views.sql'),
    output_dir: Path = Path('analytics/export'),
) -> Dict[str, int]:
    if not db_path.exists():
        raise FileNotFoundError(f'Database not found: {db_path}')
    output_dir.mkdir(parents=True, exist_ok=True)
    ro_uri = db_path.resolve().as_uri() + '?mode=ro'
    sql_script = load_views_sql(views_path)

    conn = sqlite3.connect(':memory:', uri=True)
    try:
        conn.execute(f"ATTACH DATABASE '{ro_uri}' AS src")
        conn.executescript(sql_script)
        counts: Dict[str, int] = {}
        for view_name in VIEW_NAMES:
            out_csv = output_dir / f'{view_name}.csv'
            if pd is not None:
                df = pd.read_sql_query(f'SELECT * FROM {view_name}', conn)
                df.to_csv(out_csv, index=False)
                counts[view_name] = int(len(df))
            else:
                cur = conn.execute(f'SELECT * FROM {view_name}')
                headers = [col[0] for col in cur.description]
                rows = cur.fetchall()
                with out_csv.open('w', newline='', encoding='utf-8') as fh:
                    writer = csv.writer(fh)
                    writer.writerow(headers)
                    writer.writerows(rows)
                counts[view_name] = len(rows)
        return counts
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=Path('data/cse-analyst.db'))
    parser.add_argument('--views', type=Path, default=Path('analytics/views.sql'))
    parser.add_argument('--out', type=Path, default=Path('analytics/export'))
    args = parser.parse_args()
    counts = export_views_to_csv(db_path=args.db, views_path=args.views, output_dir=args.out)
    for name, cnt in counts.items():
        print(f'{name}: {cnt} rows -> {args.out / (name + ".csv")}')


if __name__ == '__main__':
    main()
