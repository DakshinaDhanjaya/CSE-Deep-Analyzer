from datetime import datetime, timezone
from typing import List
from ..db.extraction_cache import get_cached_value, set_cached_value
from ..models import AnnouncementRecord, CompanyRecord, ScoreExplanation, ScoreRecord


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def explain_score_locally(
    company: CompanyRecord,
    score: ScoreRecord,
    announcements: List[AnnouncementRecord],
) -> ScoreExplanation:
    cache_key = f'explain:{score.symbol}:{score.computed_at}'
    cached = get_cached_value(cache_key)
    if cached and isinstance(cached.get('value'), dict):
        return ScoreExplanation(**cached['value'])

    comp_str = f'{score.composite:.1f}/100' if score.composite is not None else 'N/A'
    period_str = score.report_period_used or 'no verified financial period'
    summary = (
        f'{company.name} ({company.symbol}) holds a {score.rating} quantitative rating '
        f'with composite score {comp_str} ({score.confidence} confidence), based on {period_str}.'
    )

    pillar_notes: List[str] = []
    for p in score.pillars.values():
        score_txt = f'{p.score:.1f}/100' if p.score is not None else 'Not computable'
        cov_txt = f'{round((p.coverage or 0) * 100)}%' if p.coverage is not None else '0%'
        pillar_notes.append(f'{p.label}: {score_txt} (coverage {cov_txt}, weight {p.effective_weight}%)')

    risks: List[str] = list(score.flags)
    for ov in score.drivers.overrides:
        if ov not in risks:
            risks.append(ov)
    for ann in announcements[:3]:
        if ann.category in ('going_concern', 'profit_warning', 'rights_issue'):
            risks.append(f'Announcement ({ann.published_at}): {ann.title}')
    if not risks:
        risks = ['No critical risk flags triggered.']

    explanation = ScoreExplanation(
        summary=summary,
        pillar_notes=pillar_notes,
        risks=risks,
        generated_at=_now_iso(),
    )
    set_cached_value(cache_key, explanation.model_dump())
    return explanation
