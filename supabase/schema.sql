-- =============================================================================
-- CSE Deep Analyzer — Cloud Viewer Supabase PostgreSQL Schema
-- Phase 1 Foundation: Public synced market data + Google OAuth user tables + RLS
--
-- Re-runnable DDL (CREATE TABLE IF NOT EXISTS / DROP POLICY IF EXISTS).
-- Writes to synced market tables happen ONLY via service_role (push_to_cloud.py).
--
-- TIP: To require sign-in before browsing market data, replace:
--   FOR SELECT USING (true);
-- with:
--   FOR SELECT TO authenticated USING (true);
-- =============================================================================

-- -----------------------------------------------------------------------------
-- A. PUBLIC SYNCED MARKET TABLES (read-only to clients; writes via service_role)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.sync_metadata (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    synced_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    db_user_version     INTEGER,
    latest_price_date   DATE,
    latest_report_period TEXT,
    companies_count     INTEGER NOT NULL DEFAULT 0,
    scores_count        INTEGER NOT NULL DEFAULT 0,
    reports_count       INTEGER NOT NULL DEFAULT 0,
    notes               TEXT
);

CREATE TABLE IF NOT EXISTS public.companies (
    symbol                TEXT PRIMARY KEY,
    name                  TEXT NOT NULL,
    sector                TEXT NOT NULL,
    isin                  TEXT,
    last_synced_at        TIMESTAMPTZ,
    stock_id              INTEGER,
    market_cap            DOUBLE PRECISION,
    quantity_issued       DOUBLE PRECISION,
    is_sp_sl20            BOOLEAN NOT NULL DEFAULT FALSE,
    fiscal_year_end_month INTEGER
);
CREATE INDEX IF NOT EXISTS idx_companies_sector ON public.companies (sector);
CREATE INDEX IF NOT EXISTS idx_companies_sp_sl20 ON public.companies (is_sp_sl20) WHERE is_sp_sl20 = TRUE;

-- Allowlisted reports columns (62 copied + 3 derived = 65).
-- STRICTLY EXCLUDED: pdf_path, extraction_checks_json, original_values_json, unit_check_json
CREATE TABLE IF NOT EXISTS public.reports (
    id                              TEXT PRIMARY KEY,
    symbol                          TEXT NOT NULL,
    fiscal_year                     INTEGER NOT NULL,
    period                          TEXT NOT NULL,
    level                           TEXT NOT NULL,
    revenue                         DOUBLE PRECISION,
    net_profit                      DOUBLE PRECISION,
    total_assets                    DOUBLE PRECISION,
    total_liabilities               DOUBLE PRECISION,
    total_equity                    DOUBLE PRECISION,
    eps                             DOUBLE PRECISION,
    operating_cash_flow             DOUBLE PRECISION,
    cash_at_end                     DOUBLE PRECISION,
    current_assets                  DOUBLE PRECISION,
    current_liabilities             DOUBLE PRECISION,
    long_term_debt                  DOUBLE PRECISION,
    interest_expense                DOUBLE PRECISION,
    ebit                            DOUBLE PRECISION,
    retained_earnings               DOUBLE PRECISION,
    dividends_per_share             DOUBLE PRECISION,
    shares_outstanding              DOUBLE PRECISION,
    gross_profit                    DOUBLE PRECISION,
    eps_diluted                     DOUBLE PRECISION,
    profit_attributable_to_parent   DOUBLE PRECISION,
    results_from_operating_activities DOUBLE PRECISION,
    profit_before_tax               DOUBLE PRECISION,
    investing_cash_flow             DOUBLE PRECISION,
    financing_cash_flow             DOUBLE PRECISION,
    capex                           DOUBLE PRECISION,
    free_cash_flow                  DOUBLE PRECISION,
    non_current_liabilities         DOUBLE PRECISION,
    status                          TEXT NOT NULL DEFAULT 'valid',
    verified_at                     TIMESTAMPTZ,
    created_at                      TIMESTAMPTZ NOT NULL,
    units_multiplier                INTEGER NOT NULL DEFAULT 1,
    units_source                    TEXT NOT NULL DEFAULT 'legacy_unverified',
    needs_unit_confirmation         BOOLEAN NOT NULL DEFAULT FALSE,
    net_interest_income             DOUBLE PRECISION,
    npl_ratio                       DOUBLE PRECISION,
    capital_adequacy_ratio          DOUBLE PRECISION,
    extraction_status               TEXT,
    profile_used                    TEXT,
    period_end_date                 DATE,
    months_covered                  INTEGER,
    fiscal_year_end_month           INTEGER,
    cumulative_values_json          JSONB,
    llm_assisted                    BOOLEAN NOT NULL DEFAULT FALSE,
    cost_of_sales                   DOUBLE PRECISION,
    income_tax_expense              DOUBLE PRECISION,
    finance_income                  DOUBLE PRECISION,
    equity_attributable_to_parent   DOUBLE PRECISION,
    non_controlling_interest        DOUBLE PRECISION,
    stated_capital                  DOUBLE PRECISION,
    short_term_debt                 DOUBLE PRECISION,
    lease_liabilities               DOUBLE PRECISION,
    total_debt                      DOUBLE PRECISION,
    depreciation_amortization       DOUBLE PRECISION,
    fair_value_gains                DOUBLE PRECISION,
    inventories                     DOUBLE PRECISION,
    trade_receivables               DOUBLE PRECISION,
    dividends_paid                  DOUBLE PRECISION,
    impairment_charges              DOUBLE PRECISION,
    -- Compact derived verification summary (no provenance blob needed in cloud)
    verification_method             TEXT NOT NULL DEFAULT 'rule'
                                    CHECK (verification_method IN ('manual', 'ai_verified', 'pdfplumber', 'rule')),
    has_derived_component           BOOLEAN NOT NULL DEFAULT FALSE,
    has_ytd_adjustment              BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (symbol, fiscal_year, period, level)
);
CREATE INDEX IF NOT EXISTS idx_reports_symbol_fy ON public.reports (symbol, fiscal_year DESC, period);
CREATE INDEX IF NOT EXISTS idx_reports_period_end ON public.reports (period_end_date DESC);

CREATE TABLE IF NOT EXISTS public.computed_ratios (
    symbol            TEXT PRIMARY KEY,
    std_symbol        TEXT NOT NULL,
    cse_name          TEXT,
    sector            TEXT,
    latest_price      DOUBLE PRECISION,
    latest_price_date DATE,
    market_cap        DOUBLE PRECISION,
    beta              DOUBLE PRECISION,
    week_52_high      DOUBLE PRECISION,
    week_52_low       DOUBLE PRECISION,
    quantity_issued   DOUBLE PRECISION,
    pe_ttm            DOUBLE PRECISION,
    pe_reason         TEXT,
    pb                DOUBLE PRECISION,
    pb_reason         TEXT,
    roe               DOUBLE PRECISION,
    roe_reason        TEXT,
    debt_to_equity    DOUBLE PRECISION,
    de_reason         TEXT,
    div_yield         DOUBLE PRECISION,
    div_yield_reason  TEXT,
    net_margin        DOUBLE PRECISION,
    net_margin_reason TEXT,
    report_period     TEXT,
    source            TEXT NOT NULL,
    computed_at       TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.merged_fundamentals (
    std_symbol                   TEXT PRIMARY KEY,
    cse_symbol                   TEXT,
    cse_name                     TEXT,
    sector                       TEXT,
    cse_close                    DOUBLE PRECISION,
    market_cap                   DOUBLE PRECISION,
    beta                         DOUBLE PRECISION,
    week_52_high                 DOUBLE PRECISION,
    week_52_low                  DOUBLE PRECISION,
    quantity_issued              DOUBLE PRECISION,
    tv_ticker                    TEXT,
    tv_name                      TEXT,
    tv_close                     DOUBLE PRECISION,
    price_earnings_ttm           DOUBLE PRECISION,
    price_book_fq                DOUBLE PRECISION,
    return_on_equity             DOUBLE PRECISION,
    return_on_assets             DOUBLE PRECISION,
    earnings_per_share_basic_ttm DOUBLE PRECISION,
    debt_to_equity               DOUBLE PRECISION,
    dividends_yield              DOUBLE PRECISION,
    fetched_at                   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.scores (
    symbol              TEXT PRIMARY KEY,
    composite           DOUBLE PRECISION,
    rating              TEXT NOT NULL,
    confidence          TEXT NOT NULL,
    pillars_json        JSONB NOT NULL,
    drivers_json        JSONB NOT NULL,
    flags_json          JSONB NOT NULL,
    report_period_used  TEXT,
    computed_at         TIMESTAMPTZ NOT NULL,
    macro_impact_score  DOUBLE PRECISION,
    macro_stance        TEXT,
    macro_drivers       TEXT,
    base_composite      DOUBLE PRECISION,
    base_rating         TEXT,
    base_mos_pct        DOUBLE PRECISION,
    data_source         TEXT,
    fair_value          DOUBLE PRECISION,
    mos_pct             DOUBLE PRECISION,
    safety_tier         TEXT,
    tech_signal         TEXT,
    rating_note         TEXT,
    rs_rating           INTEGER,
    rs_vs_aspi_63d_pct  DOUBLE PRECISION,
    rvol_20d            DOUBLE PRECISION,
    accum_ratio_10d     DOUBLE PRECISION,
    smart_money_signal  TEXT,
    market_stage        TEXT,
    pct_from_52w_high   DOUBLE PRECISION,
    vcp_tightness       DOUBLE PRECISION,
    action_status       TEXT,
    action_reason       TEXT,
    playbooks_json      JSONB,
    entry_zone_low      DOUBLE PRECISION,
    entry_zone_high     DOUBLE PRECISION,
    stop_loss           DOUBLE PRECISION,
    target_price        DOUBLE PRECISION,
    net_rr_ratio        DOUBLE PRECISION,
    net_upside_pct      DOUBLE PRECISION,
    net_risk_pct        DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_scores_rating ON public.scores (rating);
CREATE INDEX IF NOT EXISTS idx_scores_composite ON public.scores (composite DESC NULLS LAST);

CREATE TABLE IF NOT EXISTS public.sector_benchmarks (
    sector             TEXT PRIMARY KEY,
    median_pe          DOUBLE PRECISION,
    median_pb          DOUBLE PRECISION,
    median_roe         DOUBLE PRECISION,
    median_net_margin  DOUBLE PRECISION,
    median_debt_equity DOUBLE PRECISION,
    sample_size        INTEGER NOT NULL,
    computed_at        TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.macro_official_indicators (
    indicator_key TEXT PRIMARY KEY,
    label         TEXT NOT NULL,
    value         DOUBLE PRECISION,
    unit          TEXT NOT NULL,
    as_of_date    TEXT NOT NULL, -- kept as TEXT due to mixed '2024' / '2026-12-16'
    source_org    TEXT NOT NULL,
    source_url    TEXT NOT NULL,
    fetched_at    TIMESTAMPTZ NOT NULL,
    text_value    TEXT,
    source_tier   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS public.macro_regime_snapshots (
    id                       INTEGER PRIMARY KEY,
    as_of_date               DATE NOT NULL,
    source                   TEXT NOT NULL,
    regime_label             TEXT NOT NULL,
    overall_macro_score      DOUBLE PRECISION NOT NULL,
    volatility_multiplier    DOUBLE PRECISION NOT NULL,
    factors_json             JSONB NOT NULL,
    sector_tilts_json        JSONB NOT NULL,
    summary                  TEXT NOT NULL,
    catalysts_json           JSONB NOT NULL,
    created_at               TIMESTAMPTZ NOT NULL,
    official_indicators_json JSONB,
    sources_json             JSONB,
    forward_risks_json       JSONB,
    sector_catalysts_json    JSONB
);
CREATE INDEX IF NOT EXISTS idx_macro_regime_as_of ON public.macro_regime_snapshots (as_of_date DESC, id DESC);

CREATE TABLE IF NOT EXISTS public.calibration (
    id                INTEGER PRIMARY KEY,
    active_basis      TEXT NOT NULL,
    cutoffs_json      JSONB NOT NULL,
    distribution_json JSONB NOT NULL,
    computed_at       TIMESTAMPTZ NOT NULL
);

-- Omits open column (70,214 / 72,903 NULL in source SQLite)
CREATE TABLE IF NOT EXISTS public.prices_daily (
    symbol   TEXT NOT NULL,
    date     DATE NOT NULL,
    high     DOUBLE PRECISION,
    low      DOUBLE PRECISION,
    close    DOUBLE PRECISION NOT NULL,
    volume   DOUBLE PRECISION,
    turnover DOUBLE PRECISION,
    PRIMARY KEY (symbol, date)
);
CREATE INDEX IF NOT EXISTS idx_prices_daily_date ON public.prices_daily (date DESC);
CREATE INDEX IF NOT EXISTS idx_prices_daily_symbol_date_desc ON public.prices_daily (symbol, date DESC);

CREATE TABLE IF NOT EXISTS public.price_monthly (
    symbol         TEXT NOT NULL,
    month          TEXT NOT NULL, -- 'YYYY-MM'
    month_end_date DATE NOT NULL,
    close          DOUBLE PRECISION NOT NULL,
    monthly_return DOUBLE PRECISION,
    volume         DOUBLE PRECISION,
    turnover       DOUBLE PRECISION,
    obs_count      INTEGER NOT NULL,
    PRIMARY KEY (symbol, month)
);
CREATE INDEX IF NOT EXISTS idx_price_monthly_symbol_month_desc ON public.price_monthly (symbol, month DESC);

CREATE TABLE IF NOT EXISTS public.optimizer_inputs (
    symbol             TEXT PRIMARY KEY,
    annualized_return  DOUBLE PRECISION,
    annualized_vol     DOUBLE PRECISION,
    avg_daily_turnover DOUBLE PRECISION,
    beta_vs_aspi       DOUBLE PRECISION,
    obs_count          INTEGER NOT NULL DEFAULT 0,
    as_of_date         DATE,
    cov_meta_json      JSONB
);

CREATE TABLE IF NOT EXISTS public.technical_signals_latest (
    symbol                    TEXT PRIMARY KEY,
    trade_date                DATE NOT NULL,
    close                     DOUBLE PRECISION NOT NULL,
    ema_9                     DOUBLE PRECISION,
    ema_21                    DOUBLE PRECISION,
    ema_50                    DOUBLE PRECISION,
    ema_200                   DOUBLE PRECISION,
    rsi_14                    DOUBLE PRECISION,
    macd                      DOUBLE PRECISION,
    macd_hist                 DOUBLE PRECISION,
    macd_signal               DOUBLE PRECISION,
    bb_lower                  DOUBLE PRECISION,
    bb_mid                    DOUBLE PRECISION,
    bb_upper                  DOUBLE PRECISION,
    atr_14                    DOUBLE PRECISION,
    obv                       DOUBLE PRECISION,
    signal_golden_cross       BOOLEAN NOT NULL DEFAULT FALSE,
    signal_golden_cross_entry BOOLEAN NOT NULL DEFAULT FALSE,
    signal_rsi_overbought     BOOLEAN NOT NULL DEFAULT FALSE,
    signal_rsi_oversold       BOOLEAN NOT NULL DEFAULT FALSE,
    signal_volume_spike       BOOLEAN NOT NULL DEFAULT FALSE,
    computed_at               TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.announcements (
    id           TEXT PRIMARY KEY,
    symbol       TEXT NOT NULL,
    published_at TIMESTAMPTZ,
    title        TEXT NOT NULL,
    category     TEXT NOT NULL,
    raw_json     JSONB
);
CREATE INDEX IF NOT EXISTS idx_announcements_symbol_pub ON public.announcements (symbol, published_at DESC);

CREATE TABLE IF NOT EXISTS public.report_qualitative_scans (
    id                  INTEGER PRIMARY KEY,
    report_id           TEXT NOT NULL UNIQUE,
    ticker              TEXT NOT NULL,
    scanned_at          TIMESTAMPTZ NOT NULL,
    provider_model      TEXT,
    status              TEXT NOT NULL DEFAULT 'completed',
    one_off_items_json  JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_one_off_net_lkr DOUBLE PRECISION,
    red_flags_json      JSONB NOT NULL DEFAULT '[]'::jsonb,
    catalysts_json      JSONB NOT NULL DEFAULT '[]'::jsonb,
    overall_risk_level  TEXT NOT NULL DEFAULT 'clean',
    summary_short       TEXT
);
CREATE INDEX IF NOT EXISTS idx_qual_scans_ticker ON public.report_qualitative_scans (ticker);

-- -----------------------------------------------------------------------------
-- B. USER-OWNED TABLES (Google OAuth via auth.users, strict RLS)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.user_profiles (
    id              UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email           TEXT,
    display_name    TEXT,
    avatar_url      TEXT,
    default_fee_pct DOUBLE PRECISION NOT NULL DEFAULT 1.12,
    default_wht_pct DOUBLE PRECISION NOT NULL DEFAULT 15.0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    INSERT INTO public.user_profiles (id, email, display_name, avatar_url)
    VALUES (
        NEW.id,
        NEW.email,
        COALESCE(NEW.raw_user_meta_data ->> 'full_name', NEW.raw_user_meta_data ->> 'name'),
        COALESCE(NEW.raw_user_meta_data ->> 'avatar_url', NEW.raw_user_meta_data ->> 'picture')
    )
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

CREATE TABLE IF NOT EXISTS public.user_watchlist (
    user_id          UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol           TEXT NOT NULL,
    last_seen_rating TEXT,
    added_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, symbol)
);

CREATE TABLE IF NOT EXISTS public.user_holdings (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol           TEXT NOT NULL,
    quantity         NUMERIC NOT NULL CHECK (quantity > 0),
    buy_price        NUMERIC NOT NULL CHECK (buy_price >= 0),
    buy_date         DATE,
    last_seen_rating TEXT,
    notes            TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_user_holdings_user ON public.user_holdings (user_id, symbol);

CREATE TABLE IF NOT EXISTS public.user_transactions (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol     TEXT NOT NULL,
    tx_type    TEXT NOT NULL CHECK (tx_type IN ('BUY', 'SELL', 'DIVIDEND', 'SPLIT')),
    quantity   NUMERIC,
    price      NUMERIC,
    fee_amount NUMERIC NOT NULL DEFAULT 0,
    tx_date    DATE NOT NULL,
    notes      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_user_transactions_user_date ON public.user_transactions (user_id, tx_date DESC);

CREATE TABLE IF NOT EXISTS public.optimizer_scenarios (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name             TEXT NOT NULL,
    config_json      JSONB NOT NULL,
    allocations_json JSONB NOT NULL,
    summary_json     JSONB NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_optimizer_scenarios_user ON public.optimizer_scenarios (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.comparison_history (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbols        TEXT[] NOT NULL,
    symbols_key    TEXT NOT NULL,
    title          TEXT,
    pinned         BOOLEAN NOT NULL DEFAULT FALSE,
    view_count     INTEGER NOT NULL DEFAULT 1,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_viewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, symbols_key)
);
CREATE INDEX IF NOT EXISTS idx_comparison_history_user_sort
    ON public.comparison_history (user_id, pinned DESC, last_viewed_at DESC);

-- -----------------------------------------------------------------------------
-- C. ROW LEVEL SECURITY (RLS) POLICIES
-- -----------------------------------------------------------------------------

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'sync_metadata',
        'companies',
        'reports',
        'computed_ratios',
        'merged_fundamentals',
        'scores',
        'sector_benchmarks',
        'macro_official_indicators',
        'macro_regime_snapshots',
        'calibration',
        'prices_daily',
        'price_monthly',
        'optimizer_inputs',
        'technical_signals_latest',
        'announcements',
        'report_qualitative_scans'
    ]
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS public_read ON public.%I;', tbl);
        -- To require login for market data, add "TO authenticated" before USING (true).
        EXECUTE format('CREATE POLICY public_read ON public.%I FOR SELECT USING (true);', tbl);
    END LOOP;
END $$;

ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_all ON public.user_profiles;
CREATE POLICY owner_all ON public.user_profiles
    FOR ALL TO authenticated
    USING (auth.uid() = id)
    WITH CHECK (auth.uid() = id);

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'user_watchlist',
        'user_holdings',
        'user_transactions',
        'optimizer_scenarios',
        'comparison_history'
    ]
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS owner_all ON public.%I;', tbl);
        EXECUTE format(
            'CREATE POLICY owner_all ON public.%I FOR ALL TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);',
            tbl
        );
    END LOOP;
END $$;
