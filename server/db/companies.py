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
            now_iso = _now_iso()
            db.execute(
                "UPDATE companies SET sync_status = 'pending', updated_at = ? WHERE symbol = ?",
                (now_iso, canon),
            )


def reconcile_company_fiscal_year_end_months(db=None) -> int:
    """Reconcile stale/wrong companies.fiscal_year_end_month from verified Annual reports.

    Uses the latest verified ('valid' + 'auto_verified') Annual report period_end_date
    months per company (requiring agreement across the latest 2 verified Annual filings,
    or accepting the latest single filing when the current value is NULL or clearly
    invalid/non-quarter-end). Marks updated rows sync_status='pending'.
    """
    conn = db if db is not None else get_db()
    rcols = {c[1] for c in conn.execute('PRAGMA table_info(reports)').fetchall()}
    if 'period_end_date' not in rcols or 'period' not in rcols:
        return 0
    has_ext_status = 'extraction_status' in rcols
    status_clause = (
        "status = 'valid' AND extraction_status = 'auto_verified'"
        if has_ext_status
        else "status = 'valid'"
    )
    rows = conn.execute(
        f"""
        SELECT symbol, fiscal_year, period_end_date
        FROM reports
        WHERE period = 'Annual'
          AND {status_clause}
          AND period_end_date IS NOT NULL
          AND length(period_end_date) >= 10
        ORDER BY symbol ASC, fiscal_year DESC, period_end_date DESC
        """
    ).fetchall()

    by_symbol: dict[str, list[int]] = {}
    for row in rows:
        sym = row['symbol'] if hasattr(row, 'keys') else row[0]
        ped = str(row['period_end_date'] if hasattr(row, 'keys') else row[2])[:10]
        try:
            parts = ped.split('-')
            yr, mo, dy = int(parts[0]), int(parts[1]), int(parts[2])
            if not (1 <= mo <= 12 and 1 <= dy <= 31):
                continue
            # Ignore obvious parser off-by-one Jan-1 / Apr-1 dates when determining true FYE
            if (mo == 4 and dy == 1) or (mo == 1 and dy == 1):
                continue
            by_symbol.setdefault(sym, []).append(mo)
        except (ValueError, IndexError):
            continue

    comp_rows = conn.execute(
        'SELECT symbol, fiscal_year_end_month FROM companies'
    ).fetchall()
    ccols = {c[1] for c in conn.execute('PRAGMA table_info(companies)').fetchall()}
    has_sync = 'sync_status' in ccols
    has_upd = 'updated_at' in ccols
    now_iso = _now_iso()
    updated = 0

    with transaction(conn):
        for cr in comp_rows:
            sym = cr['symbol'] if hasattr(cr, 'keys') else cr[0]
            cur_fye = cr['fiscal_year_end_month'] if hasattr(cr, 'keys') else cr[1]
            months = by_symbol.get(sym)
            if not months:
                continue
            target_fye: Optional[int] = None
            if len(months) >= 2 and months[0] == months[1]:
                target_fye = months[0]
            elif len(months) >= 1 and (cur_fye is None or cur_fye not in (3, 6, 9, 12)):
                target_fye = months[0]
            elif len(months) == 1 and months[0] in (3, 6, 9, 12) and cur_fye != months[0]:
                target_fye = months[0]
            if target_fye is not None and target_fye != cur_fye:
                if has_sync and has_upd:
                    conn.execute(
                        "UPDATE companies SET fiscal_year_end_month = ?, sync_status = 'pending', updated_at = ? WHERE symbol = ?",
                        (target_fye, now_iso, sym),
                    )
                elif has_sync:
                    conn.execute(
                        "UPDATE companies SET fiscal_year_end_month = ?, sync_status = 'pending' WHERE symbol = ?",
                        (target_fye, sym),
                    )
                else:
                    conn.execute(
                        'UPDATE companies SET fiscal_year_end_month = ? WHERE symbol = ?',
                        (target_fye, sym),
                    )
                updated += 1
    return updated
