import sqlite3
from datetime import datetime, timezone
from fastapi.testclient import TestClient
import pytest
from server.app import create_app
from server.models import CompanyRecord, PriceBar, ScoreDriversPayload, ScoreRecord
import server.routes.portfolio as port_route


def _seed_temp_portfolio_db(tmp_path):
    db_path = tmp_path / 'portfolio_test.db'
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # Initialize canonical schema cleanly via direct SQL statements matching app tables
    conn.executescript(
        '''
        CREATE TABLE IF NOT EXISTS companies (
            symbol TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sector TEXT NOT NULL,
            isin TEXT,
            last_synced_at TEXT,
            stock_id INTEGER,
            market_cap REAL,
            quantity_issued REAL,
            is_sp_sl20 INTEGER DEFAULT 0,
            fiscal_year_end_month INTEGER
        );
        CREATE TABLE IF NOT EXISTS prices (
            symbol TEXT NOT NULL,
            date TEXT NOT NULL,
            open REAL, high REAL, low REAL,
            close REAL NOT NULL,
            volume REAL, turnover REAL,
            PRIMARY KEY (symbol, date)
        );
        CREATE TABLE IF NOT EXISTS holdings (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            quantity REAL NOT NULL,
            buy_price REAL NOT NULL,
            buy_date TEXT NOT NULL,
            last_seen_rating TEXT
        );
        CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY,
            added_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS scores (
            symbol TEXT PRIMARY KEY,
            composite REAL,
            rating TEXT NOT NULL,
            confidence TEXT NOT NULL,
            pillars_json TEXT NOT NULL,
            drivers_json TEXT NOT NULL,
            flags_json TEXT NOT NULL,
            report_period_used TEXT,
            computed_at TEXT NOT NULL,
            macro_impact_score REAL,
            macro_stance TEXT,
            macro_drivers TEXT,
            macro_regime_version TEXT,
            macro_coverage REAL,
            macro_adjustment_pts REAL,
            macro_return_shift_pct REAL,
            macro_price_bear REAL,
            macro_price_base REAL,
            macro_price_bull REAL,
            macro_upside_pct REAL,
            macro_downside_pct REAL,
            macro_downside_risk_pct REAL,
            macro_risk_level TEXT,
            macro_risk_reward_ratio REAL,
            base_composite REAL,
            base_rating TEXT,
            base_mos_pct REAL,
            data_source TEXT,
            fair_value REAL,
            mos_pct REAL,
            safety_tier TEXT,
            tech_signal TEXT,
            rating_note TEXT,
            rs_rating INTEGER,
            rs_vs_aspi_63d_pct REAL,
            rvol_20d REAL,
            accum_ratio_10d REAL,
            smart_money_signal TEXT,
            market_stage TEXT,
            pct_from_52w_high REAL,
            vcp_tightness REAL,
            action_status TEXT,
            action_reason TEXT,
            playbooks_json TEXT,
            entry_zone_low REAL,
            entry_zone_high REAL,
            stop_loss REAL,
            target_price REAL,
            net_rr_ratio REAL,
            net_upside_pct REAL,
            net_risk_pct REAL
        );
        CREATE TABLE IF NOT EXISTS portfolio_transactions (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            tx_type TEXT NOT NULL,
            tx_date TEXT NOT NULL,
            quantity REAL,
            price REAL,
            fee_lkr REAL NOT NULL DEFAULT 0.0,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        '''
    )
    port_route.ensure_portfolio_transactions_table(conn)
    return conn


def test_ledger_rollup_buy_sell_dividend_split():
    rows = [
        {'symbol': 'HNB.N0000', 'tx_type': 'BUY', 'tx_date': '2026-01-10', 'quantity': 100, 'price': 200.0, 'fee_lkr': 224.0, 'created_at': '1'},
        {'symbol': 'HNB.N0000', 'tx_type': 'SPLIT', 'tx_date': '2026-02-01', 'quantity': 2.0, 'price': None, 'fee_lkr': 0.0, 'created_at': '2'},
        {'symbol': 'HNB.N0000', 'tx_type': 'SELL', 'tx_date': '2026-03-01', 'quantity': 100, 'price': 120.0, 'fee_lkr': 134.4, 'created_at': '3'},
        {'symbol': 'HNB.N0000', 'tx_type': 'DIVIDEND', 'tx_date': '2026-04-01', 'quantity': 100, 'price': 5.0, 'fee_lkr': 0.0, 'created_at': '4'},
    ]
    res = port_route._compute_ledger_rollups(rows)
    # 100 shares @ 200 + 224 fee = 20,224 cost; after 2:1 split => 200 shares @ avg 101.12
    # Selling 100 shares @ 120 - 134.4 fee = 11,865.60 proceeds; cost = 10,112.00 => realized = +1,753.60
    assert res['realized_pnl_lkr'] == pytest.approx(1753.60, abs=0.02)
    assert res['total_dividends_lkr'] == pytest.approx(500.0, abs=0.01)
    assert res['total_fees_paid_lkr'] == pytest.approx(358.40, abs=0.02)


def test_portfolio_fee_adjusted_pnl_concentration_and_tx_crud(tmp_path, monkeypatch):
    conn = _seed_temp_portfolio_db(tmp_path)
    monkeypatch.setattr(port_route, 'get_db', lambda: conn)
    monkeypatch.setattr(
        port_route,
        'list_holdings',
        lambda: [
            type('H', (), {
                'id': 'h1', 'symbol': 'HNB.N0000', 'quantity': 100.0, 'buy_price': 100.0,
                'buy_date': '2026-01-01', 'last_seen_rating': 'Hold',
                'model_dump': lambda self: {
                    'id': 'h1', 'symbol': 'HNB.N0000', 'quantity': 100.0, 'buy_price': 100.0,
                    'buy_date': '2026-01-01', 'last_seen_rating': 'Hold',
                },
            })(),
            type('H', (), {
                'id': 'h2', 'symbol': 'SAMP.N0000', 'quantity': 50.0, 'buy_price': 100.0,
                'buy_date': '2026-01-05', 'last_seen_rating': 'Buy',
                'model_dump': lambda self: {
                    'id': 'h2', 'symbol': 'SAMP.N0000', 'quantity': 50.0, 'buy_price': 100.0,
                    'buy_date': '2026-01-05', 'last_seen_rating': 'Buy',
                },
            })(),
        ],
    )
    monkeypatch.setattr(port_route, 'list_watchlist', lambda: [])
    monkeypatch.setattr(
        port_route,
        'get_company_by_symbol',
        lambda sym: CompanyRecord(symbol=sym, name=f'{sym} PLC', sector='Banks'),
    )
    monkeypatch.setattr(
        port_route,
        'get_latest_price',
        lambda sym: PriceBar(symbol=sym, date='2026-12-25', close=120.0 if sym == 'HNB.N0000' else 100.0),
    )
    monkeypatch.setattr(
        port_route,
        'get_current_macro_regime',
        lambda: {'regime_label': 'Neutral', 'overall_macro_score': -8.0, 'as_of_date': '2026-12-25'},
    )

    drivers_obj = ScoreDriversPayload(metrics={'pe': 6.0, 'dividend_yield': 5.0})
    monkeypatch.setattr(
        port_route,
        'get_score_by_symbol',
        lambda sym: ScoreRecord(
            symbol=sym,
            composite=78.0,
            rating='Buy',
            base_rating='Strong Buy',
            confidence='High',
            pillars={},
            drivers=drivers_obj,
            flags=[],
            computed_at=datetime.now(timezone.utc).isoformat(),
            fair_value=150.0,
            mos_pct=20.0,
            net_rr_ratio=2.4,
            safety_tier='Safe',
            market_stage='Stage 2 (Uptrend)',
            target_price=145.0,
            stop_loss=108.0,
            macro_impact_score=-10.0,
            macro_stance='Neutral',
            macro_downside_risk_pct=18.5,
            macro_price_bear=98.0,
            macro_price_base=130.0,
            macro_price_bull=162.0,
        ),
    )

    client = TestClient(create_app())

    # Record BUY + DIVIDEND via transactions endpoint
    r_tx = client.post(
        '/api/portfolio/transactions',
        json={'symbol': 'HNB.N0000', 'tx_type': 'DIVIDEND', 'tx_date': '2026-06-01', 'quantity': 100, 'price': 4.0, 'fee_lkr': 0.0},
    )
    assert r_tx.status_code == 201
    tx_id = r_tx.json()['id']

    r_port = client.get('/api/portfolio')
    assert r_port.status_code == 200
    body = r_port.json()

    # Fee-adjusted P&L check on HNB (100 sh bought @ 100, current @ 120)
    hnb = next(h for h in body['holdings'] if h['symbol'] == 'HNB.N0000')
    assert hnb['gross_pnl'] == pytest.approx(2000.0, abs=0.01)
    assert hnb['net_cost'] == pytest.approx(10112.0, abs=0.01)
    assert hnb['net_exit_value'] == pytest.approx(11865.60, abs=0.01)
    assert hnb['net_pnl'] == pytest.approx(1753.60, abs=0.01)
    assert hnb['breakeven_price'] == pytest.approx(100.0 * (1.0112 / 0.9888), abs=0.01)
    assert hnb['net_rr_ratio'] == 2.4
    assert hnb['fair_value'] == 150.0
    assert hnb['macro_price_bull'] == 162.0

    # Summary rollups + weighted KPIs + alerts + concentration (>25% stock, >40% sector Banks)
    sm = body['summary']
    assert sm['total_dividends_lkr'] == pytest.approx(400.0, abs=0.01)
    assert sm['weighted_composite_score'] == pytest.approx(78.0, abs=0.1)
    assert sm['weighted_pe'] == pytest.approx(6.0, abs=0.1)
    assert sm['weighted_div_yield_pct'] == pytest.approx(5.0, abs=0.1)
    assert sm['weighted_macro_impact'] == pytest.approx(-10.0, abs=0.1)
    # Regression guard: sub-1% yields stored as percentage points must NOT be multiplied by 100
    sub_pct = port_route._enrich_score_fields(
        ScoreRecord(
            symbol='ACL.N0000',
            composite=60.0,
            rating='Hold',
            confidence='High',
            pillars={},
            drivers=ScoreDriversPayload(metrics={'pe': 12.0, 'dividend_yield': 0.63}),
            flags=[],
            computed_at=datetime.now(timezone.utc).isoformat(),
        ),
        96.0,
        'Capital Goods',
        {},
    )
    assert sub_pct['dividend_yield_pct'] == pytest.approx(0.63, abs=0.01)
    assert len(body['alerts']) == 1  # HNB changed Hold -> Buy
    assert any('Single-stock concentration' in w for w in body['concentration_warnings'])
    assert any('Sector concentration: Banks' in w for w in body['concentration_warnings'])

    # Delete tx cleanly
    r_del = client.delete(f'/api/portfolio/transactions/{tx_id}')
    assert r_del.status_code == 200
    assert client.delete(f'/api/portfolio/transactions/{tx_id}').status_code == 404
    conn.close()


def test_optimizer_candidate_payload_exposes_rr_and_macro_bands():
    from server.services.portfolio_optimizer import _CandidateStock

    c = _CandidateStock(
        symbol='TEST.N0000', stem='TEST', name='Test', sector='Banks', price=100.0,
        rating='Buy', confidence='High', composite=80.0, safety_grade='A',
        stock_safety_score=85.0, investability_score=82.0, mos_pct=25.0,
        div_yield_pct=5.0, pe=6.0, roe_pct=18.0, tech_score=20.0,
        liquidity_penalty=0.0, illiquid=False, is_trap=False,
        expected_annual_return=0.18, div_component=0.05, growth_component=0.07,
        reversion_component=0.06, flags=[], red_flags=[],
        net_rr_ratio=2.3, net_rr_block_reason=None,
        macro_risk_reward_ratio=1.9, macro_price_bear=90.0,
        macro_price_base=118.0, macro_price_bull=145.0,
        fair_value=135.0, safety_tier='Safe', market_stage='Stage 2 (Uptrend)',
    )
    assert c.net_rr_ratio == 2.3
    assert c.macro_risk_reward_ratio == 1.9
    assert c.macro_price_bear == 90.0 and c.macro_price_bull == 145.0
