import assert from 'node:assert/strict';
import test from 'node:test';
import { buildMacroReferencePayload, safeHttpUrl, TOP10_MACRO_WEIGHTS } from './macroReference.ts';
import type { MacroOfficialIndicator } from '../types.ts';

test('safeHttpUrl strictly allowlists http and https URLs only', () => {
  assert.equal(safeHttpUrl('https://www.cbsl.gov.lk'), 'https://www.cbsl.gov.lk');
  assert.equal(safeHttpUrl('http://example.com/a'), 'http://example.com/a');
  assert.equal(safeHttpUrl('javascript:alert(1)'), null);
  assert.equal(safeHttpUrl('file:///etc/passwd'), null);
  assert.equal(safeHttpUrl('data:text/html,hi'), null);
  assert.equal(safeHttpUrl(null), null);
});

test('TOP10_MACRO_WEIGHTS sums exactly to 1.0', () => {
  const sum = Object.values(TOP10_MACRO_WEIGHTS).reduce((a, b) => a + b, 0);
  assert.ok(Math.abs(sum - 1.0) < 1e-9);
});

test('Software & Services negative FX beta turns FX weakness into tailwind with exact numerator/denominator ratio', () => {
  const now = new Date('2026-12-29T00:00:00Z');
  const indicators: MacroOfficialIndicator[] = [
    { key: 'cbsl_opr_pct', label: 'OPR', value: 9.0, text_value: null, unit: '%', as_of_date: '2026-12-29', source_org: 'CBSL', source_tier: 'Tier 1', source_url: 'https://www.cbsl.gov.lk', fetched_at: '2026-12-29T00:00:00Z' },
    { key: 'usd_lkr_spot', label: 'USD/LKR', value: 333.52, text_value: null, unit: 'LKR', as_of_date: '2026-12-29', source_org: 'CBSL', source_tier: 'Tier 1', source_url: 'https://www.cbsl.gov.lk', fetched_at: '2026-12-29T00:00:00Z' },
    { key: 'imf_eff_review', label: 'IMF EFF Review', value: null, text_value: 'Seventh Review Under the Extended Fund Facility', unit: '', as_of_date: '2026-12-20', source_org: 'IMF', source_tier: 'Tier 1', source_url: 'https://www.imf.org', fetched_at: '2026-12-29T00:00:00Z' },
    { key: 'political_regulatory_score', label: 'Pol/Reg', value: 0.3, text_value: null, unit: 'score', as_of_date: '2026-12-20', source_org: 'IMF', source_tier: 'Tier 1', source_url: 'https://www.imf.org', fetched_at: '2026-12-29T00:00:00Z' },
  ];
  const ref = buildMacroReferencePayload(indicators, null, [], now);
  const sw = ref.sectors['Software & Services'];
  assert.ok(sw);
  const fx = sw.contributions.find((c) => c.key === 'fx_usd_lkr');
  assert.ok(fx);
  assert.ok(fx.pillar_score < 0);
  assert.equal(fx.beta, -0.55);
  assert.ok(fx.display_pts > 0);
  assert.equal(fx.direction, 'positive');

  // Verify sum(display_pts / 10) / denominator matches raw_ratio
  const recomputedNum = sw.contributions.reduce((acc, c) => acc + c.display_pts / 10.0, 0);
  assert.ok(Math.abs(recomputedNum / sw.denominator - sw.raw_ratio) < 0.002);

  // Verify explicit deterministic fallback note when no news article matched
  assert.equal(sw.news_note, 'Driven by deterministic macro sensitivity formula (no specific news article matched)');
  assert.equal(ref.pillars.fx_usd_lkr.evidence_note, 'Driven by deterministic macro sensitivity formula (no specific news article matched)');

  // Verify political_regulatory keyword rule match
  const polEv = ref.pillars.political_regulatory.news_evidence;
  assert.equal(polEv.length, 1);
  assert.equal(polEv[0].rule, 'keyword "review" -> +0.30');
});
