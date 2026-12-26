/**
 * Institutional Client-Side Portfolio Optimizer for cloud-web.
 * Mirrors server/services/portfolio_optimizer.py logic faithfully:
 *  - Stage 2 Institutional Trap Shields (Beneish, Value Trap, Stale >18m, Illiquid/ZV60>0.35, MDD>=75, High Risk, Sell)
 *  - Unified Investability Blend (Composite + Investor Conviction + MoS + Safety + Tech + Liquidity + Crisis/Aristocrat bonuses)
 *  - Explicit Sector Diversification & Per-Sector Stock Slot Engine ("Pick 1 Stock" / "Pick 2 Stocks" + Backups)
 *  - Whole-share sizing with CSE 1.12% buy-side fee calculation, HHI diversification score, and wealth forecast
 *  - 100% null-safe for both pre-sync and post-sync Supabase rows.
 */

import type { ScreenerItem } from '../types.ts';
import { extractQuantInsights } from './quantInsights.ts';

export type OptRiskProfile = 'conservative' | 'balanced' | 'growth' | 'dividend';
export type OptMacroPreset = 'live' | 'easing' | 'neutral' | 'tightening';
export type OptRebalanceMode = 'new_portfolio' | 'fresh_capital' | 'full_rebalance';

export interface InstitutionalOptimizerConfig {
  capitalLkr: number;
  monthlySipLkr: number;
  horizonYears: number;
  riskFreeRatePct: number;
  feeRatePct: number;
  includeCseFees: boolean;
  dividendWhtPct: number;
  inflationPct: number;
  equityTargetPct: number;
  riskProfile: OptRiskProfile;
  targetHoldings: number;
  maxSectorWeightPct: number;
  maxStockWeightPct: number;
  excludeTraps: boolean;
  excludeBanks: boolean;
  safeModerateOnly: boolean;
  enableMacroOverlay: boolean;
  macroPreset: OptMacroPreset;
  rebalanceMode?: OptRebalanceMode;
  heldSymbols?: string[];
}

export const RISK_PROFILE_PRESETS: Record<
  OptRiskProfile,
  {
    label: string;
    desc: string;
    targetHoldings: number;
    maxSectorWeightPct: number;
    maxStockWeightPct: number;
    equityTargetPct: number;
    safeModerateOnly: boolean;
  }
> = {
  conservative: {
    label: 'Conservative',
    desc: 'Safe compounders, tight sector caps, lower drawdown focus',
    targetHoldings: 10,
    maxSectorWeightPct: 25,
    maxStockWeightPct: 12,
    equityTargetPct: 65,
    safeModerateOnly: true,
  },
  balanced: {
    label: 'Balanced',
    desc: 'Diversified core blend of value, safety & multi-year quality',
    targetHoldings: 8,
    maxSectorWeightPct: 30,
    maxStockWeightPct: 15,
    equityTargetPct: 80,
    safeModerateOnly: false,
  },
  growth: {
    label: 'Growth',
    desc: 'Higher conviction & upside MoS concentration across leaders',
    targetHoldings: 8,
    maxSectorWeightPct: 35,
    maxStockWeightPct: 20,
    equityTargetPct: 90,
    safeModerateOnly: false,
  },
  dividend: {
    label: 'Dividend Income',
    desc: 'Tilts toward sustainable cash-backed payouts & Aristocrats',
    targetHoldings: 8,
    maxSectorWeightPct: 30,
    maxStockWeightPct: 16,
    equityTargetPct: 75,
    safeModerateOnly: true,
  },
};

const SAFETY_BASE_SCORE: Record<string, number> = {
  Safe: 85,
  Moderate: 68,
  Caution: 45,
  'High Risk': 20,
};

const SEVERE_TRAP_FLAGS = new Set([
  'Negative Equity',
  'Going Concern / Audit Flag',
  'Altman Distress Zone',
  'Paper-Profit Trap',
]);

const BANK_SECTORS = new Set(['Banks', 'Diversified Financials', 'Insurance']);

export interface EnrichedCandidate {
  symbol: string;
  stem: string;
  name: string;
  sector: string;
  price: number;
  rating: string;
  safetyTier: string | null;
  confidence: string | null;
  composite: number;
  investorConviction: number | null;
  traderSetup: number | null;
  investabilityScore: number;
  mosPct: number | null;
  fairValue: number | null;
  targetPrice: number | null;
  netRrRatio: number | null;
  netRrBlockReason: string | null;
  macroRiskRewardRatio: number | null;
  macroPriceBear: number | null;
  macroPriceBase: number | null;
  macroPriceBull: number | null;
  macroDownsideRiskPct: number | null;
  actionStatus: string | null;
  marketStage: string | null;
  pe: number | null;
  divYieldPct: number;
  roePct: number | null;
  crisisSurvivalScore: number | null;
  dividendAristocrat: boolean;
  timelineTier: string | null;
  macroStance: string | null;
  macroImpactScore: number | null;
  expectedAnnualReturn: number;
  expectedVol: number;
  isTrap: boolean;
  trapReasons: string[];
  whyPicked: string;
}

export interface SectorAllocatedStock extends EnrichedCandidate {
  weightPct: number; // % of total equity allocation
  portfolioWeightPct: number; // % of total capital
  allocatedLkr: number;
  estimatedShares: number;
  estGrossCostLkr: number;
  estTransactionFeeLkr: number;
  estNetOutlayLkr: number;
}

export interface SectorPlanEntry {
  sector: string;
  targetWeightPct: number; // % of equity budget
  allocatedLkr: number;
  requiredStockCount: number;
  selectedStocks: SectorAllocatedStock[];
  backupStocks: EnrichedCandidate[];
  sectorMacroStance: string;
  capCompliant: boolean;
}

export interface ExclusionBreakdown {
  totalExcluded: number;
  beneish: number;
  valueTrap: number;
  stale: number;
  illiquid: number;
  crashMdd: number;
  highRisk: number;
  sellRating: number;
  stage34: number;
  safeFilter: number;
  banksExcluded: number;
}

export interface ForecastPoint {
  label: string;
  bearLkr: number;
  baseLkr: number;
  bullLkr: number;
}

export interface InstitutionalOptimizerResult {
  equityBudgetLkr: number;
  fixedIncomeLkr: number;
  totalInvestedLkr: number;
  totalFeesLkr: number;
  cashRemainderLkr: number;
  sectorCount: number;
  maxSectorActualPct: number;
  hhi: number;
  diversificationGrade: 'Excellent' | 'Good' | 'Moderate' | 'Concentrated';
  weightedComposite: number;
  weightedInvConviction: number | null;
  weightedMosPct: number | null;
  weightedDivYieldPct: number;
  weightedPe: number | null;
  weightedCrisisScore: number | null;
  safetyBreakdown: { safe: number; moderate: number; caution: number };
  expectedReturnPct: number;
  expectedVolPct: number;
  sharpeRatio: number;
  projectedXirrPct: number;
  exclusions: ExclusionBreakdown;
  sectorPlan: SectorPlanEntry[];
  holdings: SectorAllocatedStock[];
  forecast: ForecastPoint[];
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function baseStem(symbol: string): string {
  const dot = symbol.indexOf('.');
  return (dot > 0 ? symbol.slice(0, dot) : symbol).toUpperCase();
}

function buildWhyPicked(c: Omit<EnrichedCandidate, 'whyPicked'>): string {
  const parts: string[] = [];
  if (c.rating === 'Strong Buy' || c.rating === 'Buy') parts.push(c.rating);
  if (c.safetyTier) parts.push(c.safetyTier);
  if (c.mosPct !== null && c.mosPct >= 15) parts.push(`MoS ${c.mosPct.toFixed(0)}%`);
  if (c.investorConviction !== null && c.investorConviction >= 75) {
    parts.push(`Inv ${c.investorConviction.toFixed(0)}`);
  }
  if (c.crisisSurvivalScore !== null && c.crisisSurvivalScore >= 80) parts.push('Crisis Survivor');
  if (c.dividendAristocrat) parts.push('Div Aristocrat');
  else if (c.divYieldPct >= 5.5) parts.push(`${c.divYieldPct.toFixed(1)}% Yield`);
  return parts.slice(0, 4).join(' · ') || 'Top eligible rank in sector';
}

function computeMacroTilt(
  sector: string,
  preset: OptMacroPreset,
  enabled: boolean,
  liveMacroImpactScore?: number | null,
): number {
  if (!enabled) return 0;
  // Default ('live'): strictly honor synced per-stock macro_impact_score (-100..+100 -> [-5, +5])
  if (preset === 'live') {
    if (typeof liveMacroImpactScore === 'number' && Number.isFinite(liveMacroImpactScore)) {
      return clamp(liveMacroImpactScore * 0.05, -5.0, 5.0);
    }
    return 0;
  }
  if (preset === 'neutral') return 0;
  // Explicit opt-in what-if stress override presets only
  const isBank = BANK_SECTORS.has(sector);
  if (preset === 'easing') return isBank ? 4.5 : 2.0;
  return isBank ? -3.0 : -1.5;
}

export function runInstitutionalOptimizer(
  items: ScreenerItem[],
  cfg: InstitutionalOptimizerConfig
): InstitutionalOptimizerResult {
  const exclusions: ExclusionBreakdown = {
    totalExcluded: 0,
    beneish: 0,
    valueTrap: 0,
    stale: 0,
    illiquid: 0,
    crashMdd: 0,
    highRisk: 0,
    sellRating: 0,
    stage34: 0,
    safeFilter: 0,
    banksExcluded: 0,
  };

  const heldSet = new Set((cfg.heldSymbols || []).map((s) => s.toUpperCase()));
  const rebMode: OptRebalanceMode = cfg.rebalanceMode || 'new_portfolio';

  const eligible: EnrichedCandidate[] = [];

  for (const it of items) {
    if (it.price === null || !Number.isFinite(it.price) || it.price <= 0) continue;
    const raw = it as unknown as Record<string, any>;
    const q = extractQuantInsights(raw);
    const flags: string[] = Array.isArray(it.flags_json)
      ? it.flags_json.map(String)
      : Array.isArray(raw.flags)
        ? raw.flags.map(String)
        : [];
    const redFlags: string[] = Array.isArray(it.drivers_json?.red_flags) ? it.drivers_json!.red_flags!.map(String) : [];
    const isIlliquidFlag = Boolean(raw.illiquid) || flags.includes('Illiquid');
    const isZvIlliq = q.zeroVolRatio60d !== null && q.zeroVolRatio60d > 0.35;
    const isCrash = q.maxDrawdown252d !== null && q.maxDrawdown252d >= 75;
    const isHighRisk = it.safety_tier === 'High Risk';
    const isSell = it.rating === 'Sell' || it.rating === 'Strong Sell';
    const stageStr = it.market_stage || '';
    const isStage3 = stageStr.startsWith('Stage 3');
    const isStage4 = stageStr.startsWith('Stage 4');
    const isSevereFlag = flags.some((f) => SEVERE_TRAP_FLAGS.has(f)) || redFlags.some((f) => SEVERE_TRAP_FLAGS.has(f));

    const trapReasons: string[] = [];
    if (q.beneishFlag) trapReasons.push('Beneish');
    if (q.valueTrapFlag) trapReasons.push('Value Trap');
    if (q.severelyStale) trapReasons.push('Stale >18m');
    if (isIlliquidFlag || isZvIlliq) trapReasons.push('Illiquid');
    if (isCrash) trapReasons.push('MDD ≥75%');
    if (isHighRisk || isSevereFlag) trapReasons.push('High Risk');
    if (isSell) trapReasons.push(it.rating);
    if (isStage3) trapReasons.push('Stage 3 (Distribution)');
    if (isStage4) trapReasons.push('Stage 4 (Downtrend)');

    const isTrap = trapReasons.length > 0;

    if (cfg.excludeBanks && BANK_SECTORS.has(it.sector)) {
      exclusions.banksExcluded += 1;
      exclusions.totalExcluded += 1;
      continue;
    }

    if (cfg.excludeTraps && isTrap) {
      if (q.beneishFlag) exclusions.beneish += 1;
      else if (q.valueTrapFlag) exclusions.valueTrap += 1;
      else if (q.severelyStale) exclusions.stale += 1;
      else if (isIlliquidFlag || isZvIlliq) exclusions.illiquid += 1;
      else if (isCrash) exclusions.crashMdd += 1;
      else if (isHighRisk || isSevereFlag) exclusions.highRisk += 1;
      else if (isSell) exclusions.sellRating += 1;
      else if (isStage3 || isStage4) exclusions.stage34 += 1;
      exclusions.totalExcluded += 1;
      continue;
    }

    if (rebMode === 'fresh_capital' && heldSet.has(it.symbol.toUpperCase())) {
      continue;
    }

    if (cfg.safeModerateOnly && it.safety_tier !== 'Safe' && it.safety_tier !== 'Moderate') {
      exclusions.safeFilter += 1;
      exclusions.totalExcluded += 1;
      continue;
    }

    if (it.rating === 'Insufficient data' && (it.composite === null || it.composite === undefined)) {
      continue;
    }

    const composite = it.composite ?? 45;
    const baseSafe = SAFETY_BASE_SCORE[it.safety_tier ?? 'Moderate'] ?? 60;
    const confAdj = it.confidence === 'High' ? 8 : it.confidence === 'Medium' ? 3 : -6;
    const stockSafety = clamp(baseSafe + confAdj - redFlags.length * 4, 0, 100);
    const mosPct = it.mos_pct ?? null;
    const mosScore = mosPct !== null ? clamp(((mosPct + 30) / 80) * 100, 0, 100) : 50;
    const rawTechScore = typeof raw.tech_score === 'number' && Number.isFinite(raw.tech_score) ? raw.tech_score : null;
    const techSigLow = (it.tech_signal || '').toLowerCase();
    const techSigNorm = techSigLow.includes('strong bull')
      ? 85
      : techSigLow.includes('bull')
        ? 70
        : techSigLow.includes('strong bear')
          ? 15
          : techSigLow.includes('bear')
            ? 30
            : 50;
    const techNorm =
      rawTechScore !== null
        ? clamp(((rawTechScore + 100) / 200) * 100, 0, 100)
        : it.rs_rating !== null && Number.isFinite(it.rs_rating)
          ? clamp(0.55 * techSigNorm + 0.45 * clamp(it.rs_rating, 0, 100), 0, 100)
          : techSigNorm;
    const liqNorm = q.zeroVolRatio60d !== null ? clamp((1 - q.zeroVolRatio60d) * 100, 0, 100) : 75;
    const effInv = q.investorConviction !== null ? q.investorConviction : composite;

    let investability =
      0.26 * composite +
      0.16 * effInv +
      0.20 * mosScore +
      0.20 * stockSafety +
      0.10 * techNorm +
      0.08 * liqNorm;

    if (q.quarterlyDeterioration) investability -= 8.0;
    if (q.ivolAnnualized !== null && q.ivolAnnualized > 0.45) investability -= 6.0;
    if (q.crisisSurvival !== null && q.crisisSurvival >= 80) investability += 2.0;
    if (q.dividendAristocrat) investability += 2.0;
    if (cfg.riskProfile === 'dividend') {
      investability += clamp((it.div_yield ?? 0) * 1.1, 0, 10);
      if (q.dividendAristocrat) investability += 5.0;
    }
    investability += computeMacroTilt(it.sector || 'Unknown', cfg.macroPreset, cfg.enableMacroOverlay, it.macro_impact_score);
    investability = clamp(investability, 0, 100);

    const divYieldPct = it.div_yield ?? 0;
    const expRetRaw = it.annualized_return ?? (0.10 + (mosPct !== null ? clamp(mosPct / 300, -0.04, 0.12) : 0));
    const expRet = clamp(expRetRaw + (divYieldPct / 100) * (1 - cfg.dividendWhtPct / 100) * 0.25, -0.02, 0.28);
    const expVol = clamp(it.annualized_vol ?? 0.24, 0.10, 0.65);

    const partial: Omit<EnrichedCandidate, 'whyPicked'> = {
      symbol: it.symbol,
      stem: baseStem(it.symbol),
      name: it.name || it.symbol,
      sector: it.sector || 'Other',
      price: it.price,
      rating: it.rating || 'Hold',
      safetyTier: it.safety_tier ?? null,
      confidence: it.confidence ?? null,
      composite,
      investorConviction: q.investorConviction,
      traderSetup: q.traderSetup,
      investabilityScore: Math.round(investability * 10) / 10,
      mosPct,
      fairValue: it.fair_value ?? null,
      targetPrice: it.target_price ?? null,
      netRrRatio: it.net_rr_ratio ?? null,
      netRrBlockReason:
        typeof raw.net_rr_block_reason === 'string' && raw.net_rr_block_reason
          ? raw.net_rr_block_reason
          : it.net_rr_ratio == null
            ? it.rating === 'Sell' || it.rating === 'Strong Sell' || it.safety_tier === 'High Risk'
              ? 'Blocked: Sell/Risk'
              : it.fair_value != null && it.price != null && it.fair_value <= it.price * 1.023
                ? 'FV ≤ 1.023× Px'
                : 'No active R:R'
            : null,
      macroRiskRewardRatio:
        typeof raw.macro_risk_reward_ratio === 'number' && Number.isFinite(raw.macro_risk_reward_ratio)
          ? raw.macro_risk_reward_ratio
          : null,
      macroPriceBear: it.macro_price_bear ?? null,
      macroPriceBase: it.macro_price_base ?? null,
      macroPriceBull: it.macro_price_bull ?? null,
      macroDownsideRiskPct: it.macro_downside_risk_pct ?? null,
      actionStatus: it.action_status ?? null,
      marketStage: it.market_stage ?? null,
      pe: it.pe ?? null,
      divYieldPct,
      roePct: it.roe ?? null,
      crisisSurvivalScore: q.crisisSurvival,
      dividendAristocrat: q.dividendAristocrat,
      timelineTier: q.timelineTier,
      macroStance: it.macro_stance ?? null,
      macroImpactScore: it.macro_impact_score ?? null,
      expectedAnnualReturn: expRet,
      expectedVol: expVol,
      isTrap,
      trapReasons,
    };

    eligible.push({ ...partial, whyPicked: buildWhyPicked(partial) });
  }

  // Sort globally by investabilityScore (prefer .N0000 voting shares on ties)
  eligible.sort((a, b) => {
    if (b.investabilityScore !== a.investabilityScore) return b.investabilityScore - a.investabilityScore;
    return (a.symbol.endsWith('.N0000') ? 0 : 1) - (b.symbol.endsWith('.N0000') ? 0 : 1);
  });

  // Dedupe dual-class siblings (keep best-ranked class per stem)
  const seenStems = new Set<string>();
  const deduped: EnrichedCandidate[] = [];
  for (const c of eligible) {
    if (seenStems.has(c.stem)) continue;
    seenStems.add(c.stem);
    deduped.push(c);
  }

  // Group eligible candidates by sector
  const bySector = new Map<string, EnrichedCandidate[]>();
  for (const c of deduped) {
    const arr = bySector.get(c.sector) ?? [];
    arr.push(c);
    bySector.set(c.sector, arr);
  }

  const equityPct = clamp(cfg.equityTargetPct, 0, 100) / 100;
  const equityBudgetLkr = Math.max(0, cfg.capitalLkr * equityPct);
  const fixedIncomeLkr = Math.max(0, cfg.capitalLkr - equityBudgetLkr);

  const maxSlots = clamp(Math.round(cfg.targetHoldings), 3, 20);
  const maxSecWt = clamp(cfg.maxSectorWeightPct, 10, 80) / 100;
  const maxStkWt = clamp(cfg.maxStockWeightPct, 5, 50) / 100;

  // Max slots per sector respects sector cap
  const maxPerSector = Math.max(1, Math.min(3, Math.floor(maxSecWt / Math.max(0.05, 1 / maxSlots))));

  // Round-robin slot selection across top-ranked sectors (diversification-first)
  const rankedSectors = Array.from(bySector.entries())
    .sort((a, b) => {
      const aTop = a[1].slice(0, 2).reduce((s, x) => s + x.investabilityScore, 0) / Math.min(2, a[1].length);
      const bTop = b[1].slice(0, 2).reduce((s, x) => s + x.investabilityScore, 0) / Math.min(2, b[1].length);
      return bTop - aTop;
    })
    .map(([sec]) => sec);

  const pickedBySector = new Map<string, EnrichedCandidate[]>();
  const usedCount = new Map<string, number>();
  let totalPicked = 0;

  for (let round = 0; round < maxPerSector && totalPicked < maxSlots; round++) {
    for (const sec of rankedSectors) {
      if (totalPicked >= maxSlots) break;
      const list = bySector.get(sec) ?? [];
      const curIdx = usedCount.get(sec) ?? 0;
      if (curIdx >= list.length || curIdx >= maxPerSector) continue;
      const arr = pickedBySector.get(sec) ?? [];
      arr.push(list[curIdx]);
      pickedBySector.set(sec, arr);
      usedCount.set(sec, curIdx + 1);
      totalPicked += 1;
    }
  }

  // Weighting proportional to (investabilityScore^2) with iterative stock & sector caps
  const flatSelected: EnrichedCandidate[] = [];
  for (const [, arr] of pickedBySector.entries()) flatSelected.push(...arr);

  const rawWeights = new Map<string, number>();
  let wSum = 0;
  for (const c of flatSelected) {
    const rw = Math.pow(Math.max(10, c.investabilityScore), 1.6);
    rawWeights.set(c.symbol, rw);
    wSum += rw;
  }

  const weights = new Map<string, number>();
  for (const c of flatSelected) {
    weights.set(c.symbol, wSum > 0 ? (rawWeights.get(c.symbol) ?? 0) / wSum : 1 / Math.max(1, flatSelected.length));
  }

  // Enforce max stock weight and max sector weight iteratively
  for (let iter = 0; iter < 6; iter++) {
    for (const c of flatSelected) {
      if ((weights.get(c.symbol) ?? 0) > maxStkWt) weights.set(c.symbol, maxStkWt);
    }
    const secTotals = new Map<string, number>();
    for (const c of flatSelected) {
      secTotals.set(c.sector, (secTotals.get(c.sector) ?? 0) + (weights.get(c.symbol) ?? 0));
    }
    for (const [sec, tot] of secTotals.entries()) {
      if (tot > maxSecWt && tot > 0) {
        const scale = maxSecWt / tot;
        for (const c of flatSelected) {
          if (c.sector === sec) weights.set(c.symbol, (weights.get(c.symbol) ?? 0) * scale);
        }
      }
    }
    // Re-normalize remaining uncapped room so total approaches 1.0
    const curSum = Array.from(weights.values()).reduce((s, v) => s + v, 0);
    if (curSum > 0 && Math.abs(curSum - 1) > 0.001) {
      const factor = 1 / curSum;
      for (const c of flatSelected) {
        weights.set(c.symbol, Math.min(maxStkWt, (weights.get(c.symbol) ?? 0) * factor));
      }
    }
  }
  const finalSum = Array.from(weights.values()).reduce((s, v) => s + v, 0) || 1;

  // Build whole-share allocations & sector plan
  const feeMult = cfg.includeCseFees ? clamp(cfg.feeRatePct, 0, 10) / 100 : 0;
  let totalInvestedLkr = 0;
  let totalFeesLkr = 0;

  const sectorPlan: SectorPlanEntry[] = [];
  const allHoldings: SectorAllocatedStock[] = [];

  for (const [sec, picked] of pickedBySector.entries()) {
    const secAllocStocks: SectorAllocatedStock[] = [];
    let secTargetWtSum = 0;
    let secBudgetLkr = 0;

    for (const c of picked) {
      const eqWt = (weights.get(c.symbol) ?? 0) / finalSum;
      const targetLkr = equityBudgetLkr * eqWt;
      const costPerShareWithFee = c.price * (1 + feeMult);
      const shares = costPerShareWithFee > 0 ? Math.floor(targetLkr / costPerShareWithFee) : 0;
      const gross = shares * c.price;
      const fee = gross * feeMult;
      const netOutlay = gross + fee;
      totalInvestedLkr += gross;
      totalFeesLkr += fee;
      secTargetWtSum += eqWt * 100;
      secBudgetLkr += targetLkr;

      const stockRow: SectorAllocatedStock = {
        ...c,
        weightPct: Math.round(eqWt * 1000) / 10,
        portfolioWeightPct: cfg.capitalLkr > 0 ? Math.round((targetLkr / cfg.capitalLkr) * 1000) / 10 : 0,
        allocatedLkr: Math.round(targetLkr),
        estimatedShares: shares,
        estGrossCostLkr: Math.round(gross),
        estTransactionFeeLkr: Math.round(fee),
        estNetOutlayLkr: Math.round(netOutlay),
      };
      secAllocStocks.push(stockRow);
      allHoldings.push(stockRow);
    }

    const pickedSet = new Set(picked.map((x) => x.symbol));
    const backups = (bySector.get(sec) ?? []).filter((x) => !pickedSet.has(x.symbol)).slice(0, 2);
    const firstMacro = picked.find((p) => p.macroStance)?.macroStance || 'Neutral';

    sectorPlan.push({
      sector: sec,
      targetWeightPct: Math.round(secTargetWtSum * 10) / 10,
      allocatedLkr: Math.round(secBudgetLkr),
      requiredStockCount: picked.length,
      selectedStocks: secAllocStocks.sort((a, b) => b.weightPct - a.weightPct),
      backupStocks: backups,
      sectorMacroStance: firstMacro,
      capCompliant: secTargetWtSum <= cfg.maxSectorWeightPct + 0.5,
    });
  }

  sectorPlan.sort((a, b) => b.targetWeightPct - a.targetWeightPct);
  allHoldings.sort((a, b) => b.weightPct - a.weightPct);

  const cashRemainderLkr = Math.max(0, Math.round(equityBudgetLkr - totalInvestedLkr - totalFeesLkr));

  // Weighted Portfolio Analytics
  let wtComp = 0;
  let wtInvSum = 0;
  let wtInvWeight = 0;
  let wtMosSum = 0;
  let wtMosWeight = 0;
  let wtDiv = 0;
  let wtPeSum = 0;
  let wtPeWeight = 0;
  let wtCrisisSum = 0;
  let wtCrisisWeight = 0;
  let wtRet = 0;
  let wtVolRaw = 0;
  const safetyBreakdown = { safe: 0, moderate: 0, caution: 0 };

  for (const h of allHoldings) {
    const w = h.weightPct / 100;
    wtComp += w * h.composite;
    wtDiv += w * h.divYieldPct;
    wtRet += w * h.expectedAnnualReturn;
    wtVolRaw += w * h.expectedVol;
    if (h.investorConviction !== null) {
      wtInvSum += w * h.investorConviction;
      wtInvWeight += w;
    }
    if (h.mosPct !== null) {
      wtMosSum += w * h.mosPct;
      wtMosWeight += w;
    }
    if (h.pe !== null && h.pe > 0 && h.pe < 100) {
      wtPeSum += w * h.pe;
      wtPeWeight += w;
    }
    if (h.crisisSurvivalScore !== null) {
      wtCrisisSum += w * h.crisisSurvivalScore;
      wtCrisisWeight += w;
    }
    if (h.safetyTier === 'Safe') safetyBreakdown.safe += 1;
    else if (h.safetyTier === 'Moderate') safetyBreakdown.moderate += 1;
    else safetyBreakdown.caution += 1;
  }

  // Diversification HHI across sector weights (0..10000)
  const hhi = Math.round(sectorPlan.reduce((s, sp) => s + Math.pow(sp.targetWeightPct, 2), 0));
  const maxSectorActualPct = sectorPlan.length > 0 ? Math.max(...sectorPlan.map((s) => s.targetWeightPct)) : 0;
  const diversificationGrade: InstitutionalOptimizerResult['diversificationGrade'] =
    hhi <= 1800 && sectorPlan.length >= 5
      ? 'Excellent'
      : hhi <= 2500 && sectorPlan.length >= 4
      ? 'Good'
      : hhi <= 3500
      ? 'Moderate'
      : 'Concentrated';

  // Simple correlation diversification factor on portfolio vol
  const divBenefit = Math.max(0.62, Math.min(1, 0.55 + 0.45 / Math.sqrt(Math.max(1, sectorPlan.length))));
  const rfDec = cfg.riskFreeRatePct / 100;
  const blendedRet = equityPct * wtRet + (1 - equityPct) * rfDec;
  const blendedVol = equityPct * wtVolRaw * divBenefit;
  const sharpeRatio = blendedVol > 0.01 ? (blendedRet - rfDec) / blendedVol : 0;

  // Wealth forecast (bear / base / bull)
  const years = Math.max(0.5, cfg.horizonYears);
  const steps = Math.max(2, Math.round(years * 2));
  const forecast: ForecastPoint[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * years;
    const label = t === 0 ? 'Now' : `${t.toFixed(t % 1 === 0 ? 0 : 1)}y`;
    const compound = (rate: number) => {
      const lump = cfg.capitalLkr * Math.pow(1 + rate, t);
      const rM = rate / 12;
      const nM = t * 12;
      const sip = cfg.monthlySipLkr > 0 && rM > 0 ? cfg.monthlySipLkr * ((Math.pow(1 + rM, nM) - 1) / rM) : cfg.monthlySipLkr * nM;
      return Math.round(lump + sip);
    };
    forecast.push({
      label,
      bearLkr: compound(Math.max(-0.08, blendedRet - Math.max(0.06, blendedVol * 0.65))),
      baseLkr: compound(blendedRet),
      bullLkr: compound(blendedRet + Math.max(0.06, blendedVol * 0.65)),
    });
  }

  return {
    equityBudgetLkr: Math.round(equityBudgetLkr),
    fixedIncomeLkr: Math.round(fixedIncomeLkr),
    totalInvestedLkr: Math.round(totalInvestedLkr),
    totalFeesLkr: Math.round(totalFeesLkr),
    cashRemainderLkr,
    sectorCount: sectorPlan.length,
    maxSectorActualPct: Math.round(maxSectorActualPct * 10) / 10,
    hhi,
    diversificationGrade,
    weightedComposite: Math.round(wtComp * 10) / 10,
    weightedInvConviction: wtInvWeight > 0 ? Math.round((wtInvSum / wtInvWeight) * 10) / 10 : null,
    weightedMosPct: wtMosWeight > 0 ? Math.round((wtMosSum / wtMosWeight) * 10) / 10 : null,
    weightedDivYieldPct: Math.round(wtDiv * 100) / 100,
    weightedPe: wtPeWeight > 0 ? Math.round((wtPeSum / wtPeWeight) * 10) / 10 : null,
    weightedCrisisScore: wtCrisisWeight > 0 ? Math.round((wtCrisisSum / wtCrisisWeight) * 10) / 10 : null,
    safetyBreakdown,
    expectedReturnPct: Math.round(blendedRet * 1000) / 10,
    expectedVolPct: Math.round(blendedVol * 1000) / 10,
    sharpeRatio: Math.round(sharpeRatio * 100) / 100,
    projectedXirrPct: Math.round(blendedRet * 1000) / 10,
    exclusions,
    sectorPlan,
    holdings: allHoldings,
    forecast,
  };
}
