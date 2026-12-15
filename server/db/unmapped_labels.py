import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def clear_unmapped_labels_for_report(report_id: str) -> int:
    db = get_db()
    with transaction(db):
        cur = db.execute('DELETE FROM unmapped_labels WHERE report_id = ?', (report_id,))
        return int(cur.rowcount)


def replace_unmapped_labels_for_report(
    *,
    report_id: str,
    symbol: str,
    fiscal_year: Optional[int],
    period: Optional[str],
    pdf_path: Optional[str],
    entries: List[Dict[str, Any]],
    blocks_required_field: bool = False,
) -> int:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    now = _now_iso()
    blocks_flag = 1 if blocks_required_field else 0
    with transaction(db):
        db.execute('DELETE FROM unmapped_labels WHERE report_id = ?', (report_id,))
        inserted = 0
        for item in entries:
            label = str(item.get('label') or '').strip()
            if not label:
                continue
            ctx_raw = item.get('nearby_context')
            ctx_json = json.dumps(ctx_raw) if isinstance(ctx_raw, list) else (str(ctx_raw) if ctx_raw else None)
            item_blocks = 1 if (item.get('blocks_required_field') or blocks_flag) else 0
            db.execute(
                """INSERT INTO unmapped_labels (
                  id, report_id, symbol, fiscal_year, period, pdf_path,
                  label, section, statement_type, page, line_number, status,
                  blocks_required_field, nearby_context, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
                (
                    str(uuid.uuid4()),
                    report_id,
                    canon,
                    fiscal_year,
                    period,
                    pdf_path,
                    label,
                    item.get('section'),
                    str(item.get('statement_type') or 'unknown'),
                    int(item.get('page') or 1),
                    int(item.get('line_number') or 1),
                    item_blocks,
                    ctx_json,
                    now,
                ),
            )
            inserted += 1
        return inserted


def get_grouped_unmapped_labels(
    *,
    status: str = 'pending',
    blocks_only: bool = False,
    statement_type: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    db = get_db()
    where = ['status = ?']
    params: List[Any] = [status]
    if blocks_only:
        where.append('blocks_required_field = 1')
    if statement_type and statement_type != 'all':
        where.append('statement_type = ?')
        params.append(statement_type)
    if search and search.strip():
        where.append('LOWER(label) LIKE ?')
        params.append(f'%{search.strip().lower()}%')

    rows = db.execute(
        f"""SELECT label, LOWER(TRIM(label)) AS norm_label, statement_type,
                   COALESCE(section, '') AS section_key,
                   COUNT(*) AS occurrences,
                   SUM(blocks_required_field) AS blocks_count,
                   GROUP_CONCAT(DISTINCT symbol) AS symbols_csv,
                   GROUP_CONCAT(DISTINCT report_id) AS report_ids_csv,
                   GROUP_CONCAT(DISTINCT page) AS pages_csv,
                   MAX(nearby_context) AS sample_context
            FROM unmapped_labels
            WHERE {' AND '.join(where)}
            GROUP BY LOWER(TRIM(label)), statement_type, COALESCE(section, '')
            ORDER BY MAX(blocks_required_field) DESC, blocks_count DESC, occurrences DESC, label ASC
            LIMIT ?""",
        (*params, limit),
    ).fetchall()

    results: List[Dict[str, Any]] = []
    for r in rows:
        ctx_list: List[str] = []
        if r['sample_context']:
            try:
                parsed = json.loads(r['sample_context'])
                if isinstance(parsed, list):
                    ctx_list = [str(x) for x in parsed]
            except Exception:
                ctx_list = [str(r['sample_context'])]
        results.append(
            {
                'label': r['label'],
                'normalized_label': r['norm_label'],
                'statement_type': r['statement_type'],
                'section': r['section_key'] or None,
                'occurrences': int(r['occurrences']),
                'blocks_required_field': int(r['blocks_count'] or 0) > 0,
                'blocks_count': int(r['blocks_count'] or 0),
                'symbols': sorted(s for s in (r['symbols_csv'] or '').split(',') if s),
                'report_ids': [rid for rid in (r['report_ids_csv'] or '').split(',') if rid],
                'pages': sorted({int(p) for p in (r['pages_csv'] or '').split(',') if p.isdigit()}),
                'nearby_context': ctx_list,
                'status': status,
            }
        )
    return results


def update_unmapped_label_status(
    *,
    normalized_label: str,
    statement_type: str,
    section: Optional[str],
    new_status: str,
) -> int:
    db = get_db()
    with transaction(db):
        cur = db.execute(
            """UPDATE unmapped_labels
               SET status = ?
               WHERE LOWER(TRIM(label)) = ?
                 AND statement_type = ?
                 AND COALESCE(section, '') = ?""",
            (new_status, normalized_label.strip().lower(), statement_type, section or ''),
        )
        return int(cur.rowcount)


def get_top_unmapped_labels(limit: int = 15, status: str = 'pending') -> List[Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """SELECT label, statement_type, COALESCE(section, '-') AS section,
                  COUNT(*) AS occurrences,
                  COUNT(DISTINCT symbol) AS companies_count
           FROM unmapped_labels
           WHERE status = ?
           GROUP BY label, statement_type, COALESCE(section, '-')
           ORDER BY occurrences DESC, label ASC
           LIMIT ?""",
        (status, limit),
    ).fetchall()
    return [dict(r) for r in rows]
