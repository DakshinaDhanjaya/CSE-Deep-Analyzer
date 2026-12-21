import json
from typing import Any, Dict, Optional
from ..models import AppSettings, PillarWeights
from .connection import get_db, transaction
from .migrations import DEFAULT_SETTINGS


def get_settings() -> AppSettings:
    db = get_db()
    rows = db.execute('SELECT key, value_json FROM settings').fetchall()
    mapping: Dict[str, Any] = {r['key']: json.loads(r['value_json']) for r in rows}

    pw_raw = mapping.get('pillar_weights') or DEFAULT_SETTINGS['pillar_weights']
    return AppSettings(
        risk_free_rate=(
            float(mapping['risk_free_rate'])
            if isinstance(mapping.get('risk_free_rate'), (int, float))
            else float(DEFAULT_SETTINGS['risk_free_rate'])
        ),
        market_risk_premium=(
            float(mapping['market_risk_premium'])
            if isinstance(mapping.get('market_risk_premium'), (int, float))
            else float(DEFAULT_SETTINGS['market_risk_premium'])
        ),
        transaction_cost_pct=(
            float(mapping['transaction_cost_pct'])
            if isinstance(mapping.get('transaction_cost_pct'), (int, float))
            else float(DEFAULT_SETTINGS['transaction_cost_pct'])
        ),
        pillar_weights=PillarWeights(**pw_raw),
        min_pillar_metrics=(
            int(mapping['min_pillar_metrics'])
            if isinstance(mapping.get('min_pillar_metrics'), (int, float))
            else int(DEFAULT_SETTINGS['min_pillar_metrics'])
        ),
        shrinkage_full_coverage=(
            float(mapping['shrinkage_full_coverage'])
            if isinstance(mapping.get('shrinkage_full_coverage'), (int, float))
            else float(DEFAULT_SETTINGS['shrinkage_full_coverage'])
        ),
        ingestion_delay_ms=(
            int(mapping['ingestion_delay_ms'])
            if isinstance(mapping.get('ingestion_delay_ms'), (int, float))
            else int(DEFAULT_SETTINGS['ingestion_delay_ms'])
        ),
        ingestion_daily_cap=(
            int(mapping['ingestion_daily_cap'])
            if isinstance(mapping.get('ingestion_daily_cap'), (int, float))
            else int(DEFAULT_SETTINGS['ingestion_daily_cap'])
        ),
        performance_profile=(
            mapping['performance_profile']
            if mapping.get('performance_profile') in ('eco', 'balanced', 'max')
            else DEFAULT_SETTINGS['performance_profile']
        ),
        offline_mode=(
            bool(mapping['offline_mode'])
            if isinstance(mapping.get('offline_mode'), bool)
            else bool(DEFAULT_SETTINGS['offline_mode'])
        ),
        stale_filing_warn_days=(
            int(mapping['stale_filing_warn_days'])
            if isinstance(mapping.get('stale_filing_warn_days'), (int, float))
            else 110
        ),
        stale_filing_cap_days=(
            int(mapping['stale_filing_cap_days'])
            if isinstance(mapping.get('stale_filing_cap_days'), (int, float))
            else 390
        ),
        tv_divergence_threshold_pct=(
            float(mapping['tv_divergence_threshold_pct'])
            if isinstance(mapping.get('tv_divergence_threshold_pct'), (int, float))
            else 35.0
        ),
        optimizer_risk_profile=(
            mapping['optimizer_risk_profile']
            if mapping.get('optimizer_risk_profile') in ('conservative', 'balanced', 'growth')
            else 'balanced'
        ),
        optimizer_mode=(
            mapping['optimizer_mode']
            if mapping.get('optimizer_mode') in ('new_portfolio', 'fresh_capital', 'full_rebalance')
            else 'new_portfolio'
        ),
        optimizer_capital_lkr=(
            float(mapping['optimizer_capital_lkr'])
            if isinstance(mapping.get('optimizer_capital_lkr'), (int, float))
            else 1000000.0
        ),
        optimizer_monthly_sip_lkr=(
            float(mapping['optimizer_monthly_sip_lkr'])
            if isinstance(mapping.get('optimizer_monthly_sip_lkr'), (int, float))
            else 25000.0
        ),
        optimizer_horizon_years=(
            float(mapping['optimizer_horizon_years'])
            if isinstance(mapping.get('optimizer_horizon_years'), (int, float))
            else 3.0
        ),
        optimizer_include_cse_fees=(
            bool(mapping['optimizer_include_cse_fees'])
            if isinstance(mapping.get('optimizer_include_cse_fees'), bool)
            else True
        ),
        optimizer_fee_rate_pct=(
            float(mapping['optimizer_fee_rate_pct'])
            if isinstance(mapping.get('optimizer_fee_rate_pct'), (int, float))
            else 1.12
        ),
        optimizer_dividend_wht_pct=(
            float(mapping['optimizer_dividend_wht_pct'])
            if isinstance(mapping.get('optimizer_dividend_wht_pct'), (int, float))
            else 15.0
        ),
        optimizer_reinvest_dividends=(
            bool(mapping['optimizer_reinvest_dividends'])
            if isinstance(mapping.get('optimizer_reinvest_dividends'), bool)
            else True
        ),
        optimizer_expected_inflation_pct=(
            float(mapping['optimizer_expected_inflation_pct'])
            if isinstance(mapping.get('optimizer_expected_inflation_pct'), (int, float))
            else 5.5
        ),
        optimizer_enable_macro_overlay=(
            bool(mapping['optimizer_enable_macro_overlay'])
            if isinstance(mapping.get('optimizer_enable_macro_overlay'), bool)
            else True
        ),
    )


def save_settings(partial: Dict[str, Any]) -> AppSettings:
    db = get_db()
    current = get_settings()
    pw = partial.get('pillar_weights')
    if isinstance(pw, dict):
        merged_pw = {**current.pillar_weights.model_dump(), **pw}
        next_pw = PillarWeights(**merged_pw)
    elif isinstance(pw, PillarWeights):
        next_pw = pw
    else:
        next_pw = current.pillar_weights

    def _opt_str(key: str, cur_val: Optional[str]) -> Optional[str]:
        if key not in partial:
            return cur_val
        val = partial[key]
        if val is None or str(val).strip() == '':
            return None
        return str(val).strip()

    nxt = AppSettings(
        risk_free_rate=(
            float(partial['risk_free_rate'])
            if partial.get('risk_free_rate') is not None
            else current.risk_free_rate
        ),
        market_risk_premium=(
            float(partial['market_risk_premium'])
            if partial.get('market_risk_premium') is not None
            else current.market_risk_premium
        ),
        transaction_cost_pct=(
            float(partial['transaction_cost_pct'])
            if partial.get('transaction_cost_pct') is not None
            else current.transaction_cost_pct
        ),
        pillar_weights=next_pw,
        min_pillar_metrics=(
            int(partial['min_pillar_metrics'])
            if partial.get('min_pillar_metrics') is not None
            else current.min_pillar_metrics
        ),
        shrinkage_full_coverage=(
            float(partial['shrinkage_full_coverage'])
            if partial.get('shrinkage_full_coverage') is not None
            else current.shrinkage_full_coverage
        ),
        ingestion_delay_ms=(
            int(partial['ingestion_delay_ms'])
            if partial.get('ingestion_delay_ms') is not None
            else current.ingestion_delay_ms
        ),
        ingestion_daily_cap=(
            int(partial['ingestion_daily_cap'])
            if partial.get('ingestion_daily_cap') is not None
            else current.ingestion_daily_cap
        ),
        performance_profile=(
            partial['performance_profile']
            if partial.get('performance_profile') in ('eco', 'balanced', 'max')
            else current.performance_profile
        ),
        offline_mode=(
            bool(partial['offline_mode'])
            if partial.get('offline_mode') is not None
            else current.offline_mode
        ),
        stale_filing_warn_days=(
            int(partial['stale_filing_warn_days'])
            if partial.get('stale_filing_warn_days') is not None
            else current.stale_filing_warn_days
        ),
        stale_filing_cap_days=(
            int(partial['stale_filing_cap_days'])
            if partial.get('stale_filing_cap_days') is not None
            else current.stale_filing_cap_days
        ),
        tv_divergence_threshold_pct=(
            float(partial['tv_divergence_threshold_pct'])
            if partial.get('tv_divergence_threshold_pct') is not None
            else current.tv_divergence_threshold_pct
        ),
        optimizer_risk_profile=(
            partial['optimizer_risk_profile']
            if partial.get('optimizer_risk_profile') in ('conservative', 'balanced', 'growth')
            else current.optimizer_risk_profile
        ),
        optimizer_mode=(
            partial['optimizer_mode']
            if partial.get('optimizer_mode') in ('new_portfolio', 'fresh_capital', 'full_rebalance')
            else current.optimizer_mode
        ),
        optimizer_capital_lkr=(
            float(partial['optimizer_capital_lkr'])
            if partial.get('optimizer_capital_lkr') is not None
            else current.optimizer_capital_lkr
        ),
        optimizer_monthly_sip_lkr=(
            float(partial['optimizer_monthly_sip_lkr'])
            if partial.get('optimizer_monthly_sip_lkr') is not None
            else current.optimizer_monthly_sip_lkr
        ),
        optimizer_horizon_years=(
            float(partial['optimizer_horizon_years'])
            if partial.get('optimizer_horizon_years') is not None
            else current.optimizer_horizon_years
        ),
        optimizer_include_cse_fees=(
            bool(partial['optimizer_include_cse_fees'])
            if partial.get('optimizer_include_cse_fees') is not None
            else current.optimizer_include_cse_fees
        ),
        optimizer_fee_rate_pct=(
            float(partial['optimizer_fee_rate_pct'])
            if partial.get('optimizer_fee_rate_pct') is not None
            else current.optimizer_fee_rate_pct
        ),
        optimizer_dividend_wht_pct=(
            float(partial['optimizer_dividend_wht_pct'])
            if partial.get('optimizer_dividend_wht_pct') is not None
            else current.optimizer_dividend_wht_pct
        ),
        optimizer_reinvest_dividends=(
            bool(partial['optimizer_reinvest_dividends'])
            if partial.get('optimizer_reinvest_dividends') is not None
            else current.optimizer_reinvest_dividends
        ),
        optimizer_expected_inflation_pct=(
            float(partial['optimizer_expected_inflation_pct'])
            if partial.get('optimizer_expected_inflation_pct') is not None
            else current.optimizer_expected_inflation_pct
        ),
        optimizer_enable_macro_overlay=(
            bool(partial['optimizer_enable_macro_overlay'])
            if partial.get('optimizer_enable_macro_overlay') is not None
            else current.optimizer_enable_macro_overlay
        ),
    )

    items = {
        'risk_free_rate': nxt.risk_free_rate,
        'market_risk_premium': nxt.market_risk_premium,
        'transaction_cost_pct': nxt.transaction_cost_pct,
        'pillar_weights': nxt.pillar_weights.model_dump(),
        'min_pillar_metrics': nxt.min_pillar_metrics,
        'shrinkage_full_coverage': nxt.shrinkage_full_coverage,
        'ingestion_delay_ms': nxt.ingestion_delay_ms,
        'ingestion_daily_cap': nxt.ingestion_daily_cap,
        'performance_profile': nxt.performance_profile,
        'offline_mode': nxt.offline_mode,
        'stale_filing_warn_days': nxt.stale_filing_warn_days,
        'stale_filing_cap_days': nxt.stale_filing_cap_days,
        'tv_divergence_threshold_pct': nxt.tv_divergence_threshold_pct,
        'optimizer_risk_profile': nxt.optimizer_risk_profile,
        'optimizer_mode': nxt.optimizer_mode,
        'optimizer_capital_lkr': nxt.optimizer_capital_lkr,
        'optimizer_monthly_sip_lkr': nxt.optimizer_monthly_sip_lkr,
        'optimizer_horizon_years': nxt.optimizer_horizon_years,
        'optimizer_include_cse_fees': nxt.optimizer_include_cse_fees,
        'optimizer_fee_rate_pct': nxt.optimizer_fee_rate_pct,
        'optimizer_dividend_wht_pct': nxt.optimizer_dividend_wht_pct,
        'optimizer_reinvest_dividends': nxt.optimizer_reinvest_dividends,
        'optimizer_expected_inflation_pct': nxt.optimizer_expected_inflation_pct,
        'optimizer_enable_macro_overlay': nxt.optimizer_enable_macro_overlay,
    }

    with transaction(db):
        for k, v in items.items():
            db.execute(
                """INSERT INTO settings (key, value_json) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json""",
                (k, json.dumps(v)),
            )

    return nxt
