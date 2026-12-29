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
