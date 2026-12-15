import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server.db.connection import close_db, get_db
from server.services.diagnostics import run_universe_audit


def main() -> None:
    try:
        get_db()
        audit = run_universe_audit()
        print(json.dumps(audit, indent=2))
    finally:
        close_db()


if __name__ == '__main__':
    main()
