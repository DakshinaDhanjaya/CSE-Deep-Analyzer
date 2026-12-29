import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Check, GitCompare, Plus, Trash2 } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type {
  MacroRegimeSnapshot,
  ScreenerItem,
  UserHoldingRow,
  UserTransactionRow,
  UserWatchlistRow,
} from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchLatestMacroRegime, fetchScreenerData } from '../lib/data.ts';
import { fmtCompactLkr, fmtNum, ratingBadgeClass, safetyBadgeClass } from '../lib/format.ts';
import { supabase } from '../lib/supabase.ts';
import { MetricLabel } from '../components/ui/MetricHelp.tsx';

const GUEST_WATCH_KEY = 'cse_cloud_guest_watchlist';
const CSE_FEE_RATE = 0.0112;
const PIE_COLORS = ['#3B82F6', '#10B981', '#F59E0B', '#F43F5E', '#8B5CF6', '#06B6D4'];

function shortStage(stage?: string | null): string {
  if (!stage) return '—';
  const m = stage.match(/Stage\s*\d/i);
  return m ? m[0].replace(/\s+/, ' ') : stage.slice(0, 12);
}

function macroPillClass(stance?: string | null): string {
  if (stance === 'Tailwind') return 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300';
  if (stance === 'Headwind') return 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300';
  return 'border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300';
}

function TickerAutocomplete({
  items,
  value,
  onChange,
  placeholder,
  className = '',
}: {
  items: ScreenerItem[];
  value: string;
  onChange: (val: string) => void;
  placeholder: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const matches = useMemo(() => {
    const q = value.trim().toLowerCase();
    if (!q) return [];
    return items
      .filter((i) => i.symbol.toLowerCase().includes(q) || i.name.toLowerCase().includes(q))
      .slice(0, 8);
  }, [items, value]);

  return (
    <div className={`relative ${className}`}>
      <input
        type="text"
        value={value}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 140)}
        onChange={(e) => {
          onChange(e.target.value.toUpperCase());
          setOpen(true);
        }}
        placeholder={placeholder}
        className="glass-input px-2.5 py-1.5 text-xs font-mono w-full"
      />
      {open && matches.length > 0 && (
        <div className="absolute left-0 right-0 mt-1 z-30 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-xl max-h-48 overflow-y-auto">
          {matches.map((m) => (
            <button
              key={m.symbol}
              type="button"
              onMouseDown={(e) => {
                e.preventDefault();
                onChange(m.symbol);
                setOpen(false);
              }}
              className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] text-xs flex items-center justify-between gap-2"
            >
              <span className="font-mono font-bold text-[var(--text-primary)]">{m.symbol}</span>
              <span className="text-[10px] text-[var(--text-muted)] truncate">{m.name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function PortfolioPage() {
  const { user, signInWithGoogle } = useAuth();
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [watchlist, setWatchlist] = useState<UserWatchlistRow[]>([]);
  const [holdings, setHoldings] = useState<UserHoldingRow[]>([]);
  const [txs, setTxs] = useState<UserTransactionRow[]>([]);

  const [newWatchSym, setNewWatchSym] = useState('');
  const [hSym, setHSym] = useState('');
  const [hQty, setHQty] = useState('');
  const [hPrice, setHPrice] = useState('');
  const [txSym, setTxSym] = useState('');
  const [txType, setTxType] = useState<'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT'>('BUY');
  const [txQty, setTxQty] = useState('');
  const [txPrice, setTxPrice] = useState('');
  const [txFee, setTxFee] = useState('0');
  const [txDate, setTxDate] = useState(() => new Date().toISOString().slice(0, 10));

  useEffect(() => {
    void Promise.all([fetchScreenerData(), fetchLatestMacroRegime()]).then(([sc, m]) => {
      setItems(sc);
      setMacro(m);
    });
  }, []);

  const itemMap = useMemo(() => new Map(items.map((i) => [i.symbol, i])), [items]);

  const loadUserData = async () => {
    if (!supabase || !user) {
      try {
        setWatchlist(JSON.parse(localStorage.getItem(GUEST_WATCH_KEY) || '[]'));
      } catch {
        setWatchlist([]);
      }
      setHoldings([]);
      setTxs([]);
      return;
    }
    const [wRes, hRes, tRes] = await Promise.all([
      supabase.from('user_watchlist').select('*').eq('user_id', user.id).order('added_at', { ascending: false }),
      supabase.from('user_holdings').select('*').eq('user_id', user.id).order('created_at', { ascending: false }),
      supabase.from('user_transactions').select('*').eq('user_id', user.id).order('tx_date', { ascending: false }).limit(100),
    ]);
    setWatchlist((wRes.data as UserWatchlistRow[]) || []);
    setHoldings((hRes.data as UserHoldingRow[]) || []);
    setTxs((tRes.data as UserTransactionRow[]) || []);
  };

  useEffect(() => {
    void loadUserData();
  }, [user?.id]);

  const addWatch = async () => {
    const sym = newWatchSym.trim().toUpperCase();
    if (!sym) return;
    const rating = itemMap.get(sym)?.rating || null;
    if (!supabase || !user) {
      const next = [{ symbol: sym, last_seen_rating: rating, added_at: new Date().toISOString() }, ...watchlist.filter((w) => w.symbol !== sym)];
      localStorage.setItem(GUEST_WATCH_KEY, JSON.stringify(next));
      setWatchlist(next);
    } else {
      await supabase.from('user_watchlist').upsert({ user_id: user.id, symbol: sym, last_seen_rating: rating });
      void loadUserData();
    }
    setNewWatchSym('');
  };

  const removeWatch = async (sym: string) => {
    if (!supabase || !user) {
      const next = watchlist.filter((w) => w.symbol !== sym);
      localStorage.setItem(GUEST_WATCH_KEY, JSON.stringify(next));
      setWatchlist(next);
    } else {
      await supabase.from('user_watchlist').delete().eq('user_id', user.id).eq('symbol', sym);
      void loadUserData();
    }
  };

  const ackWatch = async (sym: string, currentRating: string) => {
    if (!supabase || !user) return;
    await supabase.from('user_watchlist').update({ last_seen_rating: currentRating }).eq('user_id', user.id).eq('symbol', sym);
    void loadUserData();
  };

  const ackHolding = async (id: string, currentRating: string) => {
    if (!supabase || !user) return;
    await supabase.from('user_holdings').update({ last_seen_rating: currentRating }).eq('id', id).eq('user_id', user.id);
    void loadUserData();
  };

  const addHolding = async () => {
    if (!supabase || !user) return;
    const sym = hSym.trim().toUpperCase();
    const qty = Number(hQty);
    const bp = Number(hPrice);
    if (!sym || qty <= 0 || bp < 0) return;
    await supabase.from('user_holdings').insert({
      user_id: user.id,
      symbol: sym,
      quantity: qty,
      buy_price: bp,
      last_seen_rating: itemMap.get(sym)?.rating || null,
    });
    setHSym('');
    setHQty('');
    setHPrice('');
    void loadUserData();
  };

  const deleteHolding = async (id: string) => {
    if (!supabase || !user) return;
    await supabase.from('user_holdings').delete().eq('id', id).eq('user_id', user.id);
    void loadUserData();
  };

  const addTx = async () => {
    if (!supabase || !user) return;
    const sym = txSym.trim().toUpperCase();
    if (!sym || !txDate) return;
    await supabase.from('user_transactions').insert({
      user_id: user.id,
      symbol: sym,
      tx_type: txType,
      quantity: txQty ? Number(txQty) : null,
      price: txPrice ? Number(txPrice) : null,
      fee_amount: Number(txFee) || 0,
      tx_date: txDate,
    });
    setTxSym('');
    setTxQty('');
    setTxPrice('');
    setTxFee('0');
    void loadUserData();
  };

  const deleteTx = async (id: string) => {
    if (!supabase || !user) return;
    await supabase.from('user_transactions').delete().eq('id', id).eq('user_id', user.id);
    void loadUserData();
  };

  const ledgerRollup = useMemo(() => {
    const ordered = [...txs].sort((a, b) => a.tx_date.localeCompare(b.tx_date));
    const posQty = new Map<string, number>();
    const posCost = new Map<string, number>();
    let realized = 0;
    let dividends = 0;
    let fees = 0;
    for (const tx of ordered) {
      const sym = tx.symbol.toUpperCase();
      const qty = Number(tx.quantity ?? 0) || 0;
      const px = Number(tx.price ?? 0) || 0;
      const fee = Number(tx.fee_amount ?? 0) || 0;
      fees += fee;
      if (tx.tx_type === 'BUY' && qty > 0) {
        posQty.set(sym, (posQty.get(sym) || 0) + qty);
        posCost.set(sym, (posCost.get(sym) || 0) + qty * px + fee);
      } else if (tx.tx_type === 'SELL' && qty > 0) {
        const cq = posQty.get(sym) || 0;
        const cc = posCost.get(sym) || 0;
        if (cq > 0) {
          const sq = Math.min(qty, cq);
          const avgCost = cc / cq;
          realized += (sq * px - fee) - sq * avgCost;
          posQty.set(sym, Math.max(0, cq - sq));
          posCost.set(sym, Math.max(0, cc - sq * avgCost));
        } else {
          realized += qty * px - fee;
        }
      } else if (tx.tx_type === 'DIVIDEND') {
        const amt = qty > 0 && px > 0 ? qty * px : px > 0 ? px : qty;
        dividends += Math.max(0, amt - fee);
      } else if (tx.tx_type === 'SPLIT' && qty > 0) {
        const cq = posQty.get(sym) || 0;
        if (cq > 0) posQty.set(sym, cq * qty);
      }
    }
    return { realized, dividends, fees };
  }, [txs]);

  const summary = useMemo(() => {
    let grossCost = 0;
    let mkt = 0;
    const bySec = new Map<string, number>();
    const bySym = new Map<string, number>();
    let wScore = 0;
    let wScoreDen = 0;
    let wPe = 0;
    let wPeDen = 0;
    let wDiv = 0;
    let wDivDen = 0;
    let wMos = 0;
    let wMosDen = 0;
    let wMacro = 0;
    let wMacroDen = 0;

    for (const h of holdings) {
      const it = itemMap.get(h.symbol);
      const px = it?.price ?? h.buy_price;
      const mv = h.quantity * px;
      grossCost += h.quantity * h.buy_price;
      mkt += mv;
      bySym.set(h.symbol, (bySym.get(h.symbol) || 0) + mv);
      const sec = it?.sector || 'Unknown';
      bySec.set(sec, (bySec.get(sec) || 0) + mv);
      if (it?.composite != null) {
        wScore += mv * it.composite;
        wScoreDen += mv;
      }
      if (it?.pe != null && it.pe > 0) {
        wPe += mv * it.pe;
        wPeDen += mv;
      }
      if (it?.div_yield != null) {
        wDiv += mv * it.div_yield;
        wDivDen += mv;
      }
      if (it?.mos_pct != null) {
        wMos += mv * it.mos_pct;
        wMosDen += mv;
      }
      if (it?.macro_impact_score != null) {
        wMacro += mv * it.macro_impact_score;
        wMacroDen += mv;
      }
    }

    const netCost = grossCost * (1 + CSE_FEE_RATE);
    const netExit = mkt * (1 - CSE_FEE_RATE);
    const grossPnl = mkt - grossCost;
    const netPnl = netExit - netCost;

    const warnings: string[] = [];
    if (mkt > 0) {
      for (const [s, v] of bySym.entries()) {
        if (v / mkt > 0.25) warnings.push(`Single-stock concentration: ${s} is ${((v / mkt) * 100).toFixed(1)}% (>25%).`);
      }
      for (const [sec, v] of bySec.entries()) {
        if (v / mkt > 0.40) warnings.push(`Sector concentration: ${sec} is ${((v / mkt) * 100).toFixed(1)}% (>40%).`);
      }
    }
    const allocationData = Array.from(bySec.entries()).map(([name, value]) => ({ name, value: Number(value.toFixed(2)) }));

    return {
      grossCost,
      mkt,
      netExit,
      grossPnl,
      grossPnlPct: grossCost > 0 ? (grossPnl / grossCost) * 100 : 0,
      netPnl,
      netPnlPct: netCost > 0 ? (netPnl / netCost) * 100 : 0,
      wScore: wScoreDen > 0 ? wScore / wScoreDen : null,
      wPe: wPeDen > 0 ? wPe / wPeDen : null,
      wDiv: wDivDen > 0 ? wDiv / wDivDen : null,
      wMos: wMosDen > 0 ? wMos / wMosDen : null,
      wMacro: wMacroDen > 0 ? wMacro / wMacroDen : null,
      warnings,
      allocationData,
      heldSymbols: Array.from(bySym.keys()).slice(0, 4),
    };
  }, [holdings, itemMap]);

  const ratingAlerts = useMemo(() => {
    const out: Array<{ key: string; symbol: string; prev: string; curr: string; kind: 'holding' | 'watchlist'; id?: string }> = [];
    for (const h of holdings) {
      const it = itemMap.get(h.symbol);
      if (h.last_seen_rating && it?.rating && h.last_seen_rating !== it.rating && it.rating !== 'Insufficient data') {
        out.push({ key: `h-${h.id}`, symbol: h.symbol, prev: h.last_seen_rating, curr: it.rating, kind: 'holding', id: h.id });
      }
    }
    for (const w of watchlist) {
      const it = itemMap.get(w.symbol);
      if (w.last_seen_rating && it?.rating && w.last_seen_rating !== it.rating && it.rating !== 'Insufficient data') {
        out.push({ key: `w-${w.symbol}`, symbol: w.symbol, prev: w.last_seen_rating, curr: it.rating, kind: 'watchlist' });
      }
    }
    return out;
  }, [holdings, watchlist, itemMap]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-[var(--text-primary)]">Portfolio &amp; Watchlist</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Fee-adjusted P&amp;L (1.12%/side CSE), valuation &amp; risk metrics, ledger rollups, and SL macro exposure
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {macro?.regime_label && (
            <span className="px-2.5 py-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-mono">
              SL Macro: <strong>{macro.regime_label}</strong> ({macro.overall_macro_score >= 0 ? '+' : ''}{fmtNum(macro.overall_macro_score, 1)})
            </span>
          )}
          {summary.heldSymbols.length >= 2 && (
            <Link
              to={`/compare?s=${encodeURIComponent(summary.heldSymbols.join(','))}`}
              className="px-3 py-1.5 accent-soft-btn text-xs font-semibold flex items-center gap-1.5"
            >
              <GitCompare size={13} /> Compare Held ({summary.heldSymbols.length})
            </Link>
          )}
        </div>
      </div>

      {!user && (
        <div className="glass-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-sky-400/30">
          <div className="space-y-1">
            <div className="text-sm font-bold text-[var(--text-primary)]">Sign in with Google to sync Holdings &amp; Transactions</div>
            <p className="text-xs text-[var(--text-secondary)]">
              Guests can maintain a browser-local watchlist below. Sign in to unlock cross-device fee-adjusted P&amp;L, ledger rollups, and rating-change alerts.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void signInWithGoogle()}
            className="px-4 py-2 rounded-xl bg-white text-slate-900 font-bold text-xs shrink-0 hover:bg-slate-100 border border-slate-300"
          >
            Continue with Google
          </button>
        </div>
      )}

      {ratingAlerts.length > 0 && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3.5 space-y-2">
          <div className="text-xs font-bold uppercase text-amber-800 dark:text-amber-300 flex items-center gap-2">
            <AlertTriangle size={14} /> Rating Change Alerts ({ratingAlerts.length})
          </div>
          {ratingAlerts.map((a) => (
            <div key={a.key} className="glass-sub px-3 py-2 flex items-center justify-between text-xs font-mono">
              <span>
                <strong>{a.symbol}</strong> ({a.kind}): <strong>{a.prev}</strong> → <strong>{a.curr}</strong>
              </span>
              <button
                type="button"
                onClick={() => void (a.kind === 'holding' && a.id ? ackHolding(a.id, a.curr) : ackWatch(a.symbol, a.curr))}
                className="px-2 py-0.5 rounded border border-amber-500/35 text-[10px] font-semibold inline-flex items-center gap-1 hover:opacity-85"
              >
                <Check size={11} /> Acknowledge
              </button>
            </div>
          ))}
        </div>
      )}

      {user && holdings.length > 0 && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Market Value</div>
              <div className="text-xl font-mono font-bold text-[var(--text-primary)]">{fmtCompactLkr(summary.mkt)}</div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">Exit {fmtCompactLkr(summary.netExit)}</div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Net Unrealized P&amp;L</div>
              <div className={`text-xl font-mono font-bold ${summary.netPnl >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                {fmtCompactLkr(summary.netPnl)} ({fmtNum(summary.netPnlPct, 1)}%)
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">Gross {fmtCompactLkr(summary.grossPnl)} · 1.12%/side</div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Realized + Div</div>
              <div className={`text-xl font-mono font-bold ${ledgerRollup.realized + ledgerRollup.dividends >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                {fmtCompactLkr(ledgerRollup.realized + ledgerRollup.dividends)}
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">
                Div {fmtCompactLkr(ledgerRollup.dividends)} · Fees {fmtCompactLkr(ledgerRollup.fees)}
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Wt. Score / P/E / Div</div>
              <div className="text-lg font-mono font-bold text-blue-500">
                {fmtNum(summary.wScore, 1)} / {fmtNum(summary.wPe, 1)}
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">
                Div {fmtNum(summary.wDiv, 1)}% · MoS {fmtNum(summary.wMos, 1)}%
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">SL Macro Exposure</div>
              <div className={`text-xl font-mono font-bold ${(summary.wMacro ?? 0) >= 12 ? 'text-emerald-500' : (summary.wMacro ?? 0) <= -12 ? 'text-rose-500' : 'text-amber-500'}`}>
                {summary.wMacro != null ? `${summary.wMacro >= 0 ? '+' : ''}${summary.wMacro.toFixed(1)}` : '—'}
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">{holdings.length} active positions</div>
            </div>
          </div>

          {summary.warnings.map((w, i) => (
            <div key={i} className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
              <AlertTriangle size={14} /> {w}
            </div>
          ))}
        </div>
      )}

      {/* Watchlist */}
      <section className="glass-card p-4 space-y-3 min-w-0 overflow-x-hidden">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 min-w-0">
          <h2 className="text-sm font-bold text-[var(--text-primary)]">Watchlist</h2>
          <div className="flex gap-1.5 items-center w-full sm:w-auto min-w-0">
            <TickerAutocomplete items={items} value={newWatchSym} onChange={setNewWatchSym} placeholder="COMB.N0000" className="flex-1 sm:w-40 min-w-0" />
            <button type="button" onClick={() => void addWatch()} className="px-2.5 py-1.5 btn-primary font-semibold text-xs flex items-center gap-1 shrink-0 whitespace-nowrap">
              <Plus size={12} /> Add
            </button>
          </div>
        </div>
        {watchlist.length === 0 ? (
          <div className="text-xs text-[var(--text-muted)]">Your watchlist is empty.</div>
        ) : (
          <>
            {/* Mobile Compact Watchlist Cards (< md) */}
            <div className="md:hidden space-y-2 min-w-0">
              {watchlist.map((w) => {
                const it = itemMap.get(w.symbol);
                const changed = Boolean(w.last_seen_rating && it && w.last_seen_rating !== it.rating);
                return (
                  <div key={w.symbol} className="glass-sub p-3 space-y-2 min-w-0">
                    <div className="flex items-start justify-between gap-2 min-w-0">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                          <Link to={`/company/${encodeURIComponent(w.symbol)}`} className="font-mono font-bold text-sm text-blue-500 hover:underline break-all">
                            {w.symbol}
                          </Link>
                          {changed && it && (
                            <button
                              type="button"
                              onClick={() => void ackWatch(w.symbol, it.rating)}
                              className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-800 dark:text-amber-200 text-[9px] inline-flex items-center gap-0.5 shrink-0"
                            >
                              <Check size={9} /> Was {w.last_seen_rating}
                            </button>
                          )}
                        </div>
                        {it?.name && (
                          <div className="text-[11px] text-[var(--text-muted)] truncate">{it.name}</div>
                        )}
                      </div>
                      <button
                        type="button"
                        aria-label={`Remove ${w.symbol} from watchlist`}
                        onClick={() => void removeWatch(w.symbol)}
                        className="p-1 text-[var(--text-muted)] hover:text-rose-500 shrink-0"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                    <div className="grid grid-cols-3 gap-2 text-[11px] font-mono tabular-nums min-w-0">
                      <div className="min-w-0">
                        <div className="text-[9px] uppercase text-[var(--text-muted)]">Price</div>
                        <div className="font-semibold truncate">{fmtNum(it?.price)}</div>
                      </div>
                      <div className="min-w-0">
                        <div className="text-[9px] uppercase text-[var(--text-muted)]">FV / MoS</div>
                        <div className="truncate">
                          {fmtNum(it?.fair_value)}{' '}
                          {it?.mos_pct != null && (
                            <span className={`text-[10px] ${it.mos_pct >= 15 ? 'text-emerald-500' : 'text-[var(--text-muted)]'}`}>
                              ({it.mos_pct > 0 ? '+' : ''}{it.mos_pct.toFixed(0)}%)
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="min-w-0">
                        <div className="text-[9px] uppercase text-[var(--text-muted)]">Score / R:R</div>
                        <div className="truncate">
                          {fmtNum(it?.composite, 1)}
                          {' · '}
                          {it?.net_rr_ratio != null ? (
                            <span className="text-emerald-500 font-semibold">{it.net_rr_ratio.toFixed(1)}×</span>
                          ) : '—'}
                        </div>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1 min-w-0">
                      <span className={`px-1.5 py-0.5 rounded border text-[9px] font-medium ${ratingBadgeClass(it?.rating)}`}>
                        {it?.rating || '—'}
                      </span>
                      {it?.safety_tier && (
                        <span className={`px-1.5 py-0.5 rounded border text-[9px] font-medium ${safetyBadgeClass(it.safety_tier)}`}>
                          {it.safety_tier}
                        </span>
                      )}
                      {it?.market_stage && (
                        <span className="px-1.5 py-0.5 rounded border border-[var(--border-subtle)] text-[9px] text-[var(--text-secondary)]">
                          {shortStage(it.market_stage)}
                        </span>
                      )}
                      {it?.macro_stance && (
                        <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${macroPillClass(it.macro_stance)}`}>
                          {it.macro_stance}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Desktop Watchlist Table (>= md) */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-xs font-mono tabular-nums">
              <thead className="text-[10px] uppercase text-[var(--text-muted)] border-b border-[var(--border-subtle)]">
                <tr>
                  <th className="py-2 text-left">Ticker</th>
                  <th className="py-2 text-right">Price</th>
                  <th className="py-2 text-right">FV / MoS%</th>
                  <th className="py-2 text-right"><MetricLabel label="Net R:R" term="net r:r" /></th>
                  <th className="py-2 text-right">Score</th>
                  <th className="py-2 text-center">Rating / Safety / Stage</th>
                  <th className="py-2 text-center">SL Macro</th>
                  <th className="py-2 text-right">Remove</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {watchlist.map((w) => {
                  const it = itemMap.get(w.symbol);
                  const changed = Boolean(w.last_seen_rating && it && w.last_seen_rating !== it.rating);
                  return (
                    <tr key={w.symbol}>
                      <td className="py-2 whitespace-nowrap">
                        <Link to={`/company/${encodeURIComponent(w.symbol)}`} className="font-bold text-blue-500 hover:underline">{w.symbol}</Link>
                        {changed && it && (
                          <button type="button" onClick={() => void ackWatch(w.symbol, it.rating)} className="ml-1.5 px-1 py-0.5 rounded bg-amber-500/20 text-amber-800 dark:text-amber-200 text-[9px] inline-flex items-center gap-0.5">
                            <Check size={9} /> Was {w.last_seen_rating}
                          </button>
                        )}
                      </td>
                      <td className="py-2 text-right">{fmtNum(it?.price)}</td>
                      <td className="py-2 text-right">
                        {fmtNum(it?.fair_value)} {it?.mos_pct != null && <span className={`text-[10px] ${it.mos_pct >= 15 ? 'text-emerald-500' : 'text-[var(--text-muted)]'}`}>({it.mos_pct > 0 ? '+' : ''}{it.mos_pct.toFixed(0)}%)</span>}
                      </td>
                      <td className="py-2 text-right">{it?.net_rr_ratio != null ? <span className="text-emerald-500 font-semibold">{it.net_rr_ratio.toFixed(2)}×</span> : '—'}</td>
                      <td className="py-2 text-right">{fmtNum(it?.composite, 1)}</td>
                      <td className="py-2 text-center">
                        <div className="flex flex-wrap justify-center gap-1">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] ${ratingBadgeClass(it?.rating)}`}>{it?.rating || '—'}</span>
                          {it?.safety_tier && <span className={`px-1.5 py-0.5 rounded border text-[9px] ${safetyBadgeClass(it.safety_tier)}`}>{it.safety_tier}</span>}
                          {it?.market_stage && <span className="px-1.5 py-0.5 rounded border border-[var(--border-subtle)] text-[9px]">{shortStage(it.market_stage)}</span>}
                        </div>
                      </td>
                      <td className="py-2 text-center">
                        {it?.macro_stance ? (
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${macroPillClass(it.macro_stance)}`}>
                            {it.macro_stance}
                          </span>
                        ) : '—'}
                      </td>
                      <td className="py-2 text-right">
                        <button type="button" onClick={() => void removeWatch(w.symbol)} className="text-[var(--text-muted)] hover:text-rose-500"><Trash2 size={13} /></button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            </div>
          </>
        )}
      </section>

      {user && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 min-w-0">
          {/* Holdings Table */}
          <section className="lg:col-span-2 glass-card p-4 space-y-3 min-w-0 overflow-x-hidden">
            <h2 className="text-sm font-bold text-[var(--text-primary)]">Holdings (Fee-Adjusted 1.12%/side)</h2>
            <div className="flex flex-wrap gap-2 text-xs items-center">
              <TickerAutocomplete items={items} value={hSym} onChange={setHSym} placeholder="Ticker" className="w-36" />
              <input type="number" min="0.0001" step="any" value={hQty} onChange={(e) => setHQty(e.target.value)} placeholder="Qty" className="glass-input px-2.5 py-1.5 w-24" />
              <input type="number" min="0" step="any" value={hPrice} onChange={(e) => setHPrice(e.target.value)} placeholder="Buy Price" className="glass-input px-2.5 py-1.5 w-28" />
              <button type="button" onClick={() => void addHolding()} className="px-3 py-1.5 btn-primary font-semibold">+ Add Holding</button>
            </div>
            {holdings.length > 0 && (
              <>
                {/* Mobile Compact Holdings Cards (< md) */}
                <div className="md:hidden space-y-2 min-w-0">
                  {holdings.map((h) => {
                    const it = itemMap.get(h.symbol);
                    const px = it?.price ?? h.buy_price;
                    const grossCost = h.quantity * h.buy_price;
                    const mv = h.quantity * px;
                    const netCost = grossCost * (1 + CSE_FEE_RATE);
                    const netExit = mv * (1 - CSE_FEE_RATE);
                    const netPnl = netExit - netCost;
                    const netPct = netCost > 0 ? (netPnl / netCost) * 100 : 0;
                    const bePx = h.buy_price * ((1 + CSE_FEE_RATE) / (1 - CSE_FEE_RATE));
                    return (
                      <div key={h.id} className="glass-sub p-3 space-y-2 min-w-0">
                        <div className="flex items-start justify-between gap-2 min-w-0">
                          <div className="min-w-0">
                            <Link to={`/company/${encodeURIComponent(h.symbol)}`} className="font-mono font-bold text-sm text-blue-500 hover:underline">
                              {h.symbol}
                            </Link>
                            <div className="text-[11px] font-mono text-[var(--text-muted)]">
                              {h.quantity.toLocaleString()} @ {fmtNum(px)} · BE {bePx.toFixed(2)}
                            </div>
                          </div>
                          <button type="button" aria-label={`Delete ${h.symbol} holding`} onClick={() => void deleteHolding(h.id)} className="p-1 text-[var(--text-muted)] hover:text-rose-500 shrink-0">
                            <Trash2 size={13} />
                          </button>
                        </div>
                        <div className="grid grid-cols-3 gap-2 text-[11px] font-mono tabular-nums">
                          <div className="min-w-0">
                            <div className="text-[9px] uppercase text-[var(--text-muted)]">Net P&amp;L</div>
                            <div className={`font-semibold truncate ${netPnl >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                              {fmtCompactLkr(netPnl)} ({netPct.toFixed(1)}%)
                            </div>
                          </div>
                          <div className="min-w-0">
                            <div className="text-[9px] uppercase text-[var(--text-muted)]">FV / MoS</div>
                            <div className="truncate">{fmtNum(it?.fair_value)} {it?.mos_pct != null ? `(${it.mos_pct.toFixed(0)}%)` : ''}</div>
                          </div>
                          <div className="min-w-0">
                            <div className="text-[9px] uppercase text-[var(--text-muted)]">Net R:R</div>
                            <div className="truncate">{it?.net_rr_ratio != null ? `${it.net_rr_ratio.toFixed(2)}×` : '—'}</div>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-1">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] ${ratingBadgeClass(it?.rating)}`}>{it?.rating || '—'}</span>
                          {it?.safety_tier && <span className={`px-1.5 py-0.5 rounded border text-[9px] ${safetyBadgeClass(it.safety_tier)}`}>{it.safety_tier}</span>}
                          {it?.macro_stance && <span className={`px-1.5 py-0.5 rounded border text-[9px] ${macroPillClass(it.macro_stance)}`}>{it.macro_stance}</span>}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Desktop Holdings Table (>= md) */}
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-xs font-mono tabular-nums">
                  <thead>
                    <tr className="text-[var(--text-muted)] border-b border-[var(--border-subtle)] text-right text-[10px] uppercase">
                      <th className="py-2 text-left">Ticker</th>
                      <th className="py-2">Qty / Px</th>
                      <th className="py-2">BE Px</th>
                      <th className="py-2">Net P&amp;L</th>
                      <th className="py-2">FV / MoS</th>
                      <th className="py-2">Net R:R</th>
                      <th className="py-2 text-center">Rating / Safety</th>
                      <th className="py-2">Tgt / 95%</th>
                      <th className="py-2 text-center">Macro</th>
                      <th className="py-2" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {holdings.map((h) => {
                      const it = itemMap.get(h.symbol);
                      const px = it?.price ?? h.buy_price;
                      const grossCost = h.quantity * h.buy_price;
                      const mv = h.quantity * px;
                      const netCost = grossCost * (1 + CSE_FEE_RATE);
                      const netExit = mv * (1 - CSE_FEE_RATE);
                      const netPnl = netExit - netCost;
                      const netPct = netCost > 0 ? (netPnl / netCost) * 100 : 0;
                      const bePx = h.buy_price * ((1 + CSE_FEE_RATE) / (1 - CSE_FEE_RATE));
                      return (
                        <tr key={h.id} className="text-right">
                          <td className="py-2 text-left whitespace-nowrap">
                            <Link to={`/company/${encodeURIComponent(h.symbol)}`} className="font-bold text-blue-500 hover:underline">{h.symbol}</Link>
                          </td>
                          <td className="py-2 whitespace-nowrap">{h.quantity.toLocaleString()} @ {fmtNum(px)}</td>
                          <td className="py-2">{bePx.toFixed(2)}</td>
                          <td className={`py-2 font-semibold whitespace-nowrap ${netPnl >= 0 ? 'text-emerald-500' : 'text-rose-500'}`} title={`Gross P&L: ${fmtCompactLkr(mv - grossCost)}`}>
                            {fmtCompactLkr(netPnl)} ({netPct.toFixed(1)}%)
                          </td>
                          <td className="py-2 whitespace-nowrap">{fmtNum(it?.fair_value)} {it?.mos_pct != null ? `(${it.mos_pct.toFixed(0)}%)` : ''}</td>
                          <td className="py-2">{it?.net_rr_ratio != null ? `${it.net_rr_ratio.toFixed(2)}×` : '—'}</td>
                          <td className="py-2 text-center">
                            <div className="flex flex-wrap justify-center gap-1">
                              <span className={`px-1.5 py-0.5 rounded border text-[9px] ${ratingBadgeClass(it?.rating)}`}>{it?.rating || '—'}</span>
                              {it?.safety_tier && <span className={`px-1.5 py-0.5 rounded border text-[9px] ${safetyBadgeClass(it.safety_tier)}`}>{it.safety_tier}</span>}
                            </div>
                          </td>
                          <td className="py-2 whitespace-nowrap">
                            {fmtNum(it?.target_price)} / <span className="text-rose-500">{it?.macro_downside_risk_pct != null ? `-${Math.abs(it.macro_downside_risk_pct).toFixed(0)}%` : '—'}</span>
                          </td>
                          <td className="py-2 text-center">
                            {it?.macro_stance ? <span className={`px-1.5 py-0.5 rounded border text-[9px] ${macroPillClass(it.macro_stance)}`}>{it.macro_stance}</span> : '—'}
                          </td>
                          <td className="py-2">
                            <button type="button" onClick={() => void deleteHolding(h.id)} className="text-[var(--text-muted)] hover:text-rose-500"><Trash2 size={12} /></button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                </div>
              </>
            )}
          </section>

          {/* Sector Allocation Donut */}
          <section className="glass-card p-4 flex flex-col">
            <h2 className="text-sm font-bold text-[var(--text-primary)] mb-2">Sector Allocation</h2>
            {summary.allocationData.length > 0 ? (
              <div className="space-y-2">
                <div className="h-[190px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={summary.allocationData} cx="50%" cy="50%" innerRadius={46} outerRadius={72} paddingAngle={2} dataKey="value">
                        {summary.allocationData.map((entry, idx) => (
                          <Cell key={entry.name} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip formatter={(v: any) => fmtCompactLkr(Number(v))} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                  {summary.allocationData.map((a, idx) => (
                    <span key={a.name} className="inline-flex items-center gap-1">
                      <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }} />
                      <span className="text-[var(--text-muted)]">{a.name}</span>
                      <strong>{summary.mkt > 0 ? `${((a.value / summary.mkt) * 100).toFixed(1)}%` : ''}</strong>
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex-1 flex items-center justify-center text-xs text-[var(--text-muted)]">Add holdings to view allocation.</div>
            )}
          </section>
        </div>
      )}

      {user && (
        <section className="glass-card p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-[var(--text-primary)]">Transaction Ledger</h2>
            <span className="text-[11px] font-mono text-[var(--text-muted)]">
              Realized: {fmtCompactLkr(ledgerRollup.realized)} · Dividends: {fmtCompactLkr(ledgerRollup.dividends)} · Fees Paid: {fmtCompactLkr(ledgerRollup.fees)}
            </span>
          </div>
          <div className="flex flex-wrap gap-2 text-xs items-center">
            <TickerAutocomplete items={items} value={txSym} onChange={setTxSym} placeholder="Ticker" className="w-32" />
            <select value={txType} onChange={(e) => setTxType(e.target.value as 'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT')} className="glass-input px-2 py-1.5">
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
              <option value="DIVIDEND">DIVIDEND</option>
              <option value="SPLIT">SPLIT</option>
            </select>
            <input type="number" step="any" value={txQty} onChange={(e) => setTxQty(e.target.value)} placeholder="Qty" className="glass-input px-2.5 py-1.5 w-20" />
            <input type="number" step="any" value={txPrice} onChange={(e) => setTxPrice(e.target.value)} placeholder="Price" className="glass-input px-2.5 py-1.5 w-24" />
            <input type="number" step="any" min="0" value={txFee} onChange={(e) => setTxFee(e.target.value)} placeholder="Fee" className="glass-input px-2.5 py-1.5 w-20" />
            <input type="date" value={txDate} onChange={(e) => setTxDate(e.target.value)} className="glass-input px-2 py-1.5" />
            <button type="button" onClick={() => void addTx()} className="px-3 py-1.5 btn-primary font-semibold">Record</button>
          </div>
          {txs.length > 0 && (
            <div className="space-y-1.5 text-xs font-mono">
              {txs.slice(0, 20).map((tx) => (
                <div key={tx.id} className="glass-sub px-3 py-1.5 flex flex-wrap justify-between items-center gap-2">
                  <span>{tx.tx_date} · <strong className="text-blue-500">{tx.symbol}</strong> · {tx.tx_type}</span>
                  <div className="flex items-center gap-2">
                    <span>Qty {tx.quantity ?? '—'} @ {tx.price ?? '—'} (Fee {tx.fee_amount})</span>
                    <button type="button" onClick={() => void deleteTx(tx.id)} className="text-[var(--text-muted)] hover:text-rose-500"><Trash2 size={12} /></button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
