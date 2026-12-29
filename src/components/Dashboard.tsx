import { useEffect, useState } from 'react';
import { ArrowUpRight, ArrowDownRight, RefreshCw, AlertCircle, FileText, Globe, LayoutDashboard } from 'lucide-react';
import { PieChart as RechartsPie, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts';
import { getChartTheme, useTheme } from '../lib/theme.js';
import { getBadgeClass, getThemeTokens } from '../theme.js';
import type { ScreenerRow } from '../types.js';
import { KpiCard, PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';
import { MetricLabel } from './ui/MetricHelp.js';
import { MacroReferenceModal, type MacroReferenceTarget } from './MacroReferenceModal.js';

export default function Dashboard({
  onExplore,
  onOpenOptimizer,
}: {
  onExplore: (symbol?: string) => void;
  onOpenOptimizer?: () => void;
}) {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);
  const chart = getChartTheme(theme);
  const [summary, setSummary] = useState<any>(null);
  const [sectors, setSectors] = useState<any>(null);
  const [macroSnap, setMacroSnap] = useState<any>(null);
  const [screenerRows, setScreenerRows] = useState<ScreenerRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offlineBanner, setOfflineBanner] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const [showApiPreview, setShowApiPreview] = useState(false);
  const [macroRefTarget, setMacroRefTarget] = useState<MacroReferenceTarget | null>(null);
  const [showSectorMacroGrid, setShowSectorMacroGrid] = useState(false);

  const syncCompanies = async (sectorsData: any[]): Promise<boolean> => {
    try {
      setSyncing(true);
      const companiesList: any[] = [];
      sectorsData.forEach((sector) => {
        if (sector.companies) {
          sector.companies.forEach((comp: any) => {
            companiesList.push({
              symbol: comp.symbol,
              name: comp.name,
              sector: sector.name || 'Unknown',
            });
          });
        }
      });
      if (companiesList.length > 0) {
        await fetch('/api/companies/sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ companies: companiesList }),
        });
        return true;
      }
      return false;
    } catch (err) {
      console.error('Failed to sync companies', err);
      return false;
    } finally {
      setSyncing(false);
    }
  };

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    setOfflineBanner(false);
    try {
      const [sumRes, secRes, macroRes, scrRes] = await Promise.all([
        fetch('/api/proxy/dailyMarketSummery').then(async (r) => {
          const text = await r.text();
          try {
            const data = JSON.parse(text);
            if (r.status === 409 || String(data.error || '').includes('Offline mode is on')) {
              setOfflineBanner(true);
              return null;
            }
            if (data.error) throw new Error(data.error + ' - ' + (data.details || ''));
            return data;
          } catch (e: any) {
            throw new Error(
              !text.startsWith('<')
                ? e.message
                : 'Service Unavailable (502). The server is restarting, please try again.'
            );
          }
        }),
        fetch('/api/proxy/allSectors').then(async (r) => {
          const text = await r.text();
          try {
            const data = JSON.parse(text);
            if (r.status === 409 || String(data.error || '').includes('Offline mode is on')) {
              setOfflineBanner(true);
              return null;
            }
            if (data.error) throw new Error(data.error + ' - ' + (data.details || ''));
            return data;
          } catch (e: any) {
            throw new Error(
              !text.startsWith('<')
                ? e.message
                : 'Service Unavailable (502). The server is restarting, please try again.'
            );
          }
        }),
        fetch('/api/macro-regime/current')
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null),
        fetch('/api/screener?sortBy=actionable&sortDir=desc')
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null),
      ]);
      setSummary(sumRes);
      setSectors(secRes);
      if (macroRes && macroRes.regime_label) setMacroSnap(macroRes);
      if (scrRes && Array.isArray(scrRes.items)) setScreenerRows(scrRes.items);

      let syncedAny = false;
      if (secRes?.reqSectors) {
        syncedAny = await syncCompanies(secRes.reqSectors);
      }
      if (!syncedAny) {
        fetch('/api/proxy/tradeSummary')
          .then((r) => r.json())
          .then((tradeData) => {
            const list = tradeData?.reqTradeSummery;
            if (Array.isArray(list) && list.length > 0) {
              const mapped = list
                .filter((c: any) => c.symbol)
                .map((c: any) => ({
                  symbol: c.symbol,
                  name: c.name || c.symbol,
                  sector: 'Listed Equity',
                }));
              if (mapped.length > 0) {
                return fetch('/api/companies/sync', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ companies: mapped }),
                });
              }
            }
          })
          .catch((e) => console.warn('tradeSummary sync skipped:', e));
      }
    } catch (err: any) {
      setError(err.message || 'Failed to fetch dashboard data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  if (loading) {
    return (
      <PageShell>
        <div className={`flex flex-col items-center justify-center py-20 font-mono text-sm ${t.muted}`}>
          <RefreshCw className="animate-spin mb-4 text-blue-500" size={24} />
          <p>INITIALIZING MARKET DATA...</p>
        </div>
      </PageShell>
    );
  }

  if (error || !summary) {
    return (
      <PageShell>
        <div className={`p-4 border rounded-xl flex items-center gap-4 font-mono text-sm ${getBadgeClass('rose', isDark)}`}>
          <AlertCircle size={20} className="shrink-0" />
          <div>
            <h3 className="font-bold uppercase tracking-wider">Exception: Fetch Failed</h3>
            <p className="text-[11px] opacity-80">{error || 'Unknown error'}</p>
          </div>
          <button
            type="button"
            onClick={fetchData}
            className={`ml-auto px-3 py-1.5 text-[11px] uppercase tracking-widest ${t.secondaryBtn}`}
          >
            Retry
          </button>
        </div>
      </PageShell>
    );
  }

  const aspi = summary.reqMarketSummery?.find((s: any) => s.id === 1);
  const snp = summary.reqMarketSummery?.find((s: any) => s.id === 2);

  const topGainers = summary.reqTopGainerAndLoser?.topGainers || [];
  const topLosers = summary.reqTopGainerAndLoser?.topLosers || [];

  const COLORS = ['#1A73E8', '#4285F4', '#8AB4F8', '#1E8E3E', '#34A853', '#F9AB00', '#FBBC04', '#D93025', '#EA4335'];

  let sectorChartData = [];
  if (sectors?.reqSectors) {
    sectorChartData = sectors.reqSectors
      .map((s: any) => ({
        name: s.name,
        value: s.sectorTurnoverToday || 0,
      }))
      .filter((s: any) => s.value > 0)
      .sort((a: any, b: any) => b.value - a.value)
      .slice(0, 10);
  }

  const isStale = Boolean(summary?.stale || sectors?.stale);

  return (
    <PageShell>
      <PageHeader
        icon={<LayoutDashboard size={18} className="text-blue-500" />}
        title="Main Dashboard"
        subtitle={`Live summary from Colombo Stock Exchange${syncing ? ' • Syncing...' : ''}`}
        actions={
          <>
            <button
              type="button"
              onClick={() => setShowApiPreview(!showApiPreview)}
              className={`flex items-center gap-2 px-3 py-1.5 text-[11px] uppercase tracking-wider ${t.secondaryBtn}`}
            >
              <FileText size={13} />
              {showApiPreview ? 'Hide API Data' : 'View API Data'}
            </button>
            <button
              type="button"
              onClick={fetchData}
              className={`flex items-center gap-2 px-3 py-1.5 text-[11px] uppercase tracking-wider ${t.primaryBtn}`}
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
              Sync Data
            </button>
          </>
        }
      />

      {offlineBanner && (
        <div className={`border rounded-xl px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('amber', isDark)}`}>
          <AlertCircle size={14} />
          <span>Offline mode is on. Turn it off in System to fetch live CSE market data.</span>
        </div>
      )}

      {isStale && (
        <div className={`border rounded-xl px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('amber', isDark)}`}>
          <AlertCircle size={14} />
          <span>Data may be stale — CSE live feed temporarily unreachable, showing cached market data.</span>
        </div>
      )}

      {showApiPreview && (
        <div className={`${t.card} overflow-hidden`}>
          <div className={`${t.cardHeader} px-4 py-2.5 flex justify-between items-center`}>
            <h2 className={`text-xs font-bold uppercase flex items-center gap-2 ${t.heading}`}>
              <FileText size={14} /> Raw Output (CSE.LK)
            </h2>
            <button
              type="button"
              onClick={() => setShowApiPreview(false)}
              className={`px-2.5 py-1 text-xs ${t.secondaryBtn}`}
            >
              Close
            </button>
          </div>
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4 max-h-[400px] overflow-auto">
            <div>
              <h3 className="text-[10px] text-blue-400 font-bold uppercase mb-2">
                /api/proxy/dailyMarketSummery
              </h3>
              <pre className={`text-[10px] font-mono whitespace-pre-wrap p-3 ${t.subCard}`}>
                {JSON.stringify(summary, null, 2)}
              </pre>
            </div>
            <div>
              <h3 className="text-[10px] text-emerald-400 font-bold uppercase mb-2">/api/proxy/allSectors</h3>
              <pre className={`text-[10px] font-mono whitespace-pre-wrap p-3 ${t.subCard}`}>
                {JSON.stringify(sectors, null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}

      {macroSnap && (
        <div className={`${t.card} px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs font-mono`}>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className={`inline-flex items-center gap-1.5 ${t.microLabel}`}>
              <Globe size={13} className="text-blue-500" />
              SL Macro Regime
            </span>
            <StatusBadge
              variant={
                Number(macroSnap.overall_macro_score || 0) >= 15
                  ? 'emerald'
                  : Number(macroSnap.overall_macro_score || 0) <= -15
                    ? 'rose'
                    : 'amber'
              }
            >
              {macroSnap.regime_label} ({Number(macroSnap.overall_macro_score || 0) >= 0 ? '+' : ''}
              {Number(macroSnap.overall_macro_score || 0).toFixed(1)}/100)
            </StatusBadge>
            {macroSnap.official_indicators?.usd_lkr_spot?.value != null && (
              <span className={`text-[11px] ${t.muted}`}>
                USD/LKR <strong className={t.heading}>{Number(macroSnap.official_indicators.usd_lkr_spot.value).toFixed(2)}</strong>
              </span>
            )}
            {macroSnap.official_indicators?.cbsl_opr_pct?.value != null && (
              <span className={`text-[11px] ${t.muted}`}>
                OPR <strong className={t.heading}>{Number(macroSnap.official_indicators.cbsl_opr_pct.value).toFixed(2)}%</strong>
              </span>
            )}
            {macroSnap.official_indicators?.ccpi_yoy_pct?.value != null && (
              <span className={`text-[11px] ${t.muted}`}>
                CCPI <strong className={t.heading}>{Number(macroSnap.official_indicators.ccpi_yoy_pct.value).toFixed(1)}%</strong>
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {(() => {
              const populatedCount = new Set(
                screenerRows
                  .filter((r) => r.sector && typeof r.macro_impact_score === 'number' && Number.isFinite(r.macro_impact_score))
                  .map((r) => r.sector)
              ).size;
              return (
                <button
                  type="button"
                  onClick={() => setShowSectorMacroGrid((v) => !v)}
                  className={`px-3 py-1 text-[11px] uppercase ${t.secondaryBtn}`}
                >
                  {showSectorMacroGrid ? `Hide ${populatedCount} Sectors ▴` : `All ${populatedCount} Sectors ▾`}
                </button>
              );
            })()}
            {onOpenOptimizer && (
              <button
                type="button"
                onClick={onOpenOptimizer}
                className={`px-3 py-1 text-[11px] uppercase ${t.secondaryBtn}`}
              >
                Open Macro &amp; Optimizer →
              </button>
            )}
          </div>
        </div>
      )}

      {macroSnap && showSectorMacroGrid && (() => {
        const bySec = new Map<string, number[]>();
        for (const row of screenerRows) {
          if (row.sector && typeof row.macro_impact_score === 'number' && Number.isFinite(row.macro_impact_score)) {
            const arr = bySec.get(row.sector) || [];
            arr.push(row.macro_impact_score);
            bySec.set(row.sector, arr);
          }
        }
        const fallbackMap = new Map<string, number>();
        for (const sm of macroSnap.sector_macro_impacts || []) {
          if (sm?.sector && sm.sector !== 'Plantations' && typeof sm.macro_impact_score === 'number') {
            fallbackMap.set(sm.sector, sm.macro_impact_score);
          }
        }
        const secSet = new Set<string>(Array.from(bySec.keys()));
        const list = Array.from(secSet)
          .map((sec) => {
            const vals = bySec.get(sec) || [];
            const avg = vals.length > 0 ? vals.reduce((a, b) => a + b, 0) / vals.length : fallbackMap.get(sec) ?? 0;
            const stance = avg >= 12 ? 'Tailwind' : avg <= -12 ? 'Headwind' : 'Neutral';
            return { sector: sec, score: avg, stance, count: vals.length };
          })
          .filter((s) => s.count > 0)
          .sort((a, b) => b.score - a.score);
        return (
          <div className={`${t.card} p-3.5 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
              <span className={`font-bold uppercase tracking-wider ${t.heading}`}>
                <MetricLabel label={`All ${list.length} CSE Sectors — Live SL Macro Impact`} term="1y macro range" />
              </span>
              <span className={`font-mono ${t.muted}`}>
                ≥ +12 Tailwind · −12 to +12 Neutral · ≤ −12 Headwind
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5 gap-2 text-[11px]">
              {list.map((s) => (
                <button
                  key={s.sector}
                  type="button"
                  onClick={() => setMacroRefTarget({ kind: 'sector', sector: s.sector })}
                  title={`Click to inspect why ${s.sector} is ${s.score >= 0 ? '+' : ''}${s.score.toFixed(1)} (${s.stance})`}
                  className={`${t.subCard} px-2.5 py-2 flex items-center justify-between gap-2 text-left cursor-pointer hover:opacity-90`}
                >
                  <div className="min-w-0">
                    <div className={`font-semibold truncate ${t.heading}`} title={s.sector}>{s.sector}</div>
                    <div className={`text-[10px] font-mono ${t.muted}`}>{s.count} stocks · Why?</div>
                  </div>
                  <StatusBadge
                    variant={s.stance === 'Tailwind' ? 'emerald' : s.stance === 'Headwind' ? 'rose' : 'amber'}
                    className="shrink-0 font-mono tabular-nums"
                  >
                    {s.score >= 0 ? '+' : ''}{s.score.toFixed(1)} · {s.stance}
                  </StatusBadge>
                </button>
              ))}
            </div>
          </div>
        );
      })()}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 shrink-0">
        {aspi && (
          <KpiCard
            label="ASPI Index"
            value={Number(aspi.value ?? 0).toLocaleString()}
            tone={Number(aspi.change ?? 0) > 0 ? 'emerald' : Number(aspi.change ?? 0) < 0 ? 'rose' : 'default'}
            subtext={`${Number(aspi.change ?? 0) > 0 ? '+' : ''}${Number(aspi.percentageChange ?? 0).toFixed(2)}% (${Number(aspi.change ?? 0) > 0 ? '+' : ''}${Number(aspi.change ?? 0).toFixed(2)})`}
          />
        )}
        {snp && (
          <KpiCard
            label="S&P SL20"
            value={Number(snp.value ?? 0).toLocaleString()}
            tone={Number(snp.change ?? 0) > 0 ? 'emerald' : Number(snp.change ?? 0) < 0 ? 'rose' : 'default'}
            subtext={`${Number(snp.change ?? 0) > 0 ? '+' : ''}${Number(snp.percentageChange ?? 0).toFixed(2)}% (${Number(snp.change ?? 0) > 0 ? '+' : ''}${Number(snp.change ?? 0).toFixed(2)})`}
          />
        )}
        <KpiCard
          label="Market Turnover"
          value={`Rs. ${((summary.reqTurnOver?.find((tr: any) => tr.id === 1)?.value || 0) / 1000000000).toFixed(2)}B`}
          tone="blue"
          subtext="Daily CSE equity turnover"
        />
        <KpiCard
          label="Market Breadth"
          value={
            <span className="inline-flex items-center gap-3">
              <span className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>{summary.gainersCount || 0}</span>
              <span className={`text-sm ${t.muted}`}>/</span>
              <span className={isDark ? 'text-rose-400' : 'text-rose-700'}>{summary.losersCount || 0}</span>
            </span>
          }
          subtext="Gainers vs. Losers today"
        />
      </div>

      <div className="flex-1 grid grid-cols-1 lg:grid-cols-3 gap-4 min-h-0">
        <div className={`${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
            <h2 className={`text-xs font-bold uppercase ${t.heading}`}>Top Gainers</h2>
            <ArrowUpRight size={15} className="text-emerald-500" />
          </div>
          <div className="flex-1 overflow-auto">
            <table className="w-full text-left">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold sticky top-0`}>
                <tr>
                  <th className="px-4 py-2">Symbol</th>
                  <th className="px-4 py-2 text-right">Price</th>
                  <th className="px-4 py-2 text-right">Change</th>
                </tr>
              </thead>
              <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
                {topGainers.map((g: any, i: number) => (
                  <tr
                    key={i}
                    className={`${t.tableRowHover} cursor-pointer`}
                    onClick={() => onExplore(g.symbol)}
                  >
                    <td className="px-4 py-2 font-bold text-blue-500">{g.symbol}</td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {typeof g.tradePrice === 'number' ? g.tradePrice.toFixed(2) : g.tradePrice ?? '-'}
                    </td>
                    <td className={`px-4 py-2 text-right font-bold tabular-nums ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                      +{g.percentageChange}%
                    </td>
                  </tr>
                ))}
                {topGainers.length === 0 && (
                  <tr>
                    <td colSpan={3} className={`px-4 py-6 text-center italic ${t.muted}`}>
                      No data
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className={`${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
            <h2 className={`text-xs font-bold uppercase ${t.heading}`}>Top Losers</h2>
            <ArrowDownRight size={15} className="text-rose-500" />
          </div>
          <div className="flex-1 overflow-auto">
            <table className="w-full text-left">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold sticky top-0`}>
                <tr>
                  <th className="px-4 py-2">Symbol</th>
                  <th className="px-4 py-2 text-right">Price</th>
                  <th className="px-4 py-2 text-right">Change</th>
                </tr>
              </thead>
              <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
                {topLosers.map((g: any, i: number) => (
                  <tr
                    key={i}
                    className={`${t.tableRowHover} cursor-pointer`}
                    onClick={() => onExplore(g.symbol)}
                  >
                    <td className="px-4 py-2 font-bold text-blue-500">{g.symbol}</td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {typeof g.tradePrice === 'number' ? g.tradePrice.toFixed(2) : g.tradePrice ?? '-'}
                    </td>
                    <td className={`px-4 py-2 text-right font-bold tabular-nums ${isDark ? 'text-rose-400' : 'text-rose-700'}`}>
                      {g.percentageChange}%
                    </td>
                  </tr>
                ))}
                {topLosers.length === 0 && (
                  <tr>
                    <td colSpan={3} className={`px-4 py-6 text-center italic ${t.muted}`}>
                      No data
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className={`${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3`}>
            <h2 className={`text-xs font-bold uppercase ${t.heading}`}>Sectors by Turnover</h2>
          </div>
          <div className="flex-1 min-h-[220px] p-3">
            {sectorChartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <RechartsPie>
                  <Pie
                    data={sectorChartData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={75}
                    paddingAngle={2}
                    dataKey="value"
                  >
                    {sectorChartData.map((_entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: chart.tooltipBg,
                      color: chart.tooltipText,
                      borderRadius: '8px',
                      border: `1px solid ${chart.tooltipBorder}`,
                      fontSize: '11px',
                      fontFamily: 'monospace',
                    }}
                  />
                </RechartsPie>
              </ResponsiveContainer>
            ) : (
              <div className={`h-full flex items-center justify-center text-xs font-mono italic ${t.muted}`}>
                Chart unavailable
              </div>
            )}
          </div>
        </div>
      </div>

      {screenerRows.length > 0 && (() => {
        const buckets = [
          {
            title: 'BUY NOW (Aligned)',
            variant: 'emerald' as const,
            items: screenerRows.filter((r) => r.action_status === 'BUY NOW (Aligned)'),
          },
          {
            title: 'Buffett Moat',
            variant: 'blue' as const,
            items: screenerRows.filter((r) => (r.playbooks ?? []).includes('Buffett Moat')),
          },
          {
            title: 'Minervini Leaders',
            variant: 'purple' as const,
            items: screenerRows.filter((r) => (r.playbooks ?? []).includes('Minervini Leader')),
          },
          {
            title: 'Smart Money Accum',
            variant: 'emerald' as const,
            items: screenerRows.filter((r) => r.smart_money_signal === 'Accumulation'),
          },
        ];
        return (
          <div className={`${t.card} p-4 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className={`text-xs font-bold uppercase tracking-wider ${t.heading}`}>
                Today&apos;s Smart Money &amp; Playbook Radar
              </h2>
              <span className={`text-[11px] font-mono ${t.muted}`}>
                Click any ticker to inspect Trade Plan &amp; Charts
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
              {buckets.map((b) => (
                <div key={b.title} className={`${t.subCard} p-3 space-y-2`}>
                  <div className="flex items-center justify-between">
                    <span className={`text-[11px] font-bold ${t.heading}`}>{b.title}</span>
                    <StatusBadge variant={b.variant}>{b.items.length}</StatusBadge>
                  </div>
                  {b.items.length === 0 ? (
                    <div className={`text-[11px] font-mono italic ${t.muted}`}>No matches today</div>
                  ) : (
                    <div className="space-y-1.5">
                      {b.items.slice(0, 3).map((r) => (
                        <button
                          key={r.symbol}
                          type="button"
                          onClick={() => onExplore(r.symbol)}
                          className={`w-full flex items-center justify-between px-2 py-1.5 rounded-lg text-left text-[11px] font-mono transition-colors ${t.tableRowHover} border ${isDark ? 'border-slate-800/80' : 'border-slate-200'}`}
                        >
                          <div>
                            <div className="font-bold text-blue-500">{r.symbol}</div>
                            <div className={`text-[10px] ${t.muted}`}>
                              {r.price != null ? `Rs. ${r.price.toFixed(2)}` : '-'}
                              {r.rs_rating != null ? ` · RS ${r.rs_rating}` : ''}
                            </div>
                          </div>
                          <div className="text-right">
                            <div className={`font-bold ${t.heading}`}>
                              {r.net_rr_ratio != null && r.net_rr_ratio > 0 ? `1:${r.net_rr_ratio.toFixed(1)}` : '-'}
                            </div>
                            <div className={`text-[10px] ${t.muted}`}>{r.rating}</div>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        );
      })()}
      <MacroReferenceModal target={macroRefTarget} onClose={() => setMacroRefTarget(null)} isDark={isDark} />
    </PageShell>
  );
}
