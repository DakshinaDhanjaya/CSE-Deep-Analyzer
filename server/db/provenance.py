import json
from datetime import datetime, timezone
from typing import Any, Dict, List
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def replace_report_provenance(report_id: str, entries: List[Dict[str, Any]]) -> int:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        db.execute('DELETE FROM report_provenance WHERE report_id = ?', (report_id,))
        for item in entries:
            db.execute(
                """INSERT INTO report_provenance (
                  report_id, field_name, value, raw_text, source_line_text, pdf_path,
                  page_index, printed_page_label, bbox_json, method, confidence,
                  statement_type, section_name, period_role, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    report_id,
                    item['field_name'],
                    item.get('value'),
                    item.get('raw_text'),
                    item.get('source_line_text'),
                    item.get('pdf_path'),
                    item.get('page_index'),
                    item.get('printed_page_label'),
                    json.dumps(item.get('bbox') or []),
                    item.get('method', 'rule'),
                    float(item.get('confidence', 1.0)),
                    item.get('statement_type'),
                    item.get('section_name'),
                    item.get('period_role'),
                    now,
                ),
            )
    return len(entries)


def get_report_provenance(report_id: str) -> List[Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """SELECT field_name, value, raw_text, source_line_text, pdf_path, page_index,
                  printed_page_label, bbox_json, method, confidence, statement_type,
                  section_name, period_role, created_at
           FROM report_provenance
           WHERE report_id = ?
           ORDER BY id ASC""",
        (report_id,),
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d['bbox'] = json.loads(d.pop('bbox_json') or '[]')
        out.append(d)
    return out
