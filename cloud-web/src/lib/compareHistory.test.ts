import assert from 'node:assert/strict';
import test from 'node:test';
import { normalizeCompareKey } from './compareHistory.ts';

test('normalizeCompareKey deduplicates, uppercases, sorts, and caps at 4', () => {
  const res = normalizeCompareKey(['samp.n0000', 'COMB.N0000', 'samp.n0000', 'hnb.n0000', 'jkh.n0000', 'lioc.n0000']);
  assert.deepEqual(res.symbols, ['COMB.N0000', 'HNB.N0000', 'JKH.N0000', 'SAMP.N0000']);
  assert.equal(res.key, 'COMB.N0000,HNB.N0000,JKH.N0000,SAMP.N0000');
});
