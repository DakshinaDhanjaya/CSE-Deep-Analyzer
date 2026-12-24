import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
    aspi_end = aspi_by_date.get(end_bar['date'])
    aspi_start = aspi_by_date.get(start_bar['date'])
    if aspi_end is not None and aspi_start is not None and aspi_start > 0:
        aspi_ret = ((aspi_end - aspi_start) / aspi_start) * 100.0
        return stock_ret - aspi_ret
    # Avoid comparing mismatched trading dates between illiquid stock bars and ASPI.
    return None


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

    if (
        rating in ('Sell', 'Strong Sell')
        or safety_tier == 'High Risk'
        or (market_stage == 'Stage 4 (Downtrend)' and smart_money == 'Distribution')
    ):
        action_status = 'AVOID / EXIT'
        if rating in ('Sell', 'Strong Sell'):
            action_reason = f'Rating is {rating}; capital preservation takes priority.'
        elif safety_tier == 'High Risk':
            action_reason = 'High Risk financial safety profile with active red flags.'
        else:
            action_reason = 'Stage 4 downtrend paired with institutional distribution.'
    elif (
        rating in ('Strong Buy', 'Buy')
        and not illiquid
        and rs_rating is not None
        and rs_val >= 50
        and (market_stage == 'Stage 2 (Uptrend)' or tech_bullish)
        and rr_val >= 1.8
    ):
        action_status = 'BUY NOW (Aligned)'
        action_reason = f'{rating} fundamentals aligned with {market_stage or "bullish"} timing (RS {rs_val}) and {rr_val:.2f}:1 net R:R.'
    elif (
        rating in ('Strong Buy', 'Buy')
        and mos_val is not None
        and mos_val >= 20.0
        and safety_tier == 'Safe'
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
        if illiquid:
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
    if (
        safety_tier in ('Safe', 'Moderate')
        and rating in ('Strong Buy', 'Buy', 'Hold')
        and (div_yield_pct or 0.0) >= 5.5
        and (mos_val is None or mos_val >= 0.0)
        and not any(rf in solvency_or_profit_reds for rf in red_flags)
    ):
        playbooks.append('Dividend Fortress')

    out = dict(radar)
    out['action_status'] = action_status
    out['action_reason'] = action_reason
    out['playbooks'] = playbooks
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
        )

    closes = [b['close'] for b in bars]
    price = closes[-1]

    rs_63d = _compute_window_return(bars, aspi_by_date, aspi_bars, 63)
    rs_21d = _compute_window_return(bars, aspi_by_date, aspi_bars, 21)
    if rs_63d is not None and rs_21d is not None:
        raw_rs = 0.65 * rs_63d + 0.35 * rs_21d
    elif rs_63d is not None:
        raw_rs = rs_63d
    elif rs_21d is not None:
        raw_rs = rs_21d
    else:
        raw_rs = None

    rs_rating = rs_rating_override if rs_rating_override is not None else _fallback_rs_rating(raw_rs)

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

    active_sessions: List[Tuple[float, float, float]] = []
    for i in range(1, len(bars)):
        if bars[i]['volume'] > 0:
            active_sessions.append((bars[i]['close'], bars[i - 1]['close'], bars[i]['volume']))
    last_10 = active_sessions[-10:]
    up_vol = 0.0
    avg_turnover_10d = 0.0
    if last_10:
        up_vol = sum(v for c, pc, v in last_10 if c >= pc)
        down_vol = sum(v for c, pc, v in last_10 if c < pc)
        avg_vol_10d = sum(v for _, _, v in last_10) / float(len(last_10))
        avg_turnover_10d = avg_vol_10d * price
        if avg_vol_20 <= 0.0:
            accum_ratio_10d = 1.0
        else:
            effective_down_vol = max(down_vol, 0.25 * avg_vol_20)
            raw_accum = up_vol / effective_down_vol
            eff_rvol = rvol_20d if rvol_20d is not None else 1.0
            vol_activity_scale = min(1.0, eff_rvol, vol_20d_60d / 0.85)
            if eff_rvol < 1.0 or vol_20d_60d < 0.85:
                accum_ratio_10d = _r2(min(2.50, raw_accum * max(0.0, vol_activity_scale)))
            else:
                accum_ratio_10d = _r2(min(10.0, raw_accum))
    else:
        accum_ratio_10d = None

    latest_change_up = bars[-1]['close'] >= bars[-2]['close']
    if (
        not illiquid
        and len(last_10) >= 5
        and up_vol > 0.0
        and accum_ratio_10d is not None
        and accum_ratio_10d >= 1.50
        and rvol_20d is not None
        and rvol_20d >= 1.15
        and vol_20d_60d >= 0.90
        and avg_turnover_10d >= 500_000.0
    ):
        smart_money_signal = 'Accumulation'
    elif (
        (accum_ratio_10d is not None and accum_ratio_10d <= 0.65)
        or (rvol_20d is not None and rvol_20d >= 1.50 and not latest_change_up)
    ):
        smart_money_signal = 'Distribution'
    else:
        smart_money_signal = 'Neutral'

    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    sma200 = _sma(closes, 200)

    bars_52w = bars[-252:]
    high_52w = max(b['high'] for b in bars_52w)
    pct_from_52w_high = _r2(((price - high_52w) / high_52w) * 100.0) if high_52w > 0 else None

    trs = _compute_tr_series(bars)
    atr14 = _sma(trs, 14) or (sum(trs[-min(len(trs), 14):]) / float(min(len(trs), 14)))
    atr50 = _sma(trs, 50)
    vcp_tightness = _r2(atr14 / atr50) if atr50 is not None and atr50 > 0 else None

    mom_val = float(momentum) if momentum is not None else 50.0
    if sma50 is None:
        market_stage = 'Stage 1 (Basing)'
    else:
        stage2_trend = (sma50 >= sma200) if sma200 is not None else ((sma20 or sma50) > sma50)
        stage4_trend = (sma50 < sma200) if sma200 is not None else (mom_val < 38.0)
        if price > sma50 and stage2_trend and (pct_from_52w_high is None or pct_from_52w_high >= -22.0):
            market_stage = 'Stage 2 (Uptrend)'
        elif abs(price - sma50) / sma50 <= 0.08 and mom_val >= 38.0:
            market_stage = 'Stage 1 (Basing)'
        elif price < sma50 and ((sma200 is not None and price >= sma200) or (accum_ratio_10d is not None and accum_ratio_10d < 0.8)):
            market_stage = 'Stage 3 (Topping)'
        elif price < sma50 and stage4_trend:
            market_stage = 'Stage 4 (Downtrend)'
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

    if fair_value is not None and fair_value > price * 1.05:
        target_price = _r2(max(price * 1.03, min(float(fair_value), price * 2.0)))
    else:
        target_price = _r2(max(price * 1.03, min(max(high_52w, price + 3.0 * atr14), price * 2.0)))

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
