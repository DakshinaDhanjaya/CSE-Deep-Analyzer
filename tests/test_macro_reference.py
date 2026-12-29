from server.services import macro_regime as mr


def test_macro_reference_url_safety_and_disclaimer():
    assert mr._safe_http_url('https://www.cbsl.gov.lk/en') == 'https://www.cbsl.gov.lk/en'
    assert mr._safe_http_url('http://example.com/a') == 'http://example.com/a'
    assert mr._safe_http_url('javascript:alert(1)') is None
    assert mr._safe_http_url('file:///etc/passwd') is None
    assert mr._safe_http_url('') is None

    fake_snap = {
        'macro_regime_version': 'top10_v2_calibrated',
        'as_of_date': '2026-12-29',
        'regime_label': 'Cautious / Tightening',
        'top10_macro': {
            'overall_score': -12.0,
            'coverage': 1.0,
            'categories': [
                {
                    'key': 'fx_usd_lkr',
                    'label': 'FX (USD/LKR)',
                    'weight': 0.13,
                    'score': -0.37,
                    'confidence': 0.88,
                    'age_days': 0,
                    'freshness_mult': 1.0,
                    'effective_weight': 0.1144,
                    'status': 'ok',
                    'note': 'USD/LKR 333.52',
                    'evidence': 'USD/LKR 333.52',
                    'sources': ['javascript:bad()', 'https://open.er-api.com/v6/latest/USD'],
                },
                {
                    'key': 'political_regulatory',
                    'label': 'Political & Regulatory',
                    'weight': 0.05,
                    'score': 0.30,
                    'confidence': 0.70,
                    'age_days': 0,
                    'freshness_mult': 1.0,
                    'effective_weight': 0.035,
                    'status': 'ok',
                    'note': 'Pol/Reg +0.30',
                    'evidence': 'Pol/Reg +0.30',
                    'sources': [],
                },
            ],
        },
        'official_indicators': {
            'usd_lkr_spot': {
                'label': 'USD/LKR Spot',
                'value': 333.52,
                'unit': 'LKR',
                'as_of_date': '2026-12-29',
                'source_org': 'ExchangeRate-API',
                'source_tier': 'Tier 1',
                'source_url': 'javascript:evil()',
            },
            'imf_eff_review': {
                'label': 'IMF EFF Review',
                'text_value': 'Seventh Review Under the Extended Fund Facility',
                'as_of_date': '2026-12-29',
                'source_org': 'IMF',
                'source_url': 'https://www.imf.org/example',
            },
        },
        'sector_macro_impacts': [
            {
                'sector': 'Software & Services',
                'macro_impact_score': 16.0,
                'macro_stance': 'Tailwind',
                'expected_return_adj_pct': 0.64,
                'top_drivers': 'FX (USD/LKR) (+0.23)',
                'active_event_count': 0,
            }
        ],
        'active_event_overlays': [],
    }

    ref = mr.build_macro_reference_payload(fake_snap)
    assert 'Reference & Audit Only' in ref['disclaimer']
    fx = ref['pillars']['fx_usd_lkr']
    assert fx['indicators'][0]['source_url'] is None
    assert fx['sources'] == ['https://open.er-api.com/v6/latest/USD']
    assert 'no specific news article matched' in (fx['evidence_note'] or '').lower()

    pol = ref['pillars']['political_regulatory']
    assert len(pol['news_evidence']) == 1
    assert 'review' in pol['news_evidence'][0]['rule'].lower()
    assert pol['news_evidence'][0]['url'] == 'https://www.imf.org/example'

    sw = ref['sectors']['Software & Services']
    assert sw['contributions'][0]['key'] == 'fx_usd_lkr'
    assert sw['contributions'][0]['beta'] < 0
    assert sw['contributions'][0]['direction'] == 'positive'
    assert sw['denominator'] > 0
    assert abs((sw['numerator_sum'] / sw['denominator']) - sw['raw_ratio']) < 0.001
    assert 'no specific news article matched' in (sw['news_note'] or '').lower()
