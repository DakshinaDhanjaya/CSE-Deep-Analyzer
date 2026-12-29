import { Fragment, useEffect, useState } from 'react';
import { Activity, AlertTriangle, Award, Check, ChevronDown, ChevronRight, Database, Download, ExternalLink, GitCompare, Info, PieChart, Plus, RefreshCw, Search, ShieldAlert, Sparkles, X } from 'lucide-react';
import type { ScreenerRow } from '../types.js';
import DisclaimerBanner from './DisclaimerBanner.js';
import CompanySearchInput from './CompanySearchInput.js';
import DataSyncHubModal from './DataSyncHubModal.js';
import { MacroReferenceModal, type MacroReferenceTarget } from './MacroReferenceModal.js';
import { DualConvictionBadges, QuantInsightsStrip } from './QuantInsights.js';
import { extractScoreDrivers } from '../lib/quantInsights.js';
import { formatExactLkr } from '../lib/metricGlossary.js';
import { AuditDrawer, MetricLabel } from './ui/MetricHelp.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { actionTagClass, stageTagClass } from '../lib/utils.js';
import {
  getMacroBadgeVariant,
  getRatingBadgeVariant,
  getSafetyBadgeVariant,
  getTechBadgeVariant,
  KpiCard,
  PageHeader,
  PageShell,
  StatusBadge,
} from './ui/PagePrimitives.js';

interface RecommendationsPageProps {
  onSelectSymbol: (
    symbol: string,
    tab?: 'overview' | 'signal' | 'technical' | 'financials' | 'ingest' | 'valuation'
  ) => void;
  onOpenOptimizer?: () => void;
}

export default function RecommendationsPage({ onSelectSymbol, onOpenOptimizer }: RecommendationsPageProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [items, setItems] = useState<ScreenerRow[]>([]);
  const [sectors, setSectors] = useState<string[]>([]);
  const [macroContext, setMacroContext] = useState<{
    regime_label?: string;
    overall_macro_score?: number;
    as_of_date?: string;
    source?: string;
    macro_regime_version?: string;
    macro_coverage?: number;
    top10_macro?: {
      overall_score: number;
      base_score: number;
      coverage: number;
      low_confidence: boolean;
    };
    interactions?: Record<
      string,
      { active: boolean; label: string; intensity: number; sectors: string[] }
    >;
    sector_macro_impacts?: Array<{
      sector: string;
      macro_impact_score: number;
      macro_stance: string;
    }>;
    calibration_meta?: {
      calibration_version?: string;
      shrinkage_alpha?: number;
      mode?: string;
      status?: string;
      n_periods?: number;
    };
    stale_macro_rows_count?: number;
  } | null>(null);
  const [applySlMacro, setApplySlMacro] = useState(true);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [syncingTv, setSyncingTv] = useState(false);
  const [qualStatus, setQualStatus] = useState<any>(null);
  const [scanningQual, setScanningQual] = useState(false);
  const [staleActionBySymbol, setStaleActionBySymbol] = useState<
    Record<string, { status: 'running' | 'done' | 'warning' | 'error'; message: string }>
  >({});
  const [error, setError] = useState<string | null>(null);

  const [rating, setRating] = useState('ALL');
  const [sector, setSector] = useState('ALL');
  const [safetyFilter, setSafetyFilter] = useState<'ALL' | 'Safe' | 'SafeModerate' | 'HideHighRisk'>('ALL');
  const [minScore, setMinScore] = useState('');
  const [hideIlliquid, setHideIlliquid] = useState(false);
  const [hideLowConfidence, setHideLowConfidence] = useState(false);
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState('actionable');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [viewMode, setViewMode] = useState<'screener' | 'fundamentals'>('screener');
  const [screenerTableMode, setScreenerTableMode] = useState<'overview' | 'fundamentals' | 'trader'>(() => {
    try {
      const saved = localStorage.getItem('cse_screener_view_mode');
      if (saved === 'fundamentals' || saved === 'trader') return saved;
      return 'overview';
    } catch {
      return 'overview';
    }
  });
  const [activePreset, setActivePreset] = useState<
    'all' | 'safe_buys' | 'undervalued_safe' | 'high_quality_moats' | 'banks_finance' | 'red_flagged'
  >('all');
  const [activePlaybook, setActivePlaybook] = useState<
    'ALL' | 'BUY_NOW' | 'Buffett Moat' | 'Minervini Leader' | 'Lynch GARP' | 'Dividend Fortress' | 'SMART_ACCUM'
  >('ALL');
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null);
  const [showDisclaimer, setShowDisclaimer] = useState(false);
  const [syncHubOpen, setSyncHubOpen] = useState(false);
  const [compareTray, setCompareTray] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [drawerMetricFilter, setDrawerMetricFilter] = useState('');
  const [showAllSectors, setShowAllSectors] = useState(false);
  const [macroRefTarget, setMacroRefTarget] = useState<MacroReferenceTarget | null>(null);

  const toggleCompare = (sym: string) => {
    setCompareTray((prev) => {
      if (prev.includes(sym)) return prev.filter((s) => s !== sym);
      if (prev.length >= 4) return prev;
      return [...prev, sym];
    });
  };

  const setTableViewMode = (mode: 'overview' | 'fundamentals' | 'trader') => {
    setScreenerTableMode(mode);
    try {
      localStorage.setItem('cse_screener_view_mode', mode);
    } catch {
    }
  };
  const [fundamentals, setFundamentals] = useState<any[]>([]);
  const [reconciliation, setReconciliation] = useState<any>(null);
  const [pipelineLoading, setPipelineLoading] = useState(false);

  const fetchScreener = async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (applySlMacro && rating !== 'ALL') params.set('rating', rating);
      if (sector !== 'ALL') params.set('sector', sector);
      if (applySlMacro && minScore.trim() !== '') params.set('minScore', minScore.trim());
      if (hideIlliquid) params.set('hideIlliquid', 'true');
      if (hideLowConfidence) params.set('hideLowConfidence', 'true');
      if (search.trim()) params.set('search', search.trim());
      params.set('sortBy', sortBy);
      params.set('sortDir', sortDir);

      const res = await fetch(`/api/screener?${params.toString()}`);
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to load screener');
      setItems(Array.isArray(data.items) ? data.items : []);
      setSectors(Array.isArray(data.sectors) ? data.sectors : []);
      if (data.macro_context) setMacroContext(data.macro_context);
    } catch (err: any) {
      setError(err.message || 'Failed to load recommendations');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchScreener();
    fetch('/api/pipelines/reconciliation')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setReconciliation(d))
      .catch(() => null);
  }, [rating, sector, minScore, hideIlliquid, hideLowConfidence, sortBy, sortDir, applySlMacro]);

  useEffect(() => {
    if (viewMode === 'screener') return;
    setPipelineLoading(true);
    const url = `/api/pipelines/fundamentals${search.trim() ? `?search=${encodeURIComponent(search.trim())}` : ''}`;
    fetch(url)
      .then((r) => r.json())
      .then((d) => {
        setFundamentals(Array.isArray(d.items) ? d.items : []);
      })
      .catch(() => null)
      .finally(() => setPipelineLoading(false));
  }, [viewMode]);

  useEffect(() => {
    fetch('/api/qualitative/status')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setQualStatus(d))
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (!qualStatus?.running) return;
    const t = setInterval(async () => {
      try {
        const res = await fetch('/api/qualitative/status');
        if (res.ok) {
          const d = await res.json();
          setQualStatus(d);
          if (!d.running) fetchScreener();
        }
      } catch {
      }
    }, 2500);
    return () => clearInterval(t);
  }, [qualStatus?.running]);

  const handleSyncAndRecompute = async () => {
    setSyncing(true);
    setError(null);
    try {
      const res = await fetch('/api/screener/sync', { method: 'POST' });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Sync failed');
      await fetchScreener();
      fetch('/api/pipelines/reconciliation')
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setReconciliation(d))
        .catch(() => null);
    } catch (err: any) {
      setError(err.message || 'Failed to sync universe');
    } finally {
      setSyncing(false);
    }
  };

  const handleSyncTv = async () => {
    setSyncingTv(true);
    setError(null);
    try {
      const res = await fetch('/api/pipelines/sync-tradingview', { method: 'POST' });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'TradingView sync failed');
      await fetchScreener();
      fetch('/api/pipelines/reconciliation')
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setReconciliation(d))
        .catch(() => null);
      fetch(`/api/pipelines/fundamentals${search.trim() ? `?search=${encodeURIComponent(search.trim())}` : ''}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d && Array.isArray(d.items)) setFundamentals(d.items);
        })
        .catch(() => null);
    } catch (err: any) {
      setError(err.message || 'Failed to sync TradingView ratios');
    } finally {
      setSyncingTv(false);
    }
  };

  const handleFetchExtractSymbol = async (symbol: string) => {
    setStaleActionBySymbol((prev) => ({
      ...prev,
      [symbol]: { status: 'running', message: 'Downloading & extracting...' },
    }));
    try {
      const res = await fetch('/api/downloader/fetch-extract-symbol', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol }),
      });
      const data = await res.json();
      if (!res.ok || data?.ok === false || data?.error) {
        throw new Error(data?.detail || data?.error || 'Failed to update filing');
      }
      await fetchScreener();
      const verifiedCount = Number(data?.verified_count ?? data?.auto_verified ?? 0);
      const reviewCount = Number(data?.review_count ?? data?.needs_review ?? 0);
      const isVerifiedComplete =
        Boolean(data?.extraction_complete) || (verifiedCount > 0 && reviewCount === 0);
      setStaleActionBySymbol((prev) => ({
        ...prev,
        [symbol]: {
          status: isVerifiedComplete ? 'done' : 'warning',
          message: data?.message || (isVerifiedComplete ? 'Verified & updated' : 'Needs manual review'),
        },
      }));
      fetch('/api/pipelines/reconciliation')
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setReconciliation(d))
        .catch(() => null);
    } catch (err: any) {
      setStaleActionBySymbol((prev) => ({
        ...prev,
        [symbol]: { status: 'error', message: err?.message || 'Update failed' },
      }));
    }
  };

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(col);
      setSortDir('desc');
    }
  };

  const isMacroRatingNote = (n?: string | null) => {
    if (!n) return false;
    const low = n.toLowerCase();
    return low.includes('macro headwind') || low.includes('high downside risk') || low.includes('macro downside');
  };

  const getDisplayedItems = (): ScreenerRow[] => {
    const ratingRankMap: Record<string, number> = {
      'Strong Buy': 5,
      Buy: 4,
      Hold: 3,
      Sell: 2,
      'Strong Sell': 1,
      'Insufficient data': 0,
    };
    const effective = applySlMacro
      ? items
      : items
          .map((r) => {
            const rawNote = r.rating_note || r.rating_cap_reason;
            const cleanNote = isMacroRatingNote(rawNote) ? null : rawNote;
            return {
              ...r,
              composite: r.base_composite ?? r.composite,
              rating: (r.base_rating as ScreenerRow['rating']) || r.rating,
              rating_note: cleanNote,
              rating_cap_reason: isMacroRatingNote(r.rating_cap_reason) ? null : r.rating_cap_reason,
            };
          })
          .sort((a, b) => {
            const dir = sortDir === 'asc' ? 1 : -1;
            const cDiff = (a.composite ?? -1) - (b.composite ?? -1);
            if (sortBy === 'actionable') {
              const rDiff = (ratingRankMap[a.rating] ?? 0) - (ratingRankMap[b.rating] ?? 0);
              if (rDiff !== 0) return rDiff * dir;
              const iDiff = (a.investor_conviction_score ?? -1) - (b.investor_conviction_score ?? -1);
              if (iDiff !== 0) return iDiff * dir;
              return cDiff * dir;
            }
            if (sortBy === 'investor_conviction') {
              const iDiff = (a.investor_conviction_score ?? -1) - (b.investor_conviction_score ?? -1);
              return (iDiff !== 0 ? iDiff : cDiff) * dir;
            }
            if (sortBy === 'trader_setup') {
              const tDiff = (a.trader_setup_score ?? -1) - (b.trader_setup_score ?? -1);
              return (tDiff !== 0 ? tDiff : cDiff) * dir;
            }
            if (sortBy === 'composite') {
              return cDiff * dir;
            }
            return cDiff * dir;
          });
    const minScoreNum = minScore.trim() !== '' ? Number(minScore.trim()) : null;
    return effective.filter((r) => {
      if (!applySlMacro) {
        if (rating === 'Technical only' && !r.technical_only) return false;
        if (rating !== 'ALL' && rating !== 'Technical only' && r.rating !== rating) return false;
        if (minScoreNum != null && Number.isFinite(minScoreNum) && (r.composite ?? -1) < minScoreNum) return false;
      }
      if (safetyFilter === 'Safe' && r.safety_grade !== 'Safe') return false;
      if (
        safetyFilter === 'SafeModerate' &&
        r.safety_grade !== 'Safe' &&
        r.safety_grade !== 'Moderate'
      ) {
        return false;
      }
      if (safetyFilter === 'HideHighRisk' && r.safety_grade === 'High Risk') return false;
      if (activePreset === 'safe_buys') {
        return (r.rating === 'Strong Buy' || r.rating === 'Buy') && r.safety_grade === 'Safe';
      }
      if (activePreset === 'undervalued_safe') {
        const safeOk = r.safety_grade === 'Safe' || r.safety_grade === 'Moderate';
        const peEff = r.pe ?? r.tv_pe_ttm;
        const pbEff = r.pb ?? r.tv_pb_fq;
        const valOk =
          (r.margin_of_safety_pct != null && r.margin_of_safety_pct > 0) ||
          (peEff != null && peEff > 0 && peEff < 8) ||
          (pbEff != null && pbEff > 0 && pbEff < 1);
        return safeOk && valOk;
      }
      if (activePreset === 'high_quality_moats') {
        const roeEff = r.roe ?? r.tv_roe;
        return (
          r.safety_grade === 'Safe' &&
          ((r.roic != null && r.roic >= 15) || (roeEff != null && roeEff >= 15))
        );
      }
      if (activePreset === 'banks_finance') {
        const sec = (r.sector || '').toLowerCase();
        return sec.includes('bank') || sec.includes('diversified financial');
      }
      if (activePreset === 'red_flagged') {
        if (
          !(
            r.safety_grade === 'Caution' ||
            r.safety_grade === 'High Risk' ||
            (r.red_flags != null && r.red_flags.length > 0)
          )
        ) {
          return false;
        }
      }
      if (activePlaybook === 'BUY_NOW') {
        return r.action_status === 'BUY NOW (Aligned)';
      }
      if (activePlaybook === 'SMART_ACCUM') {
        return r.smart_money_signal === 'Accumulation';
      }
      if (activePlaybook !== 'ALL') {
        return (r.playbooks ?? []).includes(activePlaybook);
      }
      return true;
    });
  };

  const exportCsv = () => {
    const headers = [
      'Symbol',
      'Name',
      'Sector',
      'DataSource',
      'Price',
      'Rating',
      'RatingNote',
      'Confidence',
      'Safety',
      'Composite',
      'Valuation',
      'Quality',
      'Growth',
      'Momentum',
      'Liquidity',
      'LiquidityPenalty',
      'TechSignal',
      'MacroImpact',
      'MacroStance',
      'FairValue',
      'MOS_Pct',
      'P/E',
      'P/B',
      'DividendYieldPct',
      'ROE_Pct',
      'DebtToEquity',
      'FCFYieldPct',
      'Illiquid',
      'ActionStatus',
      'Playbooks',
      'RSRating',
      'RSvsASPI63d',
      'RVOL20d',
      'AccumRatio10d',
      'SmartMoneySignal',
      'MarketStage',
      'PctFrom52WHigh',
      'StopLoss',
      'TargetPrice',
      'NetRRRatio',
    ];
    const exportSource = getDisplayedItems();
    const rows = exportSource.map((r) => [
      r.symbol,
      `"${(r.name || '').replace(/"/g, '""')}"`,
      `"${(r.sector || '').replace(/"/g, '""')}"`,
      r.data_source ?? (r.rating_eligible ? 'db' : 'none'),
      r.price ?? '',
      r.rating,
      `"${((r.rating_note ?? r.rating_cap_reason) || '').replace(/"/g, '""')}"`,
      r.confidence,
      r.safety_grade ?? '',
      r.composite ?? '',
      r.pillars?.valuation?.score ?? '',
      r.pillars?.quality?.score ?? '',
      r.pillars?.growth?.score ?? '',
      r.pillars?.momentum?.score ?? '',
      r.pillars?.liquidity?.score ?? '',
      r.liquidity_penalty ?? 0,
      r.tech_signal ?? '',
      r.macro_impact_score ?? '',
      r.macro_stance ?? '',
      r.fair_value ?? '',
      r.margin_of_safety_pct ?? '',
      r.pe ?? '',
      r.pb ?? '',
      r.dividend_yield ?? '',
      r.roe ?? '',
      r.debt_equity ?? '',
      r.fcf_yield ?? '',
      r.illiquid ? 'Yes' : 'No',
      `"${(r.action_status ?? '').replace(/"/g, '""')}"`,
      `"${(r.playbooks ?? []).join('; ').replace(/"/g, '""')}"`,
      r.rs_rating ?? '',
      r.rs_vs_aspi_63d_pct ?? '',
      r.rvol_20d ?? '',
      r.accum_ratio_10d ?? '',
      r.smart_money_signal ?? '',
      `"${(r.market_stage ?? '').replace(/"/g, '""')}"`,
      r.pct_from_52w_high ?? '',
      r.stop_loss ?? '',
      r.target_price ?? '',
      r.net_rr_ratio ?? '',
    ]);
    const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `cse-recommendations-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const techTagClass = (tag: string) => {
    if (tag === 'GC' || tag === 'OS' || tag === 'BB_BREAK') return getBadgeClass('emerald', t.isDark);
    if (tag === 'OB') return getBadgeClass('red', t.isDark);
    return getBadgeClass('amber', t.isDark);
  };

  const formatTechTooltip = (r: ScreenerRow) => {
    const tb = r.tech_breakdown;
    if (!tb) return r.momentum_label ? `Momentum: ${r.momentum_label}` : 'No technical data';
    return [
      `Tech Score: ${r.tech_score != null ? (r.tech_score > 0 ? `+${r.tech_score}` : r.tech_score) : '-'} (${r.tech_signal || '-'})`,
      `Trend: ${tb.trend.status} (${tb.trend.score ?? '-'}) | Mom: ${tb.momentum.status} (${tb.momentum.score ?? '-'})`,
      `Volat: ${tb.volatility.status} (${tb.volatility.score ?? '-'}) | Vol: ${tb.volume.status} (${tb.volume.score ?? '-'})`,
      `RSI(14): ${tb.rsi_14 ?? '-'} | MACD Hist: ${tb.macd_hist ?? '-'}`,
      `EMA 50/200: ${tb.ema_50 ?? '-'} / ${tb.ema_200 ?? '-'} | ATR%: ${tb.atr_pct != null ? `${tb.atr_pct}%` : '-'}`,
      tb.as_of_date ? `As of ${tb.as_of_date}` : '',
    ]
      .filter(Boolean)
      .join('\n');
  };

  return (
    <PageShell>
      <PageHeader
        icon={<Award size={18} className="text-blue-500" />}
        title="Recommendations Screener"
        subtitle="5-Pillar Quantitative CSE Screener, Safety Calibration & Sri Lanka Macro Overlay"
        actions={
          <>
            {macroContext?.regime_label && (() => {
              const effMacro = macroContext.top10_macro?.overall_score ?? macroContext.overall_macro_score ?? 0;
              const covPct =
                macroContext.top10_macro?.coverage != null
                  ? Math.round(macroContext.top10_macro.coverage * 100)
                  : macroContext.macro_coverage != null
                    ? Math.round(macroContext.macro_coverage * 100)
                    : null;
              const missingCats = Array.isArray(macroContext.top10_macro?.categories)
                ? macroContext.top10_macro.categories
                    .filter((c: any) => c?.status === 'missing')
                    .map((c: any) => String(c.key || '').replace(/_/g, ' '))
                    .filter(Boolean)
                : [];
              const missingNote = missingCats.length > 0 ? ` | Missing: ${missingCats.join(', ')}` : '';
              return (
                <StatusBadge
                  variant={effMacro >= 10 ? 'emerald' : effMacro <= -10 ? 'rose' : 'slate'}
                  title={`Active SL Macro Regime (${macroContext.macro_regime_version || 'top10_v2_calibrated'} | ${macroContext.as_of_date || ''} | ${macroContext.source || ''})${missingNote}`}
                >
                  SL Macro: {macroContext.regime_label} ({effMacro >= 0 ? '+' : ''}
                  {effMacro}
                  {covPct != null ? ` · Cov ${covPct}%${covPct < 80 ? ' (Partial)' : ''}` : ''})
                </StatusBadge>
              );
            })()}
            <button
              type="button"
              onClick={() => setShowDisclaimer((v) => !v)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-[11px] font-mono btn-secondary whitespace-nowrap"
              title="View research disclaimer & model notes"
            >
              <Info size={12} />
              <span>Model Notes {showDisclaimer ? '▲' : '▼'}</span>
            </button>
            <button
              type="button"
              onClick={() => setSyncHubOpen(true)}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-[11px] uppercase tracking-wider ${
                qualStatus?.running ? t.aiBtn : t.secondaryBtn
              }`}
              title="Open unified Data & Sync Hub (TV Ratios, Macro, Qualitative AI, Mute, Auto-Refresh & Verified Quick Sync)"
            >
              <Database size={13} className={qualStatus?.running ? 'animate-pulse' : ''} />
              <span>
                {qualStatus?.running
                  ? `Hub (${qualStatus.processed}/${qualStatus.total || 25})`
                  : 'Data & Sync Hub'}
              </span>
            </button>
            <button
              type="button"
              onClick={exportCsv}
              disabled={items.length === 0}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-[11px] uppercase tracking-wider disabled:opacity-50 ${t.secondaryBtn}`}
            >
              <Download size={13} />
              Export CSV
            </button>
            <button
              type="button"
              onClick={handleSyncAndRecompute}
              disabled={syncing || syncingTv}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-[11px] uppercase tracking-wider disabled:opacity-50 ${t.primaryBtn}`}
            >
              <RefreshCw size={13} className={syncing ? 'animate-spin' : ''} />
              {syncing ? 'Syncing Prices...' : 'Sync & Recompute'}
            </button>
          </>
        }
      />

      {showDisclaimer && <DisclaimerBanner />}

      {error && (
        <div className={`p-3 border rounded-xl text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
          {error}
        </div>
      )}

      {reconciliation && (
        <div className={`${t.card} px-4 py-2.5 flex flex-wrap items-center gap-x-5 gap-y-1 text-[11px] font-mono ${t.muted}`}>
          <span>Prices: <strong className={t.heading}>{reconciliation.companies_with_prices}/{reconciliation.companies_total}</strong> ({reconciliation.companies_missing_prices} missing, latest {reconciliation.latest_price_date || '-'})</span>
          <span>Reports: <strong className={t.heading}>{reconciliation.reports_auto_verified}</strong> verified / <strong className={isDark ? 'text-amber-400' : 'text-amber-700'}>{reconciliation.reports_needs_review}</strong> needs_review</span>
          <span>Signals: <strong className={t.heading}>{Number(reconciliation.technical_signals_count).toLocaleString()}</strong> (latest {reconciliation.latest_signal_date || '-'})</span>
          <span>TV+CSE Merged: <strong className={t.heading}>{reconciliation.merged_fundamentals_count}</strong> ({reconciliation.price_discrepancies_count} &gt;2% price diffs)</span>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {(
          [
            { id: 'screener', label: 'Quantitative Screener' },
            { id: 'fundamentals', label: 'CSE + TradingView Ratios' },
          ] as const
        ).map((tab) => (
          <button
            type="button"
            key={tab.id}
            onClick={() => setViewMode(tab.id)}
            className={`px-3.5 py-1.5 text-[11px] uppercase tracking-wider ${
              viewMode === tab.id ? t.tabActive : t.tabInactive
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {viewMode === 'fundamentals' && (
        <div className={`${t.card} overflow-x-auto`}>
          <table className="w-full text-left border-collapse">
            <thead className={`${t.tableHeader} text-[10px] font-bold uppercase`}>
              <tr>
                <th className="px-3 py-2.5">Symbol</th>
                <th className="px-3 py-2.5">Name</th>
                <th className="px-3 py-2.5 text-right">Market Cap</th>
                <th className="px-3 py-2.5 text-right">Beta</th>
                <th className="px-3 py-2.5 text-right">52W H / L</th>
                <th className="px-3 py-2.5 text-right">DB Price</th>
                <th className="px-3 py-2.5 text-right">TV Close</th>
                <th className="px-3 py-2.5 text-right">Diff %</th>
                <th className="px-3 py-2.5 text-right">TV P/E</th>
                <th className="px-3 py-2.5 text-right">TV P/B</th>
                <th className="px-3 py-2.5 text-right">TV ROE %</th>
                <th className="px-3 py-2.5 text-right">TV D/E</th>
                <th className="px-3 py-2.5 text-right">TV Div %</th>
                <th className="px-3 py-2.5 text-center">DB Rating</th>
              </tr>
            </thead>
            <tbody className={`divide-y ${t.divider} text-[11px] font-mono tabular-nums`}>
              {pipelineLoading ? (
                <tr><td colSpan={14} className={`px-4 py-8 text-center ${t.muted}`}>Loading merged fundamentals...</td></tr>
              ) : fundamentals.length === 0 ? (
                <tr><td colSpan={14} className={`px-4 py-8 text-center ${t.muted}`}>No merged rows saved yet.</td></tr>
              ) : (
                fundamentals.map((f) => (
                  <tr key={f.std_symbol} className={`${t.tableRowHover} cursor-pointer`} onClick={() => onSelectSymbol(f.cse_symbol)}>
                    <td className="px-3 py-2 font-bold text-blue-500">{f.cse_symbol}</td>
                    <td className="px-3 py-2 max-w-[200px] truncate">{f.cse_name || f.tv_name || '-'}</td>
                    <td className="px-3 py-2 text-right">{f.market_cap != null ? Number(f.market_cap).toLocaleString() : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.beta != null ? Number(f.beta).toFixed(2) : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.week_52_high != null && f.week_52_low != null ? `${f.week_52_high} / ${f.week_52_low}` : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.db_price != null ? Number(f.db_price).toFixed(2) : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.tv_close != null ? Number(f.tv_close).toFixed(2) : '-'}</td>
                    <td className={`px-3 py-2 text-right ${f.price_diff_pct != null && Math.abs(f.price_diff_pct) > 2 ? (isDark ? 'text-amber-400 font-bold' : 'text-amber-700 font-bold') : ''}`}>
                      {f.price_diff_pct != null ? `${f.price_diff_pct > 0 ? '+' : ''}${f.price_diff_pct}%` : '-'}
                    </td>
                    <td className="px-3 py-2 text-right">{f.price_earnings_ttm != null ? `${Number(f.price_earnings_ttm).toFixed(2)}x` : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.price_book_fq != null ? `${Number(f.price_book_fq).toFixed(2)}x` : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.return_on_equity != null ? `${Number(f.return_on_equity).toFixed(1)}%` : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.debt_to_equity != null ? Number(f.debt_to_equity).toFixed(2) : '-'}</td>
                    <td className="px-3 py-2 text-right">{f.dividends_yield != null ? `${Number(f.dividends_yield).toFixed(2)}%` : '-'}</td>
                    <td className="px-3 py-2 text-center text-[10px]">
                      {f.db_rating ? <StatusBadge variant={getRatingBadgeVariant(f.db_rating)}>{f.db_rating}</StatusBadge> : '-'}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {viewMode === 'screener' && (
      <>

      <div className={`${t.card} p-3.5 space-y-3`}>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3 items-end">
          <div className="sm:col-span-2 lg:col-span-4 min-w-0">
            <label className={`block mb-1 ${t.microLabel}`}>Search</label>
            <CompanySearchInput
              mode="filter"
              value={search}
              onChange={setSearch}
              onSelect={(sym) => {
                setSearch(sym);
              }}
              onSubmit={() => fetchScreener()}
              placeholder="Symbol, name, sector..."
              inputClassName={`py-1.5 ${t.input}`}
            />
          </div>

          <div className="lg:col-span-2 min-w-[125px]">
            <label className={`block mb-1 ${t.microLabel}`}>Rating</label>
            <select
              value={rating}
              onChange={(e) => setRating(e.target.value)}
              className={`w-full px-2 py-1.5 text-xs font-mono truncate ${t.input}`}
            >
              <option value="ALL">All Ratings</option>
              <option value="Strong Buy">Strong Buy</option>
              <option value="Buy">Buy</option>
              <option value="Hold">Hold</option>
              <option value="Sell">Sell</option>
              <option value="Strong Sell">Strong Sell</option>
              <option value="Technical only">Technical only (No Rating)</option>
              <option value="Insufficient data">Insufficient data</option>
            </select>
          </div>

          <div className="lg:col-span-2 min-w-[125px]">
            <label className={`block mb-1 ${t.microLabel}`}>Safety</label>
            <select
              value={safetyFilter}
              onChange={(e) => setSafetyFilter(e.target.value as any)}
              className={`w-full px-2 py-1.5 text-xs font-mono truncate ${t.input}`}
            >
              <option value="ALL">All Safety</option>
              <option value="Safe">Safe Only</option>
              <option value="SafeModerate">Safe &amp; Moderate</option>
              <option value="HideHighRisk">Hide High Risk</option>
            </select>
          </div>

          <div className="lg:col-span-3 min-w-[140px]">
            <label className={`block mb-1 ${t.microLabel}`}>Sector</label>
            <select
              value={sector}
              onChange={(e) => setSector(e.target.value)}
              className={`w-full px-2 py-1.5 text-xs font-mono truncate ${t.input}`}
            >
              <option value="ALL">All Sectors</option>
              {sectors.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-1 min-w-[84px]">
            <label className={`block mb-1 ${t.microLabel}`}>Min Score</label>
            <input
              type="number"
              min={0}
              max={100}
              value={minScore}
              onChange={(e) => setMinScore(e.target.value)}
              placeholder="0"
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            />
          </div>
        </div>

        <div className={`flex flex-wrap items-center justify-between gap-3 pt-3 border-t ${isDark ? 'border-white/10' : 'border-slate-200'}`}>
          <div className={`flex flex-wrap items-center gap-4 text-[10px] font-bold uppercase ${t.muted}`}>
            <label className="inline-flex items-center gap-2 whitespace-nowrap cursor-pointer">
              <input
                type="checkbox"
                checked={hideIlliquid}
                onChange={(e) => setHideIlliquid(e.target.checked)}
              />
              Hide Illiquid
            </label>
            <label className="inline-flex items-center gap-2 whitespace-nowrap cursor-pointer">
              <input
                type="checkbox"
                checked={hideLowConfidence}
                onChange={(e) => setHideLowConfidence(e.target.checked)}
              />
              Hide Low Confidence
            </label>
            <label
              className="inline-flex items-center gap-2 whitespace-nowrap cursor-pointer"
              title="Toggle between final macro-adjusted (Composite / Rating) and pre-macro (Base Composite / Base Rating)"
            >
              <input
                type="checkbox"
                checked={applySlMacro}
                onChange={(e) => setApplySlMacro(e.target.checked)}
              />
              Apply SL Macro
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <div className="inline-flex items-center gap-2">
              <span className={`${t.microLabel} whitespace-nowrap`}>Rank Mode</span>
              <div className="inline-flex gap-1 text-[10px] font-bold uppercase">
                <button
                  type="button"
                  onClick={() => {
                    setSortBy('actionable');
                    setSortDir('desc');
                  }}
                  className={`py-1 px-2.5 whitespace-nowrap ${
                    sortBy === 'actionable' ? t.tabActive : t.tabInactive
                  }`}
                >
                  Actionable First
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSortBy('composite');
                    setSortDir('desc');
                  }}
                  className={`py-1 px-2.5 whitespace-nowrap ${
                    sortBy === 'composite' ? t.tabActive : t.tabInactive
                  }`}
                >
                  Score Only
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSortBy('investor_conviction');
                    setSortDir('desc');
                  }}
                  className={`py-1 px-2.5 whitespace-nowrap ${
                    sortBy === 'investor_conviction' ? t.tabActive : t.tabInactive
                  }`}
                >
                  Investor Conviction
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSortBy('trader_setup');
                    setSortDir('desc');
                  }}
                  className={`py-1 px-2.5 whitespace-nowrap ${
                    sortBy === 'trader_setup' ? t.tabActive : t.tabInactive
                  }`}
                >
                  Trader Setup
                </button>
              </div>
            </div>

            <div className="inline-flex items-center gap-2">
              <span className={`${t.microLabel} whitespace-nowrap`}>View</span>
              <div className="inline-flex gap-1 text-[10px] font-bold uppercase">
                {(
                  [
                    { id: 'overview', label: 'Overview' },
                    { id: 'fundamentals', label: 'Fundamentals' },
                    { id: 'trader', label: 'Trader' },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setTableViewMode(m.id)}
                    className={`py-1 px-2.5 whitespace-nowrap ${
                      screenerTableMode === m.id ? t.tabActive : t.tabInactive
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {(() => {
        const displayedItems = getDisplayedItems();
        const colSpanCount = screenerTableMode === 'overview' ? 9 : screenerTableMode === 'fundamentals' ? 9 : 9;
        const fmtCompactLkr = (val?: number | null) => {
          if (val == null || !Number.isFinite(val)) return '—';
          const abs = Math.abs(val);
          const sign = val < 0 ? '-' : '';
          if (abs >= 1e12) return `${sign}Rs ${(abs / 1e12).toFixed(2)}T`;
          if (abs >= 1e9) return `${sign}Rs ${(abs / 1e9).toFixed(2)}B`;
          if (abs >= 1e6) return `${sign}Rs ${(abs / 1e6).toFixed(2)}M`;
          if (abs >= 1e3) return `${sign}Rs ${(abs / 1e3).toFixed(1)}K`;
          return `${sign}Rs ${abs.toFixed(0)}`;
        };
        const qualRiskVariant = (lvl?: string | null) => {
          const low = String(lvl || '').toLowerCase();
          if (low === 'clean' || low === 'low') return 'emerald' as const;
          if (low === 'watch' || low === 'moderate' || low === 'medium') return 'amber' as const;
          if (low === 'high' || low === 'critical' || low === 'red') return 'rose' as const;
          return 'slate' as const;
        };
        const thCls = `text-[10px] font-semibold uppercase tracking-wider py-2.5 px-2.5 ${
          isDark ? 'text-slate-400' : 'text-slate-500'
        }`;
        const tdCls = 'px-2.5 py-2.5 align-middle';
        const pillCls = 'inline-flex items-center px-1.5 py-0.5 text-[10px] font-semibold leading-none rounded';
        const colWidths =
          screenerTableMode === 'fundamentals'
            ? ['20%', '9%', '12%', '11%', '11%', '8%', '9%', '9%', '11%']
            : screenerTableMode === 'trader'
              ? ['19%', '8%', '13%', '13%', '9%', '11%', '9%', '10%', '8%']
              : ['18%', '11%', '12%', '11%', '16%', '11%', '9%', '6%', '6%'];
        const formatTimingShort = (st?: string | null) => {
          if (!st) return { label: '-', variant: 'slate' as const };
          if (st === 'BUY NOW (Aligned)') return { label: 'BUY NOW', variant: 'emerald' as const };
          if (st === 'ACCUMULATE (Value Dip)') return { label: 'ACCUMULATE', variant: 'blue' as const };
          if (st === 'WAIT FOR BREAKOUT') return { label: 'WAIT', variant: 'amber' as const };
          if (st === 'TRADER MOMENTUM') return { label: 'MOMENTUM', variant: 'purple' as const };
          if (st === 'AVOID / EXIT') return { label: 'AVOID', variant: 'rose' as const };
          return { label: 'WATCH', variant: 'slate' as const };
        };
        const formatSafetyShort = (grade?: string | null) => {
          if (grade === 'Safe') return 'Safe';
          if (grade === 'Moderate') return 'Mod';
          if (grade === 'Caution') return 'Caution';
          if (grade === 'High Risk') return 'Risk';
          return '-';
        };
        const formatPlaybookShort = (pb: string) => {
          if (pb === 'Buffett Moat') return 'Buffett';
          if (pb === 'Minervini Leader') return 'Minervini';
          if (pb === 'Lynch GARP') return 'GARP';
          if (pb === 'Dividend Fortress') return 'Div';
          return pb;
        };
        const formatMacroShort = (stance?: string | null) => {
          if (!stance) return 'Neut';
          if (stance.includes('Tailwind')) return 'Tail';
          if (stance.includes('Headwind')) return 'Head';
          return 'Neut';
        };
        const renderCompanyCell = (r: ScreenerRow, isExpanded: boolean) => {
          const confChar = r.confidence === 'High' ? 'H' : r.confidence === 'Medium' ? 'M' : 'L';
          const confVariant = r.confidence === 'High' ? 'emerald' : r.confidence === 'Medium' ? 'blue' : 'slate';
          return (
            <td className={tdCls}>
              <div className="flex items-center gap-1 min-w-0">
                {isExpanded ? (
                  <ChevronDown size={12} className="shrink-0 opacity-75" />
                ) : (
                  <ChevronRight size={12} className="shrink-0 opacity-50" />
                )}
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectSymbol(r.symbol);
                  }}
                  className="font-bold text-blue-500 hover:underline truncate text-left"
                  title={r.symbol}
                >
                  {r.symbol}
                </button>
                {r.data_source === 'tv_estimate' && (
                  <span
                    className={`${pillCls} ${getBadgeClass('amber', isDark)} shrink-0`}
                    title="Estimated from TradingView fundamentals (verified PDF pending)"
                  >
                    TV
                  </span>
                )}
                <span
                  className={`${pillCls} ${getBadgeClass(confVariant, isDark)} shrink-0`}
                  title={`Data Confidence: ${r.confidence}`}
                >
                  {confChar}
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectSymbol(r.symbol, 'technical');
                  }}
                  className={`shrink-0 p-0.5 rounded transition-colors ${isDark ? 'text-slate-400 hover:text-blue-400 hover:bg-slate-800' : 'text-slate-500 hover:text-blue-600 hover:bg-slate-100'}`}
                  title="Open Technical Chart & Indicators"
                  aria-label={`Open Technical Chart for ${r.symbol}`}
                >
                  <Activity size={12} />
                </button>
              </div>
              <div className="flex items-center gap-1.5 min-w-0 mt-0.5">
                <span className={`text-[11px] truncate ${t.muted}`} title={`${r.name} · ${r.sector}`}>
                  {r.name}
                </span>
                <span className={`text-[10px] truncate opacity-70 shrink-0 max-w-[42%] ${t.muted}`} title={r.sector}>
                  · {r.sector}
                </span>
              </div>
            </td>
          );
        };
        const presetDefs: Array<{
          id: 'all' | 'safe_buys' | 'undervalued_safe' | 'high_quality_moats' | 'banks_finance' | 'red_flagged';
          label: string;
        }> = [
          { id: 'all', label: 'All Stocks' },
          { id: 'safe_buys', label: 'Safe Buys' },
          { id: 'undervalued_safe', label: 'Undervalued Safe' },
          { id: 'high_quality_moats', label: 'High Quality Moats' },
          { id: 'banks_finance', label: 'Banks & Finance' },
          { id: 'red_flagged', label: 'Red-Flagged Traps' },
        ];
        const buyCount = displayedItems.filter((r) => r.rating === 'Strong Buy' || r.rating === 'Buy').length;
        const mosVals = displayedItems
          .map((r) => r.margin_of_safety_pct)
          .filter((v): v is number => v != null && Number.isFinite(v))
          .sort((a, b) => a - b);
        const medianMos =
          mosVals.length === 0
            ? null
            : mosVals.length % 2 === 1
              ? mosVals[(mosVals.length - 1) / 2]
              : (mosVals[mosVals.length / 2 - 1] + mosVals[mosVals.length / 2]) / 2;
        const tailwindCount = displayedItems.filter((r) => r.macro_stance?.includes('Tailwind')).length;
        return (
      <>
      {(macroContext?.stale_macro_rows_count ?? 0) > 0 && (
        <div
          className={`px-3.5 py-2 border rounded-xl flex flex-wrap items-center gap-2 text-[11px] font-mono ${
            isDark
              ? 'bg-amber-950/35 border-amber-700/50 text-amber-200'
              : 'bg-amber-50 border-amber-300 text-amber-900'
          }`}
        >
          <AlertTriangle size={13} className="shrink-0" />
          <span>
            <strong>{macroContext?.stale_macro_rows_count}</strong> stocks computed under an older macro engine — run{' '}
            <strong>Recompute</strong> in System tab to populate Top-10 v2 price bands.
          </span>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard label="Total Screened" value={displayedItems.length} subtext={`of ${items.length} listed equities`} />
        <KpiCard label="Strong Buy / Buy" value={buyCount} tone="emerald" subtext="Fundamental buy-rated" />
        <KpiCard
          label="Median Margin of Safety"
          value={medianMos != null ? `${medianMos >= 0 ? '+' : ''}${medianMos.toFixed(1)}%` : 'N/A'}
          tone={medianMos != null && medianMos > 0 ? 'emerald' : 'amber'}
          subtext={`${mosVals.length} valued stocks`}
        />
        <KpiCard
          label="Macro Tailwinds"
          value={applySlMacro ? tailwindCount : '—'}
          tone={!applySlMacro ? 'default' : tailwindCount > 0 ? 'emerald' : 'blue'}
          subtext={applySlMacro ? 'Favorable SL macro stance' : 'Macro overlay OFF'}
        />
      </div>

      <div className={`${t.card} flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5`}>
        <div className="flex flex-wrap items-center gap-1.5">
          {presetDefs.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setActivePreset(p.id)}
              className={`px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider rounded-lg transition-colors ${
                activePreset === p.id
                  ? p.id === 'red_flagged'
                    ? 'bg-rose-600 text-white'
                    : t.tabActive
                  : t.tabInactive
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <span className={`text-[11px] font-mono ${t.muted}`}>
          Showing <strong className={t.heading}>{displayedItems.length}</strong> of {items.length} stocks (click row to expand verdict)
        </span>
      </div>

      <div className={`${t.card} flex flex-wrap items-center gap-1.5 px-3.5 py-2`}>
        <span className={`text-[10px] font-bold uppercase tracking-wider mr-1 ${t.muted}`}>
          Playbooks &amp; Radar:
        </span>
        {(
          [
            { id: 'ALL', label: 'All Radar' },
            { id: 'BUY_NOW', label: 'BUY NOW (Aligned)' },
            { id: 'Buffett Moat', label: 'Buffett Moat' },
            { id: 'Minervini Leader', label: 'Minervini Leaders' },
            { id: 'Lynch GARP', label: 'Lynch GARP' },
            { id: 'Dividend Fortress', label: 'Dividend Fortress' },
            { id: 'SMART_ACCUM', label: 'Smart Money Accum' },
          ] as const
        ).map((pb) => {
          const cnt =
            pb.id === 'ALL'
              ? items.length
              : pb.id === 'BUY_NOW'
                ? items.filter((r) => r.action_status === 'BUY NOW (Aligned)').length
                : pb.id === 'SMART_ACCUM'
                  ? items.filter((r) => r.smart_money_signal === 'Accumulation').length
                  : items.filter((r) => (r.playbooks ?? []).includes(pb.id)).length;
          return (
            <button
              key={pb.id}
              type="button"
              onClick={() => setActivePlaybook(pb.id)}
              className={`px-2.5 py-1 text-[10px] font-bold tracking-wide rounded-lg transition-colors ${
                activePlaybook === pb.id ? t.tabActive : t.tabInactive
              }`}
            >
              {pb.label} <span className="opacity-75 font-mono">({cnt})</span>
            </button>
          );
        })}
      </div>

      {(macroContext?.sector_macro_impacts?.length || macroContext?.interactions || items.length > 0) ? (() => {
        const bySec = new Map<string, ScreenerRow[]>();
        for (const it of items) {
          if (!it.sector) continue;
          const arr = bySec.get(it.sector) || [];
          arr.push(it);
          bySec.set(it.sector, arr);
        }
        const fallbackMap = new Map<string, { score: number; stance: string }>();
        for (const sm of macroContext?.sector_macro_impacts || []) {
          if (sm?.sector && sm.sector !== 'Plantations') {
            fallbackMap.set(sm.sector, {
              score: Number(sm.macro_impact_score ?? 0),
              stance: String(sm.macro_stance || 'Neutral'),
            });
          }
        }
        const allSecNames = Array.from(new Set([...Array.from(bySec.keys()), ...Array.from(fallbackMap.keys())]));
        const allSectors = allSecNames
          .map((sec) => {
            const list = bySec.get(sec) || [];
            const macroVals = list
              .map((x) => x.macro_impact_score)
              .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
            const avgMacro =
              macroVals.length > 0
                ? macroVals.reduce((a, b) => a + b, 0) / macroVals.length
                : (fallbackMap.get(sec)?.score ?? 0);
            const stance = avgMacro >= 12 ? 'Tailwind' : avgMacro <= -12 ? 'Headwind' : 'Neutral';
            const comps = list
              .map((x) => x.composite)
              .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
            const avgComp = comps.length > 0 ? comps.reduce((a, b) => a + b, 0) / comps.length : null;
            const mosList = list
              .map((x) => x.margin_of_safety_pct)
              .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
              .sort((a, b) => a - b);
            const medMos =
              mosList.length > 0
                ? mosList.length % 2 === 1
                  ? mosList[(mosList.length - 1) / 2]
                  : (mosList[mosList.length / 2 - 1] + mosList[mosList.length / 2]) / 2
                : null;
            const buyCnt = list.filter((x) => x.rating === 'Strong Buy' || x.rating === 'Buy').length;
            return { sector: sec, count: list.length, buyCnt, avgComp, medMos, macroScore: avgMacro, stance };
          })
          .sort((a, b) => b.macroScore - a.macroScore);

        const topRes = allSectors.slice(0, 3);
        const botHead = [...allSectors].slice(-3).reverse();
        const activeInters = macroContext?.interactions
          ? (Object.entries(macroContext.interactions) as Array<
              [string, { active: boolean; label: string; intensity: number; sectors: string[] }]
            >).filter(([, v]) => v?.active)
          : [];
        if (allSectors.length === 0 && activeInters.length === 0) return null;
        return (
          <div className="space-y-2">
            <div className={`${t.card} px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono`}>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className={`font-bold uppercase tracking-wider ${t.muted}`}>
                  <MetricLabel label="Sector Macro Alignment:" term="1y macro range" />
                </span>
                {topRes.map((s) => (
                  <span key={`res-${s.sector}`} className="inline-flex items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => setSector(sector === s.sector ? 'ALL' : s.sector)}
                      className="hover:opacity-85"
                      title={`${s.sector}: ${s.stance} (click to filter)`}
                    >
                      <StatusBadge variant={s.stance === 'Tailwind' ? 'emerald' : s.stance === 'Headwind' ? 'rose' : 'amber'}>
                        {s.sector} {s.macroScore >= 0 ? '+' : ''}{s.macroScore.toFixed(1)}
                      </StatusBadge>
                    </button>
                    <button
                      type="button"
                      onClick={() => setMacroRefTarget({ kind: 'sector', sector: s.sector })}
                      aria-label={`Inspect macro audit for ${s.sector}`}
                      title={`Why is ${s.sector} ${s.macroScore >= 0 ? '+' : ''}${s.macroScore.toFixed(1)}?`}
                      className={`p-0.5 rounded hover:opacity-100 opacity-65 ${t.muted}`}
                    >
                      <Info size={11} />
                    </button>
                  </span>
                ))}
                {botHead.map((s) => (
                  <span key={`hd-${s.sector}`} className="inline-flex items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => setSector(sector === s.sector ? 'ALL' : s.sector)}
                      className="hover:opacity-85"
                      title={`${s.sector}: ${s.stance} (click to filter)`}
                    >
                      <StatusBadge variant={s.stance === 'Headwind' ? 'rose' : s.stance === 'Tailwind' ? 'emerald' : 'amber'}>
                        {s.sector} {s.macroScore >= 0 ? '+' : ''}{s.macroScore.toFixed(1)}
                      </StatusBadge>
                    </button>
                    <button
                      type="button"
                      onClick={() => setMacroRefTarget({ kind: 'sector', sector: s.sector })}
                      aria-label={`Inspect macro audit for ${s.sector}`}
                      title={`Why is ${s.sector} ${s.macroScore >= 0 ? '+' : ''}${s.macroScore.toFixed(1)}?`}
                      className={`p-0.5 rounded hover:opacity-100 opacity-65 ${t.muted}`}
                    >
                      <Info size={11} />
                    </button>
                  </span>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setShowAllSectors((v) => !v)}
                  className={`px-2 py-0.5 text-[10px] font-sans font-semibold ${t.secondaryBtn}`}
                >
                  {showAllSectors ? `Hide ${allSectors.length} Sectors ▴` : `All ${allSectors.length} Sectors ▾`}
                </button>
                {activeInters.map(([k, inter]) => (
                  <StatusBadge
                    key={k}
                    variant={k === 'credit_easing_tailwind' ? 'emerald' : 'rose'}
                    title={`Active Interaction: ${inter.label} (${Math.round(inter.intensity * 100)}%)`}
                  >
                    {inter.label}
                  </StatusBadge>
                ))}
                {macroContext?.calibration_meta && (
                  <StatusBadge
                    variant={macroContext.calibration_meta.status === 'calibrated' ? 'emerald' : 'slate'}
                    title={`Macro Calibration: ${macroContext.calibration_meta.mode || 'prior_anchored'} | Alpha: ${macroContext.calibration_meta.shrinkage_alpha ?? '-'}`}
                  >
                    {macroContext.calibration_meta.status === 'calibrated'
                      ? `Calibrated (n=${macroContext.calibration_meta.n_periods ?? '?'})`
                      : macroContext.calibration_meta.n_periods != null
                        ? `Prior-Only (n=${macroContext.calibration_meta.n_periods})`
                        : 'Prior-Only'}
                  </StatusBadge>
                )}
                {macroContext?.top10_macro?.low_confidence && (
                  <StatusBadge variant="amber" title="Fewer than 60% of Top-10 macro weights populated">
                    Low Macro Coverage
                  </StatusBadge>
                )}
              </div>
            </div>
            {showAllSectors && (() => {
              const visibleSectors = allSectors.filter((s) => s.count > 0);
              return (
              <div className={`${t.card} p-3.5 space-y-2.5`}>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                  <span className={`font-bold uppercase tracking-wider ${t.heading}`}>
                    <MetricLabel label={`All ${visibleSectors.length} CSE Sectors — Macro & Valuation Breakdown`} term="1y macro range" />
                  </span>
                  <span className={`font-mono ${t.muted}`}>
                    ≥ +12 Tailwind · −12 to +12 Neutral · ≤ −12 Headwind · Click any sector to filter
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5 gap-2 text-[11px]">
                  {visibleSectors.map((s) => (
                    <div
                      key={s.sector}
                      role="button"
                      tabIndex={0}
                      onClick={() => setSector(sector === s.sector ? 'ALL' : s.sector)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSector(sector === s.sector ? 'ALL' : s.sector);
                        }
                      }}
                      className={`text-left ${t.subCard} p-2.5 space-y-1.5 border cursor-pointer transition-colors ${
                        sector === s.sector
                          ? 'border-[var(--accent)] ring-1 ring-[var(--accent)]/40'
                          : 'hover:border-[var(--border-strong)]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-1.5">
                        <span className={`font-semibold leading-tight truncate ${t.heading}`} title={s.sector}>
                          {s.sector}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <StatusBadge
                            variant={s.stance === 'Tailwind' ? 'emerald' : s.stance === 'Headwind' ? 'rose' : 'amber'}
                            className="shrink-0 font-mono tabular-nums text-[9px]"
                          >
                            {s.macroScore >= 0 ? '+' : ''}{s.macroScore.toFixed(1)} · {s.stance}
                          </StatusBadge>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setMacroRefTarget({ kind: 'sector', sector: s.sector });
                            }}
                            aria-label={`Inspect macro audit for ${s.sector}`}
                            title={`Why is ${s.sector} ${s.macroScore >= 0 ? '+' : ''}${s.macroScore.toFixed(1)}?`}
                            className={`p-0.5 rounded hover:opacity-100 opacity-70 ${t.muted}`}
                          >
                            <Info size={11} />
                          </button>
                        </div>
                      </div>
                      <div className={`grid grid-cols-2 gap-x-2 gap-y-0.5 text-[10px] font-mono tabular-nums ${t.muted}`}>
                        <span>Stocks: <strong className={t.heading}>{s.count}</strong></span>
                        <span>Buy/SB: <strong className={t.heading}>{s.buyCnt}</strong></span>
                        <span>Avg Sc: <strong className={t.heading}>{s.avgComp != null ? s.avgComp.toFixed(1) : '—'}</strong></span>
                        <span>Med MoS: <strong className={t.heading}>{s.medMos != null ? `${s.medMos > 0 ? '+' : ''}${s.medMos.toFixed(1)}%` : '—'}</strong></span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
              );
            })()}
          </div>
        );
      })() : null}

      <div className={`${t.card} overflow-x-auto lg:overflow-x-visible w-full`}>
        <table className="table-fixed w-full min-w-[980px] lg:min-w-0 text-left border-collapse tabular-nums">
          <colgroup>
            {colWidths.map((w, idx) => (
              <col key={idx} style={{ width: w }} />
            ))}
          </colgroup>
          <thead className={`${t.tableHeader} whitespace-nowrap`}>
            {screenerTableMode === 'overview' && (
              <tr>
                <th className={`${thCls} text-left cursor-pointer`} onClick={() => toggleSort('symbol')}>
                  Company
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('margin_of_safety_pct')}>
                  Price &amp; Value
                </th>
                <th className={`${thCls} text-left`} title="Official 5-pillar rating &amp; CSE sector safety grade">
                  Rating &amp; Safety
                </th>
                <th className={`${thCls} text-left`} title="Entry Timing &amp; Weinstein Stage">
                  Timing &amp; Stage
                </th>
                <th
                  className={`${thCls} text-left cursor-pointer`}
                  onClick={() => toggleSort('composite')}
                  title="Composite 0-100 Score &amp; 5-Pillar Breakdown (V / Q / G / M / L)"
                >
                  Score &amp; 5 Pillars
                </th>
                <th
                  className={`${thCls} text-left cursor-pointer`}
                  onClick={() => toggleSort('rs_rating')}
                  title="Technical Confluence, RS Rating vs ASPI &amp; 10D Smart Money"
                >
                  Smart $ &amp; Tech
                </th>
                <th
                  className={`${thCls} text-right cursor-pointer`}
                  onClick={() => toggleSort('net_rr_ratio')}
                  title="Net Risk:Reward after 2.24% CSE round-trip fees"
                >
                  Net R:R
                </th>
                <th
                  className={`${thCls} text-center cursor-pointer`}
                  onClick={() => toggleSort('macro_impact_score')}
                  title="Sri Lanka Macro &amp; Political Regime Impact"
                >
                  Macro
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('pe')}>
                  Ratios
                </th>
              </tr>
            )}
            {screenerTableMode === 'fundamentals' && (
              <tr>
                <th className={`${thCls} text-left cursor-pointer`} onClick={() => toggleSort('symbol')}>
                  Company
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('price')}>
                  Price
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('fair_value')}>
                  Fair Val &amp; MoS
                </th>
                <th className={`${thCls} text-left`}>Rating &amp; Safety</th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('pe')}>
                  P/E &amp; P/B
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('dividend_yield')}>
                  Div Yield
                </th>
                <th className={`${thCls} text-right`}>ROIC / ROE</th>
                <th className={`${thCls} text-right`}>EV/EBIT</th>
                <th className={`${thCls} text-right`}>FCF Yield &amp; Liq</th>
              </tr>
            )}
            {screenerTableMode === 'trader' && (
              <tr>
                <th className={`${thCls} text-left cursor-pointer`} onClick={() => toggleSort('symbol')}>
                  Company
                </th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('price')}>
                  Price
                </th>
                <th className={`${thCls} text-left`}>Timing &amp; Stage</th>
                <th className={`${thCls} text-left`}>Playbooks</th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('rs_rating')}>
                  RS vs ASPI
                </th>
                <th className={`${thCls} text-left`}>Smart $ (10D/RVOL)</th>
                <th className={`${thCls} text-right`}>52W High &amp; VCP</th>
                <th className={`${thCls} text-right`}>Stop &amp; Target</th>
                <th className={`${thCls} text-right cursor-pointer`} onClick={() => toggleSort('net_rr_ratio')}>
                  Net R:R
                </th>
              </tr>
            )}
          </thead>
          <tbody className={`text-[11px] font-mono divide-y ${t.divider}`}>
            {loading ? (
              <tr>
                <td colSpan={colSpanCount} className={`px-4 py-12 text-center ${t.muted}`}>
                  LOADING SCREENER...
                </td>
              </tr>
            ) : displayedItems.length === 0 ? (
              <tr>
                <td colSpan={colSpanCount} className={`px-4 py-12 text-center ${t.muted}`}>
                  No matching companies. Sync Dashboard or ingest financial reports to populate scores.
                </td>
              </tr>
            ) : (
              displayedItems.map((r) => {
                const isExpanded = expandedSymbol === r.symbol;
                const isFin =
                  r.sector_model === 'bank' ||
                  r.sector_model === 'finance_lfc' ||
                  r.sector_model === 'insurance' ||
                  r.sector_model === 'bank_finance';
                const modelLabelMap: Record<string, string> = {
                  bank: 'CSE Bank (CBSL)',
                  finance_lfc: 'CSE Finance / LFC (CBSL)',
                  insurance: 'CSE Insurance (IRCSL)',
                  telecom_utilities: 'CSE Telecom / Utilities',
                  real_estate_hotels: 'CSE Real Estate / Hotels',
                  plantations_fb: 'CSE F&B / Plantations',
                  capital_goods_general: 'CSE Industrials / General',
                };
                const note = r.rating_note || r.rating_cap_reason;
                const isGenuineCap =
                  Boolean(note) &&
                  (note!.startsWith('Capped at') || note!.startsWith('Rating capped')) &&
                  (r.composite ?? 0) >= 60.0 &&
                  r.rating === 'Hold';
                const timing = formatTimingShort(r.action_status);
                const stageShort = r.market_stage ? r.market_stage.split(' ')[0] + ' ' + (r.market_stage.split(' ')[1] || '') : null;
                const playbooks = r.playbooks ?? [];
                const peEff = r.pe ?? (!r.rating_eligible ? r.tv_pe_ttm : null);
                const pbEff = r.pb ?? (!r.rating_eligible ? r.tv_pb_fq : null);
                const divEff = r.dividend_yield ?? (!r.rating_eligible ? r.tv_div_yield : null);
                const displaySignal = r.tech_signal || r.momentum_label;
                const tags = Array.isArray(r.tech_tags) ? r.tech_tags.slice(0, 3) : [];
                const pillarItems = [
                  { k: 'V', v: r.pillars?.valuation?.score },
                  { k: 'Q', v: r.pillars?.quality?.score },
                  { k: 'G', v: r.pillars?.growth?.score },
                  { k: 'M', v: r.pillars?.momentum?.score },
                  { k: 'L', v: r.pillars?.liquidity?.score },
                ];
                return (
                <Fragment key={r.symbol}>
                <tr
                  onClick={() => setExpandedSymbol(isExpanded ? null : r.symbol)}
                  className={`cursor-pointer transition-colors hover:bg-[var(--bg-inset)] ${
                    isExpanded ? 'border-b border-[var(--border-strong)]' : ''
                  }`}
                >
                  {renderCompanyCell(r, isExpanded)}

                  {screenerTableMode === 'overview' && (
                    <>
                      <td
                        className={`${tdCls} text-right`}
                        title={r.valuation_guard_reason || `Fair Value: ${r.fair_value != null ? r.fair_value.toFixed(2) : '-'}`}
                      >
                        <div className={`font-bold ${t.heading}`}>
                          {r.price != null ? r.price.toFixed(2) : '-'}
                        </div>
                        <div className="text-[10px] truncate mt-0.5">
                          <span className={t.muted}>
                            {r.fair_value != null ? `FV ${r.fair_value.toFixed(1)}` : 'FV -'}
                          </span>
                          {r.margin_of_safety_pct != null && (
                            <span
                              className={`ml-1 font-bold ${
                                r.margin_of_safety_pct >= 0
                                  ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                  : isDark ? 'text-rose-400' : 'text-rose-700'
                              }`}
                            >
                              {r.margin_of_safety_pct > 0 ? '+' : ''}
                              {r.margin_of_safety_pct.toFixed(1)}%
                            </span>
                          )}
                        </div>
                      </td>

                      <td className={tdCls} title={note || undefined}>
                        <div className="flex items-center gap-1 min-w-0">
                          <span className={`${pillCls} ${getBadgeClass(getRatingBadgeVariant(r.rating), isDark)}`}>
                            {r.rating}
                          </span>
                          {isGenuineCap && (
                            <span
                              className={`${pillCls} ${getBadgeClass('amber', isDark)}`}
                              title={note ?? undefined}
                            >
                              Cap
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1 mt-1">
                          {r.safety_grade ? (
                            <span className={`${pillCls} ${getBadgeClass(getSafetyBadgeVariant(r.safety_grade), isDark)}`}>
                              {formatSafetyShort(r.safety_grade)}
                            </span>
                          ) : (
                            <span className={`text-[10px] ${t.muted}`}>-</span>
                          )}
                          {r.illiquid && (
                            <span className={`${pillCls} ${getBadgeClass('rose', isDark)}`} title="Illiquid order book">
                              Illiquid
                            </span>
                          )}
                          {r.beneish_flag && (
                            <span className={`${pillCls} ${getBadgeClass('rose', isDark)}`} title="Beneish M-Score earnings manipulation risk">
                              Beneish
                            </span>
                          )}
                          {r.value_trap_flag && (
                            <span className={`${pillCls} ${getBadgeClass('rose', isDark)}`} title="Value Trap risk">
                              Value Trap
                            </span>
                          )}
                          {((r.flags || []).includes('Severely stale filing (>18m)') || (r.rating_note || '').toLowerCase().includes('severely stale')) && (
                            <span className={`${pillCls} ${getBadgeClass('amber', isDark)}`} title="Effective financial statements >18 months old">
                              Stale &gt;18m
                            </span>
                          )}
                          {r.quarterly_deterioration_flag && (
                            <span className={`${pillCls} ${getBadgeClass('amber', isDark)}`} title="Latest quarterly profit YoY <= -30%">
                              Q-Drop
                            </span>
                          )}
                          {r.ccr_5y_cum != null && r.ccr_5y_cum < 0.6 && (
                            <span className={`${pillCls} ${getBadgeClass('amber', isDark)}`} title={`Weak 5Y Cash Conversion (${r.ccr_5y_cum.toFixed(2)}x)`}>
                              Weak CCR
                            </span>
                          )}
                        </div>
                      </td>

                      <td className={tdCls} title={r.action_reason || undefined}>
                        <div className="flex items-center gap-1">
                          <span className={`${pillCls} ${getBadgeClass(timing.variant, isDark)}`}>
                            {timing.label}
                          </span>
                        </div>
                        <div className="flex items-center gap-1 mt-1 min-w-0">
                          {stageShort && (
                            <span className={`text-[10px] truncate ${t.muted}`} title={r.market_stage || undefined}>
                              {stageShort}
                            </span>
                          )}
                          {playbooks.length > 0 && (
                            <span
                              className={`${pillCls} ${getBadgeClass('blue', isDark)} truncate`}
                              title={playbooks.join(', ')}
                            >
                              {formatPlaybookShort(playbooks[0])}
                              {playbooks.length > 1 ? ` +${playbooks.length - 1}` : ''}
                            </span>
                          )}
                        </div>
                      </td>

                      <td
                        className={tdCls}
                        title={`Val: ${r.pillars?.valuation?.score ?? '-'} | Qual: ${r.pillars?.quality?.score ?? '-'} | Grw: ${r.pillars?.growth?.score ?? '-'} | Mom: ${r.pillars?.momentum?.score ?? '-'} | Liq: ${r.pillars?.liquidity?.score ?? '-'}`}
                      >
                        <div className="flex items-center gap-2">
                          <span
                            className={`text-xs font-bold w-8 shrink-0 ${
                              r.composite == null
                                ? t.muted
                                : r.composite >= 65
                                  ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                  : r.composite >= 45
                                    ? isDark ? 'text-amber-400' : 'text-amber-700'
                                    : isDark ? 'text-rose-400' : 'text-rose-700'
                            }`}
                          >
                            {r.composite != null ? r.composite.toFixed(1) : '-'}
                          </span>
                          <div className={`flex-1 h-1.5 rounded-full overflow-hidden ${isDark ? 'bg-slate-800' : 'bg-slate-200'}`}>
                            <div
                              className={`h-full rounded-full ${
                                r.composite == null
                                  ? 'bg-slate-500'
                                  : r.composite >= 65
                                    ? 'bg-emerald-500'
                                    : r.composite >= 45
                                      ? 'bg-amber-500'
                                      : 'bg-rose-500'
                              }`}
                              style={{ width: `${Math.max(0, Math.min(100, r.composite ?? 0))}%` }}
                            />
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5 mt-1 text-[10px] font-mono">
                          {pillarItems.map((p) => (
                            <span
                              key={p.k}
                              className={
                                p.v == null
                                  ? t.muted
                                  : p.v >= 65
                                    ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                    : p.v >= 45
                                      ? isDark ? 'text-amber-400' : 'text-amber-700'
                                      : isDark ? 'text-rose-400' : 'text-rose-700'
                              }
                            >
                              {p.k}{p.v != null ? Math.round(p.v) : '-'}
                            </span>
                          ))}
                        </div>
                      </td>

                      <td
                        className={tdCls}
                        title={`RS vs ASPI 63D: ${r.rs_vs_aspi_63d_pct != null ? `${r.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${r.rs_vs_aspi_63d_pct.toFixed(1)}%` : '-'} | 10D Accum: ${r.accum_ratio_10d ?? '-'} | ${formatTechTooltip(r)}`}
                      >
                        <div className="flex items-center gap-1">
                          {displaySignal ? (
                            <span className={`${pillCls} ${getBadgeClass(getTechBadgeVariant(displaySignal), isDark)}`}>
                              {displaySignal === 'Strong Bullish' ? 'Bull+' : displaySignal === 'Strong Bearish' ? 'Bear+' : displaySignal}
                            </span>
                          ) : (
                            <span className={`text-[10px] ${t.muted}`}>-</span>
                          )}
                          {r.rs_rating != null && (
                            <span
                              className={`${pillCls} ${getBadgeClass(
                                r.rs_rating >= 80 ? 'emerald' : r.rs_rating >= 50 ? 'blue' : 'slate',
                                isDark
                              )}`}
                            >
                              RS {r.rs_rating}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1 mt-1">
                          <span
                            data-tag-explain={
                              r.smart_money_signal === 'Accumulation'
                                ? 'Flow: Accum'
                                : r.smart_money_signal === 'Distribution'
                                  ? 'Flow: Dist'
                                  : 'Flow: Neutral'
                            }
                            title={`10-day smart-money volume flow: ${r.smart_money_signal || 'Neutral'}`}
                            className={`text-[10px] font-semibold cursor-pointer px-1 py-0 rounded whitespace-nowrap ${
                              r.smart_money_signal === 'Accumulation'
                                ? 'tag-tech-bull'
                                : r.smart_money_signal === 'Distribution'
                                  ? 'tag-tech-bear'
                                  : 'tag-neutral'
                            }`}
                          >
                            {r.smart_money_signal === 'Accumulation'
                              ? 'Flow: Accum'
                              : r.smart_money_signal === 'Distribution'
                                ? 'Flow: Dist'
                                : 'Flow: Neutral'}
                          </span>
                          {tags.map((tag) => (
                            <span
                              key={tag}
                              className={`px-1 py-0 text-[9px] font-bold uppercase border rounded leading-tight ${techTagClass(tag)}`}
                            >
                              {tag}
                            </span>
                          ))}
                        </div>
                      </td>

                      {(() => {
                        const effSl = r.stop_loss ?? r.ref_stop_loss ?? null;
                        const effTgt = r.target_price ?? r.ref_target_price ?? null;
                        const effRr =
                          r.net_rr_ratio != null && r.net_rr_ratio > 0
                            ? r.net_rr_ratio
                            : r.ref_net_rr_ratio != null && r.ref_net_rr_ratio > 0
                              ? r.ref_net_rr_ratio
                              : null;
                        const isRef = !(r.net_rr_ratio != null && r.net_rr_ratio > 0);
                        const gateLbl = r.setup_gate_reason || r.net_rr_block_reason || 'No Stop/Target';
                        return (
                          <td
                            className={`${tdCls} text-right`}
                            title={`Entry: ${r.entry_zone_low ?? '-'}-${r.entry_zone_high ?? '-'} | Stop: ${effSl ?? '-'} | Target: ${effTgt ?? '-'}${isRef ? ` | Reference only — ${gateLbl}` : ''} | 2.24% CSE fee-adjusted`}
                          >
                            <div
                              className={`font-bold flex items-center justify-end gap-1 ${
                                effRr != null && !isRef
                                  ? effRr >= 2.0
                                    ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                    : effRr >= 1.2
                                      ? isDark ? 'text-amber-400' : 'text-amber-700'
                                      : isDark ? 'text-rose-400' : 'text-rose-700'
                                  : t.muted
                              }`}
                            >
                              {effRr != null ? (
                                <>
                                  <span>{effRr.toFixed(2)}x</span>
                                  {isRef && (
                                    <span
                                      className={`${pillCls} ${getBadgeClass('slate', isDark)} font-normal text-[9px]`}
                                      title={`Reference only — ${gateLbl}`}
                                    >
                                      Ref
                                    </span>
                                  )}
                                </>
                              ) : (
                                <span
                                  className={`${pillCls} ${getBadgeClass('slate', isDark)} font-normal`}
                                  title={`Trade Net R:R unavailable: ${gateLbl}`}
                                >
                                  {gateLbl}
                                </span>
                              )}
                            </div>
                            <div className={`text-[10px] truncate mt-0.5 ${t.muted}`}>
                              {effSl != null || effTgt != null
                                ? `SL ${effSl != null ? Math.round(effSl) : '—'} · T ${effTgt != null ? Math.round(effTgt) : '—'}`
                                : gateLbl}
                            </div>
                          </td>
                        );
                      })()}

                      <td className={`${tdCls} text-center`} title={r.macro_drivers || 'Sri Lanka Macro Impact'}>
                        <div>
                          <span
                            data-tag-explain={`Macro: ${formatMacroShort(r.macro_stance)}`}
                            title={r.macro_drivers || `SL Macro stance: ${r.macro_stance || 'Neutral'}`}
                            className={`${pillCls} cursor-pointer ${getBadgeClass(getMacroBadgeVariant(r.macro_stance), isDark)}`}
                          >
                            {formatMacroShort(r.macro_stance)}
                          </span>
                        </div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {r.macro_impact_score != null
                            ? `${r.macro_impact_score >= 0 ? '+' : ''}${Math.round(r.macro_impact_score)}`
                            : '-'}
                        </div>
                      </td>

                      <td className={`${tdCls} text-right`}>
                        <div className={`text-[11px] truncate ${t.heading}`}>
                          {peEff != null ? `${Number(peEff).toFixed(1)}x` : '-'}
                          <span className={`mx-0.5 ${t.muted}`}>/</span>
                          {pbEff != null ? `${Number(pbEff).toFixed(1)}x` : '-'}
                        </div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {divEff != null ? `Div ${Number(divEff).toFixed(1)}%` : 'Div -'}
                        </div>
                      </td>
                    </>
                  )}

                  {screenerTableMode === 'fundamentals' && (
                    <>
                      <td className={`${tdCls} text-right font-bold ${t.heading}`}>
                        {r.price != null ? r.price.toFixed(2) : '-'}
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={`font-bold ${t.heading}`}>
                          {r.fair_value != null ? r.fair_value.toFixed(2) : '-'}
                        </div>
                        <div
                          className={`text-[10px] font-bold mt-0.5 ${
                            r.margin_of_safety_pct == null
                              ? t.muted
                              : r.margin_of_safety_pct >= 0
                                ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                                : isDark ? 'text-rose-400' : 'text-rose-700'
                          }`}
                        >
                          {r.margin_of_safety_pct != null
                            ? `${r.margin_of_safety_pct > 0 ? '+' : ''}${r.margin_of_safety_pct.toFixed(1)}%`
                            : '-'}
                        </div>
                      </td>
                      <td className={tdCls} title={note || undefined}>
                        <div className="flex items-center gap-1">
                          <span className={`${pillCls} ${getBadgeClass(getRatingBadgeVariant(r.rating), isDark)}`}>
                            {r.rating}
                          </span>
                          {isGenuineCap && (
                            <span className={`${pillCls} ${getBadgeClass('amber', isDark)}`}>Cap</span>
                          )}
                        </div>
                        <div className="mt-1">
                          {r.safety_grade ? (
                            <span className={`${pillCls} ${getBadgeClass(getSafetyBadgeVariant(r.safety_grade), isDark)}`}>
                              {formatSafetyShort(r.safety_grade)}
                            </span>
                          ) : (
                            <span className={`text-[10px] ${t.muted}`}>-</span>
                          )}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={t.heading}>{peEff != null ? `PE ${Number(peEff).toFixed(2)}x` : 'PE -'}</div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {pbEff != null ? `PB ${Number(pbEff).toFixed(2)}x` : 'PB -'}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right font-semibold ${t.heading}`}>
                        {divEff != null ? `${Number(divEff).toFixed(2)}%` : '-'}
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={t.heading}>{r.roic != null ? `${r.roic.toFixed(1)}%` : '-'}</div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {r.roe != null ? `ROE ${r.roe.toFixed(1)}%` : 'ROE -'}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right ${t.heading}`}>
                        {r.ev_ebit != null ? `${r.ev_ebit.toFixed(2)}x` : '-'}
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={t.heading}>{r.fcf_yield != null ? `${r.fcf_yield.toFixed(1)}%` : '-'}</div>
                        <div className="mt-0.5">
                          {r.illiquid ? (
                            <span className={`${pillCls} ${getBadgeClass('rose', isDark)}`}>Illiquid</span>
                          ) : (
                            <span className={`text-[10px] ${t.muted}`}>Liquid OK</span>
                          )}
                        </div>
                      </td>
                    </>
                  )}

                  {screenerTableMode === 'trader' && (
                    <>
                      <td className={`${tdCls} text-right font-bold ${t.heading}`}>
                        {r.price != null ? r.price.toFixed(2) : '-'}
                      </td>
                      <td className={tdCls} title={r.action_reason || undefined}>
                        <div>
                          <span className={`${pillCls} ${getBadgeClass(timing.variant, isDark)}`}>
                            {timing.label}
                          </span>
                        </div>
                        <div className={`text-[10px] truncate mt-0.5 ${t.muted}`}>
                          {r.market_stage || '-'}
                        </div>
                      </td>
                      <td className={tdCls}>
                        <div className="flex flex-wrap gap-1">
                          {playbooks.length > 0 ? (
                            playbooks.slice(0, 2).map((pb) => (
                              <span key={pb} className={`${pillCls} ${getBadgeClass('blue', isDark)}`}>
                                {formatPlaybookShort(pb)}
                              </span>
                            ))
                          ) : (
                            <span className={`text-[10px] ${t.muted}`}>-</span>
                          )}
                          {playbooks.length > 2 && (
                            <span className={`text-[10px] ${t.muted}`} title={playbooks.join(', ')}>
                              +{playbooks.length - 2}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div>
                          {r.rs_rating != null ? (
                            <span
                              className={`${pillCls} ${getBadgeClass(
                                r.rs_rating >= 80 ? 'emerald' : r.rs_rating >= 50 ? 'blue' : 'slate',
                                isDark
                              )}`}
                            >
                              RS {r.rs_rating}
                            </span>
                          ) : (
                            <span className={t.muted}>-</span>
                          )}
                        </div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {r.rs_vs_aspi_63d_pct != null
                            ? `${r.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${r.rs_vs_aspi_63d_pct.toFixed(1)}%`
                            : '-'}
                        </div>
                      </td>
                      <td className={tdCls}>
                        <div>
                          <span
                            className={`${pillCls} ${getBadgeClass(
                              r.smart_money_signal === 'Accumulation'
                                ? 'emerald'
                                : r.smart_money_signal === 'Distribution'
                                  ? 'rose'
                                  : 'slate',
                              isDark
                            )}`}
                          >
                            {r.smart_money_signal || 'Neutral'}
                          </span>
                        </div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          {r.accum_ratio_10d != null ? `${r.accum_ratio_10d.toFixed(2)}x` : '-'} · RVOL{' '}
                          {r.rvol_20d != null ? `${r.rvol_20d.toFixed(1)}x` : '-'}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={t.heading}>
                          {r.pct_from_52w_high != null ? `${r.pct_from_52w_high.toFixed(1)}%` : '-'}
                        </div>
                        <div className={`text-[10px] mt-0.5 ${t.muted}`}>
                          VCP {r.vcp_tightness != null ? r.vcp_tightness.toFixed(2) : '-'}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div className={isDark ? 'text-rose-400 font-semibold' : 'text-rose-700 font-semibold'}>
                          {r.stop_loss != null ? `SL ${r.stop_loss.toFixed(2)}` : 'SL -'}
                        </div>
                        <div className={isDark ? 'text-emerald-400 text-[10px] font-semibold mt-0.5' : 'text-emerald-700 text-[10px] font-semibold mt-0.5'}>
                          {r.target_price != null ? `T ${r.target_price.toFixed(2)}` : 'T -'}
                        </div>
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <div
                          className={`font-bold ${
                            r.net_rr_ratio != null && r.net_rr_ratio >= 2.0
                              ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                              : r.net_rr_ratio != null && r.net_rr_ratio >= 1.2
                                ? isDark ? 'text-amber-400' : 'text-amber-700'
                                : r.net_rr_ratio != null && r.net_rr_ratio > 0
                                  ? isDark ? 'text-rose-400' : 'text-rose-700'
                                  : t.muted
                          }`}
                        >
                          {r.net_rr_ratio != null && r.net_rr_ratio > 0 ? (
                            `${r.net_rr_ratio.toFixed(2)}x`
                          ) : (
                            <span className={`${pillCls} ${getBadgeClass('slate', isDark)} font-normal`}>
                              {r.net_rr_block_reason || 'No Target'}
                            </span>
                          )}
                        </div>
                      </td>
                    </>
                  )}
                </tr>
                {isExpanded && (
                  <tr className="bg-[var(--bg-inset)] border-t border-b border-[var(--border-subtle)]" style={{ overflowAnchor: 'none' }}>
                    <td colSpan={colSpanCount} className="px-4 py-3 space-y-2.5">
                      {/* 1. Compact Top Summary Header */}
                      <div className="flex flex-wrap items-start justify-between gap-2.5">
                        <div className="space-y-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <span className={`font-bold ${t.heading}`}>{r.name} ({r.symbol})</span>
                            <StatusBadge variant="blue">
                              {modelLabelMap[r.sector_model || ''] || 'CSE Equity'}
                            </StatusBadge>
                            <StatusBadge variant={getRatingBadgeVariant(r.rating)}>
                              {r.rating}
                            </StatusBadge>
                            {r.safety_grade && (
                              <StatusBadge variant={getSafetyBadgeVariant(r.safety_grade)}>
                                Safety: {r.safety_grade}
                              </StatusBadge>
                            )}
                            {r.report_period_used && (
                              <StatusBadge variant="slate">{r.report_period_used}</StatusBadge>
                            )}
                            {r.extraction_method && (
                              <StatusBadge variant="slate">{r.extraction_method}</StatusBadge>
                            )}
                            {r.stale_filing_warning && (
                              <>
                                <StatusBadge variant="amber" title={r.stale_filing_warning}>
                                  STALE
                                </StatusBadge>
                                {staleActionBySymbol[r.symbol]?.status !== 'done' && (
                                  <button
                                    type="button"
                                    disabled={staleActionBySymbol[r.symbol]?.status === 'running'}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleFetchExtractSymbol(r.symbol);
                                    }}
                                    className={`inline-flex items-center gap-1 px-2 py-0.5 text-[9px] font-bold uppercase rounded disabled:opacity-60 ${t.secondaryBtn}`}
                                  >
                                    {staleActionBySymbol[r.symbol]?.status === 'running' ? (
                                      <RefreshCw size={10} className="animate-spin" />
                                    ) : (
                                      <Download size={10} />
                                    )}
                                    {staleActionBySymbol[r.symbol]?.status === 'running'
                                      ? 'Downloading & Extracting...'
                                      : 'Update Filing'}
                                  </button>
                                )}
                                {staleActionBySymbol[r.symbol] &&
                                  staleActionBySymbol[r.symbol].status !== 'running' && (
                                    <span
                                      className={`text-[10px] font-mono ${
                                        staleActionBySymbol[r.symbol].status === 'error'
                                          ? isDark
                                            ? 'text-rose-400'
                                            : 'text-rose-700'
                                          : staleActionBySymbol[r.symbol].status === 'warning'
                                            ? isDark
                                              ? 'text-amber-400'
                                              : 'text-amber-800'
                                            : isDark
                                              ? 'text-emerald-400'
                                              : 'text-emerald-700'
                                      }`}
                                    >
                                      {staleActionBySymbol[r.symbol].message}
                                    </span>
                                  )}
                              </>
                            )}
                          </div>
                          {r.sector_benchmark_note && (
                            <div className={`text-[11px] ${t.muted}`}>{r.sector_benchmark_note}</div>
                          )}
                          {(r.cross_check_warning || r.stale_filing_warning) && (
                            <div className="flex flex-wrap gap-1.5 text-[10px]">
                              {r.cross_check_warning && (
                                <StatusBadge variant="amber">
                                  <AlertTriangle size={10} /> {r.cross_check_warning}
                                </StatusBadge>
                              )}
                              {r.stale_filing_warning && (
                                <StatusBadge variant="amber">
                                  <AlertTriangle size={10} /> {r.stale_filing_warning}
                                </StatusBadge>
                              )}
                            </div>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectSymbol(r.symbol, 'technical');
                            }}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-semibold uppercase whitespace-nowrap ${t.secondaryBtn}`}
                          >
                            <span>Tech Chart</span>
                            <ExternalLink size={10} />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectSymbol(r.symbol, 'signal');
                            }}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-semibold uppercase whitespace-nowrap ${t.primaryBtn}`}
                          >
                            <span>View Full Signal &amp; Charts</span>
                            <ExternalLink size={10} />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleCompare(r.symbol);
                            }}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-semibold uppercase whitespace-nowrap ${
                              compareTray.includes(r.symbol) ? t.tabActive : t.secondaryBtn
                            }`}
                            title={compareTray.includes(r.symbol) ? 'Remove from local Compare tray' : 'Add to local Compare tray (max 4)'}
                          >
                            {compareTray.includes(r.symbol) ? <Check size={10} /> : <Plus size={10} />}
                            <span>{compareTray.includes(r.symbol) ? 'In Compare' : 'CMP'}</span>
                          </button>
                          {onOpenOptimizer && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onOpenOptimizer();
                              }}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-semibold uppercase whitespace-nowrap ${t.secondaryBtn}`}
                              title="Open Portfolio Optimizer"
                            >
                              <PieChart size={10} />
                              <span>Optimizer</span>
                            </button>
                          )}
                        </div>
                      </div>

                      {/* 2. Base 3-Column Grid (Balanced Rhythm & Left-Accent Readability) */}
                      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5 text-xs items-stretch">
                        <div className={`${t.subCard} p-3.5 space-y-2.5 min-w-0 flex flex-col`}>
                          <div className={`font-bold uppercase text-[10px] tracking-wider pb-1.5 border-b border-[var(--border-subtle)] ${t.heading}`}>
                            Score Drivers, Flags &amp; Playbooks
                          </div>
                          {note && (
                            <div className="text-[11px] leading-relaxed text-amber-800 dark:text-amber-200 bg-amber-500/10 border-l-2 border-amber-500 rounded-[var(--radius-chip)] px-2.5 py-2">
                              {note}
                            </div>
                          )}
                          {r.optimizer_eligible === false && (r.rating === 'Strong Buy' || r.rating === 'Buy') && (
                            <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[var(--r-badge)] border text-[9px] font-semibold tag-mod w-fit">
                              <MetricLabel
                                label={`Optimizer Excluded: ${r.optimizer_exclusion_reason || 'Trap/Risk Shield'}`}
                                term="optimizer gate"
                                customHelp={r.optimizer_exclusion_reason || undefined}
                              />
                            </div>
                          )}
                          {(r.playbooks ?? []).length > 0 && (
                            <div className="flex flex-wrap gap-1">
                              {(r.playbooks ?? []).map((pb) => (
                                <span key={pb} data-tag-explain={pb} className="px-2 py-0.5 text-[10px] font-semibold cursor-pointer tag-playbook">
                                  {pb}
                                </span>
                              ))}
                            </div>
                          )}
                          {(r.flags ?? []).length > 0 && (
                            <div className="flex flex-wrap gap-1">
                              {(r.flags ?? []).map((fl) => (
                                <span key={fl} data-tag-explain={fl} className="px-1.5 py-0.5 text-[9px] font-medium cursor-pointer tag-sell">
                                  {fl}
                                </span>
                              ))}
                            </div>
                          )}
                          <div className="space-y-2 text-[11px] leading-relaxed flex-1">
                            {(() => {
                              const drv = extractScoreDrivers(r as any);
                              if (drv.positive.length === 0 && drv.negative.length === 0) {
                                return <div className={t.muted}>No score drivers recorded yet.</div>;
                              }
                              return (
                                <>
                                  {drv.positive.length > 0 && (
                                    <div className="space-y-1 pl-2.5 border-l-2 border-emerald-500/70">
                                      <div className={`text-[9px] font-bold uppercase tracking-wider ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                                        Positive ({drv.positive.length})
                                      </div>
                                      {drv.positive.map((d, i) => (
                                        <div key={`p-${i}`} className={isDark ? 'text-emerald-300' : 'text-emerald-700'}>
                                          + {d.label}
                                          {d.detail ? <>: <span className={t.textSecondary}>{d.detail}</span></> : null}
                                        </div>
                                      ))}
                                    </div>
                                  )}
                                  {drv.negative.length > 0 && (
                                    <div className="space-y-1 pl-2.5 border-l-2 border-rose-500/70">
                                      <div className={`text-[9px] font-bold uppercase tracking-wider ${isDark ? 'text-rose-400' : 'text-rose-700'}`}>
                                        Negative ({drv.negative.length})
                                      </div>
                                      {drv.negative.map((d, i) => (
                                        <div key={`n-${i}`} className={isDark ? 'text-rose-300' : 'text-rose-700'}>
                                          − {d.label}
                                          {d.detail ? <>: <span className={t.textSecondary}>{d.detail}</span></> : null}
                                        </div>
                                      ))}
                                    </div>
                                  )}
                                </>
                              );
                            })()}
                          </div>
                        </div>

                        <div className={`${t.subCard} p-3.5 space-y-2.5 font-mono text-[11px] tabular-nums min-w-0 flex flex-col`}>
                          <div className={`font-sans font-bold uppercase text-[10px] tracking-wider pb-1.5 border-b border-[var(--border-subtle)] ${t.heading}`}>
                            Technical &amp; Trade Snapshot
                          </div>
                          {r.action_reason && (
                            <div className={`font-sans text-[11px] leading-relaxed ${t.textSecondary}`}>{r.action_reason}</div>
                          )}
                          <div className={`grid grid-cols-2 gap-x-3 gap-y-1.5 ${t.heading}`}>
                            <div><span className={t.muted}>EMA 9/21:</span> {r.tech?.ema_9 != null ? r.tech.ema_9.toFixed(1) : '—'} / {r.tech?.ema_21 != null ? r.tech.ema_21.toFixed(1) : '—'}</div>
                            <div><span className={t.muted}>EMA 50/200:</span> {r.tech?.ema_50 != null ? r.tech.ema_50.toFixed(1) : '—'} / {r.tech?.ema_200 != null ? r.tech.ema_200.toFixed(1) : '—'}</div>
                            <div><span className={t.muted}>RSI / ATR:</span> {r.tech?.rsi_14 != null ? r.tech.rsi_14.toFixed(1) : '—'} / {r.tech?.atr_14 != null ? r.tech.atr_14.toFixed(2) : (r.atr_14 != null ? r.atr_14.toFixed(2) : '—')}</div>
                            <div><span className={t.muted}>MACD Hist:</span> {r.tech?.macd_hist != null ? r.tech.macd_hist.toFixed(2) : '—'}</div>
                            <div><span className={t.muted}>BB L/U:</span> {r.tech?.bb_lower != null ? r.tech.bb_lower.toFixed(1) : '—'} / {r.tech?.bb_upper != null ? r.tech.bb_upper.toFixed(1) : '—'}</div>
                            <div><MetricLabel label="52W / VCP:" term="vcp" className={t.muted} /> {r.pct_from_52w_high != null ? `${r.pct_from_52w_high.toFixed(1)}%` : '—'} / {r.vcp_tightness != null ? r.vcp_tightness.toFixed(2) : '—'}</div>
                            <div>
                              <span className={t.muted}>Upside / Risk:</span>{' '}
                              <span className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>
                                {r.net_upside_pct != null ? `${r.net_upside_pct > 0 ? '+' : ''}${r.net_upside_pct.toFixed(1)}%` : '—'}
                              </span>{' '}
                              /{' '}
                              <span className={isDark ? 'text-rose-400' : 'text-rose-700'}>
                                {r.net_risk_pct != null ? `${r.net_risk_pct.toFixed(1)}%` : '—'}
                              </span>
                            </div>
                            <div title={formatExactLkr(r.avg_daily_turnover)}><MetricLabel label="Avg TOV:" term="avg tov" className={t.muted} /> {fmtCompactLkr(r.avg_daily_turnover)}</div>
                            <div><MetricLabel label="Cash Conv:" term="ccr" className={t.muted} /> {r.cash_conversion != null ? `${r.cash_conversion.toFixed(2)}x` : '—'}</div>
                            {!isFin && (
                              <>
                                <div><span className={t.muted}>ROIC / ROCE:</span> {r.roic != null ? `${r.roic.toFixed(1)}%` : '—'} / {r.roce != null ? `${r.roce.toFixed(1)}%` : '—'}</div>
                                <div><span className={t.muted}>EV/EBIT(DA):</span> {r.ev_ebit != null ? `${r.ev_ebit.toFixed(1)}x` : '—'} / {r.ev_ebitda != null ? `${r.ev_ebitda.toFixed(1)}x` : '—'}</div>
                                <div><span className={t.muted}>FCF / IntCov:</span> {r.fcf_yield != null ? `${r.fcf_yield.toFixed(1)}%` : '—'} / {r.interest_coverage != null ? `${r.interest_coverage.toFixed(1)}x` : '—'}</div>
                                <div><MetricLabel label="Z'' / F:" term="altman z''" className={t.muted} /> {r.altman_z2 != null ? r.altman_z2.toFixed(2) : '—'} / {r.piotroski_f != null ? `${r.piotroski_f}/9` : '—'}</div>
                              </>
                            )}
                          </div>
                        </div>

                        <div className={`${t.subCard} p-3.5 space-y-2.5 min-w-0 flex flex-col`}>
                          <div className="flex flex-wrap items-center justify-between gap-1.5 pb-1.5 border-b border-[var(--border-subtle)]">
                            <span className={`font-bold uppercase text-[10px] tracking-wider ${t.heading}`}>
                              Qualitative Scan &amp; Summary
                            </span>
                            {(r.qual_provider_model || r.qual_scanned_at) && (
                              <span className={`text-[9px] font-mono ${t.muted}`}>
                                {r.qual_provider_model || ''}{r.qual_scanned_at ? ` · ${String(r.qual_scanned_at).slice(0, 10)}` : ''}
                              </span>
                            )}
                          </div>
                          {r.overall_risk_level ? (
                            <>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <StatusBadge variant={qualRiskVariant(r.overall_risk_level)}>
                                  {r.overall_risk_level}
                                </StatusBadge>
                                {(r.red_flag_count ?? 0) > 0 && (
                                  <StatusBadge variant="rose">{r.red_flag_count} Red Flags</StatusBadge>
                                )}
                                {r.has_material_one_off && (
                                  <StatusBadge
                                    variant="amber"
                                    title={formatExactLkr(r.qual_total_one_off_net_lkr)}
                                  >
                                    One-Offs {r.qual_total_one_off_net_lkr != null ? fmtCompactLkr(r.qual_total_one_off_net_lkr) : 'Material'}
                                  </StatusBadge>
                                )}
                              </div>
                              <p className={`text-[11px] leading-relaxed whitespace-normal ${t.textSecondary}`}>
                                {r.qual_summary_short || 'Qualitative scan completed.'}
                              </p>
                              {(r.qual_red_flags?.length ?? 0) > 0 && (
                                <div className="space-y-1 pl-2.5 border-l-2 border-rose-500/70 text-[10px] leading-relaxed">
                                  <div className={`font-bold uppercase ${isDark ? 'text-rose-400' : 'text-rose-700'}`}>Qual Red Flags ({r.qual_red_flags!.length})</div>
                                  {r.qual_red_flags!.map((rf, i) => (
                                    <div key={`qrf-${i}`} className={t.textSecondary}>
                                      ! {typeof rf === 'string' ? rf : (rf?.summary || rf?.label || rf?.quote || JSON.stringify(rf))}
                                    </div>
                                  ))}
                                </div>
                              )}
                              {(r.qual_one_off_items?.length ?? 0) > 0 && (
                                <div className="space-y-1 pl-2.5 border-l-2 border-amber-500/70 text-[10px] leading-relaxed">
                                  <div className={`font-bold uppercase ${isDark ? 'text-amber-400' : 'text-amber-700'}`}>One-Off Items ({r.qual_one_off_items!.length})</div>
                                  {r.qual_one_off_items!.map((oi, i) => (
                                    <div key={`qoo-${i}`} className={t.textSecondary} title={typeof oi === 'object' && oi?.amount_lkr != null ? formatExactLkr(Number(oi.amount_lkr)) : undefined}>
                                      • {typeof oi === 'string' ? oi : `${oi?.label || oi?.summary || oi?.item || 'Item'}${oi?.amount_lkr != null ? ` (${fmtCompactLkr(Number(oi.amount_lkr))})` : ''}`}
                                    </div>
                                  ))}
                                </div>
                              )}
                              {(r.qual_catalysts?.length ?? 0) > 0 && (
                                <div className="space-y-1 pl-2.5 border-l-2 border-emerald-500/70 text-[10px] leading-relaxed">
                                  <div className={`font-bold uppercase ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>Catalysts ({r.qual_catalysts!.length})</div>
                                  {r.qual_catalysts!.map((cat, i) => (
                                    <div key={`qc-${i}`} className={t.textSecondary}>
                                      + {typeof cat === 'string' ? cat : (cat?.summary || cat?.label || cat?.quote || JSON.stringify(cat))}
                                    </div>
                                  ))}
                                </div>
                              )}
                            </>
                          ) : (
                            <p className={`text-[11px] ${t.muted}`}>No qualitative report scan synced yet.</p>
                          )}
                        </div>
                      </div>

                      {/* 3. Execution Plan, Valuation, Longitudinal & 1Y Macro Strip */}
                      <div className={`${t.subCard} p-2.5 space-y-2`}>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className={`text-[10px] font-bold uppercase tracking-wider ${t.heading}`}>
                              CSE Trader Execution Card
                            </span>
                            {r.action_status && (
                              <StatusBadge semanticClass={actionTagClass(r.action_status)}>
                                {r.action_status}
                              </StatusBadge>
                            )}
                            {r.market_stage && (
                              <StatusBadge semanticClass={stageTagClass(r.market_stage)}>
                                {r.market_stage}
                              </StatusBadge>
                            )}
                            <DualConvictionBadges row={r as any} />
                          </div>
                        </div>
                        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-[11px] font-mono tabular-nums">
                          <div>
                            <div className={t.microLabel}>Entry Zone</div>
                            <div className={`font-bold ${t.heading}`}>
                              {r.entry_zone_low != null && r.entry_zone_high != null
                                ? `${r.entry_zone_low.toFixed(2)} - ${r.entry_zone_high.toFixed(2)}`
                                : '—'}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}>Stop-Loss</div>
                            <div className={isDark ? 'font-bold text-rose-400' : 'font-bold text-rose-700'}>
                              {r.stop_loss != null ? `Rs. ${r.stop_loss.toFixed(2)}` : '—'}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}>Target Price</div>
                            <div className={isDark ? 'font-bold text-emerald-400' : 'font-bold text-emerald-700'}>
                              {r.target_price != null ? `Rs. ${r.target_price.toFixed(2)}` : '—'}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}><MetricLabel label="Net R:R" term="net r:r" /></div>
                            <div className={`font-bold ${t.heading}`}>
                              {r.net_rr_ratio != null && r.net_rr_ratio > 0 ? (
                                `${r.net_rr_ratio.toFixed(2)}x`
                              ) : (
                                <span
                                  className={`${pillCls} ${getBadgeClass('slate', isDark)} font-normal inline-flex items-center gap-1`}
                                  title={`Trade Net R:R unavailable: ${r.net_rr_block_reason || 'No Stop/Target'}`}
                                >
                                  <MetricLabel
                                    label={r.net_rr_block_reason || 'No Target'}
                                    term={r.net_rr_block_reason || 'no fv'}
                                  />
                                </span>
                              )}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}><MetricLabel label="RS vs ASPI" term="rs rating" /></div>
                            <div className={`font-bold ${t.heading}`}>
                              {r.rs_rating != null ? `RS ${r.rs_rating}` : '—'}
                              {r.rs_vs_aspi_63d_pct != null
                                ? ` (${r.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${r.rs_vs_aspi_63d_pct.toFixed(1)}%)`
                                : ''}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}><MetricLabel label="10D Accum" term="10d accum" /></div>
                            <div className={`font-bold ${t.heading}`}>
                              {r.accum_ratio_10d != null ? `${r.accum_ratio_10d.toFixed(2)}x` : '—'}
                            </div>
                          </div>
                          <div>
                            <div className={t.microLabel}>52W High Prox</div>
                            <div className={`font-bold ${t.heading}`}>
                              {r.pct_from_52w_high != null ? `${r.pct_from_52w_high.toFixed(1)}%` : '—'}
                            </div>
                          </div>
                        </div>
                        <QuantInsightsStrip row={r as any} />
                        {(r.macro_price_bear != null || r.macro_price_base != null || r.macro_price_bull != null || r.macro_risk_level) && (
                          <div className={`mt-2 pt-2 border-t ${isDark ? 'border-white/10' : 'border-slate-200'} flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono tabular-nums`}>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className={`font-sans font-bold uppercase tracking-wider ${t.muted}`}>
                                <MetricLabel label="1Y Macro-Conditioned Range" term="1y macro range" />{' '}
                                <span className="font-normal normal-case opacity-75">(≠ Intrinsic FV)</span>
                              </span>
                              <span className={isDark ? 'text-rose-400 font-semibold' : 'text-rose-700 font-semibold'}>
                                Bear {r.macro_price_bear != null ? `Rs. ${r.macro_price_bear.toFixed(2)}` : '—'}
                              </span>
                              <span className={`font-bold ${t.heading}`}>
                                Base {r.macro_price_base != null ? `Rs. ${r.macro_price_base.toFixed(2)}` : '—'}
                              </span>
                              <span className={isDark ? 'text-emerald-400 font-semibold' : 'text-emerald-700 font-semibold'}>
                                Bull {r.macro_price_bull != null ? `Rs. ${r.macro_price_bull.toFixed(2)}` : '—'}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                              {r.macro_downside_risk_pct != null && (
                                <span className={t.muted}>
                                  95% Risk:{' '}
                                  <strong className={isDark ? 'text-rose-400' : 'text-rose-700'}>
                                    -{r.macro_downside_risk_pct.toFixed(1)}%
                                  </strong>
                                </span>
                              )}
                              {r.macro_upside_pct != null && r.macro_downside_pct != null && (
                                <span className={t.muted}>
                                  Up/Dn:{' '}
                                  <strong className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>
                                    {r.macro_upside_pct > 0 ? '+' : ''}{r.macro_upside_pct.toFixed(1)}%
                                  </strong>
                                  {' / '}
                                  <strong className={isDark ? 'text-rose-400' : 'text-rose-700'}>
                                    {r.macro_downside_pct > 0 ? '+' : ''}{r.macro_downside_pct.toFixed(1)}%
                                  </strong>
                                </span>
                              )}
                              {r.macro_return_shift_pct != null && (
                                <span className={t.muted}>
                                  Ret Shift:{' '}
                                  <strong className={t.heading}>
                                    {r.macro_return_shift_pct > 0 ? '+' : ''}{r.macro_return_shift_pct.toFixed(2)}%
                                  </strong>
                                </span>
                              )}
                              {r.macro_risk_reward_ratio != null && (
                                <span className={t.muted}>
                                  Macro 1Y R:R:{' '}
                                  <strong className={t.heading}>{r.macro_risk_reward_ratio.toFixed(2)}x</strong>
                                </span>
                              )}
                              {applySlMacro && r.base_composite != null && r.composite != null && (
                                <span className={t.muted}>
                                  Base→Final:{' '}
                                  <strong className={t.heading}>
                                    {r.base_composite.toFixed(1)}→{r.composite.toFixed(1)}
                                  </strong>
                                  {r.macro_adjustment_pts != null
                                    ? ` (${r.macro_adjustment_pts >= 0 ? '+' : ''}${r.macro_adjustment_pts.toFixed(1)})`
                                    : ''}
                                </span>
                              )}
                              {!applySlMacro && (
                                <span className={t.muted}>Macro OFF (Base shown)</span>
                              )}
                              {applySlMacro && r.base_rating && r.base_rating !== r.rating && (
                                <StatusBadge variant="amber">
                                  {r.base_rating} → {r.rating}
                                </StatusBadge>
                              )}
                              {r.macro_risk_level && (
                                <StatusBadge
                                  variant={
                                    r.macro_risk_level === 'Low'
                                      ? 'emerald'
                                      : r.macro_risk_level === 'Moderate'
                                        ? 'blue'
                                        : r.macro_risk_level === 'Elevated'
                                          ? 'amber'
                                          : 'rose'
                                  }
                                >
                                  Risk: {r.macro_risk_level}
                                </StatusBadge>
                              )}
                              {r.macro_coverage != null && (
                                <span className={t.muted}>
                                  Cov: <strong className={t.heading}>{Math.round(r.macro_coverage * 100)}%</strong>
                                </span>
                              )}
                              {r.macro_regime_version && (
                                <span className={`${t.muted} opacity-80`}>{r.macro_regime_version}</span>
                              )}
                            </div>
                            {r.macro_drivers && (
                              <div className={`w-full text-[10px] font-sans ${t.muted}`}>
                                Macro Drivers: {r.macro_drivers}
                              </div>
                            )}
                          </div>
                        )}
                        {(r.valuation_models || r.base_mos_pct != null) && (
                          <div className={`mt-2 pt-2 border-t ${isDark ? 'border-white/10' : 'border-slate-200'} flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] font-mono tabular-nums`}>
                            <span className={`font-sans font-bold uppercase tracking-wider ${t.muted}`}>
                              Fair Value Models {r.fair_value_source ? `(${r.fair_value_source})` : ''}
                            </span>
                            {r.base_mos_pct != null && r.margin_of_safety_pct != null && Math.abs(r.base_mos_pct - r.margin_of_safety_pct) >= 0.1 && (
                              <span className={t.muted}>
                                Base MoS: <strong className={t.heading}>{r.base_mos_pct > 0 ? '+' : ''}{r.base_mos_pct.toFixed(1)}%</strong>
                              </span>
                            )}
                            {r.valuation_models && Object.entries(r.valuation_models).map(([mk, mv]) => {
                              if (!mv || mv.value == null) return null;
                              const labelMap: Record<string, string> = {
                                graham: 'Graham',
                                ncavps: 'NCAV',
                                lynch: 'Lynch',
                                ddm: 'DDM',
                                justified_pb: 'Justified P/B',
                                sector_pe: 'Sector P/E',
                              };
                              return (
                                <span key={mk} className={t.muted}>
                                  {labelMap[mk] || mk}: <strong className={t.heading}>Rs. {Number(mv.value).toFixed(2)}</strong>
                                  {mv.source ? ` (${mv.source})` : ''}
                                </span>
                              );
                            })}
                          </div>
                        )}
                        {(() => {
                          const metricEntries = r.drivers_json?.metrics
                            ? Object.entries(r.drivers_json.metrics)
                                .filter(([, v]) => v !== null && v !== undefined && v !== '')
                                .sort(([a], [b]) => a.localeCompare(b))
                            : [];
                          const q = drawerMetricFilter.trim().toLowerCase();
                          const filteredEntries = q
                            ? metricEntries.filter(([mk]) => mk.toLowerCase().includes(q) || mk.replace(/_/g, ' ').toLowerCase().includes(q))
                            : metricEntries;
                          const pillarCount = r.pillars ? Object.keys(r.pillars).length : 0;
                          return (
                            <AuditDrawer
                              className="mt-2"
                              title="All Computed Metrics & Pillar Breakdown"
                              countLabel={`${pillarCount} pillars · ${metricEntries.length} metrics`}
                              searchable={metricEntries.length > 0}
                              searchValue={drawerMetricFilter}
                              onSearchChange={setDrawerMetricFilter}
                              searchPlaceholder="Filter computed metrics..."
                            >
                              <div className="space-y-2.5 text-[10px] font-mono tabular-nums">
                                {r.pillars && (
                                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
                                    {Object.entries(r.pillars).map(([pk, pv]: [string, any]) => (
                                      <div key={pk} className="rounded-[var(--r-badge)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-2">
                                        <div className="flex items-center justify-between font-sans">
                                          <span className={`font-bold uppercase ${t.heading}`}>{pv?.label || pk}</span>
                                          <span className={`font-mono font-bold ${t.heading}`}>{pv?.score != null ? Number(pv.score).toFixed(1) : '—'}</span>
                                        </div>
                                        <div className={`${t.muted} mt-0.5`}>
                                          Wt {pv?.effective_weight != null ? `${Number(pv.effective_weight).toFixed(0)}%` : '—'} · Cov {pv?.coverage != null ? `${Math.round(Number(pv.coverage) * 100)}%` : '—'} ({pv?.usable_count ?? 0}/{pv?.total_count ?? 0})
                                        </div>
                                      </div>
                                    ))}
                                  </div>
                                )}
                                {filteredEntries.length > 0 ? (
                                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-x-3 gap-y-1">
                                    {filteredEntries.map(([mk, mv]) => (
                                      <div key={mk} className="flex justify-between gap-1 border-b border-[var(--border-subtle)]/50 py-0.5">
                                        <span className={`${t.muted} truncate`} title={mk}>{mk.replace(/_/g, ' ')}</span>
                                        <strong className={t.heading} title={typeof mv === 'number' && Math.abs(mv) >= 1_000_000 ? formatExactLkr(mv) : undefined}>
                                          {typeof mv === 'number'
                                            ? Math.abs(mv) >= 1_000_000
                                              ? fmtCompactLkr(mv)
                                              : mv.toFixed(2)
                                            : String(mv)}
                                        </strong>
                                      </div>
                                    ))}
                                  </div>
                                ) : metricEntries.length > 0 ? (
                                  <div className={t.muted}>No metrics match &ldquo;{drawerMetricFilter}&rdquo;.</div>
                                ) : null}
                              </div>
                            </AuditDrawer>
                          );
                        })()}
                      </div>

                      {/* 4. Compact Bottom Flags & Key Metrics Bar */}
                      <div className={`flex flex-wrap items-center justify-between gap-3 pt-1.5 border-t ${t.border}`}>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className={`text-[10px] font-bold uppercase ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                              Green Flags:
                            </span>
                            {r.green_flags && r.green_flags.length > 0 ? (
                              r.green_flags.map((gf) => (
                                <StatusBadge key={gf} variant="emerald">+ {gf}</StatusBadge>
                              ))
                            ) : (
                              <span className={`text-[10px] ${t.muted}`}>None</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className={`text-[10px] font-bold uppercase ${isDark ? 'text-rose-400' : 'text-rose-700'}`}>
                              Red Flags:
                            </span>
                            {r.red_flags && r.red_flags.length > 0 ? (
                              r.red_flags.map((rf) => (
                                <StatusBadge key={rf} variant="rose">! {rf}</StatusBadge>
                              ))
                            ) : (
                              <span className={`text-[10px] ${t.muted}`}>None</span>
                            )}
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] font-mono tabular-nums">
                          <span><span className={`font-sans mr-1 ${t.muted}`}>Parent P/B:</span><strong className={t.heading}>{(r.parent_pb ?? r.pb) != null ? `${(r.parent_pb ?? r.pb)!.toFixed(2)}x` : '—'}</strong></span>
                          <span><span className={`font-sans mr-1 ${t.muted}`}>ROE:</span><strong className={t.heading}>{(r.roe ?? r.tv_roe) != null ? `${(r.roe ?? r.tv_roe)!.toFixed(1)}%` : '—'}</strong></span>
                          <span><span className={`font-sans mr-1 ${t.muted}`}>Div %:</span><strong className={t.heading}>{(r.dividend_yield ?? r.tv_div_yield) != null ? `${(r.dividend_yield ?? r.tv_div_yield)!.toFixed(2)}%` : '—'}</strong></span>
                          <span><span className={`font-sans mr-1 ${t.muted}`}>Cash Conv:</span><strong className={t.heading}>{r.cash_conversion != null ? `${r.cash_conversion.toFixed(2)}x` : '—'}</strong></span>
                          <span className="inline-flex items-center gap-1">
                            <span className={`font-sans ${t.muted}`}>Qual Scan:</span>
                            {r.overall_risk_level ? (
                              <StatusBadge variant={qualRiskVariant(r.overall_risk_level)}>
                                {r.overall_risk_level}
                              </StatusBadge>
                            ) : (
                              <strong className={t.muted}>—</strong>
                            )}
                          </span>
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
                </Fragment>
                );
              })
            )}
          </tbody>
        </table>
      </div>
      </>
        );
      })()}
      </>
      )}
      <DataSyncHubModal
        open={syncHubOpen}
        onClose={() => setSyncHubOpen(false)}
        onDataChanged={() => {
          void fetchScreener();
          fetch('/api/pipelines/reconciliation')
            .then((r) => (r.ok ? r.json() : null))
            .then((d) => setReconciliation(d))
            .catch(() => null);
        }}
        onOpenCloudSync={() => window.dispatchEvent(new CustomEvent('cse-open-cloud-sync'))}
      />

      {compareTray.length > 0 && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-40 flex flex-wrap items-center gap-2 px-3.5 py-2 rounded-[var(--r-card)] border border-[var(--border-strong)] bg-[var(--bg-elevated)] shadow-2xl text-xs font-mono">
          <GitCompare size={13} className="text-[var(--accent-text)] shrink-0" />
          {compareTray.map((sym) => (
            <span key={sym} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[var(--r-badge)] bg-[var(--accent-soft)] text-[var(--accent-text)] font-semibold">
              {sym}
              <button type="button" onClick={() => toggleCompare(sym)} aria-label={`Remove ${sym}`} className="hover:opacity-75">
                <X size={10} />
              </button>
            </span>
          ))}
          <button
            type="button"
            onClick={() => setCompareOpen(true)}
            className="px-2.5 py-1 text-[10px] uppercase btn-primary font-semibold"
          >
            Compare ({compareTray.length})
          </button>
          <button
            type="button"
            onClick={() => { setCompareTray([]); setCompareOpen(false); }}
            className="px-2 py-1 text-[10px] uppercase btn-secondary"
          >
            Clear
          </button>
        </div>
      )}

      {compareOpen && compareTray.length > 0 && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={() => setCompareOpen(false)}>
          <div
            className={`${t.card} w-full max-w-5xl max-h-[85vh] overflow-auto p-4 space-y-3`}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2">
              <div className={`text-sm font-bold uppercase tracking-wider ${t.heading}`}>
                Side-by-Side Comparison ({compareTray.length})
              </div>
              <button type="button" onClick={() => setCompareOpen(false)} className={`px-2.5 py-1 text-[10px] uppercase ${t.secondaryBtn}`}>
                Close
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono border-collapse tabular-nums">
                <thead>
                  <tr className={`border-b ${t.border}`}>
                    <th className={`sticky left-0 z-10 text-left py-2 pr-3 font-sans ${t.muted} ${isDark ? 'bg-[#14161b]' : 'bg-white'}`}>Metric</th>
                    {compareTray.map((sym) => (
                      <th key={sym} className={`text-right py-2 px-3 whitespace-nowrap ${t.heading}`}>{sym}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {(() => {
                    const rowMap = new Map(getDisplayedItems().map((x) => [x.symbol, x]));
                    const cols = compareTray.map((s) => rowMap.get(s) || items.find((x) => x.symbol === s));
                    const metrics: Array<{
                      lbl: string;
                      fn: (x: ScreenerRow | undefined) => string;
                      num?: (x: ScreenerRow | undefined) => number | null | undefined;
                      best?: 'max' | 'min';
                    }> = [
                      { lbl: 'Price (LKR)', fn: (x) => x?.price != null ? `Rs. ${x.price.toFixed(2)}` : 'Not reported', num: (x) => x?.price, best: 'min' },
                      { lbl: 'Fair Value', fn: (x) => x?.fair_value != null ? `Rs. ${x.fair_value.toFixed(2)}` : 'No FV', num: (x) => x?.fair_value, best: 'max' },
                      { lbl: 'MoS %', fn: (x) => x?.margin_of_safety_pct != null ? `${x.margin_of_safety_pct > 0 ? '+' : ''}${x.margin_of_safety_pct.toFixed(1)}%` : 'No FV', num: (x) => x?.margin_of_safety_pct, best: 'max' },
                      { lbl: 'Rating', fn: (x) => x?.rating || 'No data' },
                      { lbl: 'Safety', fn: (x) => x?.safety_grade || '—' },
                      { lbl: 'Composite', fn: (x) => x?.composite != null ? `${x.composite.toFixed(1)} / 100` : 'No score', num: (x) => x?.composite, best: 'max' },
                      { lbl: 'Inv Conviction', fn: (x) => x?.investor_conviction_score != null ? x.investor_conviction_score.toFixed(1) : '—', num: (x) => x?.investor_conviction_score, best: 'max' },
                      { lbl: 'Trader Setup', fn: (x) => x?.trader_setup_score != null ? x.trader_setup_score.toFixed(1) : '—', num: (x) => x?.trader_setup_score, best: 'max' },
                      { lbl: 'P/E (TTM)', fn: (x) => x?.pe != null ? `${x.pe.toFixed(1)}x` : 'N/A', num: (x) => (x?.pe != null && x.pe > 0 ? x.pe : null), best: 'min' },
                      { lbl: 'P/B', fn: (x) => x?.pb != null ? `${x.pb.toFixed(2)}x` : 'N/A', num: (x) => (x?.pb != null && x.pb > 0 ? x.pb : null), best: 'min' },
                      { lbl: 'ROE %', fn: (x) => x?.roe != null ? `${x.roe.toFixed(1)}%` : 'N/A', num: (x) => x?.roe, best: 'max' },
                      { lbl: 'Dividend Yield %', fn: (x) => x?.dividend_yield != null ? `${x.dividend_yield.toFixed(2)}%` : '0.00%', num: (x) => x?.dividend_yield, best: 'max' },
                      { lbl: 'Net R:R', fn: (x) => x?.net_rr_ratio != null && x.net_rr_ratio > 0 ? `${x.net_rr_ratio.toFixed(2)}x` : (x?.net_rr_block_reason || 'Blocked'), num: (x) => (x?.net_rr_ratio != null && x.net_rr_ratio > 0 ? x.net_rr_ratio : null), best: 'max' },
                      { lbl: 'Macro Score', fn: (x) => x?.macro_stance ? `${x.macro_stance} (${x.macro_impact_score?.toFixed(1) ?? '—'})` : '—', num: (x) => x?.macro_impact_score, best: 'max' },
                      { lbl: '1Y Macro Base', fn: (x) => x?.macro_price_base != null ? `Rs. ${x.macro_price_base.toFixed(2)}` : '—', num: (x) => x?.macro_price_base, best: 'max' },
                      { lbl: 'Macro Risk', fn: (x) => x?.macro_risk_level || '—' },
                      { lbl: 'Stage', fn: (x) => x?.market_stage || '—' },
                    ];
                    return metrics.map((m) => {
                      const vals = m.num ? cols.map((c) => { const n = m.num!(c); return n != null && Number.isFinite(n) ? n : null; }) : [];
                      const finiteVals = vals.filter((v): v is number => v != null);
                      const bestVal =
                        m.best && finiteVals.length >= 2
                          ? m.best === 'max'
                            ? Math.max(...finiteVals)
                            : Math.min(...finiteVals)
                          : null;
                      return (
                        <tr key={m.lbl} className={t.tableRowHover}>
                          <td className={`sticky left-0 z-10 py-2 pr-3 font-sans whitespace-nowrap ${t.muted} ${isDark ? 'bg-[#14161b]' : 'bg-white'}`}>{m.lbl}</td>
                          {cols.map((c, idx) => {
                            const isBest = bestVal != null && vals[idx] != null && vals[idx] === bestVal;
                            return (
                              <td
                                key={`${m.lbl}-${idx}`}
                                className={`py-2 px-3 text-right whitespace-nowrap ${
                                  isBest
                                    ? isDark
                                      ? 'text-emerald-300 bg-emerald-500/10 font-bold'
                                      : 'text-emerald-800 bg-emerald-50 font-bold'
                                    : t.heading
                                }`}
                              >
                                {m.fn(c)}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    });
                  })()}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
      <MacroReferenceModal target={macroRefTarget} onClose={() => setMacroRefTarget(null)} isDark={t.isDark} />
    </PageShell>
  );
}
