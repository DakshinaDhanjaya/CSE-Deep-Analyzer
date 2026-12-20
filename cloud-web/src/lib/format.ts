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

export function fmtPct(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  return `${val >= 0 ? '' : ''}${val.toFixed(digits)}%`;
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

export function ratingBadgeClass(rating: string | null | undefined): string {
  switch (rating) {
    case 'Strong Buy':
      return 'bg-emerald-600/90 text-white border-emerald-400/40';
    case 'Buy':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35';
    case 'Hold':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/35';
    case 'Sell':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/35';
    case 'Strong Sell':
      return 'bg-rose-600/90 text-white border-rose-400/40';
    default:
      return 'bg-slate-700/40 text-slate-300 border-slate-600/50';
  }
}

export function verificationBadgeInfo(method: string): { label: string; cls: string } {
  switch (method) {
    case 'manual':
      return { label: 'Manual Verified', cls: 'bg-sky-500/15 text-sky-300 border-sky-500/35' };
    case 'ai_verified':
      return { label: 'AI-Verified (5-Gate)', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35' };
    case 'pdfplumber':
      return { label: 'PDFPlumber Verified', cls: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/35' };
    default:
      return { label: 'Rule Verified', cls: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/35' };
  }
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
