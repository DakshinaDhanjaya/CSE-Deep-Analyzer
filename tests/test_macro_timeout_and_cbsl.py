from unittest.mock import patch

from server.services import macro_regime as mr
from server.services import macro_sources as ms


SAMPLE_CBSL_EXT_HTML = """
<html><head><title>External Sector Performance - October 2026 | Central Bank of Sri Lanka</title></head>
<body>
<p>Workers’ remittances increased by 3.3% (year-on-year) to US$ 736 million in October 2026.</p>
<p>Meanwhile, tourism earnings were estimated at US$ 193 million in October 2026, reflecting a 3.5% increase from a year earlier.</p>
<p>Gross official reserves (GOR) by end October 2026, including the swap facility with the People’s Bank of China (PBOC), increased to US$ 7.1 billion.</p>
</body></html>
"""

SAMPLE_CBSL_EXT_NEG_HTML = """
<html><head><title>External Sector Performance - November 2026</title></head>
<body>
<p>Workers' remittances decreased by 4.2% (year-on-year) to US$ 500 million in November 2026.</p>
<p>Meanwhile, tourism earnings were estimated at US$ 180 million in November 2026, reflecting a 6.1% decline from a year earlier.</p>
<p>Gross official reserves (GOR) by end November 2026 stood at US$ 6.4 billion.</p>
</body></html>
"""


def test_parse_cbsl_external_sector_html_positive_and_negative():
    pos = ms._parse_cbsl_external_sector_html(
        SAMPLE_CBSL_EXT_HTML,
        'https://www.cbsl.gov.lk/en/news/external-sector-performance-october-2026',
        '2026-12-29',
    )
    assert pos['gross_reserves_usd_bn']['value'] == 7.1
    assert pos['gross_reserves_usd_bn']['as_of_date'] == '2026-10-31'
    assert pos['remittances_yoy_pct']['value'] == 3.3
    assert pos['tourism_revenue_yoy_pct']['value'] == 3.5

    neg = ms._parse_cbsl_external_sector_html(
        SAMPLE_CBSL_EXT_NEG_HTML,
        'https://www.cbsl.gov.lk/en/news/external-sector-performance-november-2026',
        '2026-12-29',
    )
    assert neg['gross_reserves_usd_bn']['value'] == 6.4
    assert neg['gross_reserves_usd_bn']['as_of_date'] == '2026-11-30'
    assert neg['remittances_yoy_pct']['value'] == -4.2
    assert neg['tourism_revenue_yoy_pct']['value'] == -6.1


def test_run_keys_call_with_rotation_respects_budget_sec():
    calls = {'n': 0}

    def fake_gemini(_k, _p):
        calls['n'] += 1
        raise RuntimeError('HTTP 429 rate limited')

    keys = [{'id': i, 'provider': 'gemini', 'model': 'm'} for i in range(1, 6)]
    with patch.object(mr, '_call_gemini_grounded', side_effect=fake_gemini):
        parsed, _pv, _md, err, events = mr._run_keys_call_with_rotation(
            keys, 'prompt', 0, budget_sec=0.0
        )
    assert parsed is None
    assert calls['n'] == 1  # stops immediately after first attempt once budget exhausted
    assert len(events) == 1
    assert '429' in err


def test_top10_missing_pillars_never_fabricate_values():
    res = ms.compute_top10_macro_score({})
    assert res['coverage'] == 0.0
    for cat in res['categories']:
        assert cat['status'] == 'missing'
        assert cat['score'] is None
