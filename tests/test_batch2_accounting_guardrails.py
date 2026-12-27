from server.extraction.validate import run_validation_suite


def _base_stmt(**overrides):
    data = {
        'total_assets': 10_000_000_000.0,
        'total_equity': 6_000_000_000.0,
        'total_liabilities': 4_000_000_000.0,
        'revenue': 5_000_000_000.0,
        'profit_for_period': 226_809_000.0,
        'profit_attributable_owners': 227_079_000.0,
        'eps_basic': 0.96,
        'operating_cash_flow': 300_000_000.0,
    }
    data.update(overrides)
    return data


def test_eps_vs_profit_sign_conflict_blocked_universally():
    # HPL-style: negative EPS (-0.23) against positive attributable profit (+227.1M)
    issues, _ = run_validation_suite(
        group_current=_base_stmt(eps_basic=-0.23),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=236_000_000.0,
        fiscal_year=2026,
        period='Q4',
        level='Group',
    )
    assert any(i.severity == 'error' and i.code == 'sign_and_range_sanity' and 'sign conflicts' in i.message for i in issues)

    # Matching positive EPS (+0.96) passes sign check
    ok_issues, _ = run_validation_suite(
        group_current=_base_stmt(eps_basic=0.96),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=236_000_000.0,
        fiscal_year=2026,
        period='Q4',
        level='Group',
    )
    assert not any('sign conflicts' in i.message for i in ok_issues)


def test_dps_scale_implausible_blocks_tjl_yield_and_div_paid_leak():
    # TJL-style: DPS 202.0 vs price 33.50 (602.99% yield) and dividends_paid = -202,000
    issues, _ = run_validation_suite(
        group_current=_base_stmt(dividends_per_share=202.0, dividends_paid=-202_000.0),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=236_000_000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
        latest_price=33.50,
    )
    assert any(i.severity == 'error' and i.code == 'dps_scale_implausible' for i in issues)

    # Normal TJL 2025 DPS 2.35 vs price 33.50 (7.0% yield) passes cleanly
    ok_issues, _ = run_validation_suite(
        group_current=_base_stmt(dividends_per_share=2.35, dividends_paid=-1_082_186_000.0),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=236_000_000.0,
        fiscal_year=2025,
        period='Annual',
        level='Group',
        latest_price=33.50,
    )
    assert not any(i.code == 'dps_scale_implausible' for i in ok_issues)

    # Even without latest_price, DPS > 100 is caught
    no_px_issues, _ = run_validation_suite(
        group_current=_base_stmt(dividends_per_share=202.0),
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=236_000_000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
        latest_price=None,
    )
    assert any(i.severity == 'error' and i.code == 'dps_scale_implausible' for i in no_px_issues)
