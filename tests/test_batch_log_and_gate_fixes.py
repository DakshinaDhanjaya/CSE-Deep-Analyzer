"""Regression tests for Part A (gate/CF page fixes) and Part B (untruncated full batch logs)."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient

from server.app import create_app
from server.extraction.tier3_ai import select_statement_pages
from server.extraction.validate import run_validation_suite
from server.services.ops_jobs import (
    get_ops_job,
    get_ops_job_log,
    reset_ops_jobs_for_tests,
    start_ops_job,
    update_ops_job,
)


def _mk_rep(period: str, rev: float, np: float, status: str = 'auto_verified'):
    return SimpleNamespace(
        symbol='RCL.N0000',
        fiscal_year=2025,
        period=period,
        level='Group',
        status='valid',
        revenue=rev,
        net_profit=np,
        eps=None,
        total_assets=None,
        operating_cash_flow=None,
        extraction_status=status,
    )


def test_q_sum_outlier_sibling_warns_while_bad_current_quarter_still_errors():
    # RCL pattern: Q4 is corrupted outlier (5.18B vs ~15B Annual/4); current Q3 (20.28B) is reasonable
    stored_rcl = [
        _mk_rep('Annual', 60_651_016_490, 6_050_560_604),
        _mk_rep('Q1', 13_536_536_000, 1_070_577_000),
        _mk_rep('Q2', 17_110_109_000, 1_599_707_000),
        _mk_rep('Q4', 5_183_222_000, 5_053_577_000, status='needs_review'),
    ]
    issues_q3, _ = run_validation_suite(
        group_current={
            'revenue': 20_277_247_000,
            'profit_for_period': 1_730_072_000,
            'profit_attributable_owners': 1_730_072_000,
            'eps_basic': 1.30,
            'operating_cash_flow': 1_000_000_000,
            'total_assets': 50_000_000_000,
            'total_equity': 30_000_000_000,
            'total_liabilities': 20_000_000_000,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        shares_breakdown=None,
        fiscal_year=2025,
        period='Q3',
        level='Group',
        months_covered=3,
        period_column_ambiguous=False,
        provenance={},
        stored_reports=stored_rcl,
        fye_month=3,
    )
    q_sum_issues = [i for i in issues_q3 if i.code == 'q_sum_vs_annual_mismatch']
    assert q_sum_issues and all(i.severity == 'warning' for i in q_sum_issues)
    assert any('sibling Q4' in i.message for i in q_sum_issues)

    # Current Q3 itself is a 9M YTD leak / corrupted (50B vs 15B Annual/4) -> MUST stay severity='error'!
    stored_clean = [
        _mk_rep('Annual', 60_000_000_000, 6_000_000_000),
        _mk_rep('Q1', 15_000_000_000, 1_500_000_000),
        _mk_rep('Q2', 15_000_000_000, 1_500_000_000),
        _mk_rep('Q4', 15_000_000_000, 1_500_000_000),
    ]
    # Current Q3 itself is genuinely corrupted (35B vs 15B Annual/4; not explainable by YTD) -> MUST stay severity='error'!
    issues_bad, _ = run_validation_suite(
        group_current={
            'revenue': 35_000_000_000,
            'profit_for_period': 3_500_000_000,
            'profit_attributable_owners': 3_500_000_000,
            'eps_basic': 3.0,
            'operating_cash_flow': 1_000_000_000,
            'total_assets': 50_000_000_000,
            'total_equity': 30_000_000_000,
            'total_liabilities': 20_000_000_000,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        shares_breakdown=None,
        fiscal_year=2025,
        period='Q3',
        level='Group',
        months_covered=3,
        period_column_ambiguous=False,
        provenance={},
        stored_reports=stored_clean,
        fye_month=3,
    )
    bad_q = [i for i in issues_bad if i.code == 'q_sum_vs_annual_mismatch']
    assert any(i.severity == 'error' for i in bad_q)


def test_hexp_nci_sign_check_uses_profit_attributable():
    # Group profit positive (+34.4M), Parent attributable negative (-42.7M), EPS negative (-1.78) -> VALID!
    issues, _ = run_validation_suite(
        group_current={
            'revenue': 4_750_742_000,
            'profit_for_period': 34_397_000,
            'profit_attributable_owners': -42_694_000,
            'profit_attributable_nci': 77_091_000,
            'eps_basic': -1.78,
            'operating_cash_flow': 350_586_000,
            'total_assets': 5_000_000_000,
            'total_equity': 2_500_000_000,
            'total_liabilities': 2_500_000_000,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=None,
        shares_breakdown=None,
        fiscal_year=2025,
        period='Annual',
        level='Group',
        months_covered=12,
        period_column_ambiguous=False,
        provenance={},
        stored_reports=[],
        fye_month=3,
    )
    assert not any(i.code == 'sign_and_range_sanity' for i in issues)


def test_select_statement_pages_reserves_cash_flow_page_on_large_pdf(tmp_path):
    pdf = tmp_path / 'large_annual.pdf'
    doc = pymupdf.open()
    for i in range(25):
        p = doc.new_page()
        if i == 2:
            txt = 'Statement of Profit or Loss\nRevenue 1000\nProfit for the period 100\nEarnings per share 1.0\n' + ('row 123\n' * 60)
        elif i == 3:
            txt = 'Statement of Profit or Loss (continued)\nProfit attributable to owners 90\nBasic EPS 1.0\n' + ('row 123\n' * 60)
        elif i == 5:
            txt = 'Statement of Financial Position\nTotal Assets 5000\nTotal Equity 3000\nTotal Liabilities 2000\n' + ('row 123\n' * 60)
        elif i == 6:
            txt = 'Statement of Financial Position (continued)\nTotal Equity 3000\nNon-controlling interests 200\n' + ('row 123\n' * 60)
        elif i == 20:
            txt = 'Cash generated from operations\nOperating Activities\nNet cash from operating activities 450\n' + ('row 123\n' * 60)
        else:
            txt = f'Notes to the financial statements page {i}\n' + ('filler text here 12345\n' * 45)
        p.insert_textbox(pymupdf.Rect(36, 36, 560, 800), txt, fontsize=8)
    doc.save(str(pdf))
    doc.close()

    ctx = select_statement_pages(str(pdf), max_pages=6)
    assert 20 in ctx['pages'], f'Expected Cash Flow page 20 in selected pages: {ctx["pages"]}'


def test_ops_jobs_full_log_capture_untruncated_and_errors_only_route():
    reset_ops_jobs_for_tests()
    try:
        long_reason = (
            'q_sum_vs_annual_mismatch:Sum of Q1..Q4 revenue (104,542,000,000) != Annual (114,176,000,000) '
            'and net_profit (9,042,000,000) != Annual (10,014,000,000) — FULL_TAIL_SENTINEL_XYZ_987654321'
        )

        def _work():
            for i in range(1, 161):
                if i == 1:
                    update_ops_job('test_full_log', processed=i, total=160, log=f'[auto_verified] FIRST_FILE_001 ok')
                elif i == 80:
                    update_ops_job('test_full_log', processed=i, total=160, log=f'[gate_rejected] SLTL.N0000 2025 Q3 — {long_reason}')
                elif i == 160:
                    update_ops_job('test_full_log', processed=i, total=160, log=f'[error] LAST_FILE_160 timeout')
                else:
                    update_ops_job('test_full_log', processed=i, total=160, log=f'[auto_verified] FILE_{i:03d} ok')
            return {'message': 'Batch done', 'processed': 160, 'total': 160}

        started, _ = start_ops_job('test_full_log', 'Full Log Test Batch', _work)
        assert started is True
        deadline = time.time() + 5.0
        while time.time() < deadline:
            snap = get_ops_job('test_full_log')
            if snap and not snap['running']:
                break
            time.sleep(0.03)

        # Polling snapshot keeps recent logs bounded while reporting full counts
        snap = get_ops_job('test_full_log')
        assert snap is not None and snap['state'] == 'completed'
        assert len(snap['logs']) <= 100
        assert snap['total_log_lines'] >= 162
        assert snap['error_log_count'] == 2

        # Full log endpoint returns 100% of lines (File #1 through File #160) with ZERO truncation
        client = TestClient(create_app())
        r_all = client.get('/api/ops/jobs/test_full_log/log?errors_only=false')
        assert r_all.status_code == 200
        d_all = r_all.json()
        assert '=== CSE Batch Extraction Transcript ===' in d_all['text']
        assert '+05:30' in d_all['text']
        assert 'FIRST_FILE_001' in d_all['text']
        assert 'FULL_TAIL_SENTINEL_XYZ_987654321' in d_all['text']
        assert 'LAST_FILE_160' in d_all['text']

        # Errors-only endpoint returns header + ONLY error/gate_rejected/warn lines
        r_err = client.get('/api/ops/jobs/test_full_log/log?errors_only=true')
        assert r_err.status_code == 200
        d_err = r_err.json()
        assert d_err['returned_lines'] == 2
        assert 'FULL_TAIL_SENTINEL_XYZ_987654321' in d_err['text']
        assert 'LAST_FILE_160' in d_err['text']
        assert 'FIRST_FILE_001' not in d_err['text']

        # Direct helper still matches after job completed
        assert get_ops_job_log('test_full_log', errors_only=True)['returned_lines'] == 2
    finally:
        reset_ops_jobs_for_tests()
