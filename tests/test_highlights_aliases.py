from server.extraction.highlights import extract_ratios_from_text_lines
from server.extraction.term_library import SLFRS_SYNONYM_LIBRARY
from server.extraction.tier3_ai import TIER3_FIELD_NAMES


def test_aliases_registered_in_term_library_and_tier3():
    for field in ('npl_ratio', 'capital_adequacy_ratio', 'dividends_per_share', 'dividends_paid'):
        assert field in SLFRS_SYNONYM_LIBRARY, f'{field} missing from SLFRS_SYNONYM_LIBRARY'
        assert len(SLFRS_SYNONYM_LIBRARY[field]['aliases']) >= 10
        assert field in TIER3_FIELD_NAMES, f'{field} missing from TIER3_FIELD_NAMES'

    assert 'impaired loans (stage 3) ratio (%)' in SLFRS_SYNONYM_LIBRARY['npl_ratio']['aliases']
    assert 'total capital ratio (%)' in SLFRS_SYNONYM_LIBRARY['capital_adequacy_ratio']['aliases']
    assert 'total dividends per share (rs)' in SLFRS_SYNONYM_LIBRARY['dividends_per_share']['aliases']
    assert 'dividend paid to shareholders of the parent company' in SLFRS_SYNONYM_LIBRARY['dividends_paid']['aliases']


def test_extract_bank_highlights_hnb_style():
    lines = [
        'Impaired loans (stage 3) ratio (%) 3.45 4.10',
        'Impairment (stage 3) to stage 3 loans ratio (%) 52.10',
        'Total capital ratio (%) 19.65 18.20',
        'Total dividends per share (Rs) 20.00 15.00',
    ]
    res = extract_ratios_from_text_lines(lines, is_bank_or_finance=True)
    assert res['npl_ratio'] == 3.45
    assert res['capital_adequacy_ratio'] == 19.65
    assert res['dividends_per_share'] == 20.0


def test_extract_bank_highlights_comb_and_ntb_styles():
    lines = [
        'Net impaired loans (Stage 3) ratio 122 bps',
        'Capital Adequacy Ratio (Bank) 17.85%',
        'LKR 7.00 Dividend per share',
    ]
    res = extract_ratios_from_text_lines(lines, is_bank_or_finance=True)
    assert res['npl_ratio'] == 1.22
    assert res['capital_adequacy_ratio'] == 17.85
    assert res['dividends_per_share'] == 7.0


def test_extract_value_before_label_and_exclusions():
    lines = [
        '0.91% - Stage 3 ratio',
        'Minimum regulatory requirement for Total capital ratio (%) 12.50',
        'Dividend payout ratio 40.0%',
        'Total capital adequacy 16.4%',
        'Dividend per share (DPS) (Rs.) 10.50',
    ]
    res = extract_ratios_from_text_lines(lines, is_bank_or_finance=True)
    assert res['npl_ratio'] == 0.91
    assert res['capital_adequacy_ratio'] == 16.4
    assert res['dividends_per_share'] == 10.5


def test_non_bank_ignores_npl_and_car():
    lines = [
        'Stage 3 ratio 2.5%',
        'Total capital ratio (%) 18.0%',
        'Cash dividends per share (Rs) 5.25',
    ]
    res = extract_ratios_from_text_lines(lines, is_bank_or_finance=False)
    assert 'npl_ratio' not in res
    assert 'capital_adequacy_ratio' not in res
    assert res['dividends_per_share'] == 5.25
