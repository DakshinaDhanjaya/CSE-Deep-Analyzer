import json
import math
import sqlite3
from pathlib import Path

import pytest

from scripts.push_to_cloud import (
    DEFAULT_DB_PATH,
    FORBIDDEN_REPORT_COLUMNS,
    FORBIDDEN_TABLES,
    build_payload,
    compute_optimizer_inputs,
    compute_price_monthly,
    derive_report_verification_flags,
    sanitize_value,
)


def test_sanitize_nan_and_infinity():
    assert sanitize_value(float('nan')) is None
    assert sanitize_value(float('inf')) is None
    assert sanitize_value(float('-inf')) is None
    assert sanitize_value({'a': float('nan'), 'b': [1.0, float('inf')]}) == {'a': None, 'b': [1.0, None]}


def test_derive_report_verification_flags():
    assert derive_report_verification_flags('manual', '[]') == {
        'verification_method': 'manual',
        'has_derived_component': False,
        'has_ytd_adjustment': False,
    }
    ai_chk = json.dumps([
        {'code': 'tier3_extraction_method', 'message': 'extraction_method=ai_math_verified'},
        {'code': 'derived_component', 'message': 'derived CL'},
        {'code': 'ytd_minus_prior_quarters', 'message': 'adjusted'},
    ])
    assert derive_report_verification_flags('extracted', ai_chk) == {
        'verification_method': 'ai_verified',
        'has_derived_component': True,
        'has_ytd_adjustment': True,
    }
    p2_chk = json.dumps([{'code': 'tier2_extraction_method', 'message': 'extraction_method=pdfplumber'}])
    assert derive_report_verification_flags('extracted', p2_chk)['verification_method'] == 'pdfplumber'
    assert derive_report_verification_flags('extracted', '[]')['verification_method'] == 'rule'


def test_price_monthly_and_optimizer_inputs():
    daily = []
    for i, (dt, px, aspi) in enumerate([
        ('2026-01-02', 100.0, 10000.0),
        ('2026-01-30', 110.0, 10500.0),
        ('2026-02-02', 112.0, 10600.0),
        ('2026-02-27', 121.0, 11000.0),
    ]):
        daily.append({'symbol': 'TEST.N0000', 'date': dt, 'close': px, 'volume': 1000.0, 'turnover': 100000.0})
        daily.append({'symbol': 'ASPI', 'date': dt, 'close': aspi, 'volume': 0.0, 'turnover': 0.0})

    monthly = compute_price_monthly(daily)
    t_months = [m for m in monthly if m['symbol'] == 'TEST.N0000']
    assert len(t_months) == 2
    assert t_months[0]['month'] == '2026-01'
    assert t_months[0]['monthly_return'] is None
    assert t_months[1]['month'] == '2026-02'
    assert abs(t_months[1]['monthly_return'] - 0.10) < 1e-6

    opt = compute_optimizer_inputs(daily)
    t_opt = next(o for o in opt if o['symbol'] == 'TEST.N0000')
    assert t_opt['obs_count'] == 4
    assert t_opt['annualized_return'] is not None
    assert t_opt['annualized_vol'] is not None
    assert t_opt['avg_daily_turnover'] == 100000.0


def test_dry_run_against_live_db_excludes_secrets_and_forbidden_columns():
    if not DEFAULT_DB_PATH.exists():
        pytest.skip('Live DB not present')
    db = sqlite3.connect(f'file:{DEFAULT_DB_PATH.as_posix()}?mode=ro', uri=True)
    try:
        has_ratios = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='computed_ratios'"
        ).fetchone()
        if not has_ratios:
            pytest.skip('Live DB schema not present')
        payload = build_payload(db)
    finally:
        db.close()

    for bad_tbl in FORBIDDEN_TABLES:
        assert bad_tbl not in payload

    assert len(payload['companies']) > 0
    assert len(payload['reports']) > 0
    assert len(payload['scores']) > 0
    assert len(payload['price_monthly']) > 0
    assert len(payload['optimizer_inputs']) > 0
    assert len(payload['technical_signals_latest']) <= len(payload['companies']) + 20

    for rep in payload['reports']:
        for bad_col in FORBIDDEN_REPORT_COLUMNS:
            assert bad_col not in rep
        assert rep['verification_method'] in ('manual', 'ai_verified', 'pdfplumber', 'rule')
        assert isinstance(rep['has_derived_component'], bool)
        assert isinstance(rep['has_ytd_adjustment'], bool)

    # Confirm strict JSON serialization with allow_nan=False
    serialized = json.dumps(payload, allow_nan=False)
    assert len(serialized) > 0
