export type OptimizerStrategy =
  | 'max_sharpe'
  | 'min_vol'
  | 'quality_weighted'
  | 'high_dividend'
  | 'equal_weight'
  | 'risk_parity';

export type MacroPreset = 'easing' | 'neutral' | 'tightening';

export interface OptimizerCandidate {
  symbol: string;
  name: string;
  sector: string;
  price: number;
  composite: number;
  rating: string;
  safetyTier: string | null;
  pe: number | null;
  pb: number | null;
  roe: number | null;
  divYield: number; // percent e.g. 5.2
  annualizedReturn: number; // decimal e.g. 0.16
  annualizedVol: number; // decimal e.g. 0.24
  avgDailyTurnover: number;
}

export interface OptimizerConfig {
  capitalLkr: number;
  monthlySipLkr: number;
  horizonYears: number;
  riskFreeRatePct: number;
  includeCseFees: boolean;
  feeRatePct: number; // default 1.12%
  dividendWhtPct: number; // default 15.0%
  inflationPct: number; // default 5.5%
  equityTargetPct: number; // 0-100
  maxStockWeight: number; // 0.05-0.50
  maxSectorWeight: number; // 0.10-0.80
  maxHoldings: number; // 3-20
  excludeBanks: boolean;
  excludeDistressed: boolean;
  excludeIlliquid: boolean;
  strategy: OptimizerStrategy;
  macroPreset: MacroPreset;
  exporterTilt: number; // -0.10 .. +0.10
  domesticTilt: number; // -0.10 .. +0.10
  bankTilt: number; // -0.10 .. +0.10
  forcedSymbols?: string[];
}

export interface AllocationRow {
  symbol: string;
  name: string;
  sector: string;
  weight: number; // fraction of equity sleeve (sums to 1.0)
  totalWeight: number; // fraction of whole portfolio incl FI
  targetLkr: number;
  price: number;
  shares: number;
  allocatedLkr: number;
  estimatedFeeLkr: number;
  expectedReturnPct: number;
  volPct: number;
  divYieldPct: number;
  composite: number;
}

export interface ForecastPoint {
  year: number;
  label: string;
  bearLkr: number;
  baseLkr: number;
  bullLkr: number;
  realBaseLkr: number;
  contributedLkr: number;
}

export interface OptimizerResult {
  allocations: AllocationRow[];
  sectorExposure: Array<{ sector: string; weightPct: number }>;
  equityBudgetLkr: number;
  fixedIncomeLkr: number;
  totalAllocatedEquityLkr: number;
  totalFeesLkr: number;
  leftoverCashLkr: number;
  expectedReturnPct: number;
  expectedVolPct: number;
  sharpeRatio: number;
  weightedDivYieldPct: number;
  netDivYieldPct: number;
  weightedComposite: number;
  projectedXirrPct: number;
  forecast: ForecastPoint[];
}

export function isBankSector(sector: string): boolean {
  const s = sector.toLowerCase();
  return s.includes('bank') || s.includes('diversified financial') || s.includes('insurance');
}

export function isExporterSector(sector: string): boolean {
  const s = sector.toLowerCase();
  return s.includes('apparel') || s.includes('food, beverage') || s.includes('software') || s.includes('energy');
}

/**
 * Projects non-negative weights onto the simplex (sum = 1) with per-stock max cap.
 */
export function projectWeightsWithCap(raw: number[], maxWeight: number): number[] {
  const n = raw.length;
  if (n === 0) return [];
  const cap = Math.max(1 / n, Math.min(1, maxWeight));
  let w = raw.map((v) => (Number.isFinite(v) && v > 0 ? v : 0));
  const total = w.reduce((a, b) => a + b, 0);
  w = total > 0 ? w.map((v) => v / total) : w.map(() => 1 / n);

  for (let iter = 0; iter < 15; iter++) {
    let excess = 0;
    const freeIdx: number[] = [];
    for (let i = 0; i < n; i++) {
      if (w[i] > cap) {
        excess += w[i] - cap;
        w[i] = cap;
      } else if (w[i] < cap - 1e-9) {
        freeIdx.push(i);
      }
    }
    if (excess <= 1e-9 || freeIdx.length === 0) break;
    const freeSum = freeIdx.reduce((acc, idx) => acc + w[idx], 0);
    for (const idx of freeIdx) {
      w[idx] += freeSum > 0 ? excess * (w[idx] / freeSum) : excess / freeIdx.length;
    }
  }
  const finalSum = w.reduce((a, b) => a + b, 0);
  return finalSum > 0 ? w.map((v) => v / finalSum) : w.map(() => 1 / n);
}

export function solveMonthlyXirrPct(
  initialOutflow: number,
  monthlySip: number,
  months: number,
  terminalValue: number,
): number {
  if (months <= 0 || initialOutflow + monthlySip * months <= 0) return 0;
  const npv = (rm: number) => {
    let val = -initialOutflow;
    for (let m = 1; m <= months; m++) {
      if (monthlySip > 0) val -= monthlySip / Math.pow(1 + rm, m);
    }
    val += terminalValue / Math.pow(1 + rm, months);
    return val;
  };
  let lo = -0.2;
  let hi = 0.5;
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (npv(mid) > 0) lo = mid;
    else hi = mid;
  }
  const rm = (lo + hi) / 2;
  return (Math.pow(1 + rm, 12) - 1) * 100;
}

export function runOptimizer(candidates: OptimizerCandidate[], cfg: OptimizerConfig): OptimizerResult {
  const rf = cfg.riskFreeRatePct / 100;
  const feeRate = cfg.includeCseFees ? Math.max(0, cfg.feeRatePct) / 100 : 0;
  const whtRate = Math.max(0, Math.min(0.5, cfg.dividendWhtPct / 100));
  const infRate = Math.max(0, cfg.inflationPct / 100);
  const presetAdj = cfg.macroPreset === 'easing' ? 0.03 : cfg.macroPreset === 'tightening' ? -0.04 : 0;

  let pool = candidates.filter((c) => c.price > 0);
  const forcedSet = new Set((cfg.forcedSymbols || []).map((s) => s.toUpperCase()));
  if (forcedSet.size > 0) {
    const forced = pool.filter((c) => forcedSet.has(c.symbol.toUpperCase()));
    if (forced.length >= 2) pool = forced;
  } else {
    if (cfg.excludeBanks) pool = pool.filter((c) => !isBankSector(c.sector));
    if (cfg.excludeDistressed) {
      pool = pool.filter((c) => c.safetyTier !== 'High Risk' && c.rating !== 'Strong Sell');
    }
    if (cfg.excludeIlliquid) pool = pool.filter((c) => c.avgDailyTurnover >= 250_000 || c.avgDailyTurnover === 0);
  }

  // Apply macro tilt to expected return
  const tilted = pool.map((c) => {
    let adj = presetAdj;
    if (isBankSector(c.sector)) adj += cfg.bankTilt;
    else if (isExporterSector(c.sector)) adj += cfg.exporterTilt;
    else adj += cfg.domesticTilt;
    const baseRet = Math.max(-0.25, Math.min(0.45, c.annualizedReturn));
    const effRet = Math.max(0.01, Math.min(0.45, baseRet + adj));
    const effVol = Math.max(0.08, Math.min(0.85, c.annualizedVol || 0.24));
    return { ...c, effRet, effVol };
  });

  // Sort & pick up to maxHoldings
  const sorted = [...tilted].sort((a, b) => {
    switch (cfg.strategy) {
      case 'min_vol':
        return a.effVol - b.effVol;
      case 'high_dividend':
        return b.divYield - a.divYield;
      case 'max_sharpe':
        return (b.effRet - rf) / b.effVol - (a.effRet - rf) / a.effVol;
      default:
        return b.composite - a.composite;
    }
  });

  // Enforce simple sector diversification when selecting top candidates
  const chosen: typeof sorted = [];
  const sectorCounts = new Map<string, number>();
  const maxPerSectorCount = Math.max(2, Math.floor(cfg.maxHoldings * cfg.maxSectorWeight));
  for (const cand of sorted) {
    if (chosen.length >= cfg.maxHoldings) break;
    const cnt = sectorCounts.get(cand.sector) || 0;
    if (forcedSet.size === 0 && cnt >= maxPerSectorCount) continue;
    chosen.push(cand);
    sectorCounts.set(cand.sector, cnt + 1);
  }
  if (chosen.length === 0 && sorted.length > 0) chosen.push(...sorted.slice(0, Math.min(cfg.maxHoldings, sorted.length)));

  const rawWeights = chosen.map((c) => {
    switch (cfg.strategy) {
      case 'equal_weight':
        return 1;
      case 'min_vol':
        return 1 / Math.pow(c.effVol, 2);
      case 'risk_parity':
        return 1 / c.effVol;
      case 'high_dividend':
        return Math.max(0.1, c.divYield);
      case 'quality_weighted':
        return Math.max(1, Math.pow(Math.max(c.composite, 20), 2));
      case 'max_sharpe':
      default:
        return Math.max(0.05, (c.effRet - rf + 0.05) / Math.pow(c.effVol, 1.4));
    }
  });

  const weights = projectWeightsWithCap(rawWeights, cfg.maxStockWeight);
  const eqFrac = Math.max(0, Math.min(1, cfg.equityTargetPct / 100));
  const equityBudgetLkr = cfg.capitalLkr * eqFrac;
  const fixedIncomeLkr = cfg.capitalLkr - equityBudgetLkr;

  let totalAllocatedEquityLkr = 0;
  let totalFeesLkr = 0;
  const allocations: AllocationRow[] = chosen.map((c, idx) => {
    const w = weights[idx];
    const targetLkr = equityBudgetLkr * w;
    const netTarget = targetLkr / (1 + feeRate);
    const shares = Math.max(0, Math.floor(netTarget / c.price));
    const allocatedLkr = shares * c.price;
    const estimatedFeeLkr = allocatedLkr * feeRate;
    totalAllocatedEquityLkr += allocatedLkr;
    totalFeesLkr += estimatedFeeLkr;
    return {
      symbol: c.symbol,
      name: c.name,
      sector: c.sector,
      weight: w,
      totalWeight: w * eqFrac,
      targetLkr,
      price: c.price,
      shares,
      allocatedLkr,
      estimatedFeeLkr,
      expectedReturnPct: c.effRet * 100,
      volPct: c.effVol * 100,
      divYieldPct: c.divYield,
      composite: c.composite,
    };
  });

  const leftoverCashLkr = Math.max(0, equityBudgetLkr - totalAllocatedEquityLkr - totalFeesLkr);

  // Portfolio metrics (equity sleeve + fixed income blend)
  const eqRet = allocations.reduce((a, r) => a + r.weight * (r.expectedReturnPct / 100), 0);
  const weightedDivYieldPct = allocations.reduce((a, r) => a + r.weight * r.divYieldPct, 0);
  const netDivYieldPct = weightedDivYieldPct * (1 - whtRate);
  const weightedComposite = allocations.reduce((a, r) => a + r.weight * r.composite, 0);
  // Diversified vol estimate using average pairwise correlation ~0.35
  const sumVar = allocations.reduce((a, r) => a + Math.pow(r.weight * (r.volPct / 100), 2), 0);
  const sumWVol = allocations.reduce((a, r) => a + r.weight * (r.volPct / 100), 0);
  const eqVol = Math.sqrt(Math.max(0, 0.35 * Math.pow(sumWVol, 2) + 0.65 * sumVar));

  const blendedRet = eqFrac * (eqRet + netDivYieldPct / 100 - weightedDivYieldPct / 100) + (1 - eqFrac) * rf;
  const blendedVol = eqFrac * eqVol;
  const sharpeRatio = blendedVol > 1e-6 ? (blendedRet - rf) / blendedVol : 0;

  const sectorMap = new Map<string, number>();
  for (const r of allocations) {
    sectorMap.set(r.sector, (sectorMap.get(r.sector) || 0) + r.weight * 100);
  }
  const sectorExposure = Array.from(sectorMap.entries())
    .map(([sector, weightPct]) => ({ sector, weightPct }))
    .sort((a, b) => b.weightPct - a.weightPct);

  // Multi-horizon forecast
  const monthsTotal = Math.max(6, Math.round(cfg.horizonYears * 12));
  const yearsSteps = Math.max(1, Math.ceil(cfg.horizonYears));
  const forecast: ForecastPoint[] = [];
  const startCap = Math.max(0, cfg.capitalLkr - totalFeesLkr);
  const bearR = Math.max(-0.15, blendedRet - 0.8 * blendedVol);
  const bullR = blendedRet + 0.8 * blendedVol;

  const simVal = (annualR: number, mCount: number) => {
    const rm = Math.pow(1 + annualR, 1 / 12) - 1;
    let v = startCap;
    for (let m = 0; m < mCount; m++) {
      v = v * (1 + rm) + cfg.monthlySipLkr * (1 - feeRate * eqFrac);
    }
    return v * (1 - feeRate * eqFrac); // exit fee adjustment
  };

  for (let y = 0; y <= yearsSteps; y++) {
    const m = Math.min(monthsTotal, y * 12);
    const base = y === 0 ? cfg.capitalLkr : simVal(blendedRet, m);
    const bear = y === 0 ? cfg.capitalLkr : simVal(bearR, m);
    const bull = y === 0 ? cfg.capitalLkr : simVal(bullR, m);
    const realBase = base / Math.pow(1 + infRate, m / 12);
    const contributed = cfg.capitalLkr + cfg.monthlySipLkr * m;
    forecast.push({
      year: y,
      label: y === 0 ? 'Now' : `Yr ${y}`,
      bearLkr: Math.round(bear),
      baseLkr: Math.round(base),
      bullLkr: Math.round(bull),
      realBaseLkr: Math.round(realBase),
      contributedLkr: Math.round(contributed),
    });
  }

  const endBase = forecast[forecast.length - 1]?.baseLkr || cfg.capitalLkr;
  const projectedXirrPct = solveMonthlyXirrPct(cfg.capitalLkr, cfg.monthlySipLkr, monthsTotal, endBase);

  return {
    allocations,
    sectorExposure,
    equityBudgetLkr,
    fixedIncomeLkr,
    totalAllocatedEquityLkr,
    totalFeesLkr,
    leftoverCashLkr,
    expectedReturnPct: blendedRet * 100,
    expectedVolPct: blendedVol * 100,
    sharpeRatio,
    weightedDivYieldPct,
    netDivYieldPct,
    weightedComposite,
    projectedXirrPct,
    forecast,
  };
}
