from datetime import datetime, timezone

from server.services.cse_client import SL_SPECIAL_HOLIDAYS, resolve_cse_trading_date
from server.services.trader_radar import classify_action_and_playbooks


def test_resolve_cse_trading_date_skips_unduwap_poya_2026_12_23():
    assert "2026-12-23" in SL_SPECIAL_HOLIDAYS
    assert resolve_cse_trading_date({"tradeDate": "2026-12-23"}) == "2026-12-22"
    # Fallback now_dt on Unduwap Poya 2026-12-23 14:00 SL (+05:30)
    dt_poya = datetime(2026, 12, 23, 8, 30, tzinfo=timezone.utc)
    assert resolve_cse_trading_date(None, now_dt=dt_poya) == "2026-12-22"
    # Verify 2027 Vesak two-day holiday block rolls back to 2027-05-18 (Tue)
    assert resolve_cse_trading_date({"tradeDate": "2027-05-20"}) == "2027-05-18"
    # Verify 2026-12-24 (Thu) still passes through unchanged
    assert resolve_cse_trading_date({"tradeDate": "2026-12-24"}) == "2026-12-24"


def test_stage4_unconditionally_suppresses_target_and_net_rr():
    radar = {
        "rs_rating": 30,
        "rs_vs_aspi_63d_pct": -12.0,
        "rvol_20d": 1.1,
        "accum_ratio_10d": 0.9,
        "smart_money_signal": "Neutral",
        "market_stage": "Stage 4 (Downtrend)",
        "pct_from_52w_high": -25.0,
        "vcp_tightness": 1.2,
        "entry_zone_low": 90.0,
        "entry_zone_high": 95.0,
        "stop_loss": 85.0,
        "target_price": 150.0,
        "net_upside_pct": 55.0,
        "net_risk_pct": 8.0,
        "net_rr_ratio": 6.8,
        "max_drawdown_252d": 22.0,  # Low drawdown, Safe tier — still Stage 4!
    }
    res = classify_action_and_playbooks(
        radar,
        rating="Hold",
        safety_tier="Safe",
        data_source="db",
        mos_pct=35.0,
        quality=72.0,
        valuation=80.0,
        growth=60.0,
        momentum=30.0,
        liquidity=65.0,
        roe=15.0,
        roic=12.0,
        pe=8.0,
        div_yield_pct=4.0,
        peg_ratio=None,
        tech_signal=None,
        illiquid=False,
        red_flags=[],
    )
    assert res["target_price"] is None
    assert res["net_rr_ratio"] is None
    assert res["net_upside_pct"] is None
    assert res["rr_invalid_reason"] == "Stage 4"
