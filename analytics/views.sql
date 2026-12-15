CREATE VIEW IF NOT EXISTS v_sector_map AS
SELECT column1 AS sector_raw, column2 AS sector_clean
FROM (
    VALUES
        ('Banks', 'Banks'),
        ('Insurance', 'Insurance'),
        ('Multi-line Insurance', 'Insurance'),
        ('- Property & Casualty Insurance', 'Insurance'),
        ('Diversified Financial', 'Diversified Financials'),
        ('Diversified Financial Services', 'Diversified Financials'),
        ('Diversified Financials', 'Diversified Financials'),
        ('Consumer Finance', 'Diversified Financials'),
        ('Investment Banking & Brokerage', 'Diversified Financials'),
        ('Real Estate (6010)', 'Real Estate'),
        ('Real Estate Development', 'Real Estate'),
        ('Real Estate Management & Development', 'Real Estate'),
        ('Capital Goods', 'Capital Goods & Industrials'),
        ('Capital Goods.', 'Capital Goods & Industrials'),
        ('Industrials', 'Capital Goods & Industrials'),
        ('Food Beverage & Tobacco', 'Food, Beverage & Tobacco'),
        ('FOOD BEVERAGE & TOBACCO', 'Food, Beverage & Tobacco'),
        ('Food, Beverage & Tobacco', 'Food, Beverage & Tobacco'),
        ('FOOD & STAPLES RETAILING', 'Food & Staples Retailing'),
        ('Health Care Equipment & Services', 'Health Care'),
        ('HealthCare Equipment & Services', 'Health Care'),
        ('Materials', 'Materials'),
        ('Materials (1510)', 'Materials'),
        ('Utilities', 'Utilities & Power'),
        ('Power and Energy', 'Utilities & Power'),
        ('Independent Power Producers & Energy Traders', 'Utilities & Power'),
        ('Energy', 'Energy'),
        ('45103010 - Application Software', 'Software & Services'),
        ('Automobiles & Components', 'Automobiles & Components'),
        ('Commercial & Professional Services', 'Commercial & Professional Services'),
        ('Consumer Durables & Apparel', 'Consumer Durables & Apparel'),
        ('Consumer Services', 'Consumer Services'),
        ('Household & Personal Products', 'Household & Personal Products'),
        ('Retailing', 'Retailing'),
        ('Telecommunication Services', 'Telecommunication Services'),
        ('Transportation', 'Transportation'),
        ('Banks Finance & Insurance', 'Diversified Financials'),
        ('Listed Equity', 'Closed-End Funds'),
        ('Services', 'Transportation'),
        ('Trading', 'Unclassified')
);

CREATE VIEW IF NOT EXISTS v_daily_returns AS
WITH shifted AS (
    SELECT
        p.symbol,
        p.date,
        CASE WHEN CAST(strftime('%w', p.date) AS INTEGER) = 5 THEN p.date ELSE date(p.date, '+1 day') END AS trade_date,
        p.close,
        p.volume,
        p.turnover,
        ROW_NUMBER() OVER (
            PARTITION BY p.symbol, CASE WHEN CAST(strftime('%w', p.date) AS INTEGER) = 5 THEN p.date ELSE date(p.date, '+1 day') END
            ORDER BY CASE WHEN CAST(strftime('%w', p.date) AS INTEGER) = 5 THEN 1 ELSE 0 END ASC, p.date ASC
        ) AS rn
    FROM prices p
    WHERE p.symbol NOT LIKE '%.R%'
      AND p.symbol NOT LIKE '%.W%'
      AND EXISTS (SELECT 1 FROM companies c WHERE c.symbol = p.symbol)
),
deduped AS (
    SELECT
        symbol,
        date,
        trade_date,
        close,
        volume,
        turnover
    FROM shifted
    WHERE rn = 1
),
eligible_prices AS (
    SELECT
        d.symbol,
        d.date,
        d.trade_date,
        d.close,
        d.volume,
        d.turnover,
        LAG(d.close) OVER (PARTITION BY d.symbol ORDER BY d.trade_date) AS prev_close
    FROM deduped d
    WHERE d.symbol IN (
        SELECT d2.symbol
        FROM deduped d2
        GROUP BY d2.symbol
        HAVING COUNT(*) >= 60
    )
)
SELECT
    symbol,
    date,
    trade_date,
    close,
    prev_close,
    CASE
        WHEN prev_close IS NOT NULL AND prev_close > 0 THEN (close - prev_close) / prev_close
        ELSE NULL
    END AS daily_return_t12m,
    volume,
    turnover
FROM eligible_prices;

CREATE VIEW IF NOT EXISTS v_moving_averages AS
SELECT
    symbol,
    date,
    trade_date,
    close,
    CASE
        WHEN COUNT(*) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
        THEN AVG(close) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
        ELSE NULL
    END AS ma_20d_t12m,
    CASE
        WHEN COUNT(*) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 49 PRECEDING AND CURRENT ROW) = 50
        THEN AVG(close) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 49 PRECEDING AND CURRENT ROW)
        ELSE NULL
    END AS ma_50d_t12m
FROM v_daily_returns;

CREATE VIEW IF NOT EXISTS v_rolling_volatility AS
WITH returns AS (
    SELECT
        symbol,
        date,
        trade_date,
        daily_return_t12m
    FROM v_daily_returns
    WHERE daily_return_t12m IS NOT NULL
),
roll AS (
    SELECT
        symbol,
        date,
        trade_date,
        daily_return_t12m,
        COUNT(*) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS win_cnt,
        AVG(daily_return_t12m) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS mean_r,
        AVG(daily_return_t12m * daily_return_t12m) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS mean_r2
    FROM returns
)
SELECT
    symbol,
    date,
    trade_date,
    daily_return_t12m,
    CASE
        WHEN win_cnt = 30 THEN SQRT(MAX(0.0, mean_r2 - (mean_r * mean_r)))
        ELSE NULL
    END AS volatility_30d_t12m,
    CASE
        WHEN win_cnt = 30 THEN SQRT(MAX(0.0, mean_r2 - (mean_r * mean_r))) * SQRT(252.0)
        ELSE NULL
    END AS annualized_volatility_30d_t12m
FROM roll;

CREATE VIEW IF NOT EXISTS v_max_drawdown AS
WITH peaks AS (
    SELECT
        symbol,
        trade_date,
        close,
        MAX(close) OVER (PARTITION BY symbol ORDER BY trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_peak
    FROM v_daily_returns
),
dd AS (
    SELECT
        symbol,
        trade_date,
        close,
        running_peak,
        CASE
            WHEN running_peak > 0 THEN (close - running_peak) / running_peak
            ELSE 0.0
        END AS drawdown_t12m
    FROM peaks
)
SELECT
    d.symbol,
    COALESCE(c.name, d.symbol) AS name,
    COALESCE(c.sector, 'Unknown') AS sector_raw,
    COALESCE(sm.sector_clean, 'Unclassified') AS sector_clean,
    COALESCE(c.is_sp_sl20, 0) AS is_sp_sl20,
    COUNT(*) AS trading_days_t12m,
    MIN(d.trade_date) AS start_date_t12m,
    MAX(d.trade_date) AS end_date_t12m,
    MAX(d.running_peak) AS peak_close_t12m,
    MIN(d.drawdown_t12m) AS max_drawdown_t12m
FROM dd d
LEFT JOIN companies c ON c.symbol = d.symbol
LEFT JOIN v_sector_map sm ON sm.sector_raw = c.sector
GROUP BY d.symbol, c.name, c.sector, sm.sector_clean, c.is_sp_sl20;

CREATE VIEW IF NOT EXISTS v_sector_performance AS
WITH first_last AS (
    SELECT
        symbol,
        FIRST_VALUE(close) OVER (PARTITION BY symbol ORDER BY trade_date ASC) AS first_close,
        FIRST_VALUE(close) OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS last_close,
        ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
    FROM v_daily_returns
),
t12m_ret AS (
    SELECT
        symbol,
        CASE WHEN first_close > 0 THEN (last_close - first_close) / first_close ELSE NULL END AS return_t12m
    FROM first_last
    WHERE rn = 1
),
latest_vol AS (
    SELECT
        symbol,
        annualized_volatility_30d_t12m
    FROM (
        SELECT
            symbol,
            annualized_volatility_30d_t12m,
            ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS rn
        FROM v_rolling_volatility
        WHERE annualized_volatility_30d_t12m IS NOT NULL
    )
    WHERE rn = 1
),
verified_counts AS (
    SELECT
        symbol,
        COUNT(*) AS verified_reports
    FROM reports
    WHERE extraction_status IN ('auto_verified', 'manual_verified', 'approved')
    GROUP BY symbol
)
SELECT
    COALESCE(sm.sector_clean, 'Unclassified') AS sector_clean,
    GROUP_CONCAT(DISTINCT COALESCE(c.sector, 'Unknown')) AS sector_raw,
    COUNT(DISTINCT c.symbol) AS company_count,
    AVG(r.return_t12m) AS avg_return_t12m,
    AVG(v.annualized_volatility_30d_t12m) AS avg_volatility_30d_t12m,
    AVG(m.max_drawdown_t12m) AS avg_max_drawdown_t12m,
    AVG(s.composite) AS avg_composite_score,
    COALESCE(SUM(vc.verified_reports), 0) AS verified_reports_count
FROM companies c
LEFT JOIN v_sector_map sm ON sm.sector_raw = c.sector
LEFT JOIN t12m_ret r ON r.symbol = c.symbol
LEFT JOIN latest_vol v ON v.symbol = c.symbol
LEFT JOIN v_max_drawdown m ON m.symbol = c.symbol
LEFT JOIN scores s ON s.symbol = c.symbol
LEFT JOIN verified_counts vc ON vc.symbol = c.symbol
WHERE c.symbol NOT LIKE '%.R%'
  AND c.symbol NOT LIKE '%.W%'
  AND COALESCE(sm.sector_clean, 'Unclassified') != 'Closed-End Funds'
GROUP BY COALESCE(sm.sector_clean, 'Unclassified');

CREATE VIEW IF NOT EXISTS v_score_summary AS
SELECT
    s.symbol,
    COALESCE(c.name, s.symbol) AS name,
    COALESCE(c.sector, 'Unknown') AS sector_raw,
    COALESCE(sm.sector_clean, 'Unclassified') AS sector_clean,
    COALESCE(c.is_sp_sl20, 0) AS is_sp_sl20,
    s.composite,
    s.rating,
    s.confidence,
    CAST(json_extract(s.pillars_json, '$.valuation.score') AS REAL) AS valuation,
    CAST(json_extract(s.pillars_json, '$.quality.score') AS REAL) AS quality,
    CAST(json_extract(s.pillars_json, '$.growth.score') AS REAL) AS growth,
    CAST(json_extract(s.pillars_json, '$.momentum.score') AS REAL) AS momentum,
    CAST(json_extract(s.pillars_json, '$.liquidity.score') AS REAL) AS liquidity_score,
    COALESCE(json_array_length(s.flags_json), 0) AS flags_count,
    CASE
        WHEN s.flags_json IS NULL OR s.flags_json = '[]' THEN ''
        ELSE REPLACE(REPLACE(REPLACE(s.flags_json, '["', ''), '"]', ''), '", "', '; ')
    END AS flags_text,
    s.report_period_used,
    s.computed_at
FROM scores s
LEFT JOIN companies c ON c.symbol = s.symbol
LEFT JOIN v_sector_map sm ON sm.sector_raw = c.sector
WHERE s.symbol NOT LIKE '%.R%'
  AND s.symbol NOT LIKE '%.W%';

CREATE VIEW IF NOT EXISTS v_data_health AS
WITH rep_stats AS (
    SELECT
        symbol,
        COUNT(*) AS total_reports,
        SUM(CASE WHEN extraction_status = 'auto_verified' THEN 1 ELSE 0 END) AS auto_verified_count,
        SUM(CASE WHEN extraction_status = 'needs_review' THEN 1 ELSE 0 END) AS needs_review_count,
        SUM(CASE WHEN extraction_status IS NULL OR extraction_status NOT IN ('auto_verified', 'needs_review') THEN 1 ELSE 0 END) AS other_status_count,
        MAX(fiscal_year) AS latest_fiscal_year,
        MAX(period_end_date) AS latest_period_end_date
    FROM reports
    GROUP BY symbol
),
price_stats AS (
    SELECT
        symbol,
        COUNT(*) AS price_rows_t12m
    FROM prices
    GROUP BY symbol
)
SELECT
    c.symbol,
    c.name,
    COALESCE(c.sector, 'Unknown') AS sector_raw,
    COALESCE(sm.sector_clean, 'Unclassified') AS sector_clean,
    c.is_sp_sl20,
    COALESCE(r.total_reports, 0) AS total_reports,
    COALESCE(r.auto_verified_count, 0) AS auto_verified_count,
    COALESCE(r.needs_review_count, 0) AS needs_review_count,
    COALESCE(r.other_status_count, 0) AS other_status_count,
    CASE
        WHEN COALESCE(r.total_reports, 0) > 0
        THEN ROUND(100.0 * COALESCE(r.needs_review_count, 0) / r.total_reports, 2)
        ELSE 0.0
    END AS needs_review_pct,
    r.latest_fiscal_year,
    r.latest_period_end_date,
    COALESCE(ps.price_rows_t12m, 0) AS price_rows_t12m
FROM companies c
LEFT JOIN v_sector_map sm ON sm.sector_raw = c.sector
LEFT JOIN rep_stats r ON r.symbol = c.symbol
LEFT JOIN price_stats ps ON ps.symbol = c.symbol
WHERE c.symbol NOT LIKE '%.R%'
  AND c.symbol NOT LIKE '%.W%';

CREATE VIEW IF NOT EXISTS v_sl20_scoring_coverage AS
WITH rep_stats AS (
    SELECT
        symbol,
        COUNT(*) AS total_reports,
        SUM(CASE WHEN extraction_status = 'auto_verified' THEN 1 ELSE 0 END) AS auto_verified_count,
        SUM(CASE WHEN extraction_status = 'needs_review' THEN 1 ELSE 0 END) AS needs_review_count,
        SUM(CASE WHEN extraction_status IS NULL OR extraction_status NOT IN ('auto_verified', 'needs_review') THEN 1 ELSE 0 END) AS other_status_count
    FROM reports
    GROUP BY symbol
)
SELECT
    c.symbol,
    c.name,
    COALESCE(c.sector, 'Unknown') AS sector_raw,
    COALESCE(sm.sector_clean, 'Unclassified') AS sector_clean,
    COALESCE(s.rating, 'Missing') AS rating,
    COALESCE(s.confidence, 'Missing') AS confidence,
    s.composite,
    CASE WHEN json_extract(s.pillars_json, '$.valuation.score') IS NOT NULL THEN 1 ELSE 0 END AS has_valuation,
    CASE WHEN json_extract(s.pillars_json, '$.quality.score') IS NOT NULL THEN 1 ELSE 0 END AS has_quality,
    CASE WHEN json_extract(s.pillars_json, '$.growth.score') IS NOT NULL THEN 1 ELSE 0 END AS has_growth,
    CASE WHEN json_extract(s.pillars_json, '$.momentum.score') IS NOT NULL THEN 1 ELSE 0 END AS has_momentum,
    CASE WHEN json_extract(s.pillars_json, '$.liquidity.score') IS NOT NULL THEN 1 ELSE 0 END AS has_liquidity,
    TRIM(
        (CASE WHEN json_extract(s.pillars_json, '$.valuation.score') IS NULL THEN 'valuation, ' ELSE '' END) ||
        (CASE WHEN json_extract(s.pillars_json, '$.quality.score') IS NULL THEN 'quality, ' ELSE '' END) ||
        (CASE WHEN json_extract(s.pillars_json, '$.growth.score') IS NULL THEN 'growth, ' ELSE '' END) ||
        (CASE WHEN json_extract(s.pillars_json, '$.momentum.score') IS NULL THEN 'momentum, ' ELSE '' END) ||
        (CASE WHEN json_extract(s.pillars_json, '$.liquidity.score') IS NULL THEN 'liquidity, ' ELSE '' END),
        ', '
    ) AS missing_pillars,
    COALESCE(r.total_reports, 0) AS total_reports,
    COALESCE(r.auto_verified_count, 0) AS auto_verified_count,
    COALESCE(r.needs_review_count, 0) AS needs_review_count,
    COALESCE(r.other_status_count, 0) AS other_status_count,
    CASE
        WHEN s.flags_json IS NULL OR s.flags_json = '[]' THEN ''
        ELSE REPLACE(REPLACE(REPLACE(s.flags_json, '["', ''), '"]', ''), '", "', '; ')
    END AS flags_text
FROM companies c
LEFT JOIN v_sector_map sm ON sm.sector_raw = c.sector
LEFT JOIN scores s ON s.symbol = c.symbol
LEFT JOIN rep_stats r ON r.symbol = c.symbol
WHERE c.is_sp_sl20 = 1
  AND c.symbol NOT LIKE '%.R%'
  AND c.symbol NOT LIKE '%.W%';

CREATE VIEW IF NOT EXISTS v_benchmark_aspi AS
WITH aspi_prices AS (
    SELECT
        date AS trade_date,
        close,
        LAG(close) OVER (ORDER BY date) AS prev_close
    FROM prices
    WHERE symbol = 'ASPI'
)
SELECT
    trade_date,
    close,
    CASE
        WHEN prev_close IS NOT NULL AND prev_close > 0 THEN (close - prev_close) / prev_close
        ELSE NULL
    END AS daily_return
FROM aspi_prices;

CREATE VIEW IF NOT EXISTS v_relative_return AS
SELECT
    r.symbol,
    r.trade_date,
    r.daily_return_t12m AS daily_return,
    b.daily_return AS aspi_return,
    CASE
        WHEN r.daily_return_t12m IS NOT NULL AND b.daily_return IS NOT NULL
        THEN r.daily_return_t12m - b.daily_return
        ELSE NULL
    END AS excess_return
FROM v_daily_returns r
INNER JOIN v_benchmark_aspi b ON b.trade_date = r.trade_date;
