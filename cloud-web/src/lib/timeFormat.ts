/**
 * Single source of truth for real-time Sri Lanka time (Asia/Colombo, UTC+05:30).
 * Guards against:
 *  - new Date(0) / falsy zero rendering as "05:30:00 AM"
 *  - Date-only "YYYY-MM-DD" strings getting a fake "05:30 AM" time
 *  - Naive SQLite UTC timestamps ("YYYY-MM-DD HH:MM:SS") shifting by 5h 30m
 *  - Elapsed durations formatted through Date instead of pure arithmetic
 */

export const SL_TIME_ZONE = 'Asia/Colombo';
const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/;
const NAIVE_DT_RE = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;
const HAS_TZ_RE = /(?:[zZ]|[+-]\d{2}:?\d{2})$/;

export interface ParsedTimestamp {
  date: Date;
  isDateOnly: boolean;
}

export function isDateOnlyString(raw: unknown): boolean {
  return typeof raw === 'string' && DATE_ONLY_RE.test(raw.trim());
}

export function parseServerTimestamp(raw: string | number | Date | null | undefined): ParsedTimestamp | null {
  if (raw === null || raw === undefined || raw === '') return null;
  if (raw instanceof Date) {
    return Number.isNaN(raw.getTime()) || raw.getTime() <= 0 ? null : { date: raw, isDateOnly: false };
  }
  if (typeof raw === 'number') {
    if (!Number.isFinite(raw) || raw <= 0) return null;
    const ms = raw > 1e11 ? raw : raw * 1000;
    const d = new Date(ms);
    return Number.isNaN(d.getTime()) ? null : { date: d, isDateOnly: false };
  }

  const s = String(raw).trim();
  if (!s || s === '0') return null;

  if (DATE_ONLY_RE.test(s)) {
    const [y, m, d] = s.split('-').map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d, 12, 0, 0));
    return Number.isNaN(dt.getTime()) ? null : { date: dt, isDateOnly: true };
  }

  let iso = s;
  if (NAIVE_DT_RE.test(iso)) {
    iso = `${iso.replace(' ', 'T')}Z`;
  } else {
    iso = iso.replace(' ', 'T');
    if (!HAS_TZ_RE.test(iso)) {
      iso = `${iso}Z`;
    }
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return null;
  return { date: dt, isDateOnly: false };
}

export function formatElapsed(seconds: number | null | undefined): string {
  const total = Math.max(0, Math.floor(Number(seconds || 0)));
  if (total < 60) return `${total}s`;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`;
  return `${m}m ${String(s).padStart(2, '0')}s`;
}

export function formatSlDateTime(raw: string | number | Date | null | undefined, tz = SL_TIME_ZONE): string {
  const parsed = parseServerTimestamp(raw);
  if (!parsed) return '—';
  if (parsed.isDateOnly) {
    return new Intl.DateTimeFormat('en-GB', {
      timeZone: tz,
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }).format(parsed.date);
  }
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: tz,
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  }).format(parsed.date);
}

export function formatSlTime(raw: string | number | Date | null | undefined, tz = SL_TIME_ZONE): string {
  const parsed = parseServerTimestamp(raw);
  if (!parsed || parsed.isDateOnly) return '—';
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: tz,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(parsed.date);
}

export function formatSlDate(raw: string | number | Date | null | undefined, tz = SL_TIME_ZONE): string {
  const parsed = parseServerTimestamp(raw);
  if (!parsed) return '—';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(parsed.date);
}

export function todaySlIso(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return formatSlDate(d, SL_TIME_ZONE);
}

export function formatRelativeTime(raw: string | number | Date | null | undefined): string {
  const parsed = parseServerTimestamp(raw);
  if (!parsed || parsed.isDateOnly) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - parsed.date.getTime()) / 1000));
  if (diffSec < 15) return 'Just now';
  if (diffSec < 60) return `${diffSec}s ago`;
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 48) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}
