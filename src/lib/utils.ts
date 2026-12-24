import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const DEFAULT_TZ = 'Asia/Colombo';

/** Safely parse ISO-8601 or naive SQLite UTC timestamps into a Date object. */
export function parseUtcTimestamp(raw: string | null | undefined): Date | null {
  if (!raw) return null;
  let s = String(raw).trim();
  if (!s) return null;
  // Naive date-only string: leave as UTC midnight
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    const d = new Date(`${s}T00:00:00Z`);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  // Convert naive SQLite "YYYY-MM-DD HH:MM:SS" -> "YYYY-MM-DDTHH:MM:SSZ"
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) {
    s = s.replace(' ', 'T');
  }
  if (!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(s)) {
    s = `${s}Z`;
  }
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatColomboDateTime(raw: string | null | undefined, tz = DEFAULT_TZ): string {
  const d = parseUtcTimestamp(raw);
  if (!d) return '—';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(d).replace(',', '');
}

export function formatColomboTime(raw: string | null | undefined, tz = DEFAULT_TZ): string {
  const d = parseUtcTimestamp(raw);
  if (!d) return '—';
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: tz,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(d);
}

export function formatColomboDate(raw: string | null | undefined, tz = DEFAULT_TZ): string {
  const d = parseUtcTimestamp(raw);
  if (!d) return '—';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(d);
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

/* Psychology-Driven Semantic Tag Helpers (shared with cloud-web) */
export function ratingTagClass(rating: string | null | undefined): string {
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
    case 'Avoid':
      return 'tag-strong-sell';
    default:
      return 'tag-neutral';
  }
}

export function actionTagClass(status: string | null | undefined): string {
  const s = (status || '').toUpperCase();
  if (s.includes('BUY NOW')) return 'tag-action-buy-now';
  if (s.includes('ACCUMULATE')) return 'tag-action-accumulate';
  if (s.includes('MOMENTUM')) return 'tag-action-momentum';
  if (s.includes('AVOID') || s.includes('EXIT') || s.includes('TRIM')) return 'tag-action-avoid';
  if (s.includes('WAIT') || s.includes('WATCH')) return 'tag-action-wait';
  return 'tag-neutral';
}

export function safetyTagClass(tier: string | null | undefined): string {
  const s = (tier || '').toLowerCase();
  if (s === 'safe' || s === 'low risk' || s === 'clean') return 'tag-safe';
  if (s === 'mod' || s === 'moderate' || s === 'caution' || s === 'watch') return 'tag-mod';
  if (s === 'high risk' || s === 'distressed' || s === 'red flag' || s === 'red_flag') return 'tag-risk-high';
  return 'tag-neutral';
}

export function stageTagClass(stage: string | number | null | undefined): string {
  const s = String(stage ?? '').trim();
  if (s.includes('2')) return 'tag-stage-2';
  if (s.includes('1')) return 'tag-stage-1';
  if (s.includes('3')) return 'tag-stage-3';
  if (s.includes('4')) return 'tag-stage-4';
  return 'tag-neutral';
}

export function confidenceTagClass(conf: string | null | undefined): string {
  const s = (conf || '').toUpperCase();
  if (s === 'H' || s === 'HIGH') return 'tag-conf-h';
  if (s === 'M' || s === 'MEDIUM') return 'tag-conf-m';
  if (s === 'L' || s === 'LOW') return 'tag-conf-l';
  return 'tag-neutral';
}

export function techSignalTagClass(sig: string | null | undefined): string {
  if (!sig) return 'tag-neutral';
  const low = sig.toLowerCase();
  if (low.includes('bull') || low === 'gc' || low === 'bb_break' || low === 'vcp' || low === 'accum' || low === 'os' || low.includes('rsi os')) {
    return 'tag-tech-bull';
  }
  if (low.includes('bear') || low === 'dc' || low === 'dist' || low === 'ob' || low.includes('rsi ob')) {
    return 'tag-tech-bear';
  }
  return 'tag-neutral';
}
