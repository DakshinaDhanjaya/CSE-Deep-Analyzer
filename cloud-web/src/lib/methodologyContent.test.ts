import assert from 'node:assert/strict';
import test from 'node:test';
import {
  GLOSSARY_CATEGORIES,
  GLOSSARY_ITEMS,
  TOP10_PILLAR_DOCS,
} from './methodologyContent.ts';

test('methodologyContent TOP10_PILLAR_DOCS weights sum to exactly 100%', () => {
  const sum = TOP10_PILLAR_DOCS.reduce((acc, p) => acc + p.weightPct, 0);
  assert.equal(sum, 100);
  assert.equal(TOP10_PILLAR_DOCS.length, 10);
});

test('GLOSSARY_ITEMS have unique ids/terms, valid categories, and non-empty plain-English definitions', () => {
  const validCats = new Set(GLOSSARY_CATEGORIES.filter((c) => c !== 'All'));
  const seenIds = new Set<string>();
  const seenTerms = new Set<string>();
  for (const item of GLOSSARY_ITEMS) {
    assert.ok(item.id.trim().length > 0);
    assert.ok(!seenIds.has(item.id), `Duplicate id: ${item.id}`);
    seenIds.add(item.id);
    assert.ok(!seenTerms.has(item.term), `Duplicate term: ${item.term}`);
    seenTerms.add(item.term);
    assert.ok(validCats.has(item.category), `Invalid category: ${item.category}`);
    assert.ok(item.definition.trim().length >= 20, `Definition too short for ${item.id}`);
  }
});

test('GLOSSARY_ITEMS cover all required user-facing terms', () => {
  const blob = GLOSSARY_ITEMS.map((i) => `${i.term} ${i.definition} ${i.formula || ''}`).join(' \n ');
  const required = [
    'BUY NOW',
    'WAIT',
    'Ref',
    'Net R:R',
    'CCPI',
    'IMF CPI',
    'top10_v2_calibrated',
    'Delta',
    'HHI',
    'XIRR',
    '.N0000',
    'Stage 4',
  ];
  for (const term of required) {
    assert.ok(blob.includes(term), `Missing required glossary term: ${term}`);
  }
});

test('methodologyContent contains no private paths, localhost URLs, or emails', () => {
  const blob = JSON.stringify({ GLOSSARY_ITEMS, TOP10_PILLAR_DOCS });
  assert.ok(!/127\.0\.0\.1|localhost|C:\\|@gmail\.com|SERVICE_ROLE/i.test(blob));
});
