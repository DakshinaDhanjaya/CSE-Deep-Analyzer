import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Bell, Flame, Layers, ShieldAlert, TrendingUp } from 'lucide-react';
import type { AnnouncementRow, MacroEventOverlay, MacroOfficialIndicator, MacroRegimeSnapshot, QualitativeScan, ScreenerItem, SyncMetadata } from '../types.ts';
import { MacroReferenceModal, type MacroReferenceTarget } from '../components/MacroReferenceModal.tsx';
import { Top10MacroPillars } from '../components/Top10MacroPillars.tsx';
import {
  fetchActiveMacroEvents,
  fetchLatestMacroRegime,
  fetchLatestQualitativeScans,
  fetchMacroOfficialIndicators,
  fetchRecentAnnouncements,
  fetchScreenerData,
  fetchSyncMetadata,
} from '../lib/data.ts';
import { buildMacroReferencePayload } from '../lib/macroReference.ts';
import { fmtColomboDate, fmtNum, fmtSigned, parseQualitativeItems, qualRiskBadgeClass, ratingBadgeClass } from '../lib/format.ts';

const RATING_ORDER = ['Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data'] as const;
const RATING_BAR_COLORS: Record<string, string> = {
  'Strong Buy': 'bg-emerald-500',
  Buy: 'bg-emerald-400/75',
  Hold: 'bg-amber-400',
  Sell: 'bg-rose-400',
  'Strong Sell': 'bg-rose-600',
  'Insufficient data': 'bg-slate-400 dark:bg-slate-600',
};
const RATING_DOT_COLORS: Record<string, string> = {
  'Strong Buy': 'bg-emerald-500',
  Buy: 'bg-emerald-400',
  Hold: 'bg-amber-400',
  Sell: 'bg-rose-400',
  'Strong Sell': 'bg-rose-500',
  'Insufficient data': 'bg-slate-400',
};

export default function HomePage() {
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [macroIndicators, setMacroIndicators] = useState<MacroOfficialIndicator[]>([]);
  const [macroEvents, setMacroEvents] = useState<MacroEventOverlay[]>([]);
  const [refTarget, setRefTarget] = useState<MacroReferenceTarget | null>(null);
  const [anns, setAnns] = useState<AnnouncementRow[]>([]);
  const [scans, setScans] = useState<QualitativeScan[]>([]);
  const [meta, setMeta] = useState<SyncMetadata | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetchScreenerData(),
      fetchLatestMacroRegime(),
      fetchMacroOfficialIndicators(),
      fetchActiveMacroEvents(),
      fetchRecentAnnouncements(8),
      fetchLatestQualitativeScans(6),
      fetchSyncMetadata(),
    ]).then(([sc, m, ind, evs, a, q, sm]) => {
      setItems(sc);
      setMacro(m);
      setMacroIndicators(ind);
      setMacroEvents(evs);
      setAnns(a);
      setScans(q);
      setMeta(sm);
      setLoading(false);
    });
  }, []);

  const macroRef = useMemo(
    () => (macroIndicators.length > 0 || macro ? buildMacroReferencePayload(macroIndicators, macro, macroEvents) : null),
    [macroIndicators, macro, macroEvents],
  );

  const stats = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const r of RATING_ORDER) counts[r] = 0;
    for (const it of items) counts[it.rating] = (counts[it.rating] || 0) + 1;
    const total = items.length || 1;
    const topPicks = [...items]
      .filter((x) => x.composite !== null)
      .sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0))
      .slice(0, 10);
    const rsLeaders = [...items]
      .filter((x) => x.rs_rating != null)
      .sort((a, b) => (b.rs_rating ?? 0) - (a.rs_rating ?? 0))
      .slice(0, 8);
    const gcCount = items.filter((x) => x.tech?.signal_golden_cross).length;
    const volCount = items.filter((x) => x.tech?.signal_volume_spike).length;
    const osCount = items.filter((x) => x.tech?.signal_rsi_oversold).length;
    const accumCount = items.filter((x) => x.smart_money_signal === 'Accumulation').length;
    const sectorMap = new Map<string, number>();
    let covSum = 0;
    let covCnt = 0;
    for (const it of items) {
      sectorMap.set(it.sector, (sectorMap.get(it.sector) || 0) + 1);
      if (it.macro_coverage != null && Number.isFinite(Number(it.macro_coverage))) {
        covSum += Number(it.macro_coverage);
        covCnt += 1;
      }
    }
    const macroCovPct = covCnt > 0 ? Math.round((covSum / covCnt) * 100) : null;
    const sectorCount = sectorMap.size;
    const topSectors = Array.from(sectorMap.entries()).sort((a, b) => b[1] - a[1]).slice(0, 8);
    return { counts, total, topPicks, rsLeaders, gcCount, volCount, osCount, accumCount, topSectors, sectorCount, macroCovPct };
  }, [items]);

  const syncedDate = meta?.synced_at ? fmtColomboDate(meta.synced_at) : '—';
  const buyTotal = (stats.counts['Strong Buy'] || 0) + (stats.counts['Buy'] || 0);

  if (loading) {
    return (
      <div className="terminal-panel p-6 text-center text-xs font-mono-num text-[var(--text-muted)]">
        Loading market snapshot...
      </div>
    );
  }

  return (
    <div className="space-y-3 min-w-0">
      {/* Compact Market Pulse Ribbon (40–48px desktop, 2x2 mobile) */}
      <section className="terminal-panel px-3 py-2 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
        <div className="grid grid-cols-2 sm:flex sm:flex-wrap sm:items-center gap-x-4 gap-y-1.5 min-w-0">
          <div className="flex items-center gap-2 min-w-0">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" title={`Synced ${syncedDate}`} />
            <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap">Equities</span>
            <span className="text-xs font-semibold num text-[var(--text-primary)]">{items.length}</span>
          </div>

          <span className="hidden sm:block h-3.5 w-px bg-[var(--border-subtle)]" />

          <div className="flex items-center gap-2 min-w-0">
            <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap">Buy / SB</span>
            <span className="text-xs font-semibold num text-emerald-700 dark:text-emerald-400">{buyTotal}</span>
          </div>

          <span className="hidden sm:block h-3.5 w-px bg-[var(--border-subtle)]" />

          <div className="flex items-center gap-2 min-w-0">
            <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap">Verified Reports</span>
            <span className="text-xs font-semibold num text-[var(--text-primary)]">{meta?.reports_count?.toLocaleString() ?? '—'}</span>
          </div>

          <span className="hidden sm:block h-3.5 w-px bg-[var(--border-subtle)]" />

          <div className="flex items-center gap-2 min-w-0">
            <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] whitespace-nowrap">Prices</span>
            <span className="text-xs font-semibold num text-[var(--text-secondary)]">{meta?.latest_price_date ?? '—'}</span>
          </div>

          <span className="hidden xl:block h-3.5 w-px bg-[var(--border-subtle)]" />

          <div className="hidden xl:flex items-center gap-1.5 text-[10px] font-mono-num text-[var(--text-muted)]">
            <span>Synced</span>
            <span className="text-[var(--text-secondary)]">{syncedDate}</span>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <Link
            to="/recommendations"
            className="px-2.5 py-1 accent-soft-btn text-[11px] font-medium inline-flex items-center gap-1 whitespace-nowrap"
          >
            Screener <ArrowRight size={12} />
          </Link>
          <Link
            to="/compare"
            className="px-2.5 py-1 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[11px] font-medium transition-colors whitespace-nowrap"
          >
            Compare
          </Link>
          <Link
            to="/optimizer"
            className="px-2.5 py-1 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[11px] font-medium transition-colors whitespace-nowrap"
          >
            Optimizer
          </Link>
        </div>
      </section>

      {/* Primary Above-the-Fold Asymmetric 12-Column Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 min-w-0">
        {/* Left (8 cols): Top Ranked Stocks immediately visible above fold */}
        <section className="lg:col-span-8 terminal-panel flex flex-col min-w-0 overflow-hidden">
          <div className="px-3.5 py-2.5 border-b border-[var(--border-subtle)] flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)] flex items-center gap-1.5">
              <TrendingUp size={13} className="text-emerald-600 dark:text-emerald-400" />
              Top Ranked Stocks
            </h2>
            <Link to="/recommendations" className="text-[11px] font-medium text-[var(--accent-text)] hover:underline whitespace-nowrap">
              Full Screener
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                  <th className="py-2 pl-3.5 pr-2 text-left font-medium sticky left-0 bg-[var(--bg-inset)] z-10">Ticker</th>
                  <th className="py-2 px-2 text-left font-medium hidden sm:table-cell">Sector</th>
                  <th className="py-2 px-2 text-right font-medium">Price</th>
                  <th className="py-2 px-2 text-right font-medium">Score</th>
                  <th className="py-2 px-2 text-right font-medium">RS</th>
                  <th className="py-2 pl-2 pr-3.5 text-right font-medium">Rating</th>
                </tr>
              </thead>
              <tbody>
                {stats.topPicks.map((s) => {
                  const pct = Math.max(0, Math.min(100, s.composite ?? 0));
                  const barColor =
                    pct >= 70
                      ? 'bg-emerald-500'
                      : pct >= 55
                        ? 'bg-sky-500'
                        : 'bg-amber-500';
                  return (
                    <tr
                      key={s.symbol}
                      className="h-9 border-b border-[var(--border-subtle)] last:border-b-0 hover:bg-[var(--bg-hover)] transition-colors"
                    >
                      <td className="pl-3.5 pr-2 whitespace-nowrap sticky left-0 bg-[var(--bg-surface)]">
                        <Link
                          to={`/company/${encodeURIComponent(s.symbol)}`}
                          className="font-mono-num font-semibold text-[var(--text-primary)] hover:text-[var(--accent-text)]"
                        >
                          {s.symbol}
                        </Link>
                        <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[140px] sm:max-w-[175px] leading-tight">
                          {s.name}
                        </div>
                      </td>
                      <td className="px-2 text-[11px] text-[var(--text-secondary)] truncate max-w-[140px] hidden sm:table-cell">
                        {s.sector}
                      </td>
                      <td className="px-2 text-right num text-[var(--text-primary)] whitespace-nowrap">
                        {fmtNum(s.price)}
                      </td>
                      <td className="px-2 text-right whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-1.5">
                          <span className="hidden sm:inline-block w-10 h-1 rounded-sm bg-[var(--border-subtle)] overflow-hidden">
                            <span className={`block h-full ${barColor}`} style={{ width: `${pct}%` }} />
                          </span>
                          <span className="num font-semibold text-[var(--text-primary)]">{fmtNum(s.composite, 1)}</span>
                        </div>
                      </td>
                      <td className="px-2 text-right num text-[var(--text-secondary)] whitespace-nowrap">
                        {s.rs_rating ?? <span className="text-[var(--text-muted)]">—</span>}
                      </td>
                      <td className="pl-2 pr-3.5 text-right whitespace-nowrap">
                        <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-medium ${ratingBadgeClass(s.rating)}`}>
                          <span className={`w-1.5 h-1.5 rounded-full ${RATING_DOT_COLORS[s.rating] || 'bg-slate-400'}`} />
                          {s.rating}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        {/* Right (4 cols): Macro Regime + Technical Radar Highlights */}
        <div className="lg:col-span-4 flex flex-col gap-3 min-w-0">
          {macro && (
            <section className="terminal-panel p-3.5 space-y-2.5 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)] truncate">
                  Macro: <span className="text-[var(--accent-text)]">{macro.regime_label}</span>
                </span>
                <span className="text-[11px] num text-[var(--text-secondary)] whitespace-nowrap shrink-0">
                  <strong className={macro.overall_macro_score != null && macro.overall_macro_score < 0 ? 'text-rose-700 dark:text-rose-400' : 'text-[var(--text-primary)]'}>
                    {fmtSigned(macro.overall_macro_score, 1)}
                  </strong>
                  <span className="text-[var(--text-muted)]"> · {fmtNum(macro.volatility_multiplier, 2)}x</span>
                  {stats.macroCovPct != null && (
                    <span
                      className={stats.macroCovPct < 80 ? 'text-amber-600 dark:text-amber-400' : 'text-[var(--text-muted)]'}
                      title="Freshness-weighted coverage across the Top-10 Sri Lanka macro pillars (partial when upstream series are missing or stale)"
                    >
                      {' '}· Cov {stats.macroCovPct}%
                    </span>
                  )}
                  {macro.as_of_date && (
                    <span className="hidden sm:inline text-[var(--text-muted)]"> · {macro.as_of_date}</span>
                  )}
                </span>
              </div>
              {macroRef ? (
                <Top10MacroPillars
                  payload={macroRef}
                  onInspect={setRefTarget}
                  compact={false}
                />
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-5 lg:grid-cols-2 xl:grid-cols-5 gap-1.5">
                  {(macro.factors_json || []).slice(0, 5).map((f) => (
                    <div key={f.key} className="rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-2 py-1.5 min-w-0">
                      <div className="text-[9px] uppercase tracking-wide text-[var(--text-muted)] truncate">
                        {f.short_label || f.label}
                      </div>
                      <div
                        className={`text-[11px] num font-semibold mt-0.5 truncate ${
                          f.score > 0
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : f.score < 0
                              ? 'text-rose-700 dark:text-rose-400'
                              : 'text-[var(--text-secondary)]'
                        }`}
                        title={f.trend ? `${fmtSigned(f.score, 2)} · ${f.trend}` : fmtSigned(f.score, 2)}
                      >
                        {fmtSigned(f.score, 2)}
                        {f.trend && <span className="text-[9px] font-normal text-[var(--text-muted)]"> · {f.trend}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[11px] text-[var(--text-secondary)] leading-snug line-clamp-2">
                {macro.summary}
              </p>
              {parseQualitativeItems(macro.catalysts_json).length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {parseQualitativeItems(macro.catalysts_json).slice(0, 4).map((c, i) => (
                    <span
                      key={i}
                      title={c.quote}
                      className="px-2 py-0.5 rounded-[var(--radius-chip)] border text-[10px] bg-emerald-50 border-emerald-200 text-emerald-900 dark:bg-emerald-500/10 dark:border-emerald-500/25 dark:text-emerald-300"
                    >
                      {c.summary}
                      {c.page != null ? ` (p. ${c.page})` : ''}
                    </span>
                  ))}
                </div>
              )}
              {macroEvents.length > 0 && (
                <div className="space-y-1.5 pt-1 border-t border-[var(--border-subtle)]">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Active SL Macro Catalysts
                  </div>
                  <div className="space-y-1">
                    {macroEvents.slice(0, 3).map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-2.5 py-1.5 text-[11px] flex items-start justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-[var(--text-primary)] truncate">{ev.title}</div>
                          <div className="text-[10px] text-[var(--text-muted)] truncate">
                            {ev.sectors.length > 0 ? ev.sectors.join(', ') : 'Market-wide'}
                            {ev.notes ? ` · ${ev.notes}` : ''}
                          </div>
                        </div>
                        <span
                          className={`shrink-0 px-1.5 py-0.5 rounded border text-[9px] font-semibold ${
                            ev.score_delta >= 0
                              ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-700 dark:text-emerald-300'
                              : 'bg-rose-500/15 border-rose-500/35 text-rose-700 dark:text-rose-300'
                          }`}
                        >
                          {ev.score_delta >= 0 ? 'Tailwind' : 'Headwind'}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}

          <section className="terminal-panel p-3.5 space-y-2.5 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)] flex items-center gap-1.5">
                <Flame size={13} className="text-amber-500" />
                Technical Radar
              </h2>
              <Link to="/recommendations?view=technical" className="text-[11px] font-medium text-[var(--accent-text)] hover:underline whitespace-nowrap">
                Tech View
              </Link>
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <Link to="/recommendations?view=technical&gc=1" className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2.5 py-2 transition-colors">
                <div className="text-[10px] uppercase tracking-wide text-amber-700 dark:text-amber-400">Golden Cross</div>
                <div className="text-base font-semibold num text-[var(--text-primary)] mt-0.5">{stats.gcCount}</div>
              </Link>
              <Link to="/recommendations?view=technical&volSpike=1" className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2.5 py-2 transition-colors">
                <div className="text-[10px] uppercase tracking-wide text-sky-700 dark:text-sky-400">Volume Spike</div>
                <div className="text-base font-semibold num text-[var(--text-primary)] mt-0.5">{stats.volCount}</div>
              </Link>
              <Link to="/recommendations?view=technical&rsiOs=1" className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2.5 py-2 transition-colors">
                <div className="text-[10px] uppercase tracking-wide text-emerald-700 dark:text-emerald-400">RSI Oversold</div>
                <div className="text-base font-semibold num text-[var(--text-primary)] mt-0.5">{stats.osCount}</div>
              </Link>
              <Link to="/recommendations?view=technical&smart=Accumulation" className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2.5 py-2 transition-colors">
                <div className="text-[10px] uppercase tracking-wide text-purple-700 dark:text-purple-400">Accumulation</div>
                <div className="text-base font-semibold num text-[var(--text-primary)] mt-0.5">{stats.accumCount}</div>
              </Link>
            </div>
            <div className="space-y-1.5 pt-0.5">
              <div className="text-[10px] font-medium uppercase tracking-wider text-[var(--text-muted)]">RS Leaders</div>
              <div className="flex flex-wrap gap-1.5">
                {stats.rsLeaders.map((r) => (
                  <Link
                    key={r.symbol}
                    to={`/company/${encodeURIComponent(r.symbol)}`}
                    className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] font-mono-num bg-emerald-50 border-emerald-200 text-emerald-900 hover:bg-emerald-100 dark:bg-emerald-500/10 dark:border-emerald-500/25 dark:text-emerald-300 dark:hover:bg-emerald-500/20 transition-colors"
                  >
                    <span className="font-medium">{r.symbol}</span>
                    <span className="font-semibold">{r.rs_rating}</span>
                  </Link>
                ))}
              </div>
            </div>
          </section>
        </div>
      </div>

      {/* Secondary Row: 7 cols / 5 cols */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 min-w-0 cv-auto">
        <div className="lg:col-span-7 flex flex-col gap-3 min-w-0">
          {/* Rating Distribution */}
          <section className="terminal-panel p-3.5 space-y-2.5 min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)]">
              Rating Distribution
            </div>
            <div className="h-2 w-full rounded-sm overflow-hidden flex bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              {RATING_ORDER.map((r) => {
                const pct = ((stats.counts[r] || 0) / stats.total) * 100;
                return pct > 0 ? (
                  <div
                    key={r}
                    className={RATING_BAR_COLORS[r]}
                    style={{ width: `${pct}%` }}
                    title={`${r}: ${stats.counts[r]}`}
                  />
                ) : null;
              })}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px]">
              {RATING_ORDER.map((r) => (
                <Link
                  key={r}
                  to={`/recommendations?rating=${encodeURIComponent(r)}`}
                  className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors"
                >
                  <span className={`w-2 h-2 rounded-sm shrink-0 ${RATING_BAR_COLORS[r]}`} />
                  <span>{r}</span>
                  <span className="num font-semibold text-[var(--text-primary)]">{stats.counts[r] || 0}</span>
                </Link>
              ))}
            </div>
          </section>

          {/* Explore by Sector */}
          <section className="terminal-panel p-3.5 space-y-2.5 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)] flex items-center gap-1.5">
                <Layers size={13} className="text-[var(--accent-text)]" />
                Explore by Sector
              </h2>
              <Link to="/sectors" className="text-[11px] font-medium text-[var(--accent-text)] hover:underline whitespace-nowrap">
                All {stats.sectorCount} sectors
              </Link>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
              {stats.topSectors.map(([sec, cnt]) => (
                <Link
                  key={sec}
                  to={`/recommendations?sector=${encodeURIComponent(sec)}`}
                  className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2.5 py-2 transition-colors min-w-0"
                >
                  <div className="text-[11px] font-medium text-[var(--text-primary)] truncate">{sec}</div>
                  <div className="text-[10px] num text-[var(--text-muted)] mt-0.5">{cnt} stocks</div>
                </Link>
              ))}
            </div>
          </section>
        </div>

        <div className="lg:col-span-5 flex flex-col gap-3 min-w-0">
          {/* Qualitative Scans */}
          <section className="terminal-panel overflow-hidden min-w-0">
            <div className="px-3.5 py-2.5 border-b border-[var(--border-subtle)] flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)] flex items-center gap-1.5">
                <ShieldAlert size={13} className="text-amber-500" />
                Qualitative Scans
              </h2>
            </div>
            {scans.length === 0 ? (
              <div className="px-3.5 py-4 text-xs text-[var(--text-muted)]">No qualitative scans synced yet.</div>
            ) : (
              <div className="inset-divider-list">
                {scans.slice(0, 4).map((sc) => (
                  <Link
                    key={sc.id}
                    to={`/company/${encodeURIComponent(sc.ticker)}`}
                    className="block px-3.5 py-2 hover:bg-[var(--bg-hover)] transition-colors"
                  >
                    <div className="flex justify-between items-center gap-2 text-[11px]">
                      <span className="font-mono-num font-semibold text-[var(--accent-text)]">{sc.ticker}</span>
                      <span className={`px-1.5 py-0.5 rounded border text-[9px] uppercase font-medium ${qualRiskBadgeClass(sc.overall_risk_level)}`}>
                        {sc.overall_risk_level}
                      </span>
                    </div>
                    <div className="text-[11px] text-[var(--text-secondary)] line-clamp-1 mt-0.5">{sc.summary_short}</div>
                  </Link>
                ))}
              </div>
            )}
          </section>

          {/* Recent Announcements */}
          <section className="terminal-panel overflow-hidden min-w-0">
            <div className="px-3.5 py-2.5 border-b border-[var(--border-subtle)] flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-primary)] flex items-center gap-1.5">
                <Bell size={13} className="text-[var(--accent-text)]" />
                Recent Announcements
              </h2>
            </div>
            <div className="inset-divider-list">
              {anns.slice(0, 5).map((a) => (
                <Link
                  key={a.id}
                  to={`/company/${encodeURIComponent(a.symbol)}`}
                  className="block px-3.5 py-2 hover:bg-[var(--bg-hover)] transition-colors"
                >
                  <div className="flex justify-between items-center gap-2 text-[10px] font-mono-num">
                    <span className="font-semibold text-[var(--accent-text)]">{a.symbol}</span>
                    <span className="text-[var(--text-muted)]">{a.published_at?.slice(0, 10)}</span>
                  </div>
                  <div className="text-[11px] text-[var(--text-primary)] line-clamp-1 mt-0.5">{a.title}</div>
                </Link>
              ))}
            </div>
          </section>
        </div>
      </div>

      <MacroReferenceModal target={refTarget} payload={macroRef} onClose={() => setRefTarget(null)} />
    </div>
  );
}
