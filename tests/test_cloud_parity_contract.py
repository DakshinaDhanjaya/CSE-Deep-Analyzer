"""Contract tests verifying parity between Python backend and cloud-web TypeScript mirrors."""
from __future__ import annotations

import json
from pathlib import Path
import re

from server.services.macro_regime import DEFAULT_SECTOR_TOP10_BETAS, SECTOR_TOP10_BETAS
from server.services.macro_sources import TOP10_DECAY_PARAMS, TOP10_MACRO_WEIGHTS

REPO_ROOT = Path(__file__).resolve().parent.parent
CLOUD_MACRO_TS = REPO_ROOT / 'cloud-web' / 'src' / 'lib' / 'macroReference.ts'
CLOUD_TYPES_TS = REPO_ROOT / 'cloud-web' / 'src' / 'types.ts'


def _extract_ts_object_numbers(text: str, const_name: str) -> dict[str, float]:
    m = re.search(rf'export const {const_name}[^=]*=\s*\{{(.*?)\}};', text, re.S)
    assert m, f'{const_name} not found in macroReference.ts'
    body = m.group(1)
    pairs = re.findall(r"['\"]?([a-zA-Z0-9_]+)['\"]?\s*:\s*(-?\d+(?:\.\d+)?)", body)
    return {k: float(v) for k, v in pairs}


def test_top10_weights_match_cloud_web():
    ts = CLOUD_MACRO_TS.read_text(encoding='utf-8')
    ts_weights = _extract_ts_object_numbers(ts, 'TOP10_MACRO_WEIGHTS')
    assert ts_weights == TOP10_MACRO_WEIGHTS


def test_default_sector_betas_match_cloud_web():
    ts = CLOUD_MACRO_TS.read_text(encoding='utf-8')
    ts_defaults = _extract_ts_object_numbers(ts, 'DEFAULT_SECTOR_TOP10_BETAS')
    assert ts_defaults == DEFAULT_SECTOR_TOP10_BETAS


def test_top10_decay_params_match_cloud_web():
    ts = CLOUD_MACRO_TS.read_text(encoding='utf-8')
    m = re.search(r'export const TOP10_DECAY_PARAMS[^=]*=\s*\{(.*?)\};', ts, re.S)
    assert m
    pairs = re.findall(r"([a-z_]+)\s*:\s*\[\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*\]", m.group(1))
    ts_decay = {k: (int(g), float(lam)) for k, g, lam in pairs}
    assert ts_decay == TOP10_DECAY_PARAMS


def test_all_sector_beta_keys_present_in_cloud_web():
    ts = CLOUD_MACRO_TS.read_text(encoding='utf-8')
    for sec in SECTOR_TOP10_BETAS:
        assert sec in ts, f'Sector {sec!r} missing from cloud-web macroReference.ts'


def test_cloud_types_include_macro_official_indicator():
    types_ts = CLOUD_TYPES_TS.read_text(encoding='utf-8')
    assert 'export interface MacroOfficialIndicator' in types_ts
    for field in ('key', 'label', 'value', 'text_value', 'unit', 'as_of_date', 'source_org', 'source_tier', 'source_url'):
        assert f'{field}:' in types_ts
    data_ts = (REPO_ROOT / 'cloud-web' / 'src' / 'lib' / 'data.ts').read_text(encoding='utf-8')
    assert "select('indicator_key," in data_ts


def test_no_hardcoded_contradictory_sector_counts():
    cmd_ts = (REPO_ROOT / 'cloud-web' / 'src' / 'components' / 'CommandPalette.tsx').read_text(encoding='utf-8')
    assert '20 CSE sector' not in cmd_ts
    dash_ts = (REPO_ROOT / 'src' / 'components' / 'Dashboard.tsx').read_text(encoding='utf-8')
    assert 'All 20 Sectors' not in dash_ts
    assert 'Hide 20 Sectors' not in dash_ts
    recs_ts = (REPO_ROOT / 'src' / 'components' / 'RecommendationsPage.tsx').read_text(encoding='utf-8')
    assert 'All ${visibleSectors.length} Sectors' in recs_ts
    assert 'Hide ${visibleSectors.length} Sectors' in recs_ts


def test_sector_url_query_roundtrip_for_special_chars():
    from urllib.parse import parse_qs, quote, unquote

    for sec in (
        'Food, Beverage & Tobacco',
        'Commercial & Professional Services',
        'Real Estate Management & Development',
        'Health Care Equipment & Services',
    ):
        qs = f'sector={quote(sec, safe="")}'
        parsed = parse_qs(qs)['sector'][0]
        assert parsed == sec
        assert unquote(quote(sec, safe='')) == sec

