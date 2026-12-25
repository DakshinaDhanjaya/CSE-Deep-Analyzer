"""Read-only walk-forward shrinkage calibration report for CSE Macro sectors."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.services.macro_regime import DEFAULT_SECTOR_MACRO_BETAS, compute_shrinkage_calibrated_betas


def main() -> None:
    db_path = Path('data/cse-analyst.db')
    if not db_path.exists():
        print('DB not found:', db_path)
        return
    conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    snaps = conn.execute(
        'SELECT id, as_of_date, overall_macro_score, factors_json FROM macro_regime_snapshots ORDER BY id ASC'
    ).fetchall()
    print(f'Macro snapshots in DB: {len(snaps)}')
    if len(snaps) < 6:
        print('Fewer than 6 snapshots available; keeping prior economic betas (shrinkage_alpha=1.0).')
        return
    features = []
    targets = []
    for i in range(len(snaps) - 1):
        flist = json.loads(snaps[i]['factors_json'] or '[]')
        fmap = {str(f.get('key')): float(f.get('score') or 0.0) for f in flist if isinstance(f, dict)}
        features.append(fmap)
        # Proxy target: next snapshot delta normalized to decimal
        targets.append((float(snaps[i + 1]['overall_macro_score']) - float(snaps[i]['overall_macro_score'])) / 100.0)
    res = compute_shrinkage_calibrated_betas(DEFAULT_SECTOR_MACRO_BETAS, features, targets)
    print('Calibration meta:', json.dumps(res['calibration_meta'], indent=2))
    print('Shrinkage betas:', json.dumps(res['calibrated_betas'], indent=2))


if __name__ == '__main__':
    main()
