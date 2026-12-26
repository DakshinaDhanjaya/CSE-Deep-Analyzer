import json
import math
from pathlib import Path
from typing import Any
import pytest
from server.models import BacktestParams, PriceBar, ReportRecord, ScoreRecord, ScoringInput
from server.services.backtest import run_technical_backtest
from server.services.calibration import calibrate_universe_ratings
from server.services.math_utils import (
    altman_z_double_prime,
    annualized_volatility,
    cagr,
    ema_series,
    graham_number,
    macd,
    max_drawdown,
    piotroski_f_score_details,
    rsi,
    sharpe_ratio,
    sma,
)
from server.services.scoring import compute_stock_score
from server.services.units import detect_unit_multiplier
from server.services.validators import (
    check_stale_data,
    select_scoring_reports,
    validate_report_for_scoring,
)

FIXTURE_PATH = Path(__file__).parent / 'fixtures' / 'scoring_parity.json'
FIXTURES = json.loads(FIXTURE_PATH.read_text(encoding='utf-8'))


def assert_parity(actual: Any, expected: Any, path: str = 'root') -> None:
    if isinstance(expected, bool):
        assert actual is expected, f'{path}: expected {expected}, got {actual}'
    elif isinstance(expected, (int, float)):
        assert isinstance(actual, (int, float)) and not isinstance(actual, bool), (
            f'{path}: expected number, got {type(actual)}'
        )
        assert math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=1e-6), (
            f'{path}: expected {expected}, got {actual}'
        )
    elif expected is None:
        assert actual is None, f'{path}: expected None, got {actual}'
    elif isinstance(expected, str):
        assert actual == expected, f'{path}: expected {expected!r}, got {actual!r}'
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), (
            f'{path}: list len mismatch {len(actual) if isinstance(actual, list) else actual} != {len(expected)}'
        )
        for idx, (a, e) in enumerate(zip(actual, expected)):
            assert_parity(a, e, f'{path}[{idx}]')
    elif isinstance(expected, dict):
        assert isinstance(actual, dict), f'{path}: expected dict, got {type(actual)}'
        for k, v in expected.items():
            assert k in actual, f'{path}: missing key {k!r}'
            assert_parity(actual[k], v, f'{path}.{k}')
    else:
        assert actual == expected, f'{path}: {actual} != {expected}'


@pytest.mark.parametrize('case', FIXTURES['scoring'], ids=lambda c: c['name'])
def test_scoring_parity_with_typescript(case: dict) -> None:
    inp = ScoringInput(**case['input'])
    actual = compute_stock_score(inp).model_dump()
    assert_parity(actual, case['expected'], case['name'])


@pytest.mark.parametrize('case', FIXTURES['calibration'], ids=lambda c: c['name'])
def test_calibration_parity_with_typescript(case: dict) -> None:
    scores = [ScoreRecord(**s) for s in case['input']]
    out_scores, cal = calibrate_universe_ratings(scores, case['nowIso'])
    assert_parity([s.model_dump() for s in out_scores], case['expected']['scores'], f"{case['name']}.scores")
    assert_parity(cal.model_dump(), case['expected']['calibration'], f"{case['name']}.calibration")


@pytest.mark.parametrize('case', FIXTURES['backtest'], ids=lambda c: c['name'])
def test_backtest_parity_with_typescript(case: dict) -> None:
    # Backtest expectations updated in PR 1 to reflect fee-inclusive daily returns (Sharpe),
    # next-bar execution fills, and strictly closed-trade win_rate (excluding open positions).
    params = BacktestParams(**case['params'])
    stock_bars = [PriceBar(**b) for b in case['stockBars']]
    aspi_bars = [PriceBar(**b) for b in case['aspiBars']]
    res = run_technical_backtest(params, stock_bars, aspi_bars, float(case['annualRiskFree'])).model_dump()
    assert_parity(res, case['expected'], case['name'])


def test_units_parity_with_typescript() -> None:
    for idx, case in enumerate(FIXTURES['units']):
        inp = case['input']
        actual = detect_unit_multiplier(
            net_profit=inp.get('net_profit'),
            total_equity=inp.get('total_equity'),
            total_assets=inp.get('total_assets'),
            eps=inp.get('eps'),
            market_cap=inp.get('market_cap'),
            last_price=inp.get('last_price'),
        ).model_dump()
        assert_parity(actual, case['expected'], f'units[{idx}]')


def test_math_parity_with_typescript() -> None:
    exp = FIXTURES['math']
    rising = [100 + i * 2 for i in range(40)]
    assert_parity(sma([10, 20, 30, 40, 50], 3), exp['sma'], 'math.sma')
    assert_parity(ema_series([10, 11, 12, 13, 14], 3), exp['ema'], 'math.ema')
    assert_parity(rsi(rising, 14), exp['rsi_rising'], 'math.rsi_rising')
    assert_parity(
        rsi([100, 102, 99, 103, 101, 105, 104, 106, 102, 108, 107, 110, 109, 112, 115, 113], 14),
        exp['rsi_mixed'],
        'math.rsi_mixed',
    )
    assert_parity(macd(rising), exp['macd_rising'], 'math.macd_rising')
    assert_parity(max_drawdown([100, 120, 90, 110]), exp['max_drawdown'], 'math.max_drawdown')
    assert_parity(annualized_volatility([100, 102, 101, 103, 104, 102]), exp['ann_vol'], 'math.ann_vol')
    assert_parity(sharpe_ratio([0.01, 0.02, 0.015, 0.012], 0.05), exp['sharpe'], 'math.sharpe')
    assert_parity(cagr(100, 121, 2), exp['cagr'], 'math.cagr')
    assert_parity(graham_number(10, 40), exp['graham'], 'math.graham')
    assert_parity(
        altman_z_double_prime(600, 200, 300, 200, 1000, 600, 400),
        exp['altman'],
        'math.altman',
    )
    assert_parity(
        piotroski_f_score_details(
            {
                'net_profit': 200,
                'total_assets': 1000,
                'operating_cash_flow': 250,
                'long_term_debt': 100,
                'current_assets': 500,
                'current_liabilities': 200,
                'shares_outstanding': 100,
                'gross_profit': 450,
                'revenue': 1000,
            },
            {
                'net_profit': 120,
                'total_assets': 1000,
                'operating_cash_flow': 150,
                'long_term_debt': 150,
                'current_assets': 400,
                'current_liabilities': 200,
                'shares_outstanding': 100,
                'gross_profit': 380,
                'revenue': 900,
            },
        ),
        exp['piotroski'],
        'math.piotroski',
    )


def test_validators_parity_with_typescript() -> None:
    exp = FIXTURES['validators']
    sample = ReportRecord(**exp['bundle']['latest_annual_or_ttm'])
    bad = sample.model_copy(
        update={
            'id': 'r-bad',
            'total_assets': 1_000_000,
            'total_equity': 200_000,
            'total_liabilities': 300_000,
        }
    )
    assert_parity(validate_report_for_scoring(sample).model_dump(), exp['valid_report'], 'validators.valid')
    assert_parity(validate_report_for_scoring(bad).model_dump(), exp['bad_report'], 'validators.bad')
    assert_parity(select_scoring_reports([sample, bad]).model_dump(), exp['bundle'], 'validators.bundle')
    bars = [
        PriceBar(symbol='TEST.N0000', date='2025-07-01', close=100),
        PriceBar(symbol='TEST.N0000', date='2025-07-02', close=101),
    ]
    assert_parity(
        check_stale_data(bars, sample, '2026-02-07T00:00:00Z').model_dump(),
        exp['stale'],
        'validators.stale',
    )
