import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Check, GitCompare, Plus, Trash2 } from 'lucide-react';
import type { ScreenerItem, UserHoldingRow, UserTransactionRow, UserWatchlistRow } from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchScreenerData } from '../lib/data.ts';
import { fmtCompactLkr, fmtNum, ratingBadgeClass } from '../lib/format.ts';
import { supabase } from '../lib/supabase.ts';

const GUEST_WATCH_KEY = 'cse_cloud_guest_watchlist';

export default function PortfolioPage() {
  const { user, signInWithGoogle } = useAuth();
  const [items, setItems] = useState<ScreenerItem[]>([]);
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
    void fetchScreenerData().then(setItems);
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
      supabase.from('user_transactions').select('*').eq('user_id', user.id).order('tx_date', { ascending: false }).limit(50),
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
    void loadUserData();
  };

  const summary = useMemo(() => {
    let cost = 0;
    let mkt = 0;
    const bySec = new Map<string, number>();
    const bySym = new Map<string, number>();
    let wScore = 0;
    let wPe = 0;
    let wPeDen = 0;
    let wDiv = 0;
    for (const h of holdings) {
      const it = itemMap.get(h.symbol);
      const px = it?.price ?? h.buy_price;
      const mv = h.quantity * px;
      cost += h.quantity * h.buy_price;
      mkt += mv;
      bySym.set(h.symbol, (bySym.get(h.symbol) || 0) + mv);
      const sec = it?.sector || 'Unknown';
      bySec.set(sec, (bySec.get(sec) || 0) + mv);
      if (it?.composite != null) wScore += mv * it.composite;
      if (it?.pe != null && it.pe > 0) {
        wPe += mv * it.pe;
        wPeDen += mv;
      }
      if (it?.div_yield != null) wDiv += mv * it.div_yield;
    }
    const warnings: string[] = [];
    if (mkt > 0) {
      for (const [s, v] of bySym.entries()) {
        if ((v / mkt) > 0.25) warnings.push(`Single-stock concentration: ${s} is ${((v / mkt) * 100).toFixed(1)}% (>25%).`);
      }
      for (const [sec, v] of bySec.entries()) {
        if ((v / mkt) > 0.40) warnings.push(`Sector concentration: ${sec} is ${((v / mkt) * 100).toFixed(1)}% (>40%).`);
      }
    }
    return {
      cost,
      mkt,
      pnl: mkt - cost,
      pnlPct: cost > 0 ? ((mkt - cost) / cost) * 100 : 0,
      wScore: mkt > 0 ? wScore / mkt : null,
      wPe: wPeDen > 0 ? wPe / wPeDen : null,
      wDiv: mkt > 0 ? wDiv / mkt : null,
      warnings,
      heldSymbols: Array.from(bySym.keys()).slice(0, 4),
    };
  }, [holdings, itemMap]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Portfolio &amp; Watchlist</h1>
          <p className="text-xs text-slate-400">Synced securely to your Google account via Supabase RLS</p>
        </div>
        {summary.heldSymbols.length >= 2 && (
          <Link
            to={`/compare?s=${encodeURIComponent(summary.heldSymbols.join(','))}`}
            className="px-3 py-1.5 rounded-xl bg-sky-500/20 border border-sky-400/30 text-sky-200 text-xs font-semibold flex items-center gap-1.5"
          >
            <GitCompare size={13} /> Compare Held Stocks
          </Link>
        )}
      </div>

      {!user && (
        <div className="glass-card rounded-lg p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-sky-400/30">
          <div className="space-y-1">
            <div className="text-sm font-bold text-white">Sign in with Google to sync Holdings &amp; Transactions</div>
            <p className="text-xs text-slate-300">
              Guests can still maintain a browser-local watchlist below. Sign in with Gmail to unlock cross-device portfolio P&amp;L, transaction ledger, and saved scenarios.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void signInWithGoogle()}
            className="px-4 py-2 rounded-xl bg-white text-slate-900 font-bold text-xs shrink-0 hover:bg-slate-100"
          >
            Continue with Google
          </button>
        </div>
      )}

      {user && holdings.length > 0 && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="glass-card rounded-lg p-3.5"><div className="text-[10px] font-mono text-slate-400 uppercase">Market Value</div><div className="text-xl font-mono font-bold text-white">{fmtCompactLkr(summary.mkt)}</div></div>
            <div className="glass-card rounded-lg p-3.5"><div className="text-[10px] font-mono text-slate-400 uppercase">Unrealized P&amp;L</div><div className={`text-xl font-mono font-bold ${summary.pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{fmtCompactLkr(summary.pnl)} ({fmtNum(summary.pnlPct, 1)}%)</div></div>
            <div className="glass-card rounded-lg p-3.5"><div className="text-[10px] font-mono text-slate-400 uppercase">Weighted Score</div><div className="text-xl font-mono font-bold text-sky-300">{fmtNum(summary.wScore, 1)}</div></div>
            <div className="glass-card rounded-lg p-3.5"><div className="text-[10px] font-mono text-slate-400 uppercase">Wtd P/E / Div%</div><div className="text-lg font-mono font-bold text-white">{fmtNum(summary.wPe, 1)} / {fmtNum(summary.wDiv, 1)}%</div></div>
          </div>
          {summary.warnings.map((w, i) => (
            <div key={i} className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200 flex items-center gap-2">
              <AlertTriangle size={14} /> {w}
            </div>
          ))}
        </div>
      )}

      <section className="glass-card rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-white">Watchlist</h2>
          <div className="flex gap-1.5">
            <input type="text" value={newWatchSym} onChange={(e) => setNewWatchSym(e.target.value)} placeholder="COMB.N0000" className="glass-input px-2.5 py-1 text-xs w-32" />
            <button type="button" onClick={() => void addWatch()} className="px-2.5 py-1 rounded-md bg-[#1D4ED8] hover:bg-[#1E40AF] dark:bg-[#2962FF] dark:hover:bg-[#1E53E5] text-white font-semibold text-xs flex items-center gap-1 transition-colors">
              <Plus size={12} /> Add
            </button>
          </div>
        </div>
        {watchlist.length === 0 ? (
          <div className="text-xs text-slate-400">Your watchlist is empty.</div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {watchlist.map((w) => {
              const it = itemMap.get(w.symbol);
              const changed = Boolean(w.last_seen_rating && it && w.last_seen_rating !== it.rating);
              return (
                <div key={w.symbol} className="glass-sub rounded-xl p-3 flex items-center justify-between gap-2 text-xs">
                  <div>
                    <Link to={`/company/${encodeURIComponent(w.symbol)}`} className="font-mono font-bold text-sky-300 hover:underline">{w.symbol}</Link>
                    <div className="text-[11px] font-mono text-slate-300">Rs {fmtNum(it?.price)} · Score {fmtNum(it?.composite, 1)}</div>
                    <div className="flex items-center gap-1 mt-1">
                      <span className={`px-1.5 py-0.5 rounded-full border text-[9px] ${ratingBadgeClass(it?.rating)}`}>{it?.rating || '—'}</span>
                      {changed && (
                        <button type="button" onClick={() => void ackWatch(w.symbol, it!.rating)} className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[9px] inline-flex items-center gap-0.5">
                          <Check size={9} /> Was {w.last_seen_rating}
                        </button>
                      )}
                    </div>
                  </div>
                  <button type="button" onClick={() => void removeWatch(w.symbol)} className="text-slate-400 hover:text-rose-400"><Trash2 size={13} /></button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {user && (
        <>
          <section className="glass-card rounded-lg p-4 space-y-3">
            <h2 className="text-sm font-bold text-white">Holdings</h2>
            <div className="flex flex-wrap gap-2 text-xs">
              <input type="text" value={hSym} onChange={(e) => setHSym(e.target.value)} placeholder="Ticker" className="glass-input px-2.5 py-1.5 w-28" />
              <input type="number" value={hQty} onChange={(e) => setHQty(e.target.value)} placeholder="Qty" className="glass-input px-2.5 py-1.5 w-24" />
              <input type="number" value={hPrice} onChange={(e) => setHPrice(e.target.value)} placeholder="Buy Price" className="glass-input px-2.5 py-1.5 w-28" />
              <button type="button" onClick={() => void addHolding()} className="px-3 py-1.5 rounded-md bg-[#1D4ED8] hover:bg-[#1E40AF] dark:bg-[#2962FF] dark:hover:bg-[#1E53E5] text-white font-semibold transition-colors">+ Add Holding</button>
            </div>
            {holdings.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs font-mono">
                  <thead>
                    <tr className="text-slate-400 border-b border-white/10 text-right">
                      <th className="py-2 text-left">Ticker</th><th className="py-2">Qty</th><th className="py-2">Avg Cost</th><th className="py-2">Price</th><th className="py-2">Value</th><th className="py-2">P&amp;L</th><th className="py-2" />
                    </tr>
                  </thead>
                  <tbody>
                    {holdings.map((h) => {
                      const px = itemMap.get(h.symbol)?.price ?? h.buy_price;
                      const mv = h.quantity * px;
                      const pnl = mv - h.quantity * h.buy_price;
                      return (
                        <tr key={h.id} className="border-b border-white/5 text-right">
                          <td className="py-2 text-left"><Link to={`/company/${encodeURIComponent(h.symbol)}`} className="font-bold text-sky-300 hover:underline">{h.symbol}</Link></td>
                          <td className="py-2">{h.quantity.toLocaleString()}</td>
                          <td className="py-2">{fmtNum(h.buy_price)}</td>
                          <td className="py-2">{fmtNum(px)}</td>
                          <td className="py-2">{fmtCompactLkr(mv)}</td>
                          <td className={`py-2 ${pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{fmtCompactLkr(pnl)}</td>
                          <td className="py-2"><button type="button" onClick={() => void deleteHolding(h.id)} className="text-slate-400 hover:text-rose-400"><Trash2 size={12} /></button></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="glass-card rounded-lg p-4 space-y-3">
            <h2 className="text-sm font-bold text-white">Transaction Ledger</h2>
            <div className="flex flex-wrap gap-2 text-xs">
              <input type="text" value={txSym} onChange={(e) => setTxSym(e.target.value)} placeholder="Ticker" className="glass-input px-2.5 py-1.5 w-28" />
              <select value={txType} onChange={(e) => setTxType(e.target.value as 'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT')} className="glass-input px-2 py-1.5">
                <option value="BUY">BUY</option>
                <option value="SELL">SELL</option>
                <option value="DIVIDEND">DIVIDEND</option>
                <option value="SPLIT">SPLIT</option>
              </select>
              <input type="number" value={txQty} onChange={(e) => setTxQty(e.target.value)} placeholder="Qty" className="glass-input px-2.5 py-1.5 w-20" />
              <input type="number" value={txPrice} onChange={(e) => setTxPrice(e.target.value)} placeholder="Price" className="glass-input px-2.5 py-1.5 w-24" />
              <input type="number" value={txFee} onChange={(e) => setTxFee(e.target.value)} placeholder="Fee" className="glass-input px-2.5 py-1.5 w-20" />
              <input type="date" value={txDate} onChange={(e) => setTxDate(e.target.value)} className="glass-input px-2 py-1.5" />
              <button type="button" onClick={() => void addTx()} className="px-3 py-1.5 rounded-md bg-[#1D4ED8] hover:bg-[#1E40AF] dark:bg-[#2962FF] dark:hover:bg-[#1E53E5] text-white font-semibold transition-colors">Record</button>
            </div>
            {txs.length > 0 && (
              <div className="space-y-1.5 text-xs font-mono">
                {txs.slice(0, 15).map((tx) => (
                  <div key={tx.id} className="glass-sub rounded-lg px-3 py-1.5 flex flex-wrap justify-between gap-2">
                    <span>{tx.tx_date} · <strong className="text-sky-300">{tx.symbol}</strong> · {tx.tx_type}</span>
                    <span>Qty {tx.quantity ?? '—'} @ {tx.price ?? '—'} (Fee {tx.fee_amount})</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
