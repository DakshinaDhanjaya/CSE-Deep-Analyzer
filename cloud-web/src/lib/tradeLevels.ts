/**
 * Read-only mirror of server/services/trader_radar.py:
 *   - compute_net_rr_block_reason()
 *   - compute_reference_trade_levels()
 *
 * Strictly additive display helpers: NEVER alter persisted action_status,
 * target_price, net_rr_ratio, scores, or ratings.
 */

export const CSE_ROUND_TRIP_FEE_PCT = 2.24;
export const CSE_BREAKEVEN_HURDLE = 1.023;

export interface TradeLevelInput {
  net_rr_ratio?: number | null;
  stop_loss?: number | null;
  target_price?: number | null;
  fair_value?: number | null;
  rating?: string | null;
  safety_tier?: string | null;
  flags_json?: string[] | null;
  flags?: string[] | null;
  market_stage?: string | null;
  action_status?: string | null;
  drivers_json?: {
    red_flags?: string[] | null;
    value_trap_flag?: boolean | null;
  } | null;
  red_flags?: string[] | null;
}

export interface ReferenceTradeLevels {
  ref_stop_loss: number | null;
  ref_target_price: number | null;
  ref_net_rr_ratio: number | null;
  is_actionable_setup: boolean;
  setup_gate_reason: string | null;
}

function r2(v: number): number {
  return Math.round(v * 100) / 100;
}

function toFinite(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  return null;
}

export function computeNetRrBlockReason(
  score: TradeLevelInput | null | undefined,
  latestPrice?: number | null,
): string | null {
  if (!score) return 'No Data';
  const rr = toFinite(score.net_rr_ratio);
  if (rr != null && rr > 0) return null;

  const rating = String(score.rating || '');
  const safety = String(score.safety_tier || '');
  const flags = Array.isArray(score.flags_json)
    ? score.flags_json
    : Array.isArray(score.flags)
      ? score.flags
      : [];
  const stage = String(score.market_stage || '');
  const redFlags = Array.isArray(score.red_flags)
    ? score.red_flags
    : Array.isArray(score.drivers_json?.red_flags)
      ? score.drivers_json!.red_flags!
      : [];
  const vt = Boolean(score.drivers_json?.value_trap_flag);
  const fv = toFinite(score.fair_value);
  const price = toFinite(latestPrice);

  if (rating === 'Insufficient data') return 'No Data';
  if (rating === 'Sell' || rating === 'Strong Sell') return 'Sell';
  if (safety === 'High Risk') return 'High Risk';
  if (flags.includes('Severely stale filing (>18m)')) return 'Stale >18m';
  if (vt || redFlags.includes('Value Trap Risk')) return 'Value Trap';
  if (stage.startsWith('Stage 4')) return 'Stage 4';
  if (fv != null && price != null && price > 0 && fv <= price * CSE_BREAKEVEN_HURDLE) {
    return 'FV < Px';
  }
  if (rr != null && rr === 0) return 'FV < Px';
  if (fv == null && !stage.startsWith('Stage 2')) return 'No FV';
  return 'No Stop/Target';
}

export function computeReferenceTradeLevels(
  score: TradeLevelInput | null | undefined,
  latestPrice?: number | null,
): ReferenceTradeLevels {
  if (!score) {
    return {
      ref_stop_loss: null,
      ref_target_price: null,
      ref_net_rr_ratio: null,
      is_actionable_setup: false,
      setup_gate_reason: 'No Data',
    };
  }
  const sl = toFinite(score.stop_loss);
  const tgt = toFinite(score.target_price);
  const rr = toFinite(score.net_rr_ratio);
  const fv = toFinite(score.fair_value);
  const price = latestPrice != null && Number.isFinite(latestPrice) && latestPrice > 0
    ? latestPrice
    : null;

  const isActionable = rr != null && rr > 0;
  const gateReason = isActionable ? null : computeNetRrBlockReason(score, latestPrice);

  const refSl = sl != null ? r2(sl) : null;
  let refTgt = tgt != null ? r2(tgt) : null;
  if (refTgt == null && fv != null && price != null && fv > price * CSE_BREAKEVEN_HURDLE) {
    refTgt = r2(Math.min(fv, price * 2.0));
  }

  let refRr: number | null = isActionable ? r2(rr!) : null;
  if (refRr == null && refSl != null && refTgt != null && price != null && refSl < price) {
    const netUp = ((refTgt - price) / price) * 100.0 - CSE_ROUND_TRIP_FEE_PCT;
    const netRk = ((price - refSl) / price) * 100.0 + CSE_ROUND_TRIP_FEE_PCT;
    if (netRk > 0 && netUp > 0) {
      refRr = r2(Math.min(15.0, netUp / netRk));
    } else {
      refRr = 0.0;
    }
  }

  return {
    ref_stop_loss: refSl,
    ref_target_price: refTgt,
    ref_net_rr_ratio: refRr,
    is_actionable_setup: isActionable,
    setup_gate_reason: gateReason,
  };
}
