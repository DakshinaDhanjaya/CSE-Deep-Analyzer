import json
import sqlite3
from dataclasses import dataclass
from typing import Callable, List, Optional

DEFAULT_SETTINGS = {
    'risk_free_rate': 0.1,
    'market_risk_premium': 0.06,
    'transaction_cost_pct': 0.0112,
    'pillar_weights': {
        'valuation': 30,
        'quality': 25,
        'growth': 20,
        'momentum': 15,
        'liquidity': 10,
    },
    'min_pillar_metrics': 2,
    'shrinkage_full_coverage': 0.8,
    'ingestion_delay_ms': 2500,
    'ingestion_daily_cap': 200,
    'performance_profile': 'balanced',
    'offline_mode': True,
}


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up: Callable[[sqlite3.Connection], None]


def _run_statements(db: sqlite3.Connection, sql_block: str) -> None:
    for stmt in sql_block.split(';'):
        cleaned = stmt.strip()
        if cleaned:
            db.execute(cleaned)


def _up_v1(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        CREATE TABLE IF NOT EXISTS companies (
          symbol TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          sector TEXT NOT NULL DEFAULT 'Unknown',
          isin TEXT,
          last_synced_at TEXT
        );

        CREATE TABLE IF NOT EXISTS prices (
          symbol TEXT NOT NULL,
          date TEXT NOT NULL,
          open REAL,
          high REAL,
          low REAL,
          close REAL NOT NULL,
          volume REAL,
          turnover REAL,
          PRIMARY KEY (symbol, date)
        );

        CREATE INDEX IF NOT EXISTS idx_prices_symbol_date ON prices(symbol, date DESC);

        CREATE TABLE IF NOT EXISTS reports (
          id TEXT PRIMARY KEY,
          symbol TEXT NOT NULL,
          fiscal_year INTEGER NOT NULL,
          period TEXT NOT NULL,
          level TEXT NOT NULL,
          revenue REAL,
          net_profit REAL,
          total_assets REAL,
          total_liabilities REAL,
          total_equity REAL,
          eps REAL,
          operating_cash_flow REAL,
          cash_at_end REAL,
          current_assets REAL,
          current_liabilities REAL,
          long_term_debt REAL,
          interest_expense REAL,
          ebit REAL,
          retained_earnings REAL,
          dividends_per_share REAL,
          shares_outstanding REAL,
          gross_profit REAL,
          eps_diluted REAL,
          profit_attributable_to_parent REAL,
          results_from_operating_activities REAL,
          profit_before_tax REAL,
          investing_cash_flow REAL,
          financing_cash_flow REAL,
          capex REAL,
          free_cash_flow REAL,
          non_current_liabilities REAL,
          status TEXT NOT NULL DEFAULT 'valid',
          verified_at TEXT,
          created_at TEXT NOT NULL,
          UNIQUE (symbol, fiscal_year, period, level)
        );

        CREATE INDEX IF NOT EXISTS idx_reports_symbol_year ON reports(symbol, fiscal_year DESC);

        CREATE TABLE IF NOT EXISTS scores (
          symbol TEXT PRIMARY KEY,
          composite REAL,
          rating TEXT NOT NULL,
          confidence TEXT NOT NULL,
          pillars_json TEXT NOT NULL,
          drivers_json TEXT NOT NULL,
          flags_json TEXT NOT NULL,
          report_period_used TEXT,
          computed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS settings (
          key TEXT PRIMARY KEY,
          value_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS watchlist (
          symbol TEXT PRIMARY KEY,
          added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS holdings (
          id TEXT PRIMARY KEY,
          symbol TEXT NOT NULL,
          quantity REAL NOT NULL,
          buy_price REAL NOT NULL,
          buy_date TEXT NOT NULL,
          last_seen_rating TEXT
        );

        CREATE TABLE IF NOT EXISTS announcements (
          id TEXT PRIMARY KEY,
          symbol TEXT NOT NULL,
          published_at TEXT NOT NULL,
          title TEXT NOT NULL,
          category TEXT NOT NULL,
          raw_json TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_announcements_symbol_pub ON announcements(symbol, published_at DESC);

        CREATE TABLE IF NOT EXISTS extraction_cache (
          cache_key TEXT PRIMARY KEY,
          value_json TEXT NOT NULL,
          created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sector_benchmarks (
          sector TEXT PRIMARY KEY,
          median_pe REAL,
          median_pb REAL,
          median_roe REAL,
          median_net_margin REAL,
          median_debt_equity REAL,
          sample_size INTEGER NOT NULL,
          computed_at TEXT NOT NULL
        );
        """
    )


def _up_v2(db: sqlite3.Connection) -> None:
    for key in ('risk_free_rate', 'market_risk_premium', 'transaction_cost_pct', 'pillar_weights'):
        db.execute(
            'INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)',
            (key, json.dumps(DEFAULT_SETTINGS[key])),
        )


def _up_v3(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE companies ADD COLUMN stock_id INTEGER;
        ALTER TABLE companies ADD COLUMN market_cap REAL;

        ALTER TABLE reports ADD COLUMN units_multiplier INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE reports ADD COLUMN units_source TEXT NOT NULL DEFAULT 'legacy_unverified';
        ALTER TABLE reports ADD COLUMN unit_check_json TEXT;
        ALTER TABLE reports ADD COLUMN original_values_json TEXT;
        ALTER TABLE reports ADD COLUMN needs_unit_confirmation INTEGER NOT NULL DEFAULT 0;

        CREATE TABLE IF NOT EXISTS report_unit_audit (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          report_id TEXT NOT NULL,
          changed_at TEXT NOT NULL,
          old_multiplier INTEGER,
          new_multiplier INTEGER NOT NULL,
          source TEXT NOT NULL,
          reason TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_unit_audit_report ON report_unit_audit(report_id, changed_at DESC);

        CREATE TABLE IF NOT EXISTS calibration (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          active_basis TEXT NOT NULL,
          cutoffs_json TEXT NOT NULL,
          distribution_json TEXT NOT NULL,
          computed_at TEXT NOT NULL
        );
        """
    )
    for key in ('min_pillar_metrics', 'shrinkage_full_coverage'):
        db.execute(
            'INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)',
            (key, json.dumps(DEFAULT_SETTINGS[key])),
        )


def _up_v4(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE companies ADD COLUMN quantity_issued REAL;
        ALTER TABLE companies ADD COLUMN is_sp_sl20 INTEGER NOT NULL DEFAULT 0;

        ALTER TABLE reports ADD COLUMN net_interest_income REAL;
        ALTER TABLE reports ADD COLUMN npl_ratio REAL;
        ALTER TABLE reports ADD COLUMN capital_adequacy_ratio REAL;

        CREATE TABLE IF NOT EXISTS ingestion_jobs (
          id TEXT PRIMARY KEY,
          symbol TEXT NOT NULL,
          report_path TEXT NOT NULL,
          report_type TEXT NOT NULL,
          file_text TEXT,
          fiscal_year_hint INTEGER,
          period_hint TEXT,
          priority REAL NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'pending',
          attempts INTEGER NOT NULL DEFAULT 0,
          error TEXT,
          updated_at TEXT NOT NULL,
          UNIQUE(symbol, report_path)
        );

        CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_status_prio
          ON ingestion_jobs(status, priority DESC, updated_at ASC);

        CREATE TABLE IF NOT EXISTS ingestion_daily_usage (
          date TEXT PRIMARY KEY,
          requests_count INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    for key in ('ingestion_delay_ms', 'ingestion_daily_cap'):
        db.execute(
            'INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)',
            (key, json.dumps(DEFAULT_SETTINGS[key])),
        )


def _up_v5(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE reports ADD COLUMN extraction_status TEXT;
        ALTER TABLE reports ADD COLUMN extraction_checks_json TEXT;
        ALTER TABLE reports ADD COLUMN profile_used TEXT;
        ALTER TABLE reports ADD COLUMN pdf_path TEXT;

        CREATE TABLE IF NOT EXISTS report_provenance (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          report_id TEXT NOT NULL,
          field_name TEXT NOT NULL,
          value REAL,
          raw_text TEXT,
          source_line_text TEXT,
          pdf_path TEXT,
          page_index INTEGER,
          printed_page_label TEXT,
          bbox_json TEXT,
          method TEXT NOT NULL DEFAULT 'rule',
          confidence REAL NOT NULL DEFAULT 1.0,
          statement_type TEXT,
          section_name TEXT,
          period_role TEXT,
          created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_provenance_report ON report_provenance(report_id, field_name);
        """,
    )


def _up_v6(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE companies ADD COLUMN fiscal_year_end_month INTEGER;

        ALTER TABLE reports ADD COLUMN period_end_date TEXT;
        ALTER TABLE reports ADD COLUMN months_covered INTEGER;
        ALTER TABLE reports ADD COLUMN fiscal_year_end_month INTEGER;
        ALTER TABLE reports ADD COLUMN cumulative_values_json TEXT;
        """,
    )


def _up_v7(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE reports ADD COLUMN llm_assisted INTEGER NOT NULL DEFAULT 0;
        """,
    )
    for key in ('performance_profile',):
        db.execute(
            'INSERT OR IGNORE INTO settings (key, value_json) VALUES (?, ?)',
            (key, json.dumps(DEFAULT_SETTINGS[key])),
        )


def _up_v8(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        CREATE TABLE IF NOT EXISTS download_jobs (
          id TEXT PRIMARY KEY,
          mode TEXT NOT NULL,
          status TEXT NOT NULL,
          throttle_ms INTEGER NOT NULL DEFAULT 1500,
          total_items INTEGER NOT NULL DEFAULT 0,
          completed_items INTEGER NOT NULL DEFAULT 0,
          skipped_items INTEGER NOT NULL DEFAULT 0,
          failed_items INTEGER NOT NULL DEFAULT 0,
          preset_id TEXT,
          log_json TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          finished_at TEXT
        );

        CREATE TABLE IF NOT EXISTS download_items (
          id TEXT PRIMARY KEY,
          job_id TEXT NOT NULL REFERENCES download_jobs(id) ON DELETE CASCADE,
          symbol TEXT NOT NULL,
          company_name TEXT,
          report_path TEXT NOT NULL,
          file_text TEXT,
          report_type TEXT NOT NULL,
          is_amended INTEGER NOT NULL DEFAULT 0,
          fiscal_year INTEGER,
          fiscal_period TEXT,
          period_end_date TEXT,
          filed_date TEXT,
          target_path TEXT,
          content_hash TEXT,
          file_size_bytes INTEGER,
          deduped_from_path TEXT,
          status TEXT NOT NULL,
          extraction_status TEXT,
          error TEXT,
          attempts INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_download_items_job ON download_items(job_id, status);
        CREATE INDEX IF NOT EXISTS idx_download_items_symbol ON download_items(symbol);

        CREATE TABLE IF NOT EXISTS downloaded_files (
          id TEXT PRIMARY KEY,
          symbol TEXT NOT NULL,
          report_path TEXT NOT NULL,
          report_type TEXT NOT NULL,
          is_amended INTEGER NOT NULL DEFAULT 0,
          fiscal_year INTEGER,
          fiscal_period TEXT,
          period_end_date TEXT,
          filed_date TEXT,
          local_path TEXT NOT NULL,
          content_hash TEXT NOT NULL,
          file_size_bytes INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          UNIQUE(report_path)
        );

        CREATE INDEX IF NOT EXISTS idx_downloaded_files_path ON downloaded_files(local_path);
        CREATE INDEX IF NOT EXISTS idx_downloaded_files_hash ON downloaded_files(content_hash);
        CREATE INDEX IF NOT EXISTS idx_downloaded_files_symbol ON downloaded_files(symbol);

        CREATE TABLE IF NOT EXISTS download_presets (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL UNIQUE,
          config_json TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        """,
    )


def _up_v9(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        CREATE TABLE IF NOT EXISTS unmapped_labels (
          id TEXT PRIMARY KEY,
          report_id TEXT REFERENCES reports(id) ON DELETE CASCADE,
          symbol TEXT NOT NULL,
          fiscal_year INTEGER,
          period TEXT,
          pdf_path TEXT,
          label TEXT NOT NULL,
          section TEXT,
          statement_type TEXT NOT NULL,
          page INTEGER NOT NULL,
          line_number INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending',
          created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_unmapped_labels_status ON unmapped_labels(status, label);
        CREATE INDEX IF NOT EXISTS idx_unmapped_labels_report ON unmapped_labels(report_id);
        CREATE INDEX IF NOT EXISTS idx_unmapped_labels_symbol ON unmapped_labels(symbol);
        """,
    )


def _up_v10(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE downloaded_files ADD COLUMN original_filename TEXT;
        ALTER TABLE downloaded_files ADD COLUMN source_url TEXT;
        ALTER TABLE downloaded_files ADD COLUMN sha256 TEXT;

        CREATE INDEX IF NOT EXISTS idx_downloaded_files_sha256 ON downloaded_files(sha256);
        CREATE INDEX IF NOT EXISTS idx_downloaded_files_orig_name ON downloaded_files(original_filename);

        UPDATE downloaded_files
        SET sha256 = COALESCE(sha256, content_hash),
            source_url = COALESCE(source_url, CASE WHEN report_path != '' THEN 'https://cdn.cse.lk/' || report_path ELSE NULL END)
        WHERE sha256 IS NULL OR source_url IS NULL;
        """,
    )


def _up_v11(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        ALTER TABLE unmapped_labels ADD COLUMN blocks_required_field INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE unmapped_labels ADD COLUMN nearby_context TEXT;

        CREATE INDEX IF NOT EXISTS idx_unmapped_labels_blocks ON unmapped_labels(blocks_required_field, status);

        CREATE TABLE IF NOT EXISTS learned_aliases (
            id TEXT PRIMARY KEY,
            raw_label TEXT NOT NULL,
            normalized_label TEXT NOT NULL,
            section TEXT,
            statement_type TEXT NOT NULL,
            target_field TEXT NOT NULL,
            scope TEXT NOT NULL,
            scope_value TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            batch_id TEXT,
            created_at TEXT NOT NULL,
            revoked_at TEXT,
            revoke_reason TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_learned_aliases_lookup
            ON learned_aliases(normalized_label, statement_type, scope, scope_value, status);
        CREATE INDEX IF NOT EXISTS idx_learned_aliases_batch
            ON learned_aliases(batch_id);

        CREATE TABLE IF NOT EXISTS layout_memory (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            statement_type TEXT NOT NULL,
            fingerprint_hash TEXT NOT NULL,
            labels_json TEXT NOT NULL,
            mappings_json TEXT NOT NULL,
            source_report_id TEXT NOT NULL,
            reuse_count INTEGER NOT NULL DEFAULT 0,
            last_reused_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_layout_memory_lookup
            ON layout_memory(symbol, statement_type);
        """,
    )


def _up_v12(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        INSERT OR IGNORE INTO settings (key, value_json) VALUES ('offline_mode', 'true');
        """,
    )


def _up_v13(db: sqlite3.Connection) -> None:
    _run_statements(
        db,
        """
        CREATE TABLE IF NOT EXISTS technical_bars (
            symbol TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            open REAL,
            high REAL,
            low REAL,
            close REAL NOT NULL,
            volume REAL,
            turnover REAL,
            source TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (symbol, trade_date)
        );

        CREATE INDEX IF NOT EXISTS idx_technical_bars_symbol_date
            ON technical_bars(symbol, trade_date DESC);

        CREATE TABLE IF NOT EXISTS technical_signals (
            symbol TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            close REAL NOT NULL,
            ema_9 REAL,
            ema_21 REAL,
            ema_50 REAL,
            ema_200 REAL,
            rsi_14 REAL,
            macd REAL,
            macd_hist REAL,
            macd_signal REAL,
            bb_lower REAL,
            bb_mid REAL,
            bb_upper REAL,
            atr_14 REAL,
            obv REAL,
            signal_golden_cross INTEGER NOT NULL DEFAULT 0,
            signal_golden_cross_entry INTEGER NOT NULL DEFAULT 0,
            signal_rsi_overbought INTEGER NOT NULL DEFAULT 0,
            signal_rsi_oversold INTEGER NOT NULL DEFAULT 0,
            signal_volume_spike INTEGER NOT NULL DEFAULT 0,
            computed_at TEXT NOT NULL,
            PRIMARY KEY (symbol, trade_date)
        );

        CREATE INDEX IF NOT EXISTS idx_technical_signals_symbol_date
            ON technical_signals(symbol, trade_date DESC);

        CREATE TABLE IF NOT EXISTS merged_fundamentals (
            std_symbol TEXT PRIMARY KEY,
            cse_symbol TEXT NOT NULL,
            cse_name TEXT,
            sector TEXT,
            cse_close REAL,
            market_cap REAL,
            beta REAL,
            week_52_high REAL,
            week_52_low REAL,
            quantity_issued REAL,
            tv_ticker TEXT,
            tv_name TEXT,
            tv_close REAL,
            price_earnings_ttm REAL,
            price_book_fq REAL,
            return_on_equity REAL,
            return_on_assets REAL,
            earnings_per_share_basic_ttm REAL,
            debt_to_equity REAL,
            dividends_yield REAL,
            fetched_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS gemini_extractions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            file_text TEXT,
            report_period TEXT,
            filing_date TEXT,
            pdf_url TEXT NOT NULL,
            content_hash TEXT,
            units_scale TEXT,
            units_multiplier INTEGER NOT NULL DEFAULT 1,
            revenue REAL,
            gross_profit REAL,
            operating_profit_ebit REAL,
            finance_cost REAL,
            profit_before_tax REAL,
            net_profit REAL,
            total_assets REAL,
            total_liabilities REAL,
            total_equity REAL,
            basic_eps REAL,
            extracted_at TEXT NOT NULL,
            UNIQUE(symbol, pdf_url)
        );

        CREATE INDEX IF NOT EXISTS idx_gemini_extractions_hash
            ON gemini_extractions(content_hash);
        """,
    )


def _up_v14(db: sqlite3.Connection) -> None:
    existing = {r[1] for r in db.execute('PRAGMA table_info(reports)').fetchall()}
    for col in (
        'cost_of_sales',
        'income_tax_expense',
        'finance_income',
        'equity_attributable_to_parent',
        'non_controlling_interest',
        'stated_capital',
        'short_term_debt',
        'lease_liabilities',
        'total_debt',
        'depreciation_amortization',
        'fair_value_gains',
        'inventories',
        'trade_receivables',
        'dividends_paid',
        'impairment_charges',
    ):
        if col not in existing:
            db.execute(f'ALTER TABLE reports ADD COLUMN {col} REAL')


def _up_v16(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS api_key_pool (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            label TEXT NOT NULL,
            api_key TEXT NOT NULL,
            model TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            priority INTEGER NOT NULL DEFAULT 1,
            daily_request_limit INTEGER NOT NULL DEFAULT 1000,
            rpm_limit INTEGER NOT NULL DEFAULT 15,
            requests_today INTEGER NOT NULL DEFAULT 0,
            tokens_today INTEGER NOT NULL DEFAULT 0,
            remaining_requests_header INTEGER,
            remaining_tokens_header INTEGER,
            limit_requests_header INTEGER,
            limit_tokens_header INTEGER,
            cooldown_until TEXT,
            last_status TEXT NOT NULL DEFAULT 'ready',
            last_error TEXT,
            last_used_at TEXT,
            usage_date TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_control_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            rotation_mode TEXT NOT NULL DEFAULT 'exhaust_first',
            provider_order_json TEXT NOT NULL DEFAULT '["groq","gemini","openrouter"]',
            smart_vision_routing INTEGER NOT NULL DEFAULT 1,
            multimodal_enabled INTEGER NOT NULL DEFAULT 1,
            max_pages INTEGER NOT NULL DEFAULT 6,
            request_delay_sec REAL NOT NULL DEFAULT 1.0,
            retry_failed_with_stronger_model INTEGER NOT NULL DEFAULT 1,
            auto_recompute_after_batch INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        INSERT OR IGNORE INTO ai_control_settings (
            id, rotation_mode, provider_order_json, smart_vision_routing,
            multimodal_enabled, max_pages, request_delay_sec,
            retry_failed_with_stronger_model, auto_recompute_after_batch, updated_at
        ) VALUES (
            1, 'exhaust_first', '["groq","gemini","openrouter"]', 1,
            1, 6, 1.0, 1, 1, '2026-12-14T00:00:00Z'
        )
        """
    )


def _up_v17(db: sqlite3.Connection) -> None:
    existing = {r[1] for r in db.execute('PRAGMA table_info(ai_control_settings)').fetchall()}
    if 'concurrency' not in existing:
        db.execute('ALTER TABLE ai_control_settings ADD COLUMN concurrency INTEGER NOT NULL DEFAULT 4')


def _up_v18(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS report_qualitative_scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id TEXT NOT NULL UNIQUE,
            ticker TEXT NOT NULL,
            scanned_at TEXT NOT NULL,
            provider_model TEXT,
            status TEXT NOT NULL DEFAULT 'completed',
            error_message TEXT,
            one_off_items_json TEXT NOT NULL DEFAULT '[]',
            total_one_off_net_lkr REAL,
            red_flags_json TEXT NOT NULL DEFAULT '[]',
            catalysts_json TEXT NOT NULL DEFAULT '[]',
            overall_risk_level TEXT NOT NULL DEFAULT 'clean',
            summary_short TEXT
        )
        """
    )
    db.execute(
        'CREATE INDEX IF NOT EXISTS idx_qual_scans_ticker ON report_qualitative_scans(ticker, scanned_at DESC)'
    )


def _up_v19(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS system_error_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            source TEXT NOT NULL,
            stage TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'error',
            ticker TEXT,
            report_id TEXT,
            period_label TEXT,
            provider TEXT,
            key_label TEXT,
            model TEXT,
            error_type TEXT NOT NULL,
            error_message TEXT NOT NULL,
            context_json TEXT,
            resolved INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    db.execute(
        'CREATE INDEX IF NOT EXISTS idx_err_logs_query ON system_error_logs(resolved, source, error_type, created_at DESC)'
    )


def _up_v20(db: sqlite3.Connection) -> None:
    cols = {r[1] for r in db.execute('PRAGMA table_info(api_key_pool)').fetchall()}
    for col, col_type in (
        ('exhausted_models_json', 'TEXT'),
        ('exhausted_models_date', 'TEXT'),
        ('auto_rotated_from', 'TEXT'),
    ):
        if col not in cols:
            db.execute(f'ALTER TABLE api_key_pool ADD COLUMN {col} {col_type}')


def _up_v21(db: sqlite3.Connection) -> None:
    cols = {r[1] for r in db.execute('PRAGMA table_info(api_key_pool)').fetchall()}
    if 'last_tested_at' not in cols:
        db.execute('ALTER TABLE api_key_pool ADD COLUMN last_tested_at TEXT')


def _up_v22(db: sqlite3.Connection) -> None:
    """Add idempotent cloud sync tracking columns (default 'synced' for existing rows) and sync_logs."""
    tracked_tables = (
        'companies',
        'reports',
        'computed_ratios',
        'merged_fundamentals',
        'scores',
        'sector_benchmarks',
        'macro_official_indicators',
        'macro_regime_snapshots',
        'calibration',
        'announcements',
        'report_qualitative_scans',
    )
    for tbl in tracked_tables:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (tbl,),
        ).fetchone()
        if not exists:
            continue
        cols = {r[1] for r in db.execute(f'PRAGMA table_info([{tbl}])').fetchall()}
        if 'updated_at' not in cols:
            db.execute(f'ALTER TABLE [{tbl}] ADD COLUMN updated_at TEXT')
        if 'last_synced_at' not in cols:
            db.execute(f'ALTER TABLE [{tbl}] ADD COLUMN last_synced_at TEXT')
        if 'sync_status' not in cols:
            db.execute(f"ALTER TABLE [{tbl}] ADD COLUMN sync_status TEXT NOT NULL DEFAULT 'synced'")

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          ticker TEXT,
          table_name TEXT NOT NULL,
          action TEXT NOT NULL,
          status TEXT NOT NULL,
          message TEXT,
          synced_at TEXT NOT NULL
        );
        """
    )
    db.execute(
        'CREATE INDEX IF NOT EXISTS idx_sync_logs_synced_at ON sync_logs(synced_at DESC);'
    )
    db.execute(
        'CREATE INDEX IF NOT EXISTS idx_sync_logs_ticker ON sync_logs(ticker);'
    )


MIGRATIONS: List[Migration] = [
    Migration(version=1, name='initial_schema', up=_up_v1),
    Migration(version=2, name='seed_default_settings', up=_up_v2),
    Migration(version=3, name='units_calibration_and_company_metadata', up=_up_v3),
    Migration(version=4, name='bulk_ingestion_and_universe_metadata', up=_up_v4),
    Migration(version=5, name='extraction_provenance_and_validation_checks', up=_up_v5),
    Migration(version=6, name='period_end_months_and_fiscal_year_end', up=_up_v6),
    Migration(version=7, name='performance_profile_settings_and_deprecated_report_flag', up=_up_v7),
    Migration(version=8, name='report_downloader_and_presets', up=_up_v8),
    Migration(version=9, name='unmapped_labels_capture', up=_up_v9),
    Migration(version=10, name='pdf_library_metadata_columns', up=_up_v10),
    Migration(version=11, name='label_review_and_layout_memory', up=_up_v11),
    Migration(version=12, name='offline_mode_setting', up=_up_v12),
    Migration(version=13, name='pipeline_integrations', up=_up_v13),
    Migration(version=15, name='institutional_reports_columns', up=_up_v14),
    Migration(version=16, name='api_key_pool_and_ai_control_settings', up=_up_v16),
    Migration(version=17, name='ai_control_concurrency', up=_up_v17),
    Migration(version=18, name='report_qualitative_scans', up=_up_v18),
    Migration(version=19, name='system_error_logs', up=_up_v19),
    Migration(version=20, name='key_pool_model_rotation_columns', up=_up_v20),
    Migration(version=21, name='key_pool_last_tested_at', up=_up_v21),
    Migration(version=22, name='cloud_sync_tracking', up=_up_v22),
]


def apply_migrations(
    db: sqlite3.Connection,
    migration_list: Optional[List[Migration]] = None,
) -> int:
    ordered = sorted(migration_list or MIGRATIONS, key=lambda m: m.version)
    row = db.execute('PRAGMA user_version').fetchone()
    current_version = int(row[0]) if row and row[0] is not None else 0

    for migration in ordered:
        if migration.version <= current_version:
            continue
        in_tx = db.in_transaction
        if not in_tx:
            db.execute('BEGIN')
        try:
            migration.up(db)
            db.execute(f'PRAGMA user_version = {migration.version}')
            if not in_tx:
                db.execute('COMMIT')
        except Exception:
            if not in_tx and db.in_transaction:
                db.execute('ROLLBACK')
            raise
        current_version = migration.version

    return current_version
