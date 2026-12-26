import assert from 'node:assert/strict';
import test from 'node:test';
import { runInstitutionalOptimizer, type InstitutionalOptimizerConfig } from './portfolioOptimizer.ts';
import type { ScreenerItem } from '../types.ts';

function mkItem(overrides: Partial<ScreenerItem>): ScreenerItem {
  return {
    symbol: 'TEST.N0000',
    name: 'Test Corp',
    sector: 'Banks',
    is_sp_sl20: 1,
    fiscal_year_end_month: 12,
    market_cap: 50_000_000_000,
    price: 100,
    price_date: '2026-12-25',
    week_52_high: 120,
    week_52_low: 80,
    tv_ticker: 'TEST',
    eps_ttm: 20,
    composite: 78,
    base_composite: 78,
    rating: 'Buy',
    base_rating: 'Buy',
    rating_note: null,
    confidence: 'High',
    safety_tier: 'Safe',
    fair_value: 140,
    mos_pct: 28.6,
    base_mos_pct: 28.6,
    tech_signal: 'Bullish',
    action_status: 'BUY NOW (Aligned)',
    action_reason: 'Aligned',
    playbooks: [],
    market_stage: 'Stage 2 (Uptrend)',
    rs_rating: 75,
    rs_vs_aspi_63d_pct: 8.5,
    rvol_20d: 1.2,
    accum_ratio_10d: 1.3,
    smart_money_signal: 'Accumulation',
    pct_from_52w_high: -10,
    vcp_tightness: 0.7,
    entry_zone_low: 96,
    entry_zone_high: 102,
    stop_loss: 90,
    target_price: 135,
    net_rr_ratio: 2.5,
    net_upside_pct: 32,
    net_risk_pct: 12,
    pe: 5.0,
    pb: 0.9,
    roe: 18,
    net_margin: 22,
    debt_to_equity: 0.5,
    div_yield: 5.5,
    current_ratio: 1.5,
    altman_z: 3.0,
    piotroski_f: 7,
    annualized_return: 0.16,
    annualized_vol: 0.22,
    beta: 1.0,
    macro_impact_score: 0,
    macro_stance: 'Neutral',
    macro_drivers: '',
    flags_json: [],
    drivers_json: {},
    pillars_json: {},
    tech: null,
    qual: null,
    tech_tags: [],
    ...overrides,
  } as ScreenerItem;
}

const BASE_CFG: InstitutionalOptimizerConfig = {
  capitalLkr: 1_000_000,
  monthlySipLkr: 0,
  horizonYears: 3,
  riskFreeRatePct: 9.0,
  feeRatePct: 1.12,
  includeCseFees: true,
  dividendWhtPct: 15.0,
  inflationPct: 5.5,
  equityTargetPct: 100,
  riskProfile: 'balanced',
  targetHoldings: 4,
  maxSectorWeightPct: 40,
  maxStockWeightPct: 30,
  excludeTraps: true,
  excludeBanks: false,
  safeModerateOnly: false,
  enableMacroOverlay: true,
  macroPreset: 'live',
};

test('excludes both Stage 3 and Stage 4 stocks when trap shields enabled', () => {
  const items = [
    mkItem({ symbol: 'GOOD.N0000', sector: 'Banks', market_stage: 'Stage 2 (Uptrend)' }),
    mkItem({ symbol: 'STG3.N0000', sector: 'Capital Goods', market_stage: 'Stage 3 (Distribution)' }),
    mkItem({ symbol: 'STG4.N0000', sector: 'Retailing', market_stage: 'Stage 4 (Downtrend)' }),
  ];
  const res = runInstitutionalOptimizer(items, BASE_CFG);
  const syms = res.holdings.map((h) => h.symbol);
  assert.deepEqual(syms, ['GOOD.N0000']);
  assert.equal(res.exclusions.stage34, 2);
});

test('uses live synced macro_impact_score by default in live mode', () => {
  const tail = mkItem({ symbol: 'TAIL.N0000', sector: 'Consumer Services', macro_impact_score: 40, composite: 72 });
  const head = mkItem({ symbol: 'HEAD.N0000', sector: 'Retailing', macro_impact_score: -40, composite: 72 });
  const res = runInstitutionalOptimizer([tail, head], { ...BASE_CFG, macroPreset: 'live' });
  const tRow = res.holdings.find((h) => h.symbol === 'TAIL.N0000')!;
  const hRow = res.holdings.find((h) => h.symbol === 'HEAD.N0000')!;
  assert.ok(tRow.investabilityScore > hRow.investabilityScore);
});

test('fresh_capital rebalance mode skips already-held symbols', () => {
  const a = mkItem({ symbol: 'HELD.N0000', sector: 'Banks' });
  const b = mkItem({ symbol: 'NEWX.N0000', sector: 'Capital Goods' });
  const res = runInstitutionalOptimizer([a, b], {
    ...BASE_CFG,
    rebalanceMode: 'fresh_capital',
    heldSymbols: ['HELD.N0000'],
  });
  assert.deepEqual(res.holdings.map((h) => h.symbol), ['NEWX.N0000']);
});
