import base64
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
import pymupdf
import requests
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..db.reports import list_reports_by_symbol
from .key_pool import (
    PROVIDER_MIN_INTERVAL_SEC,
    _in_use_guard,
    _last_key_request_mono,
    acquire_key_slot,
    extract_token_usage,
    get_ai_control_settings,
    get_pool_availability,
    get_soonest_cooldown_info,
    is_rpm_rate_limit_error,
    model_supports_vision,
    record_key_error,
    record_key_success,
    rotate_key_to_next_free_model,
    select_ordered_key_model_slots,
    select_ordered_keys,
)

_tok_tl = threading.local()


def _pop_token_split() -> Tuple[int, int]:
    vals = getattr(_tok_tl, 'split', (0, 0))
    _tok_tl.split = (0, 0)
    return int(vals[0]), int(vals[1])


def _sleep_with_stop(seconds: float, stop_event: Optional[threading.Event]) -> bool:
    """Sleep interruptibly; return True immediately when ``stop_event`` is set."""
    wait_s = float(seconds or 0.0)
    if wait_s <= 0:
        return bool(stop_event is not None and stop_event.is_set())
    if stop_event is not None:
        return bool(stop_event.wait(wait_s))
    time.sleep(wait_s)
    return False


def _wait_for_key_gap_interruptible(
    key_id: int,
    provider: str,
    stop_event: Optional[threading.Event],
) -> bool:
    """Honor per-key minimum pacing gap interruptibly before entering ``acquire_key_slot``."""
    min_gap = PROVIDER_MIN_INTERVAL_SEC.get((provider or '').lower(), 0.0)
    if min_gap <= 0:
        return bool(stop_event is not None and stop_event.is_set())
    with _in_use_guard:
        last_mono = _last_key_request_mono.get(key_id)
    if last_mono is None:
        return bool(stop_event is not None and stop_event.is_set())
    rem = min_gap - (time.monotonic() - last_mono)
    if rem > 0:
        return _sleep_with_stop(rem, stop_event)
    return bool(stop_event is not None and stop_event.is_set())
from .locate import locate_statements

TIER3_FIELD_NAMES = (
    'revenue',
    'cost_of_sales',
    'gross_profit',
    'ebit',
    'profit_before_tax',
    'interest_expense',
    'finance_income',
    'income_tax_expense',
    'net_profit',
    'profit_attributable_to_parent',
    'eps_basic',
    'eps_diluted',
    'net_interest_income',
    'impairment_charges',
    'fair_value_gains',
    'total_assets',
    'current_assets',
    'cash_at_end',
    'inventories',
    'trade_receivables',
    'total_equity',
    'equity_attributable_to_parent',
    'non_controlling_interest',
    'retained_earnings',
    'stated_capital',
    'total_liabilities',
    'current_liabilities',
    'non_current_liabilities',
    'short_term_debt',
    'long_term_debt',
    'lease_liabilities',
    'total_debt',
    'operating_cash_flow',
    'capex',
    'depreciation_amortization',
    'investing_cash_flow',
    'financing_cash_flow',
    'dividends_paid',
    'dividends_per_share',
    'shares_outstanding',
    'npl_ratio',
    'capital_adequacy_ratio',
)

GEMINI_MODELS = ('gemini-3.1-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemma-3-27b-it')
GROQ_MODELS = ('openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3.8-27b')
OPENROUTER_MODELS = (
    'openrouter/free',
    'google/gemma-4-31b-it:free',
    'google/gemma-4-26b-a4b-it:free',
    'nvidia/nemotron-3-ultra-550b-a55b:free',
    'z-ai/glm-5.3:free',
)


_PLACEHOLDER_STRS = {'', '-', '–', '—', '--', 'nil', 'n/a', 'na', 'none', 'null'}


def is_placeholder_str(val: Any) -> bool:
    if val is None:
        return True
    return str(val).strip().lower() in _PLACEHOLDER_STRS


class Tier3ExtractedField(BaseModel):
    model_config = ConfigDict(extra='ignore')
    value: Optional[float] = None
    raw_verbatim: Optional[str] = None
    label_verbatim: Optional[str] = None
    page: Optional[int] = None

    @model_validator(mode='before')
    @classmethod
    def _normalize_field(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        raw_val = out.get('value')
        if is_placeholder_str(raw_val):
            out['value'] = None
        for skey in ('raw_verbatim', 'label_verbatim'):
            v = out.get(skey)
            if skey == 'raw_verbatim' and is_placeholder_str(v) and out.get('value') is None:
                out[skey] = None
            else:
                out[skey] = None if v is None else (str(v).strip() or None)
        p_raw = out.get('page')
        if p_raw is None or str(p_raw).strip() == '':
            out['page'] = None
        else:
            try:
                out['page'] = int(float(str(p_raw).strip()))
            except Exception:
                out['page'] = None
        return out


class Tier3ExtractionPayload(BaseModel):
    model_config = ConfigDict(extra='ignore')
    reporting_level: Literal['Group', 'Company'] = 'Group'
    unit_multiplier: Literal[1, 1000, 1000000] = 1000
    period_months: Literal[3, 6, 9, 12] = 3
    cf_months: Optional[Literal[3, 6, 9, 12]] = None
    statement_pages: Dict[str, Optional[int]] = Field(default_factory=dict)
    fields: Dict[str, Tier3ExtractedField] = Field(default_factory=dict)
    validation_warnings: List[str] = Field(default_factory=list)

    @model_validator(mode='before')
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        warnings: List[str] = list(out.get('validation_warnings') or [])

        rl_raw = str(out.get('reporting_level') or '').strip().lower()
        if 'company' in rl_raw or 'standalone' in rl_raw or 'bank' in rl_raw or 'parent' in rl_raw or 'entity' in rl_raw:
            out['reporting_level'] = 'Company'
        elif 'group' in rl_raw or 'consolidat' in rl_raw or not rl_raw:
            out['reporting_level'] = 'Group'
        else:
            warnings.append(f'reporting_level_unrecognized:{rl_raw}')
            out['reporting_level'] = 'Group'

        um_raw = out.get('unit_multiplier')
        um_str = str(um_raw if um_raw is not None else '').strip().lower().replace(',', '').replace(' ', '')
        if um_str in ('1000000', '1000000.0', 'mn', 'million', 'millions') or 'mn' in um_str:
            out['unit_multiplier'] = 1000000
        elif um_str in ('1000', '1000.0', '000', "'000", 'thousand', 'thousands') or '000' == um_str:
            out['unit_multiplier'] = 1000
        elif um_str in ('1', '1.0', ''):
            out['unit_multiplier'] = 1
        else:
            parsed_um: Optional[int] = None
            try:
                num = int(float(um_str))
                if num in (1, 1000, 1000000):
                    parsed_um = num
            except (TypeError, ValueError):
                parsed_um = None
            if parsed_um is not None:
                out['unit_multiplier'] = parsed_um
            else:
                warnings.append(f'unit_multiplier_unrecognized:{um_raw!r}')
                out['unit_multiplier'] = 1

        pm_raw = out.get('period_months')
        pm: Optional[int] = None
        if pm_raw is not None and str(pm_raw).strip() != '':
            try:
                candidate = int(float(str(pm_raw).strip()))
                if candidate in (3, 6, 9, 12):
                    pm = candidate
            except (TypeError, ValueError):
                pm = None
        if pm is None:
            if pm_raw is not None and str(pm_raw).strip() != '':
                warnings.append(f'period_months_invalid:{pm_raw!r}')
            pm = 3
        out['period_months'] = pm

        cm_raw = out.get('cf_months')
        cm: Optional[int] = None
        if cm_raw is not None and str(cm_raw).strip() != '':
            try:
                candidate_cm = int(float(str(cm_raw).strip()))
                if candidate_cm in (3, 6, 9, 12):
                    cm = candidate_cm
            except (TypeError, ValueError):
                cm = None
        if cm is None:
            if cm_raw is not None and str(cm_raw).strip() != '':
                warnings.append(f'cf_months_invalid:{cm_raw!r}')
            out['cf_months'] = pm
        else:
            out['cf_months'] = cm

        out['validation_warnings'] = warnings

        raw_fields = out.get('fields')
        if isinstance(raw_fields, dict):
            cleaned_fields: Dict[str, Any] = {}
            for fk, fv in raw_fields.items():
                if fv is None:
                    continue
                if isinstance(fv, dict) and (fv.get('value') is None or is_placeholder_str(fv.get('value'))):
                    continue
                cleaned_fields[fk] = fv
            out['fields'] = cleaned_fields
        return out


def load_dotenv_keys() -> Dict[str, str]:
    merged = dict(os.environ)
    env_path = Path('.env')
    if env_path.exists():
        for raw in env_path.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in merged and v:
                merged[k] = v
    return merged


def get_available_providers() -> Dict[str, Any]:
    env = load_dotenv_keys()
    gemini_keys: List[str] = []
    if env.get('GEMINI_API_KEYS'):
        gemini_keys.extend([k.strip() for k in env['GEMINI_API_KEYS'].split(',') if k.strip()])
    if env.get('GEMINI_API_KEY') and env['GEMINI_API_KEY'].strip() not in gemini_keys:
        gemini_keys.append(env['GEMINI_API_KEY'].strip())
    groq_key = (env.get('GROQ_API_KEY') or '').strip()
    openrouter_key = (env.get('OPENROUTER_API_KEY') or '').strip()
    return {
        'gemini_keys': gemini_keys,
        'groq_key': groq_key,
        'openrouter_key': openrouter_key,
        'has_any': bool(gemini_keys or groq_key or openrouter_key),
    }


def _has_real_stmt_signature(txt_lower: str) -> bool:
    """True when a page is a real financial statement table (not TOC/highlights/prose)."""
    has_title = any(
        kw in txt_lower
        for kw in (
            'statement of profit or loss',
            'statement of comprehensive income',
            'income statement',
            'statement of financial position',
            'balance sheet',
            'statement of cash flow',
            'cash flow statement',
            'statement of cashflows',
        )
    )
    if not has_title:
        return False
    has_anchor = any(
        kw in txt_lower
        for kw in (
            'total assets',
            'total equity',
            'non-current assets',
            'operating activities',
            'net cash',
            'cash generated from',
            'profit before tax',
            'profit for the',
            'loss for the',
            'net interest income',
            'net financing income',
            'gross profit',
            'earnings per share',
            'loss per share',
        )
    )
    if not has_anchor:
        return False
    # Reject Table of Contents pages listing all statements with page numbers
    if re.search(r'\b(?:contents|table of contents)\b', txt_lower[:400]):
        return False
    # Reject multi-statement TOC sidebars with no actual numeric statement rows
    num_tokens = len(re.findall(r'\b\d{1,3}(?:,\d{3})+\b', txt_lower))
    if num_tokens < 4:
        return False
    return True


def _is_non_statement_trap_page(txt_lower: str) -> bool:
    """Identify TOC, highlights, chairman/MD review, board report, and multi-year summary pages."""
    head = '\n'.join((txt_lower or '').splitlines()[:10])
    if any(
        kw in head
        for kw in (
            'table of contents',
            'financial highlights',
            'performance highlights',
            'at a glance',
            'key performance indicators',
            'five year summary',
            'ten year summary',
            'five-year summary',
            'ten-year summary',
            'ratio summary',
            "chairman's",
            'chairman’s',
            "managing director's",
            'managing director’s',
            'annual report of the board',
        )
    ):
        return True
    if any(
        kw in txt_lower[:500]
        for kw in (
            'five year summary',
            'ten year summary',
            'five-year summary',
            'ten-year summary',
            'financial highlights',
            'at a glance',
        )
    ):
        return True
    return False


def _score_page_for_statements(txt_lower: str) -> int:
    if _is_highlights_page(txt_lower) or _is_non_statement_trap_page(txt_lower):
        return -12
    score = 0
    for kw in (
        'statement of profit or loss',
        'income statement',
        'statement of comprehensive income',
        'statement of financial position',
        'financial position',
        'balance sheet',
        'statement of cash flow',
        'cash flow statement',
        'statement of cashflows',
    ):
        if kw in txt_lower:
            score += 5
    for kw in ('revenue', 'total assets', 'total equity', 'operating activities', 'net cash generated from', 'net cash used in', 'earnings per share', 'loss per share', 'net financing income'):
        if kw in txt_lower:
            score += 2
    return score


def _is_highlights_page(txt_lower: str) -> bool:
    # Real financial statements frequently carry a bottom footnote like
    # "The notes to the Financial Statements from pages (32) to ... form an integral part"
    # which PDF text extraction can place near the top of the buffer.
    if _has_real_stmt_signature(txt_lower):
        return False
    head_lines = [ln.strip() for ln in (txt_lower or '').splitlines()[:10] if ln.strip()]
    head = '\n'.join(head_lines)
    if any(
        kw in txt_lower
        for kw in (
            'financial highlights',
            'performance highlights',
            'at a glance',
            'key performance indicators',
            'five year summary',
            'ten year summary',
            'five-year summary',
            'ten-year summary',
            'ratio summary',
        )
    ):
        return True
    if any(
        kw in head
        for kw in (
            'table of contents',
            "chairman's",
            'chairman’s',
            "managing director's",
            'managing director’s',
            'annual report of the board',
        )
    ):
        return True
    # Only treat "notes to the financial statements" as a notes page when it is a heading,
    # NOT inside boilerplate cross-reference prose ("the notes to the financial statements...").
    for ln in head_lines:
        if any(
            kw in ln
            for kw in ('explanatory notes', 'notes to the financial statements', 'notes to the interim', 'notes to the condensed')
        ):
            if not re.search(r'\b(?:the\s+notes\s+to|see\s+notes\s+to|refer\s+notes?\s+to|integral\s+part|from\s+pages?)\b', ln):
                return True
    return False


def _compact_statement_text(raw: str) -> str:
    lines: List[str] = []
    for ln in (raw or '').splitlines():
        s = re.sub(r'[ \t]+', ' ', ln).strip()
        if not s:
            continue
        low = s.lower()
        if len(s) < 60 and (
            low.startswith('company registration')
            or low.startswith('pv ')
            or low.startswith('pq ')
            or low.startswith('pb ')
            or re.fullmatch(r'page \d+(?: of \d+)?', low)
        ):
            continue
        lines.append(s)
    return '\n'.join(lines)


def _truncate_preserving_tail(text: str, max_chars: int, head_ratio: float = 0.55) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 40:
        return text[:max_chars]
    head_len = int(max_chars * head_ratio)
    tail_len = max(0, max_chars - head_len - 7)
    return f'{text[:head_len]}\n...\n{text[-tail_len:]}' if tail_len > 0 else text[:max_chars]


def _build_budgeted_text(
    ordered: List[int],
    inc_pages: List[int],
    bs_pages: List[int],
    cf_pages: List[int],
    page_texts: Dict[int, str],
    total_budget: int,
    inc_budget: int,
    bs_budget: int,
    cf_budget: int,
) -> str:
    combined_chunks: List[str] = []
    used_pages: set[int] = set()
    stmt_specs = (
        ('INCOME STATEMENT', inc_pages, inc_budget, 0.55),
        ('BALANCE SHEET', bs_pages, bs_budget, 0.70),
        ('CASH FLOW STATEMENT', cf_pages, cf_budget, 0.55),
    )
    for title, plist, grp_budget, head_r in stmt_specs:
        if not plist:
            continue
        grp_raw = '\n'.join(f'--- PAGE {p} ---\n{page_texts[p]}' for p in plist if page_texts.get(p))
        if grp_raw:
            combined_chunks.append(f'[{title}]\n{_truncate_preserving_tail(grp_raw, grp_budget, head_ratio=head_r)}')
            used_pages.update(plist)

    cur_len = sum(len(c) for c in combined_chunks)
    for pidx in sorted(ordered):
        if pidx in used_pages:
            continue
        rem = total_budget - cur_len
        if rem <= 250:
            break
        block = f'--- PAGE {pidx} ---\n{page_texts.get(pidx, "")}'
        clipped = _truncate_preserving_tail(block, rem, head_ratio=0.6)
        combined_chunks.append(clipped)
        cur_len += len(clipped)

    out = '\n\n'.join(combined_chunks)
    return out[:total_budget] if len(out) > total_budget else out


def _score_page_for_focus(txt_lower: str, focus_fields: Optional[List[str]] = None) -> int:
    score = 0
    focus = {f.lower() for f in (focus_fields or [])}
    if not focus:
        return _score_page_for_statements(txt_lower)
    if 'operating_cash_flow' in focus or 'capex' in focus or 'dividends_paid' in focus:
        for kw in ('statement of cash flows', 'cash flow statement', 'cash flows from operating activities', 'net cash generated from', 'net cash used in operating', 'dividends paid'):
            if kw in txt_lower:
                score += 6
    if 'eps_basic' in focus or 'eps_diluted' in focus or 'dividends_per_share' in focus:
        for kw in ('earnings per share', 'basic earnings per share', 'diluted earnings per share', 'dividend per share', 'weighted average number of shares', 'basic eps'):
            if kw in txt_lower:
                score += 6
    if any(k in focus for k in ('revenue', 'net_profit', 'profit_for_period', 'net_interest_income')):
        for kw in ('statement of profit or loss', 'income statement', 'net interest income', 'profit for the period'):
            if kw in txt_lower:
                score += 5
    if any(k in focus for k in ('total_assets', 'total_equity', 'total_liabilities')):
        for kw in ('statement of financial position', 'total assets', 'total equity', 'total liabilities'):
            if kw in txt_lower:
                score += 5
    if 'npl_ratio' in focus or 'capital_adequacy_ratio' in focus:
        for kw in ('capital adequacy', 'tier 1', 'total capital ratio', 'stage 3', 'impaired loans', 'core capital'):
            if kw in txt_lower:
                score += 6
    return score


def _score_annual_note_page(txt_lower: str) -> int:
    """Score key supplementary annual report pages (EPS/dividends, bank CAR/Stage 3), de-prioritizing highlights/TOC traps."""
    if _is_highlights_page(txt_lower) or _is_non_statement_trap_page(txt_lower):
        return -5
    score = 0
    for kw in (
        'earnings per share',
        'loss per share',
        'dividends per share',
        'capital adequacy',
        'stage 3',
        'impaired loans',
        'total capital ratio',
        'tier 1 ratio',
    ):
        if kw in txt_lower:
            score += 4
    return score


def _distribute_scanned_pages(num_pages: int, cap: int, exclude_pages: Optional[set[int]] = None) -> List[int]:
    """Distribute page selections across front, middle-back financial statements band (45-85%), and back clusters for scanned PDFs."""
    excl = exclude_pages or set()
    avail = [p for p in range(num_pages) if p not in excl]
    if len(avail) <= cap:
        return avail
    if cap <= 0:
        return []
    if num_pages > 20:
        # Large scanned annual reports typically place primary statements at ~45%-85% of the PDF
        front_n = max(1, cap // 6)
        back_n = max(1, cap // 6)
        mid_n = max(1, cap - front_n - back_n)
        front = avail[:front_n]
        back = avail[-back_n:]
        band_start = max(front_n, int(len(avail) * 0.45))
        band_end = min(len(avail) - back_n, max(band_start + 1, int(len(avail) * 0.85)))
        mid_pool = avail[band_start:band_end]
    else:
        front_n = max(1, cap // 3)
        back_n = max(1, cap // 3)
        mid_n = max(0, cap - front_n - back_n)
        front = avail[:front_n]
        back = avail[-back_n:]
        mid_pool = avail[front_n : len(avail) - back_n]
    mid: List[int] = []
    if mid_n > 0 and mid_pool:
        if len(mid_pool) <= mid_n:
            mid = mid_pool
        else:
            step = (len(mid_pool) - 1) / max(1, mid_n - 1) if mid_n > 1 else 0
            seen = set()
            for i in range(mid_n):
                idx = int(round(i * step))
                cand = mid_pool[min(idx, len(mid_pool) - 1)]
                if cand not in seen:
                    seen.add(cand)
                    mid.append(cand)
    return sorted(set(front + mid + back))[:cap]


def _extract_toc_statement_pages(doc: Any, num_pages: int) -> List[int]:
    """Extract likely statement/note page indices from ToC pages in large annual reports."""
    found: List[int] = []
    toc_pages: List[int] = []
    try:
        toc = doc.get_toc() or []
        for entry in toc:
            if len(entry) < 3:
                continue
            title = str(entry[1] or '').lower()
            p_one = int(entry[2])
            if 1 <= p_one <= num_pages and any(
                kw in title
                for kw in (
                    'profit or loss',
                    'income statement',
                    'financial position',
                    'cash flow',
                    'financial highlights',
                    'earnings per share',
                    'capital adequacy',
                )
            ):
                toc_pages.append(p_one - 1)
    except Exception:
        pass
    for p in toc_pages:
        if p not in found:
            found.append(p)
        if p + 1 < num_pages and (p + 1) not in found:
            found.append(p + 1)
    return found


def select_statement_pages(
    pdf_path: str,
    max_pages: Optional[int] = None,
    force_vision: bool = False,
    exclude_pages: Optional[set[int]] = None,
    focus_fields: Optional[List[str]] = None,
) -> Dict[str, Any]:
    located = locate_statements(pdf_path)
    doc = pymupdf.open(pdf_path)
    excl = set(exclude_pages or ())
    auto_mode = max_pages is None or int(max_pages) <= 0
    try:
        num_pages = len(doc)
        raw_page_lower: Dict[int, str] = {}
        page_char_counts: List[int] = []

        for pidx in range(num_pages):
            txt = doc[pidx].get_text('text') or ''
            raw_page_lower[pidx] = txt.lower()
            page_char_counts.append(len(re.sub(r'\s+', '', txt)))

        def _page_low(idx: int) -> str:
            return raw_page_lower.get(idx, '')

        zero_char_pages = {i for i, c in enumerate(page_char_counts) if c == 0}
        low_text_all_pages = {i for i, c in enumerate(page_char_counts) if c < 500}
        looks_scanned = (num_pages > 0) and (sum(page_char_counts) < 200 or all(c < 80 for c in page_char_counts))

        # Determine adaptive page budget
        if auto_mode:
            if num_pages <= 14:
                effective_max_pages = num_pages
            elif num_pages <= 40:
                effective_max_pages = 16
            else:
                effective_max_pages = 16
        else:
            effective_max_pages = max(1, int(max_pages))

        def _prefer_group(candidates: List[int]) -> List[int]:
            valid = [p - 1 for p in candidates if 0 <= p - 1 < num_pages and (p - 1) not in excl]
            if len(valid) <= 1:
                return valid
            return sorted(
                valid,
                key=lambda p: (
                    0 if _has_real_stmt_signature(_page_low(p)) else 1,
                    1 if _is_highlights_page(_page_low(p)) else 0,
                    0 if ('group' in _page_low(p) or 'consolidated' in _page_low(p)) else 1,
                    p,
                ),
            )

        def _with_continuation(base_pages: List[int], cont_kws: Tuple[str, ...]) -> List[int]:
            out_p: List[int] = []
            for p in base_pages:
                if p not in excl and p not in out_p:
                    out_p.append(p)
                if p + 1 < num_pages and (p + 1) not in excl and (p + 1) not in out_p:
                    nxt = _page_low(p + 1)
                    if any(kw in nxt for kw in cont_kws):
                        out_p.append(p + 1)
                if len(out_p) >= 2:
                    break
            return out_p

        inc_candidates = _prefer_group(located.comprehensive_income)
        bs_candidates = _prefer_group(located.financial_position)
        cf_candidates = _prefer_group(located.cash_flows)

        # Reject located pages that fail real financial statement checks (e.g. TOC/notes false hits)
        inc_candidates = [p for p in inc_candidates if not _is_highlights_page(_page_low(p))]
        bs_candidates = [
            p for p in bs_candidates
            if not _is_highlights_page(_page_low(p))
            and any(anc in _page_low(p) for anc in ('total assets', 'non-current assets', 'current assets', 'total equity'))
        ]
        cf_candidates = [
            p for p in cf_candidates
            if not _is_highlights_page(_page_low(p))
            and any(anc in _page_low(p) for anc in ('operating activities', 'net cash', 'cash generated from'))
        ]

        if not inc_candidates or not bs_candidates or not cf_candidates:
            for pidx in range(num_pages):
                if pidx in excl:
                    continue
                low = _page_low(pidx)
                if _is_highlights_page(low):
                    continue
                if not inc_candidates and any(
                    k in low for k in ('statement of profit or loss', 'income statement', 'statement of comprehensive income', 'comprehensive income statement')
                ) and any(
                    anc in low for anc in ('revenue', 'turnover', 'net interest income', 'net financing income', 'profit before tax', 'profit for the', 'loss for the', 'gross profit')
                ):
                    inc_candidates.append(pidx)
                if not bs_candidates and any(
                    k in low for k in ('statement of financial position', 'financial position', 'balance sheet')
                ) and any(
                    anc in low for anc in ('total assets', 'non-current assets', 'current assets', 'total equity', 'stated capital')
                ):
                    bs_candidates.append(pidx)
                if not cf_candidates and any(
                    k in low
                    for k in (
                        'statement of cash flow',
                        'cash flow statement',
                        'statement of cashflows',
                    )
                ) and any(
                    anc in low
                    for anc in (
                        'operating activities',
                        'net cash',
                        'cash generated from',
                        'cash used in',
                    )
                ):
                    cf_candidates.append(pidx)

        # Secondary Cash Flow fallback for compact/untitled Cash Flow pages (only if no titled CF statement exists)
        if not cf_candidates:
            for pidx in range(num_pages):
                if pidx in excl:
                    continue
                low = _page_low(pidx)
                if _is_highlights_page(low) or _is_non_statement_trap_page(low):
                    continue
                if any(
                    k in low
                    for k in (
                        'cash generated from operations',
                        'cash flows from operating activities',
                        'cash used in operating activities',
                        'net cash from operating activities',
                    )
                ) and 'operating activities' in low:
                    cf_candidates.append(pidx)

        inc_candidates = _prefer_group([p + 1 for p in inc_candidates]) if inc_candidates else []
        bs_candidates = _prefer_group([p + 1 for p in bs_candidates]) if bs_candidates else []
        cf_candidates = _prefer_group([p + 1 for p in cf_candidates]) if cf_candidates else []

        inc_pages = _with_continuation(inc_candidates, ('earnings per share', 'loss per share', 'basic eps', 'basic / diluted', 'basic/diluted', 'profit attributable', 'profit for the period'))
        bs_pages = _with_continuation(bs_candidates, ('total equity', 'total liabilities', 'non-controlling'))
        cf_pages = _with_continuation(cf_candidates, ('operating activities', 'net cash', 'cash flows from'))

        ordered: List[int] = []
        low_text_pages: set[int] = set()

        # Pass 2 targeted focus selection (only remaining pages)
        if focus_fields:
            scored_focus = [
                (_score_page_for_focus(_page_low(pidx), focus_fields), pidx)
                for pidx in range(num_pages)
                if pidx not in excl
            ]
            scored_focus.sort(reverse=True)
            for sc, pidx in scored_focus:
                if sc <= 0:
                    continue
                if pidx not in ordered and len(ordered) < effective_max_pages:
                    ordered.append(pidx)
            if not ordered and looks_scanned:
                ordered = _distribute_scanned_pages(num_pages, min(effective_max_pages, 10), exclude_pages=excl)
            elif not ordered:
                avail = [p for p in range(num_pages) if p not in excl]
                ordered = avail[: min(effective_max_pages, 8)]
        # Short PDFs in Auto mode: send ALL pages (text or scanned)
        elif auto_mode and num_pages > 0 and num_pages <= 14:
            ordered = [p for p in range(num_pages) if p not in excl]
            if looks_scanned:
                low_text_pages.update(ordered)
        # Scanned/image-only PDFs (auto or manual)
        elif looks_scanned and num_pages > 0:
            if num_pages <= 12:
                effective_max_pages = num_pages
                ordered = [p for p in range(num_pages) if p not in excl]
                low_text_pages.update(ordered)
            elif auto_mode:
                # Medium/large scanned PDF in Auto mode: distribute front/middle/back clusters
                ordered = _distribute_scanned_pages(num_pages, effective_max_pages, exclude_pages=excl)
                low_text_pages.update(ordered)
            else:
                effective_max_pages = min(num_pages, max(effective_max_pages, 12), 14)
                front_cap = max(1, effective_max_pages - 3)
                front = [p for p in range(min(front_cap, num_pages)) if p not in excl]
                back = [p for p in range(max(0, num_pages - 3), num_pages) if p not in front and p not in excl]
                ordered = sorted((front + back)[:effective_max_pages])
                low_text_pages.update(ordered)
        else:
            # Selectable-text or hybrid PDF: reserve primary pages AND P&L continuation FIRST
            # so long annual reports (e.g. 168p GREG) never drop Cash Flow or bottom-of-P&L EPS!
            for grp in (inc_pages, bs_pages, cf_pages):
                if grp:
                    first_p = grp[0]
                    if first_p not in ordered and first_p not in excl and len(ordered) < effective_max_pages:
                        ordered.append(first_p)
            # Reserve immediate continuation pages (especially EPS on inc_page + 1)
            for grp in (inc_pages, bs_pages, cf_pages):
                for p in grp[1:]:
                    if p not in ordered and p not in excl and len(ordered) < effective_max_pages:
                        ordered.append(p)

            # For large annual reports (>40p) or Auto mode, enrich with ToC & key note pages
            if auto_mode and num_pages > 40:
                for p in _extract_toc_statement_pages(doc, num_pages):
                    if p not in ordered and p not in excl and len(ordered) < effective_max_pages:
                        ordered.append(p)
                if len(ordered) < effective_max_pages:
                    note_scored = [
                        (_score_annual_note_page(_page_low(pidx)), pidx)
                        for pidx in range(num_pages)
                        if pidx not in ordered and pidx not in excl
                    ]
                    note_scored.sort(reverse=True)
                    for sc, pidx in note_scored:
                        if sc <= 0 or len(ordered) >= effective_max_pages:
                            break
                        ordered.append(pidx)

            # Medium interim PDFs (15-40p) in Auto mode: top up with Highlights/EPS/Share Capital pages
            elif auto_mode and num_pages > 14 and len(ordered) < effective_max_pages:
                extra_scored = [
                    (_score_annual_note_page(_page_low(pidx)) + max(0, _score_page_for_statements(_page_low(pidx))), pidx)
                    for pidx in range(num_pages)
                    if pidx not in ordered and pidx not in excl
                ]
                extra_scored.sort(reverse=True)
                for sc, pidx in extra_scored:
                    if sc <= 0 or len(ordered) >= effective_max_pages:
                        break
                    ordered.append(pidx)

            if not inc_pages or not bs_pages or not cf_pages:
                candidate_img_pages: List[int] = []
                for base_p in list(ordered):
                    for adj in (base_p - 1, base_p + 1):
                        if 0 <= adj < num_pages and adj not in ordered and adj not in excl and adj not in candidate_img_pages:
                            candidate_img_pages.append(adj)
                for pidx in range(min(num_pages, 12)):
                    if pidx not in ordered and pidx not in excl and pidx not in candidate_img_pages:
                        candidate_img_pages.append(pidx)
                for pidx in candidate_img_pages:
                    if len(ordered) >= effective_max_pages:
                        break
                    if page_char_counts[pidx] < 500:
                        ordered.append(pidx)
                        low_text_pages.add(pidx)

            if len(ordered) < 3:
                scored: List[Tuple[int, int]] = []
                for pidx in range(num_pages):
                    if pidx in excl:
                        continue
                    sc = _score_page_for_statements(_page_low(pidx))
                    if sc > 0:
                        scored.append((sc, pidx))
                scored.sort(reverse=True)
                for _, pidx in scored:
                    if pidx not in ordered:
                        ordered.append(pidx)
                    if len(ordered) >= effective_max_pages:
                        break
            if not ordered and num_pages > 0:
                avail = [p for p in range(num_pages) if p not in excl]
                ordered = avail[:effective_max_pages]

        ordered = sorted(set(ordered))
        page_texts: Dict[int, str] = {}
        total_chars = 0
        for pidx in ordered:
            raw = doc[pidx].get_text('text') or ''
            cleaned = _compact_statement_text(raw)
            page_texts[pidx] = cleaned
            nchars = len(re.sub(r'\s+', '', cleaned))
            total_chars += nchars
            if nchars < 500 or pidx in low_text_all_pages:
                low_text_pages.add(pidx)

        is_image_only = total_chars < 200 or looks_scanned
        selected_low_text = sorted(p for p in ordered if p in low_text_pages)
        needs_vision = bool(is_image_only or force_vision or selected_low_text)

        page_images: Dict[int, bytes] = {}
        pages_to_render = (
            ordered[:effective_max_pages]
            if (is_image_only or force_vision)
            else selected_low_text[:effective_max_pages]
        )
        for pidx in pages_to_render:
            pix = doc[pidx].get_pixmap(dpi=160, colorspace=pymupdf.csGRAY)
            page_images[pidx] = pix.tobytes('png')

        inc_pages = [p for p in inc_pages if p in page_texts]
        bs_pages = [p for p in bs_pages if p in page_texts]
        cf_pages = [p for p in cf_pages if p in page_texts]

        combined_text = _build_budgeted_text(
            ordered, inc_pages, bs_pages, cf_pages, page_texts,
            total_budget=9500, inc_budget=3200, bs_budget=3400, cf_budget=2900,
        )
        combined_text_large = _build_budgeted_text(
            ordered, inc_pages, bs_pages, cf_pages, page_texts,
            total_budget=22000, inc_budget=7500, bs_budget=7500, cf_budget=7000,
        )

        remaining_candidates = [p for p in range(num_pages) if p not in ordered and p not in excl]

        return {
            'pages': ordered,
            'page_texts': page_texts,
            'combined_text': combined_text,
            'combined_text_large': combined_text_large,
            'is_image_only': is_image_only,
            'needs_vision': needs_vision,
            'page_images': page_images,
            'located': located,
            'page_mode': 'auto' if auto_mode else 'manual',
            'num_pages': num_pages,
            'page_char_counts': page_char_counts,
            'zero_char_pages': sorted(zero_char_pages),
            'low_text_pages': sorted(low_text_all_pages),
            'remaining_candidate_pages': remaining_candidates,
        }
    finally:
        doc.close()


def merge_tier3_payloads(
    base: Tier3ExtractionPayload,
    supplement: Tier3ExtractionPayload,
) -> Tier3ExtractionPayload:
    """Merge non-NULL fields from supplement into base without overwriting existing values."""
    merged_fields = dict(base.fields)
    for fk, fv in supplement.fields.items():
        if fv is None or fv.value is None:
            continue
        existing = merged_fields.get(fk)
        if existing is None or existing.value is None:
            merged_fields[fk] = fv
    merged_stmt_pages = dict(base.statement_pages)
    for sk, sp in supplement.statement_pages.items():
        if merged_stmt_pages.get(sk) is None and sp is not None:
            merged_stmt_pages[sk] = sp
    return Tier3ExtractionPayload(
        reporting_level=base.reporting_level,
        unit_multiplier=base.unit_multiplier,
        period_months=base.period_months,
        cf_months=base.cf_months,
        statement_pages=merged_stmt_pages,
        fields=merged_fields,
    )


def _build_quarter_grounding_context(symbol: str, fiscal_year: int, period: str) -> str:
    try:
        reports = list_reports_by_symbol(symbol)
    except Exception:
        return ''
    verified = [r for r in reports if r.extraction_status in ('auto_verified', 'verified')]
    if not verified:
        return ''
    parts: List[str] = []
    for r in verified:
        if r.fiscal_year == fiscal_year and r.period in ('Q1', 'Q2', 'Q3', 'Q4', 'Annual') and r.period != period:
            rev = f'{r.revenue:,.0f}' if r.revenue is not None else 'N/A'
            np = f'{r.net_profit:,.0f}' if r.net_profit is not None else 'N/A'
            parts.append(f'FY{r.fiscal_year} {r.period} ({r.level}): Rev={rev}, NP={np}')
        elif r.fiscal_year == fiscal_year - 1 and r.period == 'Annual':
            rev = f'{r.revenue:,.0f}' if r.revenue is not None else 'N/A'
            np = f'{r.net_profit:,.0f}' if r.net_profit is not None else 'N/A'
            parts.append(f'FY{r.fiscal_year} Annual ({r.level}): Rev={rev}, NP={np}')
    if not parts:
        return ''
    return '\nGrounding Context (existing verified figures for reference — do NOT copy): ' + ' | '.join(parts[:6])


def _build_extraction_prompt(
    symbol: str,
    fiscal_year: int,
    period: str,
    text_block: str,
    group_only_override: bool = False,
    grounding_context: str = '',
) -> str:
    fields_csv = ', '.join(TIER3_FIELD_NAMES)
    override_note = (
        '\nCRITICAL: This filing contains Group (Consolidated) statements. You MUST extract ONLY Group / Consolidated figures, set "reporting_level": "Group", and ignore Company columns.\n'
        if group_only_override
        else ''
    )
    quarterly_note = (
        f'\nCRITICAL FOR QUARTERLY FILING ({period}): Extract ONLY the 3-Month Standalone Period column ("3 Months Ended ..." / "Quarter Ended ...") for Income Statement P&L and NEVER the cumulative "6 Months", "9 Months", or "12 Months / Year Ended" YTD column when both appear side-by-side. '
        'For interim CASH FLOWS (Q2/Q3/Q4), CSE filings normally print cumulative 6M/9M/12M Cash Flows (rarely standalone 3M): extract the reported period "Net cash generated from / (used in) operating activities" verbatim and record its month span in cf_months instead of returning null.\n'
        if period in ('Q1', 'Q2', 'Q3', 'Q4')
        else ''
    )
    return (
        f'Extract structured Sri Lankan CSE SLFRS financial statement data for {symbol} ({fiscal_year} {period}).\n'
        'Rules:\n'
        '1. Extract Group (Consolidated) figures first; fall back to Company ONLY if no Group statement exists.\n'
        '2. Extract the CURRENT reporting period column (for quarterly P&L use standalone 3-month column where present; note cash flow YTD months in cf_months).\n'
        '3. Report numbers AS PRINTED on the statement (do NOT multiply by 1000 or 1000000; put the statement scale 1, 1000, or 1000000 in unit_multiplier). '
        'In Sri Lankan / IFRS financial statements, ANY number enclosed in parentheses — including EPS such as (20.19) or (0.45) — is NEGATIVE (-20.19, -0.45). Never strip the minus sign from a parenthesized loss or negative EPS. When a row is labeled "Loss per share" / "Basic loss per share" even without parentheses, negate eps_basic so its sign matches profit_attributable_owners. '
        'Capture CSE EPS aliases including "Basic Earnings/(Loss) per Share", "Basic / Diluted EPS", "Earnings per Ordinary Share", and "Loss per Share" — prefer non-annualized period Basic EPS. '
        'For Shariah-compliant Islamic banks (e.g., "Net Financing Income"), map Net Financing Income to net_interest_income. For Investment Trusts / Holding companies whose top line is "Investment Income", "Dividend Income", "Net Gain/(Loss) on Financial Assets", or "Rental Income", map it cleanly to revenue. If an operating/hotel/holding company explicitly prints a "Revenue" or "Turnover" row as "-", "Nil", or "0" (genuine zero-revenue period), return value 0 with raw_verbatim "-" (or "0") and label_verbatim "Revenue". '
        'Strictly distinguish Group Total Profit (profit_for_period / net_profit) from Profit Attributable to Equity Holders of the Parent (profit_attributable_owners), and match eps_basic sign to profit_attributable_owners. Never sum continuing + discontinued EPS lines into an unprinted total — extract the printed total EPS line or continuing operations EPS line verbatim. '
        'total_liabilities MUST include ALL liability sections on the Balance Sheet (Non-current liabilities + Current liabilities + any Liabilities directly associated with assets classified as held for sale, Discontinued Operations liabilities, Deferred Grants, Capital Grants, or Insurance Contract Liabilities shown between Equity and Liabilities). If "Advance Received for Allotment of Shares" sits between Total Equity and Shareholders Funds, use Shareholders Funds as total_equity so total_equity + total_liabilities == total_assets reconciles cleanly. '
        'Omit any non-revenue field whose cell is "-", "–", or nil instead of returning 0, and omit net_interest_income for non-bank/non-finance/investment-trust companies. '
        'IMPORTANT FOR shares_outstanding: Always return shares_outstanding as the EXACT raw count of ordinary shares (never scaled by Rs. \'000 or Rs. Millions; if a note prints "Shares (\'000)", convert it to the actual share count).\n'
        '4. BALANCE SHEET CHECK: Before returning JSON, verify total_equity + total_liabilities == total_assets and non_current_assets + current_assets == total_assets (non_current_liabilities + current_liabilities may be slightly below total_liabilities only when a 3rd liability section such as held-for-sale, discontinued operations, or deferred grants exists).\n'
        '5. For every extracted field, include raw_verbatim (exact printed number string on the page), label_verbatim (exact row label), and page (integer PAGE number from --- PAGE X ---).\n'
        f'6. Allowed field keys: {fields_csv}.\n'
        '7. Return ONLY compact minified JSON with zero prose or markdown, matching: '
        '{"reporting_level": "Group"|"Company", "unit_multiplier": 1|1000|1000000, "period_months": 3|6|9|12, '
        '"cf_months": 3|6|9|12, "statement_pages": {"inc": int|null, "bs": int|null, "cf": int|null}, '
        '"fields": {"<field_key>": {"value": float, "raw_verbatim": str, "label_verbatim": str, "page": int}}}.'
        f'{quarterly_note}{override_note}{grounding_context}\n\n'
        + text_block
    )


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    txt = (raw_text or '').strip()
    if not txt:
        return None
    # Strip complete <think>...</think> blocks
    txt = re.sub(r'<think>.*?</think>', '', txt, flags=re.S | re.I).strip()
    # If an unclosed <think> tag precedes a JSON fence or object, drop the prefix
    if '<think>' in txt.lower():
        after_think = re.sub(r'^.*?<think>.*?(?=```|\{)', '', txt, count=1, flags=re.S | re.I).strip()
        if after_think:
            txt = after_think
    # Prefer fenced ```json ... ``` blocks first
    fence = re.search(r'```(?:json)?\s*(\{.*\})\s*```', txt, flags=re.S | re.I)
    if fence:
        try:
            obj = json.loads(fence.group(1).strip())
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    txt = re.sub(r'^```(?:json)?\s*', '', txt, flags=re.I)
    txt = re.sub(r'\s*```$', '', txt).strip()
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    # Balanced-brace scan for the outermost valid JSON object
    n = len(txt)
    for start in range(n):
        if txt[start] != '{':
            continue
        depth = 0
        in_str = False
        esc = False
        for end in range(start, n):
            ch = txt[end]
            if in_str:
                if esc:
                    esc = False
                elif ch == '\\':
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    candidate = txt[start : end + 1]
                    try:
                        obj = json.loads(candidate)
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        break
    return None


def _call_gemini(
    api_key: str,
    model_name: str,
    prompt: str,
    page_images: Optional[Dict[int, bytes]] = None,
) -> Tuple[Tier3ExtractionPayload, int, Dict[str, Any]]:
    parts: List[Dict[str, Any]] = [{'text': prompt}]
    if page_images:
        for pidx, img_bytes in page_images.items():
            parts.append({'text': f'Image for PAGE {pidx}:'})
            parts.append({
                'inlineData': {
                    'mimeType': 'image/png',
                    'data': base64.b64encode(img_bytes).decode('ascii'),
                }
            })
    gen_cfg: Dict[str, Any] = {
        'responseMimeType': 'application/json',
        'temperature': 0.0,
        'maxOutputTokens': 4096,
    }
    candidate_models = [model_name] + [m for m in GEMINI_MODELS if m != model_name]
    resp = None
    for idx, active_model in enumerate(candidate_models):
        endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent'
        resp = requests.post(
            endpoint,
            headers={'x-goog-api-key': api_key, 'Content-Type': 'application/json'},
            json={
                'contents': [{'parts': parts}],
                'generationConfig': gen_cfg,
            },
            timeout=(10, 35 if page_images else 25),
        )
        if resp.status_code == 400:
            gen_cfg_fallback = {k: v for k, v in gen_cfg.items() if k != 'responseMimeType'}
            resp = requests.post(
                endpoint,
                headers={'x-goog-api-key': api_key, 'Content-Type': 'application/json'},
                json={
                    'contents': [{'parts': parts}],
                    'generationConfig': gen_cfg_fallback,
                },
                timeout=(10, 35 if page_images else 25),
            )
        if resp.status_code == 404 and idx + 1 < len(candidate_models):
            continue
        break
    assert resp is not None
    resp_headers = dict(resp.headers)
    if resp.status_code >= 400:
        msg = resp.text[:240]
        try:
            err_obj = resp.json().get('error')
            if isinstance(err_obj, dict) and err_obj.get('message'):
                msg = str(err_obj['message'])[:200]
        except Exception:
            pass
        err = RuntimeError(f'HTTP {resp.status_code}: {msg}')
        setattr(err, 'status_code', resp.status_code)
        setattr(err, 'headers', resp_headers)
        raise err
    j = resp.json()
    cand_parts = (((j.get('candidates') or [{}])[0].get('content') or {}).get('parts') or [])
    text_out = ''.join(str(p.get('text') or '') for p in cand_parts)
    p_tok, o_tok, toks = extract_token_usage(j, 'gemini', fallback_prompt_chars=len(prompt), fallback_output_chars=len(text_out))
    _tok_tl.split = (p_tok, o_tok)
    data = _extract_json_object(text_out)
    if not data:
        raise ValueError('Gemini returned non-JSON output')
    return Tier3ExtractionPayload(**data), toks, resp_headers


def _call_openai_compat(
    endpoint: str,
    api_key: str,
    model_name: str,
    prompt: str,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Tuple[Tier3ExtractionPayload, int, Dict[str, Any]]:
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    if extra_headers:
        headers.update(extra_headers)
    body: Dict[str, Any] = {
        'model': model_name,
        'temperature': 0.0,
        'max_tokens': 3072 if 'groq.com' in endpoint else 2048,
        'response_format': {'type': 'json_object'},
        'messages': [
            {'role': 'system', 'content': 'You are a precise financial statement extraction engine. Output valid JSON only.'},
            {'role': 'user', 'content': prompt},
        ],
    }
    low_m = model_name.lower()
    if 'groq.com' in endpoint and ('gpt-oss' in low_m or 'qwen' in low_m):
        body['reasoning_effort'] = 'low'
    resp = requests.post(endpoint, headers=headers, json=body, timeout=(10, 25))
    resp_headers = dict(resp.headers)
    if resp.status_code >= 400:
        err = RuntimeError(f'HTTP {resp.status_code}: {resp.text[:240]}')
        setattr(err, 'status_code', resp.status_code)
        setattr(err, 'headers', resp_headers)
        raise err
    j = resp.json()
    choices = j.get('choices') or []
    msg_obj = (choices[0].get('message') or {}) if choices else {}
    content = str(msg_obj.get('content') or '')
    p_tok, o_tok, toks = extract_token_usage(j, 'openai', fallback_prompt_chars=len(prompt), fallback_output_chars=len(content))
    _tok_tl.split = (p_tok, o_tok)
    data = _extract_json_object(content)
    if not data:
        raise ValueError(f'{model_name} returned non-JSON output')
    return Tier3ExtractionPayload(**data), toks, resp_headers


def extract_missing_fields_pass2(
    pdf_path: str,
    symbol: str,
    fiscal_year: int,
    period: str,
    missing_fields: List[str],
    exclude_pages: set[int],
    force_vision: bool = False,
    report_id: Optional[str] = None,
) -> Tuple[Optional[Tier3ExtractionPayload], Dict[str, Any]]:
    """Focused Pass 2 gap-fill sending only remaining candidate pages for specific missing fields."""
    if not missing_fields:
        return None, {'error': 'no_missing_fields'}
    ai_cfg = get_ai_control_settings()
    ctx = select_statement_pages(
        pdf_path,
        max_pages=0,
        force_vision=force_vision,
        exclude_pages=exclude_pages,
        focus_fields=missing_fields,
    )
    if not ctx.get('pages'):
        return None, {'error': 'no_remaining_pages', 'context': ctx}

    use_vision = bool(ctx['is_image_only'] or force_vision or ctx.get('needs_vision'))
    if use_vision and not ai_cfg.get('multimodal_enabled', True):
        return None, {'error': 'multimodal_disabled_for_scanned_pdf', 'context': ctx}

    ordered_keys = select_ordered_keys(is_image_only=use_vision)
    if not ordered_keys:
        return None, {'error': 'no_eligible_api_keys', 'context': ctx}

    focus_list = ', '.join(missing_fields)
    prompt = (
        f'Targeted gap-fill extraction for {symbol} ({fiscal_year} {period}).\n'
        f'Extract ONLY these missing fields from the pages below: {focus_list}.\n'
        'Report numbers AS PRINTED on the statement (do NOT multiply by 1000 or 1000000; put scale in unit_multiplier). '
        'Convert bracketed negatives like (1,234) to -1234. '
        'Include raw_verbatim, label_verbatim, and page for each found field. '
        'Return ONLY compact minified JSON matching: '
        '{"reporting_level": "Group"|"Company", "unit_multiplier": 1|1000|1000000, '
        '"period_months": 3|6|9|12, "cf_months": 3|6|9|12, "statement_pages": {}, '
        '"fields": {"<field_key>": {"value": float, "raw_verbatim": str, "label_verbatim": str, "page": int}}}.\n\n'
        + (ctx.get('combined_text_large') or ctx.get('combined_text') or '')
    )
    page_images = ctx['page_images'] if use_vision else None
    last_err = ''
    for krec in ordered_keys[: min(3, len(ordered_keys))]:
        kid = int(krec['id'])
        prov = krec['provider']
        secret = krec['api_key']
        model = krec['model']
        try:
            with acquire_key_slot(kid, prov):
                if prov == 'gemini':
                    payload, toks, hdrs = _call_gemini(secret, model, prompt, page_images=page_images)
                elif prov in ('groq', 'cerebras', 'mistral', 'sambanova'):
                    ep_map = {
                        'groq': 'https://api.groq.com/openai/v1/chat/completions',
                        'cerebras': 'https://api.cerebras.ai/v1/chat/completions',
                        'mistral': 'https://api.mistral.ai/v1/chat/completions',
                        'sambanova': 'https://api.sambanova.ai/v1/chat/completions',
                    }
                    payload, toks, hdrs = _call_openai_compat(ep_map[prov], secret, model, prompt)
                else:
                    payload, toks, hdrs = _call_openai_compat(
                        'https://openrouter.ai/api/v1/chat/completions',
                        secret,
                        model,
                        prompt,
                        extra_headers={'HTTP-Referer': 'https://localhost', 'X-Title': 'CSE Analyst Desktop'},
                    )
                _pt, _ot = _pop_token_split()
                record_key_success(kid, tokens_used=toks, headers=hdrs, model=model, prompt_tokens=_pt, output_tokens=_ot)
            return payload, {
                'provider': f'{prov}:{model}',
                'key_id': kid,
                'context': ctx,
                'is_image_only': use_vision,
                'pass2': True,
            }
        except Exception as exc:
            last_err = str(exc)
            record_key_error(
                kid,
                getattr(exc, 'status_code', None),
                last_err,
                headers=getattr(exc, 'headers', None),
                model=model,
                ticker=symbol,
                report_id=report_id,
                period_label=f'{fiscal_year} {period} (pass2)',
            )
    return None, {'error': last_err or 'pass2_failed', 'context': ctx}


def repair_accounting_mismatch(
    *,
    symbol: str,
    fiscal_year: int,
    period: str,
    error_code: str,
    error_message: str,
    current_payload: Tier3ExtractionPayload,
    combined_text: str,
    is_image_only: bool = False,
    page_images: Optional[Dict[int, bytes]] = None,
    report_id: Optional[str] = None,
) -> Tuple[Optional[Tier3ExtractionPayload], Dict[str, Any]]:
    """Strictly bounded 1-shot self-repair pass for repairable Gate 5 math/scale errors."""
    ordered_keys = select_ordered_keys(is_image_only=is_image_only)
    if not ordered_keys:
        return None, {'error': 'no_eligible_api_keys'}

    current_summary = {
        k: {'value': v.value, 'raw_verbatim': v.raw_verbatim, 'page': v.page}
        for k, v in current_payload.fields.items()
        if v is not None and v.value is not None
    }
    prompt = (
        f'Accounting self-repair for {symbol} ({fiscal_year} {period}).\n'
        f'Your previous extraction failed Gate 5 validation:\n'
        f'- Error Code: {error_code}\n'
        f'- Details: {error_message}\n\n'
        'Re-verify ONLY the conflicting numbers against the original statement text below.\n'
        'Check specifically for:\n'
        '1. Wrong unit_multiplier (Rs. \'000 vs Rs. Mn vs Rs. 1)\n'
        '2. Group vs Company column mix-up\n'
        '3. Sign / parentheses error: ANY parenthesized value like (1,234), (20.19), or (0.45) is NEGATIVE; rows labeled "Loss per share" are negative even without parentheses; match eps_basic sign to profit_attributable_owners\n'
        '4. 3rd Balance Sheet liability section (held-for-sale liabilities, discontinued operations liabilities, deferred/capital grants, insurance contract liabilities) included in total_liabilities, and Shareholders Funds used when "Advance Received for Allotment of Shares" sits below Total Equity\n'
        '5. Wrong period column (standalone 3M vs YTD cumulative)\n'
        'Every corrected number MUST include exact raw_verbatim, label_verbatim, and page printed in the statement.\n'
        'Return ONLY compact minified JSON matching the exact schema:\n'
        '{"reporting_level": "Group"|"Company", "unit_multiplier": 1|1000|1000000, '
        '"period_months": 3|6|9|12, "cf_months": 3|6|9|12, "statement_pages": {}, '
        '"fields": {"<field_key>": {"value": float, "raw_verbatim": str, "label_verbatim": str, "page": int}}}.\n\n'
        f'Previous JSON (unit_multiplier={current_payload.unit_multiplier}, level={current_payload.reporting_level}):\n'
        + json.dumps(current_summary)[:2500]
        + '\n\n[STATEMENT TEXT]\n'
        + (combined_text or '')[:10000]
    )
    last_err = ''
    for krec in ordered_keys[: min(2, len(ordered_keys))]:
        kid = int(krec['id'])
        prov = krec['provider']
        secret = krec['api_key']
        model = krec['model']
        try:
            with acquire_key_slot(kid, prov):
                if prov == 'gemini':
                    payload, toks, hdrs = _call_gemini(secret, model, prompt, page_images=page_images if is_image_only else None)
                elif prov in ('groq', 'cerebras', 'mistral', 'sambanova'):
                    ep_map = {
                        'groq': 'https://api.groq.com/openai/v1/chat/completions',
                        'cerebras': 'https://api.cerebras.ai/v1/chat/completions',
                        'mistral': 'https://api.mistral.ai/v1/chat/completions',
                        'sambanova': 'https://api.sambanova.ai/v1/chat/completions',
                    }
                    payload, toks, hdrs = _call_openai_compat(ep_map[prov], secret, model, prompt)
                else:
                    payload, toks, hdrs = _call_openai_compat(
                        'https://openrouter.ai/api/v1/chat/completions',
                        secret,
                        model,
                        prompt,
                        extra_headers={'HTTP-Referer': 'https://localhost', 'X-Title': 'CSE Analyst Desktop'},
                    )
                _pt, _ot = _pop_token_split()
                record_key_success(kid, tokens_used=toks, headers=hdrs, model=model, prompt_tokens=_pt, output_tokens=_ot)
            return payload, {'provider': f'{prov}:{model}', 'key_id': kid, 'repaired': True}
        except Exception as exc:
            last_err = str(exc)
            record_key_error(
                kid,
                getattr(exc, 'status_code', None),
                last_err,
                headers=getattr(exc, 'headers', None),
                model=model,
                ticker=symbol,
                report_id=report_id,
                period_label=f'{fiscal_year} {period} (repair)',
            )
    return None, {'error': last_err or 'repair_failed'}


def extract_with_tier3_ai(
    pdf_path: str,
    symbol: str,
    fiscal_year: int,
    period: str,
    max_retries: int = 1,
    group_only_override: bool = False,
    prefer_stronger: bool = False,
    force_vision: bool = False,
    report_id: Optional[str] = None,
    stop_event: Optional[Any] = None,
    _wait_retried: bool = False,
) -> Tuple[Optional[Tier3ExtractionPayload], Dict[str, Any]]:
    if stop_event is not None and stop_event.is_set():
        return None, {'error': 'stopped_by_user', 'provider': None, 'stopped': True}
    ai_cfg = get_ai_control_settings()
    raw_mp = ai_cfg.get('max_pages')
    max_pages = 0 if (raw_mp is None or int(raw_mp) <= 0) else max(6, min(20, int(raw_mp)))
    ctx = select_statement_pages(pdf_path, max_pages=max_pages, force_vision=force_vision)
    use_vision = bool(ctx['is_image_only'] or force_vision or ctx.get('needs_vision'))
    if use_vision and not ai_cfg.get('multimodal_enabled', True):
        return None, {'error': 'multimodal_disabled_for_scanned_pdf', 'provider': None, 'context': ctx}

    ordered_slots = select_ordered_key_model_slots(is_image_only=use_vision)
    if not ordered_slots:
        avail = get_pool_availability(task='tier3', is_image_only=use_vision)
        return None, {
            'error': 'no_eligible_api_keys',
            'provider': None,
            'context': ctx,
            'requires_vision': use_vision,
            'pool_availability': avail,
        }

    if prefer_stronger:
        def _strength_rank(krec: Dict[str, Any]) -> int:
            m = str(krec.get('model') or '').lower()
            if 'gemini-2.5-pro' in m or 'gemini-2.5-flash-lite' in m:
                return 0
            if 'gpt-oss-120b' in m:
                return 1
            if '20b' in m:
                return 3
            return 2
        ordered_slots = sorted(ordered_slots, key=_strength_rank)

    grounding_ctx = _build_quarter_grounding_context(symbol, fiscal_year, period)
    from .secondary import build_secondary_excerpt
    sec_excerpt = build_secondary_excerpt(pdf_path, max_chars=1500) if not use_vision else ''
    combined_for_compact = ctx['combined_text'] + (f'\n\n[EQUITY / HIGHLIGHTS EXCERPT]\n{sec_excerpt}' if sec_excerpt else '')
    prompt_compact = _build_extraction_prompt(
        symbol,
        fiscal_year,
        period,
        combined_for_compact,
        group_only_override=group_only_override,
        grounding_context=grounding_ctx,
    )
    prompt_large = _build_extraction_prompt(
        symbol,
        fiscal_year,
        period,
        ctx.get('combined_text_large') or ctx['combined_text'],
        group_only_override=group_only_override,
        grounding_context=grounding_ctx,
    )
    page_images = ctx['page_images'] if use_vision else None
    last_err = ''
    delay = max(0.0, float(ai_cfg.get('request_delay_sec') or 0.0))

    max_attempts = min(6, max(1, len(ordered_slots)))
    last_prov: Optional[str] = None
    last_klabel: Optional[str] = None
    logged_in_pool = False
    invalid_key_ids: set[int] = set()
    tried_pairs: set[Tuple[int, str]] = set()
    for krec in ordered_slots:
        if len(tried_pairs) >= max_attempts:
            break
        if stop_event is not None and stop_event.is_set():
            return None, {'error': 'stopped_by_user', 'provider': last_prov, 'context': ctx, 'stopped': True}
        kid = int(krec['id'])
        if kid in invalid_key_ids:
            continue
        prov = krec['provider']
        secret = krec['api_key']
        model = krec['model']
        if (kid, model) in tried_pairs:
            continue
        if use_vision and not model_supports_vision(prov, model):
            continue
        tried_pairs.add((kid, model))
        klabel = krec['label']
        try:
            used_model = model
            active_prompt = prompt_compact if prov == 'groq' else prompt_large
            if _wait_for_key_gap_interruptible(kid, prov, stop_event):
                return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
            with acquire_key_slot(kid, prov):
                attempted_models = set()
                for _rot_attempt in range(6):
                    if stop_event is not None and stop_event.is_set():
                        return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
                    attempted_models.add(used_model)
                    try:
                        if prov == 'gemini':
                            try:
                                payload, toks, hdrs = _call_gemini(secret, used_model, active_prompt, page_images=page_images)
                            except Exception as gexc:
                                if stop_event is not None and stop_event.is_set():
                                    return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
                                g_sc = getattr(gexc, 'status_code', None)
                                g_low = str(gexc).lower()
                                if g_sc == 503 or '503' in g_low or 'unavailable' in g_low or 'high demand' in g_low:
                                    backups = [
                                        m for m in GEMINI_MODELS
                                        if m != used_model
                                        and m not in attempted_models
                                        and (not use_vision or model_supports_vision('gemini', m))
                                    ]
                                    if backups:
                                        used_model = backups[0]
                                        attempted_models.add(used_model)
                                        payload, toks, hdrs = _call_gemini(secret, used_model, active_prompt, page_images=page_images)
                                    else:
                                        raise
                                else:
                                    raise
                            _pt, _ot = _pop_token_split()
                            record_key_success(kid, tokens_used=toks, headers=hdrs, model=used_model, prompt_tokens=_pt, output_tokens=_ot)
                        elif prov in ('groq', 'cerebras', 'mistral', 'sambanova'):
                            ep_map = {
                                'groq': 'https://api.groq.com/openai/v1/chat/completions',
                                'cerebras': 'https://api.cerebras.ai/v1/chat/completions',
                                'mistral': 'https://api.mistral.ai/v1/chat/completions',
                                'sambanova': 'https://api.sambanova.ai/v1/chat/completions',
                            }
                            payload, toks, hdrs = _call_openai_compat(
                                ep_map[prov],
                                secret,
                                used_model,
                                active_prompt,
                            )
                            _pt, _ot = _pop_token_split()
                            record_key_success(kid, tokens_used=toks, headers=hdrs, model=used_model, prompt_tokens=_pt, output_tokens=_ot)
                        else:
                            or_candidates = [used_model] + [m for m in OPENROUTER_MODELS if m != used_model]
                            last_or_exc: Optional[Exception] = None
                            for or_idx, or_model in enumerate(or_candidates):
                                if stop_event is not None and stop_event.is_set():
                                    return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{or_model}', 'context': ctx, 'stopped': True}
                                try:
                                    used_model = or_model
                                    payload, toks, hdrs = _call_openai_compat(
                                        'https://openrouter.ai/api/v1/chat/completions',
                                        secret,
                                        or_model,
                                        active_prompt,
                                        extra_headers={'HTTP-Referer': 'https://localhost', 'X-Title': 'CSE Analyst Desktop'},
                                    )
                                    last_or_exc = None
                                    break
                                except Exception as orexc:
                                    if stop_event is not None and stop_event.is_set():
                                        return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{or_model}', 'context': ctx, 'stopped': True}
                                    last_or_exc = orexc
                                    or_sc = getattr(orexc, 'status_code', None)
                                    or_low = str(orexc).lower()
                                    is_missing = (
                                        or_sc == 404
                                        or '404' in or_low
                                        or 'unavailable for free' in or_low
                                        or 'no endpoints found' in or_low
                                    )
                                    if is_missing and or_idx + 1 < len(or_candidates):
                                        continue
                                    raise
                            if last_or_exc is not None:
                                raise last_or_exc
                            _pt, _ot = _pop_token_split()
                            record_key_success(kid, tokens_used=toks, headers=hdrs, model=used_model, prompt_tokens=_pt, output_tokens=_ot)
                        break
                    except Exception as rot_exc:
                        if stop_event is not None and stop_event.is_set():
                            return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
                        rot_sc = getattr(rot_exc, 'status_code', None)
                        rot_low = str(rot_exc).lower()
                        rot_hdrs = getattr(rot_exc, 'headers', None)
                        is_rpm = is_rpm_rate_limit_error(str(rot_exc), rot_hdrs)
                        is_quota = (
                            (
                                rot_sc == 429
                                or '429' in rot_low
                                or 'resource_exhausted' in rot_low
                                or 'quota' in rot_low
                                or 'daily limit' in rot_low
                            )
                            and not is_rpm
                        )
                        if is_quota:
                            next_free = rotate_key_to_next_free_model(
                                kid,
                                used_model,
                                status_code=rot_sc,
                                error_msg=str(rot_exc),
                            )
                            if next_free and next_free not in attempted_models and (not use_vision or model_supports_vision(prov, next_free)):
                                used_model = next_free
                                continue
                        raise
            if delay > 0 and _sleep_with_stop(delay, stop_event):
                return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
            if stop_event is not None and stop_event.is_set():
                return None, {'error': 'stopped_by_user', 'provider': f'{prov}:{used_model}', 'context': ctx, 'stopped': True}
            return payload, {
                'provider': f'{prov}:{used_model}',
                'key_id': kid,
                'key_label': klabel,
                'context': ctx,
                'is_image_only': use_vision,
            }
        except Exception as exc:
            last_err = str(exc)
            last_prov = f'{prov}:{model}'
            last_klabel = klabel
            sc = getattr(exc, 'status_code', None)
            hdrs = getattr(exc, 'headers', None)
            if sc in (401, 403) or 'api_key_invalid' in last_err.lower() or 'invalid api key' in last_err.lower():
                invalid_key_ids.add(kid)
            if stop_event is not None and stop_event.is_set():
                return None, {'error': 'stopped_by_user', 'provider': last_prov, 'context': ctx, 'stopped': True}
            record_key_error(
                kid,
                sc,
                last_err,
                headers=hdrs,
                model=model,
                ticker=symbol,
                report_id=report_id,
                period_label=f'{fiscal_year} {period}',
            )
            logged_in_pool = True

    if not _wait_retried and not (stop_event is not None and stop_event.is_set()):
        cd = get_soonest_cooldown_info(is_image_only=use_vision)
        if cd and cd['wait_seconds'] <= 45:
            if _sleep_with_stop(float(cd['wait_seconds']), stop_event):
                return None, {'error': 'stopped_by_user', 'provider': last_prov, 'context': ctx, 'stopped': True}
            if stop_event is not None and stop_event.is_set():
                return None, {'error': 'stopped_by_user', 'provider': last_prov, 'context': ctx, 'stopped': True}
            return extract_with_tier3_ai(
                pdf_path=pdf_path,
                symbol=symbol,
                fiscal_year=fiscal_year,
                period=period,
                max_retries=max_retries,
                group_only_override=group_only_override,
                prefer_stronger=prefer_stronger,
                force_vision=force_vision,
                report_id=report_id,
                stop_event=stop_event,
                _wait_retried=True,
            )

    return None, {
        'error': last_err or 'all_providers_failed',
        'provider': last_prov,
        'key_label': last_klabel,
        'context': ctx,
        'logged_in_key_pool': logged_in_pool,
    }
