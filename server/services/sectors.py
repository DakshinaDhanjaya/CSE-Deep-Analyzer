import re
from typing import Any, Dict, List, Optional, Sequence
from ..models import CompanyRecord

COMMON_SHARE_RE = re.compile(r'\.(N0000|X0000)$', re.IGNORECASE)
_CODE_SUFFIX_RE = re.compile(r'\s*\(\s*\d{3,10}\s*\)\s*$')
_CODE_PREFIX_RE = re.compile(r'^\s*\d{3,10}\s*[-–—:]\s*')
_LEAD_PUNCT_RE = re.compile(r'^[-–—•.\s]+')
_TRAIL_PUNCT_RE = re.compile(r'[.\s]+$')

CANONICAL_SECTOR_MAP: Dict[str, str] = {
    'automobiles & components': 'Automobiles & Components',
    'automobiles and components': 'Automobiles & Components',
    'banks': 'Banks',
    'banks finance & insurance': 'Diversified Financials',
    'banks finance and insurance': 'Diversified Financials',
    'capital goods': 'Capital Goods',
    'commercial & professional services': 'Commercial & Professional Services',
    'commercial and professional services': 'Commercial & Professional Services',
    'consumer durables & apparel': 'Consumer Durables & Apparel',
    'consumer durables and apparel': 'Consumer Durables & Apparel',
    'consumer finance': 'Diversified Financials',
    'consumer services': 'Consumer Services',
    'diversified financial': 'Diversified Financials',
    'diversified financial services': 'Diversified Financials',
    'diversified financials': 'Diversified Financials',
    'energy': 'Energy',
    'power and energy': 'Energy',
    'food & staples retailing': 'Food & Staples Retailing',
    'food and staples retailing': 'Food & Staples Retailing',
    'food beverage & tobacco': 'Food, Beverage & Tobacco',
    'food beverage and tobacco': 'Food, Beverage & Tobacco',
    'food, beverage & tobacco': 'Food, Beverage & Tobacco',
    'health care equipment & services': 'Health Care Equipment & Services',
    'healthcare equipment & services': 'Health Care Equipment & Services',
    'health care equipment and services': 'Health Care Equipment & Services',
    'household & personal products': 'Household & Personal Products',
    'household and personal products': 'Household & Personal Products',
    'independent power producers & energy traders': 'Utilities',
    'industrials': 'Industrials',
    'insurance': 'Insurance',
    'property & casualty insurance': 'Insurance',
    'multi-line insurance': 'Insurance',
    'multi line insurance': 'Insurance',
    'investment banking & brokerage': 'Diversified Financials',
    'listed equity': 'Unclassified',
    'materials': 'Materials',
    'real estate': 'Real Estate Management & Development',
    'real estate development': 'Real Estate Management & Development',
    'real estate management & development': 'Real Estate Management & Development',
    'real estate management and development': 'Real Estate Management & Development',
    'retailing': 'Retailing',
    'services': 'Services',
    'application software': 'Software & Services',
    'software & services': 'Software & Services',
    'telecommunication services': 'Telecommunication Services',
    'trading': 'Trading',
    'transportation': 'Transportation',
    'unknown': 'Unclassified',
    'utilities': 'Utilities',
}


def is_common_company(symbol: str) -> bool:
    return bool(COMMON_SHARE_RE.search((symbol or '').strip()))


def normalize_sector(raw_sector: Optional[str]) -> str:
    if not raw_sector:
        return 'Unclassified'
    cleaned = raw_sector.strip()
    cleaned = _CODE_PREFIX_RE.sub('', cleaned)
    cleaned = _CODE_SUFFIX_RE.sub('', cleaned)
    cleaned = _LEAD_PUNCT_RE.sub('', cleaned)
    cleaned = _TRAIL_PUNCT_RE.sub('', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    if not cleaned:
        return 'Unclassified'

    key_exact = cleaned.lower()
    if key_exact in CANONICAL_SECTOR_MAP:
        return CANONICAL_SECTOR_MAP[key_exact]

    key_punct = re.sub(r'\s*,\s*', ' ', key_exact)
    key_punct = re.sub(r'\s+', ' ', key_punct).strip()
    if key_punct in CANONICAL_SECTOR_MAP:
        return CANONICAL_SECTOR_MAP[key_punct]

    key_amp = key_punct.replace('&', ' and ')
    key_amp = re.sub(r'\s+', ' ', key_amp).strip()
    if key_amp in CANONICAL_SECTOR_MAP:
        return CANONICAL_SECTOR_MAP[key_amp]

    return cleaned.title() if cleaned.isupper() else cleaned


def summarize_canonical_sectors(companies: Sequence[CompanyRecord]) -> List[Dict[str, Any]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for comp in companies:
        if not is_common_company(comp.symbol):
            continue
        canon = normalize_sector(comp.sector)
        entry = groups.setdefault(
            canon,
            {'name': canon, 'company_count': 0, 'raw_sectors': set(), 'symbols': []},
        )
        entry['company_count'] += 1
        if comp.sector:
            entry['raw_sectors'].add(comp.sector)
        entry['symbols'].append(comp.symbol)

    out = [
        {
            'name': g['name'],
            'company_count': g['company_count'],
            'raw_sectors': sorted(g['raw_sectors']),
            'symbols': sorted(g['symbols']),
        }
        for g in groups.values()
    ]
    out.sort(key=lambda item: (-item['company_count'], item['name']))
    return out


def expand_scope_to_companies(
    companies: Sequence[CompanyRecord],
    *,
    who_mode: str,
    symbols: Sequence[str] = (),
    sectors: Sequence[str] = (),
) -> List[CompanyRecord]:
    common = [c for c in companies if is_common_company(c.symbol)]
    if who_mode == 'all':
        picked = list(common)
    elif who_mode == 'spsl20':
        picked = [c for c in common if int(c.is_sp_sl20 or 0) == 1]
    elif who_mode == 'sectors':
        target_sectors = {normalize_sector(s) for s in sectors if s and s.strip()}
        picked = [c for c in common if normalize_sector(c.sector) in target_sectors]
    elif who_mode == 'companies':
        target_syms = {s.strip().upper() for s in symbols if s and s.strip()}
        picked = [c for c in common if c.symbol.upper() in target_syms]
    else:
        picked = []

    picked.sort(key=lambda c: (-(int(c.is_sp_sl20 or 0)), -(c.market_cap or 0.0), c.symbol))
    return picked
