import asyncio
import sqlite3
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from scripts.extract_cse_gemini import (
    FinancialMetrics,
    extract_filtered_statement_text,
    has_any_metric,
    parse_accounting_number,
)
from scripts.merge_cse_tradingview import standardize_symbol
from scripts.technical_analysis import analyze_ohlcv
from server.app import create_app
from server.db.connection import create_database, set_db_for_tests
from server.db.settings import save_settings
from server.models import ReportRecord
from server.services.validators import validate_report_for_scoring
from server.db.pipelines import (
    compute_fair_value_and_risk,
    compute_institutional_factors,
    compute_tv_preview_scores,
    upsert_gemini_extraction,
    upsert_merged_fundamentals,
    upsert_technical_bars,
    upsert_technical_signals,
)
from server.db.downloader import create_download_job, get_download_job, list_download_items, update_download_item, update_download_job_status
from server.extraction.aliases import collect_unmapped_rows, load_alias_profile, map_rows_to_fields
from server.extraction.models import TableCell, TableRow
from server.extraction.pipeline import bridge_gemini_extraction_to_report
from server.extraction.term_library import is_non_review_noise_label
from server.services.label_review import (
    _render_page_highlight_data_url,
    compute_rapidfuzz_hints,
    get_needs_review_blocker_breakdown,
    get_review_queue,
    reevaluate_needs_review_reports,
)
from server.db.unmapped_labels import replace_unmapped_labels_for_report
from server.models import CompanyRecord, DownloadPreviewItem
from server.services.downloader import (
    build_date_chunks,
    clear_downloader_caches,
    fetch_company_announcements_cached,
    recover_interrupted_download_jobs,
)


@pytest.fixture()
def pipeline_db():
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def test_standardize_symbol() -> None:
    assert standardize_symbol('AEL.N0000') == 'AEL.N'
    assert standardize_symbol('CSELK:AEL.N') == 'AEL.N'
    assert standardize_symbol('CSELK:AEL.N0000') == 'AEL.N'
    assert standardize_symbol('COMB.X0000') == 'COMB.X'


def test_technical_indicators_and_signals() -> None:
    start = date(2025, 1, 1)
    rows = []
    for i in range(220):
        close = 100.0 + (i * 0.5)
        vol = 5000.0 if i == 219 else 100.0
        rows.append(
            {
                'date': (start + timedelta(days=i)).isoformat(),
                'open': close - 0.5,
                'high': close + 1.0,
                'low': close - 1.0,
                'close': close,
                'volume': vol,
            }
        )
    df = pd.DataFrame(rows)
    out = analyze_ohlcv(df)

    for col in ('ema_9', 'ema_21', 'ema_50', 'ema_200', 'rsi_14', 'macd', 'bb_upper', 'atr_14', 'obv'):
        assert col in out.columns
        assert pd.notna(out[col].iloc[-1])

    assert bool(out['signal_golden_cross'].iloc[-1]) is True
    assert bool(out['signal_rsi_overbought'].iloc[-1]) is True
    assert bool(out['signal_volume_spike'].iloc[-1]) is True


def test_gemini_parser_guards() -> None:
    assert parse_accounting_number('(2,591,656)') == -2591656.0
    assert parse_accounting_number('1,234.50') == 1234.5
    assert parse_accounting_number('-') is None

    empty_metrics = FinancialMetrics()
    assert has_any_metric(empty_metrics) is False

    valid_metrics = FinancialMetrics(revenue=1000.0)
    assert has_any_metric(valid_metrics) is True

    assert extract_filtered_statement_text(b'not-a-pdf') == ''


def test_pipeline_db_persistence_and_readonly_routes(pipeline_db: sqlite3.Connection) -> None:
    upsert_technical_bars(
        [
            {
                'symbol': 'AEL.N0000',
                'trade_date': '2026-12-10',
                'open': 80.0,
                'high': 83.0,
                'low': 79.5,
                'close': 82.4,
                'volume': 12000.0,
                'turnover': 980000.0,
                'source': 'tradeSummary',
                'fetched_at': '2026-12-11T00:00:00Z',
            }
        ]
    )
    upsert_technical_signals(
        [
            {
                'symbol': 'AEL.N0000',
                'trade_date': '2026-12-10',
                'close': 82.4,
                'ema_9': 81.0,
                'ema_21': 80.0,
                'ema_50': 78.0,
                'ema_200': 75.0,
                'rsi_14': 64.5,
                'macd': 1.2,
                'macd_hist': 0.3,
                'macd_signal': 0.9,
                'bb_lower': 76.0,
                'bb_mid': 80.0,
                'bb_upper': 84.0,
                'atr_14': 1.8,
                'obv': 45000.0,
                'signal_golden_cross': 1,
                'signal_golden_cross_entry': 0,
                'signal_rsi_overbought': 0,
                'signal_rsi_oversold': 0,
                'signal_volume_spike': 0,
                'computed_at': '2026-12-11T00:00:00Z',
            }
        ]
    )
    upsert_merged_fundamentals(
        [
            {
                'std_symbol': 'AEL.N',
                'cse_symbol': 'AEL.N0000',
                'cse_name': 'ACCESS ENGINEERING PLC',
                'sector': 'Capital Goods',
                'cse_close': 82.4,
                'market_cap': 82400000000.0,
                'beta': 1.59,
                'week_52_high': 89.4,
                'week_52_low': 63.5,
                'quantity_issued': 1000000000.0,
                'tv_ticker': 'CSELK:AEL.N0000',
                'tv_name': 'AEL.N0000',
                'tv_close': 82.4,
                'price_earnings_ttm': 7.97,
                'price_book_fq': 1.76,
                'return_on_equity': 24.6,
                'return_on_assets': 8.1,
                'earnings_per_share_basic_ttm': 10.34,
                'debt_to_equity': 0.94,
                'dividends_yield': 2.44,
                'fetched_at': '2026-12-11T00:00:00Z',
            }
        ]
    )
    upsert_gemini_extraction(
        {
            'symbol': 'BOC',
            'file_text': 'Interim Q2',
            'report_period': 'Jun-26',
            'filing_date': '2026-08-15',
            'pdf_url': 'https://cdn.cse.lk/boc_q2.pdf',
            'content_hash': 'abc123',
            'units_scale': 'LKR mln',
            'units_multiplier': 1000000,
            'revenue': 131372.0,
            'gross_profit': None,
            'operating_profit_ebit': None,
            'finance_cost': None,
            'profit_before_tax': None,
            'net_profit': 39792.0,
            'total_assets': 5420681.0,
            'total_liabilities': None,
            'total_equity': 412994.0,
            'basic_eps': None,
            'extracted_at': '2026-12-11T00:00:00Z',
        }
    )

    client = TestClient(create_app())

    r_bars = client.get('/api/pipelines/technical-bars/AEL.N0000')
    assert r_bars.status_code == 200
    assert r_bars.json()['count'] == 1

    r_sig = client.get('/api/pipelines/technical-signals/AEL.N0000')
    assert r_sig.status_code == 200
    assert r_sig.json()['latest']['signal_golden_cross'] == 1

    r_fund = client.get('/api/pipelines/fundamentals?search=AEL')
    assert r_fund.status_code == 200
    assert r_fund.json()['items'][0]['std_symbol'] == 'AEL.N'

    r_gem = client.get('/api/pipelines/gemini-extractions?symbol=BOC')
    assert r_gem.status_code == 200
    assert r_gem.json()['items'][0]['net_profit'] == 39792.0

    pipeline_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('AEL.N0000', 'Access Engineering', 'Capital Goods')")
    pipeline_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('TEST.N0000', 'Test Co', 'Banks')")
    pipeline_db.executemany(
        'INSERT INTO prices (symbol, date, open, high, low, close, volume, turnover) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        [
            ('TEST.N0000', (date(2026, 1, 1) + timedelta(days=i)).isoformat(), 10.0 + i, 11.0 + i, 9.0 + i, 10.5 + i, 1000.0, 10000.0)
            for i in range(25)
        ],
    )
    pipeline_db.commit()

    r_scr = client.get('/api/screener?search=AEL')
    assert r_scr.status_code == 200
    ael_row = next(item for item in r_scr.json()['items'] if item['symbol'] == 'AEL.N0000')
    assert ael_row['rating'] == 'Insufficient data'
    assert ael_row['rating_eligible'] is False
    assert ael_row['tv_pe_ttm'] == pytest.approx(7.97)
    assert ael_row['tv_pb_fq'] == pytest.approx(1.76)
    assert ael_row['tv_roe'] == pytest.approx(24.6)
    assert ael_row['tv_debt_to_equity'] == pytest.approx(0.94)
    assert ael_row['tv_div_yield'] == pytest.approx(2.44)
    assert ael_row['tv_val'] is not None and 0.0 <= ael_row['tv_val'] <= 100.0
    assert ael_row['tv_qual'] is not None and 0.0 <= ael_row['tv_qual'] <= 100.0
    assert ael_row['tv_grw'] is not None and 0.0 <= ael_row['tv_grw'] <= 100.0
    assert ael_row['tv_score'] is not None and 0.0 <= ael_row['tv_score'] <= 100.0
    assert ael_row['tv_rating'] in ('Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell')
    assert ael_row['conviction'] == 'Medium'
    assert ael_row['risk_flags'] == []
    assert ael_row['factor_breakdown']['magic_value'] is not None
    assert ael_row['factor_breakdown']['capital_efficiency'] is not None

    r_comp = client.post('/api/pipelines/compute-technical')
    assert r_comp.status_code == 200
    assert r_comp.json()['saved'] == 25

    r_sig2 = client.get('/api/pipelines/technical-signals/TEST.N0000')
    assert r_sig2.status_code == 200
    assert r_sig2.json()['count'] == 25

    r_rec = client.get('/api/pipelines/reconciliation')
    assert r_rec.status_code == 200
    rec_data = r_rec.json()
    assert rec_data['merged_fundamentals_count'] == 1
    assert rec_data['technical_signals_count'] >= 25


def test_validator_prefers_profit_attributable_to_parent_for_eps() -> None:
    holding = ReportRecord(
        id='rep-jkh',
        symbol='JKH.N0000',
        fiscal_year=2026,
        period='Annual',
        level='Group',
        status='valid',
        units_source='extracted',
        needs_unit_confirmation=0,
        net_profit=22081508000.0,
        profit_attributable_to_parent=13661460000.0,
        shares_outstanding=17742162059.0,
        eps=0.77,
    )
    res = validate_report_for_scoring(holding)
    assert res.usable is True
    assert res.reasons == []


def test_tv_preview_scores_outliers_and_bank_handling() -> None:
    outlier = compute_tv_preview_scores(
        {'tv_pe_ttm': -5.0, 'tv_pb_fq': 40.0, 'tv_roe': None, 'tv_debt_to_equity': None, 'tv_div_yield': None},
        sector='Retailing',
        mom_score=55.0,
        liquidity_penalty=0.0,
    )
    assert outlier == {'tv_val': None, 'tv_qual': None, 'tv_grw': None, 'tv_score': None, 'tv_rating': None}

    partial = compute_tv_preview_scores(
        {'tv_pe_ttm': 10.0, 'tv_pb_fq': 1.2, 'tv_roe': None, 'tv_debt_to_equity': None, 'tv_div_yield': None},
        sector='Retailing',
        mom_score=55.0,
        liquidity_penalty=0.0,
    )
    assert partial['tv_val'] is not None
    assert partial['tv_qual'] is None
    assert partial['tv_rating'] is None

    bank = compute_tv_preview_scores(
        {'tv_pe_ttm': 6.0, 'tv_pb_fq': 0.8, 'tv_roe': 18.0, 'tv_debt_to_equity': 8.5, 'tv_div_yield': 4.0},
        sector='Banks',
        mom_score=60.0,
        liquidity_penalty=5.0,
    )
    assert bank['tv_val'] is not None and bank['tv_val'] > 60.0
    assert bank['tv_qual'] is not None and bank['tv_qual'] > 60.0
    assert bank['tv_grw'] is not None
    assert bank['tv_score'] is not None and 0.0 <= bank['tv_score'] <= 100.0
    assert bank['tv_rating'] in ('Buy', 'Strong Buy')


def test_sync_tradingview_endpoint(pipeline_db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    pipeline_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('AEL.N0000', 'Access Engineering', 'Capital Goods')")
    pipeline_db.commit()

    save_settings({'offline_mode': True})
    client = TestClient(create_app())
    r_off = client.post('/api/pipelines/sync-tradingview')
    assert r_off.status_code == 400

    save_settings({'offline_mode': False})
    sample_tv = pd.DataFrame(
        [
            {
                'tv_ticker': 'CSELK:AEL.N0000',
                'std_symbol': 'AEL.N',
                'name': 'AEL.N0000',
                'close': 82.4,
                'price_earnings_ttm': 7.97,
                'price_book_fq': 1.76,
                'return_on_equity': 24.6,
                'return_on_assets': 8.1,
                'earnings_per_share_basic_ttm': 10.34,
                'debt_to_equity': 0.94,
                'dividends_yield': 2.44,
            }
        ]
    )
    monkeypatch.setattr('server.routes.pipelines.fetch_tradingview_srilanka', lambda: sample_tv)

    r_ok = client.post('/api/pipelines/sync-tradingview')
    assert r_ok.status_code == 200
    assert r_ok.json()['count'] == 1

    r_fund = client.get('/api/pipelines/fundamentals?search=AEL')
    assert r_fund.status_code == 200
    assert r_fund.json()['items'][0]['tv_close'] == pytest.approx(82.4)


def test_institutional_risk_gates_cap_rating_and_flag_caution() -> None:
    risky_factors = compute_institutional_factors(
        tv={'tv_pe_ttm': 5.0, 'tv_pb_fq': 0.7, 'tv_roe': 18.0, 'tv_roa': 6.0, 'tv_debt_to_equity': 3.5, 'tv_div_yield': 5.0},
        sector='Retailing',
        mom_score=75.0,
        liquidity_penalty=0.0,
        db_metrics={'cfo_to_net_profit': 0.2, 'altman_z2': 0.9, 'piotroski_f': 2},
        db_flags=['Altman Distress Zone'],
        tech_sig={'signal_golden_cross': 1, 'ema_9': 105.0, 'ema_21': 100.0, 'macd_hist': 1.2, 'rsi_14': 58.0},
        rating_eligible=False,
    )
    assert 'Low Solvency' in risky_factors['risk_flags']
    assert 'Accounting Caution' in risky_factors['risk_flags']
    assert risky_factors['conviction'] == 'Caution'
    assert risky_factors['trend'] is not None and risky_factors['trend'] > 70.0

    capped = compute_tv_preview_scores(
        tv={'tv_pe_ttm': 5.0, 'tv_pb_fq': 0.7, 'tv_roe': 18.0, 'tv_roa': 6.0, 'tv_debt_to_equity': 3.5, 'tv_div_yield': 5.0},
        sector='Retailing',
        mom_score=75.0,
        liquidity_penalty=0.0,
        risk_flags=risky_factors['risk_flags'],
    )
    assert capped['tv_rating'] == 'Hold'


def test_fair_value_and_margin_of_safety_models() -> None:
    db_fv = compute_fair_value_and_risk(
        price=50.0,
        sector='Capital Goods',
        db_metrics={'pe': 6.25, 'roe': 0.20, 'dividend_yield': 0.05},
        report={
            'eps': 8.0,
            'total_equity': 5000.0,
            'shares_outstanding': 100.0,
            'current_assets': 8000.0,
            'total_liabilities': 2000.0,
            'dividends_per_share': 2.5,
        },
        tech_sig={'atr_14': 3.5},
    )
    assert db_fv['fair_value_source'] == 'DB'
    assert db_fv['valuation_models']['graham'] == {'value': 94.87, 'source': 'DB'}
    assert db_fv['valuation_models']['ncavps'] == {'value': 60.0, 'source': 'DB'}
    assert db_fv['valuation_models']['lynch']['source'] == 'DB'
    assert db_fv['valuation_models']['ddm']['source'] == 'DB'
    assert db_fv['fair_value'] is not None and db_fv['fair_value'] > 50.0
    assert db_fv['margin_of_safety_pct'] is not None and db_fv['margin_of_safety_pct'] >= 15.0
    assert db_fv['valuation_status'] == 'Undervalued'
    assert db_fv['stop_loss_atr'] == pytest.approx(43.0)
    assert db_fv['risk_per_share'] == pytest.approx(7.0)

    bank_fv = compute_fair_value_and_risk(
        price=100.0,
        sector='Banks',
        tv={'tv_close': 100.0, 'tv_eps_ttm': 15.0, 'tv_pb_fq': 1.0, 'tv_roe': 16.0, 'tv_div_yield': 4.0},
    )
    assert bank_fv['valuation_models']['ncavps'] == {'value': None, 'source': None}
    assert bank_fv['valuation_models']['graham'] == {'value': None, 'source': None}
    assert bank_fv['valuation_models']['justified_pb']['source'] == 'TV Est.'
    assert bank_fv['valuation_models']['sector_pe']['source'] == 'TV Est.'
    assert bank_fv['valuation_method_label'] == 'Bank Justified P/B + P/E'
    assert bank_fv['fair_value_source'] == 'TV Est.'

    loss_fv = compute_fair_value_and_risk(
        price=25.0,
        sector='Retailing',
        report={'eps': -2.0, 'total_equity': -500.0, 'shares_outstanding': 100.0},
        tv={'tv_eps_ttm': -2.0, 'tv_pb_fq': 1.5, 'tv_roe': -10.0, 'tv_div_yield': 0.0},
    )
    assert loss_fv['valuation_models']['graham']['value'] is None
    assert loss_fv['valuation_models']['lynch']['value'] is None
    assert loss_fv['fair_value'] is None
    assert loss_fv['valuation_status'] == 'N/A'

    implied_tv_fv = compute_fair_value_and_risk(
        price=100.0,
        sector='Retailing',
        tv={'tv_close': 100.0, 'tv_pe_ttm': 10.0, 'tv_pb_fq': 1.0, 'tv_roe': 15.0, 'tv_div_yield': 3.0},
    )
    assert implied_tv_fv['implied_eps'] == pytest.approx(10.0)
    assert implied_tv_fv['implied_eps_source'] == 'TV Est.'
    assert implied_tv_fv['implied_bvps'] == pytest.approx(100.0)
    assert implied_tv_fv['implied_bvps_source'] == 'TV Est.'
    assert implied_tv_fv['valuation_models']['graham'] == {'value': 150.0, 'source': 'TV Est.'}
    assert implied_tv_fv['valuation_models']['lynch']['source'] == 'TV Est.'
    assert implied_tv_fv['fair_value'] is not None and implied_tv_fv['fair_value'] > 0
    assert implied_tv_fv['margin_of_safety_pct'] is not None


def test_chunked_feed_scan_merges_and_deduplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_downloader_caches()
    chunks = build_date_chunks('2025-01-01', '2025-09-01', max_chunk_days=120)
    assert len(chunks) == 3

    calls = []

    async def fake_feed(from_date: str, to_date: str):
        calls.append((from_date, to_date))
        if from_date == '2025-01-01':
            return [{'symbol': 'AEL', 'path': '/r1.pdf'}, {'symbol': 'AEL', 'path': '/r2.pdf'}]
        return [{'symbol': 'AEL', 'path': '/r2.pdf'}, {'symbol': 'AEL', 'path': '/r3.pdf'}]

    monkeypatch.setattr('server.services.downloader.get_financial_announcements_feed', fake_feed)
    items, cached = asyncio.run(
        fetch_company_announcements_cached(
            'AEL.N0000',
            '2025-01-01',
            '2025-09-01',
            min_interval_sec=0.0,
        )
    )
    assert cached is False
    assert len(calls) == 3
    assert [i['path'] for i in items] == ['/r1.pdf', '/r2.pdf', '/r3.pdf']


def test_interrupted_job_recovery_pauses_running_jobs(pipeline_db: sqlite3.Connection) -> None:
    job = create_download_job(
        mode='download_and_extract',
        throttle_ms=1500,
        items=[
            DownloadPreviewItem(
                key='AEL.N0000::/cmt/r1.pdf',
                symbol='AEL.N0000',
                company_name='Access Engineering',
                canonical_sector='Capital Goods',
                report_path='/cmt/r1.pdf',
                file_text='Q1 Report',
                report_type='Quarterly',
                fiscal_year=2026,
                fiscal_period='Q1',
                fiscal_period_label='FY2026 Q1',
                target_path='data/pdfs/AEL.N0000/FY2025-26/r1.pdf',
            )
        ],
    )
    update_download_job_status(job.id, 'running')
    items = list_download_items(job.id)
    update_download_item(items[0].id, status='downloading')

    recovered = recover_interrupted_download_jobs()
    assert recovered == 1

    after_job = get_download_job(job.id)
    assert after_job is not None
    assert after_job.status == 'paused'
    assert any('server restart' in line.lower() for line in after_job.logs)
    after_items = list_download_items(job.id)
    assert after_items[0].status == 'pending'


def test_gemini_to_reports_bridge_scaling_and_validation(pipeline_db: sqlite3.Connection) -> None:
    pipeline_db.execute(
        "INSERT INTO companies (symbol, name, sector, quantity_issued, fiscal_year_end_month) VALUES ('AEL.N0000', 'Access Engineering', 'Capital Goods', 1000000000.0, 3)"
    )
    pipeline_db.commit()
    comp = CompanyRecord(
        symbol='AEL.N0000',
        name='Access Engineering',
        sector='Capital Goods',
        quantity_issued=1000000000.0,
        fiscal_year_end_month=3,
    )

    valid_row = {
        'symbol': 'AEL.N0000',
        'file_text': 'Quarterly Financial Statements 2025-09-30',
        'report_period': 'Three months ended 30 September 2025',
        'filing_date': '2025-11-10',
        'pdf_url': 'https://cdn.cse.lk/cmt/ael_q2.pdf',
        'units_multiplier': 1000,
        'revenue': 10000000.0,
        'gross_profit': 3000000.0,
        'operating_profit_ebit': 2000000.0,
        'finance_cost': 200000.0,
        'profit_before_tax': 1800000.0,
        'net_profit': 1500000.0,
        'total_assets': 50000000.0,
        'total_liabilities': 20000000.0,
        'total_equity': 30000000.0,
        'basic_eps': 1.50,
    }
    saved, issues, status = bridge_gemini_extraction_to_report(valid_row, company=comp)
    assert saved is not None
    assert status == 'auto_verified'
    assert saved.revenue == pytest.approx(10000000000.0)
    assert saved.eps == pytest.approx(1.50)
    assert saved.total_assets == pytest.approx(50000000000.0)
    assert not any(i.severity == 'error' for i in issues)

    bad_row = {
        'symbol': 'AEL.N0000',
        'file_text': 'Quarterly Financial Statements 2025-12-31',
        'report_period': 'Three months ended 31 December 2025',
        'filing_date': '2026-02-10',
        'pdf_url': 'https://cdn.cse.lk/cmt/ael_q3.pdf',
        'units_multiplier': 1000,
        'revenue': 5000000.0,
        'net_profit': None,
        'total_assets': 50000000.0,
        'total_liabilities': 10000000.0,
        'total_equity': 10000000.0,
        'basic_eps': None,
    }
    saved_bad, bad_issues, bad_status = bridge_gemini_extraction_to_report(bad_row, company=comp)
    assert saved_bad is not None
    assert bad_status == 'needs_review'
    assert any(i.severity == 'error' for i in bad_issues)


def test_slfrs_synonym_matching_noise_filter_and_ambiguity(pipeline_db: sqlite3.Connection) -> None:
    def _row(label: str, page: int, line: int, text: str, val: float, section: str | None = None) -> TableRow:
        return TableRow(
            label=label,
            page_index=page,
            line_number=line,
            section=section,
            y0=float(line * 10),
            y1=float(line * 10 + 8),
            source_line_text=f'{label} {text}',
            cells=[TableCell(col_index=0, text=text, value=val)],
        )

    rows = {
        'comprehensive_income': [
            _row('12 Turnover (Group)', 1, 1, '10,000', 10000.0),
            _row('Profit/(loss) before taxation', 1, 2, '2,500', 2500.0),
            _row('Administrative expenses (Note 14)', 1, 3, '(900)', -900.0),
            _row('Other comprehensive income for the period', 1, 4, '100', 100.0),
            _row('Profit attributable to owners of the parent and non-controlling interests', 1, 5, '1,800', 1800.0),
        ],
        'financial_position': [
            _row('ASSETS', 2, 1, '0', 0.0),
        ],
        'cash_flows': [],
    }
    matched, _ = map_rows_to_fields(rows, 'general')
    assert matched['revenue'][0].label == '12 Turnover (Group)'
    assert matched['profit_before_tax'][0].label == 'Profit/(loss) before taxation'
    assert matched['administrative_expenses'][0].label == 'Administrative expenses (Note 14)'

    assert is_non_review_noise_label('Other comprehensive income for the period') is True
    assert is_non_review_noise_label('ASSETS') is True

    unmapped = collect_unmapped_rows(rows, 'general', matched=matched)
    labels = [u['label'] for u in unmapped]
    assert 'Other comprehensive income for the period' not in labels
    assert 'ASSETS' not in labels
    ambig = next(u for u in unmapped if 'non-controlling interests' in u['label'])
    assert ambig['review_reason'] == 'ambiguous_match'

    pipeline_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('AEL.N0000', 'Access Engineering', 'Capital Goods')")
    pipeline_db.execute(
        "INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, created_at) VALUES ('rep-1', 'AEL.N0000', 2026, 'Q1', 'Group', 'needs_review', 'needs_review', '2026-01-01T00:00:00Z')"
    )
    pipeline_db.commit()
    replace_unmapped_labels_for_report(
        report_id='rep-1',
        symbol='AEL.N0000',
        fiscal_year=2026,
        period='Q1',
        pdf_path='data/pdfs/AEL.N0000/test.pdf',
        entries=[
            {'label': 'ASSETS', 'section': None, 'statement_type': 'financial_position', 'page': 2, 'line_number': 1},
            {'label': 'Profit attributable to owners of the parent and non-controlling interests', 'section': None, 'statement_type': 'comprehensive_income', 'page': 1, 'line_number': 5},
        ],
    )
    queue = get_review_queue()
    q_labels = [q['label'] for q in queue]
    assert 'ASSETS' not in q_labels
    assert any('non-controlling interests' in lbl for lbl in q_labels)
    assert queue[0]['review_reason'] == 'ambiguous_match'


def test_pdf_highlight_fallback_and_admin_expense_hints(tmp_path) -> None:
    import pymupdf

    hints = compute_rapidfuzz_hints('Administrative expenses', 'comprehensive_income')
    assert hints and hints[0]['field_name'] == 'administrative_expenses'
    assert hints[0]['score'] == 100.0
    assert all(h['field_name'] != 'revenue' for h in hints)

    assert _render_page_highlight_data_url(str(tmp_path / 'missing.pdf'), 1, []) is None

    pdf_file = tmp_path / 'sample.pdf'
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), 'Administrative expenses 1,250')
    doc.save(str(pdf_file))
    doc.close()

    assert _render_page_highlight_data_url(str(pdf_file), 0, []) is None
    assert _render_page_highlight_data_url(str(pdf_file), 99, []) is None

    data_url = _render_page_highlight_data_url(str(pdf_file), 1, [], search_label='Administrative expenses')
    assert data_url is not None and data_url.startswith('data:image/png;base64,')

    full_page_url = _render_page_highlight_data_url(str(pdf_file), 1, [])
    assert full_page_url is not None and full_page_url.startswith('data:image/png;base64,')


def test_reevaluate_needs_review_and_blocker_breakdown(pipeline_db: sqlite3.Connection) -> None:
    pipeline_db.execute("INSERT INTO companies (symbol, name, sector) VALUES ('AEL.N0000', 'Access Engineering', 'Capital Goods')")
    pipeline_db.execute(
        """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, extraction_checks_json, created_at)
           VALUES ('rep-nr1', 'AEL.N0000', 2026, 'Q1', 'Group', 'needs_review', 'needs_review',
                   '[{"code": "alias_not_found", "severity": "error"}, {"code": "unit_mismatch", "severity": "error"}]',
                   '2026-01-01T00:00:00Z')"""
    )
    pipeline_db.execute(
        """INSERT INTO reports (id, symbol, fiscal_year, period, level, status, extraction_status, extraction_checks_json, created_at)
           VALUES ('rep-nr2', 'AEL.N0000', 2026, 'Q2', 'Group', 'needs_review', 'needs_review',
                   '[{"code": "scanned_pdf_unsupported", "severity": "error"}]',
                   '2026-01-01T00:00:00Z')"""
    )
    pipeline_db.commit()

    replace_unmapped_labels_for_report(
        report_id='rep-nr1',
        symbol='AEL.N0000',
        fiscal_year=2026,
        period='Q1',
        pdf_path='data/pdfs/AEL.N0000/test.pdf',
        entries=[
            {'label': 'Administrative expenses', 'section': None, 'statement_type': 'comprehensive_income', 'page': 1, 'line_number': 1},
            {'label': 'Other comprehensive income for the period', 'section': None, 'statement_type': 'comprehensive_income', 'page': 1, 'line_number': 2},
            {'label': 'Unusual custom reserve item', 'section': None, 'statement_type': 'financial_position', 'page': 2, 'line_number': 3},
        ],
    )

    client = TestClient(create_app())
    r_sum = client.get('/api/label-review/blocker-summary')
    assert r_sum.status_code == 200
    s_data = r_sum.json()
    assert s_data['total_needs_review_reports'] == 2
    assert s_data['blocked_by_unmapped_labels'] == 1
    assert s_data['blocked_by_accounting_or_units'] == 1
    assert s_data['blocked_by_scanned_pdf'] == 1

    r_reeval = client.post('/api/label-review/reevaluate', json={'reextract_pdfs': False})
    assert r_reeval.status_code == 200
    re_data = r_reeval.json()
    assert re_data['resolved_unmapped_rows'] == 1
    assert re_data['ignored_noise_rows'] == 1
    assert re_data['blocker_breakdown']['pending_unmapped_rows'] == 1


def test_db_findings_synonyms_normalization_and_guards() -> None:
    def _row(label: str, page: int, line: int, text: str, val: float, section: str | None = None) -> TableRow:
        return TableRow(
            label=label,
            page_index=page,
            line_number=line,
            section=section,
            y0=float(line * 10),
            y1=float(line * 10 + 8),
            source_line_text=f'{label} {text}',
            cells=[TableCell(col_index=0, text=text, value=val)],
        )

    rows = {
        'comprehensive_income': [
            _row('Net Revenue', 1, 1, '5,000', 5000.0),
            _row('Loss for the Period', 1, 2, '(300)', -300.0),
            _row('Less: Income tax (expense)/reversal', 1, 3, '(50)', -50.0),
            _row('Basic earnings per share (Rupees)', 1, 4, '1.25', 1.25, section='eps'),
            _row('Share of profit of equity accounted investees (Net of tax)', 1, 5, '900', 900.0),
            _row('Net change in Fair Value through Profit or Loss Financial Assets', 1, 6, '800', 800.0),
            _row('Other Operating Income', 1, 7, '200', 200.0),
            _row('Net Fee and Commission Income', 1, 8, '150', 150.0),
        ],
        'financial_position': [
            _row("Total Shareholders' Funds", 2, 1, '12,000', 12000.0),
            _row('Equity and liabilities Equity Stated capital', 2, 2, '4,000', 4000.0, section='equity'),
            _row('EQUITY & LIABILITIES Equity Stated Capital', 2, 3, '4,000', 4000.0, section='equity'),
            _row('Inventories', 2, 4, '1,000', 1000.0),
        ],
        'cash_flows': [
            _row('Cash generated from operations', 3, 1, '2,200', 2200.0),
        ],
    }
    matched, _ = map_rows_to_fields(rows, 'general')
    assert matched['revenue'][0].label == 'Net Revenue'
    assert matched['profit_for_period'][0].label == 'Loss for the Period'
    assert matched['income_tax_expense'][0].label == 'Less: Income tax (expense)/reversal'
    assert matched['eps_basic'][0].label == 'Basic earnings per share (Rupees)'
    assert matched['total_equity'][0].label == "Total Shareholders' Funds"
    assert matched['stated_capital'][0].label == 'Equity and liabilities Equity Stated capital'
    assert 'operating_cash_flow' not in matched

    assert all(h['field_name'] != 'income_tax_expense' for h in compute_rapidfuzz_hints('Profit after taxation', 'comprehensive_income'))
    assert compute_rapidfuzz_hints('Profit after taxation', 'comprehensive_income')[0]['field_name'] == 'profit_for_period'
    assert all(h['field_name'] != 'operating_cash_flow' for h in compute_rapidfuzz_hints('Cash generated from operations', 'cash_flows'))
    assert all(h['field_name'] != 'finance_income' for h in compute_rapidfuzz_hints('Other Operating Income', 'comprehensive_income'))

    assert is_non_review_noise_label('Inventories') is False
    assert is_non_review_noise_label('Other Operating Income') is True
    assert is_non_review_noise_label('Fair value gain on Investment Properties') is False
    assert is_non_review_noise_label('Gain on bargain purchase') is True
    assert is_non_review_noise_label('Net Fee and Commission Income') is True
    assert is_non_review_noise_label('Investment in Equity Accounted Investee') is True
    assert is_non_review_noise_label('Basic/Diluted') is False
    assert is_non_review_noise_label('Equity attributable to owners of the Company') is False
    assert is_non_review_noise_label('Non-controlling interests', statement_type='financial_position') is True
    assert is_non_review_noise_label('Non-controlling interests', statement_type='comprehensive_income') is False

    extra_rows = {
        'comprehensive_income': [
            _row('Revenue/ Income', 1, 1, '8,000', 8000.0),
            _row('Operating profit before share of profit of equity accounted investees', 1, 2, '1,200', 1200.0),
            _row('Profit /(loss) for the year/period', 1, 3, '950', 950.0),
            _row('Basic earnings per ordinary share for the period (Rs.) *', 1, 4, '2.10', 2.10, section='eps'),
            _row('Profit before finance cost', 1, 5, '1,300', 1300.0),
        ],
        'financial_position': [
            _row('Interest bearing loans and borrowings', 2, 1, '3,500', 3500.0, section='non_current_liabilities'),
        ],
        'cash_flows': [
            _row('Net cash and cash equivalent from/(utilized in) operating activities', 2, 1, '1,500', 1500.0),
        ],
    }
    extra_matched, _ = map_rows_to_fields(extra_rows, 'general')
    assert extra_matched['revenue'][0].label == 'Revenue/ Income'
    assert extra_matched['operating_profit'][0].label in (
        'Operating profit before share of profit of equity accounted investees',
        'Profit before finance cost',
    )
    assert extra_matched['profit_for_period'][0].label == 'Profit /(loss) for the year/period'
    assert extra_matched['eps_basic'][0].label == 'Basic earnings per ordinary share for the period (Rs.) *'
    assert extra_matched['non_current_borrowings'][0].label == 'Interest bearing loans and borrowings'
    assert extra_matched['operating_cash_flow'][0].label == 'Net cash and cash equivalent from/(utilized in) operating activities'
    assert all(h['field_name'] != 'interest_expense' for h in compute_rapidfuzz_hints('Profit before finance cost', 'comprehensive_income'))
    assert all(h['field_name'] != 'gross_profit' for h in compute_rapidfuzz_hints('Share of profit/(loss) from associates', 'comprehensive_income'))
    assert all(h['field_name'] != 'operating_profit' for h in compute_rapidfuzz_hints('Share of profit/(loss) from associates / joint venture', 'comprehensive_income'))
    assert compute_rapidfuzz_hints('Cash generated from operations', 'cash_flows') == []
    assert is_non_review_noise_label('Intangible assets') is True
    assert is_non_review_noise_label('Deferred tax liabilities') is True
    assert is_non_review_noise_label('Earnings per share (Rs.):') is True
    assert is_non_review_noise_label('Earnings per share (Rs.): Diluted and Basic Earnings/ (Loss) per Ordinary') is True

    zero_and_hdr_rows = {
        'comprehensive_income': [
            _row('Earnings per share (Rs.):', 1, 1, '0', 0.0),
            _row('Zero value custom row', 1, 2, '0', 0.0),
            _row('Deferred tax liabilities', 1, 3, '250', 250.0),
        ],
        'financial_position': [],
        'cash_flows': [],
    }
    assert collect_unmapped_rows(zero_and_hdr_rows, 'general') == []


def test_phase1_audit_synonyms_wanos_and_thread_local_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    from server.db.connection import close_db, get_db, set_db_for_tests
    from server.extraction.validate import run_validation_suite

    def _r(label: str, val: float, section: str | None = None) -> TableRow:
        return TableRow(
            label=label,
            page_index=1,
            line_number=1,
            section=section,
            y0=10.0,
            y1=18.0,
            source_line_text=f'{label} {val}',
            cells=[TableCell(col_index=0, text=str(val), value=val)],
        )

    rows = {
        'comprehensive_income': [
            _r('Revenue', 1000.0),
            _r('Other operating revenue', 200.0),
            _r('Income tax credits / (expenses)', -100.0),
            _r('Earnings per share on profit Basic Earning Per Share (LKR)', 2.50, section='eps'),
            _r('Basic earnings per Share(Rs.) - Annualised', 10.0, section='eps'),
        ],
        'financial_position': [],
        'cash_flows': [],
    }
    matched, _ = map_rows_to_fields(rows, 'general')
    assert matched['revenue'][0].label == 'Revenue'
    assert matched['income_tax_expense'][0].label == 'Income tax credits / (expenses)'
    assert matched['eps_basic'][0].label == 'Earnings per share on profit Basic Earning Per Share (LKR)'

    ann_only = {
        'comprehensive_income': [_r('Basic earnings per Share(Rs.) - Annualised', 10.0, section='eps')],
        'financial_position': [],
        'cash_flows': [],
    }
    ann_matched, _ = map_rows_to_fields(ann_only, 'general')
    assert 'eps_basic' not in ann_matched

    assert all(h['field_name'] != 'profit_before_tax' for h in compute_rapidfuzz_hints('Share of Joint Venture Companies Profit/ (Loss)', 'comprehensive_income'))
    assert all(h['field_name'] != 'operating_profit' for h in compute_rapidfuzz_hints('Less: Personnel expenses', 'comprehensive_income'))
    assert is_non_review_noise_label('EQUITY & LIABILITIES') is True
    assert is_non_review_noise_label('Property, plant and equipment') is True
    assert is_non_review_noise_label('Held to Maturity Financial Assets') is True
    assert is_non_review_noise_label('Other Income and Gains') is True
    assert is_non_review_noise_label('Tax Liability') is True

    warn_issues, _ = run_validation_suite(
        group_current={'profit_attributable_owners': 1000.0, 'eps_basic': 1.12},
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=1000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
    )
    eps_warn = next(i for i in warn_issues if i.code == 'eps_consistency_mismatch')
    assert eps_warn.severity == 'warning'

    err_issues, _ = run_validation_suite(
        group_current={'profit_attributable_owners': 1000.0, 'eps_basic': 1.60},
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=1000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
    )
    eps_err = next(i for i in err_issues if i.code == 'eps_consistency_mismatch')
    assert eps_err.severity == 'error'

    assert hasattr(load_alias_profile, 'cache_info')

    set_db_for_tests(None)
    monkeypatch.setenv('CSE_DB_PATH', str(tmp_path / 'thread_test.db'))
    conns = []

    def _grab():
        c = get_db()
        conns.append((c, c.execute('PRAGMA busy_timeout').fetchone()[0]))
        close_db()

    t1 = threading.Thread(target=_grab)
    t2 = threading.Thread(target=_grab)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(conns) == 2
    assert conns[0][0] is not conns[1][0]
    assert conns[0][1] == 30000 and conns[1][1] == 30000


def test_phase2_unit_consensus_and_lkas34_columns(tmp_path) -> None:
    import pymupdf
    from server.extraction.columns import _detect_column_months_covered, resolve_columns
    from server.extraction.models import ColumnSpec
    from server.extraction.units import detect_pdf_header_unit, parse_header_unit, verify_units_with_anchors

    assert parse_header_unit("Amounts in Rs. \u2019000")[0] == 1000
    assert parse_header_unit("(000\u2018s)")[0] == 1000
    assert parse_header_unit("(Rupees in Thousands)")[0] == 1000
    assert parse_header_unit("LKR Mn")[0] == 1000000

    pdf_file = tmp_path / 'inherit_unit.pdf'
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 60), "Statement of Financial Position\nRs. '000")
    p2 = doc.new_page()
    p2.insert_text((72, 60), "Statement of Profit or Loss\nRs. '000")
    p3 = doc.new_page()
    p3.insert_text((72, 60), "Statement of Cash Flows\nOperating activities 1,200")
    doc.save(str(pdf_file))
    doc.close()

    mult, _ = detect_pdf_header_unit(
        str(pdf_file),
        [1, 2, 3],
        statement_pages={'financial_position': [1], 'comprehensive_income': [2], 'cash_flows': [3]},
    )
    assert mult == 1000

    eff_mult, src, _, mismatch = verify_units_with_anchors(
        header_multiplier=None,
        header_label=None,
        net_profit=500000.0,
        total_equity=None,
        total_assets=10000000.0,
        eps=2.50,
        shares_outstanding=200000000.0,
        prior_total_assets=9500000000.0,
    )
    assert eff_mult == 1000
    assert src == 'auto'
    assert mismatch is False

    assert _detect_column_months_covered('01.04.2025 - 30.09.2025', '') == 6
    assert _detect_column_months_covered('3M ended 30.09.2025', '') == 3
    assert _detect_column_months_covered('9 mths ended 31.12.2025', '') == 9

    cf_pdf = tmp_path / 'cf_ytd.pdf'
    doc2 = pymupdf.open()
    cp = doc2.new_page()
    cp.insert_text((250, 50), "Group")
    cp.insert_text((250, 70), "6M ended 30.09.2025")
    cp.insert_text((380, 70), "6M ended 30.09.2024")
    cp.insert_text((72, 120), "Operating activities 1,500 1,200")
    doc2.save(str(cf_pdf))
    doc2.close()

    raw_cols = [
        ColumnSpec(col_index=0, x0=240.0, x_center=280.0, x_right=320.0, x1=320.0, months_covered=6, year=2025, month=9, entity_level='Group'),
        ColumnSpec(col_index=1, x0=370.0, x_center=410.0, x_right=450.0, x1=450.0, months_covered=6, year=2024, month=9, entity_level='Group'),
    ]
    resolved_cf = resolve_columns(str(cf_pdf), 1, raw_cols, statement_type='cash_flows', is_annual_filing=False)
    cur_cf = next((c for c in resolved_cf if c.period_role == 'current'), None)
    assert cur_cf is not None and cur_cf.months_covered == 6


def test_phase3_forensic_fixes(tmp_path) -> None:
    import pymupdf
    from server.extraction.aliases import map_rows_to_fields
    from server.extraction.columns import _detect_column_months_covered, resolve_columns
    from server.extraction.locate import locate_statements
    from server.extraction.models import ColumnSpec, TableCell, TableRow
    from server.extraction.pipeline import _is_ocr_garbled_text, _pick_cell_for_role
    from server.extraction.term_library import normalize_slfrs_label
    from server.extraction.units import parse_header_unit, verify_units_with_anchors

    assert parse_header_unit("Rs,'000")[0] == 1000
    assert parse_header_unit("Rs.'000")[0] == 1000
    assert parse_header_unit("2024 2023 2024 2023\nRs. | Rs. | Rs. | Rs.")[0] == 1
    assert parse_header_unit("Basic earnings per share (Rs.)")[0] is None

    eff_m, src, _, mm = verify_units_with_anchors(
        header_multiplier=1,
        header_label='Rs.',
        net_profit=-672699965.0,
        total_equity=2792303947.0,
        total_assets=10843194309.0,
        eps=None,
        shares_outstanding=645584677.0,
        market_cap=2259546369.5,
    )
    assert eff_m == 1 and src == 'extracted' and mm is False

    assert normalize_slfrs_label('Basic earnings per share (in LKR)') == 'basic earnings per share'
    assert _detect_column_months_covered('03 Months ended 30/06/2024', '') == 3

    cols_4 = {
        3: [
            ColumnSpec(col_index=0, x0=200.0, x_center=230.0, x_right=260.0, x1=260.0, entity_level='Unknown', period_role='current'),
            ColumnSpec(col_index=1, x0=270.0, x_center=300.0, x_right=330.0, x1=330.0, entity_level='Unknown', period_role='comparative'),
            ColumnSpec(col_index=2, x0=340.0, x_center=370.0, x_right=400.0, x1=400.0, entity_level='Unknown', period_role='cumulative_current'),
            ColumnSpec(col_index=3, x0=410.0, x_center=440.0, x_right=470.0, x1=470.0, entity_level='Unknown', period_role='cumulative_comparative'),
        ]
    }
    row_4 = TableRow(
        page_index=3,
        line_number=1,
        y0=10.0,
        y1=20.0,
        label='Revenue',
        source_line_text='Revenue 100',
        cells=[TableCell(col_index=0, text='100', value=100.0)],
    )
    picked = _pick_cell_for_role(row_4, cols_4, 'Group', 'current')
    assert picked is not None and picked.value == 100.0

    matched, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=10,
                    y0=100.0,
                    y1=110.0,
                    label='Basic/diluted earnings per share (Rs.)',
                    source_line_text='Basic/diluted earnings per share (Rs.) 1.25',
                    section='eps',
                    cells=[TableCell(col_index=0, text='1.25', value=1.25)],
                ),
            ]
        },
        'general',
    )
    assert 'eps_basic' in matched

    matched_blank, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=10,
                    y0=100.0,
                    y1=110.0,
                    label='Basic/diluted earnings per share (Rs.)',
                    source_line_text='Basic/diluted earnings per share (Rs.)',
                    section='eps',
                    cells=[],
                ),
            ]
        },
        'general',
    )
    assert 'eps_basic' not in matched_blank

    col_pdf = tmp_path / 'col_local_3m.pdf'
    doc_c = pymupdf.open()
    pg_c = doc_c.new_page()
    pg_c.insert_text((240, 30), 'FOR THE SIX MONTHS ENDED 30TH JUNE 2024')
    pg_c.insert_text((250, 95), '03 Months ended 30/06/2024')
    pg_c.insert_text((72, 130), 'Revenue 1,500')
    doc_c.save(str(col_pdf))
    doc_c.close()
    res_c = resolve_columns(
        str(col_pdf),
        1,
        [ColumnSpec(col_index=0, x0=240.0, x_center=290.0, x_right=340.0, x1=340.0)],
        statement_type='comprehensive_income',
        is_annual_filing=False,
    )
    assert res_c[0].months_covered == 3

    loc_pdf = tmp_path / 'locate_guard.pdf'
    doc_l = pymupdf.open()
    p_inc = doc_l.new_page()
    p_inc.insert_text(
        (72, 50),
        'Consolidated Statement of Profit or Loss\n'
        + '\n'.join(f'Revenue line {i} 1,234' for i in range(8))
        + '\nProfit for the period 1,000',
    )
    p_fp = doc_l.new_page()
    p_fp.insert_text(
        (72, 50),
        'Statements of Financial Position\n'
        + '\n'.join(f'Asset line {i} 2,345' for i in range(8))
        + '\nTotal assets 10,000\nTotal equity 4,000',
    )
    p_soce = doc_l.new_page()
    p_soce.insert_text(
        (72, 50),
        'Statement of Changes in Equity\n'
        + '\n'.join(f'Equity line {i} 500' for i in range(8))
        + '\nTotal equity 4,000',
    )
    p_seg = doc_l.new_page()
    p_seg.insert_text(
        (72, 50),
        'Segmental Information\n'
        + '\n'.join(f'Segment {i} 300' for i in range(8))
        + '\nOperating activities 900',
    )
    doc_l.save(str(loc_pdf))
    doc_l.close()
    located = locate_statements(str(loc_pdf))
    assert located.comprehensive_income == [1]
    assert located.financial_position == [2]
    assert 3 not in located.financial_position
    assert 4 not in located.cash_flows

    garbled_blob = ' '.join(['ABANS FII{ANCE PLC 2A?6 99,256,62A IUnaudited) fnr rhe'] * 5)
    assert _is_ocr_garbled_text(garbled_blob) is True


def test_phase4_period_column_ambiguous_fixes(tmp_path) -> None:
    import pymupdf
    from server.extraction.columns import _detect_column_months_covered
    from server.extraction.pipeline import extract_pdf

    assert _detect_column_months_covered(
        "BALANGODA PLANTATIONS FOR THE SIX MONTHS LOSS AND OTHER 03 Months ended 30/06/2024 Rs. '000",
        '',
    ) == 3

    pdf_file = tmp_path / 'unknown_ent_q2.pdf'
    doc = pymupdf.open()
    p_inc = doc.new_page()
    p_inc.insert_text((210, 45), 'Three months ended')
    p_inc.insert_text((210, 60), '30 September 2026')
    p_inc.insert_text((310, 45), 'Three months ended')
    p_inc.insert_text((310, 60), '30 September 2025')
    p_inc.insert_text((410, 45), 'Six months ended')
    p_inc.insert_text((410, 60), '30 September 2026')
    p_inc.insert_text((72, 45), "Statement of Profit or Loss\nRs. '000")
    lines_inc = [
        ('Revenue', '2,000', '1,900', '4,000'),
        ('Cost of sales', '(1,200)', '(1,150)', '(2,400)'),
        ('Gross profit', '1,800', '1,750', '3,600'),
        ('Operating profit', '1,200', '1,180', '2,400'),
        ('Profit before tax', '1,180', '1,160', '2,360'),
        ('Income tax expense', '(140)', '(135)', '(280)'),
        ('Profit for the period', '1,040', '1,025', '2,080'),
        ('Basic earnings per share (Rs.)', '1.40', '1.25', '2.80'),
    ]
    y = 95
    for lbl, v1, v2, v3 in lines_inc:
        p_inc.insert_text((72, y), lbl)
        p_inc.insert_text((225, y), v1)
        p_inc.insert_text((325, y), v2)
        p_inc.insert_text((425, y), v3)
        y += 16

    p_fp = doc.new_page()
    p_fp.insert_text((72, 45), "Statement of Financial Position\nRs. '000")
    p_fp.insert_text((225, 60), '30-09-2026')
    p_fp.insert_text((325, 60), '31-03-2026')
    y = 95
    for lbl, v1, v2 in [
        ('Non-current assets', '5,000', '4,800'),
        ('Current assets', '3,000', '2,800'),
        ('Total assets', '8,000', '7,600'),
        ('Total equity', '5,000', '4,860'),
        ('Non-current liabilities', '1,500', '1,400'),
        ('Current liabilities', '1,500', '1,340'),
        ('Total liabilities', '3,000', '2,740'),
    ]:
        p_fp.insert_text((72, y), lbl)
        p_fp.insert_text((225, y), v1)
        p_fp.insert_text((325, y), v2)
        y += 16

    p_cf = doc.new_page()
    p_cf.insert_text((72, 45), "Statement of Cash Flows\nRs. '000")
    p_cf.insert_text((225, 60), '30-09-2026')
    p_cf.insert_text((325, 60), '30-09-2025')
    y = 95
    for lbl, v1, v2 in [
        ('Operating activities', '300', '250'),
        ('Net cash flows from operating activities', '220', '190'),
        ('Investing activities', '(50)', '(40)'),
        ('Net cash used in investing activities', '(50)', '(40)'),
        ('Financing activities', '(20)', '(10)'),
        ('Net cash used in financing activities', '(20)', '(10)'),
    ]:
        p_cf.insert_text((72, y), lbl)
        p_cf.insert_text((225, y), v1)
        p_cf.insert_text((325, y), v2)
        y += 16

    doc.save(str(pdf_file))
    doc.close()

    res = extract_pdf(str(pdf_file), fiscal_year_hint=2027, period_hint='Q2')
    codes = [i.code for i in res.validation_issues]
    assert 'period_column_ambiguous' not in codes
    assert res.months_covered == 3


def test_supersede_stale_sibling_reports_on_level_switch(pipeline_db: sqlite3.Connection) -> None:
    from server.db.reports import supersede_stale_sibling_reports, upsert_report
    from server.db.unmapped_labels import replace_unmapped_labels_for_report

    pipeline_db.execute(
        "INSERT INTO companies (symbol, name, sector) VALUES ('TEST.N0000', 'Test PLC', 'Banks')"
    )
    comp_rep, _ = upsert_report({
        'symbol': 'TEST.N0000',
        'fiscal_year': 2026,
        'period': 'Q2',
        'level': 'Company',
        'extraction_status': 'needs_review',
        'pdf_path': 'data/pdfs/TEST.N0000/2026_Q2.pdf',
    })
    replace_unmapped_labels_for_report(
        report_id=comp_rep.id,
        symbol='TEST.N0000',
        fiscal_year=2026,
        period='Q2',
        pdf_path='data/pdfs/TEST.N0000/2026_Q2.pdf',
        entries=[{'label': 'Dummy row', 'statement_type': 'comprehensive_income', 'blocks_required_field': True}],
    )
    grp_rep, _ = upsert_report({
        'symbol': 'TEST.N0000',
        'fiscal_year': 2026,
        'period': 'Q2',
        'level': 'Group',
        'extraction_status': 'auto_verified',
        'pdf_path': 'data/pdfs/TEST.N0000/2026_Q2.pdf',
    })
    removed = supersede_stale_sibling_reports(
        keep_report_id=grp_rep.id,
        symbol='TEST.N0000',
        fiscal_year=2026,
        period='Q2',
        pdf_path='data/pdfs/TEST.N0000/2026_Q2.pdf',
    )
    assert removed == 1
    rem_rows = pipeline_db.execute("SELECT id, level FROM reports WHERE symbol='TEST.N0000'").fetchall()
    assert [(r['id'], r['level']) for r in rem_rows] == [(grp_rep.id, 'Group')]
    rem_unmapped = pipeline_db.execute("SELECT COUNT(*) FROM unmapped_labels WHERE report_id=?", (comp_rep.id,)).fetchone()[0]
    assert rem_unmapped == 0


def test_phase6_core_extraction_and_derivations(tmp_path) -> None:
    import pymupdf
    from server.extraction.aliases import map_rows_to_fields
    from server.extraction.models import TableCell, TableRow
    from server.extraction.pipeline import _apply_derived_subtotals
    from server.extraction.table_extract import extract_statement_page_rows

    matched_bank, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=42,
                    y0=400.0,
                    y1=410.0,
                    label='Basic/Diluted earnings per ordinary share (LKR)',
                    source_line_text='Basic/Diluted earnings per ordinary share (LKR) 17.95',
                    section='attributable_profit',
                    cells=[TableCell(col_index=0, text='17.95', value=17.95)],
                )
            ]
        },
        'bank',
    )
    assert 'eps_basic' in matched_bank

    matched_ins, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=56,
                    y0=500.0,
                    y1=510.0,
                    label='Basic and Diluted Earnings Per Share (Rs.)',
                    source_line_text='Basic and Diluted Earnings Per Share (Rs.) 1.80',
                    section='attributable_oci',
                    cells=[TableCell(col_index=0, text='1.80', value=1.8)],
                )
            ]
        },
        'insurance',
    )
    assert 'eps_basic' in matched_ins

    matched_loss, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=28,
                    y0=300.0,
                    y1=310.0,
                    label='Basic/Diluted loss per share',
                    source_line_text='Basic/Diluted loss per share (2.52)',
                    section='attributable_profit',
                    cells=[TableCell(col_index=0, text='(2.52)', value=-2.52)],
                )
            ]
        },
        'general',
    )
    assert 'eps_basic' in matched_loss

    wrap_pdf = tmp_path / 'wrapped_rev.pdf'
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_text((250, 45), 'Group')
    pg.insert_text((250, 60), '2026')
    pg.insert_text((350, 60), '2025')
    pg.insert_text((72, 95), 'Revenue from contracts with')
    pg.insert_text((250, 95), '10,000')
    pg.insert_text((350, 95), '9,000')
    pg.insert_text((72, 105), 'customers')
    pg.insert_text((72, 130), 'Earnings per share')
    pg.insert_text((72, 145), 'Basic / Diluted')
    pg.insert_text((250, 145), '2.50')
    pg.insert_text((350, 145), '2.10')
    doc.save(str(wrap_pdf))
    doc.close()

    rows_ext, _ = extract_statement_page_rows(str(wrap_pdf), [1], 'comprehensive_income')
    assert any(r.label == 'Revenue from contracts with customers' for r in rows_ext)
    matched_wrap, _ = map_rows_to_fields({'comprehensive_income': rows_ext}, 'general')
    assert 'revenue' in matched_wrap and 'eps_basic' in matched_wrap

    scaled = {'current_assets': 300.0, 'non_current_assets': 700.0, 'total_equity': 400.0}
    prov = {}
    _apply_derived_subtotals(scaled, prov, 'Group', 'current', str(wrap_pdf))
    assert scaled['total_assets'] == 1000.0
    assert scaled['total_liabilities'] == 600.0
    assert prov['group.current.total_assets'].method == 'derived'
    assert prov['group.current.total_liabilities'].method == 'derived'


def test_phase7_nci_eps_comparative_and_aliases() -> None:
    from server.extraction.aliases import map_rows_to_fields
    from server.extraction.models import TableCell, TableRow
    from server.extraction.pipeline import _apply_derived_subtotals
    from server.extraction.units import verify_units_with_anchors
    from server.extraction.validate import run_validation_suite
    from server.models import ReportRecord

    matched_eq, _ = map_rows_to_fields(
        {
            'financial_position': [
                TableRow(
                    page_index=1,
                    line_number=10,
                    y0=100.0,
                    y1=110.0,
                    label='Total equity attributable to equity holders of the company',
                    source_line_text='Total equity attributable to equity holders of the company 3,080',
                    section='equity',
                    cells=[TableCell(col_index=0, text='3,080', value=3080.0)],
                ),
                TableRow(
                    page_index=1,
                    line_number=11,
                    y0=112.0,
                    y1=122.0,
                    label='Non-controlling interests',
                    source_line_text='Non-controlling interests 297',
                    section='equity',
                    cells=[TableCell(col_index=0, text='297', value=297.0)],
                ),
                TableRow(
                    page_index=1,
                    line_number=12,
                    y0=124.0,
                    y1=134.0,
                    label='Total equity',
                    source_line_text='Total equity 3,377',
                    section='equity',
                    cells=[TableCell(col_index=0, text='3,377', value=3377.0)],
                ),
            ]
        },
        'general',
    )
    assert matched_eq['total_equity'][0].label == 'Total equity'

    scaled_nci = {
        'total_assets': 8778.0,
        'total_equity': 3080.0,
        'non_controlling_interest': 297.0,
        'total_liabilities': 5401.0,
    }
    prov_nci = {}
    _apply_derived_subtotals(scaled_nci, prov_nci, 'Group', 'current', 'dummy.pdf')
    assert scaled_nci['total_equity'] == pytest.approx(3377.0)
    assert prov_nci['group.current.total_equity'].method == 'derived'

    eff_m, src, _, mm = verify_units_with_anchors(
        header_multiplier=1,
        header_label='Rs.',
        net_profit=-5618902.0,
        total_equity=10000000.0,
        total_assets=25000000.0,
        eps=-26.43,
        shares_outstanding=212625000.0,
        market_cap=15000000000.0,
    )
    assert eff_m == 1000 and src == 'auto' and mm is False

    prev_rep = ReportRecord(
        id='prev-1',
        symbol='RIL.N0000',
        fiscal_year=2026,
        period='Q2',
        level='Group',
        net_profit=522879000.0,
        operating_cash_flow=1067803000.0,
    )
    issues_cmp, _ = run_validation_suite(
        group_current={
            'total_assets': 1000.0,
            'total_equity': 600.0,
            'total_liabilities': 400.0,
            'revenue': 500.0,
            'profit_for_period': 600.0,
            'eps_basic': 1.0,
            'operating_cash_flow': 100.0,
        },
        group_comparative={
            'profit_for_period': 577282000.0,
            'operating_cash_flow': 376604000.0,
        },
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=600.0,
        fiscal_year=2027,
        period='Q2',
        level='Group',
        months_covered=3,
        stored_reports=[prev_rep],
    )
    cmp_issues = [i for i in issues_cmp if i.code == 'comparative_mismatch']
    assert len(cmp_issues) == 1
    assert cmp_issues[0].severity == 'warning'

    for lbl in ('Basic Loss per Share', 'Loss per share (Rs)', 'Weighted Average Earnings Per Share', 'Total Operating Profit'):
        m_syn, _ = map_rows_to_fields(
            {
                'comprehensive_income': [
                    TableRow(
                        page_index=1,
                        line_number=10,
                        y0=100.0,
                        y1=110.0,
                        label=lbl,
                        source_line_text=f'{lbl} 1.50',
                        section='eps' if 'share' in lbl.lower() else None,
                        cells=[TableCell(col_index=0, text='1.50', value=1.5)],
                    )
                ]
            },
            'general',
        )
        expected_key = 'eps_basic' if 'share' in lbl.lower() else 'operating_profit'
        assert expected_key in m_syn


def test_phase8_historical_eps_drift_and_aliases() -> None:
    from server.extraction.aliases import map_rows_to_fields
    from server.extraction.models import TableCell, TableRow
    from server.extraction.pipeline import _apply_derived_subtotals
    from server.extraction.term_library import normalize_slfrs_label
    from server.extraction.validate import run_validation_suite

    base_cur = {
        'total_assets': 1000.0,
        'total_equity': 600.0,
        'total_liabilities': 400.0,
        'revenue': 500.0,
        'operating_cash_flow': 100.0,
    }

    iss_hist, _ = run_validation_suite(
        group_current={
            **base_cur,
            'profit_for_period': -860384000.0,
            'profit_attributable_owners': -859271000.0,
            'eps_basic': -11.96,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=395224082.0,
        fiscal_year=2024,
        period='Q4',
        level='Group',
        months_covered=3,
    )
    eps_hist = [i for i in iss_hist if i.code == 'eps_consistency_mismatch']
    assert len(eps_hist) == 1 and eps_hist[0].severity == 'warning'

    iss_unit, _ = run_validation_suite(
        group_current={
            **base_cur,
            'profit_for_period': 1527296.0,
            'eps_basic': 2.87,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=532465705.0,
        fiscal_year=2027,
        period='Q1',
        level='Group',
        months_covered=3,
    )
    eps_unit = [i for i in iss_unit if i.code == 'eps_consistency_mismatch']
    assert len(eps_unit) == 1 and eps_unit[0].severity == 'error'

    iss_own, _ = run_validation_suite(
        group_current={
            **base_cur,
            'profit_for_period': 500000000.0,
            'profit_attributable_owners': 200000000.0,
            'eps_basic': 2.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1000,
        unit_mismatch=False,
        shares_outstanding=100000000.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
        months_covered=12,
    )
    assert not any(i.code == 'eps_consistency_mismatch' for i in iss_own)

    iss_comp_warn, _ = run_validation_suite(
        group_current={
            **base_cur,
            'non_current_assets': 600.0,
            'current_assets': 390.0,
            'profit_for_period': 100.0,
            'eps_basic': 1.0,
        },
        group_comparative={},
        company_current={},
        missing_required=[],
        missing_statements=[],
        unit_multiplier=1,
        unit_mismatch=False,
        shares_outstanding=100.0,
        fiscal_year=2026,
        period='Annual',
        level='Group',
        months_covered=12,
    )
    comp_w = [i for i in iss_comp_warn if i.code == 'component_sum_mismatch']
    assert len(comp_w) == 1 and comp_w[0].severity == 'warning'

    assert normalize_slfrs_label('Basic/Diluted earnings/(deficit) per share (Note-8.6)') == 'basic diluted earnings deficit per share'

    m_p8, _ = map_rows_to_fields(
        {
            'comprehensive_income': [
                TableRow(
                    page_index=1,
                    line_number=10,
                    y0=100.0,
                    y1=110.0,
                    label='Profit /(Loss) After Income Taxation',
                    source_line_text='Profit /(Loss) After Income Taxation 500',
                    cells=[TableCell(col_index=0, text='500', value=500.0)],
                ),
                TableRow(
                    page_index=1,
                    line_number=20,
                    y0=200.0,
                    y1=210.0,
                    label='Basic/Diluted earnings/(deficit) per share (Note-8.6)',
                    source_line_text='Basic/Diluted earnings/(deficit) per share (Note-8.6) 1.25',
                    section='attributable_profit',
                    cells=[TableCell(col_index=0, text='1.25', value=1.25)],
                ),
            ],
            'cash_flows': [
                TableRow(
                    page_index=2,
                    line_number=15,
                    y0=150.0,
                    y1=160.0,
                    label='Net cash generated',
                    source_line_text='Net cash generated 300',
                    section='operating',
                    cells=[TableCell(col_index=0, text='300', value=300.0)],
                )
            ],
        },
        'general',
    )
    assert 'profit_for_period' in m_p8
    assert 'eps_basic' in m_p8
    assert 'operating_cash_flow' in m_p8

    ebit_scaled = {'profit_before_tax': 1000.0, 'interest_expense': -150.0}
    ebit_prov = {}
    _apply_derived_subtotals(ebit_scaled, ebit_prov, 'Group', 'current', 'dummy.pdf')
    assert ebit_scaled['operating_profit'] == 1150.0
    assert ebit_prov['group.current.operating_profit'].method == 'derived'


def test_phase9b_institutional_persistence_and_headroom(pipeline_db: sqlite3.Connection, tmp_path) -> None:
    import pymupdf
    from server.db.reports import get_report_by_id, upsert_report
    from server.extraction.aliases import map_rows_to_fields
    from server.extraction.locate import locate_statements
    from server.extraction.models import ColumnSpec, TableCell, TableRow
    from server.extraction.pipeline import _sum_split_depreciation
    from server.extraction.table_extract import extract_statement_page_rows
    from server.extraction.units import verify_units_with_anchors

    pipeline_db.execute(
        "INSERT INTO companies (symbol, name, sector) VALUES ('INST.N0000', 'Institutional PLC', 'Materials')"
    )
    saved, _ = upsert_report({
        'symbol': 'INST.N0000',
        'fiscal_year': 2026,
        'period': 'Annual',
        'level': 'Group',
        'extraction_status': 'auto_verified',
        'cost_of_sales': 600.0,
        'income_tax_expense': -80.0,
        'finance_income': 20.0,
        'equity_attributable_to_parent': 900.0,
        'non_controlling_interest': 100.0,
        'stated_capital': 500.0,
        'short_term_debt': 150.0,
        'lease_liabilities': 50.0,
        'total_debt': 350.0,
        'depreciation_amortization': 75.0,
        'fair_value_gains': 30.0,
        'inventories': 120.0,
        'trade_receivables': 180.0,
        'dividends_paid': -40.0,
        'impairment_charges': -10.0,
        'capex': -60.0,
        'free_cash_flow': 140.0,
    })
    fetched = get_report_by_id(saved.id)
    assert fetched is not None
    assert fetched.cost_of_sales == 600.0
    assert fetched.total_debt == 350.0
    assert fetched.equity_attributable_to_parent == 900.0
    assert fetched.depreciation_amortization == 75.0
    assert fetched.fair_value_gains == 30.0
    assert fetched.free_cash_flow == 140.0

    m_sil, missing = map_rows_to_fields(
        {
            'financial_position': [
                TableRow(page_index=1, line_number=1, y0=10.0, y1=20.0, label='Revenue reserves', source_line_text='Revenue reserves 400', section='equity', cells=[TableCell(col_index=0, text='400', value=400.0)]),
                TableRow(page_index=1, line_number=2, y0=25.0, y1=35.0, label='Inventories', source_line_text='Inventories 120', section='current_assets', cells=[TableCell(col_index=0, text='120', value=120.0)]),
                TableRow(page_index=1, line_number=3, y0=40.0, y1=50.0, label='Trade and other receivables', source_line_text='Trade and other receivables 180', section='current_assets', cells=[TableCell(col_index=0, text='180', value=180.0)]),
            ],
            'comprehensive_income': [
                TableRow(page_index=2, line_number=1, y0=10.0, y1=20.0, label='Fair value gain on investment properties', source_line_text='Fair value gain on investment properties 30', cells=[TableCell(col_index=0, text='30', value=30.0)]),
                TableRow(page_index=2, line_number=2, y0=25.0, y1=35.0, label='Credit loss expense', source_line_text='Credit loss expense (10)', cells=[TableCell(col_index=0, text='(10)', value=-10.0)]),
            ],
            'cash_flows': [
                TableRow(page_index=3, line_number=1, y0=10.0, y1=20.0, label='Depreciation of property, plant and equipment', source_line_text='Depreciation 50', section='operating', cells=[TableCell(col_index=0, text='50', value=50.0)]),
                TableRow(page_index=3, line_number=2, y0=25.0, y1=35.0, label='Amortisation of right-of-use assets', source_line_text='Amortisation 25', section='operating', cells=[TableCell(col_index=0, text='25', value=25.0)]),
                TableRow(page_index=3, line_number=3, y0=40.0, y1=50.0, label='Dividends paid', source_line_text='Dividends paid (40)', section='financing', cells=[TableCell(col_index=0, text='(40)', value=-40.0)]),
                TableRow(page_index=3, line_number=4, y0=55.0, y1=65.0, label='Net Cash From / (Used In) Operating Activities', source_line_text='Net Cash From / (Used In) Operating Activities 200', section='operating', cells=[TableCell(col_index=0, text='200', value=200.0)]),
            ],
        },
        'general',
    )
    assert 'retained_earnings' in m_sil
    assert 'inventories' in m_sil
    assert 'trade_receivables' in m_sil
    assert 'fair_value_gains' in m_sil
    assert 'impairment_charges' in m_sil
    assert 'dividends_paid' in m_sil
    assert 'operating_cash_flow' in m_sil
    assert 'depreciation_amortization' in m_sil

    cf_cols = {3: [ColumnSpec(col_index=0, x0=200.0, x_center=230.0, x_right=260.0, x1=260.0, entity_level='Group', period_role='current')]}
    dep_target = {'depreciation_amortization': 50.0}
    _sum_split_depreciation(
        [
            TableRow(page_index=3, line_number=1, y0=10.0, y1=20.0, label='Depreciation', source_line_text='Depreciation 50', section='operating', cells=[TableCell(col_index=0, text='50', value=50.0)]),
            TableRow(page_index=3, line_number=2, y0=25.0, y1=35.0, label='Amortisation of right-of-use assets', source_line_text='Amortisation 25', section='operating', cells=[TableCell(col_index=0, text='25', value=25.0)]),
        ],
        cf_cols,
        'Group',
        'current',
        1,
        dep_target,
    )
    assert dep_target['depreciation_amortization'] == 75.0

    loc_pdf = tmp_path / 'compact_turnover.pdf'
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 45), 'Statement of Comprehensive Income\nTurnover 1,200\nCost of sales (1,800)\nGross profit 1,400\nProfit for the period 1,150')
    p2 = doc.new_page()
    p2.insert_text((72, 45), 'Statement of Cashflow\nCash flows from operating activities 1,200\nInvesting activities (1,050)\nFinancing activities (1,020)\nNet cash 1,130')
    doc.save(str(loc_pdf))
    doc.close()
    loc = locate_statements(str(loc_pdf))
    assert loc.comprehensive_income == [1]
    assert loc.cash_flows == [2]

    eps_pdf = tmp_path / 'abl_eps.pdf'
    doc2 = pymupdf.open()
    ep = doc2.new_page()
    ep.insert_text((250, 45), 'Group')
    ep.insert_text((250, 60), '2026')
    ep.insert_text((350, 60), '2025')
    ep.insert_text((72, 95), 'Revenue')
    ep.insert_text((250, 95), '1,000')
    ep.insert_text((350, 95), '900')
    ep.insert_text((72, 120), 'Earnings Per Share -')
    ep.insert_text((72, 135), 'Basic (Rs.)')
    ep.insert_text((250, 135), '3.45')
    ep.insert_text((350, 135), '2.90')
    doc2.save(str(eps_pdf))
    doc2.close()
    erows, _ = extract_statement_page_rows(str(eps_pdf), [1], 'comprehensive_income')
    assert any('earnings per share' in r.label.lower() and 'basic' in r.label.lower() for r in erows)

    eff_m, src, _, mm = verify_units_with_anchors(
        header_multiplier=1000,
        header_label="Rs.'000",
        net_profit=500000000.0,
        total_equity=2000000000.0,
        total_assets=5000000000.0,
        eps=2.50,
        shares_outstanding=200000000.0,
        market_cap=3000000000.0,
    )
    assert eff_m == 1 and src == 'auto' and mm is False


def test_p0_ttm_eps_precedence_no_false_val_cap() -> None:
    from server.db.pipelines import apply_valuation_and_core_guards

    fv = compute_fair_value_and_risk(
        price=399.75,
        sector='Banks',
        db_metrics={'pe': 4.80, 'pb': 0.76, 'roe': 0.1572, 'dividend_yield': 0.0373},
        report={
            'eps': 18.24,
            'period': 'Q3',
            'total_equity': 303_000_000_000.0,
            'shares_outstanding': 577_322_170.0,
        },
    )
    assert fv['implied_eps'] == pytest.approx(399.75 / 4.80, rel=1e-2)
    assert fv['implied_eps'] > 80.0
    assert fv['margin_of_safety_pct'] is not None and fv['margin_of_safety_pct'] > -30.0
    new_rating, _, _, reason = apply_valuation_and_core_guards(
        rating='Buy',
        safety_grade='Safe',
        flags=[],
        fv=fv,
    )
    assert new_rating == 'Buy'
    assert reason is None

    fv_no_pe_q = compute_fair_value_and_risk(
        price=100.0,
        sector='Banks',
        db_metrics={'pb': 1.0, 'roe': 0.15},
        report={'eps': 3.0, 'period': 'Q1', 'total_equity': 1000.0, 'shares_outstanding': 10.0},
    )
    assert fv_no_pe_q['implied_eps'] is None


def test_p0_dual_class_market_cap_and_sibling_sharing(pipeline_db: sqlite3.Connection) -> None:
    from server.db.companies import upsert_company
    from server.db.pipelines import get_latest_usable_reports_map
    from server.db.prices import upsert_prices_bulk
    from server.db.reports import upsert_report
    from server.models import CompanyRecord, PriceBar
    from server.routes.screener import get_screener
    from server.services.recompute import recompute_all_scores

    for comp in [
        CompanyRecord(symbol='HNB.N0000', name='Hatton National Bank N', sector='Banks', quantity_issued=460_000_000.0, market_cap=184_000_000_000.0),
        CompanyRecord(symbol='HNB.X0000', name='Hatton National Bank X', sector='Banks', quantity_issued=117_000_000.0, market_cap=40_365_000_000.0),
        CompanyRecord(symbol='CINS.N0000', name='Ceylinco Holdings N', sector='Insurance', quantity_issued=20_000_000.0, market_cap=30_000_000_000.0),
        CompanyRecord(symbol='CINS.X0000', name='Ceylinco Holdings X', sector='Insurance', quantity_issued=6_400_000.0, market_cap=9_500_000_000.0),
        CompanyRecord(symbol='CINV.N0000', name='Ceylon Investment', sector='Diversified Financials', quantity_issued=100_000_000.0, market_cap=9_940_000_000.0),
        CompanyRecord(symbol='NTB.R0000', name='NTB Rights', sector='Banks'),
        CompanyRecord(symbol='CALC.U0000', name='CAL Fund Units', sector='Diversified Financials'),
    ]:
        upsert_company(comp)

    price_bars = []
    for sym, base_px in [('HNB.N0000', 400.0), ('HNB.X0000', 345.0), ('CINS.N0000', 1500.0), ('CINS.X0000', 1480.0), ('CINV.N0000', 99.4)]:
        for d in range(1, 30):
            price_bars.append(PriceBar(symbol=sym, date=f'2026-11-{d:02d}', close=base_px, volume=10000, turnover=base_px * 10000))
    upsert_prices_bulk(price_bars)

    upsert_report({
        'symbol': 'HNB.N0000',
        'fiscal_year': 2025,
        'period': 'Annual',
        'level': 'Group',
        'revenue': 100_000_000_000.0,
        'net_profit': 48_000_000_000.0,
        'total_assets': 2_000_000_000_000.0,
        'total_liabilities': 1_700_000_000_000.0,
        'total_equity': 300_000_000_000.0,
        'eps': 83.19,
        'operating_cash_flow': 55_000_000_000.0,
        'dividends_paid': -8_000_000_000.0,
        'shares_outstanding': 577_000_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })
    upsert_report({
        'symbol': 'HNB.X0000',
        'fiscal_year': 2025,
        'period': 'Annual',
        'level': 'Group',
        'revenue': 100_000_000_000.0,
        'net_profit': 48_000_000_000.0,
        'total_assets': 2_000_000_000_000.0,
        'total_liabilities': 1_700_000_000_000.0,
        'total_equity': 300_000_000_000.0,
        'eps': 83.19,
        'operating_cash_flow': 55_000_000_000.0,
        'dividends_paid': -8_000_000_000.0,
        'shares_outstanding': 577_000_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })
    upsert_report({
        'symbol': 'CINS.X0000',
        'fiscal_year': 2025,
        'period': 'Annual',
        'level': 'Group',
        'revenue': 30_000_000_000.0,
        'net_profit': 10_400_000_000.0,
        'total_assets': 200_000_000_000.0,
        'total_liabilities': 95_000_000_000.0,
        'total_equity': 105_000_000_000.0,
        'eps': 393.94,
        'operating_cash_flow': 12_000_000_000.0,
        'shares_outstanding': 26_400_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })
    upsert_report({
        'symbol': 'CINS.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'revenue': 7_500_000_000.0,
        'net_profit': 1_900_000_000.0,
        'total_assets': 205_000_000_000.0,
        'total_liabilities': 98_000_000_000.0,
        'total_equity': 107_000_000_000.0,
        'eps': 71.97,
        'shares_outstanding': 26_400_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })
    upsert_report({
        'symbol': 'CINV.N0000',
        'fiscal_year': 2026,
        'period': 'Annual',
        'level': 'Group',
        'revenue': 2_500_000_000.0,
        'net_profit': 1_820_000_000.0,
        'total_assets': 22_000_000_000.0,
        'total_liabilities': 1_700_000_000.0,
        'total_equity': 20_300_000_000.0,
        'eps': 18.20,
        'shares_outstanding': 100_000_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })
    upsert_report({
        'symbol': 'CINV.N0000',
        'fiscal_year': 2026,
        'period': 'Q4',
        'level': 'Group',
        'revenue': 100_000_000.0,
        'net_profit': -256_000_000.0,
        'total_assets': 22_000_000_000.0,
        'total_liabilities': 1_700_000_000.0,
        'total_equity': 20_300_000_000.0,
        'eps': -2.56,
        'shares_outstanding': 100_000_000.0,
        'extraction_status': 'auto_verified',
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'valid',
    })

    rep_map = get_latest_usable_reports_map()
    assert rep_map['CINV.N0000']['period'] == 'Annual'
    assert rep_map['CINV.N0000']['eps'] == pytest.approx(18.20)
    assert rep_map['CINS.N0000']['period'] == 'Annual'
    assert rep_map['CINS.N0000']['eps'] == pytest.approx(393.94)

    recompute_all_scores()
    screener_res = asyncio.run(
        get_screener(
            rating=None,
            sector=None,
            minScore=None,
            hideIlliquid=None,
            hideLowConfidence=None,
            search=None,
            sortBy='composite',
            sortDir='desc',
        )
    )
    rows_by_sym = {r['symbol']: r for r in screener_res['items']}

    assert 'NTB.R0000' not in rows_by_sym
    assert 'CALC.U0000' not in rows_by_sym
    assert rows_by_sym['CINS.N0000']['rating_eligible'] is True
    assert rows_by_sym['HNB.N0000']['pe'] == pytest.approx(400.0 / 83.19, rel=1e-2)
    assert rows_by_sym['HNB.X0000']['pe'] == pytest.approx(345.0 / 83.19, rel=1e-2)
    combined_mcap = (400.0 * 460_000_000.0) + (345.0 * 117_000_000.0)
    expected_dy = (8_000_000_000.0 / combined_mcap) * 100.0
    assert rows_by_sym['HNB.X0000']['dividend_yield'] == pytest.approx(expected_dy, rel=1e-2)
    assert rows_by_sym['HNB.N0000']['dividend_yield'] == pytest.approx(expected_dy, rel=1e-2)


def test_p1_sector_valuation_and_non_voting_discount() -> None:
    from server.db.pipelines import apply_valuation_and_core_guards

    hnb_n = compute_fair_value_and_risk(
        price=399.75,
        sector='Banks',
        db_metrics={'pe': 4.80, 'pb': 0.76, 'roe': 0.16, 'dividend_yield': 0.037},
        report={
            'eps': 83.28,
            'period': 'Annual',
            'total_equity': 303_000_000_000.0,
            'shares_outstanding': 577_000_000.0,
        },
        symbol='HNB.N0000',
    )
    assert hnb_n['valuation_method_label'] == 'Bank Justified P/B + P/E'
    assert hnb_n['valuation_models']['graham'] == {'value': None, 'source': None}
    assert hnb_n['valuation_models']['ncavps'] == {'value': None, 'source': None}
    assert hnb_n['valuation_models']['ddm'] == {'value': None, 'source': None}
    assert hnb_n['valuation_models']['justified_pb']['value'] is not None
    assert hnb_n['valuation_models']['sector_pe']['value'] == pytest.approx((399.75 / 4.80) * 6.5, rel=1e-2)
    assert hnb_n['margin_of_safety_pct'] is not None and hnb_n['margin_of_safety_pct'] > 0
    assert hnb_n['non_voting_discount_applied'] is False

    hnb_x = compute_fair_value_and_risk(
        price=345.0,
        sector='Banks',
        db_metrics={'pe': 4.15, 'pb': 0.66, 'roe': 0.16, 'dividend_yield': 0.043},
        report={
            'eps': 83.13,
            'period': 'Annual',
            'total_equity': 303_000_000_000.0,
            'shares_outstanding': 577_000_000.0,
        },
        symbol='HNB.X0000',
    )
    assert hnb_x['non_voting_discount_applied'] is True
    assert hnb_x['fair_value'] == pytest.approx(round(hnb_n['fair_value'] * 0.85, 2), abs=1.5)

    ctld = compute_fair_value_and_risk(
        price=40.60,
        sector='Real Estate Management & Development',
        db_metrics={'pe': 4.82, 'pb': 0.60, 'roe': 0.1236},
        report={'eps': 8.42, 'period': 'Annual', 'total_equity': 6_767.0, 'shares_outstanding': 100.0},
        symbol='CTLD.N0000',
    )
    assert ctld['valuation_method_label'] == 'Real Estate NAV + Core P/E'
    assert ctld['valuation_models']['nav_discount']['value'] == pytest.approx(67.67 * 0.80, rel=1e-2)
    assert ctld['valuation_models']['ncavps'] == {'value': None, 'source': None}

    cinv = compute_fair_value_and_risk(
        price=99.40,
        sector='Diversified Financials',
        db_metrics={'pe': 5.45, 'pb': 0.49, 'roe': 0.0897},
        report={'eps': 18.24, 'period': 'Annual', 'total_equity': 20_286.0, 'shares_outstanding': 100.0},
        symbol='CINV.N0000',
    )
    assert cinv['valuation_method_label'] == 'Investment Trust NAV + Core P/E'
    assert cinv['valuation_models']['nav_discount']['value'] == pytest.approx(202.86 * 0.75, rel=1e-2)

    pkme = compute_fair_value_and_risk(
        price=186.0,
        sector='Transportation',
        db_metrics={'pe': 23.25, 'pb': 13.94, 'roe': 0.5992, 'dividend_yield': 0.0196},
        report={
            'eps': 8.0,
            'period': 'Annual',
            'total_equity': 1334.0,
            'shares_outstanding': 100.0,
            'current_assets': 1000.0,
            'total_liabilities': 288.0,
        },
        symbol='PKME.N0000',
    )
    assert pkme['valuation_method_label'] == 'Asset-Light Growth'
    assert pkme['valuation_models']['ncavps'] == {'value': None, 'source': None}
    assert pkme['valuation_models']['graham'] == {'value': None, 'source': None}
    assert pkme['valuation_models']['lynch']['value'] is not None
    assert pkme['valuation_models']['earnings_power']['value'] is not None

    deep_val_rating, _, _, deep_reason = apply_valuation_and_core_guards(
        rating='Buy',
        safety_grade='Safe',
        flags=[],
        fv={'margin_of_safety_pct': -35.0, 'used_core_earnings': False, 'pe_ratio': 4.8, 'pb_ratio': 0.76},
    )
    assert deep_val_rating == 'Buy'
    assert deep_reason is None


def test_tech_confluence_and_missing_ohlcv_handling() -> None:
    import pandas as pd
    from scripts.technical_analysis import analyze_ohlcv
    from server.services.tech_confluence import compute_tech_confluence

    sb = compute_tech_confluence(
        price=120.0,
        tech_sig={
            'close': 120.0,
            'ema_21': 110.0,
            'ema_50': 102.0,
            'ema_200': 92.0,
            'rsi_14': 64.0,
            'macd_hist': 1.8,
            'bb_lower': 100.0,
            'bb_upper': 122.0,
            'atr_14': 2.4,
            'obv': 500000.0,
            'signal_golden_cross': 1,
            'signal_volume_spike': 1,
            'trade_date': '2026-12-14',
        },
        prev_tech_sig={'macd_hist': 1.2, 'obv': 450000.0},
        momentum_metrics={'range_52w_pct': 82.0, 'volume_trend_ratio': 1.5},
    )
    assert sb['tech_signal'] == 'Strong Bullish'
    assert sb['tech_score'] >= 45.0
    assert 'GC' in sb['tech_tags'] and 'VOL' in sb['tech_tags'] and 'BB_BREAK' in sb['tech_tags']

    bull = compute_tech_confluence(
        price=105.0,
        tech_sig={'close': 105.0, 'ema_21': 102.0, 'ema_50': 100.0, 'ema_200': 98.0, 'rsi_14': 54.0, 'macd_hist': 0.2},
        momentum_metrics={'range_52w_pct': 58.0},
    )
    assert bull['tech_signal'] == 'Bullish'
    assert bull['tech_breakdown']['volume']['status'] == 'N/A'

    neu = compute_tech_confluence(
        price=100.0,
        tech_sig={'close': 100.0, 'ema_21': 100.0, 'ema_50': 100.0, 'ema_200': 101.0, 'rsi_14': 49.0, 'macd_hist': 0.0},
        momentum_metrics={'range_52w_pct': 50.0},
    )
    assert neu['tech_signal'] == 'Neutral'

    bear = compute_tech_confluence(
        price=95.0,
        tech_sig={'close': 95.0, 'ema_21': 98.0, 'ema_50': 100.0, 'ema_200': 102.0, 'rsi_14': 41.0, 'macd_hist': -0.4, 'signal_rsi_overbought': 1},
        momentum_metrics={'range_52w_pct': 35.0},
    )
    assert bear['tech_signal'] == 'Bearish'
    assert 'OB' in bear['tech_tags']

    s_bear = compute_tech_confluence(
        price=80.0,
        tech_sig={
            'close': 80.0,
            'ema_21': 90.0,
            'ema_50': 96.0,
            'ema_200': 105.0,
            'rsi_14': 26.0,
            'macd_hist': -2.0,
            'bb_lower': 82.0,
            'bb_upper': 100.0,
            'signal_rsi_oversold': 1,
        },
        prev_tech_sig={'macd_hist': -1.0, 'obv': 200000.0},
        momentum_metrics={'range_52w_pct': 10.0, 'volume_trend_ratio': 0.5},
    )
    assert s_bear['tech_signal'] == 'Strong Bearish'
    assert s_bear['tech_score'] <= -45.0
    assert 'OS' in s_bear['tech_tags']

    dates = pd.date_range('2026-01-01', periods=30, freq='B')
    df_null_ohlcv = pd.DataFrame({
        'date': dates,
        'open': [None] * 30,
        'high': [None] * 30,
        'low': [None] * 30,
        'close': [100.0 + i * 0.5 for i in range(30)],
        'volume': [0.0] * 29 + [100.0],
    })
    enriched = analyze_ohlcv(df_null_ohlcv)
    assert enriched['atr_14'].notna().any()
    assert bool(enriched.iloc[-1]['signal_volume_spike']) is False


def test_fetch_and_extract_latest_for_symbol(pipeline_db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.db.companies import upsert_company
    from server.models import CompanyRecord
    from server.services.downloader import fetch_and_extract_latest_for_symbol

    upsert_company(CompanyRecord(symbol='HNB.N0000', name='Hatton National Bank PLC', sector='Banks'))

    async def fake_feed(symbol: str, from_date: str, to_date: str):
        return (
            [
                {
                    'symbol': 'HNB.N0000',
                    'fileText': 'Interim Financial Statements - Q3 2026',
                    'path': '/upload/hnb_q3_2026.pdf',
                    'uploadedDate': '2026-11-15',
                }
            ],
            False,
        )

    async def fake_download(report_path: str, throttle_ms: int) -> bytes:
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), 'Hatton National Bank PLC Q3 2026')
        data = doc.tobytes()
        doc.close()
        return data

    called = {'extract': 0, 'recompute': 0}

    async def fake_extract_isolated(pdf_path: str, **kwargs):
        called['extract'] += 1
        return {'extraction_status': 'auto_verified', 'report_id': None, 'issues': []}

    def fake_recompute(sym: str):
        called['recompute'] += 1
        return None

    monkeypatch.setattr('server.services.downloader.fetch_company_announcements_cached', fake_feed)
    monkeypatch.setattr('server.services.downloader.run_download_extraction_isolated', fake_extract_isolated)
    monkeypatch.setattr('server.services.recompute.recompute_score_for_symbol', fake_recompute)

    res = asyncio.run(
        fetch_and_extract_latest_for_symbol(
            'HNB.N0000',
            downloader_fn=fake_download,
        )
    )
    assert res['symbol'] == 'HNB.N0000'
    assert res['found_filings'] >= 1
    assert res['extracted_count'] >= 1
    assert res['verified_count'] >= 1
    assert res['review_count'] == 0
    assert res['extraction_complete'] is True
    assert res['newer_filing_found'] is True
    assert res['recomputed'] is True
    assert called['extract'] >= 1
    assert called['recompute'] == 1

    async def fake_review_isolated(*a, **kw):
        return {'extraction_status': 'needs_review', 'report_id': None, 'issues': []}

    monkeypatch.setattr('server.services.downloader.run_download_extraction_isolated', fake_review_isolated)
    res_review = asyncio.run(
        fetch_and_extract_latest_for_symbol(
            'HNB.N0000',
            downloader_fn=fake_download,
        )
    )
    assert res_review['review_count'] >= 1
    assert res_review['verified_count'] == 0
    assert res_review['extraction_complete'] is False
    assert 'manual review' in res_review['message'].lower()

    async def fake_empty_feed(symbol: str, from_date: str, to_date: str):
        return [], False

    monkeypatch.setattr('server.services.downloader.fetch_company_announcements_cached', fake_empty_feed)
    res_empty = asyncio.run(fetch_and_extract_latest_for_symbol('HNB.N0000', downloader_fn=fake_download))
    assert res_empty['found_filings'] == 0
    assert res_empty['newer_filing_found'] is False


def test_auto_verify_report_endpoint(pipeline_db: sqlite3.Connection) -> None:
    from server.db.companies import upsert_company
    from server.db.reports import upsert_report
    from server.models import CompanyRecord
    from server.routes.financials import auto_verify_report

    upsert_company(CompanyRecord(symbol='AUTO.N0000', name='Auto Verify PLC', sector='Capital Goods'))

    bad_rep, _ = upsert_report({
        'symbol': 'AUTO.N0000',
        'fiscal_year': 2026,
        'period': 'Annual',
        'level': 'Group',
        'net_profit': 100_000_000.0,
        'total_assets': 1_000_000_000.0,
        'total_equity': 400_000_000.0,
        'total_liabilities': 300_000_000.0,
        'eps': 10.0,
        'shares_outstanding': 10_000_000.0,
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'needs_review',
        'extraction_status': 'needs_review',
    })
    res_bad = asyncio.run(auto_verify_report(bad_rep.id))
    assert res_bad['auto_verified'] is False
    assert any('Balance sheet mismatch' in r for r in res_bad['reasons'])

    good_rep, _ = upsert_report({
        'symbol': 'AUTO.N0000',
        'fiscal_year': 2026,
        'period': 'Q1',
        'level': 'Group',
        'net_profit': 50_000_000.0,
        'total_assets': 1_000_000_000.0,
        'total_equity': 600_000_000.0,
        'total_liabilities': 400_000_000.0,
        'eps': 5.0,
        'shares_outstanding': 10_000_000.0,
        'units_source': 'auto',
        'units_multiplier': 1,
        'status': 'needs_review',
        'extraction_status': 'needs_review',
    })
    res_good = asyncio.run(auto_verify_report(good_rep.id))
    assert res_good['auto_verified'] is True
    assert res_good['data']['needs_review'] is False


def test_sparse_price_history_tech_confluence_no_false_signals() -> None:
    import pandas as pd
    from scripts.technical_analysis import analyze_ohlcv
    from server.services.tech_confluence import compute_tech_confluence

    df_single = pd.DataFrame({
        'date': ['2026-12-14'],
        'open': [None],
        'high': [None],
        'low': [None],
        'close': [100.0],
        'volume': [0.0],
    })
    enriched = analyze_ohlcv(df_single)
    assert len(enriched) == 1
    assert bool(enriched.iloc[0]['signal_golden_cross']) is False
    assert bool(enriched.iloc[0]['signal_volume_spike']) is False

    sparse_conf = compute_tech_confluence(
        price=100.0,
        tech_sig={'close': 100.0, 'obv': 0.0},
    )
    assert sparse_conf['tech_score'] is None
    assert sparse_conf['tech_signal'] is None
    assert sparse_conf['tech_tags'] == []


def test_implausible_future_period_detection_and_chronological_order(pipeline_db: sqlite3.Connection) -> None:
    from datetime import date
    from server.db.companies import upsert_company
    from server.db.reports import list_reports_by_symbol, upsert_report
    from server.models import CompanyRecord, ReportRecord
    from server.services.validators import check_implausible_period, validate_report_for_scoring

    ref_today = date(2026, 12, 14)

    valid_fy27_q2 = ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=2027,
        period='Q2',
        level='Group',
        period_end_date='2026-09-30',
        fiscal_year_end_month=3,
        units_source='auto',
        status='valid',
    )
    assert check_implausible_period(valid_fy27_q2, today=ref_today) is None

    future_fy27_q3 = ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=2027,
        period='Q3',
        level='Group',
        period_end_date='2026-12-31',
        fiscal_year_end_month=3,
        units_source='auto',
        status='valid',
    )
    assert check_implausible_period(future_fy27_q3, today=ref_today) is not None
    v_future = validate_report_for_scoring(future_fy27_q3, today=ref_today)
    assert v_future.usable is False
    assert any('Future period_end_date' in r for r in v_future.reasons)

    implausible_2028 = ReportRecord(
        symbol='TEST.N0000',
        fiscal_year=2028,
        period='Annual',
        level='Group',
        units_source='auto',
        status='valid',
    )
    assert check_implausible_period(implausible_2028, today=ref_today) is not None

    upsert_company(CompanyRecord(symbol='TIME.N0000', name='Timeline PLC', sector='Capital Goods'))
    for fy, per, end_dt in [
        (2025, 'Q1', '2024-06-30'),
        (2025, 'Annual', '2025-03-31'),
        (2025, 'Q4', '2025-03-31'),
        (2026, 'Annual', '2026-03-31'),
        (2026, 'Q2', '2025-09-30'),
    ]:
        upsert_report({
            'symbol': 'TIME.N0000',
            'fiscal_year': fy,
            'period': per,
            'level': 'Group',
            'period_end_date': end_dt,
            'revenue': 1_000_000.0,
            'net_profit': 100_000.0,
            'units_source': 'auto',
            'status': 'valid',
        })
    ordered = list_reports_by_symbol('TIME.N0000')
    assert [(r.fiscal_year, r.period) for r in ordered] == [
        (2026, 'Annual'),
        (2026, 'Q2'),
        (2025, 'Annual'),
        (2025, 'Q4'),
        (2025, 'Q1'),
    ]
