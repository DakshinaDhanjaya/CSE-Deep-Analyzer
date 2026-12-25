import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, TypedDict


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
    # Intentionally uses Decimal(value) for exact IEEE-754 parity with JS/TS Number.toFixed().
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


# ---------------------------------------------------------------------------
# Institutional Quant Primitives (Phase 2 & 3 — CSE Realism Upgrades)
# ---------------------------------------------------------------------------


def compute_cost_of_equity(
    risk_free_rate: Optional[float],
    beta_raw: Optional[float] = 1.0,
    erp: float = 0.065,
) -> Dict[str, float]:
    """CBSL T-Bill anchored Cost of Equity with Blume beta shrinkage."""
    rf_val = float(risk_free_rate) if (risk_free_rate is not None and math.isfinite(risk_free_rate)) else 0.10
    rf = clamp(rf_val, 0.06, 0.25)
    b_raw = float(beta_raw) if (beta_raw is not None and math.isfinite(beta_raw)) else 1.0
    beta_shrunk = clamp(0.67 * b_raw + 0.33 * 1.0, 0.5, 1.8)
    ke = clamp(rf + beta_shrunk * erp, 0.13, 0.30)
    return {'rf': round(rf, 4), 'beta_shrunk': round(beta_shrunk, 4), 'ke': round(ke, 4)}


def compute_bank_justified_pb(
    roe_sust: Optional[float],
    ke: float,
    payout: float = 0.35,
) -> Optional[float]:
    """Excess-return Justified P/B = clamp((ROE_sust - g) / (ke - g), 0.35, 2.50)."""
    if roe_sust is None or not math.isfinite(roe_sust) or not math.isfinite(ke):
        return None
    payout_c = clamp(float(payout), 0.0, 0.90)
    g = clamp(roe_sust * (1.0 - payout_c), 0.0, 0.06)
    denom = ke - g
    if denom <= 0.01:
        return 2.50
    return round(clamp((roe_sust - g) / denom, 0.35, 2.50), 4)


def beneish_m_score_5(curr: Dict[str, Optional[float]], prev: Dict[str, Optional[float]]) -> Dict[str, Any]:
    """5-variable Beneish M-Score core for non-financials + TATA accrual trap check."""
    def _pos(d: Dict[str, Optional[float]], k: str) -> Optional[float]:
        v = d.get(k)
        if v is None or not math.isfinite(float(v)) or float(v) <= 0:
            return None
        return float(v)

    def _num(d: Dict[str, Optional[float]], k: str) -> Optional[float]:
        v = d.get(k)
        if v is None or not math.isfinite(float(v)):
            return None
        return float(v)

    rev_c, rev_p = _pos(curr, 'revenue'), _pos(prev, 'revenue')
    rec_c, rec_p = _num(curr, 'trade_receivables'), _num(prev, 'trade_receivables')
    gp_c, gp_p = _num(curr, 'gross_profit'), _num(prev, 'gross_profit')
    ca_c, ca_p = _num(curr, 'current_assets'), _num(prev, 'current_assets')
    ppe_c, ppe_p = _num(curr, 'ppe'), _num(prev, 'ppe')
    ta_c, ta_p = _pos(curr, 'total_assets'), _pos(prev, 'total_assets')
    np_c, ocf_c = _num(curr, 'net_profit'), _num(curr, 'operating_cash_flow')

    if rev_c is None or rev_p is None or ta_c is None or ta_p is None:
        return {'m_score': None, 'tata': None, 'flag': False, 'reason': 'insufficient_data'}

    # DSRI (Days Sales in Receivables Index)
    if rec_c is not None and rec_p is not None and rec_p > 0:
        dsri = (rec_c / rev_c) / (rec_p / rev_p)
    else:
        dsri = 1.0

    # GMI (Gross Margin Index)
    if gp_c is not None and gp_p is not None and gp_c > 0 and gp_p > 0:
        gm_p = gp_p / rev_p
        gm_c = gp_c / rev_c
        gmi = gm_p / gm_c if gm_c > 0 else 1.0
    else:
        gmi = 1.0

    # AQI (Asset Quality Index)
    if ca_c is not None and ppe_c is not None and ca_p is not None and ppe_p is not None:
        aq_c = max(0.0, 1.0 - (ca_c + ppe_c) / ta_c)
        aq_p = max(0.0, 1.0 - (ca_p + ppe_p) / ta_p)
        aqi = (aq_c / aq_p) if aq_p > 0.01 else 1.0
    else:
        aqi = 1.0

    # SGI (Sales Growth Index)
    sgi = rev_c / rev_p

    # DEPI (Depreciation Index) — defaults to 1.0 when D&A/PPE breakdown missing
    dep_c, dep_p = _pos(curr, 'depreciation_amortization'), _pos(prev, 'depreciation_amortization')
    if dep_c and dep_p and ppe_c and ppe_p and (dep_c + ppe_c) > 0 and (dep_p + ppe_p) > 0:
        rate_p = dep_p / (dep_p + ppe_p)
        rate_c = dep_c / (dep_c + ppe_c)
        depi = rate_p / rate_c if rate_c > 0 else 1.0
    else:
        depi = 1.0

    # Clamp extreme component ratios to keep M-score well-behaved
    dsri = clamp(dsri, 0.2, 5.0)
    gmi = clamp(gmi, 0.2, 5.0)
    aqi = clamp(aqi, 0.2, 5.0)
    sgi = clamp(sgi, 0.2, 5.0)
    depi = clamp(depi, 0.2, 5.0)

    m5 = -6.065 + 0.823 * dsri + 0.906 * gmi + 0.593 * aqi + 0.717 * sgi + 0.107 * depi
    tata = ((np_c - ocf_c) / ta_c) if (np_c is not None and ocf_c is not None) else None
    is_beneish = bool(m5 > -1.78 and tata is not None and tata > 0.05)
    is_high_accrual = bool(not is_beneish and tata is not None and tata > 0.10)
    flagged = is_beneish or is_high_accrual
    reason = (
        'Earnings Manipulation Risk (Beneish M-Score)'
        if is_beneish
        else ('High Accrual / Negative OCF Divergence' if is_high_accrual else None)
    )
    return {
        'm_score': round(m5, 3),
        'tata': round(tata, 4) if tata is not None else None,
        'dsri': round(dsri, 3),
        'gmi': round(gmi, 3),
        'aqi': round(aqi, 3),
        'sgi': round(sgi, 3),
        'depi': round(depi, 3),
        'flag': flagged,
        'flag_type': 'beneish' if is_beneish else ('accrual' if is_high_accrual else None),
        'reason': reason,
    }


def detect_value_trap(
    *,
    mos_pct: Optional[float] = None,
    pe: Optional[float] = None,
    revenue_yoy_pct: Optional[float] = None,
    margin_or_roe_delta_bps: Optional[float] = None,
    receivables_growth_pct: Optional[float] = None,
    market_stage: Optional[str] = None,
    rs_rating: Optional[int] = None,
    is_financial: bool = False,
) -> Dict[str, Any]:
    """Detect cheap-looking businesses with >= 2 deteriorating fundamental/trend signals."""
    looks_cheap = (mos_pct is not None and mos_pct >= 15.0) or (pe is not None and 0 < pe <= 9.0)
    if not looks_cheap:
        return {'is_value_trap': False, 'triggers': []}

    triggers: List[str] = []
    if revenue_yoy_pct is not None and revenue_yoy_pct <= -10.0:
        triggers.append(f'rev_yoy={revenue_yoy_pct:.1f}%')
    if margin_or_roe_delta_bps is not None and margin_or_roe_delta_bps <= -300.0:
        triggers.append(f'margin_roe_delta={margin_or_roe_delta_bps:.0f}bps')
    if (
        not is_financial
        and receivables_growth_pct is not None
        and revenue_yoy_pct is not None
        and revenue_yoy_pct > 0
        and receivables_growth_pct > 1.5 * revenue_yoy_pct
    ):
        triggers.append('receivables_outpacing_revenue')
    if market_stage == 'Stage 4 (Downtrend)' and rs_rating is not None and rs_rating < 30:
        triggers.append(f'stage4_rs={rs_rating}')

    return {'is_value_trap': len(triggers) >= 2, 'triggers': triggers}


def compute_downside_vol_and_drawdown(closes: List[float]) -> Dict[str, Optional[float]]:
    """Annualized downside deviation (negative daily returns) and peak-to-trough max drawdown."""
    valid = [float(c) for c in closes if c is not None and math.isfinite(float(c)) and float(c) > 0]
    if len(valid) < 20:
        return {'annualized_downside_vol': None, 'max_drawdown_252d': None}
    rets = daily_returns(valid[-252:])
    neg = [r for r in rets if r < 0]
    if len(neg) >= 5:
        downside_sd = math.sqrt(sum(r * r for r in neg) / float(len(neg)))
        downside_vol = round(downside_sd * math.sqrt(252.0), 4)
    else:
        downside_vol = 0.0
    mdd = max_drawdown(valid[-252:])
    return {
        'annualized_downside_vol': downside_vol,
        'max_drawdown_252d': round(mdd * 100.0, 2) if mdd is not None else None,
    }


def compute_raw_beta(
    stock_by_date: Dict[str, float],
    aspi_by_date: Dict[str, float],
) -> Optional[float]:
    """Cov(r_stock, r_aspi) / Var(r_aspi) on aligned trading dates (min 40 overlapping sessions)."""
    common_dates = sorted(set(stock_by_date.keys()) & set(aspi_by_date.keys()))[-252:]
    if len(common_dates) < 42:
        return None
    rs: List[float] = []
    rm: List[float] = []
    for i in range(1, len(common_dates)):
        d0, d1 = common_dates[i - 1], common_dates[i]
        s0, s1 = stock_by_date[d0], stock_by_date[d1]
        m0, m1 = aspi_by_date[d0], aspi_by_date[d1]
        if s0 > 0 and s1 > 0 and m0 > 0 and m1 > 0:
            rs.append((s1 - s0) / s0)
            rm.append((m1 - m0) / m0)
    if len(rs) < 40:
        return None
    avg_m = sum(rm) / len(rm)
    avg_s = sum(rs) / len(rs)
    var_m = sum((x - avg_m) ** 2 for x in rm)
    if var_m <= 1e-12:
        return None
    cov = sum((rm[i] - avg_m) * (rs[i] - avg_s) for i in range(len(rs)))
    return round(cov / var_m, 4)


def compute_ivol_annualized(
    stock_by_date: Dict[str, float],
    aspi_by_date: Dict[str, float],
) -> Optional[float]:
    """Annualized idiosyncratic volatility of market-model residuals on aligned dates."""
    common_dates = sorted(set(stock_by_date.keys()) & set(aspi_by_date.keys()))[-252:]
    if len(common_dates) < 60:
        return None
    rs: List[float] = []
    rm: List[float] = []
    for i in range(1, len(common_dates)):
        d0, d1 = common_dates[i - 1], common_dates[i]
        s0, s1 = stock_by_date[d0], stock_by_date[d1]
        m0, m1 = aspi_by_date[d0], aspi_by_date[d1]
        if s0 > 0 and s1 > 0 and m0 > 0 and m1 > 0:
            rs.append((s1 - s0) / s0)
            rm.append((m1 - m0) / m0)
    if len(rs) < 40:
        return None
    avg_m = sum(rm) / len(rm)
    avg_s = sum(rs) / len(rs)
    var_m = sum((x - avg_m) ** 2 for x in rm)
    if var_m <= 1e-12:
        return None
    cov = sum((rm[i] - avg_m) * (rs[i] - avg_s) for i in range(len(rs)))
    beta = cov / var_m
    alpha = avg_s - beta * avg_m
    residuals = [rs[i] - (alpha + beta * rm[i]) for i in range(len(rs))]
    sd_res = stddev(residuals)
    if sd_res is None:
        return None
    return round(sd_res * math.sqrt(252.0), 4)
