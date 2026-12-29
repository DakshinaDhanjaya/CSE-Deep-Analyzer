from server.services.trader_radar import compute_reference_trade_levels


def test_stage4_wait_exposes_reference_levels_without_changing_action_status():
    score = {
        'rating': 'Buy',
        'safety_tier': 'Safe',
        'action_status': 'WAIT FOR BREAKOUT',
        'market_stage': 'Stage 4 (Downtrend)',
        'fair_value': 93.77,
        'stop_loss': 46.91,
        'target_price': None,
        'net_rr_ratio': None,
        'flags': [],
        'drivers': {},
    }
    ref = compute_reference_trade_levels(score, latest_price=49.90)
    # Original score fields remain untouched
    assert score['action_status'] == 'WAIT FOR BREAKOUT'
    assert score['target_price'] is None
    assert score['net_rr_ratio'] is None
    # Additive reference fields expose real formula values
    assert ref['is_actionable_setup'] is False
    assert ref['setup_gate_reason'] == 'Stage 4'
    assert ref['ref_stop_loss'] == 46.91
    assert ref['ref_target_price'] == 93.77
    assert ref['ref_net_rr_ratio'] is not None and ref['ref_net_rr_ratio'] > 0
