import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Bell, Flame, Layers, ShieldAlert, TrendingUp } from 'lucide-react';
import type { AnnouncementRow, MacroRegimeSnapshot, QualitativeScan, ScreenerItem, SyncMetadata } from '../types.ts';
import {
  fetchLatestMacroRegime,
  fetchLatestQualitativeScans,
  fetchRecentAnnouncements,
  fetchScreenerData,
  fetchSyncMetadata,
} from '../lib/data.ts';
import { fmtNum, fmtSigned, qualRiskBadgeClass, ratingBadgeClass } from '../lib/format.ts';

const RATING_ORDER = ['Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data'] as const;
const RATING_BAR_COLORS: Record<string, string> = {
  'Strong Buy': 'bg-emerald-500',
  Buy: 'bg-emerald-400/80',
  Hold: 'bg-amber-400',
  Sell: 'bg-rose-400',
  'Strong Sell': 'bg-rose-600',
  'Insufficient data': 'bg-slate-600',
};

export default function HomePage() {
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [anns, setAnns] = useState<AnnouncementRow[]>([]);
  const [scans, setScans] = useState<QualitativeScan[]>([]);
  const [meta, setMeta] = useState<SyncMetadata | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetchScreenerData(),
      fetchLatestMacroRegime(),
      fetchRecentAnnouncements(8),
      fetchLatestQualitativeScans(6),
      fetchSyncMetadata(),
    ]).then(([sc, m, a, q, sm]) => {
      setItems(sc);
      setMacro(m);
      setAnns(a);
      setScans(q);
      setMeta(sm);
      setLoading(false);
    });
  }, []);

  const stats = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const r of RATING_ORDER) counts[r] = 0;
    for (const it of items) counts[it.rating] = (counts[it.rating] || 0) + 1;
    const total = items.length || 1;
    const topPicks = [...items].filter((x) => x.composite !== null).sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0)).slice(0, 8);
    const rsLeaders = [...items].filter((x) => x.rs_rating != null).sort((a, b) => (b.rs_rating ?? 0) - (a.rs_rating ?? 0)).slice(0, 5);
    const gcCount = items.filter((x) => x.tech?.signal_golden_cross).length;
    const volCount = items.filter((x) => x.tech?.signal_volume_spike).length;
    const osCount = items.filter((x) => x.tech?.signal_rsi_oversold).length;
    const accumCount = items.filter((x) => x.smart_money_signal === 'Accumulation').length;
    const sectorMap = new Map<string, number>();
    for (const it of items) sectorMap.set(it.sector, (sectorMap.get(it.sector) || 0) + 1);
    const topSectors = Array.from(sectorMap.entries()).sort((a, b) => b[1] - a[1]).slice(0, 8);
    return { counts, total, topPicks, rsLeaders, gcCount, volCount, osCount, accumCount, topSectors };
  }, [items]);

  if (loading) return <div className="glass-card rounded-2xl p-8 text-center text-sm text-slate-600 dark:text-slate-400">Loading market snapshot...</div>;

  return (
    <div className="space-y-5">
      <section className="glass-card rounded-2xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-sky-700 dark:text-sky-400">Colombo Stock Exchange</div>
          <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">Market Overview</h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 max-w-2xl">
            Verified quantitative scores, Trader Radar signals, trade setups, qualitative report scans, and macro-aware portfolio tools.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/recommendations" className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold flex items-center gap-1.5">
            Open Screener <ArrowRight size={14} />
          </Link>
          <Link to="/compare" className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-300 text-slate-800 dark:bg-white/10 dark:hover:bg-white/15 dark:border-white/15 dark:text-white text-xs font-semibold">Compare Stocks</Link>
          <Link to="/optimizer" className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-300 text-slate-800 dark:bg-white/10 dark:hover:bg-white/15 dark:border-white/15 dark:text-white text-xs font-semibold">Optimizer</Link>
        </div>
      </section>

      {macro && (
        <section className="glass-card rounded-2xl p-4 border-l-4 border-l-sky-500 dark:border-l-sky-400 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold uppercase tracking-wider text-sky-700 dark:text-sky-300">Macro Regime: {macro.regime_label}</span>
            <span className="text-xs font-mono text-slate-600 dark:text-slate-300">
              Score: <strong className={macro.overall_macro_score != null && macro.overall_macro_score < 0 ? 'text-rose-700 dark:text-rose-400' : 'text-slate-900 dark:text-white'}>{fmtSigned(macro.overall_macro_score, 1)}</strong> · Vol Mult: {fmtNum(macro.volatility_multiplier, 2)}x · {macro.as_of_date}
            </span>
          </div>
          <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">{macro.summary}</p>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 text-[11px]">
            {(macro.factors_json || []).slice(0, 5).map((f) => (
              <div key={f.key} className="glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-600 dark:text-slate-400 truncate">{f.short_label || f.label}</div>
                <div className={`font-mono font-bold ${f.score > 0 ? 'text-emerald-700 dark:text-emerald-400' : f.score < 0 ? 'text-rose-700 dark:text-rose-400' : 'text-slate-800 dark:text-slate-200'}`}>
                  {fmtSigned(f.score, 2)} {f.trend ? `· ${f.trend}` : ''}
                </div>
              </div>
            ))}
          </div>
          {(macro.catalysts_json || []).length > 0 && (
            <div className="flex flex-wrap gap-1.5 text-[10px]">
              {macro.catalysts_json.slice(0, 4).map((c, i) => (
                <span key={i} className="px-2 py-0.5 rounded-full bg-emerald-100/90 border border-emerald-300/80 text-emerald-900 dark:bg-emerald-500/10 dark:border-emerald-500/25 dark:text-emerald-200">{c}</span>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Technical Radar Highlights Strip */}
      <section className="glass-card rounded-2xl p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2"><Flame size={15} className="text-amber-500 dark:text-amber-400" /> Technical Radar Highlights</h2>
          <Link to="/recommendations?view=technical" className="text-xs font-medium text-sky-700 dark:text-sky-400 hover:underline">Open Tech View →</Link>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs font-mono">
          <Link to="/recommendations?view=technical&gc=1" className="glass-sub rounded-xl p-3 hover:bg-slate-100/80 dark:hover:bg-white/10">
            <div className="text-[10px] font-semibold text-amber-700 dark:text-amber-300 uppercase">Golden Cross</div>
            <div className="text-xl font-bold text-slate-900 dark:text-white mt-0.5">{stats.gcCount}</div>
          </Link>
          <Link to="/recommendations?view=technical&volSpike=1" className="glass-sub rounded-xl p-3 hover:bg-slate-100/80 dark:hover:bg-white/10">
            <div className="text-[10px] font-semibold text-sky-700 dark:text-sky-300 uppercase">Volume Spike</div>
            <div className="text-xl font-bold text-slate-900 dark:text-white mt-0.5">{stats.volCount}</div>
          </Link>
          <Link to="/recommendations?view=technical&rsiOs=1" className="glass-sub rounded-xl p-3 hover:bg-slate-100/80 dark:hover:bg-white/10">
            <div className="text-[10px] font-semibold text-emerald-700 dark:text-emerald-300 uppercase">RSI Oversold</div>
            <div className="text-xl font-bold text-slate-900 dark:text-white mt-0.5">{stats.osCount}</div>
          </Link>
          <Link to="/recommendations?view=technical&smart=Accumulation" className="glass-sub rounded-xl p-3 hover:bg-slate-100/80 dark:hover:bg-white/10">
            <div className="text-[10px] font-semibold text-purple-700 dark:text-purple-300 uppercase">Accumulation</div>
            <div className="text-xl font-bold text-slate-900 dark:text-white mt-0.5">{stats.accumCount}</div>
          </Link>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono">
          <span className="font-semibold text-slate-600 dark:text-slate-400">RS Leaders:</span>
          {stats.rsLeaders.map((r) => (
            <Link key={r.symbol} to={`/company/${encodeURIComponent(r.symbol)}`} className="px-2 py-0.5 rounded-full bg-emerald-100 border border-emerald-300 text-emerald-900 hover:bg-emerald-200/80 dark:bg-emerald-500/15 dark:border-emerald-500/30 dark:text-emerald-200 dark:hover:bg-emerald-500/25">
              {r.symbol} ({r.rs_rating})
            </Link>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="glass-card rounded-2xl p-4"><div className="text-[11px] text-slate-600 dark:text-slate-400 uppercase font-mono">Covered Stocks</div><div className="text-2xl font-bold font-mono text-slate-900 dark:text-white mt-1">{items.length}</div></div>
        <div className="glass-card rounded-2xl p-4"><div className="text-[11px] text-slate-600 dark:text-slate-400 uppercase font-mono">Buy / Strong Buy</div><div className="text-2xl font-bold font-mono text-emerald-700 dark:text-emerald-400 mt-1">{(stats.counts['Strong Buy'] || 0) + (stats.counts['Buy'] || 0)}</div></div>
        <div className="glass-card rounded-2xl p-4"><div className="text-[11px] text-slate-600 dark:text-slate-400 uppercase font-mono">Synced Reports</div><div className="text-2xl font-bold font-mono text-sky-700 dark:text-sky-300 mt-1">{meta?.reports_count?.toLocaleString() ?? '—'}</div></div>
        <div className="glass-card rounded-2xl p-4"><div className="text-[11px] text-slate-600 dark:text-slate-400 uppercase font-mono">Prices As Of</div><div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-1">{meta?.latest_price_date ?? '—'}</div></div>
      </section>

      <section className="glass-card rounded-2xl p-4 space-y-3">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">Rating Distribution</div>
        <div className="h-3 w-full rounded-full overflow-hidden flex bg-slate-200 dark:bg-slate-800">
          {RATING_ORDER.map((r) => {
            const pct = ((stats.counts[r] || 0) / stats.total) * 100;
            return pct > 0 ? <div key={r} className={RATING_BAR_COLORS[r]} style={{ width: `${pct}%` }} title={`${r}: ${stats.counts[r]}`} /> : null;
          })}
        </div>
        <div className="flex flex-wrap gap-2 text-[11px] font-mono">
          {RATING_ORDER.map((r) => (
            <Link key={r} to={`/recommendations?rating=${encodeURIComponent(r)}`} className={`px-2 py-0.5 rounded-full border ${ratingBadgeClass(r)} hover:opacity-90`}>
              {r}: {stats.counts[r] || 0}
            </Link>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <section className="lg:col-span-2 glass-card rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2"><TrendingUp size={15} className="text-emerald-600 dark:text-emerald-400" /> Top Ranked Stocks</h2>
            <Link to="/recommendations" className="text-xs font-medium text-sky-700 dark:text-sky-400 hover:underline">View all →</Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-slate-600 dark:text-slate-400 border-b border-slate-200 dark:border-white/10 text-left">
                  <th className="py-2 pr-2">Ticker</th>
                  <th className="py-2 pr-2">Sector</th>
                  <th className="py-2 pr-2 text-right">Price</th>
                  <th className="py-2 pr-2 text-right">Score</th>
                  <th className="py-2 pr-2 text-right">RS</th>
                  <th className="py-2 text-right">Rating</th>
                </tr>
              </thead>
              <tbody>
                {stats.topPicks.map((s) => (
                  <tr key={s.symbol} className="border-b border-slate-200/70 dark:border-white/5 hover:bg-slate-100/70 dark:hover:bg-white/5">
                    <td className="py-2 pr-2">
                      <Link to={`/company/${encodeURIComponent(s.symbol)}`} className="font-mono font-bold text-sky-700 dark:text-sky-300 hover:underline">{s.symbol}</Link>
                      <div className="text-[10px] text-slate-600 dark:text-slate-400 truncate max-w-[160px]">{s.name}</div>
                    </td>
                    <td className="py-2 pr-2 text-slate-700 dark:text-slate-300 truncate max-w-[130px]">{s.sector}</td>
                    <td className="py-2 pr-2 text-right font-mono text-slate-800 dark:text-slate-200">{fmtNum(s.price)}</td>
                    <td className="py-2 pr-2 text-right font-mono font-bold text-slate-900 dark:text-white">{fmtNum(s.composite, 1)}</td>
                    <td className="py-2 pr-2 text-right font-mono text-slate-700 dark:text-slate-300">{s.rs_rating ?? '—'}</td>
                    <td className="py-2 text-right whitespace-nowrap"><span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${ratingBadgeClass(s.rating)}`}>{s.rating}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="glass-card rounded-2xl p-4 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2"><ShieldAlert size={15} className="text-amber-500 dark:text-amber-400" /> Qualitative Scans</h2>
          {scans.length === 0 ? (
            <div className="text-xs text-slate-600 dark:text-slate-400">No qualitative scans synced yet.</div>
          ) : (
            <div className="space-y-2">
              {scans.slice(0, 4).map((sc) => (
                <Link key={sc.id} to={`/company/${encodeURIComponent(sc.ticker)}`} className="block glass-sub rounded-xl p-2.5 hover:bg-slate-100/80 dark:hover:bg-white/10">
                  <div className="flex justify-between items-center text-[10px] font-mono">
                    <span className="font-bold text-sky-700 dark:text-sky-300">{sc.ticker}</span>
                    <span className={`px-1.5 py-0.5 rounded-full border uppercase ${qualRiskBadgeClass(sc.overall_risk_level)}`}>{sc.overall_risk_level}</span>
                  </div>
                  <div className="text-[11px] text-slate-700 dark:text-slate-300 line-clamp-2 mt-1">{sc.summary_short}</div>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="glass-card rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2"><Layers size={15} className="text-sky-600 dark:text-sky-400" /> Explore by Sector</h2>
            <Link to="/sectors" className="text-xs font-medium text-sky-700 dark:text-sky-400 hover:underline">All 20 sectors →</Link>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {stats.topSectors.map(([sec, cnt]) => (
              <Link key={sec} to={`/recommendations?sector=${encodeURIComponent(sec)}`} className="glass-sub rounded-xl p-2.5 hover:bg-slate-100/80 dark:hover:bg-white/10">
                <div className="text-xs font-semibold text-slate-900 dark:text-white truncate">{sec}</div>
                <div className="text-[10px] font-mono text-slate-600 dark:text-slate-400">{cnt} stocks</div>
              </Link>
            ))}
          </div>
        </section>

        <section className="glass-card rounded-2xl p-4 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2"><Bell size={15} className="text-sky-600 dark:text-sky-400" /> Recent Announcements</h2>
          <div className="space-y-1.5">
            {anns.slice(0, 5).map((a) => (
              <Link key={a.id} to={`/company/${encodeURIComponent(a.symbol)}`} className="block glass-sub rounded-xl p-2 hover:bg-slate-100/80 dark:hover:bg-white/10">
                <div className="flex justify-between text-[10px] font-mono text-sky-700 dark:text-sky-300">
                  <span className="font-bold">{a.symbol}</span>
                  <span className="text-slate-600 dark:text-slate-400">{a.published_at?.slice(0, 10)}</span>
                </div>
                <div className="text-xs text-slate-800 dark:text-slate-200 line-clamp-1">{a.title}</div>
              </Link>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
