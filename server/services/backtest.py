import math
from datetime import datetime, timezone
from typing import List, Optional
from ..models import BacktestParams, BacktestPoint, BacktestResult, PriceBar
from .math_utils import (
    cagr,
    daily_returns,
    ema_series,
    linear_score,
    max_drawdown,
    mean,
    rsi,
    sharpe_ratio,
    sma,
    to_fixed,
)


def _compute_signal_at_index(closes: List[float], idx: int, params: BacktestParams) -> bool:
    sl = closes[: idx + 1]
    if params.strategy == 'sma_crossover':
        short_win = params.short_window or 20
        long_win = params.long_window or 50
        short_sma = sma(sl, short_win)
        long_sma = sma(sl, long_win)
        if short_sma is None or long_sma is None:
            return False
        return short_sma > long_sma

    if params.strategy == 'rsi':
        low = params.rsi_low if params.rsi_low is not None else 35.0
        high = params.rsi_high if params.rsi_high is not None else 70.0
        val = rsi(sl, 14)
        if val is None:
            return False
        return low <= val <= high

    if params.strategy == 'macd':
        if len(sl) < 35:
            return False
        ema12 = ema_series(sl, 12)
        ema26 = ema_series(sl, 26)
        diffs = [
            a - b
            for a, b in zip(ema12, ema26)
            if a is not None and b is not None and math.isfinite(a) and math.isfinite(b)
        ]
        if len(diffs) < 9:
            return False
        sig = ema_series(diffs, 9)
        last_sig = sig[-1]
        if last_sig is None or not math.isfinite(last_sig):
            return False
        return diffs[-1] - last_sig > 0

    threshold = params.momentum_threshold if params.momentum_threshold is not None else 60.0
    sma50 = sma(sl, 50)
    rsi14 = rsi(sl, 14)
    parts: List[float] = []
    if sma50 is not None and sma50 > 0:
        parts.append(linear_score((sl[-1] - sma50) / sma50, -0.15, 0.15))
    if rsi14 is not None:
        parts.append(
            linear_score(rsi14, 25, 65, 25, 90)
            if rsi14 <= 70
            else linear_score(rsi14, 90, 70, 45, 75)
        )
    avg = mean(parts)
    return avg is not None and avg >= threshold


def _date_ms(date_str: str) -> float:
    clean = date_str.strip()
    if len(clean) == 10 and clean[4] == '-' and clean[7] == '-':
        clean = f'{clean}T00:00:00+00:00'
    dt = datetime.fromisoformat(clean)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp() * 1000.0


def run_technical_backtest(
    params: BacktestParams,
    stock_bars: List[PriceBar],
    aspi_bars: Optional[List[PriceBar]] = None,
    annual_risk_free: float = 0.1,
) -> BacktestResult:
    sorted_bars = sorted(
        [b for b in stock_bars if math.isfinite(b.close) and b.close > 0],
        key=lambda b: b.date,
    )
    if len(sorted_bars) < 2:
        raise ValueError('Insufficient price history for backtesting (need at least 2 daily bars).')

    initial_capital = params.initial_capital if params.initial_capital is not None else 100_000.0
    tx_cost = params.transaction_cost_pct if params.transaction_cost_pct is not None else 0.0112
    closes = [b.close for b in sorted_bars]
    aspi_by_date = {a.date: a.close for a in (aspi_bars or [])}
    first_aspi = next((aspi_by_date.get(b.date) for b in sorted_bars if (aspi_by_date.get(b.date) or 0) > 0), None)

    strategy_equity = initial_capital
    buy_hold_equity = initial_capital
    in_position = False
    entry_equity = initial_capital
    trades = 0
    wins = 0
    last_aspi_close = first_aspi

    equity_curve: List[BacktestPoint] = [
        BacktestPoint(
            date=sorted_bars[0].date,
            strategy_equity=to_fixed(strategy_equity, 2),
            buy_hold_equity=to_fixed(buy_hold_equity, 2),
            aspi_equity=initial_capital if first_aspi else None,
        )
    ]

    strategy_daily_returns: List[float] = []

    for i in range(1, len(sorted_bars)):
        prev_close = closes[i - 1]
        curr_close = closes[i]
        bar_ret = (curr_close - prev_close) / prev_close if prev_close > 0 else 0.0

        signal_prev_day = _compute_signal_at_index(closes, i - 1, params)
        daily_strat_ret = 0.0

        if signal_prev_day and not in_position:
            strategy_equity *= 1.0 - tx_cost
            entry_equity = strategy_equity
            in_position = True
            trades += 1
        elif not signal_prev_day and in_position:
            strategy_equity *= 1.0 - tx_cost
            if strategy_equity > entry_equity:
                wins += 1
            in_position = False
            trades += 1

        if in_position:
            before = strategy_equity
            strategy_equity *= 1.0 + bar_ret
            daily_strat_ret = (strategy_equity - before) / before if before > 0 else 0.0

        buy_hold_equity *= 1.0 + bar_ret
        strategy_daily_returns.append(daily_strat_ret)

        aspi_close = aspi_by_date.get(sorted_bars[i].date)
        if aspi_close and aspi_close > 0:
            last_aspi_close = aspi_close
        aspi_equity = (
            to_fixed((last_aspi_close / first_aspi) * initial_capital, 2)
            if first_aspi and last_aspi_close
            else None
        )

        equity_curve.append(
            BacktestPoint(
                date=sorted_bars[i].date,
                strategy_equity=to_fixed(strategy_equity, 2),
                buy_hold_equity=to_fixed(buy_hold_equity, 2),
                aspi_equity=aspi_equity,
            )
        )

    if in_position and strategy_equity > entry_equity:
        wins += 1

    total_return = (strategy_equity - initial_capital) / initial_capital
    buy_hold_return = (buy_hold_equity - initial_capital) / initial_capital
    last_aspi_equity = equity_curve[-1].aspi_equity
    aspi_return = (
        (last_aspi_equity - initial_capital) / initial_capital
        if last_aspi_equity is not None
        else None
    )

    years = max(
        (_date_ms(sorted_bars[-1].date) - _date_ms(sorted_bars[0].date))
        / (365.25 * 24.0 * 60.0 * 60.0 * 1000.0),
        1.0 / 252.0,
    )
    strat_cagr = cagr(initial_capital, strategy_equity, years) or 0.0
    mdd = max_drawdown([p.strategy_equity for p in equity_curve]) or 0.0
    sharpe = sharpe_ratio(strategy_daily_returns, annual_risk_free) or 0.0
    completed_round_trips = max(1, math.ceil(trades / 2.0))
    win_rate = wins / completed_round_trips if trades > 0 else 0.0

    return BacktestResult(
        symbol=params.symbol,
        strategy=params.strategy,
        start_date=sorted_bars[0].date,
        end_date=sorted_bars[-1].date,
        total_return=to_fixed(total_return * 100.0, 2),
        cagr=to_fixed(strat_cagr * 100.0, 2),
        max_drawdown=to_fixed(mdd * 100.0, 2),
        sharpe=to_fixed(sharpe, 2),
        win_rate=to_fixed(min(1.0, win_rate) * 100.0, 1),
        num_trades=trades,
        buy_hold_return=to_fixed(buy_hold_return * 100.0, 2),
        aspi_return=to_fixed(aspi_return * 100.0, 2) if aspi_return is not None else None,
        equity_curve=equity_curve,
        note='Technical/momentum rules only. Historical fundamentals are not backtested due to absence of point-in-time filing timestamps.',
    )


def extract_daily_returns(closes: List[float]) -> List[float]:
    return daily_returns(closes)
