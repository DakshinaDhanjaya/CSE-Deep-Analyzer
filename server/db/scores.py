import json
from typing import List, Optional
from ..models import CalibrationRecord, ScoreDriversPayload, ScoreRecord
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction


def ensure_scores_macro_columns(db) -> None:
    cols = {r['name'] for r in db.execute('PRAGMA table_info(scores)').fetchall()}
    if 'macro_impact_score' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_impact_score REAL')
    if 'macro_stance' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_stance TEXT')
    if 'macro_drivers' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_drivers TEXT')
    if 'macro_regime_version' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_regime_version TEXT')
    if 'macro_coverage' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_coverage REAL')
    if 'macro_adjustment_pts' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_adjustment_pts REAL')
    if 'macro_return_shift_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_return_shift_pct REAL')
    if 'macro_price_bear' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_price_bear REAL')
    if 'macro_price_base' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_price_base REAL')
    if 'macro_price_bull' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_price_bull REAL')
    if 'macro_upside_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_upside_pct REAL')
    if 'macro_downside_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_downside_pct REAL')
    if 'macro_downside_risk_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_downside_risk_pct REAL')
    if 'macro_risk_level' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_risk_level TEXT')
    if 'macro_risk_reward_ratio' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN macro_risk_reward_ratio REAL')
    if 'base_composite' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN base_composite REAL')
    if 'base_rating' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN base_rating TEXT')
    if 'base_mos_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN base_mos_pct REAL')
    if 'data_source' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN data_source TEXT')
    if 'fair_value' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN fair_value REAL')
    if 'mos_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN mos_pct REAL')
    if 'safety_tier' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN safety_tier TEXT')
    if 'tech_signal' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN tech_signal TEXT')
    if 'rating_note' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN rating_note TEXT')
    if 'rs_rating' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN rs_rating INTEGER')
    if 'rs_vs_aspi_63d_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN rs_vs_aspi_63d_pct REAL')
    if 'rvol_20d' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN rvol_20d REAL')
    if 'accum_ratio_10d' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN accum_ratio_10d REAL')
    if 'smart_money_signal' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN smart_money_signal TEXT')
    if 'market_stage' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN market_stage TEXT')
    if 'pct_from_52w_high' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN pct_from_52w_high REAL')
    if 'vcp_tightness' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN vcp_tightness REAL')
    if 'action_status' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN action_status TEXT')
    if 'action_reason' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN action_reason TEXT')
    if 'playbooks_json' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN playbooks_json TEXT')
    if 'entry_zone_low' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN entry_zone_low REAL')
    if 'entry_zone_high' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN entry_zone_high REAL')
    if 'stop_loss' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN stop_loss REAL')
    if 'target_price' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN target_price REAL')
    if 'net_rr_ratio' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN net_rr_ratio REAL')
    if 'net_upside_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN net_upside_pct REAL')
    if 'net_risk_pct' not in cols:
        db.execute('ALTER TABLE scores ADD COLUMN net_risk_pct REAL')


def _hydrate_score(row) -> ScoreRecord:
    keys = row.keys() if hasattr(row, 'keys') else ()
    return ScoreRecord(
        symbol=row['symbol'],
        composite=row['composite'],
        rating=row['rating'],
        confidence=row['confidence'],
        pillars=json.loads(row['pillars_json']),
        drivers=ScoreDriversPayload(**json.loads(row['drivers_json'])),
        flags=json.loads(row['flags_json']),
        report_period_used=row['report_period_used'],
        computed_at=row['computed_at'],
        macro_impact_score=row['macro_impact_score'] if 'macro_impact_score' in keys else None,
        macro_stance=row['macro_stance'] if 'macro_stance' in keys else None,
        macro_drivers=row['macro_drivers'] if 'macro_drivers' in keys else None,
        macro_regime_version=row['macro_regime_version'] if 'macro_regime_version' in keys else None,
        macro_coverage=row['macro_coverage'] if 'macro_coverage' in keys else None,
        macro_adjustment_pts=row['macro_adjustment_pts'] if 'macro_adjustment_pts' in keys else None,
        macro_return_shift_pct=row['macro_return_shift_pct'] if 'macro_return_shift_pct' in keys else None,
        macro_price_bear=row['macro_price_bear'] if 'macro_price_bear' in keys else None,
        macro_price_base=row['macro_price_base'] if 'macro_price_base' in keys else None,
        macro_price_bull=row['macro_price_bull'] if 'macro_price_bull' in keys else None,
        macro_upside_pct=row['macro_upside_pct'] if 'macro_upside_pct' in keys else None,
        macro_downside_pct=row['macro_downside_pct'] if 'macro_downside_pct' in keys else None,
        macro_downside_risk_pct=row['macro_downside_risk_pct'] if 'macro_downside_risk_pct' in keys else None,
        macro_risk_level=row['macro_risk_level'] if 'macro_risk_level' in keys else None,
        macro_risk_reward_ratio=row['macro_risk_reward_ratio'] if 'macro_risk_reward_ratio' in keys else None,
        base_composite=row['base_composite'] if 'base_composite' in keys else None,
        base_rating=row['base_rating'] if 'base_rating' in keys else None,
        base_mos_pct=row['base_mos_pct'] if 'base_mos_pct' in keys else None,
        data_source=row['data_source'] if 'data_source' in keys else None,
        fair_value=row['fair_value'] if 'fair_value' in keys else None,
        mos_pct=row['mos_pct'] if 'mos_pct' in keys else None,
        safety_tier=row['safety_tier'] if 'safety_tier' in keys else None,
        tech_signal=row['tech_signal'] if 'tech_signal' in keys else None,
        rating_note=row['rating_note'] if 'rating_note' in keys else None,
        rs_rating=row['rs_rating'] if 'rs_rating' in keys else None,
        rs_vs_aspi_63d_pct=row['rs_vs_aspi_63d_pct'] if 'rs_vs_aspi_63d_pct' in keys else None,
        rvol_20d=row['rvol_20d'] if 'rvol_20d' in keys else None,
        accum_ratio_10d=row['accum_ratio_10d'] if 'accum_ratio_10d' in keys else None,
        smart_money_signal=row['smart_money_signal'] if 'smart_money_signal' in keys else None,
        market_stage=row['market_stage'] if 'market_stage' in keys else None,
        pct_from_52w_high=row['pct_from_52w_high'] if 'pct_from_52w_high' in keys else None,
        vcp_tightness=row['vcp_tightness'] if 'vcp_tightness' in keys else None,
        action_status=row['action_status'] if 'action_status' in keys else None,
        action_reason=row['action_reason'] if 'action_reason' in keys else None,
        playbooks=json.loads(row['playbooks_json']) if ('playbooks_json' in keys and row['playbooks_json']) else [],
        entry_zone_low=row['entry_zone_low'] if 'entry_zone_low' in keys else None,
        entry_zone_high=row['entry_zone_high'] if 'entry_zone_high' in keys else None,
        stop_loss=row['stop_loss'] if 'stop_loss' in keys else None,
        target_price=row['target_price'] if 'target_price' in keys else None,
        net_rr_ratio=row['net_rr_ratio'] if 'net_rr_ratio' in keys else None,
        net_upside_pct=row['net_upside_pct'] if 'net_upside_pct' in keys else None,
        net_risk_pct=row['net_risk_pct'] if 'net_risk_pct' in keys else None,
    )


def get_score_by_symbol(symbol: str) -> Optional[ScoreRecord]:
    db = get_db()
    ensure_scores_macro_columns(db)
    canon = canonicalize_symbol(symbol)
    row = db.execute(
        'SELECT symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, report_period_used, computed_at, macro_impact_score, macro_stance, macro_drivers, macro_regime_version, macro_coverage, macro_adjustment_pts, macro_return_shift_pct, macro_price_bear, macro_price_base, macro_price_bull, macro_upside_pct, macro_downside_pct, macro_downside_risk_pct, macro_risk_level, macro_risk_reward_ratio, base_composite, base_rating, base_mos_pct, data_source, fair_value, mos_pct, safety_tier, tech_signal, rating_note, rs_rating, rs_vs_aspi_63d_pct, rvol_20d, accum_ratio_10d, smart_money_signal, market_stage, pct_from_52w_high, vcp_tightness, action_status, action_reason, playbooks_json, entry_zone_low, entry_zone_high, stop_loss, target_price, net_rr_ratio, net_upside_pct, net_risk_pct FROM scores WHERE symbol = ?',
        (canon,),
    ).fetchone()
    return _hydrate_score(row) if row else None


def list_all_scores() -> List[ScoreRecord]:
    db = get_db()
    ensure_scores_macro_columns(db)
    rows = db.execute(
        'SELECT symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, report_period_used, computed_at, macro_impact_score, macro_stance, macro_drivers, macro_regime_version, macro_coverage, macro_adjustment_pts, macro_return_shift_pct, macro_price_bear, macro_price_base, macro_price_bull, macro_upside_pct, macro_downside_pct, macro_downside_risk_pct, macro_risk_level, macro_risk_reward_ratio, base_composite, base_rating, base_mos_pct, data_source, fair_value, mos_pct, safety_tier, tech_signal, rating_note, rs_rating, rs_vs_aspi_63d_pct, rvol_20d, accum_ratio_10d, smart_money_signal, market_stage, pct_from_52w_high, vcp_tightness, action_status, action_reason, playbooks_json, entry_zone_low, entry_zone_high, stop_loss, target_price, net_rr_ratio, net_upside_pct, net_risk_pct FROM scores ORDER BY COALESCE(composite, -1) DESC'
    ).fetchall()
    return [_hydrate_score(r) for r in rows]


def _mark_table_pending(db, table_name: str, where_col: str, where_val: str, now_iso: str) -> None:
    cols = {r['name'] for r in db.execute(f'PRAGMA table_info([{table_name}])').fetchall()}
    if 'sync_status' in cols:
        db.execute(
            f"UPDATE [{table_name}] SET sync_status = 'pending', updated_at = ? WHERE [{where_col}] = ?",
            (now_iso, where_val),
        )


def upsert_score(score: ScoreRecord) -> None:
    db = get_db()
    ensure_scores_macro_columns(db)
    canon = canonicalize_symbol(score.symbol)
    with transaction(db):
        db.execute(
            """INSERT INTO scores (symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, report_period_used, computed_at, macro_impact_score, macro_stance, macro_drivers, macro_regime_version, macro_coverage, macro_adjustment_pts, macro_return_shift_pct, macro_price_bear, macro_price_base, macro_price_bull, macro_upside_pct, macro_downside_pct, macro_downside_risk_pct, macro_risk_level, macro_risk_reward_ratio, base_composite, base_rating, base_mos_pct, data_source, fair_value, mos_pct, safety_tier, tech_signal, rating_note, rs_rating, rs_vs_aspi_63d_pct, rvol_20d, accum_ratio_10d, smart_money_signal, market_stage, pct_from_52w_high, vcp_tightness, action_status, action_reason, playbooks_json, entry_zone_low, entry_zone_high, stop_loss, target_price, net_rr_ratio, net_upside_pct, net_risk_pct)
               VALUES (:symbol, :composite, :rating, :confidence, :pillars_json, :drivers_json, :flags_json, :report_period_used, :computed_at, :macro_impact_score, :macro_stance, :macro_drivers, :macro_regime_version, :macro_coverage, :macro_adjustment_pts, :macro_return_shift_pct, :macro_price_bear, :macro_price_base, :macro_price_bull, :macro_upside_pct, :macro_downside_pct, :macro_downside_risk_pct, :macro_risk_level, :macro_risk_reward_ratio, :base_composite, :base_rating, :base_mos_pct, :data_source, :fair_value, :mos_pct, :safety_tier, :tech_signal, :rating_note, :rs_rating, :rs_vs_aspi_63d_pct, :rvol_20d, :accum_ratio_10d, :smart_money_signal, :market_stage, :pct_from_52w_high, :vcp_tightness, :action_status, :action_reason, :playbooks_json, :entry_zone_low, :entry_zone_high, :stop_loss, :target_price, :net_rr_ratio, :net_upside_pct, :net_risk_pct)
               ON CONFLICT(symbol) DO UPDATE SET
                 composite = excluded.composite,
                 rating = excluded.rating,
                 confidence = excluded.confidence,
                 pillars_json = excluded.pillars_json,
                 drivers_json = excluded.drivers_json,
                 flags_json = excluded.flags_json,
                 report_period_used = excluded.report_period_used,
                 computed_at = excluded.computed_at,
                 macro_impact_score = excluded.macro_impact_score,
                 macro_stance = excluded.macro_stance,
                 macro_drivers = excluded.macro_drivers,
                 macro_regime_version = excluded.macro_regime_version,
                 macro_coverage = excluded.macro_coverage,
                 macro_adjustment_pts = excluded.macro_adjustment_pts,
                 macro_return_shift_pct = excluded.macro_return_shift_pct,
                 macro_price_bear = excluded.macro_price_bear,
                 macro_price_base = excluded.macro_price_base,
                 macro_price_bull = excluded.macro_price_bull,
                 macro_upside_pct = excluded.macro_upside_pct,
                 macro_downside_pct = excluded.macro_downside_pct,
                 macro_downside_risk_pct = excluded.macro_downside_risk_pct,
                 macro_risk_level = excluded.macro_risk_level,
                 macro_risk_reward_ratio = excluded.macro_risk_reward_ratio,
                 base_composite = excluded.base_composite,
                 base_rating = excluded.base_rating,
                 base_mos_pct = excluded.base_mos_pct,
                 data_source = excluded.data_source,
                 fair_value = excluded.fair_value,
                 mos_pct = excluded.mos_pct,
                 safety_tier = excluded.safety_tier,
                 tech_signal = excluded.tech_signal,
                 rating_note = excluded.rating_note,
                 rs_rating = excluded.rs_rating,
                 rs_vs_aspi_63d_pct = excluded.rs_vs_aspi_63d_pct,
                 rvol_20d = excluded.rvol_20d,
                 accum_ratio_10d = excluded.accum_ratio_10d,
                 smart_money_signal = excluded.smart_money_signal,
                 market_stage = excluded.market_stage,
                 pct_from_52w_high = excluded.pct_from_52w_high,
                 vcp_tightness = excluded.vcp_tightness,
                 action_status = excluded.action_status,
                 action_reason = excluded.action_reason,
                 playbooks_json = excluded.playbooks_json,
                 entry_zone_low = excluded.entry_zone_low,
                 entry_zone_high = excluded.entry_zone_high,
                 stop_loss = excluded.stop_loss,
                 target_price = excluded.target_price,
                 net_rr_ratio = excluded.net_rr_ratio,
                 net_upside_pct = excluded.net_upside_pct,
                 net_risk_pct = excluded.net_risk_pct""",
            {
                'symbol': canon,
                'composite': score.composite,
                'rating': score.rating,
                'confidence': score.confidence,
                'pillars_json': json.dumps({k: v.model_dump() for k, v in score.pillars.items()}),
                'drivers_json': json.dumps(score.drivers.model_dump()),
                'flags_json': json.dumps(score.flags),
                'report_period_used': score.report_period_used,
                'computed_at': score.computed_at,
                'macro_impact_score': score.macro_impact_score,
                'macro_stance': score.macro_stance,
                'macro_drivers': score.macro_drivers,
                'macro_regime_version': score.macro_regime_version,
                'macro_coverage': score.macro_coverage,
                'macro_adjustment_pts': score.macro_adjustment_pts,
                'macro_return_shift_pct': score.macro_return_shift_pct,
                'macro_price_bear': score.macro_price_bear,
                'macro_price_base': score.macro_price_base,
                'macro_price_bull': score.macro_price_bull,
                'macro_upside_pct': score.macro_upside_pct,
                'macro_downside_pct': score.macro_downside_pct,
                'macro_downside_risk_pct': score.macro_downside_risk_pct,
                'macro_risk_level': score.macro_risk_level,
                'macro_risk_reward_ratio': score.macro_risk_reward_ratio,
                'base_composite': score.base_composite,
                'base_rating': score.base_rating,
                'base_mos_pct': score.base_mos_pct,
                'data_source': score.data_source,
                'fair_value': score.fair_value,
                'mos_pct': score.mos_pct,
                'safety_tier': score.safety_tier,
                'tech_signal': score.tech_signal,
                'rating_note': score.rating_note,
                'rs_rating': score.rs_rating,
                'rs_vs_aspi_63d_pct': score.rs_vs_aspi_63d_pct,
                'rvol_20d': score.rvol_20d,
                'accum_ratio_10d': score.accum_ratio_10d,
                'smart_money_signal': score.smart_money_signal,
                'market_stage': score.market_stage,
                'pct_from_52w_high': score.pct_from_52w_high,
                'vcp_tightness': score.vcp_tightness,
                'action_status': score.action_status,
                'action_reason': score.action_reason,
                'playbooks_json': json.dumps(score.playbooks or []),
                'entry_zone_low': score.entry_zone_low,
                'entry_zone_high': score.entry_zone_high,
                'stop_loss': score.stop_loss,
                'target_price': score.target_price,
                'net_rr_ratio': score.net_rr_ratio,
                'net_upside_pct': score.net_upside_pct,
                'net_risk_pct': score.net_risk_pct,
            },
        )
        _mark_table_pending(db, 'scores', 'symbol', canon, score.computed_at)


def upsert_scores_bulk(
    scores: List[ScoreRecord],
    calibration: Optional[CalibrationRecord] = None,
    chunk_size: int = 40,
) -> int:
    db = get_db()
    ensure_scores_macro_columns(db)
    step = max(1, int(chunk_size))
    for i in range(0, len(scores), step):
        batch = scores[i : i + step]
        with transaction(db):
            for score in batch:
                db.execute(
                    """INSERT INTO scores (symbol, composite, rating, confidence, pillars_json, drivers_json, flags_json, report_period_used, computed_at, macro_impact_score, macro_stance, macro_drivers, macro_regime_version, macro_coverage, macro_adjustment_pts, macro_return_shift_pct, macro_price_bear, macro_price_base, macro_price_bull, macro_upside_pct, macro_downside_pct, macro_downside_risk_pct, macro_risk_level, macro_risk_reward_ratio, base_composite, base_rating, base_mos_pct, data_source, fair_value, mos_pct, safety_tier, tech_signal, rating_note, rs_rating, rs_vs_aspi_63d_pct, rvol_20d, accum_ratio_10d, smart_money_signal, market_stage, pct_from_52w_high, vcp_tightness, action_status, action_reason, playbooks_json, entry_zone_low, entry_zone_high, stop_loss, target_price, net_rr_ratio, net_upside_pct, net_risk_pct)
                       VALUES (:symbol, :composite, :rating, :confidence, :pillars_json, :drivers_json, :flags_json, :report_period_used, :computed_at, :macro_impact_score, :macro_stance, :macro_drivers, :macro_regime_version, :macro_coverage, :macro_adjustment_pts, :macro_return_shift_pct, :macro_price_bear, :macro_price_base, :macro_price_bull, :macro_upside_pct, :macro_downside_pct, :macro_downside_risk_pct, :macro_risk_level, :macro_risk_reward_ratio, :base_composite, :base_rating, :base_mos_pct, :data_source, :fair_value, :mos_pct, :safety_tier, :tech_signal, :rating_note, :rs_rating, :rs_vs_aspi_63d_pct, :rvol_20d, :accum_ratio_10d, :smart_money_signal, :market_stage, :pct_from_52w_high, :vcp_tightness, :action_status, :action_reason, :playbooks_json, :entry_zone_low, :entry_zone_high, :stop_loss, :target_price, :net_rr_ratio, :net_upside_pct, :net_risk_pct)
                       ON CONFLICT(symbol) DO UPDATE SET
                         composite = excluded.composite,
                         rating = excluded.rating,
                         confidence = excluded.confidence,
                         pillars_json = excluded.pillars_json,
                         drivers_json = excluded.drivers_json,
                         flags_json = excluded.flags_json,
                         report_period_used = excluded.report_period_used,
                         computed_at = excluded.computed_at,
                         macro_impact_score = excluded.macro_impact_score,
                         macro_stance = excluded.macro_stance,
                         macro_drivers = excluded.macro_drivers,
                         macro_regime_version = excluded.macro_regime_version,
                         macro_coverage = excluded.macro_coverage,
                         macro_adjustment_pts = excluded.macro_adjustment_pts,
                         macro_return_shift_pct = excluded.macro_return_shift_pct,
                         macro_price_bear = excluded.macro_price_bear,
                         macro_price_base = excluded.macro_price_base,
                         macro_price_bull = excluded.macro_price_bull,
                         macro_upside_pct = excluded.macro_upside_pct,
                         macro_downside_pct = excluded.macro_downside_pct,
                         macro_downside_risk_pct = excluded.macro_downside_risk_pct,
                         macro_risk_level = excluded.macro_risk_level,
                         macro_risk_reward_ratio = excluded.macro_risk_reward_ratio,
                         base_composite = excluded.base_composite,
                         base_rating = excluded.base_rating,
                         base_mos_pct = excluded.base_mos_pct,
                         data_source = excluded.data_source,
                         fair_value = excluded.fair_value,
                         mos_pct = excluded.mos_pct,
                         safety_tier = excluded.safety_tier,
                         tech_signal = excluded.tech_signal,
                         rating_note = excluded.rating_note,
                         rs_rating = excluded.rs_rating,
                         rs_vs_aspi_63d_pct = excluded.rs_vs_aspi_63d_pct,
                         rvol_20d = excluded.rvol_20d,
                         accum_ratio_10d = excluded.accum_ratio_10d,
                         smart_money_signal = excluded.smart_money_signal,
                         market_stage = excluded.market_stage,
                         pct_from_52w_high = excluded.pct_from_52w_high,
                         vcp_tightness = excluded.vcp_tightness,
                         action_status = excluded.action_status,
                         action_reason = excluded.action_reason,
                         playbooks_json = excluded.playbooks_json,
                         entry_zone_low = excluded.entry_zone_low,
                         entry_zone_high = excluded.entry_zone_high,
                         stop_loss = excluded.stop_loss,
                         target_price = excluded.target_price,
                         net_rr_ratio = excluded.net_rr_ratio,
                         net_upside_pct = excluded.net_upside_pct,
                         net_risk_pct = excluded.net_risk_pct""",
                    {
                        'symbol': canonicalize_symbol(score.symbol),
                        'composite': score.composite,
                        'rating': score.rating,
                        'confidence': score.confidence,
                        'pillars_json': json.dumps({k: v.model_dump() for k, v in score.pillars.items()}),
                        'drivers_json': json.dumps(score.drivers.model_dump()),
                        'flags_json': json.dumps(score.flags),
                        'report_period_used': score.report_period_used,
                        'computed_at': score.computed_at,
                        'macro_impact_score': score.macro_impact_score,
                        'macro_stance': score.macro_stance,
                        'macro_drivers': score.macro_drivers,
                        'macro_regime_version': score.macro_regime_version,
                        'macro_coverage': score.macro_coverage,
                        'macro_adjustment_pts': score.macro_adjustment_pts,
                        'macro_return_shift_pct': score.macro_return_shift_pct,
                        'macro_price_bear': score.macro_price_bear,
                        'macro_price_base': score.macro_price_base,
                        'macro_price_bull': score.macro_price_bull,
                        'macro_upside_pct': score.macro_upside_pct,
                        'macro_downside_pct': score.macro_downside_pct,
                        'macro_downside_risk_pct': score.macro_downside_risk_pct,
                        'macro_risk_level': score.macro_risk_level,
                        'macro_risk_reward_ratio': score.macro_risk_reward_ratio,
                        'base_composite': score.base_composite,
                        'base_rating': score.base_rating,
                        'base_mos_pct': score.base_mos_pct,
                        'data_source': score.data_source,
                        'fair_value': score.fair_value,
                        'mos_pct': score.mos_pct,
                        'safety_tier': score.safety_tier,
                        'tech_signal': score.tech_signal,
                        'rating_note': score.rating_note,
                        'rs_rating': score.rs_rating,
                        'rs_vs_aspi_63d_pct': score.rs_vs_aspi_63d_pct,
                        'rvol_20d': score.rvol_20d,
                        'accum_ratio_10d': score.accum_ratio_10d,
                        'smart_money_signal': score.smart_money_signal,
                        'market_stage': score.market_stage,
                        'pct_from_52w_high': score.pct_from_52w_high,
                        'vcp_tightness': score.vcp_tightness,
                        'action_status': score.action_status,
                        'action_reason': score.action_reason,
                        'playbooks_json': json.dumps(score.playbooks or []),
                        'entry_zone_low': score.entry_zone_low,
                        'entry_zone_high': score.entry_zone_high,
                        'stop_loss': score.stop_loss,
                        'target_price': score.target_price,
                        'net_rr_ratio': score.net_rr_ratio,
                        'net_upside_pct': score.net_upside_pct,
                        'net_risk_pct': score.net_risk_pct,
                    },
                )
                _mark_table_pending(db, 'scores', 'symbol', canonicalize_symbol(score.symbol), score.computed_at)
    if calibration is not None:
        with transaction(db):
            db.execute(
                """INSERT INTO calibration (id, active_basis, cutoffs_json, distribution_json, computed_at)
                   VALUES (1, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     active_basis = excluded.active_basis,
                     cutoffs_json = excluded.cutoffs_json,
                     distribution_json = excluded.distribution_json,
                     computed_at = excluded.computed_at""",
                (
                    calibration.active_basis,
                    json.dumps(calibration.cutoffs.model_dump()),
                    json.dumps(calibration.distribution),
                    calibration.computed_at,
                ),
            )
            _mark_table_pending(db, 'calibration', 'id', '1', calibration.computed_at)
    return len(scores)
