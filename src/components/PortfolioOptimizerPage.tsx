import { Fragment, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  Globe,
  Layers,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getChartTheme, useTheme } from '../lib/theme.js';
import CompanySearchInput from './CompanySearchInput.js';

interface PortfolioOptimizerPageProps {
  onSelectSymbol: (symbol: string) => void;
}

interface EditableHolding {
  symbol: string;
  value_lkr: string;
}

interface PortfolioMetrics {
  safety_score: number;
  safety_grade: string;
  hhi_sector: number;
  effective_sectors: number;
  avg_correlation: number;
  annualized_volatility_pct: number;
  expected_cagr_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  historical_max_drawdown_pct: number;
  weighted_mos_pct: number;
  weighted_div_yield_pct: number;
  weighted_pe: number | null;
  sector_weights: Record<string, number>;
}

interface AllocationRow {
  symbol: string;
  name: string;
  sector: string;
  price: number;
  action: 'BUY' | 'HOLD' | 'TRIM';
  current_weight_pct: number;
  target_weight_pct: number;
  current_lkr: number;
  target_lkr: number;
  action_lkr: number;
  approx_shares: number;
  rating: string;
  confidence: string;
  safety_grade: string;
  safety_score: number;
  investability_score: number;
  mos_pct: number;
  div_yield_pct: number;
  pe: number | null;
  expected_annual_return_pct: number;
  tech_score: number;
  macro_impact_score?: number;
  macro_stance?: string;
  macro_return_adj_pct?: number;
  macro_drivers?: string;
  rationale: string;
}

interface MacroFactor {
  key: string;
  label: string;
  short_label: string;
  score: number;
  confidence: number;
  trend: string;
  rationale: string;
  method?: string;
}

interface MacroOfficialIndicator {
  key: string;
  label: string;
  value: number | null;
  text_value?: string | null;
  unit: string;
  as_of_date: string;
  source_org: string;
  source_tier?: string;
  source_url: string;
}

interface MacroVerifiedSource {
  organization: string;
  tier?: string;
  title: string;
  url: string;
  date: string;
}

interface MacroCallStatus {
  name: string;
  status: 'ok' | 'failed';
  extracted_count: number;
  error: string;
}

interface MacroDiagnostics {
  gemini_keys_active: number;
  provider_used?: string | null;
  calls_succeeded: number;
  calls_total: number;
  model_used: string | null;
  evidence_items_fetched?: number;
  call_statuses: MacroCallStatus[];
}

interface MacroContext {
  enabled?: boolean;
  as_of_date: string;
  source: string;
  regime_label: string;
  overall_macro_score: number;
  volatility_multiplier: number;
  summary: string;
  catalysts: string[];
  factors: MacroFactor[];
  official_indicators?: Record<string, MacroOfficialIndicator>;
  sources?: MacroVerifiedSource[];
  forward_risks?: string[];
  sector_catalysts?: Record<string, string>;
  degraded_sources?: string[];
  freshness_summary?: {
    total_indicators?: number;
    degraded_count?: number;
    max_staleness_days?: number | null;
    median_staleness_days?: number | null;
  };
  active_event_overlays?: Array<{
    id: string;
    title: string;
    expires_at: string;
    score_delta: number;
  }>;
  macro_regime_version?: string;
  macro_coverage?: number;
  interactions?: Record<
    string,
    { active: boolean; label: string; intensity: number; sectors: string[] }
  >;
  calibration_meta?: {
    calibration_version?: string;
    mode?: string;
    shrinkage_alpha?: number;
    n_periods?: number;
    oos_directional_hit_rate?: number | null;
    oos_rank_ic?: number | null;
    oos_vol_calibration_error?: number | null;
    asymmetric_leverage_split?: boolean;
  };
  sector_macro_impacts?: Array<{
    sector: string;
    macro_impact_score: number;
    macro_stance: string;
  }>;
  top10_macro?: {
    overall_score: number;
    base_score: number;
    coverage: number;
    low_confidence: boolean;
    event_overlay_pts?: number;
    active_global_events?: number;
    categories: Array<{
      key: string;
      label?: string;
      weight: number;
      score: number | null;
      freshness_mult: number;
      age_days: number | null;
      status: string;
      note: string;
    }>;
  };
}

interface ExecutionPlanStock {
  symbol: string;
  name: string;
  sector: string;
  price: number;
  target_weight_pct: number;
  actual_weight_pct: number;
  target_buy_lkr: number;
  exact_shares: number;
  share_cost_lkr: number;
  est_fees_lkr: number;
  total_cash_lkr: number;
  skipped_too_expensive: boolean;
  macro_impact_score?: number;
  macro_stance?: string;
  macro_return_adj_pct?: number;
  macro_drivers?: string;
}

interface ExecutionPlanSector {
  sector: string;
  target_weight_pct: number;
  actual_weight_pct: number;
  sector_share_cost_lkr: number;
  sector_fees_lkr: number;
  sector_total_cash_lkr: number;
  stock_count: number;
  total_shares: number;
  stocks: ExecutionPlanStock[];
}

interface ExecutionPlan {
  planned_budget_lkr: number;
  fee_rate_pct: number;
  include_cse_fees: boolean;
  gross_share_cost_lkr: number;
  estimated_fees_lkr: number;
  total_cash_required_lkr: number;
  unallocated_cash_lkr: number;
  deployment_efficiency_pct: number;
  total_sectors: number;
  total_buy_stocks: number;
  total_shares_to_buy: number;
  sectors: ExecutionPlanSector[];
}

interface StockForecast {
  symbol: string;
  current_price: number;
  p10_price: number;
  p50_price: number;
  p90_price: number;
  expected_final_shares_p50: number;
  expected_final_value_p50: number;
  expected_dividends_net_p50: number;
}

interface OptimizerResponse {
  mode: 'new_portfolio' | 'fresh_capital' | 'full_rebalance';
  risk_profile: 'conservative' | 'balanced' | 'growth';
  capital: {
    current_lkr: number;
    new_capital_lkr: number;
    total_portfolio_lkr: number;
    monthly_sip_lkr: number;
  };
  current_metrics: PortfolioMetrics | null;
  proposed_metrics: PortfolioMetrics;
  allocations: AllocationRow[];
  execution_plan?: ExecutionPlan;
  macro_context?: MacroContext;
  forecast: {
    horizon_years: number;
    monthly_sip_lkr: number;
    total_contributed_lkr: number;
    expected_annual_dividend_lkr: number;
    expected_total_net_dividends_lkr?: number;
    expected_total_fees_paid_lkr?: number;
    prob_positive_return_pct: number;
    prob_beat_rf_pct: number;
    dividend_wht_pct?: number;
    reinvest_dividends?: boolean;
    expected_inflation_pct?: number;
    buy_sell_fee_pct?: number;
    terminal_values: { p10: number; p25: number; p50: number; p75: number; p90: number };
    real_terminal_values?: { p10: number; p25: number; p50: number; p75: number; p90: number };
    net_exit_p50_lkr?: number;
    estimated_exit_fee_lkr?: number;
    terminal_cagr_pct: { p10: number; p25: number; p50: number; p75: number; p90: number };
    xirr_p10_pct?: number;
    xirr_p50_pct?: number;
    xirr_p90_pct?: number;
    stock_forecasts?: StockForecast[];
    trajectory: Array<{
      year: number;
      month: number;
      contributed_lkr: number;
      p10_lkr: number;
      p25_lkr: number;
      p50_lkr: number;
      p75_lkr: number;
      p90_lkr: number;
    }>;
  };
}

interface AiReviewResponse {
  available: boolean;
  provider_model?: string;
  message: string;
  review: {
    executive_summary: string;
    sector_rationale: string;
    risk_warnings: string[];
    execution_plan_tranches: string[];
  } | null;
}

const fmtLkr = (v: number | null | undefined) =>
  v != null && Number.isFinite(v) ? `Rs. ${Math.round(v).toLocaleString()}` : '-';

const fmtLkr2 = (v: number | null | undefined) =>
  v != null && Number.isFinite(v)
    ? `Rs. ${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : '-';

const CASH_PRESETS = [
  { label: '25k', value: '25000' },
  { label: '50k', value: '50000' },
  { label: '100k', value: '100000' },
  { label: '250k', value: '250000' },
  { label: '500k', value: '500000' },
  { label: '1M', value: '1000000' },
];

export default function PortfolioOptimizerPage({ onSelectSymbol }: PortfolioOptimizerPageProps) {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const chartTheme = getChartTheme(theme);

  const [riskProfile, setRiskProfile] = useState<'conservative' | 'balanced' | 'growth'>('balanced');
  const [mode, setMode] = useState<'new_portfolio' | 'fresh_capital' | 'full_rebalance'>('new_portfolio');
  const [capitalLkr, setCapitalLkr] = useState('1000000');
  const [monthlySipLkr, setMonthlySipLkr] = useState('25000');
  const [horizonYears, setHorizonYears] = useState('3');
  const [riskFreePct, setRiskFreePct] = useState('9.5');
  const [includeCseFees, setIncludeCseFees] = useState(true);
  const [expectedInflationPct, setExpectedInflationPct] = useState('5.5');
  const [dividendWhtPct, setDividendWhtPct] = useState('15');
  const [reinvestDividends, setReinvestDividends] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [copiedPlan, setCopiedPlan] = useState(false);
  const [holdings, setHoldings] = useState<EditableHolding[]>([]);
  const [newSym, setNewSym] = useState('');
  const [newVal, setNewVal] = useState('');

  const [activeTab, setActiveTab] = useState<'buy_plan' | 'charts' | 'ai'>('buy_plan');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<OptimizerResponse | null>(null);

  const [aiLoading, setAiLoading] = useState(false);
  const [aiReview, setAiReview] = useState<AiReviewResponse | null>(null);

  const [enableMacroOverlay, setEnableMacroOverlay] = useState(true);
  const [macroExpanded, setMacroExpanded] = useState(false);
  const [macroLoading, setMacroLoading] = useState(false);
  const [macroNotice, setMacroNotice] = useState<string | null>(null);
  const [macroSnapshot, setMacroSnapshot] = useState<MacroContext | null>(null);
  const [macroWhatIf, setMacroWhatIf] = useState<Record<string, number> | null>(null);
  const [macroDiagnostics, setMacroDiagnostics] = useState<MacroDiagnostics | null>(null);
  const [settingsSavedMsg, setSettingsSavedMsg] = useState<string | null>(null);

  const cardCls = 'glass-card text-[var(--text-primary)]';
  const subCardCls = 'glass-sub text-[var(--text-primary)]';
  const mutedCls = 'text-[var(--text-muted)]';
  const inputCls = 'glass-input px-2.5 py-1.5 text-[var(--text-primary)]';

  const macroBadgeClass = (stance?: string) => {
    if (stance?.includes('Tailwind')) {
      return isDark
        ? 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60'
        : 'bg-emerald-50 text-emerald-700 border-emerald-200';
    }
    if (stance?.includes('Headwind')) {
      return isDark
        ? 'bg-red-950/60 text-red-300 border-red-700/60'
        : 'bg-red-50 text-red-700 border-red-200';
    }
    return isDark
      ? 'bg-slate-800 text-slate-300 border-slate-700'
      : 'bg-slate-100 text-slate-700 border-slate-200';
  };

  const persistOptimizerDefaults = async (overrides?: Partial<Record<string, any>>) => {
    try {
      const res = await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          optimizer_risk_profile: overrides?.risk_profile ?? riskProfile,
          optimizer_mode: overrides?.mode ?? mode,
          optimizer_capital_lkr: Math.max(1000, Number(overrides?.capitalLkr ?? capitalLkr) || 1000000),
          optimizer_monthly_sip_lkr: Math.max(0, Number(overrides?.monthlySipLkr ?? monthlySipLkr) || 0),
          optimizer_horizon_years: Math.min(15, Math.max(0.5, Number(overrides?.horizonYears ?? horizonYears) || 3)),
          optimizer_include_cse_fees: overrides?.includeCseFees ?? includeCseFees,
          optimizer_fee_rate_pct: 1.12,
          optimizer_dividend_wht_pct: Math.min(50, Math.max(0, Number(overrides?.dividendWhtPct ?? dividendWhtPct) || 0)),
          optimizer_reinvest_dividends: overrides?.reinvestDividends ?? reinvestDividends,
          optimizer_expected_inflation_pct: Math.min(40, Math.max(0, Number(overrides?.expectedInflationPct ?? expectedInflationPct) || 0)),
          optimizer_enable_macro_overlay: overrides?.enableMacroOverlay ?? enableMacroOverlay,
        }),
      });
      if (res.ok) {
        setSettingsSavedMsg('Settings Saved');
        setTimeout(() => setSettingsSavedMsg(null), 2000);
      }
    } catch {
    }
  };

  const runAnalysis = async (
    overrideUseSaved = false,
    overrideMacroFactors?: Record<string, number> | null,
    overrideMacroEnabled?: boolean,
    explicitOverrides?: {
      riskProfile?: 'conservative' | 'balanced' | 'growth';
      mode?: 'new_portfolio' | 'fresh_capital' | 'full_rebalance';
      capitalLkr?: string;
      monthlySipLkr?: string;
      horizonYears?: string;
      riskFreePct?: string;
      includeCseFees?: boolean;
      dividendWhtPct?: string;
      reinvestDividends?: boolean;
    },
    skipPersist = false
  ) => {
    setLoading(true);
    setError(null);
    setAiReview(null);
    try {
      const parsedHoldings = holdings
        .filter((h) => h.symbol.trim() && Number(h.value_lkr) > 0)
        .map((h) => ({ symbol: h.symbol.trim().toUpperCase(), value_lkr: Number(h.value_lkr) }));

      const effWhatIf = overrideMacroFactors !== undefined ? overrideMacroFactors : macroWhatIf;
      const effMacroEnabled = overrideMacroEnabled !== undefined ? overrideMacroEnabled : enableMacroOverlay;
      const effRisk = explicitOverrides?.riskProfile ?? riskProfile;
      const effMode = explicitOverrides?.mode ?? mode;
      const effCap = Math.max(1000, Number(explicitOverrides?.capitalLkr ?? capitalLkr) || 1000000);
      const effSip = Math.max(0, Number(explicitOverrides?.monthlySipLkr ?? monthlySipLkr) || 0);
      const effHorizon = Math.min(15, Math.max(0.5, Number(explicitOverrides?.horizonYears ?? horizonYears) || 3));
      const effRf = Math.max(0, Number(explicitOverrides?.riskFreePct ?? riskFreePct) || 9.5);
      const effFees = explicitOverrides?.includeCseFees ?? includeCseFees;
      const effWht = Math.min(50, Math.max(0, Number(explicitOverrides?.dividendWhtPct ?? dividendWhtPct) || 0));
      const effDrip = explicitOverrides?.reinvestDividends ?? reinvestDividends;
      const effInfl = Math.min(40, Math.max(0, Number(expectedInflationPct) || 0));

      if (!skipPersist) {
        persistOptimizerDefaults({ enableMacroOverlay: effMacroEnabled });
      }

      const res = await fetch('/api/portfolio-optimizer/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          risk_profile: effRisk,
          mode: effMode,
          investment_capital_lkr: effCap,
          new_capital_lkr: effMode === 'fresh_capital' ? effCap : null,
          monthly_sip_lkr: effSip,
          horizon_years: effHorizon,
          risk_free_rate_pct: effRf,
          include_cse_fees: effFees,
          fee_rate_pct: 1.12,
          dividend_wht_pct: effWht,
          reinvest_dividends: effDrip,
          expected_inflation_pct: effInfl,
          enable_macro_overlay: effMacroEnabled,
          macro_override_factors: effWhatIf && Object.keys(effWhatIf).length > 0 ? effWhatIf : null,
          current_holdings: overrideUseSaved ? [] : parsedHoldings,
          use_saved_portfolio: overrideUseSaved,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || data.detail || 'Optimization failed');
      setResult(data);
      if (data.macro_context && !effWhatIf) {
        setMacroSnapshot(data.macro_context);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to run portfolio optimizer');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const boot = async () => {
      try {
        const [macroRes, setRes] = await Promise.all([
          fetch('/api/macro-regime/current'),
          fetch('/api/settings'),
        ]);
        if (macroRes.ok) {
          const md = await macroRes.json();
          if (md && Array.isArray(md.factors)) setMacroSnapshot(md);
        }
        if (setRes.ok) {
          const sd = await setRes.json();
          const rp = sd.optimizer_risk_profile || 'balanced';
          const md = sd.optimizer_mode || 'new_portfolio';
          const cap = String(sd.optimizer_capital_lkr ?? 1000000);
          const sip = String(sd.optimizer_monthly_sip_lkr ?? 25000);
          const hor = String(sd.optimizer_horizon_years ?? 3);
          const rf = String(sd.risk_free_rate != null ? Number((sd.risk_free_rate * 100).toFixed(2)) : 9.5);
          const fees = sd.optimizer_include_cse_fees ?? true;
          const wht = String(sd.optimizer_dividend_wht_pct ?? 15);
          const drip = sd.optimizer_reinvest_dividends ?? true;
          const infl = String(sd.optimizer_expected_inflation_pct ?? 5.5);
          const macroOn = sd.optimizer_enable_macro_overlay ?? true;
          setRiskProfile(rp);
          setMode(md);
          setCapitalLkr(cap);
          setMonthlySipLkr(sip);
          setHorizonYears(hor);
          setRiskFreePct(rf);
          setIncludeCseFees(fees);
          setDividendWhtPct(wht);
          setReinvestDividends(drip);
          setExpectedInflationPct(infl);
          setEnableMacroOverlay(macroOn);
          await runAnalysis(
            false,
            undefined,
            macroOn,
            {
              riskProfile: rp,
              mode: md,
              capitalLkr: cap,
              monthlySipLkr: sip,
              horizonYears: hor,
              riskFreePct: rf,
              includeCseFees: fees,
              dividendWhtPct: wht,
              reinvestDividends: drip,
            },
            true
          );
          return;
        }
      } catch {
      }
      await runAnalysis(false, undefined, undefined, undefined, true);
    };
    boot();
  }, []);

  const handleRefreshMacro = async (force = false) => {
    setMacroLoading(true);
    setMacroNotice(null);
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 60000);
    try {
      const res = await fetch(`/api/macro-regime/refresh?force=${force ? 'true' : 'false'}`, {
        method: 'POST',
        signal: controller.signal,
      });
      const rawText = await res.text();
      let data: any = null;
      try {
        data = rawText ? JSON.parse(rawText) : null;
      } catch {
        throw new Error(`HTTP ${res.status}: ${rawText.slice(0, 180) || res.statusText}`);
      }
      if (!res.ok) {
        throw new Error(data?.detail || data?.message || `HTTP ${res.status}`);
      }
      if (data?.snapshot) setMacroSnapshot(data.snapshot);
      if (data?.diagnostics) setMacroDiagnostics(data.diagnostics);
      setMacroWhatIf(null);
      if (data?.message) setMacroNotice(data.message);
      await runAnalysis(false, null, enableMacroOverlay, undefined, true);
    } catch (err: any) {
      if (err?.name === 'AbortError') {
        setMacroNotice('Macro refresh timed out after 60s. Existing cached macro data remains active.');
      } else {
        setMacroNotice(err?.message || 'Failed to refresh live Sri Lanka macro regime.');
      }
    } finally {
      window.clearTimeout(timer);
      setMacroLoading(false);
    }
  };

  const handleResetMacroToLive = async () => {
    setMacroLoading(true);
    setMacroNotice(null);
    try {
      const res = await fetch('/api/macro-regime/reset', { method: 'POST' });
      if (res.ok) {
        const snap = await res.json();
        setMacroSnapshot(snap);
      }
      setMacroWhatIf(null);
      await runAnalysis(false, null, enableMacroOverlay, undefined, true);
    } catch (err: any) {
      setMacroNotice(err?.message || 'Failed to reset macro regime.');
    } finally {
      setMacroLoading(false);
    }
  };

  const handleLoadSavedPortfolio = async () => {
    setError(null);
    try {
      const res = await fetch('/api/portfolio');
      const data = await res.json();
      if (!res.ok) throw new Error(data?.error || 'Failed to load saved portfolio');
      const saved = Array.isArray(data?.holdings) ? data.holdings : [];
      if (saved.length === 0) {
        setError('No saved holdings found in Portfolio. Add holdings below or in the Portfolio tab.');
        return;
      }
      setHoldings(
        saved.map((h: any) => ({
          symbol: String(h.symbol),
          value_lkr: String(Math.round(Number(h.market_value || h.quantity * (h.current_price || h.buy_price || 0)))),
        }))
      );
      if (mode === 'new_portfolio') setMode('fresh_capital');
    } catch (err: any) {
      setError(err?.message || 'Failed to load saved portfolio');
    }
  };

  const handleCopyBuyPlan = async () => {
    const plan = result?.execution_plan;
    if (!plan) return;
    const lines: string[] = [
      `CSE Execution Buy Plan (${result.risk_profile.toUpperCase()} | ${result.mode})`,
      `Budget: Rs. ${plan.planned_budget_lkr.toLocaleString()} | Shares: Rs. ${plan.gross_share_cost_lkr.toLocaleString()} | Fees (${plan.fee_rate_pct}%): Rs. ${plan.estimated_fees_lkr.toLocaleString()} | Total: Rs. ${plan.total_cash_required_lkr.toLocaleString()} | Cash Left: Rs. ${plan.unallocated_cash_lkr.toLocaleString()}`,
      '',
    ];
    for (const sec of plan.sectors) {
      lines.push(`[${sec.sector}] Actual ${sec.actual_weight_pct}% | ${sec.total_shares.toLocaleString()} sh | Total Rs. ${sec.sector_total_cash_lkr.toLocaleString()}`);
      for (const st of sec.stocks) {
        if (st.skipped_too_expensive) {
          lines.push(`  - ${st.symbol}: 0 sh @ Rs. ${st.price.toFixed(2)} (Price > Target Allocation)`);
        } else {
          lines.push(`  - ${st.symbol}: ${st.exact_shares.toLocaleString()} sh @ Rs. ${st.price.toFixed(2)} = Rs. ${st.share_cost_lkr.toLocaleString()} (+Fee Rs. ${st.est_fees_lkr.toLocaleString()})`);
        }
      }
    }
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopiedPlan(true);
      setTimeout(() => setCopiedPlan(false), 2000);
    } catch {
      setError('Clipboard copy failed in this browser context.');
    }
  };

  const handleExportOrderCsv = () => {
    const plan = result?.execution_plan;
    if (!plan) return;
    const rows: string[] = [
      'Sector,Symbol,Name,Price_LKR,Exact_Shares,Share_Cost_LKR,Est_Fees_LKR,Total_Cash_LKR,Target_Weight_Pct,Actual_Weight_Pct,Macro_Stance,Macro_Score,Status',
    ];
    for (const sec of plan.sectors) {
      for (const st of sec.stocks) {
        const safeName = `"${String(st.name || '').replace(/"/g, '""')}"`;
        const safeSec = `"${String(sec.sector || '').replace(/"/g, '""')}"`;
        const status = st.skipped_too_expensive ? 'SKIPPED_TOO_EXPENSIVE' : 'BUY';
        rows.push(
          [
            safeSec,
            st.symbol,
            safeName,
            st.price.toFixed(2),
            st.exact_shares,
            st.share_cost_lkr.toFixed(2),
            st.est_fees_lkr.toFixed(2),
            st.total_cash_lkr.toFixed(2),
            st.target_weight_pct.toFixed(2),
            st.actual_weight_pct.toFixed(2),
            st.macro_stance || 'Neutral',
            (st.macro_impact_score ?? 0).toFixed(1),
            status,
          ].join(',')
        );
      }
    }
    const blob = new Blob([rows.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cse_order_sheet_${result.risk_profile}_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleAiReview = async () => {
    if (!result) return;
    setAiLoading(true);
    try {
      const res = await fetch('/api/portfolio-optimizer/ai-review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ analysis: result }),
      });
      const data = await res.json();
      setAiReview(data);
    } catch (err: any) {
      setAiReview({
        available: false,
        message: err?.message || 'AI review failed',
        review: null,
      });
    } finally {
      setAiLoading(false);
    }
  };

  const sectorChartData = (() => {
    if (!result) return [];
    const cur = result.current_metrics?.sector_weights || {};
    const prop = result.proposed_metrics.sector_weights || {};
    const allSecs = Array.from(new Set([...Object.keys(prop), ...Object.keys(cur)]));
    return allSecs.map((sec) => ({
      sector: sec,
      Current: cur[sec] ?? 0,
      Proposed: prop[sec] ?? 0,
    }));
  })();

  const allocBySym = new Map<string, AllocationRow>(
    (result?.allocations || []).map((row) => [row.symbol, row])
  );
  const nonBuyAllocations = (result?.allocations || []).filter((a) => a.action !== 'BUY');

  const hhiVal = result?.proposed_metrics.hhi_sector ?? 0;
  const diversificationLabel = hhiVal <= 0.25 ? 'Low Concentration' : hhiVal <= 0.38 ? 'Moderate Spread' : 'Concentrated';

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className={`text-base font-bold tracking-tight uppercase flex items-center gap-2 ${isDark ? 'text-slate-100' : 'text-slate-900'}`}>
            <Layers size={16} className="text-[var(--accent-text)]" />
            Portfolio Optimizer &amp; Macro Planner
          </h2>
          <p className={`text-[11px] font-mono ${mutedCls}`}>
            Sri Lanka Macro-Aware Allocation, Exact CSE Share Execution &amp; 2,500-Path Return Forecast
          </p>
          <p className="text-[10px] font-mono text-emerald-700 dark:text-emerald-400 mt-0.5">
            Institutional Trap Shield active: excludes Beneish, Value Trap, High Risk, Illiquid &amp; Stale (&gt;18m) equities.
          </p>
        </div>
        {settingsSavedMsg && (
          <span className="px-2.5 py-1 text-[10px] font-mono font-bold uppercase bg-emerald-50 text-emerald-700 border border-emerald-200 rounded">
            {settingsSavedMsg}
          </span>
        )}
      </div>

      {error && (
        <div
          className={`px-3 py-2 text-xs font-mono flex items-center gap-2 border rounded ${
            isDark ? 'bg-red-950/40 border-red-800/60 text-red-200' : 'bg-red-50 border-red-200 text-red-700'
          }`}
        >
          <AlertTriangle size={14} />
          <span>{error}</span>
        </div>
      )}

      <div className={`${cardCls} shadow-sm rounded-lg p-4 space-y-3`}>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className={`block text-[10px] font-bold uppercase mb-1 ${'text-[var(--accent-text)]'}`}>
                {mode === 'fresh_capital' ? 'Available New Cash (Rs.)' : 'Available Cash (Rs.)'}
              </label>
              <input
                type="number"
                min={1000}
                step={5000}
                value={capitalLkr}
                onChange={(e) => setCapitalLkr(e.target.value)}
                className={`w-44 font-mono text-sm font-bold rounded px-2.5 py-1.5 border-2 ${
                  'bg-[var(--bg-surface)] border-[var(--accent)] text-[var(--text-primary)]'
                }`}
              />
            </div>
            <div className="flex flex-wrap items-center gap-1 pb-0.5">
              {CASH_PRESETS.map((p) => (
                <button
                  key={p.value}
                  type="button"
                  onClick={() => setCapitalLkr(p.value)}
                  className={`px-2 py-1 text-[10px] font-mono font-bold border rounded transition-colors ${
                    capitalLkr === p.value
                      ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
                      : isDark
                        ? 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                        : 'bg-slate-50 text-slate-700 border-slate-300 hover:bg-slate-100'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className={`block text-[10px] font-bold uppercase mb-1 ${mutedCls}`}>Risk Profile</label>
            <div className={`inline-flex rounded border p-0.5 ${isDark ? 'bg-slate-950 border-slate-700' : 'bg-slate-100 border-slate-200'}`}>
              {(['conservative', 'balanced', 'growth'] as const).map((rp) => (
                <button
                  key={rp}
                  type="button"
                  onClick={() => setRiskProfile(rp)}
                  className={`px-2.5 py-1 text-[11px] font-bold capitalize rounded transition-colors ${
                    riskProfile === rp
                      ? 'bg-[var(--accent)] text-white shadow-sm'
                      : isDark
                        ? 'text-slate-300 hover:text-white'
                        : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {rp}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className={`block text-[10px] font-bold uppercase mb-1 ${mutedCls}`}>Horizon</label>
            <div className="flex items-center gap-1">
              {['1', '2', '3', '5'].map((y) => (
                <button
                  key={y}
                  type="button"
                  onClick={() => setHorizonYears(y)}
                  className={`px-2 py-1.5 text-[10px] font-mono font-bold border rounded ${
                    horizonYears === y
                      ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
                      : isDark
                        ? 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                  }`}
                >
                  {y}Y
                </button>
              ))}
              <input
                type="number"
                min={0.5}
                max={15}
                step={0.5}
                value={horizonYears}
                onChange={(e) => setHorizonYears(e.target.value)}
                className={`${inputCls} w-14 font-mono text-xs text-center`}
              />
            </div>
          </div>

          <button
            type="button"
            onClick={() => runAnalysis(false)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-5 py-2 btn-primary text-xs font-bold uppercase disabled:opacity-60"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            {loading ? 'Generating...' : 'Generate Plan'}
          </button>
        </div>

        <div className={`pt-3 border-t flex flex-wrap items-center justify-between gap-3 ${isDark ? 'border-slate-800' : 'border-slate-200'}`}>
          <div className="flex flex-wrap items-center gap-4 text-xs font-mono">
            <div className="flex items-center gap-2">
              <span className={`text-[10px] font-bold uppercase ${mutedCls}`}>Mode:</span>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value as any)}
                className={inputCls}
              >
                <option value="new_portfolio">New Portfolio</option>
                <option value="fresh_capital">Add Cash to My Holdings</option>
                <option value="full_rebalance">Full Rebalance</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <span className={`text-[10px] font-bold uppercase ${mutedCls}`}>Monthly SIP (Rs.):</span>
              <input
                type="number"
                min={0}
                step={5000}
                value={monthlySipLkr}
                onChange={(e) => setMonthlySipLkr(e.target.value)}
                className={`${inputCls} w-28`}
              />
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-bold border rounded ${
              isDark
                ? 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
                : 'bg-slate-50 border-slate-300 text-slate-700 hover:bg-slate-100'
            }`}
          >
            <SlidersHorizontal size={11} />
            Advanced Settings
            {showAdvanced ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
        </div>

        {showAdvanced && (
          <div className={`p-3 rounded flex flex-wrap items-center gap-5 text-xs font-mono ${subCardCls}`}>
            <div className="flex items-center gap-2">
              <label className={`text-[10px] font-bold uppercase ${mutedCls}`}>FD / Risk-Free Rate (%)</label>
              <input
                type="number"
                min={0}
                max={35}
                step={0.5}
                value={riskFreePct}
                onChange={(e) => setRiskFreePct(e.target.value)}
                className={`${inputCls} w-20`}
              />
            </div>
            <div className="flex items-center gap-2">
              <label className={`text-[10px] font-bold uppercase ${mutedCls}`}>Expected SL Inflation (% / yr)</label>
              <input
                type="number"
                min={0}
                max={40}
                step={0.5}
                value={expectedInflationPct}
                onChange={(e) => setExpectedInflationPct(e.target.value)}
                className={`${inputCls} w-20`}
              />
            </div>
            <div className="flex items-center gap-2">
              <label className={`text-[10px] font-bold uppercase ${mutedCls}`}>Dividend WHT (%)</label>
              <input
                type="number"
                min={0}
                max={50}
                step={1}
                value={dividendWhtPct}
                onChange={(e) => setDividendWhtPct(e.target.value)}
                className={`${inputCls} w-20`}
              />
            </div>
            <label className="inline-flex items-center gap-2 font-bold cursor-pointer select-none">
              <input
                type="checkbox"
                checked={includeCseFees}
                onChange={(e) => setIncludeCseFees(e.target.checked)}
                className="rounded border-slate-400 text-[var(--accent-text)] focus:ring-[var(--accent)]"
              />
              Include CSE Fees (1.12%)
            </label>
            <label className="inline-flex items-center gap-2 font-bold cursor-pointer select-none">
              <input
                type="checkbox"
                checked={reinvestDividends}
                onChange={(e) => setReinvestDividends(e.target.checked)}
                className="rounded border-slate-400 text-[var(--accent-text)] focus:ring-[var(--accent)]"
              />
              Reinvest Net Dividends (DRIP)
            </label>
          </div>
        )}

        {(mode === 'fresh_capital' || mode === 'full_rebalance') && (
          <div className={`pt-3 border-t space-y-2 ${isDark ? 'border-slate-800' : 'border-slate-200'}`}>
            <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
              <button
                type="button"
                onClick={handleLoadSavedPortfolio}
                className={`px-2.5 py-1 text-[10px] font-bold uppercase border rounded ${
                  isDark
                    ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                    : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'
                }`}
              >
                Load My Saved Portfolio
              </button>
              <CompanySearchInput
                mode="select"
                uppercase
                showIcon={false}
                value={newSym}
                onChange={setNewSym}
                onSelect={(sym) => setNewSym(sym)}
                placeholder="Symbol (e.g. HNB.N0000)"
                className="w-44"
                inputClassName={`${inputCls} text-[11px]`}
              />
              <input
                type="number"
                value={newVal}
                onChange={(e) => setNewVal(e.target.value)}
                placeholder="Current Value Rs."
                className={`${inputCls} text-[11px] w-36`}
              />
              <button
                type="button"
                onClick={() => {
                  if (!newSym.trim() || Number(newVal) <= 0) return;
                  setHoldings((prev) => [...prev, { symbol: newSym.trim().toUpperCase(), value_lkr: newVal }]);
                  setNewSym('');
                  setNewVal('');
                }}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-bold uppercase border rounded ${
                  isDark
                    ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                    : 'bg-slate-100 border-slate-300 text-slate-700 hover:bg-slate-200'
                }`}
              >
                <Plus size={11} /> Add Holding
              </button>
            </div>
            {holdings.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {holdings.map((h, idx) => (
                  <span
                    key={`${h.symbol}-${idx}`}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono font-bold border rounded ${
                      isDark
                        ? 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                        : 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                    }`}
                  >
                    {h.symbol}: {fmtLkr(Number(h.value_lkr))}
                    <button
                      type="button"
                      onClick={() => setHoldings((prev) => prev.filter((_, i) => i !== idx))}
                      className="text-red-500 hover:text-red-400"
                    >
                      <Trash2 size={10} />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {macroSnapshot && (
        <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
          <div
            className={`px-4 py-2.5 border-b flex flex-wrap items-center justify-between gap-2 ${
              isDark ? 'bg-[var(--bg-inset)] border-[var(--border-hairline)]' : 'bg-slate-50 border-slate-200'
            }`}
          >
            <div className="flex flex-wrap items-center gap-2.5">
              <Globe size={14} className="text-[var(--accent-text)]" />
              <span className="text-xs font-bold uppercase">
                Sri Lanka Macro &amp; Political Regime Overlay
              </span>
              {(() => {
                const liveTop10 = result?.macro_context?.top10_macro ?? macroSnapshot.top10_macro;
                const displayScore =
                  macroWhatIf || liveTop10 == null
                    ? (result?.macro_context?.overall_macro_score ?? macroSnapshot.overall_macro_score)
                    : liveTop10.overall_score;
                const displayVersion =
                  result?.macro_context?.macro_regime_version ?? macroSnapshot.macro_regime_version ?? 'top10_v2_calibrated';
                const calMeta = result?.macro_context?.calibration_meta ?? macroSnapshot.calibration_meta;
                const calTip = calMeta
                  ? `Engine: ${displayVersion} | Alpha: ${calMeta.shrinkage_alpha ?? '-'} | Mode: ${calMeta.mode ?? 'prior_anchored'}${calMeta.oos_rank_ic != null ? ` | OOS Rank IC: ${calMeta.oos_rank_ic}` : ''}`
                  : `Engine: ${displayVersion}`;
                const interactions = result?.macro_context?.interactions ?? macroSnapshot.interactions;
                const activeInteractions = interactions
                  ? (Object.entries(interactions) as Array<
                      [string, { active: boolean; label: string; intensity: number; sectors: string[] }]
                    >).filter(([, v]) => v?.active)
                  : [];
                return (
                  <>
                    <span
                      title={calTip}
                      className={`px-2 py-0.5 text-[10px] font-mono font-bold border rounded ${
                        displayScore >= 10
                          ? isDark
                            ? 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60'
                            : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : displayScore <= -10
                            ? isDark
                              ? 'bg-red-950/60 text-red-300 border-red-700/60'
                              : 'bg-red-50 text-red-700 border-red-200'
                            : isDark
                              ? 'bg-amber-950/60 text-amber-300 border-amber-700/60'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                      }`}
                    >
                      {result?.macro_context?.regime_label ?? macroSnapshot.regime_label} (
                      {displayScore >= 0 ? '+' : ''}
                      {displayScore}/100)
                    </span>
                    {liveTop10 && (
                      <span
                        title={calTip}
                        className={`px-1.5 py-0.5 text-[10px] font-mono font-bold border rounded ${
                          liveTop10.low_confidence
                            ? isDark
                              ? 'bg-amber-950/60 text-amber-300 border-amber-700/60'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                            : isDark
                              ? 'bg-slate-800 text-slate-300 border-slate-700'
                              : 'bg-white text-slate-700 border-slate-300'
                        }`}
                      >
                        Cov {(liveTop10.coverage * 100).toFixed(0)}%{liveTop10.low_confidence ? ' · LOW CONF' : ''}
                      </span>
                    )}
                    {activeInteractions.map(([k, inter]) => (
                      <span
                        key={k}
                        title={`Active Interaction Regime (${inter.label}): intensity ${(inter.intensity * 100).toFixed(0)}% | Sectors: ${inter.sectors.join(', ')}`}
                        className={`px-1.5 py-0.5 text-[10px] font-mono font-bold border rounded ${
                          k === 'credit_easing_tailwind'
                            ? isDark
                              ? 'bg-emerald-950/50 text-emerald-300 border-emerald-700/50'
                              : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : isDark
                              ? 'bg-red-950/50 text-red-300 border-red-700/50'
                              : 'bg-red-50 text-red-700 border-red-200'
                        }`}
                      >
                        {inter.label}
                      </span>
                    ))}
                    <span className={`text-[10px] font-mono ${mutedCls}`}>
                      Updated: {macroSnapshot.as_of_date} ({macroWhatIf ? 'what_if_scenario' : displayVersion}) | VolMult{' '}
                      {(result?.macro_context?.volatility_multiplier ?? macroSnapshot.volatility_multiplier).toFixed(2)}x
                      {macroSnapshot.freshness_summary?.median_staleness_days != null
                        ? ` | MedAge ${macroSnapshot.freshness_summary.median_staleness_days}d`
                        : ''}
                      {Array.isArray(macroSnapshot.active_event_overlays) && macroSnapshot.active_event_overlays.length > 0
                        ? ` | ${macroSnapshot.active_event_overlays.length} event${macroSnapshot.active_event_overlays.length > 1 ? 's' : ''}`
                        : ''}
                      {Array.isArray(macroSnapshot.degraded_sources) && macroSnapshot.degraded_sources.length > 0
                        ? ` | ${macroSnapshot.degraded_sources.length} stale`
                        : ''}
                    </span>
                  </>
                );
              })()}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-1.5 text-[11px] font-mono font-bold cursor-pointer select-none mr-1">
                <input
                  type="checkbox"
                  checked={enableMacroOverlay}
                  onChange={(e) => {
                    const next = e.target.checked;
                    setEnableMacroOverlay(next);
                    runAnalysis(false, macroWhatIf, next);
                  }}
                  className="rounded border-slate-400 text-[var(--accent-text)] focus:ring-[var(--accent)]"
                />
                Apply SL Macro &amp; Political Overlay
              </label>
              {macroWhatIf && (
                <button
                  type="button"
                  onClick={handleResetMacroToLive}
                  className={`inline-flex items-center gap-1 px-2 py-1 text-[10px] font-bold uppercase border rounded ${
                    isDark
                      ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                      : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <RotateCcw size={10} />
                  Reset to Live
                </button>
              )}
              <button
                type="button"
                onClick={() => handleRefreshMacro(false)}
                disabled={macroLoading}
                className="inline-flex items-center gap-1 px-2.5 py-1 btn-primary text-[10px] font-bold uppercase disabled:opacity-60"
              >
                <Sparkles size={11} className={macroLoading ? 'animate-spin' : ''} />
                {macroLoading ? 'Checking Official Sources...' : 'Check Official Macro'}
              </button>
              <button
                type="button"
                onClick={() => handleRefreshMacro(true)}
                disabled={macroLoading}
                className={`inline-flex items-center gap-1 px-2 py-1 text-[10px] font-bold uppercase border rounded disabled:opacity-60 ${
                  isDark
                    ? 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
                    : 'bg-white border-slate-300 text-slate-600 hover:bg-slate-100'
                }`}
                title="Force re-fetch CBSL, IMF, World Bank & grounded AI rubric"
              >
                <RefreshCw size={10} className={macroLoading ? 'animate-spin' : ''} />
                Force Re-Fetch
              </button>
              <button
                type="button"
                onClick={() => setMacroExpanded((v) => !v)}
                className={`inline-flex items-center gap-1 px-2 py-1 text-[10px] font-bold uppercase border rounded ${
                  isDark
                    ? 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
                    : 'bg-white border-slate-300 text-slate-600 hover:bg-slate-100'
                }`}
              >
                {macroExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                {macroExpanded ? 'Hide Sliders' : 'What-If Sliders'}
              </button>
            </div>
          </div>

          {macroExpanded && (
            <div className="p-4 space-y-3">
              {macroNotice && (
                <div
                  className={`p-2 text-[11px] font-mono border rounded ${
                    isDark ? 'bg-amber-950/40 border-amber-800/60 text-amber-200' : 'bg-amber-50 border-amber-200 text-amber-900'
                  }`}
                >
                  {macroNotice}
                </div>
              )}
              {macroDiagnostics && (
                <div className={`p-2 rounded border flex flex-wrap items-center gap-2 text-[10px] font-mono ${subCardCls}`}>
                  <span className="font-bold">
                    {macroDiagnostics.provider_used === 'gemini' ? 'Gemini Grounded' : 'AI Macro Pipeline'}:{' '}
                    {macroDiagnostics.calls_succeeded}/{macroDiagnostics.calls_total} OK
                    {macroDiagnostics.model_used
                      ? macroDiagnostics.provider_used === 'gemini'
                        ? ` (${macroDiagnostics.model_used})`
                        : ` (${macroDiagnostics.model_used} + Live Official RSS)`
                      : ''}
                  </span>
                  {typeof macroDiagnostics.evidence_items_fetched === 'number' && macroDiagnostics.evidence_items_fetched > 0 && (
                    <span
                      className={`px-1.5 py-0.5 border rounded font-bold ${
                        'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                      }`}
                    >
                      Official Evidence: {macroDiagnostics.evidence_items_fetched} articles
                    </span>
                  )}
                  {macroDiagnostics.call_statuses.map((cs) => (
                    <span
                      key={cs.name}
                      title={cs.error || `${cs.extracted_count} items extracted`}
                      className={`px-1.5 py-0.5 border rounded font-bold ${
                        cs.status === 'ok'
                          ? isDark
                            ? 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60'
                            : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : isDark
                            ? 'bg-red-950/60 text-red-300 border-red-700/60'
                            : 'bg-red-50 text-red-700 border-red-200'
                      }`}
                    >
                      {cs.name} {cs.status === 'ok' ? 'OK' : 'ERR'}
                    </span>
                  ))}
                </div>
              )}
              <p className={`text-xs ${isDark ? 'text-slate-300' : 'text-slate-700'}`}>{macroSnapshot.summary}</p>
              {(result?.macro_context?.top10_macro ?? macroSnapshot.top10_macro)?.categories && (
                <div className={`p-3 rounded space-y-2 ${subCardCls}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                      Top-10 CSE Macro Categories (Calibrated Engine)
                    </span>
                    {(() => {
                      const t10 = result?.macro_context?.top10_macro ?? macroSnapshot.top10_macro;
                      if (!t10) return null;
                      return (
                        <span className={`text-[10px] font-mono ${mutedCls}`}>
                          Base {t10.base_score >= 0 ? '+' : ''}{t10.base_score}
                          {t10.event_overlay_pts ? ` | Events ${t10.event_overlay_pts >= 0 ? '+' : ''}${t10.event_overlay_pts}` : ''}
                          {' '}| Overall {t10.overall_score >= 0 ? '+' : ''}{t10.overall_score} | Coverage {(t10.coverage * 100).toFixed(0)}%
                        </span>
                      );
                    })()}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 text-[10px] font-mono">
                    {((result?.macro_context?.top10_macro ?? macroSnapshot.top10_macro)?.categories || []).map((cat) => {
                      const isMissing = cat.status === 'missing' || cat.score == null;
                      const catLabel = cat.label || cat.key.replace(/_/g, ' ');
                      return (
                        <div
                          key={cat.key}
                          title={cat.note || `${catLabel} (${Math.round(cat.weight * 100)}% wt)`}
                          className={`p-2 border rounded space-y-1 ${
                            isDark ? 'bg-slate-900 border-slate-700' : 'bg-white border-slate-200'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className={`font-sans font-bold capitalize truncate ${isDark ? 'text-slate-200' : 'text-slate-800'}`}>
                              {catLabel}
                            </span>
                            <span className={mutedCls}>{Math.round(cat.weight * 100)}%</span>
                          </div>
                          {isMissing ? (
                            <div className="text-[10px] font-bold text-amber-600 dark:text-amber-400">
                              Missing (Skipped)
                            </div>
                          ) : (
                            <div
                              className={`text-xs font-bold ${
                                (cat.score ?? 0) > 0.1
                                  ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                  : (cat.score ?? 0) < -0.1
                                    ? isDark ? 'text-red-400' : 'text-red-700'
                                    : mutedCls
                              }`}
                            >
                              {(cat.score ?? 0) >= 0 ? `+${Number(cat.score).toFixed(2)}` : Number(cat.score).toFixed(2)}
                            </div>
                          )}
                          <div className={`text-[9px] ${mutedCls}`}>
                            {cat.age_days != null ? `${cat.age_days}d old` : 'No date'} · {Math.round((cat.freshness_mult ?? 1) * 100)}% fresh
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {macroSnapshot.factors.map((f) => {
                  const val = macroWhatIf && macroWhatIf[f.key] !== undefined ? macroWhatIf[f.key] : f.score;
                  const pct = Math.round(((val + 1) / 2) * 100);
                  return (
                    <div key={f.key} className={`p-2.5 rounded space-y-1.5 ${subCardCls}`}>
                      <div className="flex items-center justify-between gap-2 text-xs font-mono">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-sans font-bold">{f.label}</span>
                          {f.method && (
                            <span
                              className={`px-1 py-0.5 text-[8px] font-bold uppercase border rounded ${
                                f.method === 'Official Math'
                                  ? isDark
                                    ? 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                    : 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                  : isDark
                                    ? 'bg-purple-950/60 text-purple-300 border-purple-800/60'
                                    : 'bg-purple-50 text-purple-700 border-purple-200'
                              }`}
                            >
                              {f.method}
                            </span>
                          )}
                        </div>
                        <span
                          className={`font-bold ${
                            val > 0.1
                              ? isDark
                                ? 'text-emerald-400'
                                : 'text-emerald-700'
                              : val < -0.1
                                ? isDark
                                  ? 'text-red-400'
                                  : 'text-red-700'
                                : mutedCls
                          }`}
                        >
                          {val >= 0 ? `+${val.toFixed(2)}` : val.toFixed(2)}
                        </span>
                      </div>
                      <div className={`w-full h-1.5 rounded overflow-hidden ${isDark ? 'bg-slate-700' : 'bg-slate-200'}`}>
                        <div
                          className={`h-full ${val >= 0 ? 'bg-emerald-500' : 'bg-red-500'}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <input
                        type="range"
                        min={-1}
                        max={1}
                        step={0.05}
                        value={val}
                        onChange={(e) => {
                          const nextVal = Number(e.target.value);
                          setMacroWhatIf((prev) => ({ ...(prev || {}), [f.key]: nextVal }));
                        }}
                        onMouseUp={() => runAnalysis(false)}
                        onTouchEnd={() => runAnalysis(false)}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                      <div className={`text-[10px] leading-snug ${mutedCls}`}>{f.rationale}</div>
                    </div>
                  );
                })}
              </div>

              {(macroSnapshot.official_indicators && Object.keys(macroSnapshot.official_indicators).length > 0) ||
              (macroSnapshot.sources && macroSnapshot.sources.length > 0) ||
              (macroSnapshot.forward_risks && macroSnapshot.forward_risks.length > 0) ? (
                <div className="space-y-3">
                  {macroSnapshot.official_indicators && Object.keys(macroSnapshot.official_indicators).length > 0 && (
                    <div className={`p-3 rounded space-y-2 ${subCardCls}`}>
                      <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                        Verified Sri Lanka Indicators Grid
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 text-[10px] font-mono">
                        {(Object.values(macroSnapshot.official_indicators) as MacroOfficialIndicator[]).map((ind) => (
                          <div
                            key={ind.key}
                            className={`p-2 border rounded flex flex-col justify-between gap-1 ${
                              isDark ? 'bg-slate-900 border-slate-700 text-slate-200' : 'bg-white border-slate-200 text-slate-800'
                            }`}
                            title={`${ind.source_org} (${ind.as_of_date})`}
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className={`font-sans font-bold ${mutedCls}`}>{ind.label}</span>
                              {ind.source_tier && (
                                <span
                                  className={`px-1 py-0.5 text-[8px] font-bold uppercase border rounded ${
                                    ind.source_tier === 'Tier 1'
                                      ? isDark
                                        ? 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60'
                                        : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                      : isDark
                                        ? 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                        : 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                  }`}
                                >
                                  {ind.source_tier}
                                </span>
                              )}
                            </div>
                            <div className="text-xs font-bold">
                              {ind.text_value
                                ? ind.text_value
                                : ind.unit === 'USD' && ind.value != null
                                  ? `$${(ind.value / 1e9).toFixed(2)}B`
                                  : ind.value != null
                                    ? `${ind.value}${ind.unit === '%' || ind.unit === '% GDP' ? ind.unit : ` ${ind.unit}`}`
                                    : '-'}
                            </div>
                            <div className={`text-[9px] ${mutedCls}`}>
                              {ind.source_org} &middot; {ind.as_of_date}
                            </div>
                          </div>
                        ))}
                      </div>
                      {macroSnapshot.sources && macroSnapshot.sources.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {macroSnapshot.sources.map((src, idx) => (
                            <a
                              key={`${src.url}-${idx}`}
                              href={src.url || '#'}
                              target="_blank"
                              rel="noreferrer"
                              className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono border rounded hover:underline ${
                                isDark
                                  ? 'bg-emerald-950/40 text-emerald-300 border-emerald-800/60'
                                  : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              }`}
                              title={`${src.title} (${src.date})`}
                            >
                              {src.tier ? `[${src.tier}] ` : ''}
                              {src.organization}
                              <ExternalLink size={9} />
                            </a>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {((macroSnapshot.forward_risks && macroSnapshot.forward_risks.length > 0) ||
                    (macroSnapshot.sector_catalysts && Object.keys(macroSnapshot.sector_catalysts).length > 0)) && (
                    <div className={`p-3 rounded space-y-2 ${subCardCls}`}>
                      <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                        Forward Outlook &amp; Key Catalysts (Next 6&ndash;18 Months)
                      </div>
                      {macroSnapshot.forward_risks && macroSnapshot.forward_risks.length > 0 && (
                        <ul className="space-y-1 text-[11px]">
                          {macroSnapshot.forward_risks.map((fr, idx) => (
                            <li key={idx} className="flex items-start gap-1.5">
                              <ArrowRight size={11} className="shrink-0 mt-0.5 text-[var(--accent-text)]" />
                              <span>{fr}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {macroSnapshot.sector_catalysts && Object.keys(macroSnapshot.sector_catalysts).length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {Object.entries(macroSnapshot.sector_catalysts).map(([sec, note]) => (
                            <span
                              key={sec}
                              className={`px-2 py-0.5 text-[10px] font-mono border rounded ${
                                isDark ? 'bg-slate-900 border-slate-700 text-slate-300' : 'bg-white border-slate-200 text-slate-700'
                              }`}
                            >
                              <strong>{sec}:</strong> {String(note)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ) : null}

              {macroWhatIf && (
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      await fetch('/api/macro-regime/override', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ factors: macroWhatIf }),
                      });
                      setSettingsSavedMsg('Macro Scenario Saved');
                      setTimeout(() => setSettingsSavedMsg(null), 2000);
                      await runAnalysis(false, macroWhatIf, enableMacroOverlay, undefined, true);
                    }}
                    className={`px-3 py-1 text-[10px] font-bold uppercase border rounded ${
                      isDark
                        ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                        : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    Save Override to DB
                  </button>
                  <button
                    type="button"
                    onClick={() => runAnalysis(false)}
                    className="px-3 py-1 btn-primary text-[10px] font-bold uppercase"
                  >
                    Apply What-If Scenario
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {result && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <div className={`${cardCls} shadow-sm rounded-lg p-3`}>
              <div className={`text-[10px] font-bold uppercase flex items-center gap-1 ${mutedCls}`}>
                <ShieldCheck size={12} className="text-emerald-500" /> Safety Score
              </div>
              <div className="text-lg font-mono font-bold mt-1">
                {result.proposed_metrics.safety_grade} &middot; {result.proposed_metrics.safety_score}/100
              </div>
              {result.current_metrics && (
                <div className={`text-[10px] font-mono ${mutedCls}`}>
                  Prev {result.current_metrics.safety_grade} ({result.current_metrics.safety_score})
                </div>
              )}
            </div>

            <div className={`${cardCls} shadow-sm rounded-lg p-3`}>
              <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Diversification</div>
              <div className="text-base font-mono font-bold mt-1">
                {Math.round(result.proposed_metrics.effective_sectors)} Sectors
              </div>
              <div className={`text-[10px] font-mono ${mutedCls}`}>
                {diversificationLabel} (HHI {result.proposed_metrics.hhi_sector.toFixed(2)})
              </div>
            </div>

            <div className={`${cardCls} shadow-sm rounded-lg p-3`}>
              <div className={`text-[10px] font-bold uppercase flex items-center gap-1 ${mutedCls}`}>
                <TrendingUp size={12} className="text-[var(--accent-text)]" />{' '}
                {result.forecast.monthly_sip_lkr > 0 ? 'Expected Return (XIRR)' : 'Expected Return (CAGR)'}
              </div>
              <div className={`text-lg font-mono font-bold mt-1 ${'text-[var(--accent-text)]'}`}>
                {result.forecast.monthly_sip_lkr > 0 && result.forecast.xirr_p50_pct !== undefined
                  ? `${result.forecast.xirr_p50_pct}% / yr`
                  : `${result.forecast.terminal_cagr_pct.p50}% / yr`}
              </div>
              <div className={`text-[10px] font-mono ${mutedCls}`}>
                {result.forecast.monthly_sip_lkr > 0 && result.forecast.xirr_p10_pct !== undefined
                  ? `${result.forecast.xirr_p10_pct}%–${result.forecast.xirr_p90_pct}% Bear–Bull XIRR`
                  : `${result.forecast.terminal_cagr_pct.p10}%–${result.forecast.terminal_cagr_pct.p90}% Bear–Bull`}
              </div>
            </div>

            <div
              className={`${cardCls} shadow-sm rounded-lg p-3`}
              title={`Net Exit Value after ${result.forecast.buy_sell_fee_pct ?? 1.12}% CSE sell fee: ${fmtLkr(result.forecast.net_exit_p50_lkr ?? result.forecast.terminal_values.p50)}`}
            >
              <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                Projected Value ({result.forecast.horizon_years}Y)
              </div>
              <div className={`text-base font-mono font-bold mt-1 ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                {fmtLkr(result.forecast.terminal_values.p50)}
              </div>
              <div className={`text-[10px] font-mono ${mutedCls}`}>
                Real: {fmtLkr(result.forecast.real_terminal_values?.p50 ?? result.forecast.terminal_values.p50)} | Inv{' '}
                {fmtLkr(result.forecast.total_contributed_lkr)}
              </div>
            </div>

            <div className={`${cardCls} shadow-sm rounded-lg p-3`}>
              <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Chance to Beat FD</div>
              <div className="text-lg font-mono font-bold mt-1">{result.forecast.prob_beat_rf_pct}%</div>
              <div className={`text-[10px] font-mono ${mutedCls}`}>
                Est. Div ~{fmtLkr(result.forecast.expected_annual_dividend_lkr)}/yr
              </div>
            </div>

            <div className={`${cardCls} shadow-sm rounded-lg p-3`}>
              <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Max Historical Drop</div>
              <div className="text-lg font-mono font-bold mt-1">
                {result.proposed_metrics.historical_max_drawdown_pct}%
              </div>
              <div className={`text-[10px] font-mono ${mutedCls}`}>
                Sharpe {result.proposed_metrics.sharpe_ratio} | Vol {result.proposed_metrics.annualized_volatility_pct}%
              </div>
            </div>
          </div>

          {result.execution_plan && (
            <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-px bg-[var(--border-hairline)]">
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Available Cash</div>
                  <div className="text-sm font-mono font-bold mt-0.5">{fmtLkr2(result.execution_plan.planned_budget_lkr)}</div>
                </div>
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Shares Cost</div>
                  <div className="text-sm font-mono font-bold mt-0.5">{fmtLkr2(result.execution_plan.gross_share_cost_lkr)}</div>
                </div>
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                    CSE Fees ({result.execution_plan.fee_rate_pct}%)
                  </div>
                  <div className="text-sm font-mono font-bold mt-0.5 text-[var(--text-secondary)]">
                    {fmtLkr2(result.execution_plan.estimated_fees_lkr)}
                  </div>
                </div>
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Total Required</div>
                  <div className="text-sm font-mono font-bold mt-0.5 text-[var(--text-primary)]">
                    {fmtLkr2(result.execution_plan.total_cash_required_lkr)}
                  </div>
                </div>
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Remaining Cash</div>
                  <div className="text-sm font-mono font-bold mt-0.5">{fmtLkr2(result.execution_plan.unallocated_cash_lkr)}</div>
                </div>
                <div className="p-3 bg-[var(--bg-card)]">
                  <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Deployment %</div>
                  <div className={`text-sm font-mono font-bold mt-0.5 ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                    {result.execution_plan.deployment_efficiency_pct.toFixed(2)}%
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            {[
              { id: 'buy_plan', label: 'Buy Plan & Costs' },
              { id: 'charts', label: 'Charts & Forecast' },
              { id: 'ai', label: 'AI Strategist' },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id as any)}
                className={`px-4 py-2 text-xs font-bold uppercase rounded-[var(--r-control)] border transition-colors ${
                  activeTab === t.id
                    ? 'bg-[var(--bg-inset)] text-[var(--text-primary)] border-[var(--border-strong)]'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-hairline)] hover:bg-[var(--bg-inset)]'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {activeTab === 'buy_plan' && result.execution_plan && (
            <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
              <div
                className={`px-4 py-3 border-b flex flex-wrap items-center justify-between gap-2 ${
                  isDark ? 'bg-[var(--bg-inset)] border-[var(--border-hairline)]' : 'bg-slate-50 border-slate-200'
                }`}
              >
                <div>
                  <h3 className="text-xs font-bold uppercase">
                    Sector-by-Sector Order Table ({result.execution_plan.total_sectors} Sectors &middot;{' '}
                    {result.execution_plan.total_buy_stocks} Stocks &middot;{' '}
                    {result.execution_plan.total_shares_to_buy.toLocaleString()} Shares)
                  </h3>
                  <p className={`text-[10px] font-mono ${mutedCls}`}>
                    Exact integer share quantities grouped by sector with{' '}
                    {result.execution_plan.include_cse_fees ? `${result.execution_plan.fee_rate_pct}% CSE fees` : '0% fee mode'}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleCopyBuyPlan}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[10px] font-bold uppercase border rounded ${
                      isDark
                        ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                        : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <Copy size={11} />
                    {copiedPlan ? 'Copied!' : 'Copy Buy Plan'}
                  </button>
                  <button
                    type="button"
                    onClick={handleExportOrderCsv}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 btn-primary text-[10px] font-bold uppercase"
                  >
                    <Download size={11} />
                    Export CSV
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs font-mono">
                  <thead
                    className={`text-[10px] uppercase border-b ${
                      isDark ? 'bg-slate-950/60 text-slate-400 border-slate-800' : 'bg-slate-50 text-slate-500 border-slate-200'
                    }`}
                  >
                    <tr>
                      <th className="px-3 py-2 text-left">Stock</th>
                      <th className="px-3 py-2 text-right">Price</th>
                      <th className="px-3 py-2 text-right">Shares to Buy</th>
                      <th className="px-3 py-2 text-right">Share Cost</th>
                      <th className="px-3 py-2 text-right">CSE Fee</th>
                      <th className="px-3 py-2 text-right">Total Cost</th>
                      <th className="px-3 py-2 text-left">Macro Impact</th>
                      <th className="px-3 py-2 text-left">Safety</th>
                      <th className="px-3 py-2 text-right">MOS%</th>
                      <th className="px-3 py-2 text-right">Div%</th>
                    </tr>
                  </thead>
                  <tbody className={`divide-y ${isDark ? 'divide-slate-800' : 'divide-slate-100'}`}>
                    {result.execution_plan.sectors.map((sec) => (
                      <Fragment key={sec.sector}>
                        <tr className={isDark ? 'bg-slate-800/80' : 'bg-slate-100/80'}>
                          <td colSpan={10} className="px-3 py-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                <span className="font-sans font-bold text-xs">{sec.sector}</span>
                                <span
                                  className={`px-1.5 py-0.5 text-[10px] font-bold border rounded ${
                                    isDark
                                      ? 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                      : 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                  }`}
                                >
                                  {sec.actual_weight_pct.toFixed(1)}% of Budget
                                </span>
                              </div>
                              <div className={`flex flex-wrap items-center gap-3 text-[11px] ${mutedCls}`}>
                                <span>{sec.stock_count} stocks</span>
                                <span className={isDark ? 'text-slate-200 font-bold' : 'text-slate-800 font-bold'}>
                                  {sec.total_shares.toLocaleString()} sh
                                </span>
                                <span>Shares: {fmtLkr2(sec.sector_share_cost_lkr)}</span>
                                <span>Fees: {fmtLkr2(sec.sector_fees_lkr)}</span>
                                <span className={`font-bold ${'text-[var(--accent-text)]'}`}>
                                  Subtotal: {fmtLkr2(sec.sector_total_cash_lkr)}
                                </span>
                              </div>
                            </div>
                          </td>
                        </tr>
                        {sec.stocks.map((st) => {
                          const alloc = allocBySym.get(st.symbol);
                          return (
                            <tr key={st.symbol} className={'hover:bg-[var(--bg-inset)]'}>
                              <td className="px-3 py-2">
                                <button
                                  type="button"
                                  onClick={() => onSelectSymbol(st.symbol)}
                                  className={`inline-flex items-center gap-1 font-bold hover:underline ${
                                    'text-[var(--accent-text)]'
                                  }`}
                                >
                                  {st.symbol}
                                  <ExternalLink size={10} />
                                </button>
                                <span className={`ml-2 text-[10px] font-sans ${mutedCls}`}>{st.name}</span>
                              </td>
                              <td className="px-3 py-2 text-right">{st.price.toFixed(2)}</td>
                              <td className="px-3 py-2 text-right">
                                <span
                                  className={`inline-block px-2 py-0.5 rounded font-bold ${
                                    isDark
                                      ? 'bg-[var(--accent-soft)] text-[var(--accent-text)] border border-[var(--accent)]/35'
                                      : 'bg-[var(--accent-soft)] text-[var(--accent-text)] border-[var(--accent)]/35'
                                  }`}
                                >
                                  {st.exact_shares.toLocaleString()}
                                </span>
                              </td>
                              <td className="px-3 py-2 text-right">{fmtLkr2(st.share_cost_lkr)}</td>
                              <td className="px-3 py-2 text-right text-[var(--text-secondary)]">
                                {fmtLkr2(st.est_fees_lkr)}
                              </td>
                              <td className={`px-3 py-2 text-right font-bold ${'text-[var(--accent-text)]'}`}>
                                {fmtLkr2(st.total_cash_lkr)}
                              </td>
                              <td className="px-3 py-2" title={st.macro_drivers || ''}>
                                <span className={`px-1.5 py-0.5 text-[9px] font-bold border rounded ${macroBadgeClass(st.macro_stance)}`}>
                                  {st.macro_stance || 'Neutral'} ({(st.macro_impact_score ?? 0) >= 0 ? '+' : ''}
                                  {(st.macro_impact_score ?? 0).toFixed(0)})
                                </span>
                              </td>
                              <td className="px-3 py-2 text-[10px]">
                                {alloc ? `${alloc.safety_grade} (${alloc.safety_score})` : '-'}
                              </td>
                              <td className="px-3 py-2 text-right">
                                {alloc ? `${alloc.mos_pct > 0 ? '+' : ''}${alloc.mos_pct}%` : '-'}
                              </td>
                              <td className="px-3 py-2 text-right">
                                {alloc ? `${alloc.div_yield_pct.toFixed(2)}%` : '-'}
                              </td>
                            </tr>
                          );
                        })}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>

              <div
                className={`px-4 py-2.5 border-t flex flex-wrap items-center justify-between gap-2 text-xs font-mono ${
                  isDark ? 'bg-slate-950 border-slate-800 text-slate-200' : 'bg-slate-900 border-slate-800 text-white'
                }`}
              >
                <span className="font-bold uppercase tracking-wide">Grand Total Reconciliation</span>
                <div className="flex flex-wrap items-center gap-4">
                  <span>Shares: {fmtLkr2(result.execution_plan.gross_share_cost_lkr)}</span>
                  <span className="text-slate-300">+ Fees: {fmtLkr2(result.execution_plan.estimated_fees_lkr)}</span>
                  <span className="font-bold text-[var(--accent-text)]">
                    = Total Cost: {fmtLkr2(result.execution_plan.total_cash_required_lkr)}
                  </span>
                  <span className="text-emerald-300">
                    + Remaining: {fmtLkr2(result.execution_plan.unallocated_cash_lkr)}
                  </span>
                  <span className="font-bold border-l border-slate-700 pl-3">
                    = Available Cash:{' '}
                    {fmtLkr2(result.execution_plan.total_cash_required_lkr + result.execution_plan.unallocated_cash_lkr)}
                  </span>
                </div>
              </div>

              {nonBuyAllocations.length > 0 && (
                <div className={`p-3 border-t ${isDark ? 'border-slate-800 bg-slate-900/50' : 'border-slate-200 bg-slate-50'}`}>
                  <div className={`text-[10px] font-bold uppercase mb-2 ${mutedCls}`}>
                    Existing Holdings Actions ({nonBuyAllocations.length})
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {nonBuyAllocations.map((row) => (
                      <div
                        key={row.symbol}
                        className={`px-2.5 py-1 text-[11px] font-mono border rounded flex items-center gap-2 ${subCardCls}`}
                      >
                        <span className="font-bold">{row.symbol}</span>
                        <span
                          className={`px-1.5 py-0.5 text-[9px] font-bold uppercase rounded ${
                            row.action === 'TRIM'
                              ? isDark
                                ? 'bg-red-950/60 text-red-300'
                                : 'bg-red-50 text-red-700'
                              : isDark
                                ? 'bg-slate-700 text-slate-200'
                                : 'bg-slate-200 text-slate-700'
                          }`}
                        >
                          {row.action}
                        </span>
                        <span>{fmtLkr(row.action_lkr)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === 'charts' && (
            <div className="space-y-4">
              <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
                <div className={`grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-px ${isDark ? 'bg-slate-800' : 'bg-slate-200'}`}>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Simulation Engine</div>
                    <div className="text-xs font-mono font-bold mt-0.5">Per-Stock Student-t (&nu;=5)</div>
                  </div>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Dividend WHT</div>
                    <div className="text-xs font-mono font-bold mt-0.5">
                      {result.forecast.dividend_wht_pct ?? 15}% ({result.forecast.reinvest_dividends ? 'DRIP ON' : 'Cash'})
                    </div>
                  </div>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>SIP &amp; Exit Fees</div>
                    <div className="text-xs font-mono font-bold mt-0.5">{result.forecast.buy_sell_fee_pct ?? 1.12}% CSE</div>
                  </div>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>
                      Real Value @ {result.forecast.expected_inflation_pct ?? 5.5}% Infl
                    </div>
                    <div className={`text-xs font-mono font-bold mt-0.5 ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                      {fmtLkr(result.forecast.real_terminal_values?.p50)}
                    </div>
                  </div>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Net Exit Value (P50)</div>
                    <div className={`text-xs font-mono font-bold mt-0.5 ${'text-[var(--accent-text)]'}`}>
                      {fmtLkr(result.forecast.net_exit_p50_lkr)}
                    </div>
                  </div>
                  <div className={`p-2.5 ${isDark ? 'bg-slate-900' : 'bg-white'}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Est. Total Fees Paid</div>
                    <div className={`text-xs font-mono font-bold mt-0.5 ${isDark ? 'text-amber-400' : 'text-amber-700'}`}>
                      {fmtLkr(result.forecast.expected_total_fees_paid_lkr)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className={`${cardCls} shadow-sm rounded-lg p-4 space-y-2`}>
                  <h3 className="text-xs font-bold uppercase flex items-center gap-1.5">
                    <BarChart3 size={13} className="text-[var(--accent-text)]" />
                    Sector Allocation (%)
                  </h3>
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={sectorChartData} layout="vertical" margin={{ left: 10, right: 20 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                        <XAxis type="number" tick={{ fontSize: 10, fill: chartTheme.axis }} />
                        <YAxis type="category" dataKey="sector" width={185} tick={{ fontSize: 10, fill: chartTheme.axis }} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: chartTheme.tooltipBg,
                            borderColor: chartTheme.tooltipBorder,
                            color: chartTheme.tooltipText,
                          }}
                        />
                        <Legend />
                        {result.current_metrics && <Bar dataKey="Current" fill="#94A3B8" />}
                        <Bar dataKey="Proposed" fill="var(--accent)" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className={`${cardCls} shadow-sm rounded-lg p-4 space-y-2`}>
                  <h3 className="text-xs font-bold uppercase">
                    Return Forecast Fan Chart (2,500 Paths)
                  </h3>
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={result.forecast.trajectory}>
                        <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                        <XAxis dataKey="year" tickFormatter={(v) => `Y${v}`} tick={{ fontSize: 10, fill: chartTheme.axis }} />
                        <YAxis tickFormatter={(v) => `${Math.round(Number(v) / 1000)}k`} tick={{ fontSize: 10, fill: chartTheme.axis }} />
                        <Tooltip
                          formatter={(val: any) => fmtLkr(Number(val))}
                          labelFormatter={(l) => `Year ${l}`}
                          contentStyle={{
                            backgroundColor: chartTheme.tooltipBg,
                            borderColor: chartTheme.tooltipBorder,
                            color: chartTheme.tooltipText,
                          }}
                        />
                        <Legend />
                        <Area type="monotone" dataKey="p90_lkr" name="Best Case (Bull)" stroke="#10B981" fill="#10B981" fillOpacity={0.18} />
                        <Area type="monotone" dataKey="p50_lkr" name="Expected (Base)" stroke="#94A3B8" fill="#94A3B8" fillOpacity={0.14} />
                        <Area type="monotone" dataKey="p10_lkr" name="Worst Case (Bear)" stroke="#EF4444" fill="#EF4444" fillOpacity={0.18} />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
                <div className={`px-4 py-2.5 border-b text-xs font-bold uppercase ${isDark ? 'bg-slate-900 border-slate-800' : 'bg-slate-50 border-slate-200'}`}>
                  Yearly Projection Breakdown
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs font-mono">
                    <thead className={`text-[10px] uppercase border-b ${isDark ? 'bg-slate-950/60 text-slate-400 border-slate-800' : 'bg-slate-50 text-slate-500 border-slate-200'}`}>
                      <tr>
                        <th className="px-3 py-2 text-left">Year</th>
                        <th className="px-3 py-2 text-right">Total Contributed</th>
                        <th className="px-3 py-2 text-right">Worst Case (Bear)</th>
                        <th className="px-3 py-2 text-right">Expected (Base)</th>
                        <th className="px-3 py-2 text-right">Best Case (Bull)</th>
                      </tr>
                    </thead>
                    <tbody className={`divide-y ${isDark ? 'divide-slate-800' : 'divide-slate-100'}`}>
                      {result.forecast.trajectory.map((pt) => (
                        <tr key={pt.month}>
                          <td className="px-3 py-2 font-bold">{pt.year === 0 ? 'Start' : `Year ${pt.year}`}</td>
                          <td className="px-3 py-2 text-right">{fmtLkr(pt.contributed_lkr)}</td>
                          <td className={`px-3 py-2 text-right ${isDark ? 'text-red-400' : 'text-red-700'}`}>{fmtLkr(pt.p10_lkr)}</td>
                          <td className={`px-3 py-2 text-right font-bold ${'text-[var(--accent-text)]'}`}>{fmtLkr(pt.p50_lkr)}</td>
                          <td className={`px-3 py-2 text-right ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>{fmtLkr(pt.p90_lkr)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {result.forecast.stock_forecasts && result.forecast.stock_forecasts.length > 0 && (
                <div className={`${cardCls} shadow-sm rounded-lg overflow-hidden`}>
                  <div
                    className={`px-4 py-2.5 border-b flex flex-wrap items-center justify-between gap-2 text-xs font-bold uppercase ${
                      isDark ? 'bg-[var(--bg-inset)] border-[var(--border-hairline)]' : 'bg-slate-50 border-slate-200'
                    }`}
                  >
                    <span>Per-Stock Projected Price &amp; Share Growth (P50 Horizon)</span>
                    <span className={`text-[10px] font-mono font-normal ${mutedCls}`}>
                      Total Net Dividends (P50): {fmtLkr(result.forecast.expected_total_net_dividends_lkr)}
                    </span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs font-mono">
                      <thead
                        className={`text-[10px] uppercase border-b ${
                          isDark ? 'bg-slate-950/60 text-slate-400 border-slate-800' : 'bg-slate-50 text-slate-500 border-slate-200'
                        }`}
                      >
                        <tr>
                          <th className="px-3 py-2 text-left">Symbol</th>
                          <th className="px-3 py-2 text-right">Current Price</th>
                          <th className="px-3 py-2 text-right">Bear (P10) Price</th>
                          <th className="px-3 py-2 text-right">Expected (P50) Price</th>
                          <th className="px-3 py-2 text-right">Bull (P90) Price</th>
                          <th className="px-3 py-2 text-right">Projected Shares (P50)</th>
                          <th className="px-3 py-2 text-right">Projected Value (P50)</th>
                          <th className="px-3 py-2 text-right">Net Dividends ({result.forecast.dividend_wht_pct ?? 15}% WHT)</th>
                        </tr>
                      </thead>
                      <tbody className={`divide-y ${isDark ? 'divide-slate-800' : 'divide-slate-100'}`}>
                        {result.forecast.stock_forecasts.map((sf) => (
                          <tr key={sf.symbol} className={'hover:bg-[var(--bg-inset)]'}>
                            <td className={`px-3 py-2 font-bold ${'text-[var(--accent-text)]'}`}>
                              <button type="button" onClick={() => onSelectSymbol(sf.symbol)} className="hover:underline">
                                {sf.symbol}
                              </button>
                            </td>
                            <td className="px-3 py-2 text-right">{sf.current_price.toFixed(2)}</td>
                            <td className={`px-3 py-2 text-right ${isDark ? 'text-red-400' : 'text-red-700'}`}>
                              {sf.p10_price.toFixed(2)}
                            </td>
                            <td className={`px-3 py-2 text-right font-bold ${'text-[var(--accent-text)]'}`}>
                              {sf.p50_price.toFixed(2)}
                            </td>
                            <td className={`px-3 py-2 text-right ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                              {sf.p90_price.toFixed(2)}
                            </td>
                            <td className="px-3 py-2 text-right font-bold">{sf.expected_final_shares_p50.toLocaleString()}</td>
                            <td className="px-3 py-2 text-right font-bold">{fmtLkr(sf.expected_final_value_p50)}</td>
                            <td className={`px-3 py-2 text-right ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                              {fmtLkr(sf.expected_dividends_net_p50)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === 'ai' && (
            <div className={`${cardCls} shadow-sm rounded-lg p-4 space-y-4`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles size={15} className="text-purple-500" />
                  <h3 className="text-xs font-bold uppercase">AI Portfolio Strategist</h3>
                </div>
                <button
                  type="button"
                  onClick={handleAiReview}
                  disabled={aiLoading}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 btn-primary text-[10px] font-bold uppercase disabled:opacity-60"
                >
                  <Sparkles size={12} />
                  {aiLoading ? 'Analyzing Strategy...' : 'Analyze with AI Strategist'}
                </button>
              </div>

              {!aiReview && (
                <p className={`text-xs ${mutedCls}`}>
                  Run an AI strategist review on your current allocation, Sri Lanka macro backdrop, risk warnings, and tranche timing.
                </p>
              )}

              {aiReview && !aiReview.available && (
                <div
                  className={`p-3 text-xs font-mono border rounded ${
                    isDark ? 'bg-amber-950/40 border-amber-800/60 text-amber-200' : 'bg-amber-50 border-amber-200 text-amber-900'
                  }`}
                >
                  {aiReview.message}
                </div>
              )}

              {aiReview?.available && aiReview.review && (
                <div className="space-y-3 text-xs">
                  <div className={`text-[10px] font-mono uppercase ${mutedCls}`}>
                    Generated by {aiReview.provider_model}
                  </div>
                  <div className={`p-3 rounded space-y-1 ${subCardCls}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Executive Summary</div>
                    <p className="leading-relaxed">{aiReview.review.executive_summary}</p>
                  </div>
                  <div className={`p-3 rounded space-y-1 ${subCardCls}`}>
                    <div className={`text-[10px] font-bold uppercase ${mutedCls}`}>Sector Rationale</div>
                    <p className="leading-relaxed">{aiReview.review.sector_rationale}</p>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div
                      className={`p-3 rounded border space-y-1.5 ${
                        isDark ? 'bg-red-950/30 border-red-800/50 text-red-200' : 'bg-red-50 border-red-200 text-red-900'
                      }`}
                    >
                      <div className={`text-[10px] font-bold uppercase ${isDark ? 'text-red-300' : 'text-red-700'}`}>
                        Risk Warnings
                      </div>
                      <ul className="space-y-1">
                        {aiReview.review.risk_warnings.map((w, i) => (
                          <li key={i} className="flex items-start gap-1.5">
                            <AlertTriangle size={12} className="shrink-0 mt-0.5" />
                            <span>{w}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div
                      className={`p-3 rounded border space-y-1.5 ${
                        isDark
                          ? 'bg-emerald-950/30 border-emerald-800/50 text-emerald-200'
                          : 'bg-emerald-50 border-emerald-200 text-emerald-900'
                      }`}
                    >
                      <div className={`text-[10px] font-bold uppercase ${isDark ? 'text-emerald-300' : 'text-emerald-700'}`}>
                        Step-by-Step Buying Tranches
                      </div>
                      <ul className="space-y-1">
                        {aiReview.review.execution_plan_tranches.map((t, i) => (
                          <li key={i} className="flex items-start gap-1.5">
                            {i === 0 ? (
                              <CheckCircle2 size={12} className="shrink-0 mt-0.5" />
                            ) : (
                              <ArrowRight size={12} className="shrink-0 mt-0.5" />
                            )}
                            <span>{t}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
