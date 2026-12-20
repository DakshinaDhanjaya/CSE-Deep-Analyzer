import assert from 'node:assert/strict';
import test from 'node:test';
import { projectWeightsWithCap, runOptimizer, solveMonthlyXirrPct, type OptimizerCandidate } from './optimizerEngine.ts';

test('projectWeightsWithCap sums to 1 and respects cap', () => {
  const w = projectWeightsWithCap([0.9, 0.05, 0.03, 0.02], 0.4);
  const sum = w.reduce((a, b) => a + b, 0);
  assert.ok(Math.abs(sum - 1) < 1e-6);
  for (const wi of w) assert.ok(wi <= 0.4 + 1e-6);
});

test('solveMonthlyXirrPct computes realistic annualized rate', () => {
  const xirr = solveMonthlyXirrPct(100_000, 0, 12, 112_000);
  assert.ok(Math.abs(xirr - 12.0) < 0.2);
});

test('runOptimizer computes fees, WHT, and allocations cleanly', () => {
  const cands: OptimizerCandidate[] = [
    { symbol: 'A.N0000', name: 'A', sector: 'Banks', price: 100, composite: 72, rating: 'Buy', safetyTier: 'Safe', pe: 6, pb: 1, roe: 16, divYield: 5, annualizedReturn: 0.18, annualizedVol: 0.22, avgDailyTurnover: 1_000_000 },
    { symbol: 'B.N0000', name: 'B', sector: 'Materials', price: 50, composite: 68, rating: 'Buy', safetyTier: 'Safe', pe: 8, pb: 1.2, roe: 15, divYield: 4, annualizedReturn: 0.15, annualizedVol: 0.20, avgDailyTurnover: 1_000_000 },
    { symbol: 'C.N0000', name: 'C', sector: 'Utilities', price: 25, composite: 64, rating: 'Hold', safetyTier: 'Safe', pe: 7, pb: 1.1, roe: 14, divYield: 6, annualizedReturn: 0.14, annualizedVol: 0.18, avgDailyTurnover: 1_000_000 },
  ];
  const res = runOptimizer(cands, {
    capitalLkr: 500_000,
    monthlySipLkr: 0,
    horizonYears: 3,
    riskFreeRatePct: 9.0,
    includeCseFees: true,
    feeRatePct: 1.12,
    dividendWhtPct: 15.0,
    inflationPct: 5.5,
    equityTargetPct: 80,
    maxStockWeight: 0.5,
    maxSectorWeight: 0.8,
    maxHoldings: 3,
    excludeBanks: false,
    excludeDistressed: true,
    excludeIlliquid: true,
    strategy: 'max_sharpe',
    macroPreset: 'neutral',
    exporterTilt: 0,
    domesticTilt: 0,
    bankTilt: 0,
  });
  assert.equal(res.allocations.length, 3);
  assert.ok(res.totalFeesLkr > 0);
  assert.ok(res.netDivYieldPct < res.weightedDivYieldPct);
  const eqWt = res.allocations.reduce((a, r) => a + r.weight, 0);
  assert.ok(Math.abs(eqWt - 1.0) < 1e-6);
});
