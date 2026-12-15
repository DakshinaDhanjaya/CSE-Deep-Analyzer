import argparse
import json
from server.services.pdf_library import (
    DEFAULT_MANIFEST_JSON,
    DEFAULT_PLAN_CSV,
    apply_reorganization_plan,
    build_reorganization_plan,
    undo_reorganization,
)


def main() -> None:
    parser = argparse.ArgumentParser(description='Organize and deduplicate PDF library in data/pdfs')
    parser.add_argument('--apply', action='store_true', help='Apply reorganization plan after DB backup')
    parser.add_argument('--undo', action='store_true', help='Restore files and DB references from manifest')
    args = parser.parse_args()

    if args.undo:
        res = undo_reorganization(DEFAULT_MANIFEST_JSON)
        print(json.dumps(res, indent=2))
        return

    if args.apply:
        res = apply_reorganization_plan(
            plan_csv_path=DEFAULT_PLAN_CSV,
            manifest_json_path=DEFAULT_MANIFEST_JSON,
        )
        print(json.dumps(res, indent=2))
        return

    entries = build_reorganization_plan(plan_csv_path=DEFAULT_PLAN_CSV)
    summary = {
        'dry_run': True,
        'plan_csv': str(DEFAULT_PLAN_CSV),
        'total_scanned': len(entries),
        'to_move': sum(1 for e in entries if e.action == 'move'),
        'to_deduplicate': sum(1 for e in entries if e.action == 'deduplicate'),
        'conflicts': sum(1 for e in entries if e.action == 'rename_conflict'),
        'already_organized': sum(1 for e in entries if e.action == 'keep'),
        'unidentified': [e.current_name for e in entries if e.action == 'unidentified'],
    }
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
