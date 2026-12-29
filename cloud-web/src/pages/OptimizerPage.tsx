import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Check, Copy, Download, Save, ShieldCheck, Trash2 } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { MacroEventOverlay, MacroOfficialIndicator, MacroRegimeSnapshot, OptimizerScenarioRow, ScreenerItem } from '../types.ts';
import { MacroReferenceModal, type MacroReferenceTarget } from '../components/MacroReferenceModal.tsx';
import { Top10MacroPillars } from '../components/Top10MacroPillars.tsx';
import { useAuth } from '../lib/auth.tsx';
import { fetchActiveMacroEvents, fetchLatestMacroRegime, fetchMacroOfficialIndicators, fetchScreenerData } from '../lib/data.ts';
import { buildMacroReferencePayload } from '../lib/macroReference.ts';
import { actionBadgeClass, downloadCsv, fmtCompactLkr, fmtNum, ratingBadgeClass, safetyBadgeClass } from '../lib/format.ts';
import {
  RISK_PROFILE_PRESETS,
  runInstitutionalOptimizer,
  type InstitutionalOptimizerConfig,
  type OptMacroPreset,
  type OptRebalanceMode,
  type OptRiskProfile,
} from '../lib/portfolioOptimizer.ts';
import { MetricLabel } from '../components/ui/MetricHelp.tsx';
import { supabase } from '../lib/supabase.ts';

const GUEST_SCENARIOS_KEY = 'cse_cloud_optimizer_scenarios_v2';

const BUDGET_PRESETS = [
  { label: '100k', value: 100_000 },
  { label: '500k', value: 500_000 },
  { label: '1M', value: 1_000_000 },
  { label: '2.5M', value: 2_500_000 },
  { label: '5M', value: 5_000_000 },
];

const SECTOR_BAR_COLORS = [
  'bg-blue-600',
  'bg-emerald-600',
  'bg-indigo-500',
  'bg-amber-500',
  'bg-cyan-500',
  'bg-violet-500',
  'bg-rose-500',
  'bg-teal-500',
];

export default function OptimizerPage() {
  const { user, signInWithGoogle } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedSymbols = useMemo(() => {
    const raw = searchParams.get('symbols') || '';
    return Array.from(
      new Set(
        raw
          .split(',')
          .map((s) => s.trim().toUpperCase())
          .filter(Boolean),
      ),
    ).slice(0, 12);
  }, [searchParams]);
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [macroIndicators, setMacroIndicators] = useState<MacroOfficialIndicator[]>([]);
  const [macroEvents, setMacroEvents] = useState<MacroEventOverlay[]>([]);
  const [refTarget, setRefTarget] = useState<MacroReferenceTarget | null>(null);
  const [loading, setLoading] = useState(true);
  const [scenarios, setScenarios] = useState<OptimizerScenarioRow[]>([]);
  const [scenarioName, setScenarioName] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const [cfg, setCfg] = useState<InstitutionalOptimizerConfig>({
    capitalLkr: 1_000_000,
    monthlySipLkr: 25_000,
    horizonYears: 3,
    riskFreeRatePct: 9.0,
    feeRatePct: 1.12,
    includeCseFees: true,
    dividendWhtPct: 15.0,
    inflationPct: 5.5,
    equityTargetPct: 80,
    riskProfile: 'balanced',
    targetHoldings: 8,
    maxSectorWeightPct: 30,
    maxStockWeightPct: 15,
    excludeTraps: true,
    excludeBanks: false,
    safeModerateOnly: false,
    enableMacroOverlay: true,
    macroPreset: 'live',
    rebalanceMode: 'new_portfolio',
    heldSymbols: [],
  });

  const [heldSymbols, setHeldSymbols] = useState<string[]>([]);

  useEffect(() => {
    if (!supabase || !user) {
      setHeldSymbols([]);
      return;
    }
    void supabase
      .from('user_holdings')
      .select('symbol')
      .eq('user_id', user.id)
      .then(({ data }) => {
        if (Array.isArray(data)) {
          setHeldSymbols(Array.from(new Set(data.map((r: { symbol: string }) => String(r.symbol).toUpperCase()))));
        }
      });
  }, [user?.id]);

  useEffect(() => {
    void Promise.all([
      fetchScreenerData(),
      fetchLatestMacroRegime(),
      fetchMacroOfficialIndicators(),
      fetchActiveMacroEvents(),
    ])
      .then(([sc, m, ind, evs]) => {
        setItems(sc);
        setMacro(m);
        setMacroIndicators(ind);
        setMacroEvents(evs);
      })
      .finally(() => setLoading(false));
  }, []);

  const macroRef = useMemo(
    () => (macroIndicators.length > 0 || macro ? buildMacroReferencePayload(macroIndicators, macro, macroEvents) : null),
    [macroIndicators, macro, macroEvents],
  );

  const loadScenarios = async () => {
    if (!supabase || !user) {
      try {
        setScenarios(JSON.parse(localStorage.getItem(GUEST_SCENARIOS_KEY) || '[]'));
      } catch {
        setScenarios([]);
      }
      return;
    }
    const { data } = await supabase
      .from('optimizer_scenarios')
      .select('id, name, config_json, allocations_json, summary_json, updated_at')
      .eq('user_id', user.id)
      .order('updated_at', { ascending: false });
    setScenarios((data as OptimizerScenarioRow[]) || []);
  };

  useEffect(() => {
    void loadScenarios();
  }, [user?.id]);

  const applyProfile = (profile: OptRiskProfile) => {
    const p = RISK_PROFILE_PRESETS[profile];
    setCfg((prev) => ({
      ...prev,
      riskProfile: profile,
      targetHoldings: p.targetHoldings,
      maxSectorWeightPct: p.maxSectorWeightPct,
      maxStockWeightPct: p.maxStockWeightPct,
      equityTargetPct: p.equityTargetPct,
      safeModerateOnly: p.safeModerateOnly,
    }));
  };

  const result = useMemo(
    () => runInstitutionalOptimizer(items, { ...cfg, heldSymbols }),
    [items, cfg, heldSymbols],
  );

  const handleSaveScenario = async () => {
    const name = scenarioName.trim() || `${RISK_PROFILE_PRESETS[cfg.riskProfile].label} (${fmtCompactLkr(cfg.capitalLkr)})`;
    const summary = {
      expectedReturnPct: result.expectedReturnPct,
      expectedVolPct: result.expectedVolPct,
      sharpeRatio: result.sharpeRatio,
      projectedXirrPct: result.projectedXirrPct,
      sectorCount: result.sectorCount,
      weightedComposite: result.weightedComposite,
    };
    const allocLite = result.holdings.map((h) => ({
      symbol: h.symbol,
      sector: h.sector,
      weightPct: h.weightPct,
      allocatedLkr: h.allocatedLkr,
      estimatedShares: h.estimatedShares,
    }));
    if (!supabase || !user) {
      const next: OptimizerScenarioRow[] = [
        {
          id: `guest-${Date.now()}`,
          name,
          config_json: cfg as unknown as Record<string, unknown>,
          allocations_json: allocLite,
          summary_json: summary,
          updated_at: new Date().toISOString(),
        },
        ...scenarios,
      ].slice(0, 20);
      localStorage.setItem(GUEST_SCENARIOS_KEY, JSON.stringify(next));
      setScenarios(next);
      setNotice(`Saved "${name}" locally.`);
    } else {
      await supabase.from('optimizer_scenarios').insert({
        user_id: user.id,
        name,
        config_json: cfg,
        allocations_json: allocLite,
        summary_json: summary,
      });
      setNotice(`Saved "${name}" to your Google account.`);
      void loadScenarios();
    }
    setScenarioName('');
  };

  const handleDeleteScenario = async (id: string) => {
    if (!supabase || !user) {
      const next = scenarios.filter((s) => s.id !== id);
      localStorage.setItem(GUEST_SCENARIOS_KEY, JSON.stringify(next));
      setScenarios(next);
    } else {
      await supabase.from('optimizer_scenarios').delete().eq('id', id).eq('user_id', user.id);
      void loadScenarios();
    }
  };

  const handleExportCsv = () => {
    const rows: Record<string, unknown>[] = result.holdings.map((h) => ({
      Ticker: h.symbol,
      Name: h.name,
      Sector: h.sector,
      Price: h.price.toFixed(2),
      Shares: h.estimatedShares,
      'Allocation LKR': h.estGrossCostLkr,
      'Buy Fee LKR': h.estTransactionFeeLkr,
      'Equity Wt%': h.weightPct.toFixed(1),
      Rating: h.rating,
      Safety: h.safetyTier ?? '',
      'MoS%': h.mosPct !== null ? h.mosPct.toFixed(1) : '',
      Comp: h.composite.toFixed(1),
      'Inv Conv': h.investorConviction !== null ? h.investorConviction.toFixed(1) : '',
      Action: h.actionStatus ?? '',
      'Why Picked': h.whyPicked,
    }));
    downloadCsv(`cse_optimizer_${cfg.riskProfile}_${cfg.capitalLkr}.csv`, rows);
  };

  const handleCopyPlan = async () => {
    const lines: string[] = [
      `CSE Portfolio Blueprint — ${RISK_PROFILE_PRESETS[cfg.riskProfile].label} | Capital: ${fmtCompactLkr(cfg.capitalLkr)} | Equity: ${cfg.equityTargetPct}%`,
      `Sectors: ${result.sectorCount} (${result.diversificationGrade}, HHI ${result.hhi}) | Est Fees: ${fmtCompactLkr(result.totalFeesLkr)} | Cash Left: ${fmtCompactLkr(result.cashRemainderLkr)}`,
      '',
    ];
    for (const sp of result.sectorPlan) {
      lines.push(`■ ${sp.sector} (${sp.targetWeightPct.toFixed(1)}% · ${fmtCompactLkr(sp.allocatedLkr)} · Pick ${sp.requiredStockCount} Stock${sp.requiredStockCount > 1 ? 's' : ''})`);
      for (const s of sp.selectedStocks) {
        lines.push(`   - ${s.symbol}: ${s.estimatedShares.toLocaleString()} sh @ ${s.price.toFixed(2)} = ${fmtCompactLkr(s.allocatedLkr)} (${s.weightPct.toFixed(1)}%) [${s.rating} | ${s.safetyTier ?? '—'} | MoS ${s.mosPct !== null ? `${s.mosPct.toFixed(0)}%` : '—'}]`);
      }
      if (sp.backupStocks.length > 0) {
        lines.push(`   Backups: ${sp.backupStocks.map((b) => b.symbol).join(', ')}`);
      }
    }
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setNotice('Copy failed — please use Export CSV.');
    }
  };

  const ex = result.exclusions;
  const trapSummaryParts = [
    ex.beneish ? `${ex.beneish} Beneish` : null,
    ex.valueTrap ? `${ex.valueTrap} Value Trap` : null,
    ex.stale ? `${ex.stale} Stale >18m` : null,
    ex.illiquid ? `${ex.illiquid} Illiquid` : null,
    ex.crashMdd ? `${ex.crashMdd} MDD≥75%` : null,
    ex.highRisk ? `${ex.highRisk} High Risk` : null,
    ex.sellRating ? `${ex.sellRating} Sell` : null,
    ex.stage34 ? `${ex.stage34} Stage 3/4` : null,
  ].filter(Boolean);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-[var(--text-primary)]">Portfolio Optimizer &amp; Sector Blueprint</h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Client-side institutional engine mirroring local Python diversification, whole-share CSE sizing, and trap shields. Not financial advice.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopyPlan()}
            className="px-3 py-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] text-[11px] font-semibold text-[var(--text-primary)] hover:bg-slate-500/10 flex items-center gap-1.5"
          >
            {copied ? <Check size={12} className="text-emerald-500" /> : <Copy size={12} />}
            {copied ? 'Copied!' : 'Copy Plan'}
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="px-3 py-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] text-[11px] font-semibold text-[var(--text-primary)] hover:bg-slate-500/10 flex items-center gap-1.5"
          >
            <Download size={12} /> Export CSV
          </button>
        </div>
      </div>

      {/* Requested symbols banner (from ?symbols=... links) */}
      {requestedSymbols.length > 0 && (
        <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="font-semibold text-[var(--text-primary)]">Focused Symbols:</span>
            {requestedSymbols.map((sym) => {
              const inPlan = result.holdings.some((h) => h.symbol === sym);
              return (
                <Link
                  key={sym}
                  to={`/company/${encodeURIComponent(sym)}`}
                  className={`px-1.5 py-0.5 rounded border font-mono text-[10px] hover:underline ${
                    inPlan
                      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)]'
                  }`}
                  title={inPlan ? 'Included in current optimal portfolio' : 'Not selected under current caps/trap shields'}
                >
                  {sym} {inPlan ? '✓' : '—'}
                </Link>
              );
            })}
          </div>
          <button
            type="button"
            onClick={() => {
              const next = new URLSearchParams(searchParams);
              next.delete('symbols');
              setSearchParams(next, { replace: true });
            }}
            className="text-[10px] font-mono text-[var(--text-muted)] hover:text-[var(--text-primary)] underline"
          >
            Clear
          </button>
        </div>
      )}

      {/* Shielded Traps Active Banner */}
      <div className="rounded-[var(--radius-control)] border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-2 text-emerald-800 dark:text-emerald-300 font-semibold">
          <ShieldCheck size={14} />
          <span>
            Institutional Trap Shield {cfg.excludeTraps ? 'ACTIVE' : 'OFF'} —{' '}
            <strong>{ex.totalExcluded}</strong> equities excluded
          </span>
        </div>
        {trapSummaryParts.length > 0 && (
          <div className="font-mono text-[10px] text-emerald-800/80 dark:text-emerald-300/85">
            {trapSummaryParts.join(' · ')}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Controls Column */}
        <section className="lg:col-span-4 glass-card p-4 space-y-3 text-xs h-fit">
          <div className="font-bold text-[var(--text-primary)] uppercase tracking-wider text-[11px]">
            Inputs &amp; Strategy
          </div>

          {/* Risk Profile Pills */}
          <div className="grid grid-cols-2 gap-1.5">
            {(Object.keys(RISK_PROFILE_PRESETS) as OptRiskProfile[]).map((pk) => {
              const pr = RISK_PROFILE_PRESETS[pk];
              const active = cfg.riskProfile === pk;
              return (
                <button
                  key={pk}
                  type="button"
                  onClick={() => applyProfile(pk)}
                  className={`p-2 text-left rounded-[var(--radius-control)] border transition-colors ${
                    active
                      ? 'border-blue-500 bg-blue-500/15 text-[var(--text-primary)]'
                      : 'border-[var(--border-subtle)] hover:bg-slate-500/5 text-[var(--text-secondary)]'
                  }`}
                >
                  <div className="font-bold text-[11px]">{pr.label}</div>
                  <div className="text-[9px] opacity-75 leading-tight mt-0.5">{pr.targetHoldings} stocks · cap {pr.maxSectorWeightPct}%</div>
                </button>
              );
            })}
          </div>

          {/* Budget + Quick Presets */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">Capital (LKR)</span>
              <div className="flex gap-1">
                {BUDGET_PRESETS.map((bp) => (
                  <button
                    key={bp.label}
                    type="button"
                    onClick={() => setCfg({ ...cfg, capitalLkr: bp.value })}
                    className={`px-1.5 py-0.5 rounded text-[9px] font-mono border ${
                      cfg.capitalLkr === bp.value
                        ? 'border-blue-500 bg-blue-500/20 text-blue-600 dark:text-blue-300 font-bold'
                        : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
                    }`}
                  >
                    {bp.label}
                  </button>
                ))}
              </div>
            </div>
            <input
              type="number"
              value={cfg.capitalLkr}
              onChange={(e) => setCfg({ ...cfg, capitalLkr: Math.max(0, Number(e.target.value) || 0) })}
              className="w-full glass-input px-2.5 py-1.5 font-mono"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">Target Holdings</span>
              <input
                type="number"
                min={3}
                max={20}
                value={cfg.targetHoldings}
                onChange={(e) => setCfg({ ...cfg, targetHoldings: Number(e.target.value) || 8 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">Max Sector Cap %</span>
              <input
                type="number"
                min={10}
                max={80}
                value={cfg.maxSectorWeightPct}
                onChange={(e) => setCfg({ ...cfg, maxSectorWeightPct: Number(e.target.value) || 30 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">Equity Target %</span>
              <input
                type="number"
                min={0}
                max={100}
                value={cfg.equityTargetPct}
                onChange={(e) => setCfg({ ...cfg, equityTargetPct: Number(e.target.value) || 0 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">Monthly SIP</span>
              <input
                type="number"
                value={cfg.monthlySipLkr}
                onChange={(e) => setCfg({ ...cfg, monthlySipLkr: Number(e.target.value) || 0 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">Horizon (Yrs)</span>
              <input
                type="number"
                step="0.5"
                min={0.5}
                max={15}
                value={cfg.horizonYears}
                onChange={(e) => setCfg({ ...cfg, horizonYears: Number(e.target.value) || 1 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)]">T-Bill Rate %</span>
              <input
                type="number"
                step="0.1"
                value={cfg.riskFreeRatePct}
                onChange={(e) => setCfg({ ...cfg, riskFreeRatePct: Number(e.target.value) || 0 })}
                className="w-full glass-input px-2.5 py-1.5 font-mono"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-[var(--text-secondary)]">Macro Mode</span>
            <select
              value={cfg.macroPreset}
              onChange={(e) => setCfg({ ...cfg, macroPreset: e.target.value as OptMacroPreset })}
              className="w-full glass-input px-2.5 py-1.5"
            >
              <option value="live">Live SL Macro (Synced)</option>
              <option value="easing">What-If: Easing Rates Override</option>
              <option value="neutral">What-If: Neutral (0 Tilt)</option>
              <option value="tightening">What-If: Tightening Stress Override</option>
            </select>
            {cfg.macroPreset !== 'live' && (
              <div className="text-[10px] text-amber-700 dark:text-amber-300 font-mono">
                What-If Stress Override active — overriding synced live SL macro scores.
              </div>
            )}
          </label>

          {heldSymbols.length > 0 && (
            <label className="block space-y-1">
              <span className="text-[var(--text-secondary)]">Allocation Mode ({heldSymbols.length} held)</span>
              <select
                value={cfg.rebalanceMode || 'new_portfolio'}
                onChange={(e) => setCfg({ ...cfg, rebalanceMode: e.target.value as OptRebalanceMode })}
                className="w-full glass-input px-2.5 py-1.5"
              >
                <option value="new_portfolio">New Portfolio</option>
                <option value="fresh_capital">Fresh Capital (Exclude Held)</option>
                <option value="full_rebalance">Full Rebalance</option>
              </select>
            </label>
          )}

          <div className="space-y-1.5 pt-2 border-t border-[var(--border-subtle)] text-[var(--text-primary)]">
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.excludeTraps} onChange={(e) => setCfg({ ...cfg, excludeTraps: e.target.checked })} className="accent-emerald-500" />
              Exclude Traps &amp; Illiquid (Beneish / Stale / High Risk)
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.safeModerateOnly} onChange={(e) => setCfg({ ...cfg, safeModerateOnly: e.target.checked })} className="accent-blue-500" />
              Safe &amp; Moderate Safety Only
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.enableMacroOverlay} onChange={(e) => setCfg({ ...cfg, enableMacroOverlay: e.target.checked })} className="accent-blue-500" />
              Enable Macro Regime Overlay
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.includeCseFees} onChange={(e) => setCfg({ ...cfg, includeCseFees: e.target.checked })} className="accent-blue-500" />
              Include CSE Buy Fee ({cfg.feeRatePct}%)
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.excludeBanks} onChange={(e) => setCfg({ ...cfg, excludeBanks: e.target.checked })} className="accent-blue-500" />
              Exclude Banks &amp; Financials
            </label>
          </div>

          <div className="pt-2 border-t border-[var(--border-subtle)] flex gap-2">
            <input
              type="text"
              value={scenarioName}
              onChange={(e) => setScenarioName(e.target.value)}
              placeholder="Scenario name"
              className="glass-input px-2.5 py-1.5 flex-1 min-w-0"
            />
            <button
              type="button"
              onClick={() => void handleSaveScenario()}
              className="px-3 py-1.5 btn-primary font-semibold flex items-center gap-1 shrink-0"
            >
              <Save size={12} /> Save
            </button>
          </div>
          {notice && <div className="text-[11px] text-emerald-600 dark:text-emerald-300">{notice}</div>}
          {!user && (
            <button type="button" onClick={() => void signInWithGoogle()} className="text-[11px] text-blue-600 dark:text-sky-300 underline">
              Sign in with Google to sync saved scenarios
            </button>
          )}
        </section>

        {/* Main Output Column */}
        <div className="lg:col-span-8 space-y-4 min-w-0">
          {/* Executive KPI Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Equity Invested</div>
              <div className="text-lg font-mono font-bold text-[var(--text-primary)]">{fmtCompactLkr(result.totalInvestedLkr)}</div>
              <div className="text-[9px] font-mono text-[var(--text-muted)] mt-0.5">
                Fees {fmtCompactLkr(result.totalFeesLkr)} · Left {fmtCompactLkr(result.cashRemainderLkr)}
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Diversification</div>
              <div className="text-lg font-mono font-bold text-emerald-600 dark:text-emerald-400">
                {result.sectorCount} Sectors
              </div>
              <div className="text-[9px] font-mono text-[var(--text-muted)] mt-0.5">
                {result.diversificationGrade} · HHI {result.hhi}
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Wt. Comp / Inv</div>
              <div className="text-lg font-mono font-bold text-blue-600 dark:text-sky-300">
                {fmtNum(result.weightedComposite, 1)}
                {result.weightedInvConviction !== null && (
                  <span className="text-sm text-[var(--text-secondary)]"> / {fmtNum(result.weightedInvConviction, 0)}</span>
                )}
              </div>
              <div className="text-[9px] font-mono text-[var(--text-muted)] mt-0.5">
                Safe {result.safetyBreakdown.safe} · Mod {result.safetyBreakdown.moderate} · Caut {result.safetyBreakdown.caution}
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-[var(--text-muted)] uppercase">Wt. MoS / Yield</div>
              <div className="text-lg font-mono font-bold text-emerald-600 dark:text-emerald-400">
                {result.weightedMosPct !== null ? `${fmtNum(result.weightedMosPct, 1)}%` : '—'}
              </div>
              <div className="text-[9px] font-mono text-[var(--text-muted)] mt-0.5">
                Div {fmtNum(result.weightedDivYieldPct, 1)}% · Exp Ret {fmtNum(result.expectedReturnPct, 1)}%
              </div>
            </div>
          </div>

          {/* Dedicated Sector Diversification Blueprint */}
          <div className="glass-card p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold text-[var(--text-primary)]">
                  Sector Diversification Blueprint
                </h2>
                <p className="text-[10px] font-mono text-[var(--text-muted)]">
                  Exact per-sector stock slots matching your {cfg.maxSectorWeightPct}% cap — Fixed Income/T-Bills: {fmtCompactLkr(result.fixedIncomeLkr)}
                </p>
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">
                Max Sector: <strong className="text-[var(--text-primary)]">{result.maxSectorActualPct.toFixed(1)}%</strong> / {cfg.maxSectorWeightPct}%
              </div>
            </div>

            {/* Stacked Visual Sector Bar */}
            {result.sectorPlan.length > 0 && (
              <div className="space-y-1.5">
                <div className="w-full h-3 rounded-full overflow-hidden flex bg-slate-500/15">
                  {result.sectorPlan.map((sp, idx) => (
                    <div
                      key={sp.sector}
                      className={`${SECTOR_BAR_COLORS[idx % SECTOR_BAR_COLORS.length]} h-full transition-all`}
                      style={{ width: `${Math.max(2, sp.targetWeightPct)}%` }}
                      title={`${sp.sector}: ${sp.targetWeightPct.toFixed(1)}% (${fmtCompactLkr(sp.allocatedLkr)})`}
                    />
                  ))}
                </div>
                <div className="flex flex-wrap gap-2 text-[10px] font-mono text-[var(--text-secondary)]">
                  {result.sectorPlan.map((sp, idx) => (
                    <span key={sp.sector} className="inline-flex items-center gap-1">
                      <span className={`w-2 h-2 rounded-sm ${SECTOR_BAR_COLORS[idx % SECTOR_BAR_COLORS.length]}`} />
                      {sp.sector} ({sp.targetWeightPct.toFixed(1)}%)
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Per-Sector Cards with Explicit Stock Slots */}
            {loading ? (
              <div className="py-8 text-center text-xs text-[var(--text-muted)]">Loading universe data…</div>
            ) : result.sectorPlan.length === 0 ? (
              <div className="py-8 text-center text-xs text-[var(--text-muted)]">No eligible equities match the current constraints.</div>
            ) : (
              <div className="space-y-3">
                {result.sectorPlan.map((sp, idx) => (
                  <div key={sp.sector} className="glass-sub p-3 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`w-2.5 h-2.5 rounded-sm ${SECTOR_BAR_COLORS[idx % SECTOR_BAR_COLORS.length]}`} />
                        <span className="font-bold text-xs text-[var(--text-primary)]">{sp.sector}</span>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-bold bg-blue-500/15 text-blue-700 dark:text-sky-300 border border-blue-500/30">
                          Pick {sp.requiredStockCount} Stock{sp.requiredStockCount > 1 ? 's' : ''}
                        </span>
                        <span className="text-[10px] font-mono text-[var(--text-muted)]">
                          {sp.capCompliant ? '✓ Cap OK' : '⚠ Near Cap'}
                        </span>
                      </div>
                      <div className="text-right font-mono text-[11px]">
                        <strong className="text-[var(--text-primary)]">{sp.targetWeightPct.toFixed(1)}%</strong>
                        <span className="text-[var(--text-muted)]"> · {fmtCompactLkr(sp.allocatedLkr)}</span>
                      </div>
                    </div>

                    {/* Exact Suggested Stock(s) for This Sector */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      {sp.selectedStocks.map((st) => (
                        <div key={st.symbol} className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 space-y-1.5">
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <Link
                                to={`/company/${encodeURIComponent(st.symbol)}`}
                                className="font-mono font-bold text-xs text-blue-600 dark:text-sky-300 hover:underline"
                              >
                                {st.symbol}
                              </Link>
                              <div className="text-[10px] text-[var(--text-muted)] truncate">{st.name}</div>
                            </div>
                            <div className="text-right font-mono shrink-0">
                              <div className="text-xs font-bold text-[var(--text-primary)]">{fmtCompactLkr(st.allocatedLkr)}</div>
                              <div className="text-[9px] text-[var(--text-muted)]">
                                {st.weightPct.toFixed(1)}% · ~{st.estimatedShares.toLocaleString()} sh
                              </div>
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-1 text-[9px] font-semibold">
                            <span className={`px-1.5 py-0.5 rounded border ${ratingBadgeClass(st.rating)}`}>{st.rating}</span>
                            {st.safetyTier && (
                              <span className={`px-1.5 py-0.5 rounded border ${safetyBadgeClass(st.safetyTier)}`}>{st.safetyTier}</span>
                            )}
                            {st.actionStatus && (
                              <span className={`px-1.5 py-0.5 rounded border ${actionBadgeClass(st.actionStatus)}`}>{st.actionStatus}</span>
                            )}
                            {st.mosPct !== null && (
                              <span className="px-1.5 py-0.5 rounded border border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 font-mono">
                                MoS {st.mosPct.toFixed(0)}%
                              </span>
                            )}
                            {st.investorConviction !== null && (
                              <span className="px-1.5 py-0.5 rounded border border-slate-500/25 bg-slate-500/10 text-[var(--text-primary)] font-mono">
                                Inv {st.investorConviction.toFixed(0)}
                              </span>
                            )}
                            {st.crisisSurvivalScore !== null && st.crisisSurvivalScore >= 80 && (
                              <span className="px-1.5 py-0.5 rounded border border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                                Crisis {st.crisisSurvivalScore.toFixed(0)}
                              </span>
                            )}
                            {st.dividendAristocrat && (
                              <span className="px-1.5 py-0.5 rounded border border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300">
                                Aristocrat
                              </span>
                            )}
                          </div>

                          <div className="grid grid-cols-3 gap-1.5 pt-1 border-t border-[var(--border-subtle)] text-[9px] font-mono tabular-nums text-[var(--text-secondary)]">
                            <div>
                              <MetricLabel label="Net R:R" term="net r:r" />
                              <div className="font-semibold text-[var(--text-primary)] truncate" title={st.netRrBlockReason || ''}>
                                {st.netRrRatio != null ? `${st.netRrRatio.toFixed(2)}×` : (st.netRrBlockReason || '—')}
                              </div>
                            </div>
                            <div>
                              <MetricLabel label="Macro 1Y R:R" term="macro 1y r:r" />
                              <div className="font-semibold text-[var(--text-primary)]">
                                {st.macroRiskRewardRatio != null ? `${st.macroRiskRewardRatio.toFixed(2)}×` : '—'}
                              </div>
                            </div>
                            <div>
                              <MetricLabel label="1Y Macro Range" term="1y macro range" />
                              <div className="font-semibold text-[var(--text-primary)] truncate">
                                {st.macroPriceBear != null && st.macroPriceBase != null && st.macroPriceBull != null
                                  ? `${st.macroPriceBear.toFixed(0)}/${st.macroPriceBase.toFixed(0)}/${st.macroPriceBull.toFixed(0)}`
                                  : '—'}
                              </div>
                            </div>
                          </div>

                          <div className="text-[10px] text-[var(--text-secondary)] leading-snug">
                            {st.whyPicked} · <span className="font-mono opacity-80">Fee {fmtCompactLkr(st.estTransactionFeeLkr)}</span>
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Backup Alternatives */}
                    {sp.backupStocks.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--text-muted)] pt-1">
                        <span className="font-semibold uppercase tracking-wider text-[9px]">Backups:</span>
                        {sp.backupStocks.map((bk) => (
                          <Link
                            key={bk.symbol}
                            to={`/company/${encodeURIComponent(bk.symbol)}`}
                            className="px-1.5 py-0.5 rounded border border-[var(--border-subtle)] hover:bg-slate-500/10 font-mono text-[var(--text-secondary)]"
                          >
                            {bk.symbol} ({bk.rating}, Inv {bk.investorConviction !== null ? bk.investorConviction.toFixed(0) : bk.composite.toFixed(0)})
                          </Link>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Wealth Forecast Chart */}
          <div className="glass-card p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-bold text-[var(--text-primary)]">Projected Wealth Range ({cfg.horizonYears} yrs)</div>
              <div className="text-[10px] font-mono text-[var(--text-muted)]">
                Exp Ret {fmtNum(result.expectedReturnPct, 1)}% · Vol {fmtNum(result.expectedVolPct, 1)}% · Sharpe {fmtNum(result.sharpeRatio, 2)}
              </div>
            </div>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={result.forecast}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} tickFormatter={(v) => `${(Number(v) / 1e6).toFixed(1)}M`} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} formatter={(v) => fmtCompactLkr(Number(v))} />
                  <Legend />
                  <Area type="monotone" dataKey="bullLkr" name="Bull" stroke="#10b981" fill="#10b981" fillOpacity={0.12} />
                  <Area type="monotone" dataKey="baseLkr" name="Base" stroke="#3b82f6" fill="#3b82f6" fillOpacity={0.18} />
                  <Area type="monotone" dataKey="bearLkr" name="Bear" stroke="#f43f5e" fill="#f43f5e" fillOpacity={0.08} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Flat Allocation Summary Table */}
          <div className="glass-card p-4 space-y-2 overflow-x-auto">
            <div className="text-sm font-bold text-[var(--text-primary)]">Full Allocation Summary ({result.holdings.length} Holdings)</div>
            <table className="w-full text-[11px] font-mono min-w-[680px]">
              <thead>
                <tr className="text-[10px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)] border-b border-[var(--border-subtle)] text-right">
                  <th className="py-2 pr-2 text-left">Ticker</th>
                  <th className="py-2 pr-2 text-left">Sector</th>
                  <th className="py-2 pr-2">Price</th>
                  <th className="py-2 pr-2">Shares</th>
                  <th className="py-2 pr-2">Alloc (LKR)</th>
                  <th className="py-2 pr-2">Wt%</th>
                  <th className="py-2 pr-2 text-left">Rating</th>
                  <th className="py-2 pr-2">MoS%</th>
                  <th className="py-2 pr-2">Inv</th>
                  <th className="py-2 text-left">Action</th>
                </tr>
              </thead>
              <tbody>
                {result.holdings.map((h) => (
                  <tr key={h.symbol} className="border-b border-[var(--border-subtle)]/60 text-right">
                    <td className="py-2 pr-2 text-left">
                      <Link to={`/company/${encodeURIComponent(h.symbol)}`} className="font-bold text-blue-600 dark:text-sky-300 hover:underline">
                        {h.symbol}
                      </Link>
                    </td>
                    <td className="py-2 pr-2 text-left font-sans text-[var(--text-secondary)] truncate max-w-[140px]">{h.sector}</td>
                    <td className="py-2 pr-2">{fmtNum(h.price)}</td>
                    <td className="py-2 pr-2">{h.estimatedShares.toLocaleString()}</td>
                    <td className="py-2 pr-2">{fmtCompactLkr(h.allocatedLkr)}</td>
                    <td className="py-2 pr-2 font-bold">{h.weightPct.toFixed(1)}%</td>
                    <td className="py-2 pr-2 text-left font-sans">{h.rating}</td>
                    <td className="py-2 pr-2">{h.mosPct !== null ? `${h.mosPct.toFixed(1)}%` : '—'}</td>
                    <td className="py-2 pr-2">{h.investorConviction !== null ? h.investorConviction.toFixed(0) : '—'}</td>
                    <td className="py-2 text-left font-sans text-[10px] text-[var(--text-secondary)]">{h.actionStatus || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {scenarios.length > 0 && (
            <div className="glass-card p-4 space-y-2">
              <div className="text-sm font-bold text-[var(--text-primary)]">Saved Scenarios</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {scenarios.map((sc) => (
                  <div key={sc.id} className="glass-sub p-3 flex items-center justify-between gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setCfg({ ...cfg, ...(sc.config_json as Partial<InstitutionalOptimizerConfig>) })}
                      className="text-left min-w-0"
                    >
                      <div className="font-semibold text-[var(--text-primary)] truncate">{sc.name}</div>
                      <div className="text-[10px] font-mono text-[var(--text-muted)]">
                        Ret {fmtNum(Number(sc.summary_json.expectedReturnPct), 1)}% · {String(sc.summary_json.sectorCount ?? '—')} sectors
                      </div>
                    </button>
                    <button type="button" onClick={() => void handleDeleteScenario(sc.id)} className="text-[var(--text-muted)] hover:text-rose-500">
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {macroRef && (
        <section className="glass-card p-3.5 min-w-0">
          <Top10MacroPillars
            payload={macroRef}
            onInspect={setRefTarget}
            compact
            mutedPalette
          />
        </section>
      )}

      <MacroReferenceModal target={refTarget} payload={macroRef} onClose={() => setRefTarget(null)} />
    </div>
  );
}
