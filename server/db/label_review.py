import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def insert_learned_alias(
    *,
    raw_label: str,
    normalized_label: str,
    section: Optional[str],
    statement_type: str,
    target_field: str,
    scope: str,
    scope_value: Optional[str],
    batch_id: Optional[str] = None,
) -> Dict[str, Any]:
    db = get_db()
    aid = str(uuid.uuid4())
    now = _now_iso()
    norm_scope_val = (
        canonicalize_symbol(scope_value)
        if scope == 'company' and scope_value
        else (scope_value.strip() if scope_value else None)
    )
    with transaction(db):
        existing = db.execute(
            """SELECT * FROM learned_aliases
               WHERE status = 'active'
                 AND normalized_label = ?
                 AND statement_type = ?
                 AND COALESCE(section, '') = ?
                 AND scope = ?
                 AND COALESCE(scope_value, '') = ?
               LIMIT 1""",
            (
                normalized_label.strip(),
                statement_type,
                section or '',
                scope,
                norm_scope_val or '',
            ),
        ).fetchone()
        if existing:
            return dict(existing)
        db.execute(
            """INSERT INTO learned_aliases (
              id, raw_label, normalized_label, section, statement_type,
              target_field, scope, scope_value, status, batch_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)""",
            (
                aid,
                raw_label.strip(),
                normalized_label.strip(),
                section or None,
                statement_type,
                target_field,
                scope,
                norm_scope_val,
                batch_id,
                now,
            ),
        )
    return {
        'id': aid,
        'raw_label': raw_label.strip(),
        'normalized_label': normalized_label.strip(),
        'section': section or None,
        'statement_type': statement_type,
        'target_field': target_field,
        'scope': scope,
        'scope_value': norm_scope_val,
        'status': 'active',
        'batch_id': batch_id,
        'created_at': now,
    }


def list_learned_aliases(
    *,
    status: Optional[str] = None,
    scope: Optional[str] = None,
    target_field: Optional[str] = None,
) -> List[Dict[str, Any]]:
    db = get_db()
    where: List[str] = []
    params: List[Any] = []
    if status and status != 'all':
        where.append('status = ?')
        params.append(status)
    if scope and scope != 'all':
        where.append('scope = ?')
        params.append(scope)
    if target_field and target_field != 'all':
        where.append('target_field = ?')
        params.append(target_field)
    sql = 'SELECT * FROM learned_aliases'
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' ORDER BY created_at DESC'
    return [dict(r) for r in db.execute(sql, tuple(params)).fetchall()]


def get_active_learned_aliases_for_context(
    *,
    symbol: Optional[str],
    profile_name: str,
) -> List[Dict[str, Any]]:
    db = get_db()
    canon = canonicalize_symbol(symbol) if symbol else ''
    rows = db.execute(
        """SELECT * FROM learned_aliases
           WHERE status = 'active'
             AND (
               scope = 'global'
               OR (scope = 'sector' AND scope_value = ?)
               OR (scope = 'company' AND scope_value = ?)
             )
           ORDER BY
             CASE scope WHEN 'company' THEN 1 WHEN 'sector' THEN 2 ELSE 3 END,
             created_at DESC""",
        (profile_name, canon),
    ).fetchall()
    return [dict(r) for r in rows]


def revoke_learned_alias(alias_id: str, reason: str = 'user_revoked') -> bool:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        cur = db.execute(
            """UPDATE learned_aliases
               SET status = 'revoked', revoked_at = ?, revoke_reason = ?
               WHERE id = ? AND status = 'active'""",
            (now, reason, alias_id),
        )
        return int(cur.rowcount) > 0


def revoke_learned_alias_batch(batch_id: str, reason: str = 'regression_guard') -> int:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        cur = db.execute(
            """UPDATE learned_aliases
               SET status = 'revoked', revoked_at = ?, revoke_reason = ?
               WHERE batch_id = ? AND status = 'active'""",
            (now, reason, batch_id),
        )
        return int(cur.rowcount)


def upsert_layout_memory(
    *,
    symbol: str,
    statement_type: str,
    fingerprint_hash: str,
    labels: List[str],
    mappings: List[Dict[str, Any]],
    source_report_id: str,
) -> str:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    now = _now_iso()
    existing = db.execute(
        """SELECT id FROM layout_memory
           WHERE symbol = ? AND statement_type = ? AND fingerprint_hash = ?""",
        (canon, statement_type, fingerprint_hash),
    ).fetchone()
    labels_json = json.dumps(labels)
    mappings_json = json.dumps(mappings)
    with transaction(db):
        if existing:
            db.execute(
                """UPDATE layout_memory
                   SET labels_json = ?, mappings_json = ?, source_report_id = ?
                   WHERE id = ?""",
                (labels_json, mappings_json, source_report_id, existing['id']),
            )
            return str(existing['id'])
        lid = str(uuid.uuid4())
        db.execute(
            """INSERT INTO layout_memory (
              id, symbol, statement_type, fingerprint_hash,
              labels_json, mappings_json, source_report_id, reuse_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (lid, canon, statement_type, fingerprint_hash, labels_json, mappings_json, source_report_id, now),
        )
        return lid


_LAYOUT_MEM_COLS = (
    'id',
    'symbol',
    'statement_type',
    'fingerprint_hash',
    'labels_json',
    'mappings_json',
    'reuse_count',
    'source_report_id',
    'created_at',
)


def list_layout_memories(symbol: Optional[str] = None) -> List[Dict[str, Any]]:
    db = get_db()
    cols_sql = ', '.join(_LAYOUT_MEM_COLS)
    if symbol:
        canon = canonicalize_symbol(symbol)
        rows = db.execute(
            f'SELECT {cols_sql} FROM layout_memory WHERE symbol = ? ORDER BY reuse_count DESC, created_at DESC',
            (canon,),
        ).fetchall()
    else:
        rows = db.execute(
            f'SELECT {cols_sql} FROM layout_memory ORDER BY reuse_count DESC, created_at DESC'
        ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            d = dict(r)
        except Exception:
            d = {col: r[idx] for idx, col in enumerate(_LAYOUT_MEM_COLS)}
        try:
            d['labels'] = json.loads(d.get('labels_json') or '[]')
        except Exception:
            d['labels'] = []
        try:
            d['mappings'] = json.loads(d.get('mappings_json') or '[]')
        except Exception:
            d['mappings'] = []
        out.append(d)
    return out


def increment_layout_reuse(layout_id: str) -> None:
    db = get_db()
    now = _now_iso()
    with transaction(db):
        db.execute(
            'UPDATE layout_memory SET reuse_count = reuse_count + 1, last_reused_at = ? WHERE id = ?',
            (now, layout_id),
        )


def get_learning_card_stats() -> Dict[str, Any]:
    db = get_db()
    pending_groups = db.execute(
        """SELECT COUNT(*) FROM (
             SELECT 1 FROM unmapped_labels
             WHERE status = 'pending'
             GROUP BY LOWER(TRIM(label)), statement_type, COALESCE(section, '')
           )"""
    ).fetchone()[0]
    pending_blocking = db.execute(
        """SELECT COUNT(*) FROM (
             SELECT 1 FROM unmapped_labels
             WHERE status = 'pending' AND blocks_required_field = 1
             GROUP BY LOWER(TRIM(label)), statement_type, COALESCE(section, '')
           )"""
    ).fetchone()[0]
    alias_counts = {
        'company': 0,
        'sector': 0,
        'global': 0,
        'revoked': 0,
    }
    for r in db.execute(
        'SELECT scope, status, COUNT(*) AS cnt FROM learned_aliases GROUP BY scope, status'
    ).fetchall():
        if r['status'] == 'active':
            alias_counts[str(r['scope'])] = alias_counts.get(str(r['scope']), 0) + int(r['cnt'])
        else:
            alias_counts['revoked'] += int(r['cnt'])
    lm_row = db.execute(
        'SELECT COUNT(*) AS templates, COALESCE(SUM(reuse_count), 0) AS reuses FROM layout_memory'
    ).fetchone()
    rep_counts = {'auto_verified': 0, 'needs_review': 0}
    for r in db.execute(
        "SELECT extraction_status, COUNT(*) AS cnt FROM reports WHERE extraction_status IN ('auto_verified', 'needs_review') GROUP BY extraction_status"
    ).fetchall():
        rep_counts[str(r['extraction_status'])] = int(r['cnt'])
    return {
        'pending_groups': int(pending_groups),
        'pending_blocking_groups': int(pending_blocking),
        'active_learned_aliases': alias_counts['company'] + alias_counts['sector'] + alias_counts['global'],
        'learned_by_scope': {
            'company': alias_counts['company'],
            'sector': alias_counts['sector'],
            'global': alias_counts['global'],
        },
        'revoked_aliases': alias_counts['revoked'],
        'layout_memory_templates': int(lm_row['templates']),
        'layout_memory_reuses': int(lm_row['reuses']),
        'auto_verified_reports': rep_counts['auto_verified'],
        'needs_review_reports': rep_counts['needs_review'],
    }
