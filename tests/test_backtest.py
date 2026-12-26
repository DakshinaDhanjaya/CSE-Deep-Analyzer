from datetime import date, timedelta
from fastapi.testclient import TestClient
import pytest
from server.app import create_app
from server.models import BacktestParams, PriceBar
from server.services.backtest import run_technical_backtest, validate_backtest_params


def _make_bars(
    symbol: str,
    closes: list[float],
    *,
    start: date = date(2025, 1, 1),
    opens: list[float] | None = None,
) -> list[PriceBar]:
    bars: list[PriceBar] = []
    for i, c in enumerate(closes):
        op = opens[i] if opens is not None else c
        bars.append(
            PriceBar(
                symbol=symbol,
                date=(start + timedelta(days=i)).isoformat(),
                open=op,
                high=max(op, c) * 1.01,
                low=min(op, c) * 0.99,
                close=c,
                volume=100_000.0,
                turnover=c * 100_000.0,
            )
        )
    return bars


def _trending_wave() -> tuple[list[float], list[float]]:
    # Down -> Strong Up -> Down -> Strong Up (creates multiple closed round-trips)
    closes: list[float] = []
    opens: list[float] = []
    p = 100.0
    for i in range(120):
        if i < 20:
            nxt = p - 0.5
        elif i < 55:
            nxt = p + 1.2
        elif i < 80:
            nxt = p - 1.1
        else:
            nxt = p + 0.9
        opens.append(round(p * 1.002, 4))
        closes.append(round(max(10.0, nxt), 4))
        p = closes[-1]
    return closes, opens


def test_fee_drag_strictly_reduces_sharpe_and_equity():
    closes, opens = _trending_wave()
    stock = _make_bars('TEST.N0000', closes, opens=opens)
    aspi = _make_bars('ASPI', [10000.0 + i * 10.0 for i in range(len(closes))])

    res_free = run_technical_backtest(
        BacktestParams(
            symbol='TEST.N0000',
            strategy='sma_crossover',
            short_window=5,
            long_window=15,
            transaction_cost_pct=0.0,
            initial_capital=100_000.0,
            execution_mode='next_open',
        ),
        stock,
        aspi,
        annual_risk_free=0.10,
    )
    res_fees = run_technical_backtest(
        BacktestParams(
            symbol='TEST.N0000',
            strategy='sma_crossover',
            short_window=5,
            long_window=15,
            transaction_cost_pct=0.0112,
            initial_capital=100_000.0,
            execution_mode='next_open',
        ),
        stock,
        aspi,
        annual_risk_free=0.10,
    )

    assert res_fees.num_trades >= 2
    assert res_fees.total_fees_lkr > 0
    assert res_fees.final_strategy_equity < res_free.final_strategy_equity
    assert res_fees.total_return < res_free.total_return
    assert res_fees.sharpe < res_free.sharpe
    assert res_fees.round_trip_cost_pct == pytest.approx(2.22, abs=0.02)


def test_no_same_close_lookahead_next_open_vs_next_close():
    # Sharp gap-up on bar after signal flips positive
    closes = [100.0] * 12 + [110.0, 112.0, 114.0, 116.0, 118.0, 120.0]
    opens = [100.0] * 13 + [115.0, 116.0, 117.0, 118.0, 119.0]
    stock = _make_bars('GAP.N0000', closes, opens=opens)

    # First day SMA(2) > SMA(5) occurs at index 12 (close=110.0), so entry executes on bar index 13!
    res_open = run_technical_backtest(
        BacktestParams(
            symbol='GAP.N0000',
            strategy='sma_crossover',
            short_window=2,
            long_window=5,
            transaction_cost_pct=0.0,
            execution_mode='next_open',
        ),
        stock,
    )
    res_close = run_technical_backtest(
        BacktestParams(
            symbol='GAP.N0000',
            strategy='sma_crossover',
            short_window=2,
            long_window=5,
            transaction_cost_pct=0.0,
            execution_mode='next_close',
        ),
        stock,
    )

    assert len(res_open.trade_log) == 1
    assert res_open.trade_log[0].entry_date == stock[13].date
    assert res_open.trade_log[0].entry_price == pytest.approx(115.0, abs=1e-6)
    assert res_open.execution_mode_used == 'next_open'
    assert res_open.open_fallback_count == 0

    assert res_close.trade_log[0].entry_date == stock[13].date
    assert res_close.trade_log[0].entry_price == pytest.approx(112.0, abs=1e-6)
    assert res_close.execution_mode_used == 'next_close'
    # On entry day with next_close fill and 0 fees, equity stays flat at initial capital (no same-close gain captured)
    assert res_close.equity_curve[13].strategy_equity == pytest.approx(100_000.0, abs=1e-6)


def test_next_open_falls_back_cleanly_when_open_missing():
    closes = [100.0] * 10 + [105.0, 108.0, 112.0, 115.0]
    stock = _make_bars('NOOP.N0000', closes)
    for b in stock:
        b.open = None

    res = run_technical_backtest(
        BacktestParams(
            symbol='NOOP.N0000',
            strategy='sma_crossover',
            short_window=2,
            long_window=5,
            execution_mode='next_open',
            transaction_cost_pct=0.0,
        ),
        stock,
    )
    assert res.open_fallback_count >= 1
    assert res.execution_mode_used == 'next_close (open unavailable)'


def test_exact_closed_trade_win_rate_and_open_position_excluded():
    # Single uptrend that opens and stays open -> 0 closed trades -> win_rate must be None
    up = [100.0 + i * 1.5 for i in range(40)]
    stock_up = _make_bars('UP.N0000', up)
    res_open_only = run_technical_backtest(
        BacktestParams(symbol='UP.N0000', strategy='sma_crossover', short_window=3, long_window=10),
        stock_up,
    )
    assert res_open_only.open_position is True
    assert res_open_only.closed_trades == 0
    assert res_open_only.winning_trades == 0
    assert res_open_only.win_rate is None
    assert len(res_open_only.trade_log) == 1
    assert res_open_only.trade_log[0].status == 'open'

    # Wave generating >= 1 closed trade
    closes, opens = _trending_wave()
    stock_w = _make_bars('WAVE.N0000', closes, opens=opens)
    res_wave = run_technical_backtest(
        BacktestParams(symbol='WAVE.N0000', strategy='sma_crossover', short_window=5, long_window=15),
        stock_w,
    )
    closed = [t for t in res_wave.trade_log if t.status == 'closed']
    wins = [t for t in closed if (t.pnl_lkr or 0.0) > 0]
    assert len(closed) == res_wave.closed_trades >= 1
    assert len(wins) == res_wave.winning_trades
    assert res_wave.win_rate == pytest.approx(round((len(wins) / len(closed)) * 100.0, 1), abs=0.1)


def test_common_date_aspi_alignment_and_benchmark_metrics():
    # Stock starts 4 days before ASPI and ends 3 days after ASPI
    stock = _make_bars('STK.N0000', [100.0 + i * 0.5 for i in range(40)], start=date(2025, 1, 1))
    aspi_dates = [date(2025, 1, 5) + timedelta(days=i) for i in range(33)]
    # Remove one interior day to verify forward-fill counter
    aspi = [
        PriceBar(symbol='ASPI', date=d.isoformat(), close=10000.0 + i * 25.0)
        for i, d in enumerate(aspi_dates)
        if i != 10
    ]

    res = run_technical_backtest(
        BacktestParams(
            symbol='STK.N0000',
            strategy='sma_crossover',
            short_window=3,
            long_window=10,
            transaction_cost_pct=0.0112,
        ),
        stock,
        aspi,
        annual_risk_free=0.10,
    )

    assert res.aligned_start_date == '2025-01-05'
    assert res.aligned_end_date == aspi[-1].date
    assert res.aspi_forward_filled_days == 1
    assert res.trading_days == len(res.equity_curve)
    assert res.aspi_total_return_pct is not None
    assert res.aspi_cagr_pct is not None
    assert res.aspi_max_drawdown_pct is not None
    assert res.aspi_sharpe_ratio is not None
    assert res.alpha_pct == pytest.approx(res.total_return - res.aspi_total_return_pct, abs=0.02)
    assert res.cagr_alpha_pct == pytest.approx(res.cagr - res.aspi_cagr_pct, abs=0.02)
    assert res.buy_hold_total_return_pct == res.buy_hold_return


def test_strict_parameter_validation_and_api_errors():
    with pytest.raises(ValueError, match='short_window'):
        validate_backtest_params(
            BacktestParams(symbol='JKH.N0000', strategy='sma_crossover', short_window=30, long_window=20)
        )
    with pytest.raises(ValueError, match='rsi_low'):
        validate_backtest_params(
            BacktestParams(symbol='JKH.N0000', strategy='rsi', rsi_low=70, rsi_high=40)
        )
    with pytest.raises(ValueError, match='macd_fast'):
        validate_backtest_params(
            BacktestParams(symbol='JKH.N0000', strategy='macd', macd_fast=26, macd_slow=12, macd_signal=9)
        )
    with pytest.raises(ValueError, match='start_date'):
        validate_backtest_params(
            BacktestParams(
                symbol='JKH.N0000',
                strategy='sma_crossover',
                start_date='2026-06-01',
                end_date='2026-01-01',
            )
        )

    app = create_app()
    client = TestClient(app)

    r_bad_strat = client.post('/api/backtest', json={'symbol': 'JKH.N0000', 'strategy': 'magic_oracle'})
    assert r_bad_strat.status_code == 400

    r_bad_sma = client.post(
        '/api/backtest',
        json={'symbol': 'JKH.N0000', 'strategy': 'sma_crossover', 'short_window': 50, 'long_window': 20},
    )
    assert r_bad_sma.status_code == 400
    assert 'short_window' in r_bad_sma.json()['error']

    r_bad_rsi = client.post(
        '/api/backtest',
        json={'symbol': 'JKH.N0000', 'strategy': 'rsi', 'rsi_low': 65, 'rsi_high': 35},
    )
    assert r_bad_rsi.status_code == 400
    assert 'rsi_low' in r_bad_rsi.json()['error']

    r_bad_macd = client.post(
        '/api/backtest',
        json={'symbol': 'JKH.N0000', 'strategy': 'macd', 'macd_fast': 20, 'macd_slow': 10, 'macd_signal': 9},
    )
    assert r_bad_macd.status_code == 400
    assert 'macd_fast' in r_bad_macd.json()['error']
