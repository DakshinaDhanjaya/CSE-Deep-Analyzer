import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple
import pymupdf
import requests
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..db.connection import get_db, transaction
from ..db.prices import get_latest_price
from ..db.reports import list_reports_by_symbol
from ..services.error_logger import log_system_error, resolve_report_errors
from .key_pool import (
    extract_token_usage,
    get_ai_control_settings,
    record_key_error,
    record_key_success,
    select_ordered_keys,
)
from .tier3_ai import _extract_json_object

QUAL_KEYWORDS = (
    'independent auditor',
    'going concern',
    'chairman',
    'chief executive',
    'management',
    'other income',
    'fair value gain',
    'revaluation',
    'contingent liabilities',
    'litigation',
    'disposal of',
    'events after',
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _norm_ws(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '').strip().lower()


def _parse_amount(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip().replace(',', '').replace(' ', '')
    if not s:
        return None
    neg = s.startswith('(') and s.endswith(')')
    if neg:
        s = s[1:-1]
    try:
        num = float(s)
        if not math.isfinite(num):
            return None
        return -abs(num) if neg else num
    except Exception:
        return None


def _parse_page(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        p = int(float(str(val).strip()))
        return p if p >= 1 else None
    except Exception:
        return None


class OneOffItem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    category: str = 'other'
    description: str = ''
    amount_lkr: Optional[float] = None
    direction: Literal['gain', 'loss'] = 'gain'
    page: Optional[int] = None
    quote: str = ''

    @model_validator(mode='before')
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        out['category'] = str(out.get('category') or 'other').strip() or 'other'
        out['description'] = str(out.get('description') or '').strip()
        out['amount_lkr'] = _parse_amount(out.get('amount_lkr'))
        d_raw = str(out.get('direction') or 'gain').strip().lower()
        out['direction'] = 'loss' if 'loss' in d_raw or 'expense' in d_raw or 'write' in d_raw else 'gain'
        out['page'] = _parse_page(out.get('page'))
        out['quote'] = str(out.get('quote') or '').strip()
        return out


class RedFlagItem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    severity: Literal['high', 'medium', 'low'] = 'medium'
    category: Literal['audit_opinion', 'going_concern', 'litigation', 'debt_covenant', 'related_party', 'other'] = 'other'
    summary: str = ''
    page: Optional[int] = None
    quote: str = ''

    @model_validator(mode='before')
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        sev = str(out.get('severity') or 'medium').strip().lower()
        out['severity'] = sev if sev in ('high', 'medium', 'low') else 'medium'
        cat = str(out.get('category') or 'other').strip().lower()
        allowed_cats = ('audit_opinion', 'going_concern', 'litigation', 'debt_covenant', 'related_party', 'other')
        out['category'] = cat if cat in allowed_cats else 'other'
        out['summary'] = str(out.get('summary') or '').strip()
        out['page'] = _parse_page(out.get('page'))
        out['quote'] = str(out.get('quote') or '').strip()
        return out


class CatalystItem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    summary: str = ''
    page: Optional[int] = None
    quote: str = ''

    @model_validator(mode='before')
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        out['summary'] = str(out.get('summary') or '').strip()
        out['page'] = _parse_page(out.get('page'))
        out['quote'] = str(out.get('quote') or '').strip()
        return out


class QualitativeScanPayload(BaseModel):
    model_config = ConfigDict(extra='ignore')
    one_off_items: List[OneOffItem] = Field(default_factory=list)
    red_flags: List[RedFlagItem] = Field(default_factory=list)
    catalysts: List[CatalystItem] = Field(default_factory=list)
    overall_risk_level: Literal['clean', 'watch', 'high_risk'] = 'clean'
    summary_short: str = ''

    @model_validator(mode='before')
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for k in ('one_off_items', 'red_flags', 'catalysts'):
            if not isinstance(out.get(k), list):
                out[k] = []
        out['catalysts'] = out['catalysts'][:3]
        rl = str(out.get('overall_risk_level') or 'clean').strip().lower()
        out['overall_risk_level'] = rl if rl in ('clean', 'watch', 'high_risk') else 'clean'
        out['summary_short'] = str(out.get('summary_short') or '').strip()
        return out


def select_qualitative_pages(pdf_path: str, max_pages: int = 6) -> Dict[str, Any]:
    doc = pymupdf.open(pdf_path)
    try:
        num_pages = len(doc)
        scored: List[Tuple[int, int]] = []
        all_texts: Dict[int, str] = {}
        for pidx in range(min(num_pages, 60)):
            raw = doc[pidx].get_text('text') or ''
            cleaned = re.sub(r'[ \t]+', ' ', raw).strip()
            all_texts[pidx + 1] = cleaned
            low = cleaned.lower()
            sc = sum(2 if kw in ('independent auditor', 'going concern', 'fair value gain', 'contingent liabilities', 'litigation') else 1 for kw in QUAL_KEYWORDS if kw in low)
            if sc > 0:
                scored.append((sc, pidx + 1))

        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen = sorted([p for _, p in scored[:max_pages]])
        if not chosen and num_pages > 0:
            chosen = list(range(1, min(num_pages, max_pages) + 1))

        page_texts = {p: all_texts.get(p, '') for p in chosen}

        def _pack(budget: int) -> str:
            if not chosen:
                return ''
            per_page = max(600, budget // len(chosen))
            chunks: List[str] = []
            for p in chosen:
                txt = page_texts.get(p, '')
                if len(txt) > per_page:
                    txt = txt[:per_page]
                chunks.append(f'--- PAGE {p} ---\n{txt}')
            joined = '\n\n'.join(chunks)
            return joined[:budget] if len(joined) > budget else joined

        return {
            'num_pages': num_pages,
            'pages': chosen,
            'page_texts': page_texts,
            'compact_text': _pack(9000),
            'large_text': _pack(20000),
        }
    finally:
        doc.close()


def ground_qualitative_payload(
    payload: QualitativeScanPayload,
    page_texts: Dict[int, str],
    num_pages: int,
) -> Tuple[QualitativeScanPayload, Optional[float]]:
    norm_pages = {p: _norm_ws(t) for p, t in page_texts.items()}
    norm_all = ' '.join(norm_pages.values())

    def _is_grounded(page: Optional[int], quote: str) -> bool:
        if page is None or page < 1 or (num_pages > 0 and page > num_pages):
            return False
        q = _norm_ws(quote)
        if len(q) < 8:
            return False
        ptxt = norm_pages.get(page, '')
        if ptxt and q in ptxt:
            return True
        return q in norm_all

    g_one_offs = [item for item in payload.one_off_items if _is_grounded(item.page, item.quote)]
    g_flags = [item for item in payload.red_flags if _is_grounded(item.page, item.quote)]
    g_cats = [item for item in payload.catalysts if _is_grounded(item.page, item.quote)][:3]

    net_vals: List[float] = []
    for item in g_one_offs:
        if item.amount_lkr is not None:
            mag = abs(float(item.amount_lkr))
            net_vals.append(-mag if item.direction == 'loss' else mag)
    total_net: Optional[float] = round(sum(net_vals), 2) if net_vals else None

    if any(f.severity == 'high' for f in g_flags):
        risk: Literal['clean', 'watch', 'high_risk'] = 'high_risk'
    elif g_flags or g_one_offs:
        risk = 'watch'
    else:
        risk = 'clean'

    cleaned = QualitativeScanPayload(
        one_off_items=g_one_offs,
        red_flags=g_flags,
        catalysts=g_cats,
        overall_risk_level=risk,
        summary_short=payload.summary_short or ('No material red flags or one-off distortions detected.' if risk == 'clean' else ''),
    )
    return cleaned, total_net


def _build_qualitative_prompt(symbol: str, fiscal_year: int, period: str, text_block: str) -> str:
    return (
        f'Analyze qualitative notes, auditor remarks, and non-operating items for Sri Lankan CSE stock {symbol} ({fiscal_year} {period}).\n'
        'Extract ONLY items explicitly supported by a verbatim quote and exact PAGE number from --- PAGE X ---:\n'
        '1. one_off_items: non-recurring gains/losses (e.g. disposal gain/loss, fair value gain on investment property, revaluation surplus/deficit, impairment reversal, bargain purchase, restructuring). Convert Rs.\'000 or Rs.Mn into full LKR in amount_lkr when stated.\n'
        '2. red_flags: qualified/adverse audit opinions, going concern warnings, material litigation, debt covenant breaches, or unusual related-party transactions.\n'
        '3. catalysts: up to 3 concise growth/expansion/margin catalysts from Chairman/CEO/Management commentary.\n'
        'Return ONLY compact minified JSON with zero prose:\n'
        '{"one_off_items":[{"category":str,"description":str,"amount_lkr":float|null,"direction":"gain"|"loss","page":int,"quote":str}],'
        '"red_flags":[{"severity":"high"|"medium"|"low","category":"audit_opinion"|"going_concern"|"litigation"|"debt_covenant"|"related_party"|"other","summary":str,"page":int,"quote":str}],'
        '"catalysts":[{"summary":str,"page":int,"quote":str}],'
        '"overall_risk_level":"clean"|"watch"|"high_risk","summary_short":str}\n\n'
        + text_block
    )


def _call_qualitative_ai(
    symbol: str,
    fiscal_year: int,
    period: str,
    ctx: Dict[str, Any],
) -> Tuple[Optional[QualitativeScanPayload], Optional[str], Optional[str]]:
    ordered_keys = select_ordered_keys(is_image_only=False)
    if not ordered_keys:
        return None, None, 'no_eligible_api_keys'

    prompt_compact = _build_qualitative_prompt(symbol, fiscal_year, period, ctx['compact_text'])
    prompt_large = _build_qualitative_prompt(symbol, fiscal_year, period, ctx['large_text'])
    last_err = ''

    max_attempts = 1 + min(3, max(0, len(ordered_keys) - 1))
    for krec in ordered_keys[:max_attempts]:
        kid = int(krec['id'])
        prov = krec['provider']
        secret = krec['api_key']
        model = krec['model']
        active_prompt = prompt_compact if prov == 'groq' else prompt_large
        try:
            if prov == 'gemini':
                endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
                resp = requests.post(
                    endpoint,
                    headers={'x-goog-api-key': secret, 'Content-Type': 'application/json'},
                    json={
                        'contents': [{'parts': [{'text': active_prompt}]}],
                        'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.0, 'maxOutputTokens': 3072},
                    },
                    timeout=60,
                )
                if resp.status_code == 400:
                    resp = requests.post(
                        endpoint,
                        headers={'x-goog-api-key': secret, 'Content-Type': 'application/json'},
                        json={
                            'contents': [{'parts': [{'text': active_prompt}]}],
                            'generationConfig': {'temperature': 0.0, 'maxOutputTokens': 3072},
                        },
                        timeout=60,
                    )
                hdrs = dict(resp.headers)
                if resp.status_code >= 400:
                    err = RuntimeError(f'HTTP {resp.status_code}: {resp.text[:220]}')
                    setattr(err, 'status_code', resp.status_code)
                    setattr(err, 'headers', hdrs)
                    raise err
                j = resp.json()
                cand_parts = (((j.get('candidates') or [{}])[0].get('content') or {}).get('parts') or [])
                raw_txt = ''.join(str(p.get('text') or '') for p in cand_parts)
                p_tok, o_tok, toks = extract_token_usage(j, 'gemini', fallback_prompt_chars=len(active_prompt), fallback_output_chars=len(raw_txt))
                record_key_success(kid, tokens_used=toks, headers=hdrs, model=model, prompt_tokens=p_tok, output_tokens=o_tok)
            else:
                endpoint = (
                    'https://api.groq.com/openai/v1/chat/completions'
                    if prov == 'groq'
                    else 'https://openrouter.ai/api/v1/chat/completions'
                )
                headers = {'Authorization': f'Bearer {secret}', 'Content-Type': 'application/json'}
                if prov == 'openrouter':
                    headers.update({'HTTP-Referer': 'https://localhost', 'X-Title': 'CSE Analyst Desktop'})
                body: Dict[str, Any] = {
                    'model': model,
                    'temperature': 0.0,
                    'max_tokens': 3072,
                    'response_format': {'type': 'json_object'},
                    'messages': [
                        {'role': 'system', 'content': 'Output valid JSON only.'},
                        {'role': 'user', 'content': active_prompt},
                    ],
                }
                if prov == 'groq' and ('gpt-oss' in model.lower() or 'qwen' in model.lower()):
                    body['reasoning_effort'] = 'low'
                resp = requests.post(endpoint, headers=headers, json=body, timeout=45)
                hdrs = dict(resp.headers)
                if resp.status_code >= 400:
                    err = RuntimeError(f'HTTP {resp.status_code}: {resp.text[:220]}')
                    setattr(err, 'status_code', resp.status_code)
                    setattr(err, 'headers', hdrs)
                    raise err
                j = resp.json()
                raw_txt = j['choices'][0]['message']['content']
                p_tok, o_tok, toks = extract_token_usage(j, prov, fallback_prompt_chars=len(active_prompt), fallback_output_chars=len(raw_txt))
                record_key_success(kid, tokens_used=toks, headers=hdrs, model=model, prompt_tokens=p_tok, output_tokens=o_tok)

            data = _extract_json_object(raw_txt)
            if not data:
                last_err = f'{prov} returned non-JSON output'
                continue
            return QualitativeScanPayload(**data), f'{prov}:{model}', None
        except Exception as exc:
            last_err = str(exc)
            sc = getattr(exc, 'status_code', None)
            # Only penalize the key for HTTP/network errors, not 200 OK JSON parse errors
            if sc is not None or not isinstance(exc, ValueError):
                record_key_error(kid, sc, last_err, headers=getattr(exc, 'headers', None), model=model)

    return None, None, last_err or 'all_providers_failed'


def compute_normalized_metrics(
    reported_net_profit: Optional[float],
    total_one_off_net_lkr: Optional[float],
    market_cap: Optional[float] = None,
    price: Optional[float] = None,
    shares: Optional[float] = None,
) -> Dict[str, Any]:
    if (
        reported_net_profit is None
        or not math.isfinite(reported_net_profit)
        or abs(reported_net_profit) < 1e-6
        or total_one_off_net_lkr is None
        or not math.isfinite(total_one_off_net_lkr)
    ):
        return {
            'reported_net_profit': reported_net_profit,
            'normalized_net_profit': None,
            'one_off_impact_pct': None,
            'has_material_one_off': False,
            'reported_pe': None,
            'normalized_pe': None,
        }

    impact_pct = round((abs(total_one_off_net_lkr) / abs(reported_net_profit)) * 100.0, 1)
    is_material = impact_pct >= 10.0
    mcap = market_cap if (market_cap and market_cap > 0) else (price * shares if (price and shares and price > 0 and shares > 0) else None)
    rep_pe = round(mcap / reported_net_profit, 2) if (mcap and reported_net_profit > 0) else None
    if not is_material:
        return {
            'reported_net_profit': reported_net_profit,
            'normalized_net_profit': None,
            'one_off_impact_pct': impact_pct,
            'has_material_one_off': False,
            'reported_pe': rep_pe,
            'normalized_pe': None,
        }

    norm_profit = reported_net_profit - total_one_off_net_lkr
    norm_pe = round(mcap / norm_profit, 2) if (mcap and norm_profit > 0) else None
    return {
        'reported_net_profit': reported_net_profit,
        'normalized_net_profit': norm_profit,
        'one_off_impact_pct': impact_pct,
        'has_material_one_off': True,
        'reported_pe': rep_pe,
        'normalized_pe': norm_pe,
    }


def _serialize_scan_row(row: Any) -> Dict[str, Any]:
    one_offs = json.loads(row['one_off_items_json'] or '[]')
    flags = json.loads(row['red_flags_json'] or '[]')
    cats = json.loads(row['catalysts_json'] or '[]')
    return {
        'id': row['id'],
        'report_id': row['report_id'],
        'ticker': row['ticker'],
        'scanned_at': row['scanned_at'],
        'provider_model': row['provider_model'],
        'status': row['status'],
        'error_message': row['error_message'],
        'one_off_items': one_offs,
        'total_one_off_net_lkr': row['total_one_off_net_lkr'],
        'red_flags': flags,
        'catalysts': cats,
        'overall_risk_level': row['overall_risk_level'],
        'summary_short': row['summary_short'],
    }


def get_latest_qualitative_scan(ticker: str) -> Optional[Dict[str, Any]]:
    db = get_db()
    row = db.execute(
        """
        SELECT * FROM report_qualitative_scans
        WHERE ticker = ?
        ORDER BY scanned_at DESC, id DESC
        LIMIT 1
        """,
        (ticker.upper(),),
    ).fetchone()
    return _serialize_scan_row(row) if row is not None else None


def get_qualitative_with_normalized_for_ticker(ticker: str) -> Dict[str, Any]:
    clean = ticker.upper()
    scan = get_latest_qualitative_scan(clean)
    db = get_db()
    comp_row = db.execute('SELECT market_cap, quantity_issued FROM companies WHERE symbol = ?', (clean,)).fetchone()
    px = get_latest_price(clean)
    reports = [r for r in list_reports_by_symbol(clean) if r.extraction_status == 'auto_verified']
    latest_net_profit: Optional[float] = None
    if reports:
        annuals = [r for r in reports if (r.period or '').lower() == 'annual']
        target_rep = annuals[0] if annuals else reports[0]
        latest_net_profit = target_rep.net_profit
    norm = compute_normalized_metrics(
        reported_net_profit=latest_net_profit,
        total_one_off_net_lkr=scan['total_one_off_net_lkr'] if scan else None,
        market_cap=float(comp_row['market_cap']) if comp_row and comp_row['market_cap'] is not None else None,
        price=px.close if px else None,
        shares=float(comp_row['quantity_issued']) if comp_row and comp_row['quantity_issued'] is not None else None,
    )
    return {
        'ticker': clean,
        'scan': scan,
        'normalized': norm,
    }


def list_latest_qualitative_summary_map() -> Dict[str, Dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        """
        SELECT s.ticker, s.overall_risk_level, s.red_flags_json, s.catalysts_json,
               s.one_off_items_json, s.total_one_off_net_lkr, s.summary_short,
               s.provider_model, s.scanned_at,
               (SELECT r.net_profit FROM reports r
                WHERE r.symbol = s.ticker AND r.extraction_status = 'auto_verified'
                ORDER BY CASE WHEN LOWER(r.period) = 'annual' THEN 0 ELSE 1 END, r.fiscal_year DESC
                LIMIT 1) AS rep_net_profit
        FROM report_qualitative_scans s
        INNER JOIN (
            SELECT ticker, MAX(id) AS max_id
            FROM report_qualitative_scans
            WHERE status = 'completed'
            GROUP BY ticker
        ) latest ON s.id = latest.max_id
        """
    ).fetchall()
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        flags = json.loads(r['red_flags_json'] or '[]')
        try:
            catalysts = json.loads(r['catalysts_json'] or '[]')
        except Exception:
            catalysts = []
        try:
            one_offs = json.loads(r['one_off_items_json'] or '[]')
        except Exception:
            one_offs = []
        net_p = r['rep_net_profit']
        one_off = r['total_one_off_net_lkr']
        has_mat = bool(
            net_p is not None
            and abs(float(net_p)) > 1e-6
            and one_off is not None
            and (abs(float(one_off)) / abs(float(net_p))) * 100.0 >= 10.0
        )
        out[r['ticker']] = {
            'overall_risk_level': r['overall_risk_level'],
            'red_flag_count': len(flags),
            'has_material_one_off': has_mat,
            'total_one_off_net_lkr': float(one_off) if one_off is not None else None,
            'reported_net_profit': float(net_p) if net_p is not None else None,
            'summary_short': r['summary_short'],
            'red_flags': flags if isinstance(flags, list) else [],
            'catalysts': catalysts if isinstance(catalysts, list) else [],
            'one_off_items': one_offs if isinstance(one_offs, list) else [],
            'provider_model': r['provider_model'],
            'scanned_at': r['scanned_at'],
        }
    return out


def scan_report_qualitative(
    ticker: str,
    report_id: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    clean = ticker.upper()
    db = get_db()
    if report_id:
        rep = db.execute('SELECT * FROM reports WHERE id = ?', (report_id,)).fetchone()
    else:
        rep = db.execute(
            """
            SELECT * FROM reports
            WHERE symbol = ? AND extraction_status = 'auto_verified' AND pdf_path IS NOT NULL AND pdf_path != ''
            ORDER BY CASE WHEN LOWER(period) = 'annual' THEN 0 ELSE 1 END, fiscal_year DESC, period_end_date DESC
            LIMIT 1
            """,
            (clean,),
        ).fetchone()
    if rep is None or not rep['pdf_path']:
        raise ValueError(f'No verified PDF report found for {clean}')

    rid = str(rep['id'])
    if not force:
        existing = db.execute(
            "SELECT * FROM report_qualitative_scans WHERE report_id = ? AND status = 'completed'",
            (rid,),
        ).fetchone()
        if existing is not None:
            return get_qualitative_with_normalized_for_ticker(clean)

    ctx = select_qualitative_pages(str(rep['pdf_path']), max_pages=6)
    payload, prov_model, err_msg = _call_qualitative_ai(
        clean,
        int(rep['fiscal_year']),
        str(rep['period']),
        ctx,
    )
    now_iso = _now_iso()
    if payload is None:
        with transaction(db):
            db.execute(
                """
                INSERT INTO report_qualitative_scans (
                    report_id, ticker, scanned_at, provider_model, status, error_message
                ) VALUES (?, ?, ?, ?, 'failed', ?)
                ON CONFLICT(report_id) DO UPDATE SET
                    scanned_at = excluded.scanned_at,
                    provider_model = excluded.provider_model,
                    status = 'failed',
                    error_message = excluded.error_message
                """,
                (rid, clean, now_iso, prov_model, (err_msg or 'scan_failed')[:240]),
            )
            _qcols = {r[1] for r in db.execute('PRAGMA table_info(report_qualitative_scans)').fetchall()}
            if 'sync_status' in _qcols:
                db.execute(
                    "UPDATE report_qualitative_scans SET sync_status = 'pending', updated_at = ? WHERE report_id = ?",
                    (now_iso, rid),
                )
        log_system_error(
            source='qualitative_scan',
            stage='api_call',
            ticker=clean,
            report_id=rid,
            period_label=f"{rep['fiscal_year']} {rep['period']}",
            provider=prov_model,
            error_message=err_msg or 'scan_failed',
        )
        raise RuntimeError(err_msg or 'Qualitative scan failed')

    grounded, total_net = ground_qualitative_payload(payload, ctx['page_texts'], ctx['num_pages'])
    with transaction(db):
        db.execute(
            """
            INSERT INTO report_qualitative_scans (
                report_id, ticker, scanned_at, provider_model, status, error_message,
                one_off_items_json, total_one_off_net_lkr, red_flags_json, catalysts_json,
                overall_risk_level, summary_short
            ) VALUES (?, ?, ?, ?, 'completed', NULL, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
                scanned_at = excluded.scanned_at,
                provider_model = excluded.provider_model,
                status = 'completed',
                error_message = NULL,
                one_off_items_json = excluded.one_off_items_json,
                total_one_off_net_lkr = excluded.total_one_off_net_lkr,
                red_flags_json = excluded.red_flags_json,
                catalysts_json = excluded.catalysts_json,
                overall_risk_level = excluded.overall_risk_level,
                summary_short = excluded.summary_short
            """,
            (
                rid,
                clean,
                now_iso,
                prov_model,
                json.dumps([i.model_dump() for i in grounded.one_off_items]),
                total_net,
                json.dumps([f.model_dump() for f in grounded.red_flags]),
                json.dumps([c.model_dump() for c in grounded.catalysts]),
                grounded.overall_risk_level,
                grounded.summary_short,
            ),
        )
        _qcols = {r[1] for r in db.execute('PRAGMA table_info(report_qualitative_scans)').fetchall()}
        if 'sync_status' in _qcols:
            db.execute(
                "UPDATE report_qualitative_scans SET sync_status = 'pending', updated_at = ? WHERE report_id = ?",
                (now_iso, rid),
            )
    resolve_report_errors(rid, 'qualitative_scan')
    return get_qualitative_with_normalized_for_ticker(clean)
