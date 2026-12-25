import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from rapidfuzz import fuzz

SLFRS_SYNONYM_LIBRARY: Dict[str, Dict[str, Any]] = {
    'revenue': {
        'statement': 'comprehensive_income',
        'aliases': [
            'revenue',
            'group revenue',
            'net revenue',
            'revenue/ income',
            'revenue / income',
            'other operating revenue',
            'turnover',
            'gross revenue',
            'revenue from contracts with customers',
            'revenue from contracts with',
            'total revenue',
            'sales revenue',
            'investment income',
            'dividend income',
            'total operating income',
            'net gain on financial assets',
            'operating income',
            'insurance revenue',
            'gross written premiums',
            'gross written premium',
            'gross written premium (gwp)',
            'net earned premiums',
            'net earned premium',
        ],
    },
    'net_interest_income': {
        'statement': 'comprehensive_income',
        'aliases': [
            'net interest income',
            'gross income',
            'net interest and dividend income',
        ],
    },
    'cost_of_sales': {
        'statement': 'comprehensive_income',
        'aliases': [
            'cost of sales',
            'cost of services',
            'cost of goods sold',
            'direct costs',
        ],
    },
    'gross_profit': {
        'statement': 'comprehensive_income',
        'aliases': [
            'gross profit',
            'gross profit for the period',
            'gross profit for the year',
        ],
    },
    'administrative_expenses': {
        'statement': 'comprehensive_income',
        'aliases': [
            'administrative expenses',
            'admin expenses',
            'administration expenses',
            'general and administrative expenses',
        ],
    },
    'distribution_expenses': {
        'statement': 'comprehensive_income',
        'aliases': [
            'distribution expenses',
            'distribution costs',
            'selling and distribution expenses',
            'selling and distribution costs',
            'selling and distribution',
        ],
    },
    'finance_income': {
        'statement': 'comprehensive_income',
        'aliases': [
            'finance income',
            'interest income',
        ],
    },
    'interest_expense': {
        'statement': 'comprehensive_income',
        'aliases': [
            'finance costs',
            'finance cost',
            'finance expenses',
            'interest expense',
            'interest expenses',
        ],
    },
    'operating_profit': {
        'statement': 'comprehensive_income',
        'aliases': [
            'operating profit',
            'total operating profit',
            'results from operating activities',
            'profit from operating activities',
            'profit from operations',
            'operating profit before share of profit of equity accounted investees',
            'profit before finance cost',
            'profit before finance costs',
        ],
    },
    'profit_before_tax': {
        'statement': 'comprehensive_income',
        'aliases': [
            'profit before tax',
            'profit before taxation',
            'profit before income tax',
            'profit/(loss) before taxation',
            'profit/(loss) before tax',
            'profit or loss before tax',
        ],
    },
    'income_tax_expense': {
        'statement': 'comprehensive_income',
        'aliases': [
            'income tax expense',
            'income tax expense charge reversal',
            'income tax expense (charge)/reversal',
            'income tax (expense)/reversal',
            'income tax credits expenses',
            'income tax credits / (expenses)',
            'taxation',
            'income tax',
            'tax expense',
        ],
    },
    'profit_for_period': {
        'statement': 'comprehensive_income',
        'aliases': [
            'profit for the period',
            'profit for the quarter',
            'profit / (loss) for the quarter',
            'profit for the year',
            'net profit',
            'profit/(loss) for the period',
            'profit / (loss) for the period',
            'profit/(loss) for the year',
            'profit / (loss) for the year',
            'profit/(loss) for the year/period',
            'profit /(loss) for the year/period',
            'profit/(loss) after tax',
            'profit after tax',
            'profit after taxation',
            'loss for the period',
            'loss for the year',
            'net profit for',
            'profit for the period from continuing operations',
            'profit after income taxation',
        ],
    },
    'profit_attributable_owners': {
        'statement': 'comprehensive_income',
        'aliases': [
            'profit attributable to owners of the parent',
            'profit attributable to equity holders of the company',
            'profit attributable to equity holders of the parent',
            'equity holders of the parent',
            'owners of the parent',
            'equity holders of the company',
        ],
    },
    'non_controlling_interests': {
        'statement': 'comprehensive_income',
        'aliases': [
            'non-controlling interests',
            'non controlling interests',
            'minority interest',
            'minority interests',
            'profit attributable to non-controlling interests',
        ],
    },
    'eps_basic': {
        'statement': 'comprehensive_income',
        'aliases': [
            'basic eps',
            'basic earnings per share',
            'basic earnings per ordinary share for the period',
            'earnings / (loss) per ordinary share',
            'earnings per share on profit basic earning per share',
            'earning per share basic profit loss for the period attributable to',
            'earning per share basic profit for the period attributable to',
            'earnings per share',
            'basic diluted loss per share',
            'basic and diluted earnings per share',
            'per share basic diluted',
            'basic loss per share',
            'loss per share',
            'weighted average earnings per share',
            'basic rupees per share',
            'earnings per share basic diluted earnings per share',
            'earnings per share from continuing operations',
            'basic profit per share rs',
            'loss per share - basic diluted',
            'loss per share for the period',
            'earnings per share - lkr',
            'earnings / (loss) per share - lkr',
            'earnings/ (loss) per share (rs',
            'earnings / (deficit) per share (rs.)',
            'basic loss per ordinary share - (rs)',
            'basic profit/ (loss) per share - basic (rs.)',
            'basic/diluted earnings/(loss) per share (eps',
            'basic earnings / (loss) per share',
            'basic earnings per share (lkr',
            'earnings per share diluted and basic earnings per ordinary',
        ],
    },
    'total_assets': {
        'statement': 'financial_position',
        'aliases': ['total assets'],
    },
    'current_assets': {
        'statement': 'financial_position',
        'aliases': ['total current assets', 'current assets'],
    },
    'non_current_assets': {
        'statement': 'financial_position',
        'aliases': ['total non-current assets', 'non-current assets', 'non current assets'],
    },
    'total_equity': {
        'statement': 'financial_position',
        'aliases': [
            'total equity',
            'shareholders funds',
            'total shareholders equity',
            "total shareholders' funds",
            'total shareholders funds',
        ],
    },
    'stated_capital': {
        'statement': 'financial_position',
        'aliases': ['stated capital', 'share capital'],
    },
    'retained_earnings': {
        'statement': 'financial_position',
        'aliases': [
            'retained earnings',
            'retained profit',
            'retained profits',
            'revenue reserves',
            'revenue reserve',
            'accumulated profit',
            'accumulated profits',
            'accumulated losses',
            'accumulated loss',
            'accumulated profit loss',
            'unappropriated profit',
        ],
    },
    'equity_attributable_to_parent': {
        'statement': 'financial_position',
        'aliases': [
            'total equity attributable to equity holders of the company',
            'total equity attributable to equity holders of the parent',
            'equity attributable to equity holders of the company',
            'equity attributable to equity holders of the parent',
            'equity attributable to owners of the parent',
            'equity attributable to owners of the company',
        ],
    },
    'inventories': {
        'statement': 'financial_position',
        'aliases': ['inventories', 'inventory', 'stocks'],
    },
    'trade_receivables': {
        'statement': 'financial_position',
        'aliases': ['trade and other receivables', 'trade receivables'],
    },
    'total_liabilities': {
        'statement': 'financial_position',
        'aliases': ['total liabilities'],
    },
    'current_liabilities': {
        'statement': 'financial_position',
        'aliases': ['total current liabilities', 'current liabilities'],
    },
    'non_current_liabilities': {
        'statement': 'financial_position',
        'aliases': ['total non-current liabilities', 'non-current liabilities', 'non current liabilities'],
    },
    'balance_sheet_cash': {
        'statement': 'financial_position',
        'aliases': ['cash and cash equivalents', 'cash and bank balances', 'cash and short term funds'],
    },
    'non_current_borrowings': {
        'statement': 'financial_position',
        'aliases': [
            'non-current borrowings',
            'long term borrowings',
            'interest bearing borrowings',
            'interest-bearing borrowings',
            'interest bearing borrowings - due after one year',
            'interest bearing loans and borrowings',
            'interest-bearing loans and borrowings',
            'loans and borrowings',
            'lease liability - due after one year',
        ],
    },
    'current_borrowings': {
        'statement': 'financial_position',
        'aliases': [
            'current borrowings',
            'short term borrowings',
            'interest bearing borrowings - due within one year',
            'bank overdrafts',
            'bank overdraft',
            'lease liability - due within one year',
        ],
    },
    'operating_cash_flow': {
        'statement': 'cash_flows',
        'aliases': [
            'operating cash flow',
            'net cash generated from operating activities',
            'net cash flows from operating activities',
            'net cash from operating activities',
            'net cash flow from operating activities',
            'net cash and cash equivalent from/(utilized in) operating activities',
            'net cash and cash equivalents from/(utilized in) operating activities',
            'net cash from/(used in) operating activities',
            'net cash from/ (used in) operating activities',
            'net cash flow from/(used in) operating activities',
            'net cash flow from / (used in) operating activities',
            'net cash flows from / (used in) operating activities',
            'net cash from used in operating activities',
            'net cash flow from used in operating activities',
        ],
    },
    'depreciation_amortization': {
        'statement': 'cash_flows',
        'aliases': [
            'depreciation',
            'depreciation of property plant and equipment',
            'depreciation and amortisation',
            'depreciation and amortization',
            'depreciation amortisation',
            'amortisation of intangible assets',
            'amortization of intangible assets',
            'amortisation of right of use assets',
            'amortization of right of use assets',
        ],
    },
    'dividends_paid': {
        'statement': 'cash_flows',
        'aliases': [
            'dividend paid',
            'dividends paid',
            'ordinary dividends paid',
            'dividends paid to equity holders',
            'dividends paid to equity holders of the bank',
            'dividends paid to shareholders',
            'interim and final dividends paid',
            'dividend paid to owners of the parent',
            'dividend paid to shareholders of the parent company',
            'dividends paid to shareholders of the parent',
            'dividend paid to equity holders of the parent',
            'dividend paid to equity holders of parent / company',
            'equity dividend on ordinary shares declared and paid during the quarter',
            'final dividend paid',
            'interim dividend paid',
            'interim dividend',
            'proposed dividend',
            'cash dividend paid (gross)',
            'cash dividends paid',
            'gross dividend paid',
        ],
    },
    'dividends_per_share': {
        'statement': 'comprehensive_income',
        'aliases': [
            'total dividends per share (rs)',
            'total dividends per share',
            'total dividend per share (rs)',
            'total dividend per share',
            'cash dividends per share (rs)',
            'cash dividends per share',
            'cash dividend per share (rs)',
            'cash dividend per share',
            'dividend per share (lkr)',
            'dividend per share (dps) (rs.)',
            'dividend per share (dps)',
            'dividend per share (rs)',
            'dividend per share ( rs',
            'dividends paid (per share in rupees',
            'dividends per share',
            'dividend per share',
            'dps',
        ],
    },
    'npl_ratio': {
        'statement': 'highlights',
        'aliases': [
            'impaired loans (stage 3) ratio (%)',
            'impaired loans (stage 3) ratio',
            'net impaired loans (stage 3) ratio (%)',
            'net impaired loans (stage 3) ratio',
            'stage 3 ratio (gross)',
            'stage 3 loans ratio',
            'gross stage 3 ratio',
            'net stage 3 ratio',
            'stage 3 ratio',
            'impaired loans ratio',
            'non-performing loans ratio',
            'non-performing loan ratio',
            'gross npl ratio',
            'net npl ratio',
            'npl ratio',
        ],
    },
    'capital_adequacy_ratio': {
        'statement': 'highlights',
        'aliases': [
            'total capital ratio (%)',
            'total capital ratio (basel iii)',
            'total capital ratio (tier ii)',
            'total capital ratio',
            'capital adequacy ratio (bank)',
            'group total capital adequacy ratio',
            'total capital adequacy ratio',
            'total capital adequacy',
            'capital adequacy ratio',
            'core capital ratio (tier i)',
            'core capital ratio',
            'tier 1 capital ratio',
            'tier 1 ratio',
            'tier i ratio',
        ],
    },
    'fair_value_gains': {
        'statement': 'comprehensive_income',
        'aliases': [
            'fair value gain on investment properties',
            'fair value of investment properties',
            'change in fair value of investment property',
            'change in fair value of investment properties',
            'net gains arising from changes in fair value of investment properties',
            'gain on change in fair value of biological assets',
            'change in fair value of biological assets',
            'fair value gain on biological assets',
            'gain arising from changes in fair value of biological assets',
        ],
    },
    'impairment_charges': {
        'statement': 'comprehensive_income',
        'aliases': [
            'impairment charges',
            'impairment charges on loans and receivables',
            'impairment charges on loans and advances',
            'impairment for loans and other losses',
            'credit loss expense',
            'impairment charge for loans and other losses',
            'impairment charge reversal on loans and advances',
        ],
    },
    'capex': {
        'statement': 'cash_flows',
        'aliases': [
            'capital expenditure',
            'purchase of property plant and equipment',
            'acquisition of property plant and equipment',
            'additions to property plant and equipment',
        ],
    },
}

_SECTION_BANNER_LABELS = {
    'assets',
    'non current assets',
    'current assets',
    'equity',
    'equity liabilities',
    'equity and liabilities',
    'liabilities',
    'non current liabilities',
    'current liabilities',
    'income statement',
    'statement of profit or loss',
    'statement of comprehensive income',
    'statement of financial position',
    'statement of cash flows',
    'cash flows from operating activities',
    'cash flows from investing activities',
    'cash flows from financing activities',
    'other comprehensive income',
    'total comprehensive income',
    'total comprehensive income for the period',
    'total comprehensive income for the year',
    'notes to the financial statements',
    'attributable to',
    'operating activities',
    'investing activities',
    'financing activities',
}


CORE_INDICATOR_FIELDS = frozenset({
    'revenue',
    'net_interest_income',
    'gross_profit',
    'operating_profit',
    'profit_before_tax',
    'income_tax_expense',
    'profit_for_period',
    'profit_attributable_owners',
    'eps_basic',
    'total_assets',
    'current_assets',
    'non_current_assets',
    'total_equity',
    'stated_capital',
    'retained_earnings',
    'total_liabilities',
    'current_liabilities',
    'non_current_liabilities',
    'balance_sheet_cash',
    'non_current_borrowings',
    'current_borrowings',
    'operating_cash_flow',
    'capex',
})

_NON_CORE_INTERMEDIATE_LABELS = {
    'other operating income',
    'intangible assets',
    'gain on bargain purchase',
    'net fee and commission income',
    'investment in equity accounted investee',
    'investment in equity accounted investees',
    'other gains losses',
    'share of profit of equity accounted investees',
    'share of profit of investment in associates',
    'share of profit from associates',
    'net change in fair value through profit or loss financial assets',
    'net change in fair value of financial assets at fair value through profit or loss',
    'business promotion expenses',
    'spare parts sales',
    'interest paid to government and other on lease',
    'deferred tax asset',
    'deferred tax assets',
    'deferred tax liability',
    'deferred tax liabilities',
    'property plant and equipment',
    'property plant equipment',
    'held to maturity financial assets',
    'other income and gains',
    'other operating expenses',
    'less personnel expenses',
    'personnel expenses',
    'operating expenses personnel costs',
    'personnel costs',
    'tax liability',
    'trade and other payables',
    'other income',
    'interest paid',
    'income tax paid',
    'interest received',
    'operating profit before working capital changes',
    'investment property',
    'cash generated from operations',
    'gratuity paid',
    'right-of-use assets',
    'right of use assets',
    'investments in subsidiaries',
    'revaluation reserve',
    'income tax payable',
    'retirement benefit obligations',
    'amounts due from related parties',
    # Bucket 3 schedule lines (zero ratio/score dependency)
    'net assets per share',
    'right of use asset',
    'other reserves',
    'other components of equity',
    'other assets',
    'other liabilities',
    'other current financial assets',
    'derivative financial instruments',
    'retirement benefit obligation',
    'employee benefits',
    'provision for gratuity',
    'amounts due to related parties',
    'investment properties',
    'investment in subsidiaries',
    'trade other payables',
    'other expenses',
    'total',
    'balances',
    'net',
    'pvt',
    'debt equity',
    'debt to equity',
    'gearing ratio',
    'public shareholders',
    'float adjusted market capitalization',
    'float-adjusted market capitalization',
    'float adjusted market capitalisation',
    'lowest share price',
    'highest share price',
    'market price per share',
    'core capital adequacy ratio',
}

_MONTH_NAMES = frozenset({
    'january', 'february', 'march', 'april', 'may', 'june',
    'july', 'august', 'september', 'october', 'november', 'december',
})

_SPACED_OCR_RE = re.compile(r'(?:\b[A-Za-z]\s+){4,}[A-Za-z]\b')
_PERSON_PREFIX_RE = re.compile(r'^(?:mr|mrs|ms|miss|dr|prof|eng|rev)\.\s+[a-z]', re.I)
_MULTI_SENTENCE_RE = re.compile(r'(?<!\bRs)(?<!\bNo)(?<!\bMr)(?<!\bDr)(?<!\bMs)\.\s+[A-Z]')

_CASH_FLOW_RECON_NOISE_LABELS = frozenset({
    'profit before tax',
    'profit before taxation',
    'interest expense',
    'interest expenses',
    'finance cost',
    'finance costs',
    'interest income',
    'interest paid',
    'interest received',
    'dividend income',
    'finance income',
    'tax paid',
    'income tax paid',
    'gratuity paid',
    'finance cost paid',
    'finance income received',
    'dividend received',
    'operating profit before working capital changes',
    'cash generated from operations',
    'trade and other payables',
    'other income',
    'investments in subsidiaries',
    'proceeds from sale of property plant and equipment',
    'acquisition of intangible assets',
    'purchase of intangible assets',
})


def normalize_slfrs_label(text: str) -> str:
    s = unicodedata.normalize('NFKC', text).lower().strip()
    s = s.lstrip('-–—• ')
    s = s.rstrip('* ')
    s = re.sub(r'^(?:less|add)\s*:\s*', '', s)
    s = re.sub(r'\(\s*note[-:\s]*\d+(?:\.\d+)?\s*\)', '', s)
    s = re.sub(r'^\s*(?:(?:\(\s*)?(?:note\s*\d+|\d{1,3}[.)]?)(?:\s*\))?)\s+', '', s)
    s = re.sub(r'\s+(?:(?:\(\s*)?(?:note\s*\d+|\d{1,3})(?:\s*\))?)\s*$', '', s)
    s = re.sub(r'(?:\s*\((?:[a-z]{1,2}|i{1,3}|iv)\))+\s*$', '', s)
    s = re.sub(r'\(\s*loss\s*\)\s*/\s*', '', s)
    s = re.sub(r'/\s*\(\s*loss\s*\)', '', s)
    s = re.sub(r'\(\s*(?:in\s+)?(?:rs\.?|lkr|rupees)\s*\)', '', s)
    s = re.sub(r'(?:\s*[-–—]?\s*(?:\(\s*(?:group|company)\s*\)|(?:group|company)))\s*$', '', s)
    s = re.sub(r'[^a-z0-9\s\-]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'^(?:equity\s+(?:(?:and|&)\s+)?liabilities(?:\s+equity)?)\s+', '', s)
    s = re.sub(r'^cash\s+flows?\s+from\s+(?:used\s+in\s+)?(?:operating|investing|financing)\s+activities\s+', '', s)
    s = re.sub(r'^(?:total\s+comprehensive\s+income|net\s+of\s+tax|earnings\s+deficit\s+per\s+share)\s+', '', s)
    return s.strip()


def is_non_review_noise_label(
    label: str,
    section: Optional[str] = None,
    statement_type: Optional[str] = None,
) -> bool:
    raw = (label or '').strip()
    if not raw:
        return True
    if raw.endswith(':'):
        return True
    # Prose / note paragraphs (>105 chars, >=14 words, or multi-sentence)
    if len(raw) > 105 or len(raw.split()) >= 14 or _MULTI_SENTENCE_RE.search(raw):
        return True
    # Mangled OCR spaced-letter junk (e.g. "T O T A L A S S")
    if _SPACED_OCR_RE.search(raw):
        return True
    # Person-name headers (e.g. "Mr. A. B. Perera")
    if _PERSON_PREFIX_RE.match(raw):
        return True
    raw_lower = raw.lower()
    if any(k in raw_lower for k in (
        'debt/equity',
        'gearing ratio',
        'public shareholders',
        'float-adjusted market cap',
        'float adjusted market cap',
        'lowest share price',
        'highest share price',
        'market price per share',
        'core capital adequacy ratio',
    )):
        return True
    if raw_lower in ('(pvt)', 'pvt', 'balances', 'net', 'total'):
        return True
    if 'diluted and basic' in raw_lower or 'basic and diluted' in raw_lower:
        return True
    if 'earnings per share' in raw_lower and ':' in raw_lower:
        return True
    # Exclude annualised/annualized EPS & DPS memo rows so they never overwrite standalone/TTM values
    if ('annualised' in raw_lower or 'annualized' in raw_lower) and any(
        k in raw_lower for k in ('earning', 'loss per share', 'eps', 'dividend per share', 'dps')
    ):
        return True
    norm = normalize_slfrs_label(raw)
    if not norm or len(norm) < 3:
        return True
    if norm.isdigit() or norm in _MONTH_NAMES:
        return True
    if norm in _SECTION_BANNER_LABELS or norm in _NON_CORE_INTERMEDIATE_LABELS:
        return True
    if statement_type == 'cash_flows' and (
        norm in _CASH_FLOW_RECON_NOISE_LABELS
        or norm.startswith('increase decrease in ')
    ):
        return True
    if statement_type == 'financial_position' and norm in ('non-controlling interests', 'non controlling interests', 'minority interest', 'minority interests'):
        return True
    sec_norm = (section or '').strip().lower()
    if sec_norm in ('oci', 'attributable_oci'):
        return True
    if ('other comprehensive income' in norm or 'reclassification adjustment' in norm):
        return True
    if (
        ('total comprehensive' in raw_lower or 'other comprehensive' in raw_lower or 'comprehensive expense' in raw_lower or 'comprehensive loss' in raw_lower)
        and not any(k in raw_lower for k in ('profit for the year', 'profit for the period', 'revenue'))
    ):
        return True
    if norm.startswith('items that will not be reclassified') or norm.startswith('items that may be reclassified'):
        return True
    if norm.startswith('total comprehensive income'):
        return True
    return False


def get_slfrs_aliases_for_field(field_name: str) -> List[str]:
    entry = SLFRS_SYNONYM_LIBRARY.get(field_name)
    return list(entry.get('aliases', [])) if entry else []


def detect_parent_nci_ambiguity(norm_label: str) -> bool:
    has_parent = any(k in norm_label for k in ('owners of the parent', 'equity holders', 'parent'))
    has_nci = any(k in norm_label for k in ('non controlling', 'non-controlling', 'minority'))
    return has_parent and has_nci


def match_slfrs_candidate(
    row_label: str,
    statement_type: str,
    fields_spec: Dict[str, Any],
    *,
    is_contradictory_fn: Any,
    threshold: float = 0.88,
    ambiguity_margin: float = 0.05,
) -> Dict[str, Any]:
    norm = normalize_slfrs_label(row_label)
    if not norm:
        return {'matched_field': None, 'confidence': 0.0, 'reason': 'low_confidence', 'candidates': []}

    scored: List[Tuple[float, str]] = []
    seen_fields: set[str] = set()
    candidate_pool: Dict[str, Tuple[str, List[str]]] = {}

    for fname, spec in fields_spec.items():
        if str(spec.get('statement') or '') != statement_type:
            continue
        merged_aliases = list(dict.fromkeys([str(a) for a in (spec.get('aliases') or [])] + get_slfrs_aliases_for_field(fname)))
        candidate_pool[fname] = (statement_type, merged_aliases)

    for fname, entry in SLFRS_SYNONYM_LIBRARY.items():
        if str(entry.get('statement') or '') == statement_type and fname not in candidate_pool:
            candidate_pool[fname] = (statement_type, list(entry.get('aliases', [])))

    label_is_non = 'non-current' in row_label.lower() or 'non current' in norm
    for fname, (_, aliases) in candidate_pool.items():
        if fname in seen_fields:
            continue
        seen_fields.add(fname)
        if is_contradictory_fn(norm, fname):
            continue
        best = 0.0
        for al in aliases:
            norm_al = normalize_slfrs_label(al)
            if not norm_al:
                continue
            alias_is_non = 'non-current' in al.lower() or 'non current' in norm_al
            if label_is_non != alias_is_non:
                continue
            if norm == norm_al:
                best = 1.0
                break
            sim = max(
                float(fuzz.ratio(norm, norm_al)),
                float(fuzz.token_sort_ratio(norm, norm_al)),
            ) / 100.0
            if sim > best:
                best = sim
        if best > 0.0:
            scored.append((round(best, 4), fname))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_candidates = [{'field_name': f, 'score': round(s * 100.0, 1)} for s, f in scored[:3] if s >= 0.45]

    if not scored:
        return {'matched_field': None, 'confidence': 0.0, 'reason': 'low_confidence', 'candidates': []}

    top_score, top_field = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0

    if detect_parent_nci_ambiguity(norm):
        return {
            'matched_field': None,
            'confidence': top_score,
            'reason': 'ambiguous_match',
            'candidates': top_candidates,
        }

    if top_score < threshold:
        return {
            'matched_field': None,
            'confidence': top_score,
            'reason': 'low_confidence',
            'candidates': top_candidates,
        }

    if top_score < 0.98 and (top_score - second_score) < ambiguity_margin:
        return {
            'matched_field': None,
            'confidence': top_score,
            'reason': 'ambiguous_match',
            'candidates': top_candidates,
        }

    return {
        'matched_field': top_field,
        'confidence': top_score,
        'reason': None,
        'candidates': top_candidates,
    }
