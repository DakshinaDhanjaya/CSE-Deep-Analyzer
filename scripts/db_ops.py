import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server.db.connection import close_db, get_db
from server.services.db_ops import (
    backup_database,
    get_database_stats,
    optimize_database,
    reset_database,
)


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else 'stats'
    try:
        if command == 'backup':
            get_db()
            dest = backup_database()
            print(f'Database backup created: {dest}' if dest else 'No database file found to back up.')
            return 0
        if command == 'stats':
            print(json.dumps(get_database_stats(), indent=2))
            return 0
        if command == 'reset':
            reset_database()
            print('SQLite database reset and re-migrated cleanly.')
            return 0
        if command == 'optimize':
            optimize_database()
            print('SQLite PRAGMA optimize completed.')
            return 0
        print(f'Unknown command: {command}. Expected backup | stats | reset | optimize', file=sys.stderr)
        return 1
    finally:
        close_db()


if __name__ == '__main__':
    raise SystemExit(main())
