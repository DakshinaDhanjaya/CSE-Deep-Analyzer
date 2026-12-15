from pathlib import Path
from typing import Set
from server.services.downloader import build_target_pdf_path
from server.services.pdf_library import derive_folder_and_period_from_end_date


def test_march_fye_folder_and_period_end_dates(tmp_path: Path) -> None:
    cases = [
        ('2026-03-31', 'Annual', False, 'FY2025-26/2026-03-31_Annual.pdf'),
        ('2026-03-31', 'Quarterly', False, 'FY2025-26/2026-03-31_Q4.pdf'),
        ('2026-06-30', 'Quarterly', False, 'FY2026-27/2026-06-30_Q1.pdf'),
        ('2026-09-30', 'Quarterly', False, 'FY2026-27/2026-09-30_Q2.pdf'),
        ('2026-12-31', 'Quarterly', False, 'FY2026-27/2026-12-31_Q3.pdf'),
        ('2027-03-31', 'Annual', False, 'FY2026-27/2027-03-31_Annual.pdf'),
        ('2026-03-31', 'Annual', True, 'FY2025-26/2026-03-31_Annual_amended.pdf'),
    ]
    for p_end, rtype, amended, expected_rel in cases:
        out = build_target_pdf_path(
            symbol='ACL.N0000',
            fiscal_year=None,
            report_type=rtype,
            period_end_date=p_end,
            is_amended=amended,
            fye_month=3,
            base_dir=tmp_path,
        )
        assert out == tmp_path / 'ACL.N0000' / expected_rel


def test_december_fye_folder_and_period_end_dates(tmp_path: Path) -> None:
    cases = [
        ('2026-03-31', 'Quarterly', 'FY2026/2026-03-31_Q1.pdf'),
        ('2026-06-30', 'Quarterly', 'FY2026/2026-06-30_Q2.pdf'),
        ('2026-09-30', 'Quarterly', 'FY2026/2026-09-30_Q3.pdf'),
        ('2026-12-31', 'Quarterly', 'FY2026/2026-12-31_Q4.pdf'),
        ('2026-12-31', 'Annual', 'FY2026/2026-12-31_Annual.pdf'),
    ]
    for p_end, rtype, expected_rel in cases:
        out = build_target_pdf_path(
            symbol='DIAL.N0000',
            fiscal_year=None,
            report_type=rtype,
            period_end_date=p_end,
            fye_month=12,
            base_dir=tmp_path,
        )
        assert out == tmp_path / 'DIAL.N0000' / expected_rel


def test_collision_v2_and_2026_never_in_fy2027_28_regression(tmp_path: Path) -> None:
    reserved: Set[str] = set()
    p1 = build_target_pdf_path(
        symbol='CFIN.N0000',
        fiscal_year=2028,
        fiscal_period='Q1',
        report_type='Quarterly',
        period_end_date='2026-09-30',
        fye_month=3,
        reserved_paths=reserved,
        base_dir=tmp_path,
    )
    p2 = build_target_pdf_path(
        symbol='CFIN.N0000',
        fiscal_year=2028,
        fiscal_period='Q1',
        report_type='Quarterly',
        period_end_date='2026-09-30',
        fye_month=3,
        reserved_paths=reserved,
        base_dir=tmp_path,
    )
    assert 'FY2027-28' not in str(p1)
    assert p1 == tmp_path / 'CFIN.N0000' / 'FY2026-27' / '2026-09-30_Q2.pdf'
    assert p2 == tmp_path / 'CFIN.N0000' / 'FY2026-27' / '2026-09-30_Q2_v2.pdf'
    fy_lbl, fp_lbl = derive_folder_and_period_from_end_date(
        period_end_date='2026-09-30',
        fye_month=3,
        report_type='Quarterly',
    )
    assert fy_lbl == 'FY2026-27'
    assert fp_lbl == 'Q2'


def test_offline_mode_blocks_downloader_and_proxy_without_network(tmp_path: Path, monkeypatch) -> None:
    import httpx
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.db.connection import create_database, set_db_for_tests
    from server.db.settings import get_settings

    def _forbid_network(*_args, **_kwargs):
        raise AssertionError('Real network call attempted during offline test')

    monkeypatch.setattr(httpx, 'AsyncClient', _forbid_network)

    conn = create_database(tmp_path / 'offline_guard.db')
    set_db_for_tests(conn)
    try:
        assert get_settings().offline_mode is True
        app = create_app()
        with TestClient(app) as client:
            st = client.get('/api/system/status')
            assert st.status_code == 200
            assert st.json()['offline_mode'] is True

            scan_res = client.post('/api/downloader/scan', json={'who_mode': 'all'})
            assert scan_res.status_code == 409
            assert 'Offline mode is on. Turn it off in System to download.' in scan_res.json()['detail']

            start_res = client.post('/api/downloader/start', json={'mode': 'download_only', 'throttle_ms': 1500, 'items': []})
            assert start_res.status_code == 409
            assert 'Offline mode is on. Turn it off in System to download.' in start_res.json()['detail']

            proxy_res = client.get('/api/proxy/dailyMarketSummery')
            assert proxy_res.status_code == 409
            assert 'Offline mode is on. Turn it off in System to download.' in proxy_res.json()['detail']

            tog = client.put('/api/system/offline', json={'offline_mode': False})
            assert tog.status_code == 200
            assert tog.json()['offline_mode'] is False
    finally:
        set_db_for_tests(None)
        conn.close()


def test_annual_vs_quarterly_classification_cic_jkh_march_and_december(tmp_path: Path) -> None:
    import pymupdf
    from server.services.pdf_library import classify_report_type_from_pdf

    cic_q2 = Path('data/pdfs/CIC.N0000/FY2026-27/2026-09-30_Q2.pdf')
    if cic_q2.exists():
        doc = pymupdf.open(str(cic_q2))
        head = '\n'.join(doc[i].get_text('text') or '' for i in range(min(3, len(doc))))
        doc.close()
        assert classify_report_type_from_pdf(str(cic_q2), head) == 'Quarterly'

    jkh_q4 = Path('data/pdfs/JKH.N0000/FY2025-26/2026-03-31_Q4.pdf')
    if jkh_q4.exists():
        doc = pymupdf.open(str(jkh_q4))
        head = '\n'.join(doc[i].get_text('text') or '' for i in range(min(3, len(doc))))
        doc.close()
        assert classify_report_type_from_pdf(str(jkh_q4), head) == 'Quarterly'

    def _make_stmt_pdf(path: Path, header_lines: list[str], pages: int = 1) -> str:
        d = pymupdf.open()
        for pno in range(pages):
            pg = d.new_page()
            if pno == 0:
                y = 60
                for ln in header_lines:
                    pg.insert_text((60, y), ln, fontsize=10)
                    y += 16
        d.save(str(path))
        d.close()
        return str(path)

    march_q4_pdf = _make_stmt_pdf(
        tmp_path / 'march_q4_50pg.pdf',
        [
            'SAMPLE MARCH PLC',
            'STATEMENT OF PROFIT OR LOSS',
            'For the 3 months ended 31 March 2026',
            '2026          2025',
            'Revenue                 100,000       90,000',
            'Cost of sales            60,000       55,000',
            'Profit for the period    20,000       18,000',
        ],
        pages=50,
    )
    assert classify_report_type_from_pdf(march_q4_pdf, 'Annual Report 2025/26 3 months ended 31 March 2026') == 'Quarterly'
    fy_lbl, fp_lbl = derive_folder_and_period_from_end_date(
        period_end_date='2026-03-31',
        fye_month=3,
        report_type='Quarterly',
    )
    assert fy_lbl == 'FY2025-26' and fp_lbl == 'Q4'

    dec_ann_pdf = _make_stmt_pdf(
        tmp_path / 'dec_annual.pdf',
        [
            'SAMPLE DEC PLC Annual Report 2025',
            'STATEMENT OF PROFIT OR LOSS',
            'For the year ended 31 December 2025',
            '2025          2024',
            'Revenue                 500,000      450,000',
            'Cost of sales           300,000      270,000',
            'Profit for the year     100,000       90,000',
        ],
        pages=5,
    )
    assert classify_report_type_from_pdf(dec_ann_pdf, 'Annual Report 2025 For the year ended 31 December 2025') == 'Annual'
    fy_lbl2, fp_lbl2 = derive_folder_and_period_from_end_date(
        period_end_date='2025-12-31',
        fye_month=12,
        report_type='Annual',
    )
    assert fy_lbl2 == 'FY2025' and fp_lbl2 == 'Annual'
