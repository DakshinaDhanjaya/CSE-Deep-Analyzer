import type { ComparisonHistoryItem } from '../types.ts';
import { supabase } from './supabase.ts';

const GUEST_KEY = 'cse_cloud_compare_history';

export function normalizeCompareKey(symbols: string[]): { symbols: string[]; key: string } {
  const unique = Array.from(
    new Set(
      symbols
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean),
    ),
  )
    .slice(0, 4)
    .sort();
  return { symbols: unique, key: unique.join(',') };
}

function readGuestHistory(): ComparisonHistoryItem[] {
  try {
    const raw = localStorage.getItem(GUEST_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as ComparisonHistoryItem[]) : [];
  } catch {
    return [];
  }
}

function writeGuestHistory(items: ComparisonHistoryItem[]) {
  try {
    localStorage.setItem(GUEST_KEY, JSON.stringify(items.slice(0, 30)));
  } catch {
    // ignore storage quota errors
  }
}

export async function listCompareHistory(userId: string | null): Promise<ComparisonHistoryItem[]> {
  if (!supabase || !userId) {
    return readGuestHistory().sort((a, b) => {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
      return b.last_viewed_at.localeCompare(a.last_viewed_at);
    });
  }
  const { data } = await supabase
    .from('comparison_history')
    .select('id, symbols, symbols_key, title, pinned, view_count, last_viewed_at')
    .eq('user_id', userId)
    .order('pinned', { ascending: false })
    .order('last_viewed_at', { ascending: false })
    .limit(50);
  return (data as ComparisonHistoryItem[]) || [];
}

export async function recordCompareHistory(userId: string | null, rawSymbols: string[]): Promise<void> {
  const { symbols, key } = normalizeCompareKey(rawSymbols);
  if (symbols.length < 2) return;
  const nowIso = new Date().toISOString();

  if (!supabase || !userId) {
    const list = readGuestHistory();
    const idx = list.findIndex((x) => x.symbols_key === key);
    if (idx >= 0) {
      list[idx] = { ...list[idx], view_count: list[idx].view_count + 1, last_viewed_at: nowIso };
    } else {
      list.unshift({
        id: `guest-${key}`,
        symbols,
        symbols_key: key,
        title: null,
        pinned: false,
        view_count: 1,
        last_viewed_at: nowIso,
      });
    }
    writeGuestHistory(list);
    return;
  }

  const { data: existing } = await supabase
    .from('comparison_history')
    .select('id, view_count')
    .eq('user_id', userId)
    .eq('symbols_key', key)
    .maybeSingle();

  if (existing) {
    await supabase
      .from('comparison_history')
      .update({ view_count: Number(existing.view_count || 1) + 1, last_viewed_at: nowIso })
      .eq('id', existing.id);
  } else {
    await supabase.from('comparison_history').insert({
      user_id: userId,
      symbols,
      symbols_key: key,
      pinned: false,
      view_count: 1,
      last_viewed_at: nowIso,
    });
  }
}

export async function updateCompareHistoryItem(
  userId: string | null,
  id: string,
  patch: { pinned?: boolean; title?: string | null },
) {
  if (!supabase || !userId) {
    const list = readGuestHistory().map((x) => (x.id === id ? { ...x, ...patch } : x));
    writeGuestHistory(list);
    return;
  }
  await supabase.from('comparison_history').update(patch).eq('id', id).eq('user_id', userId);
}

export async function deleteCompareHistoryItem(userId: string | null, id: string) {
  if (!supabase || !userId) {
    writeGuestHistory(readGuestHistory().filter((x) => x.id !== id));
    return;
  }
  await supabase.from('comparison_history').delete().eq('id', id).eq('user_id', userId);
}

export async function clearUnpinnedCompareHistory(userId: string | null) {
  if (!supabase || !userId) {
    writeGuestHistory(readGuestHistory().filter((x) => x.pinned));
    return;
  }
  await supabase.from('comparison_history').delete().eq('user_id', userId).eq('pinned', false);
}
