import math
from typing import Any, Dict, List, Optional
from .math_utils import clamp


def _num(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _dim_status(score: Optional[float]) -> str:
    if score is None:
        return 'N/A'
    if score >= 35.0:
        return 'Strong Bullish'
    if score >= 12.0:
        return 'Bullish'
    if score <= -35.0:
        return 'Strong Bearish'
    if score <= -12.0:
        return 'Bearish'
    return 'Neutral'


def _signal_from_score(score: float) -> str:
    if score >= 45.0:
        return 'Strong Bullish'
    if score >= 15.0:
        return 'Bullish'
    if score <= -45.0:
        return 'Strong Bearish'
    if score <= -15.0:
        return 'Bearish'
    return 'Neutral'


def compute_tech_confluence(
    *,
    tech_sig: Optional[Dict[str, Any]] = None,
    prev_tech_sig: Optional[Dict[str, Any]] = None,
    momentum_metrics: Optional[Dict[str, Any]] = None,
    price: Optional[float] = None,
) -> Dict[str, Any]:
    sig = tech_sig or {}
    prev = prev_tech_sig or {}
    mom = momentum_metrics or {}

    close = _num(sig.get('close'))
    if close is None or close <= 0:
        close = _num(price)

    ema_21 = _num(sig.get('ema_21'))
    ema_50 = _num(sig.get('ema_50'))
    if ema_50 is None:
        ema_50 = _num(mom.get('sma_50'))
    ema_200 = _num(sig.get('ema_200'))
    if ema_200 is None:
        ema_200 = _num(mom.get('sma_200'))

    trend_parts: List[float] = []
    if close is not None and close > 0:
        if ema_21 is not None and ema_21 > 0:
            trend_parts.append(clamp(((close - ema_21) / ema_21) * 1000.0, -100.0, 100.0))
        if ema_50 is not None and ema_50 > 0:
            trend_parts.append(clamp(((close - ema_50) / ema_50) * 666.7, -100.0, 100.0))
        if ema_200 is not None and ema_200 > 0:
            trend_parts.append(clamp(((close - ema_200) / ema_200) * 400.0, -100.0, 100.0))

    gc_active = int(sig.get('signal_golden_cross') or 0) == 1
    gc_entry = int(sig.get('signal_golden_cross_entry') or 0) == 1
    if ema_50 is not None and ema_200 is not None and ema_50 > 0 and ema_200 > 0:
        if gc_entry:
            trend_parts.append(85.0)
        elif gc_active or ema_50 > ema_200:
            trend_parts.append(60.0)
        else:
            trend_parts.append(-60.0)

    trend_score: Optional[float] = round(sum(trend_parts) / len(trend_parts), 1) if trend_parts else None

    rsi_14 = _num(sig.get('rsi_14'))
    if rsi_14 is None:
        rsi_14 = _num(mom.get('rsi_14'))
    macd_hist = _num(sig.get('macd_hist'))
    if macd_hist is None:
        macd_hist = _num(mom.get('macd_histogram'))
    prev_macd_hist = _num(prev.get('macd_hist'))

    mom_parts: List[float] = []
    if rsi_14 is not None:
        if 50.0 <= rsi_14 <= 70.0:
            mom_parts.append(40.0 + ((rsi_14 - 50.0) / 20.0) * 40.0)
        elif rsi_14 > 70.0:
            mom_parts.append(max(10.0, 70.0 - (rsi_14 - 70.0) * 3.0))
        elif 30.0 <= rsi_14 < 50.0:
            mom_parts.append(-((50.0 - rsi_14) / 20.0) * 70.0)
        else:
            mom_parts.append(-35.0)

    if macd_hist is not None and close is not None and close > 0:
        m_score = clamp((macd_hist / close) * 5000.0, -100.0, 100.0)
        if prev_macd_hist is not None:
            if macd_hist > prev_macd_hist:
                m_score = clamp(m_score + 15.0, -100.0, 100.0)
            elif macd_hist < prev_macd_hist:
                m_score = clamp(m_score - 15.0, -100.0, 100.0)
        mom_parts.append(m_score)

    momentum_score: Optional[float] = round(sum(mom_parts) / len(mom_parts), 1) if mom_parts else None

    bb_pct = _num(sig.get('bb_percent'))
    if bb_pct is None and close is not None:
        bb_lo = _num(sig.get('bb_lower'))
        bb_hi = _num(sig.get('bb_upper'))
        if bb_lo is not None and bb_hi is not None and bb_hi > bb_lo:
            bb_pct = (close - bb_lo) / (bb_hi - bb_lo)

    range_52w = _num(mom.get('range_52w_pct'))
    atr_14 = _num(sig.get('atr_14'))
    atr_pct: Optional[float] = (
        round((atr_14 / close) * 100.0, 2)
        if (atr_14 is not None and close is not None and close > 0)
        else None
    )

    volat_parts: List[float] = []
    if bb_pct is not None:
        if bb_pct > 0.8:
            volat_parts.append(75.0)
        elif bb_pct < 0.2:
            volat_parts.append(-30.0)
        else:
            volat_parts.append(clamp((bb_pct - 0.5) * 120.0, -60.0, 60.0))
    if range_52w is not None:
        volat_parts.append(clamp((range_52w - 50.0) * 1.6, -80.0, 80.0))

    volatility_score: Optional[float] = None
    if volat_parts:
        v_raw = sum(volat_parts) / len(volat_parts)
        if atr_pct is not None and atr_pct > 6.0:
            v_raw -= min(25.0, (atr_pct - 6.0) * 4.0)
        volatility_score = round(clamp(v_raw, -100.0, 100.0), 1)

    vol_ratio = _num(mom.get('volume_trend_ratio'))
    vol_spike = int(sig.get('signal_volume_spike') or 0) == 1
    obv_val = _num(sig.get('obv'))
    prev_obv = _num(prev.get('obv'))

    vol_parts: List[float] = []
    if vol_ratio is not None and vol_ratio > 0:
        vol_parts.append(clamp((vol_ratio - 1.0) * 125.0, -80.0, 80.0))
    if vol_spike:
        up_move = (
            (close is not None and ema_21 is not None and close >= ema_21)
            or (macd_hist is not None and macd_hist >= 0)
        )
        vol_parts.append(50.0 if up_move else -40.0)
    if obv_val is not None and prev_obv is not None and obv_val != prev_obv:
        vol_parts.append(45.0 if obv_val > prev_obv else -45.0)

    volume_score: Optional[float] = round(sum(vol_parts) / len(vol_parts), 1) if vol_parts else None

    weighted_dims = [
        (trend_score, 0.35),
        (momentum_score, 0.30),
        (volatility_score, 0.20),
        (volume_score, 0.15),
    ]
    active_dims = [(s, w) for s, w in weighted_dims if s is not None]
    if not active_dims:
        return {
            'tech_score': None,
            'tech_signal': None,
            'tech_tags': [],
            'tech_breakdown': None,
        }

    total_w = sum(w for _, w in active_dims)
    tech_score = round(clamp(sum(s * (w / total_w) for s, w in active_dims), -100.0, 100.0), 1)
    tech_signal = _signal_from_score(tech_score)

    tech_tags: List[str] = []
    if gc_active or gc_entry:
        tech_tags.append('GC')
    if vol_spike:
        tech_tags.append('VOL')
    if int(sig.get('signal_rsi_oversold') or 0) == 1 or (rsi_14 is not None and rsi_14 < 30.0):
        tech_tags.append('OS')
    if int(sig.get('signal_rsi_overbought') or 0) == 1 or (rsi_14 is not None and rsi_14 > 70.0):
        tech_tags.append('OB')
    if bb_pct is not None and bb_pct > 0.8:
        tech_tags.append('BB_BREAK')

    return {
        'tech_score': tech_score,
        'tech_signal': tech_signal,
        'tech_tags': tech_tags,
        'tech_breakdown': {
            'trend': {'score': trend_score, 'status': _dim_status(trend_score)},
            'momentum': {'score': momentum_score, 'status': _dim_status(momentum_score)},
            'volatility': {'score': volatility_score, 'status': _dim_status(volatility_score)},
            'volume': {'score': volume_score, 'status': _dim_status(volume_score)},
            'rsi_14': round(rsi_14, 1) if rsi_14 is not None else None,
            'macd_hist': round(macd_hist, 3) if macd_hist is not None else None,
            'ema_50': round(ema_50, 2) if ema_50 is not None else None,
            'ema_200': round(ema_200, 2) if ema_200 is not None else None,
            'atr_pct': atr_pct,
            'as_of_date': sig.get('trade_date'),
        },
    }
