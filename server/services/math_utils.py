import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, TypedDict


class PiotroskiInput(TypedDict):
    net_profit: Optional[float]
    total_assets: Optional[float]
    operating_cash_flow: Optional[float]
    long_term_debt: Optional[float]
    current_assets: Optional[float]
    current_liabilities: Optional[float]
    shares_outstanding: Optional[float]
    gross_profit: Optional[float]
    revenue: Optional[float]


def js_round(value: float) -> int:
    return int(math.floor(value + 0.5))


def to_fixed(value: float, digits: int) -> float:
    if digits == 0:
        return float(js_round(value))
    d = Decimal(value)
    q = Decimal('1.' + '0' * digits)
    return float(d.quantize(q, rounding=ROUND_HALF_UP))


def clamp(value: float, min_val: float, max_val: float) -> float:
    return max(min_val, min(max_val, value))


def mean(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def median(values: List[float]) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2 == 0:
        return (s[mid - 1] + s[mid]) / 2.0
    return s[mid]


def stddev(values: List[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    avg = mean(values)
    if avg is None:
        return None
    sq = sum((v - avg) * (v - avg) for v in values)
    return math.sqrt(sq / (len(values) - 1))


def sma(values: List[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    return sum(values[-period:]) / period


def ema_series(values: List[float], period: int) -> List[Optional[float]]:
    if period <= 0 or len(values) < period:
        return []
    k = 2.0 / (period + 1)
    initial = sum(values[:period]) / period
    out: List[Optional[float]] = [None] * len(values)
    out[period - 1] = initial
    prev = initial
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def rsi(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) <= period:
        return None
    gain_sum = 0.0
    loss_sum = 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        if diff >= 0:
            gain_sum += diff
        else:
            loss_sum += -diff
    avg_gain = gain_sum / period
    avg_loss = loss_sum / period

    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = diff if diff > 0 else 0.0
        loss = -diff if diff < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def macd(closes: List[float]) -> Optional[Dict[str, float]]:
    if len(closes) < 35:
        return None
    ema12 = ema_series(closes, 12)
    ema26 = ema_series(closes, 26)
    diff_series: List[float] = []
    for a, b in zip(ema12, ema26):
        if a is not None and b is not None and math.isfinite(a) and math.isfinite(b):
            diff_series.append(a - b)
    if len(diff_series) < 9:
        return None
    signal_series = ema_series(diff_series, 9)
    signal = signal_series[-1]
    if signal is None or not math.isfinite(signal):
        return None
    macd_line = diff_series[-1]
    return {
        'macdLine': macd_line,
        'signalLine': signal,
        'histogram': macd_line - signal,
    }


def max_drawdown(series: List[float]) -> Optional[float]:
    if len(series) < 2:
        return None
    peak = series[0]
    worst = 0.0
    for val in series:
        if val > peak:
            peak = val
        if peak > 0:
            dd = (peak - val) / peak
            if dd > worst:
                worst = dd
    return worst


def daily_returns(closes: List[float]) -> List[float]:
    out: List[float] = []
    for i in range(1, len(closes)):
        if closes[i - 1] > 0:
            out.append((closes[i] - closes[i - 1]) / closes[i - 1])
    return out


def annualized_volatility(closes: List[float]) -> Optional[float]:
    rets = daily_returns(closes)
    sd = stddev(rets)
    if sd is None:
        return None
    return sd * math.sqrt(252)


def sharpe_ratio(rets: List[float], annual_risk_free: float = 0.0) -> Optional[float]:
    sd = stddev(rets)
    avg = mean(rets)
    if sd is None or avg is None or sd == 0:
        return None
    daily_rf = annual_risk_free / 252.0
    return ((avg - daily_rf) / sd) * math.sqrt(252)


def cagr(start_value: float, end_value: float, years: float) -> Optional[float]:
    if start_value <= 0 or end_value <= 0 or years <= 0:
        return None
    return math.pow(end_value / start_value, 1.0 / years) - 1.0


def graham_number(eps: float, bvps: float) -> Optional[float]:
    if eps <= 0 or bvps <= 0:
        return None
    return math.sqrt(22.5 * eps * bvps)


def altman_z_double_prime(
    current_assets: float,
    current_liabilities: float,
    retained_earnings: float,
    ebit: float,
    total_assets: float,
    total_equity: float,
    total_liabilities: float,
) -> Optional[float]:
    if total_assets <= 0 or total_liabilities <= 0:
        return None
    x1 = (current_assets - current_liabilities) / total_assets
    x2 = retained_earnings / total_assets
    x3 = ebit / total_assets
    x4 = total_equity / total_liabilities
    return 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4


def piotroski_f_score_details(curr: PiotroskiInput, prev: PiotroskiInput) -> Dict[str, Optional[int]]:
    passed = 0
    computable = 0

    curr_roa = (
        curr['net_profit'] / curr['total_assets']
        if curr['net_profit'] is not None and curr['total_assets'] is not None and curr['total_assets'] > 0
        else None
    )
    prev_roa = (
        prev['net_profit'] / prev['total_assets']
        if prev['net_profit'] is not None and prev['total_assets'] is not None and prev['total_assets'] > 0
        else None
    )

    if curr_roa is not None:
        computable += 1
        if curr_roa > 0:
            passed += 1

    if curr['operating_cash_flow'] is not None:
        computable += 1
        if curr['operating_cash_flow'] > 0:
            passed += 1

    if curr_roa is not None and prev_roa is not None:
        computable += 1
        if curr_roa > prev_roa:
            passed += 1

    if curr['operating_cash_flow'] is not None and curr['net_profit'] is not None:
        computable += 1
        if curr['operating_cash_flow'] > curr['net_profit']:
            passed += 1

    if (
        curr['long_term_debt'] is not None
        and prev['long_term_debt'] is not None
        and curr['total_assets'] is not None
        and curr['total_assets'] > 0
        and prev['total_assets'] is not None
        and prev['total_assets'] > 0
    ):
        computable += 1
        if curr['long_term_debt'] / curr['total_assets'] <= prev['long_term_debt'] / prev['total_assets']:
            passed += 1

    if (
        curr['current_assets'] is not None
        and curr['current_liabilities'] is not None
        and curr['current_liabilities'] > 0
        and prev['current_assets'] is not None
        and prev['current_liabilities'] is not None
        and prev['current_liabilities'] > 0
    ):
        computable += 1
        if curr['current_assets'] / curr['current_liabilities'] > prev['current_assets'] / prev['current_liabilities']:
            passed += 1

    if curr['shares_outstanding'] is not None and prev['shares_outstanding'] is not None:
        computable += 1
        if curr['shares_outstanding'] <= prev['shares_outstanding']:
            passed += 1

    if (
        curr['gross_profit'] is not None
        and curr['revenue'] is not None
        and curr['revenue'] > 0
        and prev['gross_profit'] is not None
        and prev['revenue'] is not None
        and prev['revenue'] > 0
    ):
        computable += 1
        if curr['gross_profit'] / curr['revenue'] > prev['gross_profit'] / prev['revenue']:
            passed += 1

    if (
        curr['revenue'] is not None
        and prev['revenue'] is not None
        and curr['total_assets'] is not None
        and curr['total_assets'] > 0
        and prev['total_assets'] is not None
        and prev['total_assets'] > 0
    ):
        computable += 1
        if curr['revenue'] / curr['total_assets'] > prev['revenue'] / prev['total_assets']:
            passed += 1

    if computable < 6:
        return {'score': None, 'passed': passed, 'computable': computable}

    normalized = passed if computable == 9 else js_round((passed / computable) * 9)
    return {'score': normalized, 'passed': passed, 'computable': computable}


def piotroski_f_score(curr: PiotroskiInput, prev: PiotroskiInput) -> Optional[int]:
    return piotroski_f_score_details(curr, prev)['score']


def linear_score(
    value: float,
    bad_value: float,
    good_value: float,
    min_score: float = 10.0,
    max_score: float = 95.0,
) -> float:
    if good_value == bad_value:
        return (min_score + max_score) / 2.0
    ratio = (value - bad_value) / (good_value - bad_value)
    return clamp(min_score + ratio * (max_score - min_score), min_score, max_score)


def effective_tax_rate(income_tax_expense: Optional[float], profit_before_tax: Optional[float]) -> float:
    if income_tax_expense is None or profit_before_tax is None or profit_before_tax <= 0:
        return 0.30
    return clamp(abs(income_tax_expense) / profit_before_tax, 0.0, 0.40)


def compute_roic(
    ebit: Optional[float],
    income_tax_expense: Optional[float],
    profit_before_tax: Optional[float],
    total_debt: Optional[float],
    total_equity: Optional[float],
    cash_at_end: Optional[float],
) -> Optional[float]:
    if ebit is None or total_equity is None:
        return None
    tax = effective_tax_rate(income_tax_expense, profit_before_tax)
    nopat = ebit * (1.0 - tax)
    invested_capital = (total_debt or 0.0) + total_equity - (cash_at_end or 0.0)
    if invested_capital <= 0:
        return None
    return nopat / invested_capital


def compute_roce(
    ebit: Optional[float],
    total_assets: Optional[float],
    current_liabilities: Optional[float],
) -> Optional[float]:
    if ebit is None or total_assets is None or current_liabilities is None:
        return None
    capital_employed = total_assets - current_liabilities
    if capital_employed <= 0:
        return None
    return ebit / capital_employed


def compute_sloan_accrual(
    net_profit: Optional[float],
    operating_cash_flow: Optional[float],
    total_assets: Optional[float],
) -> Optional[float]:
    if net_profit is None or operating_cash_flow is None or total_assets is None or total_assets <= 0:
        return None
    return (net_profit - operating_cash_flow) / total_assets


def compute_paper_profit_ratio(
    fair_value_gains: Optional[float],
    profit_before_tax: Optional[float],
) -> Optional[float]:
    if fair_value_gains is None or profit_before_tax is None or profit_before_tax <= 0:
        return None
    return fair_value_gains / profit_before_tax
