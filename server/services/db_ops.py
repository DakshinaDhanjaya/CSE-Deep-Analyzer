import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from ..db.connection import close_db, get_data_dir, get_db, get_default_db_path


def get_backups_dir() -> Path:
    return get_data_dir() / 'backups'


def backup_database(db_path: Optional[str] = None) -> Optional[str]:
    target = Path(db_path or get_default_db_path())
    if not target.exists():
        return None
    backups_dir = get_backups_dir()
    backups_dir.mkdir(parents=True, exist_ok=True)

    db = get_db()
    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')

    stamp = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z').replace(':', '-').replace('.', '-')
    dest = backups_dir / f'cse-analyst-{stamp}.db'
    shutil.copy2(target, dest)

    files = sorted(
        f for f in backups_dir.iterdir() if f.is_file() and f.name.startswith('cse-analyst-') and f.name.endswith('.db')
    )
    while len(files) > 10:
        oldest = files.pop(0)
        oldest.unlink(missing_ok=True)

    return str(dest)


def optimize_database() -> None:
    db = get_db()
    db.execute('PRAGMA optimize')


def get_database_stats(db_path: Optional[str] = None) -> Dict[str, Any]:
    target = Path(db_path or get_default_db_path())
    db = get_db()
    table_names = [
        'companies',
        'prices',
        'reports',
        'scores',
        'settings',
        'watchlist',
        'holdings',
        'announcements',
        'extraction_cache',
        'sector_benchmarks',
    ]
    tables: Dict[str, int] = {}
    for name in table_names:
        row = db.execute(f'SELECT COUNT(*) as cnt FROM {name}').fetchone()
        tables[name] = int(row['cnt'])
    file_size = target.stat().st_size if target.exists() else 0
    return {'fileSizeBytes': file_size, 'tables': tables}


def reset_database(db_path: Optional[str] = None) -> None:
    target = db_path or get_default_db_path()
    close_db()
    for suffix in ('', '-wal', '-shm'):
        p = Path(f'{target}{suffix}')
        if p.exists():
            p.unlink()
    get_db()
