import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Clock, Edit2, Pin, PieChart, Plus, Trash2, X } from 'lucide-react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { ComparisonHistoryItem, PriceMonthly, ReportRow, ScreenerItem } from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import {
  clearUnpinnedCompareHistory,
  deleteCompareHistoryItem,
  listCompareHistory,
  normalizeCompareKey,
  recordCompareHistory,
  updateCompareHistoryItem,
} from '../lib/compareHistory.ts';
import { fetchMonthlyPricesForSymbols, fetchReportsForSymbols, fetchScreenerData } from '../lib/data.ts';
import { fmtMonth, fmtNum, isFinancialSector, ratingBadgeClass } from '../lib/format.ts';

const LINE_COLORS = ['#38bdf8', '#10b981', '#f59e0b', '#f43f5e', '#94a3b8'];

export default function ComparePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { user, signInWithGoogle } = useAuth();

  const [allItems, setAllItems] = useState<ScreenerItem[]>([]);
  const [monthly, setMonthly] = useState<PriceMonthly[]>([]);
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [history, setHistory] = useState<ComparisonHistoryItem[]>([]);
  const [addInput, setAddInput] = useState('');
  const [historyFilter, setHistoryFilter] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');

  const selectedSymbols = useMemo(() => {
    const raw = searchParams.get('s') || '';
    return Array.from(new Set(raw.split(',').map((x) => x.trim().toUpperCase()).filter(Boolean))).slice(0, 4);
  }, [searchParams]);

  useEffect(() => {
    void fetchScreenerData().then(setAllItems);
  }, []);

  const refreshHistory = () => {
    void listCompareHistory(user?.id || null).then(setHistory);
  };

  useEffect(() => {
    refreshHistory();
  }, [user?.id]);

  useEffect(() => {
    if (selectedSymbols.length === 0) {
      setMonthly([]);
      setReports([]);
      return;
    }
    void fetchMonthlyPricesForSymbols(selectedSymbols).then(setMonthly);
    void fetchReportsForSymbols(selectedSymbols).then(setReports);
    if (selectedSymbols.length >= 2) {
      void recordCompareHistory(user?.id || null, selectedSymbols).then(() => refreshHistory());
    }
  }, [selectedSymbols.join(','), user?.id]);

  const itemMap = useMemo(() => new Map(allItems.map((i) => [i.symbol, i])), [allItems]);
  const cols = useMemo(() => selectedSymbols.map((s) => itemMap.get(s)).filter(Boolean) as ScreenerItem[], [selectedSymbols, itemMap]);

  const fyMonths = useMemo(() => new Set(cols.map((c) => c.fiscal_year_end_month).filter(Boolean)), [cols]);
  const hasFyMismatch = fyMonths.size > 1;

  const latestReportMap = useMemo(() => {
    const map = new Map<string, ReportRow>();
    for (const r of reports) {
      if (!map.has(r.symbol)) map.set(r.symbol, r);
    }
    return map;
  }, [reports]);

  const normChartData = useMemo(() => {
    const months = Array.from(new Set(monthly.map((m) => m.month))).sort();
    if (!months.length) return [];
    const baseBySym = new Map<string, number>();
    const map = new Map<string, Map<string, number>>();
    for (const m of monthly) {
      if (!map.has(m.symbol)) map.set(m.symbol, new Map());
      map.get(m.symbol)!.set(m.month, m.close);
      if (!baseBySym.has(m.symbol) && m.close > 0) baseBySym.set(m.symbol, m.close);
    }
    return months.map((mo) => {
      const row: Record<string, string | number> = { month: mo };
      for (const s of [...selectedSymbols, 'ASPI']) {
        const px = map.get(s)?.get(mo);
        const base = baseBySym.get(s);
        if (px !== undefined && base) {
          row[s] = Number((((px / base) - 1) * 100).toFixed(2));
        }
      }
      return row;
    });
  }, [monthly, selectedSymbols]);

  const addSymbol = (sym: string) => {
    const up = sym.trim().toUpperCase();
    if (!up || selectedSymbols.includes(up) || selectedSymbols.length >= 4) return;
    setSearchParams({ s: [...selectedSymbols, up].join(',') });
    setAddInput('');
  };

  const removeSymbol = (sym: string) => {
    const next = selectedSymbols.filter((s) => s !== sym);
    setSearchParams(next.length ? { s: next.join(',') } : {});
  };

  const filteredHistory = useMemo(() => {
    const q = historyFilter.trim().toLowerCase();
    if (!q) return history;
    return history.filter((h) => (h.title || '').toLowerCase().includes(q) || h.symbols_key.toLowerCase().includes(q));
  }, [history, historyFilter]);

  const metricRows: Array<{ label: string; get: (c: ScreenerItem) => number | null; dir: 'high' | 'low' | 'none'; finNa?: boolean; fmt?: (v: number | null) => string }> = [
    { label: 'Composite Score', get: (c) => c.composite, dir: 'high', fmt: (v) => fmtNum(v, 1) },
    { label: 'Price (LKR)', get: (c) => c.price, dir: 'none', fmt: (v) => fmtNum(v, 2) },
    { label: 'P/E (TTM)', get: (c) => (c.pe && c.pe > 0 ? c.pe : null), dir: 'low', fmt: (v) => fmtNum(v, 1) },
    { label: 'P/B', get: (c) => (c.pb && c.pb > 0 ? c.pb : null), dir: 'low', fmt: (v) => fmtNum(v, 2) },
    { label: 'ROE %', get: (c) => c.roe, dir: 'high', fmt: (v) => `${fmtNum(v, 1)}%` },
    { label: 'Net Margin %', get: (c) => (isFinancialSector(c.sector) ? null : c.net_margin), dir: 'high', finNa: true, fmt: (v) => `${fmtNum(v, 1)}%` },
    { label: 'Debt / Equity', get: (c) => (isFinancialSector(c.sector) ? null : c.debt_to_equity), dir: 'low', finNa: true, fmt: (v) => fmtNum(v, 2) },
    { label: 'Dividend Yield %', get: (c) => c.div_yield, dir: 'high', fmt: (v) => `${fmtNum(v, 1)}%` },
    { label: 'Margin of Safety %', get: (c) => c.mos_pct, dir: 'high', fmt: (v) => `${fmtNum(v, 1)}%` },
    { label: 'Beta vs ASPI', get: (c) => c.beta, dir: 'none', fmt: (v) => fmtNum(v, 2) },
  ];

  const suggestions = useMemo(() => {
    const q = addInput.trim().toLowerCase();
    if (!q) return [];
    return allItems
      .filter((i) => !selectedSymbols.includes(i.symbol))
      .filter((i) => i.symbol.toLowerCase().includes(q) || i.name.toLowerCase().includes(q))
      .slice(0, 6);
  }, [allItems, addInput, selectedSymbols]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Compare Stocks</h1>
          <p className="text-xs text-slate-400">Side-by-side matrix for 2–4 CSE stocks with shareable URL</p>
        </div>
        {selectedSymbols.length >= 2 && (
          <button
            type="button"
            onClick={() => navigate(`/optimizer?symbols=${encodeURIComponent(selectedSymbols.join(','))}`)}
            className="px-3 py-1.5 rounded-xl bg-sky-500/20 hover:bg-sky-500/30 border border-sky-400/30 text-sky-200 text-xs font-semibold flex items-center gap-1.5"
          >
            <PieChart size={13} /> Send to Optimizer
          </button>
        )}
      </div>

      <div className="glass-card rounded-2xl p-3.5 flex flex-wrap items-center gap-2">
        {selectedSymbols.map((s) => (
          <span key={s} className="px-2.5 py-1 rounded-full bg-sky-500/20 border border-sky-400/30 text-sky-200 text-xs font-mono flex items-center gap-1.5">
            {s}
            <button type="button" onClick={() => removeSymbol(s)}><X size={12} /></button>
          </span>
        ))}
        {selectedSymbols.length < 4 && (
          <div className="relative flex-1 min-w-[200px] max-w-xs">
            <input
              type="text"
              value={addInput}
              onChange={(e) => setAddInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && suggestions[0]) addSymbol(suggestions[0].symbol);
              }}
              placeholder="Add stock (e.g. COMB.N0000)..."
              className="w-full glass-input px-3 py-1.5 text-xs"
            />
            {suggestions.length > 0 && (
              <div className="absolute left-0 mt-1 w-full bg-[#0f172a]/95 border border-white/15 rounded-xl shadow-2xl z-30 overflow-hidden">
                {suggestions.map((sg) => (
                  <button
                    key={sg.symbol}
                    type="button"
                    onClick={() => addSymbol(sg.symbol)}
                    className="w-full px-3 py-2 text-left text-xs hover:bg-white/10 flex justify-between items-center"
                  >
                    <span className="font-mono font-bold text-white">{sg.symbol}</span>
                    <Plus size={12} className="text-sky-400" />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {hasFyMismatch && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
          Warning: Selected stocks have different fiscal year-end months. Check period alignment before comparing annual totals.
        </div>
      )}

      {cols.length > 0 && (
        <div className="glass-card rounded-2xl overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-white/10 text-left">
                <th className="p-3 sticky left-0 bg-[#0b1224]/95 min-w-[150px] text-slate-400">Metric</th>
                {cols.map((c) => {
                  const rep = latestReportMap.get(c.symbol);
                  return (
                    <th key={c.symbol} className="p-3 min-w-[150px]">
                      <Link to={`/company/${encodeURIComponent(c.symbol)}`} className="font-mono font-bold text-sky-300 hover:underline">
                        {c.symbol}
                      </Link>
                      <div className="text-[10px] font-normal text-slate-400 truncate max-w-[150px]">{c.sector}</div>
                      <div className="flex flex-wrap gap-1 mt-1">
                        <span className={`px-1.5 py-0.5 rounded-full border text-[9px] ${ratingBadgeClass(c.rating)}`}>{c.rating}</span>
                        <span className="px-1.5 py-0.5 rounded bg-white/10 text-[9px] text-slate-300">FY {fmtMonth(c.fiscal_year_end_month)}</span>
                        {rep && <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[9px]">{rep.verification_method}</span>}
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {metricRows.map((mr) => {
                const vals = cols.map((c) => mr.get(c));
                const validNums = vals.filter((v): v is number => v !== null && Number.isFinite(v));
                const best = mr.dir === 'high' && validNums.length > 1
                  ? Math.max(...validNums)
                  : mr.dir === 'low' && validNums.length > 1
                    ? Math.min(...validNums)
                    : null;
                return (
                  <tr key={mr.label} className="border-b border-white/5">
                    <td className="p-3 sticky left-0 bg-[#0b1224]/95 text-slate-300 font-medium">{mr.label}</td>
                    {cols.map((c, idx) => {
                      const v = vals[idx];
                      const isBest = best !== null && v === best;
                      const isFinNa = mr.finNa && isFinancialSector(c.sector);
                      return (
                        <td
                          key={c.symbol}
                          className={`p-3 font-mono ${isBest ? 'bg-emerald-500/10 text-emerald-300 font-bold' : 'text-slate-100'}`}
                        >
                          {isFinNa ? 'N/A — Fin' : mr.fmt ? mr.fmt(v) : fmtNum(v)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {normChartData.length > 1 && (
        <div className="glass-card rounded-2xl p-4 space-y-3">
          <div className="text-sm font-bold text-white">Normalized Return vs ASPI (%)</div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={normChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                <XAxis dataKey="month" stroke="#94a3b8" fontSize={10} />
                <YAxis stroke="#94a3b8" fontSize={10} tickFormatter={(v) => `${v}%`} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} />
                <Legend />
                {[...selectedSymbols, 'ASPI'].map((s, idx) => (
                  <Line
                    key={s}
                    type="monotone"
                    dataKey={s}
                    stroke={s === 'ASPI' ? '#94a3b8' : LINE_COLORS[idx % 4]}
                    strokeDasharray={s === 'ASPI' ? '4 4' : undefined}
                    dot={false}
                    strokeWidth={s === 'ASPI' ? 1.5 : 2}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <section className="glass-card rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Clock size={15} className="text-sky-400" /> Saved Comparison History
          </h2>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={historyFilter}
              onChange={(e) => setHistoryFilter(e.target.value)}
              placeholder="Filter history..."
              className="glass-input px-2.5 py-1 text-xs"
            />
            <button
              type="button"
              onClick={() => void clearUnpinnedCompareHistory(user?.id || null).then(refreshHistory)}
              className="px-2.5 py-1 rounded-lg bg-white/5 hover:bg-rose-500/20 text-xs text-slate-300"
            >
              Clear Unpinned
            </button>
          </div>
        </div>
        {!user && (
          <div className="text-[11px] text-amber-200 bg-amber-500/10 border border-amber-500/20 rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2">
            <span>Guest mode: history is stored in this browser only.</span>
            <button type="button" onClick={() => void signInWithGoogle()} className="underline font-semibold text-white">
              Sign in with Google to sync across devices
            </button>
          </div>
        )}
        {filteredHistory.length === 0 ? (
          <div className="text-xs text-slate-400">No comparisons recorded yet. Compare 2–4 stocks above to save automatically.</div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {filteredHistory.map((h) => (
              <div key={h.id} className="glass-sub rounded-xl p-3 space-y-2 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setSearchParams({ s: normalizeCompareKey(h.symbols).symbols.join(',') })}
                    className="text-left min-w-0 flex-1"
                  >
                    <div className="font-semibold text-white truncate">{h.title || h.symbols.join(' vs ')}</div>
                    <div className="text-[10px] font-mono text-sky-300 truncate">{h.symbols.join(', ')}</div>
                  </button>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => void updateCompareHistoryItem(user?.id || null, h.id, { pinned: !h.pinned }).then(refreshHistory)}
                      className={`p-1 rounded ${h.pinned ? 'text-amber-300' : 'text-slate-400 hover:text-white'}`}
                      title="Pin"
                    >
                      <Pin size={12} />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(h.id);
                        setEditTitle(h.title || '');
                      }}
                      className="p-1 rounded text-slate-400 hover:text-white"
                      title="Rename"
                    >
                      <Edit2 size={12} />
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteCompareHistoryItem(user?.id || null, h.id).then(refreshHistory)}
                      className="p-1 rounded text-slate-400 hover:text-rose-400"
                      title="Delete"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
                {editingId === h.id && (
                  <div className="flex gap-1">
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="glass-input px-2 py-1 text-[11px] flex-1"
                      placeholder="Custom name"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        void updateCompareHistoryItem(user?.id || null, h.id, { title: editTitle.trim() || null }).then(() => {
                          setEditingId(null);
                          refreshHistory();
                        });
                      }}
                      className="px-2 py-1 rounded bg-sky-500 text-slate-950 font-bold text-[10px]"
                    >
                      Save
                    </button>
                  </div>
                )}
                <div className="text-[10px] font-mono text-slate-400">
                  Views: {h.view_count} · {h.last_viewed_at.slice(0, 10)}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
