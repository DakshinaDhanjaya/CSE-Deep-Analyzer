from datetime import datetime, timezone
from typing import List, Optional
from ..models import CompanyRecord
from ..services.symbols import canonicalize_symbol, normalize_sector_name
from .connection import get_db, transaction


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _row_to_company(row) -> CompanyRecord:
    return CompanyRecord(
        symbol=row['symbol'],
        name=row['name'],
        sector=normalize_sector_name(row['sector']),
        isin=row['isin'],
        last_synced_at=row['last_synced_at'],
        stock_id=row['stock_id'],
        market_cap=row['market_cap'],
        quantity_issued=row['quantity_issued'],
        is_sp_sl20=int(row['is_sp_sl20'] or 0),
        fiscal_year_end_month=row['fiscal_year_end_month'] if 'fiscal_year_end_month' in row.keys() else None,
    )


def list_companies() -> List[CompanyRecord]:
    db = get_db()
    rows = db.execute(
        'SELECT symbol, name, sector, isin, last_synced_at, stock_id, market_cap, quantity_issued, is_sp_sl20, fiscal_year_end_month FROM companies ORDER BY symbol ASC'
    ).fetchall()
    return [_row_to_company(r) for r in rows]


def get_company_by_symbol(symbol: str) -> Optional[CompanyRecord]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    row = db.execute(
        'SELECT symbol, name, sector, isin, last_synced_at, stock_id, market_cap, quantity_issued, is_sp_sl20, fiscal_year_end_month FROM companies WHERE symbol = ?',
        (canon,),
    ).fetchone()
    return _row_to_company(row) if row else None


def list_related_share_classes(symbol: str) -> List[CompanyRecord]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    base = canon.split('.')[0]
    rows = db.execute(
        'SELECT symbol, name, sector, isin, last_synced_at, stock_id, market_cap, quantity_issued, is_sp_sl20, fiscal_year_end_month FROM companies WHERE symbol LIKE ? ORDER BY symbol ASC',
        (f'{base}.%',),
    ).fetchall()
    return [_row_to_company(r) for r in rows]


def upsert_company(company: CompanyRecord) -> None:
    db = get_db()
    canon = canonicalize_symbol(company.symbol)
    explicit_spsl = company.is_sp_sl20 if company.is_sp_sl20 in (0, 1) else None
    with transaction(db):
        db.execute(
            """INSERT INTO companies (symbol, name, sector, isin, last_synced_at, stock_id, market_cap, quantity_issued, is_sp_sl20, fiscal_year_end_month)
               VALUES (:symbol, :name, :sector, :isin, :last_synced_at, :stock_id, :market_cap, :quantity_issued, COALESCE(:sp_sl20_explicit, 0), :fiscal_year_end_month)
               ON CONFLICT(symbol) DO UPDATE SET
                 name = excluded.name,
                 sector = CASE WHEN excluded.sector != '' AND excluded.sector != 'Unknown' AND excluded.sector != 'Listed Equity' THEN excluded.sector ELSE companies.sector END,
                 isin = COALESCE(excluded.isin, companies.isin),
                 last_synced_at = COALESCE(excluded.last_synced_at, companies.last_synced_at),
                 stock_id = COALESCE(excluded.stock_id, companies.stock_id),
                 market_cap = COALESCE(excluded.market_cap, companies.market_cap),
                 quantity_issued = COALESCE(excluded.quantity_issued, companies.quantity_issued),
                 is_sp_sl20 = CASE WHEN :sp_sl20_explicit IS NOT NULL THEN :sp_sl20_explicit ELSE companies.is_sp_sl20 END,
                 fiscal_year_end_month = COALESCE(excluded.fiscal_year_end_month, companies.fiscal_year_end_month)""",
            {
                'symbol': canon,
                'name': company.name or canon,
                'sector': normalize_sector_name(company.sector or 'Unknown'),
                'isin': company.isin,
                'last_synced_at': company.last_synced_at or _now_iso(),
                'stock_id': company.stock_id,
                'market_cap': company.market_cap,
                'quantity_issued': company.quantity_issued,
                'sp_sl20_explicit': explicit_spsl,
                'fiscal_year_end_month': company.fiscal_year_end_month,
            },
        )


def sync_companies_bulk(companies: List[CompanyRecord], preserve_spsl_default: bool = False) -> int:
    if not companies:
        return 0
    db = get_db()
    now = _now_iso()
    count = 0
    with transaction(db):
        for c in companies:
            if not c.symbol:
                continue
            canon = canonicalize_symbol(c.symbol)
            explicit_spsl: Optional[int] = None
            if not preserve_spsl_default and c.is_sp_sl20 in (0, 1):
                explicit_spsl = c.is_sp_sl20
            db.execute(
                """INSERT INTO companies (symbol, name, sector, isin, last_synced_at, stock_id, market_cap, quantity_issued, is_sp_sl20)
                   VALUES (:symbol, :name, :sector, :isin, :last_synced_at, :stock_id, :market_cap, :quantity_issued, COALESCE(:sp_sl20_explicit, 0))
                   ON CONFLICT(symbol) DO UPDATE SET
                     name = excluded.name,
                     sector = CASE WHEN excluded.sector != '' AND excluded.sector != 'Unknown' AND excluded.sector != 'Listed Equity' THEN excluded.sector ELSE companies.sector END,
                     isin = COALESCE(excluded.isin, companies.isin),
                     last_synced_at = COALESCE(excluded.last_synced_at, companies.last_synced_at),
                     stock_id = COALESCE(excluded.stock_id, companies.stock_id),
                     market_cap = COALESCE(excluded.market_cap, companies.market_cap),
                     quantity_issued = COALESCE(excluded.quantity_issued, companies.quantity_issued),
                     is_sp_sl20 = CASE WHEN :sp_sl20_explicit IS NOT NULL THEN :sp_sl20_explicit ELSE companies.is_sp_sl20 END""",
                {
                    'symbol': canon,
                    'name': c.name or canon,
                    'sector': normalize_sector_name(c.sector or 'Unknown'),
                    'isin': c.isin,
                    'last_synced_at': c.last_synced_at or now,
                    'stock_id': c.stock_id,
                    'market_cap': c.market_cap,
                    'quantity_issued': c.quantity_issued,
                    'sp_sl20_explicit': explicit_spsl,
                },
            )
            count += 1
    return count


def set_company_fiscal_year_end_month(symbol: str, fiscal_year_end_month: int) -> None:
    if not symbol or not (1 <= fiscal_year_end_month <= 12):
        return
    db = get_db()
    canon = canonicalize_symbol(symbol)
    with transaction(db):
        db.execute(
            'UPDATE companies SET fiscal_year_end_month = ? WHERE symbol = ?',
            (fiscal_year_end_month, canon),
        )
        ccols = {c[1] for c in db.execute('PRAGMA table_info(companies)').fetchall()}
        if 'sync_status' in ccols:
            from datetime import datetime, timezone
            now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
            db.execute(
                "UPDATE companies SET sync_status = 'pending', updated_at = ? WHERE symbol = ?",
                (now_iso, canon),
            )
