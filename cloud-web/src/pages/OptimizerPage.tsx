import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Save, Trash2 } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { OptimizerScenarioRow, ScreenerItem } from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchScreenerData } from '../lib/data.ts';
import { fmtCompactLkr, fmtNum } from '../lib/format.ts';
import {
  runOptimizer,
  type MacroPreset,
  type OptimizerCandidate,
  type OptimizerConfig,
  type OptimizerStrategy,
} from '../lib/optimizerEngine.ts';
import { supabase } from '../lib/supabase.ts';

const GUEST_SCENARIOS_KEY = 'cse_cloud_optimizer_scenarios';

export default function OptimizerPage() {
  const [searchParams] = useSearchParams();
  const { user, signInWithGoogle } = useAuth();
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [scenarios, setScenarios] = useState<OptimizerScenarioRow[]>([]);
  const [scenarioName, setScenarioName] = useState('');
  const [notice, setNotice] = useState<string | null>(null);

  const forcedSymbols = useMemo(() => {
    const raw = searchParams.get('symbols') || '';
    return raw.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean);
  }, [searchParams]);

  const [cfg, setCfg] = useState<OptimizerConfig>({
    capitalLkr: 1_000_000,
    monthlySipLkr: 25_000,
    horizonYears: 3,
    riskFreeRatePct: 9.0,
    includeCseFees: true,
    feeRatePct: 1.12,
    dividendWhtPct: 15.0,
    inflationPct: 5.5,
    equityTargetPct: 80,
    maxStockWeight: 0.25,
    maxSectorWeight: 0.4,
    maxHoldings: 8,
    excludeBanks: false,
    excludeDistressed: true,
    excludeIlliquid: true,
    strategy: 'max_sharpe',
    macroPreset: 'neutral',
    exporterTilt: 0.0,
    domesticTilt: 0.0,
    bankTilt: 0.0,
    forcedSymbols: forcedSymbols.length >= 2 ? forcedSymbols : undefined,
  });

  useEffect(() => {
    void fetchScreenerData().then(setItems);
  }, []);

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

  const candidates = useMemo<OptimizerCandidate[]>(() => {
    return items
      .filter((i) => i.price !== null && i.price > 0)
      .map((i) => ({
        symbol: i.symbol,
        name: i.name,
        sector: i.sector,
        price: i.price!,
        composite: i.composite ?? 45,
        rating: i.rating,
        safetyTier: i.safety_tier,
        pe: i.pe,
        pb: i.pb,
        roe: i.roe,
        divYield: i.div_yield ?? 0,
        annualizedReturn: i.annualized_return ?? 0.12,
        annualizedVol: i.annualized_vol ?? 0.24,
        avgDailyTurnover: i.avg_daily_turnover ?? 0,
      }));
  }, [items]);

  const result = useMemo(() => runOptimizer(candidates, cfg), [candidates, cfg]);

  const handleSaveScenario = async () => {
    const name = scenarioName.trim() || `${cfg.strategy} (${cfg.macroPreset})`;
    const summary = {
      expectedReturnPct: result.expectedReturnPct,
      expectedVolPct: result.expectedVolPct,
      sharpeRatio: result.sharpeRatio,
      projectedXirrPct: result.projectedXirrPct,
    };
    if (!supabase || !user) {
      const next: OptimizerScenarioRow[] = [
        {
          id: `guest-${Date.now()}`,
          name,
          config_json: cfg as unknown as Record<string, unknown>,
          allocations_json: result.allocations,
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
        allocations_json: result.allocations,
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

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-white">Portfolio Optimizer &amp; Macro Planner</h1>
        <p className="text-xs text-slate-400">
          Client-side TypeScript engine using pre-computed PC risk/return stats. All macro sliders are editable model assumptions (not financial advice).
        </p>
        <p className="text-[10px] font-mono text-emerald-700 dark:text-emerald-400 mt-0.5">
          Institutional Trap Shield active: excludes Beneish, Value Trap, High Risk, Illiquid &amp; Stale (&gt;18m) equities.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <section className="glass-card p-4 space-y-3 text-xs">
          <div className="font-bold text-white uppercase tracking-wider text-[11px]">Inputs &amp; Constraints</div>
          <div className="grid grid-cols-2 gap-2.5">
            <label className="space-y-1">
              <span className="text-slate-400">Capital (LKR)</span>
              <input type="number" value={cfg.capitalLkr} onChange={(e) => setCfg({ ...cfg, capitalLkr: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Monthly SIP</span>
              <input type="number" value={cfg.monthlySipLkr} onChange={(e) => setCfg({ ...cfg, monthlySipLkr: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Horizon (Yrs)</span>
              <input type="number" step="0.5" min="0.5" max="15" value={cfg.horizonYears} onChange={(e) => setCfg({ ...cfg, horizonYears: Number(e.target.value) || 1 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">T-Bill / FD %</span>
              <input type="number" step="0.1" value={cfg.riskFreeRatePct} onChange={(e) => setCfg({ ...cfg, riskFreeRatePct: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">CSE Fee %</span>
              <input type="number" step="0.01" value={cfg.feeRatePct} onChange={(e) => setCfg({ ...cfg, feeRatePct: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Div WHT %</span>
              <input type="number" step="0.5" value={cfg.dividendWhtPct} onChange={(e) => setCfg({ ...cfg, dividendWhtPct: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Inflation %</span>
              <input type="number" step="0.5" value={cfg.inflationPct} onChange={(e) => setCfg({ ...cfg, inflationPct: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Equity %</span>
              <input type="number" min="0" max="100" value={cfg.equityTargetPct} onChange={(e) => setCfg({ ...cfg, equityTargetPct: Number(e.target.value) || 0 })} className="w-full glass-input px-2.5 py-1.5" />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-slate-400">Strategy</span>
            <select value={cfg.strategy} onChange={(e) => setCfg({ ...cfg, strategy: e.target.value as OptimizerStrategy })} className="w-full glass-input px-2.5 py-1.5">
              <option value="max_sharpe">Max Sharpe</option>
              <option value="min_vol">Min Volatility</option>
              <option value="quality_weighted">Score-Weighted Quality</option>
              <option value="high_dividend">High Dividend</option>
              <option value="risk_parity">Risk Parity</option>
              <option value="equal_weight">Equal Weight</option>
            </select>
          </label>

          <label className="block space-y-1">
            <span className="text-slate-400">Macro Preset (editable assumption)</span>
            <select value={cfg.macroPreset} onChange={(e) => setCfg({ ...cfg, macroPreset: e.target.value as MacroPreset })} className="w-full glass-input px-2.5 py-1.5">
              <option value="easing">Easing (+3% equity tilt)</option>
              <option value="neutral">Neutral (0% tilt)</option>
              <option value="tightening">Tightening (-4% equity tilt)</option>
            </select>
          </label>

          <div className="space-y-1.5 pt-2 border-t border-white/10">
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.includeCseFees} onChange={(e) => setCfg({ ...cfg, includeCseFees: e.target.checked })} className="accent-sky-500" />
              Include CSE Fees ({cfg.feeRatePct}%)
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.excludeBanks} onChange={(e) => setCfg({ ...cfg, excludeBanks: e.target.checked })} className="accent-sky-500" />
              Exclude Banks &amp; Financials
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.excludeDistressed} onChange={(e) => setCfg({ ...cfg, excludeDistressed: e.target.checked })} className="accent-sky-500" />
              Exclude Distressed / Strong Sell
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.excludeIlliquid} onChange={(e) => setCfg({ ...cfg, excludeIlliquid: e.target.checked })} className="accent-sky-500" />
              Exclude Illiquid Stocks
            </label>
          </div>

          <div className="pt-2 border-t border-white/10 flex gap-2">
            <input
              type="text"
              value={scenarioName}
              onChange={(e) => setScenarioName(e.target.value)}
              placeholder="Scenario name (e.g. Base)"
              className="glass-input px-2.5 py-1.5 flex-1"
            />
            <button
              type="button"
              onClick={() => void handleSaveScenario()}
              className="px-3 py-1.5 btn-primary font-semibold flex items-center gap-1"
            >
              <Save size={12} /> Save
            </button>
          </div>
          {notice && <div className="text-[11px] text-emerald-300">{notice}</div>}
          {!user && (
            <button type="button" onClick={() => void signInWithGoogle()} className="text-[11px] text-sky-300 underline">
              Sign in with Google to sync saved scenarios
            </button>
          )}
        </section>

        <div className="lg:col-span-2 space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-slate-400 uppercase">Exp. Return</div>
              <div className="text-xl font-mono font-bold text-emerald-400">{fmtNum(result.expectedReturnPct, 1)}%</div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-slate-400 uppercase">Volatility</div>
              <div className="text-xl font-mono font-bold text-white">{fmtNum(result.expectedVolPct, 1)}%</div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-slate-400 uppercase">Proj. XIRR</div>
              <div className="text-xl font-mono font-bold text-sky-300">{fmtNum(result.projectedXirrPct, 1)}%</div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[10px] font-mono text-slate-400 uppercase">Sharpe</div>
              <div className="text-xl font-mono font-bold text-white">{fmtNum(result.sharpeRatio, 2)}</div>
            </div>
          </div>

          <div className="glass-card p-4 space-y-2">
            <div className="text-sm font-bold text-white">Projected Wealth Range ({cfg.horizonYears} yrs)</div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={result.forecast}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} tickFormatter={(v) => `${(Number(v) / 1e6).toFixed(1)}M`} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} formatter={(v) => fmtCompactLkr(Number(v))} />
                  <Legend />
                  <Area type="monotone" dataKey="bullLkr" name="Bull" stroke="#10b981" fill="#10b981" fillOpacity={0.12} />
                  <Area type="monotone" dataKey="baseLkr" name="Base" stroke="#38bdf8" fill="#38bdf8" fillOpacity={0.18} />
                  <Area type="monotone" dataKey="bearLkr" name="Bear" stroke="#f43f5e" fill="#f43f5e" fillOpacity={0.08} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="glass-card p-4 space-y-3 overflow-x-auto">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-bold text-white">Suggested Allocations</div>
              <div className="text-[11px] font-mono text-slate-400">
                FI/Cash: {fmtCompactLkr(result.fixedIncomeLkr)} · Est Fees: {fmtCompactLkr(result.totalFeesLkr)} · Leftover: {fmtCompactLkr(result.leftoverCashLkr)}
              </div>
            </div>
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)] border-b border-[var(--border-subtle)] text-right">
                  <th className="py-2 pr-2 text-left font-medium">Ticker</th>
                  <th className="py-2 pr-2 font-medium">Wt%</th>
                  <th className="py-2 pr-2 font-medium">Price</th>
                  <th className="py-2 pr-2 font-medium">Shares</th>
                  <th className="py-2 pr-2 font-medium">Amount</th>
                  <th className="py-2 font-medium">Div%</th>
                </tr>
              </thead>
              <tbody>
                {result.allocations.map((a) => (
                  <tr key={a.symbol} className="border-b border-white/5 text-right">
                    <td className="py-2 pr-2 text-left">
                      <Link to={`/company/${encodeURIComponent(a.symbol)}`} className="font-bold text-sky-300 hover:underline">{a.symbol}</Link>
                    </td>
                    <td className="py-2 pr-2">{(a.weight * 100).toFixed(1)}%</td>
                    <td className="py-2 pr-2">{fmtNum(a.price)}</td>
                    <td className="py-2 pr-2">{a.shares.toLocaleString()}</td>
                    <td className="py-2 pr-2">{fmtCompactLkr(a.allocatedLkr)}</td>
                    <td className="py-2">{fmtNum(a.divYieldPct, 1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {scenarios.length > 0 && (
            <div className="glass-card p-4 space-y-2">
              <div className="text-sm font-bold text-white">Saved Scenarios</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {scenarios.map((sc) => (
                  <div key={sc.id} className="glass-sub p-3 flex items-center justify-between gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setCfg({ ...cfg, ...(sc.config_json as Partial<OptimizerConfig>) })}
                      className="text-left min-w-0"
                    >
                      <div className="font-semibold text-white truncate">{sc.name}</div>
                      <div className="text-[10px] font-mono text-slate-400">
                        Ret {fmtNum(Number(sc.summary_json.expectedReturnPct), 1)}% · XIRR {fmtNum(Number(sc.summary_json.projectedXirrPct), 1)}%
                      </div>
                    </button>
                    <button type="button" onClick={() => void handleDeleteScenario(sc.id)} className="text-slate-400 hover:text-rose-400">
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
