import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from ..models import BacktestParams, BacktestPoint, BacktestResult, BacktestTradeRecord, PriceBar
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

VALID_STRATEGIES = {'sma_crossover', 'rsi', 'macd', 'momentum_threshold'}
VALID_EXECUTION_MODES = {'next_open', 'next_close'}


def _parse_iso_date(date_str: str, field_name: str = 'date') -> datetime:
    clean = str(date_str or '').strip()
    if len(clean) != 10 or clean[4] != '-' or clean[7] != '-':
        raise ValueError(f'Invalid {field_name} format: {date_str!r} (expected YYYY-MM-DD).')
    try:
        return datetime.strptime(clean, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(f'Invalid {field_name} value: {date_str!r}.') from exc


def validate_backtest_params(params: BacktestParams) -> None:
    if params.strategy not in VALID_STRATEGIES:
        raise ValueError(f'Unsupported strategy: {params.strategy!r}. Valid options: {sorted(VALID_STRATEGIES)}.')

    if params.execution_mode not in VALID_EXECUTION_MODES:
        raise ValueError(f'Unsupported execution_mode: {params.execution_mode!r}.')

    initial_capital = params.initial_capital if params.initial_capital is not None else 100_000.0
    if not math.isfinite(initial_capital) or initial_capital <= 0:
        raise ValueError('initial_capital must be a positive finite number.')

    tx_cost = params.transaction_cost_pct if params.transaction_cost_pct is not None else 0.0112
    if not math.isfinite(tx_cost) or tx_cost < 0 or tx_cost >= 0.25:
        raise ValueError('transaction_cost_pct must be between 0 (inclusive) and 0.25 (exclusive).')

    if params.strategy == 'sma_crossover':
        short_win = params.short_window if params.short_window is not None else 20
        long_win = params.long_window if params.long_window is not None else 50
        if short_win < 2 or long_win < 5:
            raise ValueError('SMA windows must satisfy short_window >= 2 and long_window >= 5.')
        if short_win >= long_win:
            raise ValueError(f'short_window ({short_win}) must be strictly less than long_window ({long_win}).')

    elif params.strategy == 'rsi':
        low = params.rsi_low if params.rsi_low is not None else 35.0
        high = params.rsi_high if params.rsi_high is not None else 70.0
        if not (1.0 <= low <= 99.0 and 1.0 <= high <= 99.0):
            raise ValueError('rsi_low and rsi_high must be within [1, 99].')
        if low >= high:
            raise ValueError(f'rsi_low ({low}) must be strictly less than rsi_high ({high}).')

    elif params.strategy == 'macd':
        fast = params.macd_fast if params.macd_fast is not None else 12
        slow = params.macd_slow if params.macd_slow is not None else 26
        sig_win = params.macd_signal if params.macd_signal is not None else 9
        if fast < 2 or slow < 3 or sig_win < 1:
            raise ValueError('MACD parameters must satisfy macd_fast >= 2, macd_slow >= 3, and macd_signal >= 1.')
        if fast >= slow:
            raise ValueError(f'macd_fast ({fast}) must be strictly less than macd_slow ({slow}).')

    if params.start_date:
        _parse_iso_date(params.start_date, 'start_date')
    if params.end_date:
        _parse_iso_date(params.end_date, 'end_date')
    if params.start_date and params.end_date and params.start_date >= params.end_date:
        raise ValueError(f'start_date ({params.start_date}) must be strictly before end_date ({params.end_date}).')


def _compute_signal_at_index(closes: List[float], idx: int, params: BacktestParams) -> bool:
    if idx < 0:
        return False
    sl = closes[: idx + 1]
    if params.strategy == 'sma_crossover':
        short_win = params.short_window if params.short_window is not None else 20
        long_win = params.long_window if params.long_window is not None else 50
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
        fast = params.macd_fast if params.macd_fast is not None else 12
        slow = params.macd_slow if params.macd_slow is not None else 26
        sig_win = params.macd_signal if params.macd_signal is not None else 9
        if len(sl) < slow + sig_win:
            return False
        ema_fast = ema_series(sl, fast)
        ema_slow = ema_series(sl, slow)
        diffs = [
            a - b
            for a, b in zip(ema_fast, ema_slow)
            if a is not None and b is not None and math.isfinite(a) and math.isfinite(b)
        ]
        if len(diffs) < sig_win:
            return False
        sig = ema_series(diffs, sig_win)
        last_sig = sig[-1]
        if last_sig is None or not math.isfinite(last_sig):
            return False
        return diffs[-1] - last_sig > 0

    if params.strategy == 'momentum_threshold':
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

    raise ValueError(f'Unsupported strategy: {params.strategy!r}.')


def _date_ms(date_str: str) -> float:
    clean = date_str.strip()
    if len(clean) == 10 and clean[4] == '-' and clean[7] == '-':
        clean = f'{clean}T00:00:00+00:00'
    dt = datetime.fromisoformat(clean)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp() * 1000.0


def _days_between(start_date: str, end_date: str) -> int:
    try:
        d0 = _parse_iso_date(start_date)
        d1 = _parse_iso_date(end_date)
        return max(0, (d1.date() - d0.date()).days)
    except ValueError:
        return 0


def _dedupe_bars(bars: List[PriceBar]) -> List[PriceBar]:
    by_date: Dict[str, PriceBar] = {}
    for b in bars:
        if not b.date or not math.isfinite(b.close) or b.close <= 0:
            continue
        by_date[b.date[:10]] = b.model_copy(update={'date': b.date[:10]})
    return [by_date[d] for d in sorted(by_date.keys())]


def _equity_metrics(
    curve: List[float],
    daily_rets: List[float],
    years: float,
    annual_risk_free: float,
) -> Tuple[float, float, float, float]:
    start_val = curve[0]
    end_val = curve[-1]
    tot_ret = ((end_val - start_val) / start_val) if start_val > 0 else 0.0
    ann_cagr = cagr(start_val, end_val, years) or 0.0
    mdd = max_drawdown(curve) or 0.0
    sr = sharpe_ratio(daily_rets, annual_risk_free) or 0.0
    return (
        to_fixed(tot_ret * 100.0, 2),
        to_fixed(ann_cagr * 100.0, 2),
        to_fixed(mdd * 100.0, 2),
        to_fixed(sr, 2),
    )


def run_technical_backtest(
    params: BacktestParams,
    stock_bars: List[PriceBar],
    aspi_bars: Optional[List[PriceBar]] = None,
    annual_risk_free: float = 0.1,
) -> BacktestResult:
    validate_backtest_params(params)

    all_stock = _dedupe_bars(stock_bars)
    if len(all_stock) < 2:
        raise ValueError('Insufficient price history for backtesting (need at least 2 daily bars).')

    all_aspi = _dedupe_bars(aspi_bars or [])
    aspi_by_date: Dict[str, float] = {b.date: b.close for b in all_aspi}

    # Align stock and ASPI to common overlapping date window (intersected with user dates if given)
    stock_min, stock_max = all_stock[0].date, all_stock[-1].date
    has_aspi_overlap = False
    if all_aspi:
        ov_start = max(stock_min, all_aspi[0].date)
        ov_end = min(stock_max, all_aspi[-1].date)
        if ov_start < ov_end:
            has_aspi_overlap = True
            win_start, win_end = ov_start, ov_end
        else:
            win_start, win_end = stock_min, stock_max
    else:
        win_start, win_end = stock_min, stock_max

    if params.start_date:
        win_start = max(win_start, params.start_date)
    if params.end_date:
        win_end = min(win_end, params.end_date)

    aligned_indices = [
        idx for idx, b in enumerate(all_stock) if win_start <= b.date <= win_end
    ]
    if len(aligned_indices) < 2:
        raise ValueError('Insufficient overlapping price bars in the selected date window (need at least 2 trading days).')

    initial_capital = float(params.initial_capital if params.initial_capital is not None else 100_000.0)
    tx_cost = float(params.transaction_cost_pct if params.transaction_cost_pct is not None else 0.0112)
    exec_mode = params.execution_mode
    all_closes = [b.close for b in all_stock]

    first_bar = all_stock[aligned_indices[0]]
    aligned_start = first_bar.date
    aligned_end = all_stock[aligned_indices[-1]].date

    first_aspi: Optional[float] = None
    last_aspi_close: Optional[float] = None
    aspi_ff_days = 0
    if has_aspi_overlap:
        if aligned_start in aspi_by_date:
            first_aspi = aspi_by_date[aligned_start]
        else:
            prior_dates = [d for d in aspi_by_date.keys() if d <= aligned_start]
            if prior_dates:
                first_aspi = aspi_by_date[max(prior_dates)]
                aspi_ff_days += 1
            else:
                first_aspi = aspi_by_date[min(aspi_by_date.keys())]
        last_aspi_close = first_aspi

    cash = initial_capital
    shares = 0.0
    in_position = False
    strategy_equity = initial_capital
    buy_hold_equity = initial_capital
    bh_start_close = first_bar.close

    trade_log: List[BacktestTradeRecord] = []
    entry_date = ''
    entry_price = 0.0
    entry_cash_invested = 0.0
    entry_fee_paid = 0.0
    num_trade_actions = 0
    closed_trades = 0
    winning_trades = 0
    total_fees_lkr = 0.0
    open_fallback_count = 0
    exec_attempts = 0

    equity_curve: List[BacktestPoint] = [
        BacktestPoint(
            date=aligned_start,
            strategy_equity=to_fixed(strategy_equity, 2),
            buy_hold_equity=to_fixed(buy_hold_equity, 2),
            aspi_equity=to_fixed(initial_capital, 2) if first_aspi else None,
            signal_event=None,
        )
    ]
    strategy_daily_returns: List[float] = []
    bh_daily_returns: List[float] = []
    aspi_daily_returns: List[float] = []
    prev_bh_equity = buy_hold_equity
    prev_aspi_equity = initial_capital if first_aspi else None

    for k in range(1, len(aligned_indices)):
        idx = aligned_indices[k]
        bar = all_stock[idx]
        prev_equity = strategy_equity

        # Signal strictly uses closes up to idx - 1 (zero future-bar lookahead)
        signal_prev_day = _compute_signal_at_index(all_closes, idx - 1, params)
        signal_event: Optional[str] = None

        def _exec_price() -> float:
            nonlocal open_fallback_count, exec_attempts
            exec_attempts += 1
            if exec_mode == 'next_open':
                if bar.open is not None and math.isfinite(bar.open) and bar.open > 0:
                    return float(bar.open)
                open_fallback_count += 1
                return float(bar.close)
            return float(bar.close)

        if signal_prev_day and not in_position:
            ep = _exec_price()
            # CSE fee-inclusive sizing: gross_spend * (1 + tx_cost) == cash
            gross_spend = cash / (1.0 + tx_cost)
            entry_fee = cash - gross_spend
            shares = gross_spend / ep
            total_fees_lkr += entry_fee
            entry_date = bar.date
            entry_price = ep
            entry_cash_invested = cash
            entry_fee_paid = entry_fee
            cash = 0.0
            in_position = True
            num_trade_actions += 1
            signal_event = 'entry'
            # Mark-to-market at bar close (captures close-open intraday move only if next_open)
            strategy_equity = shares * bar.close
        elif not signal_prev_day and in_position:
            ep = _exec_price()
            gross_proceeds = shares * ep
            exit_fee = gross_proceeds * tx_cost
            net_proceeds = gross_proceeds - exit_fee
            total_fees_lkr += exit_fee
            pnl = net_proceeds - entry_cash_invested
            gross_ret_pct = ((ep / entry_price) - 1.0) * 100.0 if entry_price > 0 else 0.0
            net_ret_pct = (pnl / entry_cash_invested) * 100.0 if entry_cash_invested > 0 else 0.0
            closed_trades += 1
            if pnl > 0:
                winning_trades += 1
            trade_log.append(
                BacktestTradeRecord(
                    trade_no=len(trade_log) + 1,
                    entry_date=entry_date,
                    entry_price=to_fixed(entry_price, 2),
                    exit_date=bar.date,
                    exit_price=to_fixed(ep, 2),
                    shares=to_fixed(shares, 4),
                    gross_return_pct=to_fixed(gross_ret_pct, 2),
                    net_return_pct=to_fixed(net_ret_pct, 2),
                    fees_lkr=to_fixed(entry_fee_paid + exit_fee, 2),
                    pnl_lkr=to_fixed(pnl, 2),
                    holding_days=_days_between(entry_date, bar.date),
                    status='closed',
                )
            )
            cash = net_proceeds
            shares = 0.0
            in_position = False
            num_trade_actions += 1
            signal_event = 'exit'
            strategy_equity = cash
        elif in_position:
            strategy_equity = shares * bar.close
        else:
            strategy_equity = cash

        # P0 fix: daily return measured prev_equity -> end-of-day equity AFTER all entry/exit fees
        strat_ret = (strategy_equity - prev_equity) / prev_equity if prev_equity > 0 else 0.0
        strategy_daily_returns.append(strat_ret)

        buy_hold_equity = (bar.close / bh_start_close) * initial_capital if bh_start_close > 0 else initial_capital
        bh_ret = (buy_hold_equity - prev_bh_equity) / prev_bh_equity if prev_bh_equity > 0 else 0.0
        bh_daily_returns.append(bh_ret)
        prev_bh_equity = buy_hold_equity

        aspi_equity_val: Optional[float] = None
        if has_aspi_overlap and first_aspi:
            if bar.date in aspi_by_date:
                last_aspi_close = aspi_by_date[bar.date]
            else:
                aspi_ff_days += 1
            if last_aspi_close is not None:
                aspi_equity_val = (last_aspi_close / first_aspi) * initial_capital
                if prev_aspi_equity is not None and prev_aspi_equity > 0:
                    aspi_daily_returns.append((aspi_equity_val - prev_aspi_equity) / prev_aspi_equity)
                prev_aspi_equity = aspi_equity_val

        equity_curve.append(
            BacktestPoint(
                date=bar.date,
                strategy_equity=to_fixed(strategy_equity, 2),
                buy_hold_equity=to_fixed(buy_hold_equity, 2),
                aspi_equity=to_fixed(aspi_equity_val, 2) if aspi_equity_val is not None else None,
                signal_event=signal_event,  # type: ignore[arg-type]
            )
        )

    if in_position:
        last_close = all_stock[aligned_indices[-1]].close
        open_val = shares * last_close
        open_pnl = open_val - entry_cash_invested
        gross_ret_pct = ((last_close / entry_price) - 1.0) * 100.0 if entry_price > 0 else 0.0
        net_ret_pct = (open_pnl / entry_cash_invested) * 100.0 if entry_cash_invested > 0 else 0.0
        trade_log.append(
            BacktestTradeRecord(
                trade_no=len(trade_log) + 1,
                entry_date=entry_date,
                entry_price=to_fixed(entry_price, 2),
                exit_date=None,
                exit_price=None,
                shares=to_fixed(shares, 4),
                gross_return_pct=to_fixed(gross_ret_pct, 2),
                net_return_pct=to_fixed(net_ret_pct, 2),
                fees_lkr=to_fixed(entry_fee_paid, 2),
                pnl_lkr=to_fixed(open_pnl, 2),
                holding_days=_days_between(entry_date, aligned_end),
                status='open',
            )
        )

    years = max(
        (_date_ms(aligned_end) - _date_ms(aligned_start))
        / (365.25 * 24.0 * 60.0 * 60.0 * 1000.0),
        1.0 / 252.0,
    )

    strat_curve_vals = [p.strategy_equity for p in equity_curve]
    bh_curve_vals = [p.buy_hold_equity for p in equity_curve]
    strat_ret_pct, strat_cagr_pct, strat_mdd_pct, strat_sharpe = _equity_metrics(
        strat_curve_vals, strategy_daily_returns, years, annual_risk_free
    )
    bh_ret_pct, bh_cagr_pct, bh_mdd_pct, bh_sharpe = _equity_metrics(
        bh_curve_vals, bh_daily_returns, years, annual_risk_free
    )

    aspi_ret_pct: Optional[float] = None
    aspi_cagr_pct: Optional[float] = None
    aspi_mdd_pct: Optional[float] = None
    aspi_sharpe: Optional[float] = None
    final_aspi_equity: Optional[float] = None
    alpha_pct: Optional[float] = None
    cagr_alpha_pct: Optional[float] = None

    if has_aspi_overlap and first_aspi:
        aspi_curve_vals = [p.aspi_equity for p in equity_curve if p.aspi_equity is not None]
        if len(aspi_curve_vals) >= 2:
            aspi_ret_pct, aspi_cagr_pct, aspi_mdd_pct, aspi_sharpe = _equity_metrics(
                aspi_curve_vals, aspi_daily_returns, years, annual_risk_free
            )
            final_aspi_equity = aspi_curve_vals[-1]
            alpha_pct = to_fixed(strat_ret_pct - aspi_ret_pct, 2)
            cagr_alpha_pct = to_fixed(strat_cagr_pct - aspi_cagr_pct, 2)

    win_rate_pct: Optional[float] = (
        to_fixed((winning_trades / closed_trades) * 100.0, 1) if closed_trades > 0 else None
    )
    round_trip_cost_pct = to_fixed((1.0 - (1.0 - tx_cost) / (1.0 + tx_cost)) * 100.0, 2)

    if exec_mode == 'next_close':
        exec_used = 'next_close'
    elif open_fallback_count == 0:
        exec_used = 'next_open'
    elif exec_attempts > 0 and open_fallback_count == exec_attempts:
        exec_used = 'next_close (open unavailable)'
    else:
        exec_used = 'next_open (with close fallback)'

    return BacktestResult(
        symbol=params.symbol,
        strategy=params.strategy,
        start_date=aligned_start,
        end_date=aligned_end,
        aligned_start_date=aligned_start,
        aligned_end_date=aligned_end,
        trading_days=len(aligned_indices),
        aspi_forward_filled_days=aspi_ff_days,
        initial_capital=to_fixed(initial_capital, 2),
        final_strategy_equity=to_fixed(strategy_equity, 2),
        final_buy_hold_equity=to_fixed(buy_hold_equity, 2),
        final_aspi_equity=to_fixed(final_aspi_equity, 2) if final_aspi_equity is not None else None,
        transaction_cost_pct=round(tx_cost, 6),
        round_trip_cost_pct=round_trip_cost_pct,
        execution_mode_requested=exec_mode,
        execution_mode_used=exec_used,
        open_fallback_count=open_fallback_count,
        total_return=strat_ret_pct,
        cagr=strat_cagr_pct,
        max_drawdown=strat_mdd_pct,
        sharpe=strat_sharpe,
        win_rate=win_rate_pct,
        num_trades=num_trade_actions,
        closed_trades=closed_trades,
        winning_trades=winning_trades,
        open_position=in_position,
        total_fees_lkr=to_fixed(total_fees_lkr, 2),
        buy_hold_return=bh_ret_pct,
        buy_hold_total_return_pct=bh_ret_pct,
        buy_hold_cagr_pct=bh_cagr_pct,
        buy_hold_max_drawdown_pct=bh_mdd_pct,
        buy_hold_sharpe_ratio=bh_sharpe,
        aspi_return=aspi_ret_pct,
        aspi_total_return_pct=aspi_ret_pct,
        aspi_cagr_pct=aspi_cagr_pct,
        aspi_max_drawdown_pct=aspi_mdd_pct,
        aspi_sharpe_ratio=aspi_sharpe,
        alpha_pct=alpha_pct,
        cagr_alpha_pct=cagr_alpha_pct,
        trade_log=trade_log,
        equity_curve=equity_curve,
        note=(
            'Technical/momentum rules only. Signals evaluate strictly prior closes (t-1) and execute on bar t '
            f'({exec_used}) with fee-inclusive daily returns. Historical fundamentals are excluded due to '
            'absence of point-in-time filing timestamps.'
        ),
    )


def extract_daily_returns(closes: List[float]) -> List[float]:
    return daily_returns(closes)
