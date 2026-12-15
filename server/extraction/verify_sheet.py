import html
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import pymupdf
from .models import ExtractionResult, ValueProvenance

AUDIT_FIELDS: Tuple[str, ...] = (
    'total_assets',
    'total_equity',
    'total_liabilities',
    'revenue',
    'profit_for_period',
    'profit_attributable_owners',
    'eps_basic',
    'operating_cash_flow',
)


def _fmt_value(field: str, val: Optional[float]) -> str:
    if val is None:
        return 'MISSING'
    if field in ('eps_basic', 'eps_diluted'):
        return f'{val:,.2f}'
    return f'{val:,.0f}'


def _render_row_crop(
    doc: pymupdf.Document,
    prov: ValueProvenance,
    out_path: Path,
) -> bool:
    if prov.page_index < 1 or prov.page_index > len(doc):
        return False
    if len(prov.bbox) != 4:
        return False
    page = doc[prov.page_index - 1]
    page_rect = page.rect
    vx0, vy0, vx1, vy1 = prov.bbox
    x0 = max(16.0, float(page_rect.x0) + 12.0)
    x1 = min(float(page_rect.x1) - 12.0, max(vx1 + 24.0, float(page_rect.x1) * 0.92))
    y0 = max(float(page_rect.y0), vy0 - 12.0)
    y1 = min(float(page_rect.y1), vy1 + 12.0)
    if x1 <= x0 or y1 <= y0:
        return False
    clip = pymupdf.Rect(x0, y0, x1, y1)
    pix = page.get_pixmap(clip=clip, matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out_path))
    return True


def generate_verification_sheets(
    results: List[ExtractionResult],
    output_dir: Path = Path('data/reports/verify'),
    new_keys: Optional[Set[Tuple[str, Optional[int], Optional[str]]]] = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_rows_html: List[str] = []

    for idx, res in enumerate(results):
        sym_safe = (res.symbol or f'UNKNOWN_{idx}').replace('.', '_')
        slug = f'{idx + 1:02d}_{sym_safe}_{res.fiscal_year or "NA"}_{res.period or "NA"}'
        report_dir = output_dir / slug
        crops_dir = report_dir / 'crops'
        report_dir.mkdir(parents=True, exist_ok=True)
        crops_dir.mkdir(parents=True, exist_ok=True)

        level_prefix = res.level.lower()
        primary = res.group_current if res.level == 'Group' else res.company_current
        vi = res.validator_inputs

        doc: Optional[pymupdf.Document] = None
        if Path(res.pdf_path).exists():
            doc = pymupdf.open(res.pdf_path)

        field_rows_html: List[str] = []
        try:
            for field in AUDIT_FIELDS:
                val = primary.get(field)
                prov = res.provenance.get(f'{level_prefix}.current.{field}')
                crop_cell = '<em>No bounding box</em>'
                page_info = '-'
                line_text = '-'
                if prov is not None:
                    page_info = f'PDF p.{prov.page_index}' + (
                        f' (Printed {prov.printed_page_label})' if prov.printed_page_label else ''
                    )
                    line_text = html.escape(prov.source_line_text)
                    crop_file = crops_dir / f'{field}.png'
                    if doc is not None and _render_row_crop(doc, prov, crop_file):
                        crop_cell = f'<img src="crops/{field}.png" alt="{field}" style="max-width:680px;height:auto;border:1px solid #d1d5db;border-radius:4px;" />'
                field_rows_html.append(
                    f'<tr>'
                    f'<td><strong>{html.escape(field)}</strong></td>'
                    f'<td style="text-align:right;font-family:monospace;">{html.escape(_fmt_value(field, val))}</td>'
                    f'<td>{html.escape(page_info)}</td>'
                    f'<td>{crop_cell}</td>'
                    f'<td style="font-size:12px;color:#374151;">{line_text}</td>'
                    f'</tr>'
                )
        finally:
            if doc is not None:
                doc.close()

        issues_str = ', '.join(f'{i.code}: {i.message}' for i in res.validation_issues) or 'None'
        eps_line = 'N/A'
        if vi is not None:
            eps_line = (
                f'Attributable Owners={_fmt_value("profit_attributable_owners", vi.profit_attributable_owners)} | '
                f'Profit Period={_fmt_value("profit_for_period", vi.profit_for_period)} | '
                f'Shares={f"{vi.shares_used:,.0f}" if vi.shares_used else "N/A"} | '
                f'Implied EPS={f"{vi.implied_eps:.4f}" if vi.implied_eps is not None else "N/A"} | '
                f'Reported EPS={f"{vi.reported_eps:.2f}" if vi.reported_eps is not None else "N/A"} | '
                f'Diff={f"{vi.eps_diff_pct:.2f}%" if vi.eps_diff_pct is not None else "N/A"}'
            )

        status_bg = '#dcfce7' if res.extraction_status == 'auto_verified' else '#fef3c7'
        status_fg = '#166534' if res.extraction_status == 'auto_verified' else '#92400e'

        report_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(res.symbol or '')} {html.escape(str(res.fiscal_year or ''))} {html.escape(res.period or '')} Verification</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; color: #111827; background: #f9fafb; }}
  .card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px 20px; margin-bottom: 20px; }}
  .meta {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 10px; }}
  .kv {{ background: #f3f4f6; padding: 8px 10px; border-radius: 6px; font-size: 13px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-weight: 600; font-size: 12px; background: {status_bg}; color: {status_fg}; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e5e7eb; }}
  th, td {{ border-bottom: 1px solid #e5e7eb; padding: 10px; text-align: left; vertical-align: middle; font-size: 13px; }}
  th {{ background: #f3f4f6; font-weight: 600; }}
</style>
</head>
<body>
<p><a href="../index.html">&larr; Back to Verification Index</a></p>
<div class="card">
  <h2 style="margin:0 0 8px 0;">{html.escape(res.symbol or '')} — FY {html.escape(str(res.fiscal_year or 'NA'))} {html.escape(res.period or 'NA')} <span class="badge">{html.escape(res.extraction_status)}</span></h2>
  <div style="font-size:12px;color:#4b5563;">PDF: {html.escape(res.pdf_path)}</div>
  <div class="meta">
    <div class="kv"><strong>Period End Date:</strong><br>{html.escape(res.period_end_date or 'N/A')}</div>
    <div class="kv"><strong>Months Covered:</strong><br>{html.escape(str(res.months_covered or 'N/A'))}</div>
    <div class="kv"><strong>Fiscal Quarter Label:</strong><br>{html.escape(f'FY{res.fiscal_year} {res.period}' if res.fiscal_year and res.period else 'N/A')} (FYE month {html.escape(str(res.fiscal_year_end_month or 'N/A'))})</div>
    <div class="kv"><strong>Statement Level:</strong><br>{html.escape(res.level)}</div>
    <div class="kv"><strong>Status:</strong><br>{html.escape(res.extraction_status)}</div>
    <div class="kv"><strong>Unit Multiplier:</strong><br>{html.escape(str(res.unit_multiplier or 'N/A'))} ({html.escape(res.unit_label or '')})</div>
  </div>
  <div style="margin-top:12px;font-size:13px;"><strong>Validator Inputs:</strong> {html.escape(eps_line)}</div>
  <div style="margin-top:6px;font-size:13px;"><strong>Validation Issues:</strong> {html.escape(issues_str)}</div>
</div>
<table>
  <thead>
    <tr><th>Field</th><th style="text-align:right;">Extracted Value</th><th>Page</th><th>Source Line Crop</th><th>Raw Line Text</th></tr>
  </thead>
  <tbody>
    {''.join(field_rows_html)}
  </tbody>
</table>
</body>
</html>"""
        (report_dir / 'report.html').write_text(report_html, encoding='utf-8')

        codes = ', '.join(i.code for i in res.validation_issues) or '-'
        eps_diff_str = f'{vi.eps_diff_pct:.2f}%' if (vi and vi.eps_diff_pct is not None) else 'N/A'
        is_new = bool(new_keys and (res.symbol or '', res.fiscal_year, res.period) in new_keys)
        new_badge = ' <span style="padding:1px 6px;border-radius:4px;font-size:10px;font-weight:700;background:#dbeafe;color:#1e40af;margin-left:4px;">NEW</span>' if is_new else ''
        summary_rows_html.append(
            f'<tr>'
            f'<td><a href="{slug}/report.html"><strong>{html.escape(res.symbol or "")}</strong></a>{new_badge}</td>'
            f'<td>{html.escape(str(res.fiscal_year or "NA"))} {html.escape(res.period or "NA")}</td>'
            f'<td>{html.escape(res.period_end_date or "N/A")}</td>'
            f'<td>{html.escape(str(res.months_covered or "N/A"))}m</td>'
            f'<td>{html.escape(res.level)}</td>'
            f'<td>{html.escape(str(res.unit_multiplier or "N/A"))}</td>'
            f'<td><span style="padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:{status_bg};color:{status_fg};">{html.escape(res.extraction_status)}</span></td>'
            f'<td>{html.escape(eps_diff_str)}</td>'
            f'<td style="font-size:12px;">{html.escape(codes)}</td>'
            f'<td><a href="{slug}/report.html">Inspect Crops</a></td>'
            f'</tr>'
        )

    index_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>CSE Analyst Phase 2 Extraction Verification</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; color: #111827; background: #f9fafb; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e5e7eb; }}
  th, td {{ border-bottom: 1px solid #e5e7eb; padding: 10px; text-align: left; font-size: 13px; }}
  th {{ background: #f3f4f6; font-weight: 600; }}
  a {{ color: #1d4ed8; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
<h1>CSE Analyst — Phase 2 Extraction Verification ({len(results)} reports)</h1>
<p>Static offline verification sheets. Click any report to inspect cropped source lines from each PDF alongside extracted values.</p>
<table>
  <thead>
    <tr><th>Symbol</th><th>Fiscal Period</th><th>Period End</th><th>Months</th><th>Level</th><th>Unit Mult</th><th>Status</th><th>EPS Diff</th><th>Issues</th><th>Link</th></tr>
  </thead>
  <tbody>
    {''.join(summary_rows_html)}
  </tbody>
</table>
</body>
</html>"""
    index_path = output_dir / 'index.html'
    index_path.write_text(index_html, encoding='utf-8')
    return index_path
