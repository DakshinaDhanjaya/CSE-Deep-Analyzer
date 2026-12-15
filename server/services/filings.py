import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Literal, Optional, Set, Tuple
from pydantic import BaseModel

FilingReportType = Literal['Annual', 'Quarterly']

EXCLUDE_PATTERN = re.compile(
    r"\b(errata|prospectus|trust\s+deed|articles\s+of\s+association|accountants['’]?\s+report|bond\s+framework|research\s+report|earnings\s+presentation|press\s+release|circular\s+to|notice\s+of\s+(annual|extraordinary|general))\b",
    re.IGNORECASE,
)
ANNUAL_PATTERN = re.compile(r'\b(annual\s+report|audited\s+financial\s+statements)\b', re.IGNORECASE)
QUARTERLY_PATTERN = re.compile(
    r'\b(interim\s+(?:financial|report|financials)|quarter\s+ended|three\s+months|six\s+months|nine\s+months|1st\s+quarter|2nd\s+quarter|3rd\s+quarter|4th\s+quarter|quarterly\s+financial|q[1-4])\b',
    re.IGNORECASE,
)
AMENDED_PATTERN = re.compile(r'\b(amended|revised|restated|re-?issued)\b', re.IGNORECASE)


class SelectedFiling(BaseModel):
    symbol: str
    report_path: str
    report_type: FilingReportType
    file_text: str
    fiscal_year_hint: Optional[int] = None
    period_hint: Optional[str] = None
    period_end_date: Optional[str] = None
    uploaded_date: Optional[str] = None
    sort_ts: float = 0.0


class ClassifiedAnnouncement(BaseModel):
    symbol: str
    report_path: str
    report_type: FilingReportType
    is_amended: bool = False
    file_text: str
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    fiscal_period_label: str
    period_end_date: Optional[str] = None
    filed_date: Optional[str] = None
    sort_ts: float = 0.0


def is_amended_filing(file_text: Optional[str]) -> bool:
    if not file_text:
        return False
    return bool(AMENDED_PATTERN.search(file_text))


def _infer_month_end_from_text(file_text: str, year_hint: Optional[int]) -> Optional[str]:
    if not year_hint:
        return None
    lower = file_text.lower()
    if re.search(r'\bmarch\b|\bmar\b|31st\s+march|march\s+31', lower):
        return f'{year_hint:04d}-03-31'
    if re.search(r'\bjune\b|\bjun\b|30th\s+june|june\s+30', lower):
        return f'{year_hint:04d}-06-30'
    if re.search(r'\bseptember\b|\bsep\b|\bsept\b|30th\s+september|september\s+30', lower):
        return f'{year_hint:04d}-09-30'
    if re.search(r'\bdecember\b|\bdec\b|31st\s+december|december\s+31', lower):
        return f'{year_hint:04d}-12-31'
    return None


def classify_announcement_record(
    symbol: str,
    item: Dict[str, Any],
    fye_month: int = 12,
) -> Optional[ClassifiedAnnouncement]:
    raw_path = str(item.get('path') or '').strip()
    if not raw_path or not re.search(r'\.pdf$', raw_path, re.IGNORECASE):
        return None
    file_text = str(item.get('fileText') or '').strip()
    report_type = classify_filing(file_text)
    if not report_type:
        return None

    from ..extraction.period import derive_fiscal_period, parse_period_end_date

    fy_hint, p_hint = extract_filing_period_info(
        file_text,
        report_type,
        item.get('uploadedDate'),
        item.get('manualDate'),
    )
    period_end = parse_period_end_date(file_text, fallback_year=fy_hint) or parse_period_end_date(raw_path, fallback_year=fy_hint)
    if not period_end:
        if report_type == 'Annual' and fy_hint:
            import calendar
            last_day = calendar.monthrange(fy_hint, fye_month)[1]
            period_end = f'{fy_hint:04d}-{fye_month:02d}-{last_day:02d}'
        else:
            period_end = _infer_month_end_from_text(file_text, fy_hint)

    derived_fy, derived_period = derive_fiscal_period(
        period_end,
        months_covered=12 if report_type == 'Annual' else 3,
        fye_month=fye_month,
        is_annual_filing=(report_type == 'Annual'),
    )
    fiscal_year = derived_fy or fy_hint
    fiscal_period = derived_period or ('Annual' if report_type == 'Annual' else p_hint)
    if fiscal_year and fiscal_period:
        label = f'FY{fiscal_year} {fiscal_period}'
    elif fiscal_year:
        label = f'FY{fiscal_year} {report_type}'
    else:
        label = fiscal_period or report_type

    sort_ts = (
        _parse_timestamp(item.get('uploadedDate'), item.get('manualDate'), item.get('authorizedDate'))
        or float(item.get('id') or 0)
    )
    filed_date = str(item.get('uploadedDate') or item.get('authorizedDate') or '').strip() or None
    return ClassifiedAnnouncement(
        symbol=symbol,
        report_path=raw_path.lstrip('/'),
        report_type=report_type,
        is_amended=is_amended_filing(file_text),
        file_text=file_text,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        fiscal_period_label=label,
        period_end_date=period_end,
        filed_date=filed_date,
        sort_ts=sort_ts,
    )


def classify_filing(file_text: Optional[str]) -> Optional[FilingReportType]:
    if not file_text:
        return None
    text = file_text.strip()
    if not text:
        return None
    if EXCLUDE_PATTERN.search(text):
        return None
    if ANNUAL_PATTERN.search(text):
        return 'Annual'
    if QUARTERLY_PATTERN.search(text):
        return 'Quarterly'
    return None


def _parse_timestamp(
    uploaded_date: Optional[str] = None,
    manual_date: Optional[float] = None,
    authorized_date: Optional[str] = None,
) -> float:
    for raw in (uploaded_date, authorized_date):
        if raw:
            s = raw.strip()
            for fmt in ('%d %b %Y %I:%M:%S %p', '%d %b %Y', '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S%z'):
                try:
                    dt = datetime.strptime(s, fmt)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    return dt.timestamp() * 1000.0
                except ValueError:
                    pass
            try:
                dt = parsedate_to_datetime(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp() * 1000.0
            except Exception:
                pass
    if isinstance(manual_date, (int, float)):
        return float(manual_date)
    return 0.0


def extract_filing_period_info(
    file_text: str,
    report_type: FilingReportType,
    uploaded_date: Optional[str] = None,
    manual_date: Optional[float] = None,
) -> Tuple[Optional[int], Optional[str]]:
    fiscal_year_hint: Optional[int] = None
    slash_fy = re.search(r'\b(20\d{2})\s*/\s*(\d{2,4})\b', file_text)
    if slash_fy:
        start_year = int(slash_fy.group(1))
        end_part = slash_fy.group(2)
        fiscal_year_hint = (
            (start_year // 100) * 100 + int(end_part)
            if len(end_part) == 2
            else int(end_part)
        )
    else:
        yr_match = re.search(r'\b(20\d{2})\b', file_text)
        if yr_match:
            fiscal_year_hint = int(yr_match.group(1))
        else:
            ts = _parse_timestamp(uploaded_date, manual_date)
            if ts > 0:
                fiscal_year_hint = datetime.fromtimestamp(ts / 1000.0, tz=timezone.utc).year

    if report_type == 'Annual':
        return fiscal_year_hint, 'Annual'

    lower = file_text.lower()
    period_hint: Optional[str] = None
    if re.search(r'\bmarch\b|\bmar\b|31st\s+march|march\s+31', lower):
        period_hint = 'Q1'
    elif re.search(r'\bjune\b|\bjun\b|30th\s+june|june\s+30', lower):
        period_hint = 'Q2'
    elif re.search(r'\bseptember\b|\bsep\b|\bsept\b|30th\s+september|september\s+30', lower):
        period_hint = 'Q3'
    elif re.search(r'\bdecember\b|\bdec\b|31st\s+december|december\s+31', lower):
        period_hint = 'Q4'
    elif re.search(r'\b1st\s+quarter\b|\bfirst\s+quarter\b|\bq1\b', lower):
        period_hint = 'Q1'
    elif re.search(r'\b2nd\s+quarter\b|\bsecond\s+quarter\b|\bq2\b', lower):
        period_hint = 'Q2'
    elif re.search(r'\b3rd\s+quarter\b|\bthird\s+quarter\b|\bq3\b', lower):
        period_hint = 'Q3'
    elif re.search(r'\b4th\s+quarter\b|\bfourth\s+quarter\b|\bq4\b', lower):
        period_hint = 'Q4'

    return fiscal_year_hint, period_hint


def select_company_filings(
    symbol: str,
    items: List[Dict[str, Any]],
    max_annual: int = 1,
    max_quarterly: int = 4,
) -> List[SelectedFiling]:
    candidates: List[SelectedFiling] = []
    for item in items:
        raw_path = str(item.get('path') or '').strip()
        if not raw_path or not re.search(r'\.pdf$', raw_path, re.IGNORECASE):
            continue
        file_text = str(item.get('fileText') or '').strip()
        report_type = classify_filing(file_text)
        if not report_type:
            continue

        fy_hint, p_hint = extract_filing_period_info(
            file_text,
            report_type,
            item.get('uploadedDate'),
            item.get('manualDate'),
        )
        from ..extraction.period import parse_period_end_date
        period_end = parse_period_end_date(file_text) or parse_period_end_date(raw_path)
        if not period_end and report_type == 'Annual' and fy_hint:
            period_end = f'{fy_hint:04d}-12-31' if re.search(r'\b20\d{2}\b', file_text) and '/' not in file_text else (
                f'{fy_hint:04d}-03-31' if '/' in file_text else None
            )
        sort_ts = (
            _parse_timestamp(item.get('uploadedDate'), item.get('manualDate'), item.get('authorizedDate'))
            or float(item.get('id') or 0)
        )
        candidates.append(
            SelectedFiling(
                symbol=symbol,
                report_path=raw_path.lstrip('/'),
                report_type=report_type,
                file_text=file_text,
                fiscal_year_hint=fy_hint,
                period_hint=p_hint,
                period_end_date=period_end,
                uploaded_date=str(item.get('uploadedDate') or '') or None,
                sort_ts=sort_ts,
            )
        )

    candidates.sort(
        key=lambda c: (
            c.period_end_date or '',
            c.sort_ts,
            1 if re.search(r'\bamended\b|\brevised\b', c.file_text, re.IGNORECASE) else 0,
        ),
        reverse=True,
    )

    selected: List[SelectedFiling] = []
    seen_keys: Set[str] = set()
    seen_paths: Set[str] = set()
    annual_count = 0
    quarterly_count = 0

    for c in candidates:
        if c.report_path in seen_paths:
            continue
        period_key = f"{c.report_type}:{c.fiscal_year_hint or 'unk'}:{c.period_hint or c.file_text}"
        if period_key in seen_keys:
            continue
        if c.report_type == 'Annual':
            if annual_count >= max_annual:
                continue
            annual_count += 1
        else:
            if quarterly_count >= max_quarterly:
                continue
            quarterly_count += 1
        seen_paths.add(c.report_path)
        seen_keys.add(period_key)
        selected.append(c)

    return selected
