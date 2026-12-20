import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Download, GitCompare, Plus, X } from 'lucide-react';
import type { ScreenerItem } from '../types.ts';
import { fetchScreenerData } from '../lib/data.ts';
import { downloadCsv, fmtNum, isFinancialSector, ratingBadgeClass } from '../lib/format.ts';

type SortKey = 'composite' | 'pe' | 'pb' | 'roe' | 'div_yield' | 'debt_to_equity' | 'price' | 'mos_pct';

export default function ScreenerPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [q, setQ] = useState('');
  const [rating, setRating] = useState(searchParams.get('rating') || 'All');
  const [sector, setSector] = useState(searchParams.get('sector') || 'All');
  const [shareClass, setShareClass] = useState('All');
  const [safety, setSafety] = useState('All');
  const [spSl20Only, setSpSl20Only] = useState(false);
  const [maxPe, setMaxPe] = useState('');
  const [minRoe, setMinRoe] = useState('');
  const [sortBy, setSortBy] = useState<SortKey>('composite');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [compareTray, setCompareTray] = useState<string[]>([]);

  useEffect(() => {
    void fetchScreenerData().then((d) => {
      setItems(d);
      setLoading(false);
    });
  }, []);

  const sectors = useMemo(() => Array.from(new Set(items.map((i) => i.sector))).sort(), [items]);

  const filtered = useMemo(() => {
    const query = q.trim().toLowerCase();
    const peLim = maxPe ? Number(maxPe) : null;
    const roeMin = minRoe ? Number(minRoe) : null;
    return items
      .filter((it) => {
        if (query && !it.symbol.toLowerCase().includes(query) && !it.name.toLowerCase().includes(query)) return false;
        if (rating !== 'All' && it.rating !== rating) return false;
        if (sector !== 'All' && it.sector !== sector) return false;
        if (shareClass === 'N' && !it.symbol.endsWith('.N0000')) return false;
        if (shareClass === 'X' && !it.symbol.endsWith('.X0000')) return false;
        if (safety !== 'All' && it.safety_tier !== safety) return false;
        if (spSl20Only && !it.is_sp_sl20) return false;
        if (peLim !== null && Number.isFinite(peLim) && (it.pe === null || it.pe <= 0 || it.pe > peLim)) return false;
        if (roeMin !== null && Number.isFinite(roeMin) && (it.roe === null || it.roe < roeMin)) return false;
        return true;
      })
      .sort((a, b) => {
        const av = a[sortBy];
        const bv = b[sortBy];
        if (av === null && bv === null) return 0;
        if (av === null) return 1;
        if (bv === null) return -1;
        return sortDir === 'desc' ? (bv as number) - (av as number) : (av as number) - (bv as number);
      });
  }, [items, q, rating, sector, shareClass, safety, spSl20Only, maxPe, minRoe, sortBy, sortDir]);

  const toggleCompare = (sym: string) => {
    setCompareTray((prev) => {
      if (prev.includes(sym)) return prev.filter((x) => x !== sym);
      if (prev.length >= 4) return prev;
      return [...prev, sym];
    });
  };

  const applyPreset = (name: string) => {
    setRating('All');
    setSector('All');
    setMaxPe('');
    setMinRoe('');
    setSafety('All');
    setSpSl20Only(false);
    if (name === 'top') {
      setSortBy('composite');
      setSortDir('desc');
    } else if (name === 'banks') {
      setSector('Banks');
      setSortBy('composite');
      setSortDir('desc');
    } else if (name === 'high_roe') {
      setMinRoe('15');
      setSortBy('roe');
      setSortDir('desc');
    } else if (name === 'div') {
      setSortBy('div_yield');
      setSortDir('desc');
    } else if (name === 'low_debt') {
      setSafety('Safe');
      setSortBy('debt_to_equity');
      setSortDir('asc');
    }
  };

  if (loading) return <div className="glass-card rounded-2xl p-8 text-center text-sm text-slate-400">Loading screener...</div>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Screener &amp; Recommendations</h1>
          <p className="text-xs text-slate-400">{filtered.length} of {items.length} CSE equities shown</p>
        </div>
        <button
          type="button"
          onClick={() => downloadCsv('cse-screener.csv', filtered as unknown as Record<string, unknown>[])}
          className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 border border-white/15 text-xs font-semibold flex items-center gap-1.5"
        >
          <Download size={13} /> Export CSV
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {[
          ['top', 'Top Ranked'],
          ['high_roe', 'High ROE (15%+)'],
          ['low_debt', 'Safe / Low Debt'],
          ['banks', 'Banks'],
          ['div', 'Dividend Focus'],
        ].map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => applyPreset(k)}
            className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/5 hover:bg-sky-500/20 border border-white/10 text-slate-200"
          >
            {lbl}
          </button>
        ))}
      </div>

      <div className="glass-card rounded-2xl p-3.5 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 text-xs">
        <input
          type="text"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Ticker / name"
          className="glass-input px-2.5 py-1.5 col-span-2"
        />
        <select value={rating} onChange={(e) => setRating(e.target.value)} className="glass-input px-2 py-1.5">
          {['All', 'Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data'].map((r) => (
            <option key={r} value={r}>{r === 'All' ? 'All Ratings' : r}</option>
          ))}
        </select>
        <select value={sector} onChange={(e) => setSector(e.target.value)} className="glass-input px-2 py-1.5">
          <option value="All">All Sectors</option>
          {sectors.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={safety} onChange={(e) => setSafety(e.target.value)} className="glass-input px-2 py-1.5">
          <option value="All">All Safety</option>
          <option value="Safe">Safe</option>
          <option value="Moderate">Moderate</option>
          <option value="High Risk">High Risk</option>
        </select>
        <select value={shareClass} onChange={(e) => setShareClass(e.target.value)} className="glass-input px-2 py-1.5">
          <option value="All">All Classes</option>
          <option value="N">Voting (.N0000)</option>
          <option value="X">Non-Voting (.X0000)</option>
        </select>
        <input
          type="number"
          value={maxPe}
          onChange={(e) => setMaxPe(e.target.value)}
          placeholder="Max P/E"
          className="glass-input px-2 py-1.5"
        />
        <input
          type="number"
          value={minRoe}
          onChange={(e) => setMinRoe(e.target.value)}
          placeholder="Min ROE %"
          className="glass-input px-2 py-1.5"
        />
        <div className="col-span-2 sm:col-span-4 lg:col-span-8 flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-white/10">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" checked={spSl20Only} onChange={(e) => setSpSl20Only(e.target.checked)} className="accent-sky-500" />
            S&amp;P SL20 Only
          </label>
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-slate-400">Sort:</span>
            <select value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)} className="glass-input px-2 py-1 text-xs">
              <option value="composite">Composite Score</option>
              <option value="pe">P/E Ratio</option>
              <option value="pb">P/B Ratio</option>
              <option value="roe">ROE %</option>
              <option value="div_yield">Dividend Yield %</option>
              <option value="debt_to_equity">Debt / Equity</option>
              <option value="mos_pct">Margin of Safety %</option>
              <option value="price">Price</option>
            </select>
            <button
              type="button"
              onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
              className="px-2 py-1 rounded-lg bg-white/10 text-xs font-mono"
            >
              {sortDir === 'desc' ? '↓' : '↑'}
            </button>
          </div>
        </div>
      </div>

      {/* Desktop Table */}
      <div className="hidden md:block glass-card rounded-2xl overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-slate-400 border-b border-white/10 text-left">
              <th className="p-3">Company</th>
              <th className="p-3">Rating</th>
              <th className="p-3 text-right">Score</th>
              <th className="p-3 text-right">Price</th>
              <th className="p-3 text-right">P/E</th>
              <th className="p-3 text-right">P/B</th>
              <th className="p-3 text-right">ROE%</th>
              <th className="p-3 text-right">D/E</th>
              <th className="p-3 text-right">Div%</th>
              <th className="p-3 text-right">Compare</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((it) => {
              const fin = isFinancialSector(it.sector);
              const inTray = compareTray.includes(it.symbol);
              return (
                <tr key={it.symbol} className="border-b border-white/5 hover:bg-white/5">
                  <td className="p-3">
                    <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="font-mono font-bold text-sky-300 hover:underline">
                      {it.symbol}
                    </Link>
                    {it.is_sp_sl20 && <span className="ml-1.5 text-[9px] px-1 rounded bg-amber-500/20 text-amber-300">SL20</span>}
                    <div className="text-[11px] text-slate-400 truncate max-w-[200px]">{it.name} · {it.sector}</div>
                  </td>
                  <td className="p-3">
                    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold whitespace-nowrap ${ratingBadgeClass(it.rating)}`}>
                      {it.rating}
                    </span>
                  </td>
                  <td className="p-3 text-right font-mono font-bold text-white">{fmtNum(it.composite, 1)}</td>
                  <td className="p-3 text-right font-mono">{fmtNum(it.price)}</td>
                  <td className="p-3 text-right font-mono">{fmtNum(it.pe, 1)}</td>
                  <td className="p-3 text-right font-mono">{fmtNum(it.pb, 2)}</td>
                  <td className="p-3 text-right font-mono">{fmtNum(it.roe, 1)}</td>
                  <td className="p-3 text-right font-mono text-slate-300">{fin ? 'N/A' : fmtNum(it.debt_to_equity, 2)}</td>
                  <td className="p-3 text-right font-mono">{fmtNum(it.div_yield, 1)}</td>
                  <td className="p-3 text-right">
                    <button
                      type="button"
                      onClick={() => toggleCompare(it.symbol)}
                      className={`px-2 py-1 rounded-lg text-[10px] font-semibold border inline-flex items-center gap-1 ${
                        inTray
                          ? 'bg-sky-500/25 border-sky-400 text-sky-200'
                          : 'bg-white/5 border-white/10 text-slate-300 hover:bg-white/10'
                      }`}
                    >
                      {inTray ? <X size={10} /> : <Plus size={10} />} Compare
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Mobile Cards */}
      <div className="md:hidden space-y-2.5">
        {filtered.slice(0, 60).map((it) => (
          <div key={it.symbol} className="glass-card rounded-xl p-3 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="min-w-0">
                <div className="font-mono font-bold text-sm text-sky-300">{it.symbol}</div>
                <div className="text-[11px] text-slate-300 truncate">{it.name}</div>
              </Link>
              <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold shrink-0 ${ratingBadgeClass(it.rating)}`}>
                {it.rating}
              </span>
            </div>
            <div className="grid grid-cols-4 gap-2 text-[11px] font-mono">
              <div><div className="text-slate-400 text-[10px]">Score</div>{fmtNum(it.composite, 1)}</div>
              <div><div className="text-slate-400 text-[10px]">Price</div>{fmtNum(it.price)}</div>
              <div><div className="text-slate-400 text-[10px]">P/E</div>{fmtNum(it.pe, 1)}</div>
              <div><div className="text-slate-400 text-[10px]">ROE%</div>{fmtNum(it.roe, 1)}</div>
            </div>
            <button
              type="button"
              onClick={() => toggleCompare(it.symbol)}
              className="w-full py-1.5 rounded-lg bg-white/5 border border-white/10 text-[11px] text-slate-200"
            >
              {compareTray.includes(it.symbol) ? 'Remove from Compare' : '+ Add to Compare'}
            </button>
          </div>
        ))}
      </div>

      {compareTray.length > 0 && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 glass-card rounded-2xl px-4 py-2.5 flex items-center gap-3 shadow-2xl border-sky-400/40">
          <div className="flex flex-wrap gap-1.5">
            {compareTray.map((s) => (
              <span key={s} className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-200 text-xs font-mono flex items-center gap-1">
                {s}
                <button type="button" onClick={() => toggleCompare(s)}><X size={11} /></button>
              </span>
            ))}
          </div>
          <button
            type="button"
            disabled={compareTray.length < 2}
            onClick={() => navigate(`/compare?s=${encodeURIComponent(compareTray.join(','))}`)}
            className="px-3 py-1.5 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs flex items-center gap-1 disabled:opacity-40 whitespace-nowrap"
          >
            <GitCompare size={13} /> Compare ({compareTray.length}/4)
          </button>
        </div>
      )}
    </div>
  );
}
