import sqlite3
import pytest
from server.db.companies import get_company_by_symbol, sync_companies_bulk
from server.db.connection import create_database, set_db_for_tests, transaction
from server.db.migrations import MIGRATIONS, apply_migrations
from server.db.prices import get_latest_price, get_prices_by_symbol, upsert_prices_bulk
from server.db.reports import insert_strict_report, list_reports_by_symbol, upsert_report
from server.db.settings import get_settings, save_settings
from server.db.watchlist import add_to_watchlist, list_watchlist
from server.models import CompanyRecord, PriceBar
from server.services.symbols import canonicalize_symbol, repair_orphan_symbols


@pytest.fixture()
def memory_db():
    db = create_database(':memory:')
    set_db_for_tests(db)
    try:
        yield db
    finally:
        set_db_for_tests(None)
        db.close()


def test_migrations_and_settings(memory_db: sqlite3.Connection) -> None:
    version = memory_db.execute('PRAGMA user_version').fetchone()[0]
    assert version == MIGRATIONS[-1].version

    settings = get_settings()
    assert settings.risk_free_rate == pytest.approx(0.1)
    assert settings.pillar_weights.valuation == 30

    updated = save_settings({'risk_free_rate': 0.12})
    assert updated.risk_free_rate == pytest.approx(0.12)


def test_incremental_migrations() -> None:
    db = sqlite3.connect(':memory:', isolation_level=None)
    db.row_factory = sqlite3.Row
    v1 = apply_migrations(db, [MIGRATIONS[0]])
    assert v1 == 1
    v4 = apply_migrations(db, MIGRATIONS)
    assert v4 == MIGRATIONS[-1].version
    db.close()


def test_prices_upsert_and_conflict_handling(memory_db: sqlite3.Connection) -> None:
    cnt = upsert_prices_bulk(
        [
            PriceBar(symbol='COMB.N0000', date='2026-01-02', open=100, high=105, low=99, close=103, volume=50000, turnover=5150000),
            PriceBar(symbol='COMB.N0000', date='2026-01-03', open=103, high=108, low=102, close=107, volume=62000, turnover=6634000),
        ]
    )
    assert cnt == 2

    upsert_prices_bulk([PriceBar(symbol='COMB.N0000', date='2026-01-03', close=109, volume=70000, turnover=7630000)])
    series = get_prices_by_symbol('COMB.N0000')
    assert len(series) == 2
    latest = get_latest_price('COMB.N0000')
    assert latest is not None
    assert latest.close == 109
    assert latest.open == 103


def test_reports_unique_constraint_and_upsert(memory_db: sqlite3.Connection) -> None:
    insert_strict_report(
        {
            'symbol': 'JKH.N0000',
            'fiscal_year': 2025,
            'period': 'Annual',
            'level': 'Group',
            'revenue': 100000,
            'net_profit': 12000,
        }
    )

    with pytest.raises(sqlite3.IntegrityError):
        insert_strict_report(
            {
                'symbol': 'JKH.N0000',
                'fiscal_year': 2025,
                'period': 'Annual',
                'level': 'Group',
                'revenue': 105000,
                'net_profit': 13000,
            }
        )

    data, updated = upsert_report(
        {
            'symbol': 'JKH.N0000',
            'fiscal_year': 2025,
            'period': 'Annual',
            'level': 'Group',
            'revenue': 110000,
            'net_profit': 15000,
        }
    )
    assert updated is True
    assert data.revenue == 110000
    assert len(list_reports_by_symbol('JKH.N0000')) == 1


def test_transaction_rollback_and_symbol_repair(memory_db: sqlite3.Connection) -> None:
    sync_companies_bulk([CompanyRecord(symbol='HNB.N0000', name='Hatton National Bank', sector='Banks')])

    with pytest.raises(RuntimeError):
        with transaction(memory_db):
            memory_db.execute(
                'INSERT INTO companies (symbol, name, sector) VALUES (?, ?, ?)',
                ('SAMP.N0000', 'Sampath Bank', 'Banks'),
            )
            raise RuntimeError('Simulated rollback')

    assert get_company_by_symbol('SAMP.N0000') is None
    assert get_company_by_symbol('HNB.N0000') is not None

    assert canonicalize_symbol('comb') == 'COMB.N0000'
    assert canonicalize_symbol('ASPI') == 'ASPI'
    memory_db.execute('INSERT INTO watchlist (symbol, added_at) VALUES (?, ?)', ('HNB', '2026-01-01T00:00:00Z'))
    add_to_watchlist('JKH')
    repaired = repair_orphan_symbols()
    assert repaired['watchlistUpdated'] >= 1
    wl = sorted(w.symbol for w in list_watchlist())
    assert wl == ['HNB.N0000', 'JKH.N0000']
