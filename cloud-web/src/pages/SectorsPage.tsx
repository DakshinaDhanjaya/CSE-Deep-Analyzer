import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Info } from 'lucide-react';
import { MacroReferenceModal, type MacroReferenceTarget } from '../components/MacroReferenceModal.tsx';
import { MetricLabel } from '../components/ui/MetricHelp.tsx';
import type { MacroEventOverlay, MacroOfficialIndicator, MacroRegimeSnapshot, ScreenerItem, SectorBenchmark } from '../types.ts';
import { fetchActiveMacroEvents, fetchLatestMacroRegime, fetchMacroOfficialIndicators, fetchScreenerData, fetchSectorBenchmarks } from '../lib/data.ts';
import { fmtNum, fmtSigned, isFinancialSector, ratingBadgeClass } from '../lib/format.ts';
import { buildMacroReferencePayload } from '../lib/macroReference.ts';

function getMacroStance(score: number): { label: 'Tailwind' | 'Neutral' | 'Headwind'; cls: string } {
  if (score >= 12) {
    return {
      label: 'Tailwind',
      cls: 'bg-emerald-500/15 border-emerald-500/35 text-emerald-700 dark:text-emerald-300',
    };
  }
  if (score <= -12) {
    return {
      label: 'Headwind',
      cls: 'bg-rose-500/15 border-rose-500/35 text-rose-700 dark:text-rose-300',
    };
  }
  return {
    label: 'Neutral',
    cls: 'bg-amber-500/15 border-amber-500/35 text-amber-800 dark:text-amber-300',
  };
}

export default function SectorsPage() {
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [benchmarks, setBenchmarks] = useState<SectorBenchmark[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [macroIndicators, setMacroIndicators] = useState<MacroOfficialIndicator[]>([]);
  const [macroEvents, setMacroEvents] = useState<MacroEventOverlay[]>([]);
  const [refTarget, setRefTarget] = useState<MacroReferenceTarget | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetchScreenerData(),
      fetchSectorBenchmarks(),
      fetchLatestMacroRegime(),
      fetchMacroOfficialIndicators(),
      fetchActiveMacroEvents(),
    ]).then(([sc, bm, m, ind, evs]) => {
      setItems(sc);
      setBenchmarks(bm);
      setMacro(m);
      setMacroIndicators(ind);
      setMacroEvents(evs);
      setLoading(false);
    });
  }, []);

  const macroRef = useMemo(
    () => (macroIndicators.length > 0 || macro ? buildMacroReferencePayload(macroIndicators, macro, macroEvents) : null),
    [macroIndicators, macro, macroEvents],
  );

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
        const macroList = list
          .map((x) => x.macro_impact_score)
          .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
        const liveMacro =
          macroList.length > 0
            ? macroList.reduce((a, b) => a + b, 0) / macroList.length
            : macro?.sector_tilts_json?.[sector] != null
              ? Number(macro.sector_tilts_json[sector]) * 100
              : null;
        const safeCount = list.filter((x) => x.safety_tier === 'Safe').length;
        const buyCount = list.filter((x) => x.rating === 'Strong Buy' || x.rating === 'Buy').length;
        const top = [...list]
          .filter((x) => x.composite !== null)
          .sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0))
          .slice(0, 3);
        return {
          sector,
          count: list.length,
          buyCount,
          bm,
          top,
          macroImpact: liveMacro,
          safeCount,
          avgScore: comps.length ? comps.reduce((a, b) => a + b, 0) / comps.length : null,
          avgRs: rsList.length ? rsList.reduce((a, b) => a + b, 0) / rsList.length : null,
          isFin: isFinancialSector(sector),
        };
      })
      .sort((a, b) => b.count - a.count);
  }, [items, benchmarks, macro]);

  if (loading) return <div className="glass-card p-8 text-center text-sm text-[var(--text-muted)]">Loading sectors...</div>;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-[var(--text-primary)]">Sector Overview</h1>
        <p className="text-xs text-[var(--text-muted)]">
          {rows.length} CSE sectors with median benchmarks, avg score/RS, Safe tier count, and live SL macro impact (≥ +12 Tailwind · ≤ −12 Headwind)
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
        {rows.map(({ sector, count, buyCount, bm, top, macroImpact, safeCount, avgScore, avgRs, isFin }) => {
          const st = macroImpact != null ? getMacroStance(macroImpact) : null;
          return (
            <div key={sector} className="glass-card cv-auto p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <Link to={`/recommendations?sector=${encodeURIComponent(sector)}`} className="text-sm font-bold text-[var(--text-primary)] hover:text-sky-500 dark:hover:text-sky-300">
                    {sector}
                  </Link>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-[var(--text-muted)] mt-0.5 tabular-nums">
                    <span>{count} stocks</span>
                    <span>· Buy/SB: {buyCount}</span>
                    <span>· Safe: {safeCount}</span>
                    <span>· Avg Score: {fmtNum(avgScore, 1)}</span>
                    <span>· Avg RS: {fmtNum(avgRs, 0)}</span>
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1 shrink-0">
                  {macroImpact != null && st && (
                    <div className="inline-flex items-center gap-1">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border inline-flex items-center gap-1 tabular-nums ${st.cls}`}>
                        <MetricLabel
                          label={`Macro: ${fmtSigned(macroImpact, 1)} · ${st.label}`}
                          term="1y macro range"
                        />
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setRefTarget({ kind: 'sector', sector });
                        }}
                        aria-label={`Inspect ${sector} macro formula and contributions`}
                        title="Why this macro score? Open formula & pillar audit"
                        className="p-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                      >
                        <Info size={11} />
                      </button>
                    </div>
                  )}
                  <Link to={`/recommendations?sector=${encodeURIComponent(sector)}`} className="text-[11px] text-sky-600 dark:text-sky-400 hover:underline">
                    Screen →
                  </Link>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-1.5 text-[11px] font-mono tabular-nums">
                <div className="glass-sub p-2"><div className="text-[9px] text-[var(--text-muted)]">Med P/E</div><div>{fmtNum(bm?.median_pe, 1)}</div></div>
                <div className="glass-sub p-2"><div className="text-[9px] text-[var(--text-muted)]">Med P/B</div><div>{fmtNum(bm?.median_pb, 2)}</div></div>
                <div className="glass-sub p-2"><div className="text-[9px] text-[var(--text-muted)]">Med ROE</div><div>{bm?.median_roe != null ? `${fmtNum(bm.median_roe * 100, 1)}%` : '—'}</div></div>
                <div className="glass-sub p-2"><div className="text-[9px] text-[var(--text-muted)]">Margin</div><div className="truncate">{isFin ? <span className="text-[var(--text-muted)]">—</span> : bm?.median_net_margin != null ? `${fmtNum(bm.median_net_margin * 100, 1)}%` : '—'}</div></div>
                <div className="glass-sub p-2"><div className="text-[9px] text-[var(--text-muted)]">D/E</div><div className="truncate">{isFin ? <span className="text-[var(--text-muted)]">—</span> : fmtNum(bm?.median_debt_equity, 2)}</div></div>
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
          );
        })}
      </div>

      <MacroReferenceModal target={refTarget} payload={macroRef} onClose={() => setRefTarget(null)} />
    </div>
  );
}
