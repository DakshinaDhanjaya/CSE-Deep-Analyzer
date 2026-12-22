import re
from typing import Dict, Iterable, Optional, Set
from ..db.connection import get_db, transaction

_CANONICAL_SECTOR_MAP = {
    'food beverage tobacco': 'Food, Beverage & Tobacco',
    'food beverage and tobacco': 'Food, Beverage & Tobacco',
    'food staples retailing': 'Retailing',
    'food and staples retailing': 'Retailing',
    'retailing': 'Retailing',
    'health care equipment services': 'Health Care Equipment & Services',
    'healthcare equipment services': 'Health Care Equipment & Services',
    'diversified financial': 'Diversified Financials',
    'diversified financials': 'Diversified Financials',
    'diversified financial services': 'Diversified Financials',
    'consumer finance': 'Diversified Financials',
    'investment banking brokerage': 'Diversified Financials',
    'investment banking and brokerage': 'Diversified Financials',
    'banks': 'Banks',
    'banks finance insurance': 'Banks',
    'banks finance and insurance': 'Banks',
    'insurance': 'Insurance',
    'multi line insurance': 'Insurance',
    'property casualty insurance': 'Insurance',
    'property and casualty insurance': 'Insurance',
    'independent power producers energy traders': 'Utilities',
    'independent power producers and energy traders': 'Utilities',
    'utilities': 'Utilities',
    'power and energy': 'Energy',
    'power energy': 'Energy',
    'energy': 'Energy',
    'capital goods': 'Capital Goods',
    'industrials': 'Capital Goods',
    'materials': 'Materials',
    'real estate': 'Real Estate Management & Development',
    'real estate development': 'Real Estate Management & Development',
    'real estate management development': 'Real Estate Management & Development',
    'trading': 'Retailing',
    'application software': 'Software & Services',
    'software services': 'Software & Services',
    'services': 'Commercial & Professional Services',
    'commercial professional services': 'Commercial & Professional Services',
}


def normalize_sector_name(sector: Optional[str]) -> str:
    cleaned = ' '.join(str(sector or '').split())
    cleaned = re.sub(r'^\d{4,8}\s*[-–]\s*', '', cleaned)
    cleaned = re.sub(r'\s*\(\d+\)\s*$', '', cleaned)
    cleaned = cleaned.strip(' .,-')
    if not cleaned:
        return 'Unknown'
    key = re.sub(r'[^a-z0-9]+', ' ', cleaned.lower()).strip()
    if key in _CANONICAL_SECTOR_MAP:
        return _CANONICAL_SECTOR_MAP[key]
    if cleaned == cleaned.upper() or cleaned == cleaned.lower():
        words = cleaned.split(' ')
        out_words = []
        for idx, w in enumerate(words):
            lw = w.lower()
            if idx > 0 and lw in ('&', 'and', 'of', 'the', 'in', 'for'):
                out_words.append(lw)
            else:
                out_words.append(w.capitalize())
        return ' '.join(out_words)
    return cleaned

INDEX_SYMBOLS: Set[str] = {'ASPI', 'SNP', 'SNP20'}
NON_EQUITY_SUFFIXES = ('.R0000', '.R0001', '.U0000', '.W0000', '.P0000', '.D0000')
ORDINARY_EQUITY_SUFFIXES = ('.N0000', '.X0000')


def is_equity_symbol(symbol: str) -> bool:
    clean = symbol.strip().upper()
    if not clean or clean in INDEX_SYMBOLS:
        return False
    if '.' in clean:
        suffix = '.' + clean.split('.', 1)[1]
        if suffix in NON_EQUITY_SUFFIXES or suffix.startswith('.R'):
            return False
    return True


def is_ordinary_equity_symbol(symbol: str) -> bool:
    clean = symbol.strip().upper()
    return any(clean.endswith(s) for s in ORDINARY_EQUITY_SUFFIXES)


def ordinary_sibling_symbol(symbol: str) -> Optional[str]:
    clean = symbol.strip().upper()
    stem = base_symbol(clean)
    if clean.endswith('.N0000'):
        return f'{stem}.X0000'
    if clean.endswith('.X0000'):
        return f'{stem}.N0000'
    return None


def base_symbol(symbol: str) -> str:
    clean = symbol.strip().upper()
    if clean in INDEX_SYMBOLS:
        return clean
    return clean.split('.')[0] if '.' in clean else clean


def canonicalize_symbol(raw: str, known_symbols: Optional[Iterable[str]] = None) -> str:
    clean = raw.strip().upper()
    if not clean:
        return clean
    if clean in INDEX_SYMBOLS:
        return clean
    if '.' in clean:
        return clean

    if known_symbols is not None:
        known_set = {s.strip().upper() for s in known_symbols}
        preferred = f'{clean}.N0000'
        if preferred in known_set:
            return preferred
        for candidate in known_set:
            if candidate.startswith(f'{clean}.'):
                return candidate

    return f'{clean}.N0000'


def repair_orphan_symbols() -> Dict[str, int]:
    db = get_db()
    company_rows = db.execute('SELECT symbol FROM companies').fetchall()
    known = [r['symbol'] for r in company_rows]

    stats = {
        'watchlistUpdated': 0,
        'holdingsUpdated': 0,
        'reportsUpdated': 0,
        'pricesUpdated': 0,
        'announcementsUpdated': 0,
        'scoresUpdated': 0,
    }

    with transaction(db):
        for row in db.execute('SELECT symbol, added_at FROM watchlist').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                db.execute(
                    'INSERT OR IGNORE INTO watchlist (symbol, added_at) VALUES (?, ?)',
                    (canon, row['added_at']),
                )
                db.execute('DELETE FROM watchlist WHERE symbol = ?', (row['symbol'],))
                stats['watchlistUpdated'] += 1

        for row in db.execute('SELECT id, symbol FROM holdings').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                db.execute('UPDATE holdings SET symbol = ? WHERE id = ?', (canon, row['id']))
                stats['holdingsUpdated'] += 1

        for row in db.execute('SELECT id, symbol, fiscal_year, period, level FROM reports').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                conflict = db.execute(
                    'SELECT id FROM reports WHERE symbol = ? AND fiscal_year = ? AND period = ? AND level = ?',
                    (canon, row['fiscal_year'], row['period'], row['level']),
                ).fetchone()
                if conflict is None:
                    db.execute('UPDATE reports SET symbol = ? WHERE id = ?', (canon, row['id']))
                    if 'sync_status' in {r[1] for r in db.execute('PRAGMA table_info(reports)').fetchall()}:
                        db.execute("UPDATE reports SET sync_status = 'pending' WHERE id = ?", (row['id'],))
                else:
                    db.execute('DELETE FROM reports WHERE id = ?', (row['id'],))
                stats['reportsUpdated'] += 1

        for row in db.execute('SELECT DISTINCT symbol FROM prices').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                bars = db.execute(
                    'SELECT date, open, high, low, close, volume, turnover FROM prices WHERE symbol = ?',
                    (row['symbol'],),
                ).fetchall()
                for bar in bars:
                    db.execute(
                        """INSERT INTO prices (symbol, date, open, high, low, close, volume, turnover)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(symbol, date) DO NOTHING""",
                        (
                            canon,
                            bar['date'],
                            bar['open'],
                            bar['high'],
                            bar['low'],
                            bar['close'],
                            bar['volume'],
                            bar['turnover'],
                        ),
                    )
                db.execute('DELETE FROM prices WHERE symbol = ?', (row['symbol'],))
                stats['pricesUpdated'] += 1

        for row in db.execute('SELECT id, symbol FROM announcements').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                db.execute('UPDATE announcements SET symbol = ? WHERE id = ?', (canon, row['id']))
                if 'sync_status' in {r[1] for r in db.execute('PRAGMA table_info(announcements)').fetchall()}:
                    db.execute("UPDATE announcements SET sync_status = 'pending' WHERE id = ?", (row['id'],))
                stats['announcementsUpdated'] += 1

        for row in db.execute('SELECT symbol FROM scores').fetchall():
            canon = canonicalize_symbol(row['symbol'], known)
            if canon != row['symbol']:
                db.execute('DELETE FROM scores WHERE symbol = ?', (row['symbol'],))
                stats['scoresUpdated'] += 1

        for row in db.execute('SELECT symbol, sector FROM companies').fetchall():
            canon_sec = normalize_sector_name(row['sector'])
            if canon_sec != row['sector']:
                db.execute('UPDATE companies SET sector = ? WHERE symbol = ?', (canon_sec, row['symbol']))
                if 'sync_status' in {r[1] for r in db.execute('PRAGMA table_info(companies)').fetchall()}:
                    db.execute("UPDATE companies SET sync_status = 'pending' WHERE symbol = ?", (row['symbol'],))

    return stats
