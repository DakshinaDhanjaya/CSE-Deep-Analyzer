from datetime import datetime, timezone
from typing import List, Optional
from ..models import SectorBenchmarkRecord
from .connection import get_db, transaction


def _mark_table_pending_all(db, table_name: str) -> None:
    cols = {r[1] for r in db.execute(f'PRAGMA table_info([{table_name}])').fetchall()}
    if 'sync_status' in cols:
        db.execute(
            f"UPDATE [{table_name}] SET sync_status = 'pending', updated_at = ?",
            (datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),),
        )


def list_sector_benchmarks() -> List[SectorBenchmarkRecord]:
    db = get_db()
    rows = db.execute(
        'SELECT sector, median_pe, median_pb, median_roe, median_net_margin, median_debt_equity, sample_size, computed_at FROM sector_benchmarks ORDER BY sector ASC'
    ).fetchall()
    return [SectorBenchmarkRecord(**dict(r)) for r in rows]


def get_sector_benchmark(sector: str) -> Optional[SectorBenchmarkRecord]:
    db = get_db()
    row = db.execute(
        'SELECT sector, median_pe, median_pb, median_roe, median_net_margin, median_debt_equity, sample_size, computed_at FROM sector_benchmarks WHERE sector = ?',
        (sector,),
    ).fetchone()
    return SectorBenchmarkRecord(**dict(row)) if row else None


def replace_sector_benchmarks(benchmarks: List[SectorBenchmarkRecord]) -> None:
    db = get_db()
    with transaction(db):
        db.execute('DELETE FROM sector_benchmarks')
        for b in benchmarks:
            db.execute(
                """INSERT INTO sector_benchmarks (sector, median_pe, median_pb, median_roe, median_net_margin, median_debt_equity, sample_size, computed_at)
                   VALUES (:sector, :median_pe, :median_pb, :median_roe, :median_net_margin, :median_debt_equity, :sample_size, :computed_at)""",
                b.model_dump(),
            )
        if benchmarks:
            _mark_table_pending_all(db, 'sector_benchmarks')
