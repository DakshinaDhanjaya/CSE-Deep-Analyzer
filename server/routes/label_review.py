from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from ..db.label_review import get_learning_card_stats, list_layout_memories, list_learned_aliases
from ..db.unmapped_labels import update_unmapped_label_status
from ..services.ops_jobs import start_ops_job
from ..services.label_review import (
    ApprovalRollbackError,
    ApproveLabelsRequest,
    ImportAliasesRequest,
    LabelDecisionInput,
    RevokeAliasRequest,
    approve_label_decisions,
    get_needs_review_blocker_breakdown,
    get_review_queue,
    import_learned_aliases,
    list_canonical_fields,
    preview_all_blockers,
    preview_label_decision,
    reevaluate_needs_review_reports,
    revoke_alias_and_reopen,
    seed_layout_memory_from_verified,
)

router = APIRouter(prefix='/api/label-review', tags=['label-review'])


@router.get('/queue')
def api_get_label_queue(
    blocks_only: bool = False,
    statement_type: Optional[str] = None,
    search: Optional[str] = None,
    reason: Optional[str] = None,
    limit: int = 200,
) -> Dict[str, Any]:
    items = get_review_queue(
        blocks_only=blocks_only,
        statement_type=statement_type,
        search=search,
        reason=reason,
        limit=limit,
    )
    stats = get_learning_card_stats()
    hidden_count = max(0, int(stats['pending_groups']) - int(stats['pending_blocking_groups']))
    return {'items': items, 'stats': stats, 'hidden_count': hidden_count}


@router.get('/history')
def api_get_decisions_history() -> Dict[str, Any]:
    from ..db.connection import get_db

    db = get_db()
    aliases = list_learned_aliases()
    later_rows = db.execute(
        """SELECT label, statement_type, section, GROUP_CONCAT(DISTINCT symbol) AS symbols_csv,
                  MAX(created_at) AS created_at, status
           FROM unmapped_labels
           WHERE status IN ('later', 'ignored')
           GROUP BY LOWER(TRIM(label)), statement_type, COALESCE(section, ''), status
           ORDER BY created_at DESC"""
    ).fetchall()
    return {
        'aliases': aliases,
        'deferred': [dict(r) for r in later_rows],
    }


@router.post('/reopen')
def api_reopen_label(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_label = str(payload.get('raw_label') or '').strip()
    statement_type = str(payload.get('statement_type') or '').strip()
    section = payload.get('section')
    if not raw_label or not statement_type:
        raise HTTPException(status_code=400, detail='raw_label and statement_type are required')
    updated = update_unmapped_label_status(
        normalized_label=raw_label,
        statement_type=statement_type,
        section=section,
        new_status='pending',
    )
    return {'reopened': updated, 'stats': get_learning_card_stats()}


@router.get('/stats')
def api_get_label_stats() -> Dict[str, Any]:
    return {'stats': get_learning_card_stats()}


@router.get('/fields')
def api_get_canonical_fields() -> Dict[str, Any]:
    return {'fields': list_canonical_fields()}


@router.post('/preview')
def api_preview_label(payload: LabelDecisionInput) -> Dict[str, Any]:
    return preview_label_decision(payload, render_images=True)


@router.post('/preview-blockers')
def api_preview_all_blockers() -> Dict[str, Any]:
    return preview_all_blockers()


@router.post('/approve')
def api_approve_labels(payload: ApproveLabelsRequest) -> Any:
    try:
        return approve_label_decisions(payload)
    except ApprovalRollbackError as exc:
        return JSONResponse(status_code=500, content={'error': str(exc), 'rolled_back': True})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get('/aliases')
def api_list_learned_aliases(
    status: Optional[str] = None,
    scope: Optional[str] = None,
    target_field: Optional[str] = None,
) -> Dict[str, Any]:
    return {'aliases': list_learned_aliases(status=status, scope=scope, target_field=target_field)}


@router.post('/aliases/{alias_id}/revoke')
def api_revoke_alias(alias_id: str, payload: RevokeAliasRequest) -> Dict[str, Any]:
    res = revoke_alias_and_reopen(alias_id, reason=payload.reason)
    if not res['revoked']:
        raise HTTPException(status_code=404, detail='Active learned alias not found')
    return res


@router.get('/aliases/export')
def api_export_aliases() -> Dict[str, Any]:
    return {'aliases': list_learned_aliases(status='active')}


@router.post('/aliases/import')
def api_import_aliases(payload: ImportAliasesRequest) -> Dict[str, Any]:
    return import_learned_aliases(payload.aliases)


@router.get('/layout-memory')
def api_list_layout_memory(symbol: Optional[str] = None) -> Dict[str, Any]:
    return {'templates': list_layout_memories(symbol=symbol)}


@router.post('/layout-memory/seed')
def api_seed_layout_memory() -> Dict[str, Any]:
    return seed_layout_memory_from_verified()


@router.get('/blocker-summary')
def api_get_blocker_summary() -> Dict[str, Any]:
    return get_needs_review_blocker_breakdown()


@router.post('/reevaluate')
def api_reevaluate_needs_review(payload: Optional[Dict[str, Any]] = None, background: bool = False):
    body = payload or {}
    mode = str(body.get('mode') or '').strip().lower()
    reextract = bool(body.get('reextract_pdfs', False))
    limit_val = body.get('limit')
    limit = int(limit_val) if limit_val is not None else None

    if mode == 'python_then_ai':
        from ..services.smart_recover import run_smart_recover_waterfall
        job_key = 'smart_recover_verification'
        if background:
            started, job = start_ops_job(
                job_key,
                'Smart Retry Batch (Python → AI)',
                lambda: run_smart_recover_waterfall(
                    job_key,
                    limit=limit or 50,
                    auto_recompute=True,
                ),
                stage='python',
                source_hub='coverage',
                job_type='smart_recover',
            )
            return JSONResponse(
                status_code=202,
                content={'started': started, 'already_running': not started, 'job_key': job_key, 'job': job},
            )
        return run_smart_recover_waterfall(None, limit=limit or 50, auto_recompute=True)

    if background:
        started, job = start_ops_job(
            'reevaluate_queue',
            'Re-evaluate Review Queue',
            lambda: reevaluate_needs_review_reports(reextract_pdfs=reextract, limit=limit),
            stage='Re-evaluating needs_review reports',
        )
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'reevaluate_queue', 'job': job})

    return reevaluate_needs_review_reports(reextract_pdfs=reextract, limit=limit)
