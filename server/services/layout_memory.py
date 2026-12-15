import hashlib
from typing import Any, Dict, List, Optional, Set, Tuple
from ..db.label_review import list_layout_memories, upsert_layout_memory
from ..extraction.aliases import normalize_label
from ..extraction.models import TableRow


def compute_statement_tokens(rows: List[TableRow]) -> List[str]:
    seen: Set[str] = set()
    tokens: List[str] = []
    for row in rows:
        norm = normalize_label(row.label)
        if not norm:
            continue
        tok = f'{row.section or ""}|{norm}'
        if tok not in seen:
            seen.add(tok)
            tokens.append(tok)
    return sorted(tokens)


def compute_fingerprint_hash(tokens: List[str]) -> str:
    joined = '\n'.join(tokens)
    return hashlib.sha256(joined.encode('utf-8')).hexdigest()


def jaccard_similarity(a: Set[str], b: Set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def match_layout_memory(
    *,
    symbol: Optional[str],
    statement_type: str,
    rows: List[TableRow],
    min_jaccard: float = 0.9,
) -> Optional[Tuple[Dict[str, Any], float]]:
    if not symbol or not rows:
        return None
    templates = [t for t in list_layout_memories(symbol) if t.get('statement_type') == statement_type]
    if not templates:
        return None
    tokens = compute_statement_tokens(rows)
    if not tokens:
        return None
    fp_hash = compute_fingerprint_hash(tokens)
    token_set = set(tokens)

    for tmpl in templates:
        if tmpl.get('fingerprint_hash') == fp_hash:
            return tmpl, 1.0

    best: Optional[Tuple[Dict[str, Any], float]] = None
    for tmpl in templates:
        tmpl_tokens = set(tmpl.get('labels') or [])
        sim = jaccard_similarity(token_set, tmpl_tokens)
        if sim >= min_jaccard and (best is None or sim > best[1]):
            best = (tmpl, sim)
    return best


def record_verified_layout_memory(
    *,
    symbol: str,
    report_id: str,
    rows_by_stmt: Dict[str, List[TableRow]],
    matched: Dict[str, Tuple[TableRow, Dict[str, Any], float]],
) -> int:
    saved = 0
    for stmt_type, rows in rows_by_stmt.items():
        tokens = compute_statement_tokens(rows)
        if len(tokens) < 3:
            continue
        fp_hash = compute_fingerprint_hash(tokens)
        mappings: List[Dict[str, Any]] = []
        for field_name, (row, spec, _conf) in matched.items():
            if str(spec.get('statement', '')) != stmt_type:
                continue
            mappings.append(
                {
                    'field_name': field_name,
                    'normalized_label': normalize_label(row.label),
                    'section': row.section,
                }
            )
        if mappings:
            upsert_layout_memory(
                symbol=symbol,
                statement_type=stmt_type,
                fingerprint_hash=fp_hash,
                labels=tokens,
                mappings=mappings,
                source_report_id=report_id,
            )
            saved += 1
    return saved
