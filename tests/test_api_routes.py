import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from server.app import create_app
from server.db.connection import close_db, create_database, set_db_for_tests
from server.db.prices import upsert_prices_bulk
from server.models import PriceBar
from server.services import cse_client
from server.services.db_ops import backup_database


@pytest.fixture()
def client():
    db = create_database(':memory:')
    set_db_for_tests(db)
    app = create_app()
    with TestClient(app) as tc:
        yield tc
    set_db_for_tests(None)
    db.close()


def test_health_and_settings_routes(client: TestClient) -> None:
    res = client.get('/api/health')
    assert res.status_code == 200
    assert res.json()['status'] == 'ok'

    s_res = client.get('/api/settings')
    assert s_res.status_code == 200
    assert s_res.json()['pillar_weights']['valuation'] == 30

    bad = client.put(
        '/api/settings',
        json={'pillar_weights': {'valuation': 0, 'quality': 0, 'growth': 0, 'momentum': 0}},
    )
    assert bad.status_code == 400

    ok = client.put('/api/settings', json={'risk_free_rate': 0.11})
    assert ok.status_code == 200
    assert ok.json()['risk_free_rate'] == pytest.approx(0.11)


def test_companies_financials_screener_signals_portfolio_backtest(client: TestClient) -> None:
    sync_res = client.post(
        '/api/companies/sync',
        json={
            'companies': [
                {'symbol': 'TEST.N0000', 'name': 'Test Corp', 'sector': 'Capital Goods'},
            ]
        },
    )
    assert sync_res.status_code == 200
    assert sync_res.json()['count'] == 1

    start = datetime.now(timezone.utc) - timedelta(days=120)
    trade_dates = []
    offset = 0
    while len(trade_dates) < 70:
        d = start + timedelta(days=offset)
        offset += 1
        if d.weekday() < 5:
            trade_dates.append(d.strftime('%Y-%m-%d'))
    bars = [
        PriceBar(
            symbol='TEST.N0000',
            date=trade_dates[i],
            open=100 + i * 0.2,
            high=101 + i * 0.2,
            low=99 + i * 0.2,
            close=100 + i * 0.2,
            volume=100_000,
            turnover=10_000_000,
        )
        for i in range(70)
    ]
    upsert_prices_bulk(bars)

    fin_res = client.post(
        '/api/financials',
        json={
            'company_symbol': 'TEST.N0000',
            'fiscal_year': 2025,
            'period_type': 'Annual',
            'reporting_level': 'Group',
            'units_multiplier': 1000,
            'total_revenue': 1_000_000,
            'net_profit': 150_000,
            'total_assets': 1_500_000,
            'total_equity': 1_000_000,
            'total_liabilities': 500_000,
            'eps_basic': 15,
            'shares_outstanding': 10_000_000,
            'operating_cash_flow': 180_000,
        },
    )
    assert fin_res.status_code == 200
    saved = fin_res.json()['data']
    assert saved['net_profit'] == 150_000_000
    report_id = saved['_id']

    confirm_res = client.post(f'/api/financials/{report_id}/confirm-units', json={'units_multiplier': 1000})
    assert confirm_res.status_code == 200
    assert confirm_res.json()['success'] is True

    scr = client.get('/api/screener')
    assert scr.status_code == 200
    items = scr.json()['items']
    assert len(items) == 1
    assert items[0]['symbol'] == 'TEST.N0000'
    assert items[0]['rating_eligible'] is True

    dbg = client.get('/api/signals/TEST.N0000/debug')
    assert dbg.status_code == 200
    assert dbg.json()['symbol'] == 'TEST.N0000'

    exp = client.post('/api/signals/TEST.N0000/explain')
    assert exp.status_code == 200
    assert 'Test Corp' in exp.json()['explanation']['summary']

    wl = client.post('/api/portfolio/watchlist', json={'symbol': 'TEST.N0000'})
    assert wl.status_code == 201
    hold = client.post(
        '/api/portfolio/holdings',
        json={'symbol': 'TEST.N0000', 'quantity': 100, 'buy_price': 105, 'buy_date': '2026-01-10'},
    )
    assert hold.status_code == 201
    port = client.get('/api/portfolio')
    assert port.status_code == 200
    assert len(port.json()['holdings']) == 1
    assert len(port.json()['watchlist']) == 1

    bt = client.post(
        '/api/backtest',
        json={'symbol': 'TEST.N0000', 'strategy': 'sma_crossover', 'short_window': 5, 'long_window': 20},
    )
    assert bt.status_code == 200
    assert len(bt.json()['equity_curve']) == 70

    ing = client.get('/api/ingestion/status')
    assert ing.status_code == 200
    assert ing.json()['summary']['total_companies'] == 1


def test_cse_client_throttle_retry_and_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    cse_client._memory_cache.clear()
    cse_client._last_request_at = 0.0
    sleep_calls = []
    request_count = 0

    async def fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url: str, headers=None, data=None, json=None):
            nonlocal request_count
            request_count += 1
            if request_count == 1:
                return httpx.Response(503, text='Service Unavailable')
            return httpx.Response(200, text='{"ok": true}')

        async def get(self, url: str, headers=None):
            nonlocal request_count
            request_count += 1
            return httpx.Response(200, text='[{"symbol":"TEST.N0000"}]')

    monkeypatch.setattr(cse_client, 'ensure_online_mode', lambda: None)
    monkeypatch.setattr(asyncio, 'sleep', fake_sleep)
    monkeypatch.setattr(httpx, 'AsyncClient', FakeAsyncClient)

    res1 = asyncio.run(cse_client.fetch_cse_endpoint('allSectors', cache_key='test_retry'))
    assert res1 == {'ok': True}
    assert request_count == 2
    assert any(s >= 1.49 for s in sleep_calls)

    cached = asyncio.run(cse_client.fetch_cse_endpoint('allSectors', cache_key='test_retry'))
    assert cached == {'ok': True}
    assert request_count == 2


def test_backup_database_keeps_last_10(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CSE_DATA_DIR', str(tmp_path))
    db_file = tmp_path / 'cse-analyst.db'
    db = create_database(str(db_file))
    set_db_for_tests(db)
    try:
        for i in range(12):
            time.sleep(0.01)
            backup_database(str(db_file))
        backups = list((tmp_path / 'backups').glob('cse-analyst-*.db'))
        assert len(backups) == 10
    finally:
        close_db()


def test_system_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CSE_DATA_DIR', str(tmp_path))
    db_file = tmp_path / 'cse-analyst.db'
    db = create_database(str(db_file))
    set_db_for_tests(db)
    try:
        app = create_app()
        with TestClient(app) as client:
            res = client.get('/api/system/status')
            assert res.status_code == 200
            data = res.json()
            assert data['performance_profile'] == 'balanced'
            assert data['parse_workers'] == 2
            assert data['hardware']['cpu_logical'] >= 1
            assert 'pdfs_count' in data['storage']

            upd = client.put('/api/system/profile', json={'performance_profile': 'eco'})
            assert upd.status_code == 200
            assert upd.json()['performance_profile'] == 'eco'
            assert upd.json()['parse_workers'] == 1

            bk = client.post('/api/system/backup')
            assert bk.status_code == 200
            assert bk.json()['success'] is True
            assert bk.json()['status']['storage']['backups_count'] == 1
    finally:
        close_db()
