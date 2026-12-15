import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pymupdf
import requests
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, field_validator

from server.db.connection import close_db, get_db
from server.db.pipelines import get_gemini_extraction_by_hash, upsert_gemini_extraction
from server.extraction.units import parse_header_unit
from server.services.cse_client import BROWSER_HEADERS
from server.services.pdf_cache import CSE_CDN_BASE, is_valid_pdf_buffer

CSE_API_URL = 'https://www.cse.lk/api/getFinancialAnnouncement'
SL_TZ = timezone(timedelta(hours=5, minutes=30))
STATEMENT_KEYWORDS = (
    'statement of profit or loss',
    'income statement',
    'statement of comprehensive income',
    'statement of financial position',
    'balance sheet',
)
DEFAULT_HEADERS = dict(BROWSER_HEADERS)
NUMERIC_TOKEN_RE = re.compile(r'\(?\d[\d,]*(?:\.\d+)?\)?')


def parse_accounting_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text in ('-', '--', 'N/A', 'nil', 'NIL'):
        return None
    negative = text.startswith('(') and text.endswith(')')
    cleaned = re.sub(r'[,()\s]', '', text)
    try:
        num = float(cleaned)
    except ValueError:
        return None
    return -abs(num) if negative else num


class FinancialMetrics(BaseModel):
    report_period: Optional[str] = Field(default=None, description='Fiscal period or period end date from statement header')
    units_scale: Optional[str] = Field(default=None, description='Reported unit scale such as Rs., Rs. 000, or Rs. Mn')
    revenue: Optional[float] = Field(default=None, description='Total revenue / turnover / interest income')
    gross_profit: Optional[float] = Field(default=None, description='Gross profit')
    operating_profit_ebit: Optional[float] = Field(default=None, description='Operating profit / EBIT / results from operating activities')
    finance_cost: Optional[float] = Field(default=None, description='Finance cost / interest expense')
    profit_before_tax: Optional[float] = Field(default=None, description='Profit before tax')
    net_profit: Optional[float] = Field(default=None, description='Profit for the period / net profit')
    total_assets: Optional[float] = Field(default=None, description='Total assets')
    total_liabilities: Optional[float] = Field(default=None, description='Total liabilities')
    total_equity: Optional[float] = Field(default=None, description='Total equity')
    basic_eps: Optional[float] = Field(default=None, description='Basic earnings per share')

    @field_validator(
        'revenue',
        'gross_profit',
        'operating_profit_ebit',
        'finance_cost',
        'profit_before_tax',
        'net_profit',
        'total_assets',
        'total_liabilities',
        'total_equity',
        'basic_eps',
        mode='before',
    )
    @classmethod
    def _coerce_accounting_float(cls, value: Any) -> Optional[float]:
        return parse_accounting_number(value)


def resolve_pdf_url(raw_path: str) -> str:
    clean = raw_path.strip()
    if clean.startswith('http://') or clean.startswith('https://'):
        return clean
    return f'{CSE_CDN_BASE}{clean.lstrip("/")}'


def fetch_latest_announcements(
    session: requests.Session,
    days_back: int = 30,
    symbol_filter: Optional[str] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    now_sl = datetime.now(SL_TZ)
    payload = {
        'fromDate': (now_sl - timedelta(days=days_back)).strftime('%Y-%m-%d'),
        'toDate': now_sl.strftime('%Y-%m-%d'),
    }
    headers = {**DEFAULT_HEADERS, 'Content-Type': 'application/x-www-form-urlencoded'}
    response = session.post(CSE_API_URL, data=payload, headers=headers, timeout=25)
    response.raise_for_status()
    data = response.json()

    items: List[Dict[str, Any]] = []
    if isinstance(data, list):
        items = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        for key in ('reqFinancialAnnouncemnets', 'reqFinancialAnnouncements', 'data'):
            if isinstance(data.get(key), list):
                items = [x for x in data[key] if isinstance(x, dict)]
                break

    target = symbol_filter.strip().upper() if symbol_filter else None
    results: List[Dict[str, Any]] = []
    for item in items:
        raw_path = str(item.get('path') or '').strip()
        sym = str(item.get('symbol') or '').strip().upper()
        if not raw_path or not sym or not raw_path.lower().endswith('.pdf'):
            continue
        if target and not sym.startswith(target.split('.')[0]):
            continue
        file_text = str(item.get('fileText') or '')
        if 'annual' in file_text.lower():
            continue
        results.append(
            {
                'symbol': sym,
                'file_text': file_text,
                'filing_date': str(item.get('manualDate') or item.get('uploadedDate') or ''),
                'pdf_url': resolve_pdf_url(raw_path),
            }
        )
        if len(results) >= limit:
            break
    return results


def download_pdf_bytes(session: requests.Session, pdf_url: str) -> bytes:
    response = session.get(pdf_url, headers=DEFAULT_HEADERS, timeout=45)
    response.raise_for_status()
    return response.content


def has_any_metric(metrics: FinancialMetrics) -> bool:
    return any(
        getattr(metrics, field) is not None
        for field in (
            'revenue',
            'gross_profit',
            'operating_profit_ebit',
            'finance_cost',
            'profit_before_tax',
            'net_profit',
            'total_assets',
            'total_liabilities',
            'total_equity',
            'basic_eps',
        )
    )


def extract_filtered_statement_text(pdf_bytes: bytes) -> str:
    if not is_valid_pdf_buffer(pdf_bytes):
        return ''
    doc = pymupdf.open(stream=pdf_bytes, filetype='pdf')
    matched_pages: List[str] = []
    try:
        for page_index in range(len(doc)):
            page_text = doc[page_index].get_text('text') or ''
            compact = ''.join(page_text.split())
            if len(compact) < 120:
                continue
            lower_text = page_text.lower()
            if not any(kw in lower_text for kw in STATEMENT_KEYWORDS):
                continue
            if len(NUMERIC_TOKEN_RE.findall(page_text)) < 5:
                continue
            matched_pages.append(f'--- PAGE {page_index + 1} ---\n{page_text}')
    finally:
        doc.close()
    return '\n\n'.join(matched_pages)


def extract_metrics_with_gemini(
    client: genai.Client,
    symbol: str,
    file_text: str,
    filtered_text: str,
    model_name: str = 'gemini-3.5-flash-lite',
) -> FinancialMetrics:
    prompt = (
        f'Extract the latest Group (or Company if Group is unavailable) quarterly financial metrics '
        f'for {symbol} ({file_text}). Convert parenthesized numbers such as (2,591,656) into negative '
        f'floats. Return exact printed numeric values without scaling units.\n\n'
        f'{filtered_text}'
    )
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type='application/json',
            response_schema=FinancialMetrics,
        ),
    )
    return FinancialMetrics.model_validate_json(response.text)


def extract_metrics_with_gemini_pdf_fallback(
    client: genai.Client,
    symbol: str,
    file_text: str,
    pdf_bytes: bytes,
    model_name: str = 'gemini-3.5-flash-lite',
) -> FinancialMetrics:
    prompt = (
        f'Extract the latest Group (or Company if Group is unavailable) financial metrics '
        f'for {symbol} ({file_text}) from this PDF. Convert parenthesized numbers such as '
        f'(2,591,656) into negative floats. Return exact printed numeric values without scaling units.'
    )
    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=pdf_bytes, mime_type='application/pdf'),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type='application/json',
            response_schema=FinancialMetrics,
        ),
    )
    return FinancialMetrics.model_validate_json(response.text)


def extract_pdf_bytes_with_gemini_fallback(
    pdf_bytes: bytes,
    symbol: str,
    file_text: str,
    filing_date: str,
    pdf_url: str,
    model_name: str = 'gemini-3.5-flash-lite',
) -> Optional[Dict[str, Any]]:
    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key or not is_valid_pdf_buffer(pdf_bytes):
        return None
    content_hash = hashlib.sha256(pdf_bytes).hexdigest()
    existing = get_gemini_extraction_by_hash(content_hash)
    if existing is not None:
        return existing
    genai_client = genai.Client(api_key=api_key)
    filtered_text = extract_filtered_statement_text(pdf_bytes)
    if filtered_text.strip():
        metrics = extract_metrics_with_gemini(
            client=genai_client,
            symbol=symbol,
            file_text=file_text,
            filtered_text=filtered_text,
            model_name=model_name,
        )
    else:
        metrics = extract_metrics_with_gemini_pdf_fallback(
            client=genai_client,
            symbol=symbol,
            file_text=file_text,
            pdf_bytes=pdf_bytes,
            model_name=model_name,
        )
    if not has_any_metric(metrics):
        return None
    detected_mult, detected_label = parse_header_unit(metrics.units_scale or filtered_text)
    record = {
        'symbol': symbol,
        'file_text': file_text,
        'filing_date': filing_date,
        'pdf_url': pdf_url,
        'content_hash': content_hash,
        **metrics.model_dump(),
        'units_scale': metrics.units_scale or detected_label,
        'units_multiplier': int(detected_mult or 1),
        'extracted_at': datetime.now(SL_TZ).isoformat(),
    }
    upsert_gemini_extraction(record)
    return record


def run_pipeline(
    symbol: Optional[str],
    days_back: int,
    limit: int,
    output_dir: Path,
    model_name: str = 'gemini-3.5-flash-lite',
    delay_sec: float = 1.5,
    use_pdf_vision: bool = True,
    bridge_to_reports: bool = False,
) -> Path:
    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key:
        raise RuntimeError('GEMINI_API_KEY environment variable is required.')

    genai_client = genai.Client(api_key=api_key)
    session = requests.Session()
    get_db()

    now_sl = datetime.now(SL_TZ)
    stamp = now_sl.strftime('%Y%m%d_%H%M%S')
    records: List[Dict[str, Any]] = []

    try:
        announcements = fetch_latest_announcements(
            session=session,
            days_back=days_back,
            symbol_filter=symbol,
            limit=limit,
        )
        for idx, ann in enumerate(announcements):
            if idx > 0:
                time.sleep(delay_sec)
            pdf_bytes = download_pdf_bytes(session, ann['pdf_url'])
            if not is_valid_pdf_buffer(pdf_bytes):
                continue
            content_hash = hashlib.sha256(pdf_bytes).hexdigest()
            existing = get_gemini_extraction_by_hash(content_hash)
            if existing is not None:
                records.append(existing)
                continue
            filtered_text = extract_filtered_statement_text(pdf_bytes)
            if filtered_text.strip():
                metrics = extract_metrics_with_gemini(
                    client=genai_client,
                    symbol=ann['symbol'],
                    file_text=ann['file_text'],
                    filtered_text=filtered_text,
                    model_name=model_name,
                )
            elif use_pdf_vision:
                metrics = extract_metrics_with_gemini_pdf_fallback(
                    client=genai_client,
                    symbol=ann['symbol'],
                    file_text=ann['file_text'],
                    pdf_bytes=pdf_bytes,
                    model_name=model_name,
                )
            else:
                continue
            if not has_any_metric(metrics):
                continue
            detected_mult, detected_label = parse_header_unit(metrics.units_scale or filtered_text)
            record = {
                'symbol': ann['symbol'],
                'file_text': ann['file_text'],
                'filing_date': ann['filing_date'],
                'pdf_url': ann['pdf_url'],
                'content_hash': content_hash,
                **metrics.model_dump(),
                'units_scale': metrics.units_scale or detected_label,
                'units_multiplier': int(detected_mult or 1),
                'extracted_at': datetime.now(SL_TZ).isoformat(),
            }
            upsert_gemini_extraction(record)
            if bridge_to_reports:
                from server.db.companies import get_company_by_symbol
                from server.db.prices import get_prices_by_symbol
                from server.extraction.pipeline import bridge_gemini_extraction_to_report

                comp = get_company_by_symbol(ann['symbol'])
                if comp is not None:
                    bridge_gemini_extraction_to_report(
                        record,
                        company=comp,
                        prices=get_prices_by_symbol(ann['symbol'], 120),
                        recompute=False,
                    )
            records.append(record)
    finally:
        close_db()
        session.close()

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f'financials_{stamp}.json'
    json_path.write_text(json.dumps(records, indent=2), encoding='utf-8')
    return json_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Extract CSE quarterly financials using PyMuPDF and Gemini 2.5 Flash.')
    parser.add_argument('--symbol', type=str, default=None, help='Optional symbol filter (e.g. AEL.N0000).')
    parser.add_argument('--days-back', type=int, default=30, help='Lookback window in days for announcements.')
    parser.add_argument('--limit', type=int, default=5, help='Maximum number of PDFs to process.')
    parser.add_argument('--output-dir', type=Path, default=Path('data/exports/gemini_financials'), help='Output directory.')
    parser.add_argument('--model', type=str, default='gemini-3.5-flash-lite', help='Gemini model name.')
    parser.add_argument('--bridge-reports', action='store_true', help='Validate and bridge extracted rows into reports.')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    json_path = run_pipeline(
        symbol=args.symbol,
        days_back=args.days_back,
        limit=args.limit,
        output_dir=args.output_dir,
        model_name=args.model,
        bridge_to_reports=args.bridge_reports,
    )
    print(json_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
