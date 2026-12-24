export function isFinancialSector(sector: string | null | undefined): boolean {
  const s = (sector || '').toLowerCase();
  return s.includes('bank') || s.includes('diversified financial') || s.includes('insurance');
}

export function getShareClass(symbol: string): 'Voting' | 'Non-Voting' | 'Other' {
  if (symbol.endsWith('.N0000')) return 'Voting';
  if (symbol.endsWith('.X0000')) return 'Non-Voting';
  return 'Other';
}

export function getSiblingSymbol(symbol: string): string | null {
  if (symbol.endsWith('.N0000')) return symbol.replace(/\.N0000$/, '.X0000');
  if (symbol.endsWith('.X0000')) return symbol.replace(/\.X0000$/, '.N0000');
  return null;
}

export function fmtNum(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  return val.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtSigned(val: number | null | undefined, digits = 1, suffix = ''): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}${suffix}`;
}

export function fmtCompactLkr(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}Rs ${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}Rs ${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}Rs ${(abs / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${sign}Rs ${(abs / 1e3).toFixed(1)}K`;
  return `${sign}Rs ${abs.toFixed(0)}`;
}

export function fmtUnitValue(val: number | null | undefined, unit: 'Mn' | 'K'): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  const div = unit === 'Mn' ? 1e6 : 1e3;
  return (val / div).toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

export function fmtMonth(m: number | null | undefined): string {
  if (!m) return '—';
  const names = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return names[m] || `${m}`;
}

export function parseUtcTimestamp(raw: string | null | undefined): Date | null {
  if (!raw) return null;
  let s = String(raw).trim();
  if (!s) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    const d = new Date(`${s}T00:00:00Z`);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) {
    s = s.replace(' ', 'T');
  }
  if (!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(s)) {
    s = `${s}Z`;
  }
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function fmtColomboDate(raw: string | null | undefined): string {
  const d = parseUtcTimestamp(raw);
  if (!d) return '—';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Colombo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(d);
}

export function fmtColomboDateTime(raw: string | null | undefined): string {
  const d = parseUtcTimestamp(raw);
  if (!d) return '—';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Colombo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(d).replace(',', '');
}

export function ratingBadgeClass(rating: string | null | undefined): string {
  switch (rating) {
    case 'Strong Buy':
      return 'tag-strong-buy';
    case 'Buy':
      return 'tag-buy';
    case 'Hold':
      return 'tag-hold';
    case 'Sell':
      return 'tag-sell';
    case 'Strong Sell':
      return 'tag-strong-sell';
    default:
      return 'tag-neutral';
  }
}

export function actionBadgeClass(status: string | null | undefined): string {
  switch (status) {
    case 'BUY NOW (Aligned)':
      return 'tag-action-buy-now';
    case 'ACCUMULATE (Value Dip)':
      return 'tag-action-accumulate';
    case 'WAIT FOR BREAKOUT':
      return 'tag-action-wait';
    case 'TRADER MOMENTUM':
      return 'tag-action-momentum';
    case 'AVOID / EXIT':
      return 'tag-action-avoid';
    default:
      return 'tag-neutral';
  }
}

export function safetyBadgeClass(tier: string | null | undefined): string {
  switch (tier) {
    case 'Safe':
    case 'Low Risk':
      return 'tag-safe';
    case 'Moderate':
    case 'Mod':
    case 'Caution':
      return 'tag-mod';
    case 'High Risk':
    case 'Distressed':
      return 'tag-risk-high';
    default:
      return 'tag-neutral';
  }
}

export function techBadgeClass(sig: string | null | undefined): string {
  if (!sig) return 'tag-neutral';
  const low = sig.toLowerCase();
  if (low.includes('bull') || low === 'gc' || low === 'bb_break' || low === 'vcp' || low === 'accum' || low === 'os') {
    return 'tag-tech-bull';
  }
  if (low.includes('bear') || low === 'dc' || low === 'dist' || low === 'ob') {
    return 'tag-tech-bear';
  }
  return 'tag-neutral';
}

export function stageBadgeClass(stage: string | number | null | undefined): string {
  const s = String(stage ?? '').trim();
  if (s.includes('2')) return 'tag-stage-2';
  if (s.includes('1')) return 'tag-stage-1';
  if (s.includes('3')) return 'tag-stage-3';
  if (s.includes('4')) return 'tag-stage-4';
  return 'tag-neutral';
}

export function confidenceBadgeClass(conf: string | null | undefined): string {
  const s = (conf || '').toUpperCase();
  if (s === 'H' || s === 'HIGH') return 'tag-conf-h';
  if (s === 'M' || s === 'MEDIUM') return 'tag-conf-m';
  if (s === 'L' || s === 'LOW') return 'tag-conf-l';
  return 'tag-neutral';
}

export function qualRiskBadgeClass(level: string | null | undefined): string {
  switch ((level || '').toLowerCase()) {
    case 'clean':
      return 'tag-safe';
    case 'watch':
    case 'medium':
      return 'tag-mod';
    case 'high':
    case 'red_flag':
      return 'tag-risk-high';
    default:
      return 'tag-neutral';
  }
}

export function verificationBadgeInfo(method: string): { label: string; cls: string } {
  switch (method) {
    case 'manual':
      return { label: 'Manual Verified', cls: 'tag-verified-manual' };
    case 'ai_verified':
      return { label: 'AI-Verified (5-Gate)', cls: 'tag-verified-ai' };
    case 'pdfplumber':
      return { label: 'PDFPlumber Verified', cls: 'tag-tech-bull' };
    default:
      return { label: 'Rule Verified', cls: 'tag-playbook' };
  }
}

export function getEmaAlignmentLabel(
  price: number | null | undefined,
  ema9: number | null | undefined,
  ema21: number | null | undefined,
  ema50: number | null | undefined,
  ema200: number | null | undefined,
): string {
  if (price == null || ema9 == null || ema21 == null || ema50 == null) return '—';
  if (ema200 != null && ema9 > ema21 && ema21 > ema50 && ema50 > ema200) return 'Bull Stack';
  if (ema200 != null && ema9 < ema21 && ema21 < ema50 && ema50 < ema200) return 'Bear Stack';
  if (ema9 > ema21 && ema21 > ema50) return 'Short Bull';
  if (ema9 < ema21 && ema21 < ema50) return 'Short Bear';
  return 'Mixed';
}

export interface QualitativeItem {
  summary: string;
  quote?: string;
  page?: number | string;
}

export function parseQualitativeItems(raw: unknown): QualitativeItem[] {
  if (!raw) return [];
  let arr: unknown[] = [];
  if (Array.isArray(raw)) {
    arr = raw;
  } else if (typeof raw === 'string') {
    const trimmed = raw.trim();
    if (!trimmed) return [];
    if (trimmed.startsWith('[') || trimmed.startsWith('{')) {
      try {
        const parsed = JSON.parse(trimmed);
        arr = Array.isArray(parsed) ? parsed : [parsed];
      } catch {
        return [{ summary: trimmed }];
      }
    } else {
      return [{ summary: trimmed }];
    }
  } else if (typeof raw === 'object') {
    arr = [raw];
  } else {
    return [{ summary: String(raw) }];
  }

  const out: QualitativeItem[] = [];
  for (const entry of arr) {
    if (entry === null || entry === undefined) continue;
    if (typeof entry === 'string') {
      const s = entry.trim();
      if (!s) continue;
      if (s.startsWith('{') || s.startsWith('[')) {
        out.push(...parseQualitativeItems(s));
      } else {
        out.push({ summary: s });
      }
    } else if (typeof entry === 'object') {
      const obj = entry as Record<string, unknown>;
      const rawSummary = obj.summary ?? obj.title ?? obj.label ?? obj.text ?? obj.description ?? obj.quote ?? '';
      const rawQuote = obj.quote && obj.quote !== rawSummary ? String(obj.quote).trim() : undefined;
      const summary = String(rawSummary).trim() || rawQuote || '';
      if (!summary) continue;
      const pageVal = obj.page ?? obj.page_number;
      const page = pageVal !== null && pageVal !== undefined && String(pageVal).trim() !== '' ? (pageVal as number | string) : undefined;
      out.push({ summary, quote: rawQuote, page });
    } else {
      out.push({ summary: String(entry) });
    }
  }
  return out;
}

export function humanizeSnakeCase(raw: string | null | undefined): string {
  if (!raw) return '';
  const cleaned = String(raw).trim().replace(/_/g, ' ').replace(/\s+/g, ' ');
  if (!cleaned) return '';
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? '' : String(v);
    return s.includes(',') || s.includes('"') || s.includes('\n') ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [cols.join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
