import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { MacroRegimeSnapshot, ScreenerItem, SectorBenchmark } from '../types.ts';
import { fetchLatestMacroRegime, fetchScreenerData, fetchSectorBenchmarks } from '../lib/data.ts';
import { fmtNum, fmtSigned, isFinancialSector, ratingBadgeClass } from '../lib/format.ts';

export default function SectorsPage() {
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [benchmarks, setBenchmarks] = useState<SectorBenchmark[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([fetchScreenerData(), fetchSectorBenchmarks(), fetchLatestMacroRegime()]).then(([sc, bm, m]) => {
      setItems(sc);
      setBenchmarks(bm);
      setMacro(m);
      setLoading(false);
    });
  }, []);

  const rows = useMemo(() => {
    const bmMap = new Map(benchmarks.map((b) => [b.sector, b]));
    const bySec = new Map<string, ScreenerItem[]>();
    for (const it of items) {
      const list = bySec.get(it.sector) || [];
      list.push(it);
      bySec.set(it.sector, list);
    }
    return Array.from(bySec.entries())
      .map(([sector, list]) => {
        const bm = bmMap.get(sector);
        const comps = list.map((x) => x.composite).filter((v): v is number => v !== null);
        const rsList = list.map((x) => x.rs_rating).filter((v): v is number => v !== null);
        const safeCount = list.filter((x) => x.safety_tier === 'Safe').length;
        const tilt = macro?.sector_tilts_json?.[sector] ?? null;
        const top = [...list].filter((x) => x.composite !== null).sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0)).slice(0, 3);
        return {
          sector,
          count: list.length,
          bm,
          top,
          tilt,
          safeCount,
          avgScore: comps.length ? comps.reduce((a, b) => a + b, 0) / comps.length : null,
          avgRs: rsList.length ? rsList.reduce((a, b) => a + b, 0) / rsList.length : null,
          isFin: isFinancialSector(sector),
        };
      })
      .sort((a, b) => b.count - a.count);
  }, [items, benchmarks, macro]);

  if (loading) return <div className="glass-card rounded-lg p-8 text-center text-sm text-slate-400">Loading sectors...</div>;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-white">Sector Overview</h1>
        <p className="text-xs text-slate-400">
          {rows.length} CSE sectors with median benchmarks, avg score/RS, Safe tier count, and macro tilts
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
        {rows.map(({ sector, count, bm, top, tilt, safeCount, avgScore, avgRs, isFin }) => (
          <div key={sector} className="glass-card rounded-lg p-4 space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <Link to={`/recommendations?sector=${encodeURIComponent(sector)}`} className="text-sm font-bold text-white hover:text-sky-300">
                  {sector}
                </Link>
                <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-slate-400 mt-0.5">
                  <span>{count} stocks</span>
                  <span>· Safe: {safeCount}</span>
                  <span>· Avg Score: {fmtNum(avgScore, 1)}</span>
                  <span>· Avg RS: {fmtNum(avgRs, 0)}</span>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1 shrink-0">
                {tilt != null && (
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${tilt > 0 ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300' : 'bg-rose-500/15 border-rose-500/30 text-rose-300'}`}>
                    Macro Tilt: {fmtSigned(tilt, 2)}
                  </span>
                )}
                <Link to={`/recommendations?sector=${encodeURIComponent(sector)}`} className="text-[11px] text-sky-400 hover:underline">Screen →</Link>
              </div>
            </div>

            <div className="grid grid-cols-5 gap-1.5 text-[11px] font-mono">
              <div className="glass-sub rounded-lg p-2"><div className="text-[9px] text-slate-400">Med P/E</div><div>{fmtNum(bm?.median_pe, 1)}</div></div>
              <div className="glass-sub rounded-lg p-2"><div className="text-[9px] text-slate-400">Med P/B</div><div>{fmtNum(bm?.median_pb, 2)}</div></div>
              <div className="glass-sub rounded-lg p-2"><div className="text-[9px] text-slate-400">Med ROE</div><div>{bm?.median_roe != null ? `${fmtNum(bm.median_roe * 100, 1)}%` : '—'}</div></div>
              <div className="glass-sub rounded-lg p-2"><div className="text-[9px] text-slate-400">Margin</div><div className="truncate">{isFin ? <span className="text-[var(--text-muted)]">—</span> : bm?.median_net_margin != null ? `${fmtNum(bm.median_net_margin * 100, 1)}%` : '—'}</div></div>
              <div className="glass-sub rounded-lg p-2"><div className="text-[9px] text-slate-400">D/E</div><div className="truncate">{isFin ? <span className="text-[var(--text-muted)]">—</span> : fmtNum(bm?.median_debt_equity, 2)}</div></div>
            </div>

            {top.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {top.map((t) => (
                  <Link key={t.symbol} to={`/company/${encodeURIComponent(t.symbol)}`} className={`px-2 py-0.5 rounded-full border text-[10px] font-mono ${ratingBadgeClass(t.rating)} hover:opacity-90`}>
                    {t.symbol} ({fmtNum(t.composite, 0)})
                  </Link>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
