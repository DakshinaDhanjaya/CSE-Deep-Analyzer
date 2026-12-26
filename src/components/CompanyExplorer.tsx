import { useEffect, useState } from 'react';
import { Search, Activity, AlertCircle, CheckCircle, RefreshCw, Sparkles, X, Pencil } from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, Tooltip as RechartsTooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import ReportExtractor from './ReportExtractor.js';
import ReportCompletenessModal from './ReportCompletenessModal.js';
import CompanySearchInput from './CompanySearchInput.js';
import SignalView from './SignalView.js';
import TradingViewTechnicalChart, {
  DEFAULT_INDICATOR_CONFIG,
  loadSavedIndicatorConfig,
  saveIndicatorConfig,
  type IndicatorConfig,
} from './TradingViewTechnicalChart.js';
import {
  ExplorerDriversAndLongitudinal,
  ExplorerExecutiveStrip,
  ExplorerMacroCard,
  ExplorerRadarAndPillars,
} from './explorer/ExplorerOverviewSections.js';
import ExplorerTechnicalMatrix from './explorer/ExplorerTechnicalMatrix.js';
import ExplorerFinancialsTab from './explorer/ExplorerFinancialsTab.js';
import ExplorerRatiosNewsTab from './explorer/ExplorerRatiosNewsTab.js';
import ExplorerValuationTab from './explorer/ExplorerValuationTab.js';
import {
  Company,
  ExplorerValuationInputs,
  FairValueSummary,
  FinancialData,
  MacroImpactSummary,
  QualitativeScanResponse,
  RatiosNewsResponse,
  ScoreRecord,
  TechConfluence,
  TraderRadarSummary,
  TvSignalReference,
  UnitMultiplier,
  UnitsSource,
} from '../types.js';
import TraderRadarCard from './ui/TraderRadarCard.js';
import { getChartTheme } from '../lib/theme.js';
import { type BadgeVariant, getBadgeClass, useThemeTokens } from '../theme.js';
import {
  KpiCard,
  PageHeader,
  PageShell,
  StatusBadge,
  getTechBadgeVariant,
} from './ui/PagePrimitives.js';

type ExplorerTab = 'overview' | 'signal' | 'technical' | 'financials' | 'ratios' | 'ingest' | 'valuation';

function unitBadge(source?: UnitsSource, needsConfirm?: boolean, mult?: number): { text: string; variant: BadgeVariant } {
  const multLabel = mult === 1000000 ? 'Rs. Mn' : mult === 1000 ? "Rs. '000" : 'Rs.';
  if (needsConfirm || source === 'legacy_unverified') {
    return { text: `Unconfirmed (${multLabel})`, variant: 'amber' };
  }
  if (source === 'auto') {
    return { text: `Auto-detected (${multLabel})`, variant: 'blue' };
  }
  if (source === 'extracted') {
    return { text: `Extracted (${multLabel})`, variant: 'emerald' };
  }
  return { text: `Manual (${multLabel})`, variant: 'slate' };
}

interface CompanyExplorerProps {
  initialSymbol?: string | null;
  initialTab?: ExplorerTab;
  onOpenMethodology?: () => void;
  onSymbolChange?: (symbol: string, tab: ExplorerTab) => void;
  onSubTabChange?: (tab: ExplorerTab) => void;
}

export default function CompanyExplorer({
  initialSymbol,
  initialTab = 'overview',
  onOpenMethodology,
  onSymbolChange,
  onSubTabChange,
}: CompanyExplorerProps) {
  const [companies, setCompanies] = useState<Company[]>([]);
  const t = useThemeTokens();
  const chart = getChartTheme(t.isDark ? 'dark' : 'light');
  const [search, setSearch] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [tickerSyncMap, setTickerSyncMap] = useState<Record<string, { pending: number; failed: number }>>({});

  useEffect(() => {
    const loadSync = async () => {
      try {
        const res = await fetch('/api/sync/status');
        if (res.ok) {
          const d = await res.json();
          setTickerSyncMap(d?.per_ticker || {});
        }
      } catch {
        // ignore when offline
      }
    };
    void loadSync();
    const onDirty = () => void loadSync();
    window.addEventListener('cse:sync-dirty', onDirty);
    return () => window.removeEventListener('cse:sync-dirty', onDirty);
  }, [selectedSymbol]);

  const [companyInfo, setCompanyInfo] = useState<any>(null);
  const [chartData, setChartData] = useState<any>(null);
  const [announcements, setAnnouncements] = useState<any>(null);

  const [historicalData, setHistoricalData] = useState<FinancialData[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offlineBanner, setOfflineBanner] = useState(false);

  const [selectedReport, setSelectedReport] = useState<FinancialData | null>(null);
  const [confirmMultiplier, setConfirmMultiplier] = useState<UnitMultiplier>(1000);
  const [confirmingUnits, setConfirmingUnits] = useState(false);
  const [autoVerifying, setAutoVerifying] = useState(false);
  const [autoVerifyFeedback, setAutoVerifyFeedback] = useState<{ ok: boolean; message: string } | null>(null);
  const [onlyNeedsUnitConfirm, setOnlyNeedsUnitConfirm] = useState(false);
  const [finPeriodFilter, setFinPeriodFilter] = useState<'Annual' | 'Quarterly' | 'All'>('Annual');
  const [finLevelFilter, setFinLevelFilter] = useState<'Group' | 'Company'>('Group');
  const [finUnit, setFinUnit] = useState<'Mn' | 'K'>('Mn');
  const [ratiosNews, setRatiosNews] = useState<RatiosNewsResponse | null>(null);
  const [ratiosNewsLoading, setRatiosNewsLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<ExplorerTab>(initialTab);
  const [techSignals, setTechSignals] = useState<any>(null);
  const [tvFundamentals, setTvFundamentals] = useState<any>(null);
  const [fairValueSummary, setFairValueSummary] = useState<FairValueSummary | null>(null);
  const [signalScore, setSignalScore] = useState<ScoreRecord | null>(null);
  const [tvReference, setTvReference] = useState<TvSignalReference | null>(null);
  const [valuationInputs, setValuationInputs] = useState<ExplorerValuationInputs | null>(null);
  const [optimizerEligible, setOptimizerEligible] = useState<boolean | null>(null);
  const [optimizerExclusionReason, setOptimizerExclusionReason] = useState<string | null>(null);
  const [dbLatestPrice, setDbLatestPrice] = useState<{ close: number; date: string } | null>(null);
  const [signalReportPeriod, setSignalReportPeriod] = useState<string | null>(null);
  const [techConfluence, setTechConfluence] = useState<TechConfluence | null>(null);
  const [traderRadar, setTraderRadar] = useState<TraderRadarSummary | null>(null);
  const [macroImpact, setMacroImpact] = useState<MacroImpactSummary | null>(null);
  const [indicatorConfig, setIndicatorConfig] = useState<IndicatorConfig>(() => loadSavedIndicatorConfig());
  const [qualData, setQualData] = useState<QualitativeScanResponse | null>(null);
  const [qualScanning, setQualScanning] = useState(false);
  const [qualError, setQualError] = useState<string | null>(null);

  useEffect(() => {
    fetch('/api/companies')
      .then(async (r) => {
        const text = await r.text();
        let data: any;
        try {
          data = JSON.parse(text);
        } catch {
          throw new Error('Server returned an invalid response (not JSON)');
        }
        if (r.ok && Array.isArray(data)) {
          setCompanies(data);
        } else if (data.error) {
          setError('Database Error: ' + data.error);
        }
      })
      .catch((err) => console.error(err));
  }, []);

  useEffect(() => {
    if (activeTab !== 'technical' || !selectedSymbol) return;
    fetch(`/api/pipelines/technical-signals/${encodeURIComponent(selectedSymbol)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setTechSignals(d?.latest || null))
      .catch(() => setTechSignals(null));
    fetch(`/api/signals/${encodeURIComponent(selectedSymbol)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        setFairValueSummary(d?.fair_value_summary ?? null);
        setSignalScore(d?.score ?? null);
        setTvReference(d?.tv_reference ?? null);
        setValuationInputs(d?.valuation_inputs ?? null);
        setOptimizerEligible(typeof d?.optimizer_eligible === 'boolean' ? d.optimizer_eligible : null);
        setOptimizerExclusionReason(d?.optimizer_exclusion_reason ?? null);
        setDbLatestPrice(d?.latest_price ?? null);
        setSignalReportPeriod(d?.score?.report_period_used ?? null);
        setTechConfluence(d?.tech_confluence ?? null);
        setTraderRadar(d?.trader_radar ?? null);
        setMacroImpact(d?.macro_impact ? { ...d.macro_impact, sector: d?.company?.sector } : null);
      })
      .catch(() => setTechConfluence(null));
  }, [activeTab, selectedSymbol]);

  const fetchFinancials = async (symbol: string) => {
    try {
      const res = await fetch(`/api/financials/${encodeURIComponent(symbol)}`);
      const text = await res.text();
      let data: any;
      try {
        data = JSON.parse(text);
      } catch {
        throw new Error('Invalid response format');
      }

      if (data.error) {
        setHistoricalData([]);
      } else {
        setHistoricalData(Array.isArray(data) ? data : []);
      }
    } catch (err) {
      console.error(err);
      setHistoricalData([]);
    }
  };

  const selectCompany = async (symbol: string, targetTab: ExplorerTab = 'overview', notifyParent: boolean = false) => {
    if (!symbol.trim()) return;
    const cleanSymbol = symbol.trim().toUpperCase();
    if (notifyParent && onSymbolChange) {
      onSymbolChange(cleanSymbol, targetTab);
    }
    setSelectedSymbol(cleanSymbol);
    setSearch(cleanSymbol);
    setLoading(true);
    setError(null);
    setOfflineBanner(false);
    setTechSignals(null);
    setTvFundamentals(null);
    setFairValueSummary(null);
    setSignalScore(null);
    setTvReference(null);
    setValuationInputs(null);
    setOptimizerEligible(null);
    setOptimizerExclusionReason(null);
    setDbLatestPrice(null);
    setSignalReportPeriod(null);
    setTechConfluence(null);
    setTraderRadar(null);
    setMacroImpact(null);
    setActiveTab(targetTab);

    try {
      fetch(`/api/pipelines/technical-signals/${encodeURIComponent(cleanSymbol)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setTechSignals(d?.latest || null))
        .catch(() => setTechSignals(null));

      fetch(`/api/pipelines/fundamentals?search=${encodeURIComponent(cleanSymbol)}&limit=10`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          const items = Array.isArray(d?.items) ? d.items : [];
          const exact = items.find((item: any) => String(item.cse_symbol || '').toUpperCase() === cleanSymbol);
          setTvFundamentals(exact || null);
        })
        .catch(() => setTvFundamentals(null));

      fetch(`/api/signals/${encodeURIComponent(cleanSymbol)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          setFairValueSummary(d?.fair_value_summary ?? null);
          setSignalScore(d?.score ?? null);
          setTvReference(d?.tv_reference ?? null);
          setValuationInputs(d?.valuation_inputs ?? null);
          setOptimizerEligible(typeof d?.optimizer_eligible === 'boolean' ? d.optimizer_eligible : null);
          setOptimizerExclusionReason(d?.optimizer_exclusion_reason ?? null);
          setDbLatestPrice(d?.latest_price ?? null);
          setSignalReportPeriod(d?.score?.report_period_used ?? null);
          setTechConfluence(d?.tech_confluence ?? null);
          setTraderRadar(d?.trader_radar ?? null);
          setMacroImpact(d?.macro_impact ? { ...d.macro_impact, sector: d?.company?.sector } : null);
        })
        .catch(() => {
          setFairValueSummary(null);
          setSignalScore(null);
          setTvReference(null);
          setValuationInputs(null);
          setOptimizerEligible(null);
          setOptimizerExclusionReason(null);
          setTechConfluence(null);
          setTraderRadar(null);
          setMacroImpact(null);
        });

      setQualError(null);
      fetch(`/api/qualitative/${encodeURIComponent(cleanSymbol)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setQualData(d))
        .catch(() => setQualData(null));

      const [infoRes, chartRes, annRes] = await Promise.all([
        fetch('/api/proxy/companyInfoSummery', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ symbol: cleanSymbol }),
        }).then(async (r) => {
          const text = await r.text();
          try {
            const data = JSON.parse(text);
            if (r.status === 409 || String(data.error || '').includes('Offline mode is on')) {
              setOfflineBanner(true);
              return {};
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
        fetch('/api/proxy/companyChartDataByStock', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ symbol: cleanSymbol }),
        }).then(async (r) => {
          const text = await r.text();
          try {
            const data = JSON.parse(text);
            if (r.status === 409 || String(data.error || '').includes('Offline mode is on')) {
              setOfflineBanner(true);
              return [];
            }
            if (data.error) throw new Error(data.error + ' - ' + (data.details || ''));
            return data;
          } catch {
            return [];
          }
        }),
        fetch('/api/proxy/getFinancialAnnouncement', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ symbol: cleanSymbol }),
        }).then(async (r) => {
          const text = await r.text();
          try {
            const data = JSON.parse(text);
            if (r.status === 409 || String(data.error || '').includes('Offline mode is on')) {
              setOfflineBanner(true);
              return [];
            }
            if (data.error) throw new Error(data.error + ' - ' + (data.details || ''));
            return data;
          } catch {
            return [];
          }
        }),
      ]);
      setCompanyInfo(infoRes);
      setChartData(chartRes);
      setAnnouncements(annRes);
      await fetchFinancials(cleanSymbol);
      setRatiosNewsLoading(true);
      fetch(`/api/companies/${encodeURIComponent(cleanSymbol)}/ratios-news`)
        .then(async (r) => {
          if (!r.ok) return null;
          return (await r.json()) as RatiosNewsResponse;
        })
        .then((rn) => setRatiosNews(rn))
        .catch(() => setRatiosNews(null))
        .finally(() => setRatiosNewsLoading(false));
    } catch (err: any) {
      setError(err.message || 'Failed to fetch company data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (initialSymbol && initialSymbol !== selectedSymbol) {
      selectCompany(initialSymbol, initialTab);
    } else if (initialTab && initialTab !== activeTab) {
      setActiveTab(initialTab);
    }
  }, [initialSymbol, initialTab]);

  const handleSubTabChange = (tab: ExplorerTab) => {
    setActiveTab(tab);
    if (onSubTabChange) {
      onSubTabChange(tab);
    }
  };

  const filtered =
    search.length > 1
      ? companies
          .filter(
            (c) =>
              c.symbol.toLowerCase().includes(search.toLowerCase()) ||
              c.name.toLowerCase().includes(search.toLowerCase())
          )
          .slice(0, 5)
      : [];

  const parsedChartData = (() => {
    if (Array.isArray(chartData?.priceList)) {
      return chartData.priceList.map((p: any) => ({
        time: new Date(p[0]).toLocaleDateString(),
        price: p[1],
      }));
    }
    if (Array.isArray(chartData?.chartData)) {
      return chartData.chartData.map((p: any) => ({
        time: p.d || (p.t ? new Date(p.t).toLocaleDateString() : ''),
        price: Number(p.p ?? p.y ?? 0),
      }));
    }
    if (Array.isArray(chartData)) {
      return chartData.map((p: any) => ({
        time: p.d || (p.t ? new Date(p.t).toLocaleDateString() : ''),
        price: Number(p.p ?? p.y ?? 0),
      }));
    }
    return [];
  })();

  const symbolInfo = companyInfo?.reqSymbolInfo || companyInfo || {};
  const liveQuotePrice = Number(symbolInfo.closingPrice ?? symbolInfo.lastTradedPrice ?? 0) || undefined;
  const dbClosePrice =
    dbLatestPrice?.close != null && Number.isFinite(Number(dbLatestPrice.close)) && Number(dbLatestPrice.close) > 0
      ? Number(dbLatestPrice.close)
      : undefined;
  const currentPrice = liveQuotePrice ?? dbClosePrice;
  const usingDbCloseFallback = liveQuotePrice === undefined && dbClosePrice !== undefined;
  const isStale = Boolean(companyInfo?.stale || chartData?.stale || announcements?.stale);

  const handleVerifyReport = async (report: FinancialData) => {
    setAutoVerifyFeedback(null);
    try {
      const res = await fetch('/api/financials', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...report, needs_review: false, _verify_only: true }),
      });
      const resData = await res.json();
      if (resData.error) throw new Error(resData.error);
      setSelectedReport(resData.data ?? { ...report, needs_review: false });
      setAutoVerifyFeedback({ ok: true, message: 'Marked verified and score updated' });
      if (selectedSymbol) await fetchFinancials(selectedSymbol);
    } catch (err: any) {
      setError(err.message || 'Failed to update report verification');
    }
  };

  const handleAutoVerifyReport = async (report: FinancialData) => {
    if (!report._id) return;
    setAutoVerifying(true);
    setAutoVerifyFeedback(null);
    try {
      const res = await fetch(`/api/financials/${encodeURIComponent(report._id)}/auto-verify`, {
        method: 'POST',
      });
      const resData = await res.json();
      if (!res.ok || resData.error) {
        throw new Error(resData.error || resData.message || 'Auto-verify failed');
      }
      if (resData.data) setSelectedReport(resData.data);
      if (resData.auto_verified) {
        setAutoVerifyFeedback({ ok: true, message: resData.message || 'Auto-verified' });
        if (selectedSymbol) {
          await fetchFinancials(selectedSymbol);
          fetch(`/api/signals/${encodeURIComponent(selectedSymbol)}`)
            .then((r) => (r.ok ? r.json() : null))
            .then((d) => {
              if (d) {
                setFairValueSummary(d?.fair_value_summary ?? null);
                setTechConfluence(d?.tech_confluence ?? null);
              }
            })
            .catch(() => null);
        }
      } else {
        setAutoVerifyFeedback({
          ok: false,
          message: resData.message || 'Manual review still required',
        });
      }
    } catch (err: any) {
      setAutoVerifyFeedback({ ok: false, message: err?.message || 'Auto-verify failed' });
    } finally {
      setAutoVerifying(false);
    }
  };

  const handleConfirmUnits = async (report: FinancialData) => {
    if (!report._id) return;
    setConfirmingUnits(true);
    try {
      const res = await fetch(`/api/financials/${encodeURIComponent(report._id)}/confirm-units`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ units_multiplier: confirmMultiplier }),
      });
      const resData = await res.json();
      if (!res.ok || resData.error) throw new Error(resData.error || 'Failed to confirm units');
      if (resData.data) setSelectedReport(resData.data);
      if (selectedSymbol) await fetchFinancials(selectedSymbol);
    } catch (err: any) {
      setError(err.message || 'Failed to confirm units');
    } finally {
      setConfirmingUnits(false);
    }
  };

  return (
    <PageShell>
      <PageHeader
        icon={<Activity className="text-blue-500" size={24} />}
        title="Company Explorer"
        subtitle="Deep fundamental analysis, multi-model valuation, technical charts &amp; AI red-flag audit"
      />

      <div className="relative z-20">
        <CompanySearchInput
          mode="select"
          value={search}
          onChange={setSearch}
          onSelect={(sym) => selectCompany(sym, activeTab, true)}
          onSubmit={(val) => selectCompany(val, activeTab, true)}
          companies={companies}
          placeholder="Search company symbol or name... (e.g. COMB.N0000, Sampath)"
          inputClassName={`${t.card} py-2.5 pr-8 text-sm focus:ring-2 focus:ring-blue-500/40 transition-shadow ${t.textPrimary} ${
            t.isDark ? 'placeholder:text-slate-500' : 'placeholder:text-slate-400'
          }`}
        />
      </div>

      {!selectedSymbol && (
        <div className={`text-center py-20 ${t.textMuted} border border-dashed ${t.divider} ${t.card} flex flex-col items-center justify-center font-mono text-[11px] uppercase`}>
          <Activity size={24} className="mb-2 opacity-50" />
          <p className="font-bold">Awaiting Symbol Selection</p>
        </div>
      )}

      {loading && (
        <div className={`text-center py-20 ${t.textMuted} font-mono text-[11px] uppercase`}>
          <Activity className="animate-spin mx-auto mb-2 text-blue-500" size={24} />
          <p>Compiling Dataset...</p>
        </div>
      )}

      {error && (
        <div className={`${getBadgeClass('red', t.isDark)} rounded-xl p-3 flex items-center gap-3 font-mono text-[11px]`}>
          <AlertCircle size={16} className="shrink-0" />
          <p className="font-bold">{error}</p>
        </div>
      )}

      {selectedSymbol && !loading && !error && companyInfo && (
        <div className="flex flex-col gap-4">
          {offlineBanner && (
            <div className={`${getBadgeClass('amber', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
              <AlertCircle size={14} />
              <span>Offline mode is on. Turn it off in System to fetch live CSE quotes and announcements.</span>
            </div>
          )}

          {isStale && (
            <div className={`${getBadgeClass('amber', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
              <AlertCircle size={14} />
              <span>Data may be stale — CSE live feed unavailable, showing stored records.</span>
            </div>
          )}

          <div className={`flex flex-wrap items-center justify-between gap-4 ${t.card} p-4`}>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 mb-1">
                <span className={`text-[10px] ${t.textMuted} font-bold uppercase tracking-wider`}>Active Symbol</span>
                {signalScore?.rating && (
                  <StatusBadge variant={signalScore.rating === 'Strong Buy' || signalScore.rating === 'Buy' ? 'emerald' : signalScore.rating === 'Hold' ? 'amber' : 'rose'}>
                    {signalScore.rating}
                  </StatusBadge>
                )}
                {signalScore?.drivers?.safety_grade && (
                  <StatusBadge variant={signalScore.drivers.safety_grade === 'Safe' ? 'emerald' : signalScore.drivers.safety_grade === 'Moderate' ? 'blue' : signalScore.drivers.safety_grade === 'Caution' ? 'amber' : 'rose'}>
                    Safety: {signalScore.drivers.safety_grade}
                  </StatusBadge>
                )}
              </div>
              <h2 className={`text-2xl font-bold tracking-tight ${t.textPrimary}`}>{selectedSymbol}</h2>
              <div className={`text-xs ${t.textSecondary} mt-0.5 uppercase leading-tight`}>
                {symbolInfo.name || selectedSymbol} · <span className="font-semibold">{symbolInfo.sectorName || symbolInfo.sector || 'Stock'}</span>
              </div>
            </div>
            <div className="flex items-center gap-4">
              <div className="text-right">
                <div className={`text-[10px] ${t.textMuted} font-bold uppercase tracking-wider mb-0.5`}>Last Traded</div>
                <p className={`text-2xl font-bold font-mono tabular-nums ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>
                  Rs. {currentPrice !== undefined ? currentPrice.toFixed(2) : 'N/A'}
                </p>
                <div className="flex items-center justify-end gap-2 mt-0.5">
                  {symbolInfo.percentageChange !== undefined && (
                    <span
                      className={`text-xs font-mono font-bold tabular-nums ${
                        symbolInfo.percentageChange >= 0
                          ? t.isDark ? 'text-emerald-400' : 'text-emerald-600'
                          : t.isDark ? 'text-rose-400' : 'text-red-600'
                      }`}
                    >
                      {symbolInfo.percentageChange >= 0 ? '+' : ''}
                      {symbolInfo.percentageChange}%
                    </span>
                  )}
                  {usingDbCloseFallback && (
                    <span className={`inline-flex items-center px-1.5 py-0.5 rounded-[var(--r-badge)] border font-mono text-[9px] ${getBadgeClass('slate', t.isDark)}`}>
                      DB Close · {dbLatestPrice?.date || 'Local'}
                    </span>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => selectCompany(selectedSymbol, activeTab, false)}
                title="Refresh company data"
                className={`${t.secondaryBtn} px-2.5 py-1.5 text-[10px] font-semibold uppercase inline-flex items-center gap-1.5`}
              >
                <RefreshCw size={12} />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <KpiCard
              label="Market Cap"
              value={
                symbolInfo.marketCap != null
                  ? `Rs. ${(Number(symbolInfo.marketCap) / 1e9).toFixed(2)}B`
                  : tvFundamentals?.market_cap != null
                    ? `Rs. ${(Number(tvFundamentals.market_cap) / 1e9).toFixed(2)}B`
                    : 'Not reported'
              }
              tone="blue"
            />
            <KpiCard
              label="Confluence Tech"
              value={techConfluence?.tech_signal || 'Pending'}
              subtext={
                techConfluence?.tech_score != null
                  ? `Score ${techConfluence.tech_score > 0 ? `+${techConfluence.tech_score}` : techConfluence.tech_score}`
                  : 'No technical score'
              }
              tone={
                techConfluence?.tech_signal?.includes('Bullish')
                  ? 'emerald'
                  : techConfluence?.tech_signal?.includes('Bearish')
                    ? 'rose'
                    : 'default'
              }
            />
            <KpiCard
              label="Authoritative Fair Value"
              value={
                (signalScore?.fair_value ?? fairValueSummary?.fair_value) != null
                  ? `Rs. ${(signalScore?.fair_value ?? fairValueSummary?.fair_value)!.toFixed(2)}`
                  : 'No FV'
              }
              subtext={
                (signalScore?.mos_pct ?? fairValueSummary?.margin_of_safety_pct) != null
                  ? `MoS ${(signalScore?.mos_pct ?? fairValueSummary?.margin_of_safety_pct)! > 0 ? '+' : ''}${(signalScore?.mos_pct ?? fairValueSummary?.margin_of_safety_pct)!.toFixed(1)}%`
                  : 'Insufficient inputs'
              }
              tone={((signalScore?.mos_pct ?? fairValueSummary?.margin_of_safety_pct) ?? 0) >= 15 ? 'emerald' : 'default'}
            />
            <KpiCard
              label="Stored Reports"
              value={historicalData.length}
              subtext={
                historicalData.filter((d) => d.needs_review).length > 0
                  ? `${historicalData.filter((d) => d.needs_review).length} in review`
                  : 'Verified history'
              }
              tone="purple"
            />
          </div>

          <div className={`flex items-center overflow-x-auto ${t.card} p-1.5 gap-1`}>
            {(['overview', 'signal', 'technical', 'financials', 'ratios', 'ingest', 'valuation'] as ExplorerTab[]).map((tab) => {
              const countBadge =
                tab === 'financials' && historicalData.length > 0
                  ? historicalData.length
                  : tab === 'ratios' && (ratiosNews?.announcements?.length ?? 0) > 0
                    ? ratiosNews!.announcements.length
                    : null;
              return (
                <button
                  type="button"
                  key={tab}
                  onClick={() => handleSubTabChange(tab)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider whitespace-nowrap shrink-0 transition-colors ${
                    activeTab === tab ? t.tabActive : t.tabInactive
                  }`}
                >
                  <span>{tab === 'ingest' ? '+ Add Report' : tab === 'ratios' ? 'Ratios & News' : tab}</span>
                  {countBadge != null && (
                    <span
                      className={`px-1.5 py-0.2 rounded-[var(--r-badge)] text-[9px] font-mono tabular-nums ${
                        activeTab === tab
                          ? 'bg-white/20 text-white'
                          : t.isDark
                            ? 'bg-white/10 text-slate-300'
                            : 'bg-slate-200 text-slate-700'
                      }`}
                    >
                      {countBadge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-4">
            {activeTab === 'overview' && (
              <div className="space-y-4">
                <ExplorerExecutiveStrip
                  score={signalScore}
                  traderRadar={traderRadar}
                  macroImpact={macroImpact}
                  optimizerEligible={optimizerEligible}
                  optimizerExclusionReason={optimizerExclusionReason}
                />

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                  <div className={`col-span-1 lg:col-span-2 ${t.card} flex flex-col overflow-hidden`}>
                    <div className={`p-3 ${t.cardHeader}`}>
                      <h2 className={`text-xs font-bold ${t.textHeading} uppercase`}>Historical Price Analysis</h2>
                    </div>
                    <div className="h-[250px] w-full p-4">
                      {parsedChartData.length > 0 ? (
                        <ResponsiveContainer width="100%" height="100%">
                          <LineChart data={parsedChartData}>
                            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={chart.grid} />
                            <XAxis
                              dataKey="time"
                              tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                              tickMargin={10}
                              minTickGap={30}
                            />
                            <YAxis
                              domain={['auto', 'auto']}
                              tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                              width={40}
                            />
                            <RechartsTooltip
                              contentStyle={{
                                backgroundColor: chart.tooltipBg,
                                color: chart.tooltipText,
                                borderRadius: '8px',
                                border: `1px solid ${chart.tooltipBorder}`,
                                fontSize: '11px',
                                fontFamily: 'monospace',
                              }}
                            />
                            <Line type="monotone" dataKey="price" stroke={chart.linePrimary} strokeWidth={2} dot={false} />
                          </LineChart>
                        </ResponsiveContainer>
                      ) : (
                        <div className={`h-full flex items-center justify-center ${t.textMuted} text-[11px] uppercase font-bold italic`}>
                          No chart data
                        </div>
                      )}
                    </div>
                  </div>
                  <div className={`col-span-1 ${t.card} flex flex-col overflow-hidden`}>
                    <div className={`p-3 ${t.cardHeader}`}>
                      <h2 className={`text-xs font-bold ${t.textHeading} uppercase`}>Recent Filings</h2>
                    </div>
                    <div className="flex-1 overflow-auto p-0">
                      {announcements?.reqFinancialFilings?.length > 0 ? (
                        <ul className={`divide-y ${t.divider}`}>
                          {announcements.reqFinancialFilings.slice(0, 10).map((a: any, i: number) => (
                            <li key={i} className={`p-3 ${t.tableRowHover}`}>
                              <p className={`text-[11px] font-bold ${t.textPrimary} leading-tight uppercase`}>
                                {a.heading}
                              </p>
                              <p className={`text-[10px] ${t.textMuted} mt-1 font-mono`}>{a.broadcastDate}</p>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <div className={`p-4 text-center text-[10px] ${t.textMuted} font-mono uppercase`}>
                          No filings found
                        </div>
                      )}
                    </div>
                  </div>
                </div>
                <div className={`${t.card} p-4`}>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <h2 className={`text-xs font-bold ${t.textHeading} uppercase`}>Technical Indicators &amp; Signals</h2>
                    {techSignals && (
                      <span className={`text-[10px] font-mono ${t.textMuted}`}>
                        As of {techSignals.trade_date} • Local DB prices
                      </span>
                    )}
                  </div>
                  {techConfluence && techConfluence.tech_signal && (
                    <div className={`mb-3 p-3 ${t.subCard} space-y-2`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className={`text-[10px] font-mono uppercase ${t.textMuted}`}>4-Dimension Confluence</span>
                          <StatusBadge variant={getTechBadgeVariant(techConfluence.tech_signal)}>
                            {techConfluence.tech_signal}
                          </StatusBadge>
                          <span className={`text-xs font-mono font-bold ${t.textPrimary}`}>
                            {techConfluence.tech_score != null ? (techConfluence.tech_score > 0 ? `+${techConfluence.tech_score}` : techConfluence.tech_score) : '-'}
                          </span>
                        </div>
                        {techConfluence.tech_tags.length > 0 && (
                          <div className="flex flex-wrap gap-1">
                            {techConfluence.tech_tags.map((tag) => (
                              <StatusBadge key={tag} variant="slate" className="text-[9px]">
                                {tag}
                              </StatusBadge>
                            ))}
                          </div>
                        )}
                      </div>
                      {techConfluence.tech_breakdown && (
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono">
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>Trend (35%)</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.trend.status} ({techConfluence.tech_breakdown.trend.score ?? '-'})</strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>Momentum (30%)</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.momentum.status} ({techConfluence.tech_breakdown.momentum.score ?? '-'})</strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>Volatility (20%)</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.volatility.status} ({techConfluence.tech_breakdown.volatility.score ?? '-'})</strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>Volume (15%)</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.volume.status} ({techConfluence.tech_breakdown.volume.score ?? '-'})</strong>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                  {techSignals ? (
                    <div className="space-y-3">
                      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-[11px] font-mono">
                        <div><span className={`${t.textMuted} block text-[10px]`}>EMA 9 / 21</span><strong className={t.textPrimary}>{techSignals.ema_9 != null ? Number(techSignals.ema_9).toFixed(2) : '-'} / {techSignals.ema_21 != null ? Number(techSignals.ema_21).toFixed(2) : '-'}</strong></div>
                        <div><span className={`${t.textMuted} block text-[10px]`}>EMA 50 / 200</span><strong className={t.textPrimary}>{techSignals.ema_50 != null ? Number(techSignals.ema_50).toFixed(2) : '-'} / {techSignals.ema_200 != null ? Number(techSignals.ema_200).toFixed(2) : '-'}</strong></div>
                        <div><span className={`${t.textMuted} block text-[10px]`}>RSI (14)</span><strong className={t.textPrimary}>{techSignals.rsi_14 != null ? Number(techSignals.rsi_14).toFixed(2) : '-'}</strong></div>
                        <div><span className={`${t.textMuted} block text-[10px]`}>MACD / Sig</span><strong className={t.textPrimary}>{techSignals.macd != null ? Number(techSignals.macd).toFixed(2) : '-'} / {techSignals.macd_signal != null ? Number(techSignals.macd_signal).toFixed(2) : '-'}</strong></div>
                        <div><span className={`${t.textMuted} block text-[10px]`}>ATR (14)</span><strong className={t.textPrimary}>{techSignals.atr_14 != null ? Number(techSignals.atr_14).toFixed(2) : '-'}</strong></div>
                        <div><span className={`${t.textMuted} block text-[10px]`}>OBV</span><strong className={t.textPrimary}>{techSignals.obv != null ? Number(techSignals.obv).toLocaleString() : '-'}</strong></div>
                      </div>
                      <div className="flex flex-wrap gap-2 text-[10px] font-mono uppercase">
                        {techSignals.signal_golden_cross === 1 && <StatusBadge variant="emerald">Golden Cross (EMA50 &gt; EMA200)</StatusBadge>}
                        {techSignals.signal_rsi_overbought === 1 && <StatusBadge variant="red">RSI Overbought</StatusBadge>}
                        {techSignals.signal_rsi_oversold === 1 && <StatusBadge variant="emerald">RSI Oversold</StatusBadge>}
                        {techSignals.signal_volume_spike === 1 && <StatusBadge variant="amber">Volume Spike (&gt;2x 20D)</StatusBadge>}
                      </div>
                    </div>
                  ) : (
                    <p className={`text-[11px] font-mono ${t.textMuted}`}>
                      No computed technical signals stored for this symbol yet. Run: python -m scripts.technical_analysis &lt;csv&gt; --save-db
                    </p>
                  )}
                </div>

                <ExplorerRadarAndPillars score={signalScore} tvReference={tvReference} />

                <TraderRadarCard
                  radar={traderRadar}
                  price={currentPrice ?? null}
                />

                <ExplorerMacroCard
                  macroImpact={macroImpact}
                  score={signalScore}
                  fallbackSector={companies.find((c) => c.symbol === selectedSymbol)?.sector || symbolInfo.sectorName || symbolInfo.sector || 'Unknown'}
                />

                <ExplorerDriversAndLongitudinal score={signalScore} traderRadar={traderRadar} />

                <div className={`${t.card} p-4 space-y-3`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Sparkles size={14} className={t.isDark ? 'text-purple-400' : 'text-purple-600'} />
                      <h3 className={`text-xs font-bold uppercase ${t.textHeading} tracking-wider`}>
                        AI Red-Flag &amp; One-Off Audit
                      </h3>
                      {qualData?.scan && (
                        <StatusBadge
                          variant={
                            qualData.scan.overall_risk_level === 'high_risk'
                              ? 'red'
                              : qualData.scan.overall_risk_level === 'watch'
                                ? 'amber'
                                : 'emerald'
                          }
                        >
                          {qualData.scan.overall_risk_level.replace('_', ' ')}
                        </StatusBadge>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={qualScanning}
                      onClick={async () => {
                        setQualScanning(true);
                        setQualError(null);
                        try {
                          const res = await fetch(
                            `/api/qualitative/scan/${encodeURIComponent(selectedSymbol)}?force=${Boolean(qualData?.scan)}`,
                            { method: 'POST' }
                          );
                          const d = await res.json();
                          if (!res.ok || d.error) throw new Error(d.error || 'AI scan failed');
                          setQualData(d);
                        } catch (err: any) {
                          setQualError(err.message || 'AI scan failed');
                        } finally {
                          setQualScanning(false);
                        }
                      }}
                      className="px-3 py-1 btn-primary text-[10px] font-bold uppercase disabled:opacity-50"
                    >
                      {qualScanning ? 'Scanning PDF...' : qualData?.scan ? 'Re-Scan' : 'Run AI Scan'}
                    </button>
                  </div>

                  {qualError && (
                    <div className={`${getBadgeClass('red', t.isDark)} rounded-lg px-3 py-2 text-[11px] font-mono`}>
                      {qualError}
                    </div>
                  )}

                  {qualData?.scan ? (
                    <div className="space-y-3 text-xs font-mono">
                      {qualData.scan.summary_short && (
                        <p className={`${t.textSecondary} text-[11px] leading-relaxed`}>{qualData.scan.summary_short}</p>
                      )}

                      {qualData.normalized.has_material_one_off && (
                        <div className={`grid grid-cols-1 sm:grid-cols-3 gap-2 ${getBadgeClass('amber', t.isDark)} rounded-lg p-2.5 text-[11px]`}>
                          <div>
                            <span className={`${t.textMuted} block text-[10px] uppercase`}>Reported P/E</span>
                            <strong>{qualData.normalized.reported_pe != null ? `${qualData.normalized.reported_pe}x` : 'N/A'}</strong>
                          </div>
                          <div>
                            <span className={`${t.textMuted} block text-[10px] uppercase`}>Normalized (Core) P/E</span>
                            <strong>
                              {qualData.normalized.normalized_pe != null ? `${qualData.normalized.normalized_pe}x` : 'N/A'}
                            </strong>
                          </div>
                          <div>
                            <span className={`${t.textMuted} block text-[10px] uppercase`}>One-Off Impact</span>
                            <strong>
                              {qualData.normalized.one_off_impact_pct != null ? `${qualData.normalized.one_off_impact_pct}% of profit` : '-'}
                            </strong>
                          </div>
                        </div>
                      )}

                      {qualData.scan.red_flags.length > 0 && (
                        <div className="space-y-1.5">
                          <div className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>
                            Red Flags ({qualData.scan.red_flags.length})
                          </div>
                          {qualData.scan.red_flags.map((rf, i) => (
                            <div key={i} className={`p-2 ${getBadgeClass('red', t.isDark)} rounded-lg text-[11px] space-y-1`}>
                              <div className="flex justify-between gap-2 font-bold">
                                <span>[{rf.severity.toUpperCase()}] {rf.category.replace('_', ' ')} — {rf.summary}</span>
                                {rf.page != null && <span className="shrink-0 text-[10px]">Page {rf.page}</span>}
                              </div>
                              <div className="text-[10px] opacity-90 italic">&ldquo;{rf.quote}&rdquo;</div>
                            </div>
                          ))}
                        </div>
                      )}

                      {qualData.scan.one_off_items.length > 0 && (
                        <div className="space-y-1.5">
                          <div className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-amber-400' : 'text-amber-800'}`}>
                            One-Off Items ({qualData.scan.one_off_items.length})
                          </div>
                          {qualData.scan.one_off_items.map((oo, i) => (
                            <div key={i} className={`p-2 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[11px] space-y-1`}>
                              <div className="flex justify-between gap-2 font-bold">
                                <span>
                                  [{oo.direction.toUpperCase()}] {oo.description || oo.category}
                                  {oo.amount_lkr != null ? ` (Rs. ${Number(oo.amount_lkr).toLocaleString()})` : ''}
                                </span>
                                {oo.page != null && <span className="shrink-0 text-[10px]">Page {oo.page}</span>}
                              </div>
                              <div className="text-[10px] opacity-90 italic">&ldquo;{oo.quote}&rdquo;</div>
                            </div>
                          ))}
                        </div>
                      )}

                      {qualData.scan.catalysts.length > 0 && (
                        <div className="space-y-1.5">
                          <div className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                            Growth Catalysts ({qualData.scan.catalysts.length})
                          </div>
                          {qualData.scan.catalysts.map((cat, i) => (
                            <div key={i} className={`p-2 ${getBadgeClass('emerald', t.isDark)} rounded-lg text-[11px] space-y-1`}>
                              <div className="flex justify-between gap-2 font-bold">
                                <span>{cat.summary}</span>
                                {cat.page != null && <span className="shrink-0 text-[10px]">Page {cat.page}</span>}
                              </div>
                              <div className="text-[10px] opacity-90 italic">&ldquo;{cat.quote}&rdquo;</div>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className={`text-[10px] ${t.textMuted}`}>
                        Scanned {qualData.scan.scanned_at} via {qualData.scan.provider_model || 'AI'}
                      </div>
                    </div>
                  ) : (
                    <p className={`text-[11px] font-mono ${t.textMuted}`}>
                      No AI qualitative audit run for this symbol yet. Click &ldquo;Run AI Scan&rdquo; to scan auditor notes, going-concern flags, and one-off gains/losses.
                    </p>
                  )}
                </div>
              </div>
            )}

            {activeTab === 'signal' && (
              <SignalView
                symbol={selectedSymbol}
                onOpenMethodology={() => onOpenMethodology && onOpenMethodology()}
              />
            )}

            {activeTab === 'ingest' && (
              <ReportExtractor
                symbol={selectedSymbol}
                onSaved={() => {
                  fetchFinancials(selectedSymbol);
                  handleSubTabChange('financials');
                }}
              />
            )}

            {activeTab === 'financials' && (() => {
              const rawSector = String(
                companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
              );
              const sLow = rawSector.toLowerCase();
              const isFinSector =
                sLow.includes('bank') || sLow.includes('diversified financial') || sLow.includes('insurance');
              return (
                <ExplorerFinancialsTab
                  selectedSymbol={selectedSymbol}
                  rawSector={rawSector}
                  isFinSector={isFinSector}
                  historicalData={historicalData}
                  finPeriodFilter={finPeriodFilter}
                  setFinPeriodFilter={setFinPeriodFilter}
                  finLevelFilter={finLevelFilter}
                  setFinLevelFilter={setFinLevelFilter}
                  finUnit={finUnit}
                  setFinUnit={setFinUnit}
                  onlyNeedsUnitConfirm={onlyNeedsUnitConfirm}
                  setOnlyNeedsUnitConfirm={setOnlyNeedsUnitConfirm}
                  tickerSyncStatus={selectedSymbol ? tickerSyncMap[selectedSymbol.toUpperCase()] : undefined}
                  onEditReport={(r) => {
                    setAutoVerifyFeedback(null);
                    setSelectedReport(r);
                  }}
                  onAddReport={() => handleSubTabChange('ingest')}
                />
              );
            })()}

            {activeTab === 'ratios' && (() => {
              const companySector = String(
                companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
              ).toLowerCase();
              const isFinSector =
                companySector.includes('bank') ||
                companySector.includes('diversified financial') ||
                companySector.includes('insurance');
              return (
                <ExplorerRatiosNewsTab
                  selectedSymbol={selectedSymbol}
                  isFinSector={isFinSector}
                  ratiosNews={ratiosNews}
                  ratiosNewsLoading={ratiosNewsLoading}
                />
              );
            })()}

            {activeTab === 'valuation' && (() => {
              const rawSector = String(
                symbolInfo.sectorName ||
                  symbolInfo.sector ||
                  macroImpact?.sector ||
                  companies.find((c) => c.symbol === selectedSymbol)?.sector ||
                  ''
              ).trim();
              const isFinancialSector = [
                'banks',
                'diversified financials',
                'insurance',
              ].includes(rawSector.toLowerCase());
              return (
                <ExplorerValuationTab
                  selectedSymbol={selectedSymbol}
                  rawSector={rawSector}
                  isFinancialSector={isFinancialSector}
                  historicalData={historicalData}
                  symbolInfo={symbolInfo}
                  dbClosePrice={dbClosePrice}
                  liveQuotePrice={liveQuotePrice}
                  tvFundamentals={tvFundamentals}
                  fairValueSummary={fairValueSummary}
                  score={signalScore}
                  valuationInputs={valuationInputs}
                  macroImpact={macroImpact}
                  signalReportPeriod={signalReportPeriod}
                  onAddReport={() => handleSubTabChange('ingest')}
                />
              );
            })()}

            {activeTab === 'technical' && (
              <div className={`${t.card} p-4 space-y-4`}>
                <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-3`}>
                  <div>
                    <h2 className={`text-xs font-bold ${t.textHeading} uppercase tracking-wider`}>
                      Technical Analysis &amp; Confluence
                    </h2>
                    <p className={`text-[10px] font-mono ${t.textMuted} mt-0.5`}>
                      4-Dimension Technical Confluence + Local DB OHLCV Indicators + Risk &amp; Smart Money Matrix
                    </p>
                  </div>
                  {(techSignals?.trade_date || techConfluence?.tech_breakdown?.as_of_date) && (
                    <span className={`text-[10px] font-mono ${t.textMuted}`}>
                      As of {techSignals?.trade_date || techConfluence?.tech_breakdown?.as_of_date}
                    </span>
                  )}
                </div>

                <TradingViewTechnicalChart
                  symbol={selectedSymbol}
                  tvTicker={tvFundamentals?.tv_ticker}
                  config={indicatorConfig}
                  onChangeConfig={(next) => {
                    setIndicatorConfig(next);
                    saveIndicatorConfig(next);
                  }}
                  onResetConfig={() => {
                    setIndicatorConfig(DEFAULT_INDICATOR_CONFIG);
                    saveIndicatorConfig(DEFAULT_INDICATOR_CONFIG);
                  }}
                />

                {techConfluence && techConfluence.tech_signal ? (
                  <div className={`p-3 ${t.subCard} space-y-3`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] font-mono uppercase ${t.textMuted}`}>Confluence Signal</span>
                        <StatusBadge variant={getTechBadgeVariant(techConfluence.tech_signal)}>
                          {techConfluence.tech_signal}
                        </StatusBadge>
                        <span className={`text-xs font-mono font-bold ${t.textPrimary}`}>
                          Score:{' '}
                          {techConfluence.tech_score != null
                            ? techConfluence.tech_score > 0
                              ? `+${techConfluence.tech_score}`
                              : techConfluence.tech_score
                            : '-'}
                        </span>
                      </div>
                      {techConfluence.tech_tags.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {techConfluence.tech_tags.map((tag) => (
                            <StatusBadge key={tag} variant="slate" className="text-[9px]">
                              {tag}
                            </StatusBadge>
                          ))}
                        </div>
                      )}
                    </div>
                    {techConfluence.tech_breakdown && (
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono">
                        <div className={`${t.card} p-2`}>
                          <span className={`${t.textMuted} block`}>Trend (35%)</span>
                          <strong className={t.textPrimary}>
                            {techConfluence.tech_breakdown.trend.status} ({techConfluence.tech_breakdown.trend.score ?? '-'})
                          </strong>
                        </div>
                        <div className={`${t.card} p-2`}>
                          <span className={`${t.textMuted} block`}>Momentum (30%)</span>
                          <strong className={t.textPrimary}>
                            {techConfluence.tech_breakdown.momentum.status} ({techConfluence.tech_breakdown.momentum.score ?? '-'})
                          </strong>
                        </div>
                        <div className={`${t.card} p-2`}>
                          <span className={`${t.textMuted} block`}>Volatility (20%)</span>
                          <strong className={t.textPrimary}>
                            {techConfluence.tech_breakdown.volatility.status} ({techConfluence.tech_breakdown.volatility.score ?? '-'})
                          </strong>
                        </div>
                        <div className={`${t.card} p-2`}>
                          <span className={`${t.textMuted} block`}>Volume (15%)</span>
                          <strong className={t.textPrimary}>
                            {techConfluence.tech_breakdown.volume.status} ({techConfluence.tech_breakdown.volume.score ?? '-'})
                          </strong>
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className={`text-[11px] font-mono ${t.textMuted}`}>
                    No 4-dimension confluence summary available yet for this symbol.
                  </p>
                )}

                <ExplorerTechnicalMatrix
                  techSignals={techSignals}
                  techConfluence={techConfluence}
                  traderRadar={traderRadar}
                  score={signalScore}
                  tvFundamentals={tvFundamentals}
                  price={currentPrice ?? null}
                />

                {techSignals && (
                  <div className="flex flex-wrap gap-2 text-[10px] font-mono uppercase">
                    {techSignals.signal_golden_cross === 1 && (
                      <StatusBadge variant="emerald">Golden Cross (EMA50 &gt; EMA200)</StatusBadge>
                    )}
                    {techSignals.signal_rsi_overbought === 1 && (
                      <StatusBadge variant="red">RSI Overbought</StatusBadge>
                    )}
                    {techSignals.signal_rsi_oversold === 1 && (
                      <StatusBadge variant="emerald">RSI Oversold</StatusBadge>
                    )}
                    {techSignals.signal_volume_spike === 1 && (
                      <StatusBadge variant="amber">Volume Spike (&gt;2x 20D)</StatusBadge>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {selectedReport && (
        <ReportCompletenessModal
          report={selectedReport}
          sector={String(
            companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
          )}
          isFinancialSector={(() => {
            const s = String(
              companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
            ).toLowerCase();
            return s.includes('bank') || s.includes('diversified financial') || s.includes('insurance');
          })()}
          onClose={() => {
            setAutoVerifyFeedback(null);
            setSelectedReport(null);
          }}
          onSaved={async (updated) => {
            setSelectedReport(updated);
            if (selectedSymbol) {
              await fetchFinancials(selectedSymbol);
              fetch(`/api/companies/${encodeURIComponent(selectedSymbol)}/ratios-news`)
                .then((r) => (r.ok ? r.json() : null))
                .then((rn) => { if (rn) setRatiosNews(rn); })
                .catch(() => {});
            }
          }}
          onConfirmUnits={async (rep, mult) => {
            if (!rep._id) return;
            const res = await fetch(`/api/financials/${encodeURIComponent(rep._id)}/confirm-units`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ units_multiplier: mult }),
            });
            const json = await res.json();
            if (!res.ok) throw new Error(json.error || 'Failed to confirm units');
            if (json.data) setSelectedReport(json.data);
            if (selectedSymbol) await fetchFinancials(selectedSymbol);
          }}
        />
      )}
    </PageShell>
  );
}
