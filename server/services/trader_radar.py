import math
from datetime import date as _date, timedelta as _timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
from .math_utils import (
    compute_downside_vol_and_drawdown,
    compute_ivol_annualized,
    compute_raw_beta,
    median as _median,
)

CSE_ROUND_TRIP_FEE_PCT = 2.24


def _r2(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, 2)


def _bar_val(bar: Any, key: str) -> Any:
    if isinstance(bar, dict):
        return bar.get(key)
    return getattr(bar, key, None)


def _extract_ohlcv(prices: Sequence[Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for p in prices:
        close = _bar_val(p, 'close')
        if close is None:
            continue
        try:
            c = float(close)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(c) or c <= 0:
            continue
        high_raw = _bar_val(p, 'high')
        low_raw = _bar_val(p, 'low')
        vol_raw = _bar_val(p, 'volume')
        try:
            hf = float(high_raw) if high_raw is not None else float('nan')
            h = hf if math.isfinite(hf) and hf > 0 else c
        except (TypeError, ValueError):
            h = c
        try:
            lf = float(low_raw) if low_raw is not None else float('nan')
            l = lf if math.isfinite(lf) and lf > 0 else c
        except (TypeError, ValueError):
            l = c
        if h < c:
            h = c
        if l > c:
            l = c
        try:
            vf = float(vol_raw) if vol_raw is not None else 0.0
            v = vf if math.isfinite(vf) and vf > 0 else 0.0
        except (TypeError, ValueError):
            v = 0.0
        rows.append(
            {
                'date': str(_bar_val(p, 'date') or ''),
                'close': c,
                'high': h,
                'low': l,
                'volume': v,
            }
        )
    rows.sort(key=lambda r: r['date'])
    return rows


def _sma(values: Sequence[float], window: int) -> Optional[float]:
    if len(values) < window or window <= 0:
        return None
    return sum(values[-window:]) / float(window)


def _compute_tr_series(bars: Sequence[Dict[str, Any]]) -> List[float]:
    trs: List[float] = []
    for i, bar in enumerate(bars):
        h = bar['high']
        l = bar['low']
        if i == 0:
            trs.append(max(0.0, h - l))
        else:
            prev_c = bars[i - 1]['close']
            trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    return trs


def _lookup_aspi_on_or_before(
    aspi_by_date: Dict[str, float],
    target_date: str,
    max_days_back: int = 5,
) -> Optional[float]:
    """Return ASPI close on ``target_date``, or nearest prior trading date within ``max_days_back`` days."""
    if not target_date:
        return None
    exact = aspi_by_date.get(target_date)
    if exact is not None:
        return exact
    try:
        dt = _date.fromisoformat(str(target_date)[:10])
    except ValueError:
        return None
    for delta in range(1, max_days_back + 1):
        cand = (dt - _timedelta(days=delta)).isoformat()
        val = aspi_by_date.get(cand)
        if val is not None:
            return val
    return None


def _compute_window_return(
    stock_bars: Sequence[Dict[str, Any]],
    aspi_by_date: Dict[str, float],
    aspi_bars: Sequence[Dict[str, Any]],
    lookback: int,
) -> Optional[float]:
    if len(stock_bars) <= lookback:
        return None
    end_bar = stock_bars[-1]
    start_bar = stock_bars[-(lookback + 1)]
    if start_bar['close'] <= 0:
        return None
    stock_ret = ((end_bar['close'] - start_bar['close']) / start_bar['close']) * 100.0
    aspi_end = _lookup_aspi_on_or_before(aspi_by_date, end_bar['date'])
    aspi_start = _lookup_aspi_on_or_before(aspi_by_date, start_bar['date'])
    if aspi_end is not None and aspi_start is not None and aspi_start > 0:
        aspi_ret = ((aspi_end - aspi_start) / aspi_start) * 100.0
        return stock_ret - aspi_ret
    return None


def _compute_shifted_window_return(
    stock_bars: Sequence[Dict[str, Any]],
    aspi_by_date: Dict[str, float],
    lookback: int,
    skip_recent: int = 0,
) -> Optional[float]:
    end_idx = len(stock_bars) - 1 - skip_recent
    start_idx = end_idx - lookback
    if end_idx <= 0 or start_idx < 0:
        return None
    end_bar = stock_bars[end_idx]
    start_bar = stock_bars[start_idx]
    if start_bar['close'] <= 0:
        return None
    aspi_end = _lookup_aspi_on_or_before(aspi_by_date, end_bar['date'])
    aspi_start = _lookup_aspi_on_or_before(aspi_by_date, start_bar['date'])
    if aspi_end is None or aspi_start is None or aspi_start <= 0:
        return None
    stock_ret = ((end_bar['close'] - start_bar['close']) / start_bar['close']) * 100.0
    aspi_ret = ((aspi_end - aspi_start) / aspi_start) * 100.0
    return stock_ret - aspi_ret


def _compute_clv_cmf_10d(bars: Sequence[Dict[str, Any]], avg_vol_20: float) -> Tuple[Optional[float], int]:
    """Winsorized Chaikin Money Flow (CLV-weighted) over trailing 10 active sessions + up_days_10d."""
    active: List[Tuple[Dict[str, Any], float]] = []
    for i in range(1, len(bars)):
        if bars[i]['volume'] > 0:
            active.append((bars[i], bars[i - 1]['close']))
    last_10 = active[-10:]
    if not last_10:
        return None, 0
    cap = (2.5 * avg_vol_20) if avg_vol_20 > 0 else float('inf')
    num = 0.0
    den = 0.0
    up_days = 0
    for b, prev_c in last_10:
        c, h, l = b['close'], b['high'], b['low']
        v_cap = min(b['volume'], cap)
        if c >= prev_c:
            up_days += 1
        if h > l:
            clv = ((c - l) - (h - c)) / (h - l)
        else:
            clv = 1.0 if c > prev_c else (-1.0 if c < prev_c else 0.0)
        num += clv * v_cap
        den += v_cap
    cmf = (num / den) if den > 0 else None
    return (round(cmf, 4) if cmf is not None else None), up_days


def _compute_liquidity_60d(
    bars: Sequence[Dict[str, Any]],
    aspi_bars: Sequence[Dict[str, Any]] = (),
    valid_market_dates: Optional[set] = None,
) -> Dict[str, Any]:
    """CSE 60-day thin-trading (calendar-based vs ASPI trading dates) & robust median Amihud illiquidity."""
    tail = bars[-60:]
    if not tail:
        return {'zero_vol_ratio_60d': None, 'amihud_illiq_60d': None, 'median_turnover_60d': None, 'thin_trading_flag': False}
    if len(aspi_bars) >= 20:
        if valid_market_dates:
            aspi_dates = [b['date'] for b in aspi_bars if b['date'] in valid_market_dates][-60:]
        else:
            aspi_dates = [b['date'] for b in aspi_bars][-60:]
        if not aspi_dates:
            aspi_dates = [b['date'] for b in aspi_bars][-60:]
        vol_by_date = {b['date']: b['volume'] for b in bars}
        active_on_aspi = sum(1 for d in aspi_dates if vol_by_date.get(d, 0.0) > 0.0)
        z_60 = 1.0 - (active_on_aspi / float(len(aspi_dates)))
    else:
        zero_cnt = sum(1 for b in tail if b['volume'] <= 0)
        z_60 = zero_cnt / float(len(tail))
    turnovers = [b['volume'] * b['close'] for b in tail if b['volume'] > 0]
    med_tov = _median(turnovers) if turnovers else 0.0
    amihud_vals: List[float] = []
    for i in range(1, len(tail)):
        v = tail[i]['volume']
        c0 = tail[i - 1]['close']
        c1 = tail[i]['close']
        tov = v * c1
        if v > 0 and c0 > 0 and tov > 0:
            amihud_vals.append(abs((c1 - c0) / c0) / (tov / 1_000_000.0))
    amihud_med = _median(amihud_vals) if amihud_vals else None
    thin_flag = bool(z_60 > 0.35 or (med_tov is not None and med_tov < 250_000.0))
    return {
        'zero_vol_ratio_60d': round(z_60, 4),
        'amihud_illiq_60d': round(amihud_med, 4) if amihud_med is not None else None,
        'median_turnover_60d': round(med_tov, 0) if med_tov is not None else None,
        'thin_trading_flag': thin_flag,
    }


def _fallback_rs_rating(weighted_rs: Optional[float]) -> Optional[int]:
    if weighted_rs is None:
        return None
    scaled = int(round(50.0 + weighted_rs * 1.5))
    return max(1, min(99, scaled))


def classify_action_and_playbooks(
    radar: Dict[str, Any],
    *,
    rating: str,
    safety_tier: Optional[str],
    data_source: str,
    mos_pct: Optional[float],
    quality: Optional[float],
    valuation: Optional[float],
    growth: Optional[float],
    momentum: Optional[float],
    liquidity: Optional[float],
    roe: Optional[float],
    roic: Optional[float],
    pe: Optional[float],
    div_yield_pct: Optional[float],
    peg_ratio: Optional[float],
    tech_signal: Optional[str],
    illiquid: bool,
    red_flags: Sequence[str],
    rating_note: Optional[str] = None,
    has_cross_check_warning: bool = False,
    quarterly_deterioration_flag: bool = False,
    dividend_aristocrat: bool = False,
    dividend_years_paid_count: Optional[int] = None,
    annual_years_count: int = 0,
    beneish_flag: bool = False,
    value_trap_flag: bool = False,
) -> Dict[str, Any]:
    market_stage = radar.get('market_stage')
    smart_money = radar.get('smart_money_signal') or 'Neutral'
    rs_rating = radar.get('rs_rating')
    pct_from_52w = radar.get('pct_from_52w_high')
    vcp_tightness = radar.get('vcp_tightness')
    net_rr = radar.get('net_rr_ratio')

    mom_val = float(momentum) if momentum is not None else 0.0
    mos_val = float(mos_pct) if mos_pct is not None else None
    rr_val = float(net_rr) if net_rr is not None else 0.0
    rs_val = int(rs_rating) if rs_rating is not None else 0
    tech_bullish = tech_signal in ('Bullish', 'Strong Bullish')
    tech_neutral_or_bear = not tech_bullish and market_stage != 'Stage 2 (Uptrend)'
    strong_fund = rating in ('Strong Buy', 'Buy') and safety_tier in ('Safe', 'Moderate')

    # Fix #2: Reserve AVOID / EXIT for Sell / High Risk / Value Trap / weak-fundamental Stage 4
    if (
        rating in ('Sell', 'Strong Sell')
        or safety_tier == 'High Risk'
        or 'Value Trap Risk' in red_flags
        or (market_stage == 'Stage 4 (Downtrend)' and smart_money == 'Distribution' and not strong_fund)
    ):
        action_status = 'AVOID / EXIT'
        if rating in ('Sell', 'Strong Sell'):
            action_reason = f'Rating is {rating}; capital preservation takes priority.'
        elif safety_tier == 'High Risk':
            action_reason = 'High Risk financial safety profile with active red flags.'
        elif 'Value Trap Risk' in red_flags:
            action_reason = 'Value Trap Risk: cheap multiples masked by deteriorating fundamentals/trend.'
        else:
            action_reason = 'Stage 4 downtrend paired with institutional distribution.'
    # Fix #2: Strong fundamental Buy/Strong Buy in Stage 4 -> WAIT FOR BREAKOUT (timing-only)
    elif strong_fund and market_stage == 'Stage 4 (Downtrend)':
        action_status = 'WAIT FOR BREAKOUT'
        action_reason = 'Strong fundamentals, but in Stage 4 downtrend — wait for base/reclaim.'
    # Fix #3: Block BUY NOW if Flow is Distribution or cross_check_warning is active; require Stage 2 or (Stage 1 + Bullish + RS>=60)
    elif (
        rating in ('Strong Buy', 'Buy')
        and not illiquid
        and not has_cross_check_warning
        and not quarterly_deterioration_flag
        and smart_money != 'Distribution'
        and rs_rating is not None
        and rs_val >= 50
        and (
            market_stage == 'Stage 2 (Uptrend)'
            or (market_stage == 'Stage 1 (Basing)' and tech_bullish and rs_val >= 60)
        )
        and rr_val >= 1.8
    ):
        action_status = 'BUY NOW (Aligned)'
        action_reason = f'{rating} fundamentals aligned with {market_stage or "bullish"} timing (RS {rs_val}) and {rr_val:.2f}:1 net R:R.'
    elif (
        rating in ('Strong Buy', 'Buy')
        and mos_val is not None
        and mos_val >= 20.0
        and safety_tier == 'Safe'
        and smart_money != 'Distribution'
        and tech_neutral_or_bear
    ):
        action_status = 'ACCUMULATE (Value Dip)'
        action_reason = f'Safe {rating} with {mos_val:.1f}% MOS trading in a {market_stage or "basing"} dip.'
    elif rating in ('Strong Buy', 'Buy') or (
        rating == 'Hold'
        and rating_note is not None
        and 'momentum' in rating_note.lower()
    ):
        action_status = 'WAIT FOR BREAKOUT'
        if quarterly_deterioration_flag:
            action_reason = 'Quarterly earnings deteriorating (YoY <= -30%); wait for earnings stabilization.'
        elif has_cross_check_warning:
            action_reason = 'Active DB vs TV cross-check warning; verify valuation before buying.'
        elif smart_money == 'Distribution':
            action_reason = 'Strong fundamentals, but 10D smart-money flow shows Distribution; wait for stabilization.'
        elif illiquid:
            action_reason = 'Strong fundamentals but illiquid order book requires patience.'
        elif rr_val < 1.8:
            action_reason = f'Net R:R ({rr_val:.2f}:1) is below 1.80:1 threshold; wait for tighter pullback.'
        else:
            action_reason = f'Fundamentals qualify, but {market_stage or "chart"} is not yet in Stage 2 alignment.'
    elif (
        rating == 'Hold'
        and safety_tier in ('Safe', 'Moderate')
        and not illiquid
        and market_stage == 'Stage 2 (Uptrend)'
        and rs_val >= 75
        and smart_money == 'Accumulation'
    ):
        action_status = 'TRADER MOMENTUM'
        action_reason = f'Stage 2 leader (RS {rs_val}) with 10D accumulation; valuation caps fundamental rating at Hold.'
    else:
        action_status = 'WATCHLIST'
        action_reason = 'Neutral fundamental and technical setup; monitor for catalyst or deeper discount.'

    playbooks: List[str] = []
    if (
        data_source == 'db'
        and safety_tier == 'Safe'
        and rating in ('Strong Buy', 'Buy')
        and mos_val is not None
        and mos_val >= 20.0
        and (quality or 0.0) >= 70.0
        and ((roe or 0.0) >= 14.0 or (roic or 0.0) >= 12.0)
        and len(red_flags) == 0
    ):
        playbooks.append('Buffett Moat')

    if (
        not illiquid
        and (liquidity is None or liquidity >= 55.0)
        and safety_tier in ('Safe', 'Moderate')
        and market_stage == 'Stage 2 (Uptrend)'
        and rs_val >= 75
        and pct_from_52w is not None
        and pct_from_52w >= -18.0
        and (smart_money == 'Accumulation' or (vcp_tightness is not None and vcp_tightness <= 0.80))
        and (growth or 0.0) >= 50.0
        and rr_val >= 1.5
    ):
        playbooks.append('Minervini Leader')

    if (
        safety_tier in ('Safe', 'Moderate')
        and rating in ('Strong Buy', 'Buy')
        and (growth or 0.0) >= 58.0
        and (valuation or 0.0) >= 60.0
        and mos_val is not None
        and mos_val >= 10.0
        and pe is not None
        and 2.5 <= pe <= 15.0
        and (peg_ratio is None or peg_ratio <= 1.15)
    ):
        playbooks.append('Lynch GARP')

    solvency_or_profit_reds = {
        'Negative Profitability',
        'Low Solvency',
        'Negative Equity',
        'Going Concern / Audit Flag',
        'Interest Coverage < 1.0x',
        'Altman Distress Zone',
    }
    div_history_ok = (
        dividend_aristocrat
        or annual_years_count < 5
        or (dividend_years_paid_count is not None and dividend_years_paid_count >= 3)
    )
    if (
        safety_tier in ('Safe', 'Moderate')
        and rating in ('Strong Buy', 'Buy', 'Hold')
        and (div_yield_pct or 0.0) >= 5.5
        and (div_yield_pct or 0.0) <= 18.0
        and div_history_ok
        and (mos_val is None or mos_val >= 0.0)
        and not any(rf in solvency_or_profit_reds for rf in red_flags)
    ):
        playbooks.append('Dividend Fortress')

    out = dict(radar)
    out['action_status'] = action_status
    out['action_reason'] = action_reason
    out['playbooks'] = playbooks
    is_stage4 = isinstance(market_stage, str) and market_stage.startswith('Stage 4')
    if action_status == 'AVOID / EXIT' or rating in ('Sell', 'Strong Sell') or safety_tier == 'High Risk':
        out['target_price'] = None
        out['net_rr_ratio'] = None
        out['net_upside_pct'] = None
        if rating in ('Sell', 'Strong Sell'):
            out['rr_invalid_reason'] = 'Sell'
        elif safety_tier == 'High Risk':
            out['rr_invalid_reason'] = 'High Risk'
        elif 'Value Trap Risk' in red_flags:
            out['rr_invalid_reason'] = 'Value Trap'
        else:
            out['rr_invalid_reason'] = 'High Risk'
    elif is_stage4:
        out['target_price'] = None
        out['net_rr_ratio'] = None
        out['net_upside_pct'] = None
        out['rr_invalid_reason'] = 'Stage 4'
    return out


def compute_cse_trader_radar(
    *,
    prices: Sequence[Any],
    aspi_prices: Sequence[Any],
    rating: str = 'Hold',
    safety_tier: Optional[str] = None,
    data_source: str = 'db',
    fair_value: Optional[float] = None,
    mos_pct: Optional[float] = None,
    quality: Optional[float] = None,
    valuation: Optional[float] = None,
    growth: Optional[float] = None,
    momentum: Optional[float] = None,
    liquidity: Optional[float] = None,
    roe: Optional[float] = None,
    roic: Optional[float] = None,
    pe: Optional[float] = None,
    div_yield_pct: Optional[float] = None,
    peg_ratio: Optional[float] = None,
    tech_signal: Optional[str] = None,
    illiquid: bool = False,
    red_flags: Sequence[str] = (),
    rating_note: Optional[str] = None,
    rs_rating_override: Optional[int] = None,
    has_cross_check_warning: bool = False,
    valid_market_dates: Optional[set] = None,
    quarterly_deterioration_flag: bool = False,
    dividend_aristocrat: bool = False,
    dividend_years_paid_count: Optional[int] = None,
    annual_years_count: int = 0,
    beneish_flag: bool = False,
    value_trap_flag: bool = False,
) -> Dict[str, Any]:
    bars = _extract_ohlcv(prices)
    aspi_bars = _extract_ohlcv(aspi_prices)
    aspi_by_date = {b['date']: b['close'] for b in aspi_bars}

    if len(bars) < 2:
        base = {
            'rs_rating': rs_rating_override,
            'rs_vs_aspi_63d_pct': None,
            '_raw_rs_composite': None,
            'rvol_20d': None,
            'accum_ratio_10d': None,
            'smart_money_signal': 'Neutral',
            'market_stage': None,
            'pct_from_52w_high': None,
            'vcp_tightness': None,
            'entry_zone_low': None,
            'entry_zone_high': None,
            'stop_loss': None,
            'target_price': None,
            'net_upside_pct': None,
            'net_risk_pct': None,
            'net_rr_ratio': None,
        }
        return classify_action_and_playbooks(
            base,
            rating=rating,
            safety_tier=safety_tier,
            data_source=data_source,
            mos_pct=mos_pct,
            quality=quality,
            valuation=valuation,
            growth=growth,
            momentum=momentum,
            liquidity=liquidity,
            roe=roe,
            roic=roic,
            pe=pe,
            div_yield_pct=div_yield_pct,
            peg_ratio=peg_ratio,
            tech_signal=tech_signal,
            illiquid=illiquid,
            red_flags=red_flags,
            rating_note=rating_note,
            has_cross_check_warning=has_cross_check_warning,
            quarterly_deterioration_flag=quarterly_deterioration_flag,
            dividend_aristocrat=dividend_aristocrat,
            dividend_years_paid_count=dividend_years_paid_count,
            annual_years_count=annual_years_count,
            beneish_flag=beneish_flag,
            value_trap_flag=value_trap_flag,
        )

    closes = [b['close'] for b in bars]
    price = closes[-1]

    # Multi-horizon CSE Momentum (Pathirawasam 2015: 6-12m ex-1m reversal noise)
    rs_252_ex21 = _compute_shifted_window_return(bars, aspi_by_date, lookback=252, skip_recent=21)
    rs_126d = _compute_shifted_window_return(bars, aspi_by_date, lookback=126, skip_recent=0)
    rs_63d = _compute_window_return(bars, aspi_by_date, aspi_bars, 63)

    rs_parts: List[Tuple[float, float]] = []
    if rs_252_ex21 is not None:
        rs_parts.append((0.40, rs_252_ex21))
    if rs_126d is not None:
        rs_parts.append((0.35, rs_126d))
    if rs_63d is not None:
        rs_parts.append((0.25, rs_63d))
    if rs_parts:
        w_sum = sum(w for w, _ in rs_parts)
        raw_rs: Optional[float] = sum(w * v for w, v in rs_parts) / w_sum
    else:
        raw_rs = None

    # Downside risk & Idiosyncratic Volatility
    risk_stats = compute_downside_vol_and_drawdown(closes)
    downside_vol = risk_stats['annualized_downside_vol']
    max_dd_252d = risk_stats['max_drawdown_252d']
    stock_by_date = {b['date']: b['close'] for b in bars}
    raw_beta = compute_raw_beta(stock_by_date, aspi_by_date)
    ivol_ann = compute_ivol_annualized(stock_by_date, aspi_by_date)
    risk_adj_rs: Optional[float] = None
    if raw_rs is not None:
        denom = max(0.15, downside_vol if downside_vol is not None else 0.25)
        risk_adj_rs = round(raw_rs / denom, 2)

    rs_rating = rs_rating_override if rs_rating_override is not None else _fallback_rs_rating(raw_rs)

    # Trailing 60D CSE Liquidity (calendar-based vs ASPI trading dates + median Amihud + median turnover)
    liq_60 = _compute_liquidity_60d(bars, aspi_bars, valid_market_dates=valid_market_dates)
    eff_illiquid = bool(illiquid or liq_60['thin_trading_flag'])

    active_vols_all = [b['volume'] for b in bars if b['volume'] > 0]
    active_vols = [b['volume'] for b in bars[:-1] if b['volume'] > 0][-20:]
    latest_vol = bars[-1]['volume']
    avg_vol_20 = (sum(active_vols) / float(len(active_vols))) if active_vols else 0.0
    if latest_vol > 0 and avg_vol_20 > 0:
        rvol_20d = _r2(latest_vol / avg_vol_20)
    else:
        rvol_20d = None

    vols_20_inc = active_vols_all[-20:]
    vols_60_inc = active_vols_all[-60:]
    avg_20_inc = (sum(vols_20_inc) / float(len(vols_20_inc))) if vols_20_inc else 0.0
    avg_60_inc = (sum(vols_60_inc) / float(len(vols_60_inc))) if vols_60_inc else 0.0
    vol_20d_60d = (avg_20_inc / avg_60_inc) if (avg_20_inc > 0 and avg_60_inc > 0) else 1.0

    # Winsorized CLV / CMF-10D Smart Money Confirmation (blocks single-day crossing pumps)
    cmf_10d, up_days_10d = _compute_clv_cmf_10d(bars, avg_vol_20)

    active_sessions: List[Tuple[float, float, float]] = []
    for i in range(1, len(bars)):
        if bars[i]['volume'] > 0:
            active_sessions.append((bars[i]['close'], bars[i - 1]['close'], bars[i]['volume']))
    last_10 = active_sessions[-10:]
    up_vol = 0.0
    avg_turnover_10d = 0.0
    raw_accum_10d: Optional[float] = None
    if last_10:
        vol_cap = (2.5 * avg_vol_20) if avg_vol_20 > 0 else float('inf')
        up_vol = sum(min(v, vol_cap) for c, pc, v in last_10 if c >= pc)
        down_vol = sum(min(v, vol_cap) for c, pc, v in last_10 if c < pc)
        avg_vol_10d = sum(v for _, _, v in last_10) / float(len(last_10))
        avg_turnover_10d = avg_vol_10d * price
        if avg_vol_20 <= 0.0:
            raw_accum_10d = 1.0
            accum_ratio_10d = 1.0
        else:
            effective_down_vol = max(down_vol, 0.25 * avg_vol_20)
            raw_accum = up_vol / effective_down_vol
            raw_accum_10d = _r2(min(10.0, raw_accum))
            eff_rvol = rvol_20d if rvol_20d is not None else 1.0
            vol_activity_scale = min(1.0, eff_rvol, vol_20d_60d / 0.85)
            if eff_rvol < 1.0 or vol_20d_60d < 0.85:
                accum_ratio_10d = _r2(min(2.50, raw_accum * max(0.0, vol_activity_scale)))
            else:
                accum_ratio_10d = _r2(min(10.0, raw_accum))
    else:
        accum_ratio_10d = None

    latest_change_up = bars[-1]['close'] >= bars[-2]['close']
    speculative_flow_flag = False
    # Fix #1: Stop RVOL-shrinking quiet drift into fake Distribution; require real selling pressure
    if (
        not eff_illiquid
        and len(last_10) >= 5
        and up_vol > 0.0
        and up_days_10d >= 4
        and (cmf_10d is None or cmf_10d >= 0.0)
        and accum_ratio_10d is not None
        and accum_ratio_10d >= 1.50
        and rvol_20d is not None
        and rvol_20d >= 1.10
        and vol_20d_60d >= 0.90
        and avg_turnover_10d >= 500_000.0
    ):
        smart_money_signal = 'Accumulation'
        if safety_tier == 'High Risk' or rating in ('Sell', 'Strong Sell'):
            speculative_flow_flag = True
    elif (
        (
            raw_accum_10d is not None
            and raw_accum_10d <= 0.65
            and cmf_10d is not None
            and cmf_10d <= -0.08
            and rvol_20d is not None
            and rvol_20d >= 0.70
        )
        or (
            rvol_20d is not None
            and rvol_20d >= 1.40
            and not latest_change_up
            and cmf_10d is not None
            and cmf_10d < 0.0
        )
    ):
        smart_money_signal = 'Distribution'
    else:
        smart_money_signal = 'Neutral'

    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    sma50_prev10 = _sma(closes[:-10], 50) if len(closes) >= 60 else None
    sma50_slope_10d = (
        (sma50 - sma50_prev10) / sma50_prev10
        if (sma50 is not None and sma50_prev10 is not None and sma50_prev10 > 0)
        else 0.0
    )
    sma200 = _sma(closes, 200)

    bars_52w = bars[-252:]
    high_52w = max(b['high'] for b in bars_52w)
    pct_from_52w_high = _r2(((price - high_52w) / high_52w) * 100.0) if high_52w > 0 else None

    trs = _compute_tr_series(bars)
    atr14 = _sma(trs, 14) or (sum(trs[-min(len(trs), 14):]) / float(min(len(trs), 14)))
    atr50 = _sma(trs, 50)
    vcp_tightness = _r2(atr14 / atr50) if atr50 is not None and atr50 > 0 else None

    # Fixed Weinstein Stage ordering (Phase 1.1): Stage 4 evaluated BEFORE Stage 3 with 1.5% anti-whipsaw band
    if sma50 is None:
        market_stage = 'Stage 1 (Basing)'
    else:
        stage2_trend = (sma50 >= sma200) if sma200 is not None else ((sma20 or sma50) > sma50)
        is_stage4 = (
            price < 0.985 * sma50
            and (
                (sma200 is not None and sma50 < sma200)
                or (sma200 is not None and price < sma200 and sma50_slope_10d < 0.0)
                or (sma200 is None and sma50_slope_10d < -0.01)
            )
        )
        if is_stage4:
            market_stage = 'Stage 4 (Downtrend)'
        elif (
            price > 1.015 * sma50
            and stage2_trend
            and sma50_slope_10d >= -0.005
            and (pct_from_52w_high is None or pct_from_52w_high >= -22.0)
        ):
            market_stage = 'Stage 2 (Uptrend)'
        elif (
            price < sma50
            and (
                (sma200 is not None and price >= sma200)
                or (sma200 is not None and sma50 >= sma200 and accum_ratio_10d is not None and accum_ratio_10d < 0.80)
            )
        ):
            market_stage = 'Stage 3 (Topping)'
        else:
            market_stage = 'Stage 1 (Basing)'

    if sma20 is not None and price > sma20 * 1.08:
        entry_zone_low = _r2(max(sma20, price * 0.96))
        entry_zone_high = _r2(price * 1.005)
    else:
        entry_zone_low = _r2(price * 0.985)
        entry_zone_high = _r2(price * 1.015)

    swing_low_20d = min(b['low'] for b in bars[-20:]) * 0.985
    atr_stop = price - 2.0 * atr14
    raw_stop = min(swing_low_20d, atr_stop)
    stop_loss = _r2(max(price * 0.85, min(price * 0.94, raw_stop)))
    stop_clamped_flag = raw_stop < price * 0.85

    # Restore valid Net R:R for stocks with positive fee-adjusted upside (FV > 1.023 * price)
    # Block strictly unsafe/invalid setups (Sell/Strong Sell/High Risk/Insufficient/FV<=Px)
    target_price: Optional[float] = None
    rr_invalid_reason: Optional[str] = None
    is_blocked_risk = rating in ('Sell', 'Strong Sell') or safety_tier == 'High Risk'
    if rating == 'Insufficient data':
        target_price = None
        rr_invalid_reason = 'No Data'
    elif is_blocked_risk:
        target_price = None
        rr_invalid_reason = 'Sell' if rating in ('Sell', 'Strong Sell') else 'High Risk'
    elif fair_value is not None and fair_value <= price * 1.023:
        target_price = None
        rr_invalid_reason = 'FV < Px'
    elif fair_value is not None and fair_value > price * 1.023:
        target_price = _r2(min(float(fair_value), price * 2.0))
    elif market_stage == 'Stage 2 (Uptrend)':
        tech_cap = min(high_52w, price + 2.5 * atr14) if high_52w > price else (price + 2.5 * atr14)
        target_price = _r2(max(price * 1.03, tech_cap))
    else:
        target_price = None
        rr_invalid_reason = 'No Stop/Target'

    net_upside_pct: Optional[float] = None
    net_risk_pct: Optional[float] = None
    net_rr_ratio: Optional[float] = None
    if target_price is not None and stop_loss is not None and price > 0:
        net_upside_pct = _r2(((target_price - price) / price) * 100.0 - CSE_ROUND_TRIP_FEE_PCT)
        net_risk_pct = _r2(((price - stop_loss) / price) * 100.0 + CSE_ROUND_TRIP_FEE_PCT)
        if net_risk_pct is not None and net_risk_pct > 0 and net_upside_pct is not None and net_upside_pct > 0:
            net_rr_ratio = _r2(min(15.0, net_upside_pct / net_risk_pct))
        else:
            net_rr_ratio = 0.0

    radar = {
        'rs_rating': rs_rating,
        'rs_vs_aspi_63d_pct': _r2(rs_63d),
        '_raw_rs_composite': raw_rs,
        'rvol_20d': rvol_20d,
        'accum_ratio_10d': accum_ratio_10d,
        'smart_money_signal': smart_money_signal,
        'market_stage': market_stage,
        'pct_from_52w_high': pct_from_52w_high,
        'vcp_tightness': vcp_tightness,
        'entry_zone_low': entry_zone_low,
        'entry_zone_high': entry_zone_high,
        'stop_loss': stop_loss,
        'target_price': target_price,
        'net_upside_pct': net_upside_pct,
        'net_risk_pct': net_risk_pct,
        'net_rr_ratio': net_rr_ratio,
        # Additive institutional diagnostics (backward-compatible)
        'cmf_10d': cmf_10d,
        'up_days_10d': up_days_10d,
        'sma50_slope_10d': round(sma50_slope_10d, 4),
        'annualized_downside_vol': downside_vol,
        'max_drawdown_252d': max_dd_252d,
        'ivol_annualized': ivol_ann,
        'risk_adjusted_rs': risk_adj_rs,
        'zero_vol_ratio_60d': liq_60['zero_vol_ratio_60d'],
        'amihud_illiq_60d': liq_60['amihud_illiq_60d'],
        'median_turnover_60d': liq_60['median_turnover_60d'],
        'raw_beta': raw_beta,
        'stop_clamped_flag': stop_clamped_flag,
        'speculative_flow_flag': speculative_flow_flag,
        'rr_invalid_reason': rr_invalid_reason,
    }
    return classify_action_and_playbooks(
        radar,
        rating=rating,
        safety_tier=safety_tier,
        data_source=data_source,
        mos_pct=mos_pct,
        quality=quality,
        valuation=valuation,
        growth=growth,
        momentum=momentum,
        liquidity=liquidity,
        roe=roe,
        roic=roic,
        pe=pe,
        div_yield_pct=div_yield_pct,
        peg_ratio=peg_ratio,
        tech_signal=tech_signal,
        illiquid=illiquid,
        red_flags=red_flags,
        rating_note=rating_note,
        has_cross_check_warning=has_cross_check_warning,
        quarterly_deterioration_flag=quarterly_deterioration_flag,
        dividend_aristocrat=dividend_aristocrat,
        dividend_years_paid_count=dividend_years_paid_count,
        annual_years_count=annual_years_count,
        beneish_flag=beneish_flag,
        value_trap_flag=value_trap_flag,
    )


def assign_cse_rs_ratings(raw_scores: Dict[str, Optional[float]]) -> Dict[str, Optional[int]]:
    valid = sorted(
        ((sym, val) for sym, val in raw_scores.items() if val is not None),
        key=lambda item: item[1],
    )
    ratings: Dict[str, Optional[int]] = {sym: None for sym in raw_scores}
    n = len(valid)
    if n == 0:
        return ratings
    if n == 1:
        ratings[valid[0][0]] = 50
        return ratings
    for idx, (sym, _) in enumerate(valid):
        pct = int(round(1.0 + (idx / float(n - 1)) * 98.0))
        ratings[sym] = max(1, min(99, pct))
    return ratings


def compute_net_rr_block_reason(score: Any, latest_price: Optional[float] = None) -> Optional[str]:
    """Return a concise UI block reason when net_rr_ratio is None, or None if valid."""
    if score is None:
        return 'No Data'
    rr = getattr(score, 'net_rr_ratio', None) if not isinstance(score, dict) else score.get('net_rr_ratio')
    if rr is not None and float(rr) > 0:
        return None
    rating = str(getattr(score, 'rating', '') if not isinstance(score, dict) else (score.get('rating') or ''))
    safety = str(getattr(score, 'safety_tier', '') if not isinstance(score, dict) else (score.get('safety_tier') or ''))
    flags = list(getattr(score, 'flags', None) or []) if not isinstance(score, dict) else list(score.get('flags') or [])
    stage = str(getattr(score, 'market_stage', '') if not isinstance(score, dict) else (score.get('market_stage') or ''))
    action = str(getattr(score, 'action_status', '') if not isinstance(score, dict) else (score.get('action_status') or ''))
    drv = getattr(score, 'drivers', None) if not isinstance(score, dict) else (score.get('drivers') or {})
    red_flags = list(getattr(drv, 'red_flags', None) or []) if not isinstance(drv, dict) else list(drv.get('red_flags') or [])
    beneish = bool(getattr(drv, 'beneish_flag', False)) if not isinstance(drv, dict) else bool(drv.get('beneish_flag'))
    vt = bool(getattr(drv, 'value_trap_flag', False)) if not isinstance(drv, dict) else bool(drv.get('value_trap_flag'))
    mdd = getattr(drv, 'max_drawdown_252d', None) if not isinstance(drv, dict) else drv.get('max_drawdown_252d')
    fv = getattr(score, 'fair_value', None) if not isinstance(score, dict) else score.get('fair_value')
    if rating == 'Insufficient data':
        return 'No Data'
    if rating in ('Sell', 'Strong Sell'):
        return 'Sell'
    if safety == 'High Risk':
        return 'High Risk'
    if 'Severely stale filing (>18m)' in flags:
        return 'Stale >18m'
    if vt or 'Value Trap Risk' in red_flags:
        return 'Value Trap'
    if stage.startswith('Stage 4'):
        return 'Stage 4'
    if fv is not None and latest_price is not None and float(latest_price) > 0 and float(fv) <= float(latest_price) * 1.023:
        return 'FV < Px'
    if rr is not None and float(rr) == 0.0:
        return 'FV < Px'
    if fv is None and not stage.startswith('Stage 2'):
        return 'No FV'
    return 'No Stop/Target'


def compute_reference_trade_levels(score: Any, latest_price: Optional[float] = None) -> Dict[str, Any]:
    """Compute strictly additive read-only reference SL / Target / Net R:R without altering action gates.

    Preserves existing Stage 4 / Sell / High Risk suppression on ``target_price`` and
    ``net_rr_ratio`` while exposing the formula-derived reference numbers for transparency.
    """
    if score is None:
        return {
            'ref_stop_loss': None,
            'ref_target_price': None,
            'ref_net_rr_ratio': None,
            'is_actionable_setup': False,
            'setup_gate_reason': 'No Data',
        }
    sl = getattr(score, 'stop_loss', None) if not isinstance(score, dict) else score.get('stop_loss')
    tgt = getattr(score, 'target_price', None) if not isinstance(score, dict) else score.get('target_price')
    rr = getattr(score, 'net_rr_ratio', None) if not isinstance(score, dict) else score.get('net_rr_ratio')
    fv = getattr(score, 'fair_value', None) if not isinstance(score, dict) else score.get('fair_value')
    price = float(latest_price) if (latest_price is not None and float(latest_price) > 0) else None

    is_actionable = rr is not None and float(rr) > 0
    gate_reason = None if is_actionable else compute_net_rr_block_reason(score, latest_price)

    ref_sl = _r2(float(sl)) if sl is not None else None
    ref_tgt = _r2(float(tgt)) if tgt is not None else None
    if ref_tgt is None and fv is not None and price is not None and float(fv) > price * 1.023:
        ref_tgt = _r2(min(float(fv), price * 2.0))

    ref_rr: Optional[float] = _r2(float(rr)) if (rr is not None and float(rr) > 0) else None
    if ref_rr is None and ref_sl is not None and ref_tgt is not None and price is not None and ref_sl < price:
        net_up = ((ref_tgt - price) / price) * 100.0 - CSE_ROUND_TRIP_FEE_PCT
        net_rk = ((price - ref_sl) / price) * 100.0 + CSE_ROUND_TRIP_FEE_PCT
        if net_rk > 0 and net_up > 0:
            ref_rr = _r2(min(15.0, net_up / net_rk))
        else:
            ref_rr = 0.0

    return {
        'ref_stop_loss': ref_sl,
        'ref_target_price': ref_tgt,
        'ref_net_rr_ratio': ref_rr,
        'is_actionable_setup': bool(is_actionable),
        'setup_gate_reason': gate_reason,
    }


def score_to_radar_dict(score: Any) -> Dict[str, Any]:
    if score is None:
        return {
            'rs_rating': None,
            'rs_vs_aspi_63d_pct': None,
            'rvol_20d': None,
            'accum_ratio_10d': None,
            'smart_money_signal': None,
            'market_stage': None,
            'pct_from_52w_high': None,
            'vcp_tightness': None,
            'action_status': None,
            'action_reason': None,
            'playbooks': [],
            'entry_zone_low': None,
            'entry_zone_high': None,
            'stop_loss': None,
            'target_price': None,
            'net_rr_ratio': None,
            'net_upside_pct': None,
            'net_risk_pct': None,
        }
    return {
        'rs_rating': getattr(score, 'rs_rating', None),
        'rs_vs_aspi_63d_pct': _r2(getattr(score, 'rs_vs_aspi_63d_pct', None)),
        'rvol_20d': _r2(getattr(score, 'rvol_20d', None)),
        'accum_ratio_10d': _r2(getattr(score, 'accum_ratio_10d', None)),
        'smart_money_signal': getattr(score, 'smart_money_signal', None),
        'market_stage': getattr(score, 'market_stage', None),
        'pct_from_52w_high': _r2(getattr(score, 'pct_from_52w_high', None)),
        'vcp_tightness': _r2(getattr(score, 'vcp_tightness', None)),
        'action_status': getattr(score, 'action_status', None),
        'action_reason': getattr(score, 'action_reason', None),
        'playbooks': list(getattr(score, 'playbooks', None) or []),
        'entry_zone_low': _r2(getattr(score, 'entry_zone_low', None)),
        'entry_zone_high': _r2(getattr(score, 'entry_zone_high', None)),
        'stop_loss': _r2(getattr(score, 'stop_loss', None)),
        'target_price': _r2(getattr(score, 'target_price', None)),
        'net_rr_ratio': _r2(getattr(score, 'net_rr_ratio', None)),
        'net_upside_pct': _r2(getattr(score, 'net_upside_pct', None)),
        'net_risk_pct': _r2(getattr(score, 'net_risk_pct', None)),
    }
