import assert from 'node:assert/strict';
import test from 'node:test';
import { computeNetRrBlockReason, computeReferenceTradeLevels } from './tradeLevels.ts';

test('Stage 4 gated stock exposes additive Ref SL/Target/Net R:R without altering action gate', () => {
  const out = computeReferenceTradeLevels(
    {
      rating: 'Buy',
      safety_tier: 'Safe',
      market_stage: 'Stage 4 (Downtrend)',
      action_status: 'WAIT FOR BREAKOUT',
      stop_loss: 194.34,
      target_price: null,
      net_rr_ratio: null,
      fair_value: 344.36,
    },
    206.75,
  );
  assert.equal(out.is_actionable_setup, false);
  assert.equal(out.setup_gate_reason, 'Stage 4');
  assert.equal(out.ref_stop_loss, 194.34);
  assert.equal(out.ref_target_price, 344.36);
  assert.equal(out.ref_net_rr_ratio, 7.8);
});

test('Partial SL-only stock keeps target/net R:R null while surfacing SL', () => {
  const out = computeReferenceTradeLevels(
    {
      rating: 'Hold',
      safety_tier: 'Moderate',
      market_stage: 'Stage 3 (Topping)',
      stop_loss: 85.0,
      target_price: null,
      net_rr_ratio: null,
      fair_value: 90.0, // <= 100 * 1.023
    },
    100.0,
  );
  assert.equal(out.is_actionable_setup, false);
  assert.equal(out.setup_gate_reason, 'FV < Px');
  assert.equal(out.ref_stop_loss, 85.0);
  assert.equal(out.ref_target_price, null);
  assert.equal(out.ref_net_rr_ratio, null);
});

test('Actionable BUY NOW setup passes through unchanged', () => {
  const out = computeReferenceTradeLevels(
    {
      rating: 'Strong Buy',
      safety_tier: 'Safe',
      market_stage: 'Stage 2 (Uptrend)',
      action_status: 'BUY NOW (Aligned)',
      stop_loss: 90.0,
      target_price: 130.0,
      net_rr_ratio: 2.27,
      fair_value: 140.0,
    },
    100.0,
  );
  assert.equal(out.is_actionable_setup, true);
  assert.equal(out.setup_gate_reason, null);
  assert.equal(out.ref_stop_loss, 90.0);
  assert.equal(out.ref_target_price, 130.0);
  assert.equal(out.ref_net_rr_ratio, 2.27);
});

test('computeNetRrBlockReason unconditionally returns Stage 4 for Stage 4 stocks', () => {
  assert.equal(
    computeNetRrBlockReason(
      {
        rating: 'Hold',
        safety_tier: 'Safe',
        market_stage: 'Stage 4 (Downtrend)',
        action_status: 'WAIT FOR BREAKOUT',
        net_rr_ratio: null,
        fair_value: 200.0,
      },
      100.0,
    ),
    'Stage 4',
  );
});
