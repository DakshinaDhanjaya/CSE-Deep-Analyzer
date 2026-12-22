import { useEffect, useState } from 'react';
import { Search, Activity, AlertCircle, CheckCircle, Sparkles, X, Pencil } from 'lucide-react';
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, Tooltip as RechartsTooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import ReportExtractor from './ReportExtractor.js';
import ReportCompletenessModal, { countMissingCoreFields } from './ReportCompletenessModal.js';
import CompanySearchInput from './CompanySearchInput.js';
import SignalView from './SignalView.js';
import TradingViewTechnicalChart, {
  DEFAULT_INDICATOR_CONFIG,
  loadSavedIndicatorConfig,
  saveIndicatorConfig,
  type IndicatorConfig,
} from './TradingViewTechnicalChart.js';
import { Company, FairValueSummary, FinancialData, QualitativeScanResponse, RatiosNewsResponse, TechConfluence, TraderRadarSummary, UnitMultiplier, UnitsSource } from '../types.js';
import TraderRadarCard from './ui/TraderRadarCard.js';
import { getChartTheme } from '../lib/theme.js';
import { type BadgeVariant, getBadgeClass, useThemeTokens } from '../theme.js';
import {
  KpiCard,
  PageHeader,
  PageShell,
  StatusBadge,
  getMacroBadgeVariant,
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
  const [finPeriodFilter, setFinPeriodFilter] = useState<'Annual' | 'Quarterly'>('Annual');
  const [finLevelFilter, setFinLevelFilter] = useState<'Group' | 'Company'>('Group');
  const [finUnit, setFinUnit] = useState<'Mn' | 'K'>('Mn');
  const [ratiosNews, setRatiosNews] = useState<RatiosNewsResponse | null>(null);
  const [ratiosNewsLoading, setRatiosNewsLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<ExplorerTab>(initialTab);
  const [techSignals, setTechSignals] = useState<any>(null);
  const [tvFundamentals, setTvFundamentals] = useState<any>(null);
  const [fairValueSummary, setFairValueSummary] = useState<FairValueSummary | null>(null);
  const [dbLatestPrice, setDbLatestPrice] = useState<{ close: number; date: string } | null>(null);
  const [signalReportPeriod, setSignalReportPeriod] = useState<string | null>(null);
  const [techConfluence, setTechConfluence] = useState<TechConfluence | null>(null);
  const [traderRadar, setTraderRadar] = useState<TraderRadarSummary | null>(null);
  const [macroImpact, setMacroImpact] = useState<{
    macro_impact_score: number;
    macro_stance: string;
    macro_return_adj_pct?: number;
    macro_drivers: string;
    regime_label?: string;
    overall_macro_score?: number;
    as_of_date?: string;
    sector?: string;
  } | null>(null);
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
          setDbLatestPrice(d?.latest_price ?? null);
          setSignalReportPeriod(d?.score?.report_period_used ?? null);
          setTechConfluence(d?.tech_confluence ?? null);
          setTraderRadar(d?.trader_radar ?? null);
          setMacroImpact(d?.macro_impact ? { ...d.macro_impact, sector: d?.company?.sector } : null);
        })
        .catch(() => {
          setFairValueSummary(null);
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

          <div className={`flex flex-wrap items-end justify-between gap-4 ${t.card} p-4`}>
            <div>
              <div className={`text-[11px] ${t.textMuted} font-bold uppercase mb-1`}>Active Symbol</div>
              <h2 className={`text-2xl font-bold tracking-tighter ${t.textPrimary}`}>{selectedSymbol}</h2>
              <div className={`text-xs ${t.textSecondary} mt-1 uppercase leading-tight`}>
                {symbolInfo.name || selectedSymbol} <br />{' '}
                <span className="font-bold">{symbolInfo.sectorName || symbolInfo.sector || 'Stock'}</span>
              </div>
            </div>
            <div className="text-right">
              <div className={`text-[11px] ${t.textMuted} font-bold uppercase mb-1`}>Last Traded</div>
              <p className={`text-2xl font-bold font-mono italic ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>
                Rs. {currentPrice !== undefined ? currentPrice.toFixed(2) : 'N/A'}
              </p>
              {usingDbCloseFallback && (
                <div className={`mt-1 inline-flex items-center px-2 py-0.5 rounded border font-mono text-[10px] ${getBadgeClass('slate', t.isDark)}`}>
                  Last Close (DB · {dbLatestPrice?.date || 'Local'})
                </div>
              )}
              {symbolInfo.percentageChange !== undefined && (
                <p
                  className={`text-xs font-mono font-bold ${
                    symbolInfo.percentageChange >= 0
                      ? t.isDark
                        ? 'text-emerald-400'
                        : 'text-emerald-600'
                      : t.isDark
                        ? 'text-rose-400'
                        : 'text-red-600'
                  }`}
                >
                  {symbolInfo.percentageChange >= 0 ? '+' : ''}
                  {symbolInfo.percentageChange}%
                </p>
              )}
            </div>
          </div>

          <div className={`grid grid-cols-2 sm:grid-cols-4 gap-3`}>
            <KpiCard
              label="Market Cap"
              value={
                symbolInfo.marketCap != null
                  ? `Rs. ${(Number(symbolInfo.marketCap) / 1e9).toFixed(2)}B`
                  : tvFundamentals?.market_cap != null
                    ? `Rs. ${(Number(tvFundamentals.market_cap) / 1e9).toFixed(2)}B`
                    : 'N/A'
              }
              tone="blue"
            />
            <KpiCard
              label="Confluence Tech"
              value={techConfluence?.tech_signal || 'Pending'}
              subtext={
                techConfluence?.tech_score != null
                  ? `Score ${techConfluence.tech_score > 0 ? `+${techConfluence.tech_score}` : techConfluence.tech_score}`
                  : undefined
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
              label="Fair Value"
              value={fairValueSummary?.fair_value != null ? `Rs. ${fairValueSummary.fair_value.toFixed(2)}` : 'N/A'}
              subtext={
                fairValueSummary?.margin_of_safety_pct != null
                  ? `MOS ${fairValueSummary.margin_of_safety_pct > 0 ? '+' : ''}${fairValueSummary.margin_of_safety_pct.toFixed(1)}%`
                  : undefined
              }
              tone={(fairValueSummary?.margin_of_safety_pct ?? 0) >= 15 ? 'emerald' : 'default'}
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

          <div className={`flex flex-wrap ${t.card} p-1.5 gap-1`}>
            {(['overview', 'signal', 'technical', 'financials', 'ratios', 'ingest', 'valuation'] as ExplorerTab[]).map((tab) => (
              <button
                key={tab}
                onClick={() => handleSubTabChange(tab)}
                className={`px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-lg transition-colors ${
                  activeTab === tab ? t.tabActive : t.tabInactive
                }`}
              >
                {tab === 'ingest' ? '+ Add Report' : tab === 'ratios' ? 'Ratios & News' : tab}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4">
            {activeTab === 'overview' && (
              <div className="space-y-4">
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

                <TraderRadarCard
                  radar={traderRadar}
                  price={currentPrice ?? null}
                />

                {macroImpact && (
                  <div className={`${t.card} p-4 space-y-2.5 text-xs font-mono`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className={`text-xs font-bold uppercase ${t.textHeading} tracking-wider`}>
                          SL Macro &amp; Political Impact
                        </h3>
                        <StatusBadge variant={getMacroBadgeVariant(macroImpact.macro_stance)}>
                          {macroImpact.macro_stance} ({macroImpact.macro_impact_score >= 0 ? '+' : ''}
                          {macroImpact.macro_impact_score.toFixed(1)}/100)
                        </StatusBadge>
                        {macroImpact.macro_return_adj_pct != null && (
                          <span className={`text-[10px] ${t.textSecondary}`}>
                            Exp. Return Tilt:{' '}
                            <strong
                              className={
                                macroImpact.macro_return_adj_pct >= 0
                                  ? t.isDark
                                    ? 'text-emerald-400'
                                    : 'text-emerald-700'
                                  : t.isDark
                                    ? 'text-rose-400'
                                    : 'text-red-700'
                              }
                            >
                              {macroImpact.macro_return_adj_pct >= 0 ? '+' : ''}
                              {macroImpact.macro_return_adj_pct.toFixed(2)}%
                            </strong>
                          </span>
                        )}
                      </div>
                      {macroImpact.regime_label && (
                        <span className={`text-[10px] ${t.textMuted}`}>
                          Active Regime: <strong className={t.textPrimary}>{macroImpact.regime_label}</strong> (
                          {(macroImpact.overall_macro_score ?? 0) >= 0 ? '+' : ''}
                          {macroImpact.overall_macro_score ?? 0}/100)
                        </span>
                      )}
                    </div>
                    <div className={`flex flex-wrap items-center justify-between gap-2 text-[11px] ${t.textSecondary} ${t.subCard} px-3 py-2`}>
                      <span>
                        <strong>
                          Sector Sensitivity (
                          {macroImpact.sector ||
                            companies.find((c) => c.symbol === selectedSymbol)?.sector ||
                            'Unknown'}
                          ):
                        </strong>{' '}
                        {macroImpact.macro_drivers}
                      </span>
                      {macroImpact.as_of_date && (
                        <span className={`text-[10px] ${t.textMuted}`}>As of {macroImpact.as_of_date}</span>
                      )}
                    </div>
                  </div>
                )}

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
                      className="px-3 py-1 bg-purple-600 text-white text-[10px] font-bold uppercase rounded-lg hover:bg-purple-700 disabled:opacity-50"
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
              const companySector = String(
                companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
              ).toLowerCase();
              const isFinSector =
                companySector.includes('bank') ||
                companySector.includes('diversified financial') ||
                companySector.includes('insurance');

              const periodRank = (p: string) =>
                p === 'Annual' ? 5 : p === 'Q4' ? 4 : p === 'Q3' ? 3 : p === 'Q2' ? 2 : p === 'Q1' ? 1 : 0;

              const sortedHistory = [...historicalData].sort((a, b) => {
                if (b.fiscal_year !== a.fiscal_year) return b.fiscal_year - a.fiscal_year;
                const pr = periodRank(b.period_type) - periodRank(a.period_type);
                if (pr !== 0) return pr;
                return (b.period_end_date || '').localeCompare(a.period_end_date || '');
              });

              const filteredReports = sortedHistory.filter((r) => {
                if (onlyNeedsUnitConfirm && !(r.needs_unit_confirmation || r.units_source === 'legacy_unverified')) {
                  return false;
                }
                if (finPeriodFilter === 'Annual' && r.period_type !== 'Annual') return false;
                if (finPeriodFilter === 'Quarterly' && r.period_type === 'Annual') return false;
                if (r.reporting_level !== finLevelFilter) return false;
                return true;
              });

              const unconfirmedCount = sortedHistory.filter(
                (d) => d.needs_unit_confirmation || d.units_source === 'legacy_unverified'
              ).length;

              const fmtUnit = (val: number | null | undefined): string => {
                if (val == null || !Number.isFinite(val)) return '—';
                const div = finUnit === 'Mn' ? 1_000_000 : 1_000;
                return (val / div).toLocaleString('en-US', {
                  maximumFractionDigits: finUnit === 'Mn' ? 1 : 0,
                  minimumFractionDigits: finUnit === 'Mn' ? 1 : 0,
                });
              };
              const fmtNum = (val: number | null | undefined, digits = 2): string =>
                val == null || !Number.isFinite(val) ? '—' : val.toFixed(digits);

              const trustBadgeClass = (method?: string) => {
                switch (method) {
                  case 'manual':
                    return 'bg-purple-500/15 border-purple-500/35 text-purple-300';
                  case 'ai_verified':
                    return 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300';
                  case 'pdfplumber':
                    return 'bg-sky-500/15 border-sky-500/35 text-sky-300';
                  default:
                    return 'bg-slate-500/15 border-slate-500/35 text-slate-300';
                }
              };

              const chartSeries = [...filteredReports]
                .reverse()
                .slice(-8)
                .map((r) => {
                  const topRaw = isFinSector ? r.net_interest_income ?? r.total_revenue : r.total_revenue;
                  return {
                    lbl: r.period_type === 'Annual' ? `FY${r.fiscal_year}` : `${r.fiscal_year} ${r.period_type}`,
                    top: topRaw != null ? Number((topRaw / 1e6).toFixed(1)) : 0,
                    np: r.net_profit != null ? Number((r.net_profit / 1e6).toFixed(1)) : 0,
                  };
                });

              return (
                <div className={`${t.card} p-4 space-y-4`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {(['Annual', 'Quarterly'] as const).map((pf) => (
                        <button
                          key={pf}
                          type="button"
                          onClick={() => setFinPeriodFilter(pf)}
                          className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                            finPeriodFilter === pf
                              ? 'bg-sky-500/25 text-sky-200 border-sky-400/35'
                              : t.isDark
                                ? 'bg-white/5 text-slate-300 border-transparent hover:bg-white/10'
                                : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200'
                          }`}
                        >
                          {pf}
                        </button>
                      ))}
                      {selectedSymbol && (() => {
                        const st = tickerSyncMap[selectedSymbol.toUpperCase()];
                        const failed = st?.failed ?? 0;
                        const pending = st?.pending ?? 0;
                        if (failed > 0) {
                          return (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold border border-rose-500/40 bg-rose-500/15 text-rose-400">
                              Sync Failed ({failed})
                            </span>
                          );
                        }
                        if (pending > 0) {
                          return (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold border border-amber-500/40 bg-amber-500/15 text-amber-400">
                              Pending ({pending})
                            </span>
                          );
                        }
                        return (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold border border-emerald-500/35 bg-emerald-500/10 text-emerald-400">
                            Synced
                          </span>
                        );
                      })()}
                      {(['Group', 'Company'] as const).map((b) => (
                        <button
                          key={b}
                          type="button"
                          onClick={() => setFinLevelFilter(b)}
                          className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                            finLevelFilter === b
                              ? 'bg-indigo-500/25 text-indigo-200 border-indigo-400/35'
                              : t.isDark
                                ? 'bg-white/5 text-slate-300 border-transparent hover:bg-white/10'
                                : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200'
                          }`}
                        >
                          {b}
                        </button>
                      ))}
                      {unconfirmedCount > 0 && (
                        <label className={`ml-2 flex items-center gap-1.5 text-[10px] font-mono uppercase font-bold ${t.textSecondary} cursor-pointer`}>
                          <input
                            type="checkbox"
                            checked={onlyNeedsUnitConfirm}
                            onChange={(e) => setOnlyNeedsUnitConfirm(e.target.checked)}
                            className="accent-amber-500"
                          />
                          Unconfirmed ({unconfirmedCount})
                        </label>
                      )}
                    </div>
                    <div className="flex items-center gap-1 text-xs">
                      <button
                        type="button"
                        onClick={() => setFinUnit('Mn')}
                        className={`px-2.5 py-1 rounded-lg font-semibold ${
                          finUnit === 'Mn'
                            ? t.isDark ? 'bg-white/20 text-white' : 'bg-slate-800 text-white'
                            : t.isDark ? 'bg-white/5 text-slate-400' : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        Rs Mn
                      </button>
                      <button
                        type="button"
                        onClick={() => setFinUnit('K')}
                        className={`px-2.5 py-1 rounded-lg font-semibold ${
                          finUnit === 'K'
                            ? t.isDark ? 'bg-white/20 text-white' : 'bg-slate-800 text-white'
                            : t.isDark ? 'bg-white/5 text-slate-400' : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        Rs &apos;000
                      </button>
                    </div>
                  </div>

                  {filteredReports.length === 0 ? (
                    <div className={`text-sm ${t.textMuted} py-10 text-center space-y-2`}>
                      <div>No {finLevelFilter} {finPeriodFilter.toLowerCase()} reports available for {selectedSymbol}.</div>
                      <button
                        type="button"
                        onClick={() => handleSubTabChange('ingest')}
                        className={`${t.secondaryBtn} px-3 py-1.5 text-[11px] font-semibold`}
                      >
                        + Add Report
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="h-52 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={chartSeries}>
                            <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                            <XAxis dataKey="lbl" stroke={chart.axis} fontSize={10} />
                            <YAxis stroke={chart.axis} fontSize={10} />
                            <RechartsTooltip
                              contentStyle={{
                                backgroundColor: chart.tooltipBg,
                                color: chart.tooltipText,
                                border: `1px solid ${chart.tooltipBorder}`,
                                borderRadius: '8px',
                                fontSize: 12,
                              }}
                            />
                            <Bar
                              dataKey="top"
                              name={isFinSector ? 'NII / Rev (Mn)' : 'Revenue (Mn)'}
                              fill="#38bdf8"
                              radius={[4, 4, 0, 0]}
                            />
                            <Bar dataKey="np" name="Net Profit (Mn)" fill="#10b981" radius={[4, 4, 0, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>

                      <div className="overflow-x-auto">
                        <table className="w-full text-[11px] font-mono">
                          <thead>
                            <tr className={`${t.textMuted} border-b ${t.divider} text-right`}>
                              <th className="py-2 pr-3 text-left">Period</th>
                              <th className="py-2 pr-3">{isFinSector ? 'NII / Rev' : 'Revenue'}</th>
                              {isFinSector && (
                                <>
                                  <th className="py-2 pr-3">NPL%</th>
                                  <th className="py-2 pr-3">CAR%</th>
                                </>
                              )}
                              <th className="py-2 pr-3">Net Profit</th>
                              <th className="py-2 pr-3">EPS</th>
                              <th className="py-2 pr-3">Assets</th>
                              <th className="py-2 pr-3">Equity</th>
                              <th className="py-2 pr-3">Total Debt</th>
                              <th className="py-2 pr-3">OCF</th>
                              <th className="py-2 pr-3">FCF</th>
                              <th className="py-2 pr-3">CapEx</th>
                              <th className="py-2 pr-3">Div Paid</th>
                              <th className="py-2 pr-3 text-left">Trust</th>
                              <th className="py-2 text-center">Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {filteredReports.map((r) => {
                              const rawSector = String(
                                companies.find((c) => c.symbol === selectedSymbol)?.sector || companyInfo?.sector || ''
                              );
                              const missingCore = countMissingCoreFields(r, rawSector);
                              return (
                                <tr
                                  key={r._id}
                                  className={`border-b ${t.divider} ${t.tableRowHover} text-right transition-colors`}
                                >
                                  <td className={`py-2 pr-3 text-left whitespace-nowrap ${t.textPrimary}`}>
                                    <div className="font-semibold">
                                      {r.fiscal_year} {r.period_type}
                                    </div>
                                    {missingCore > 0 && (
                                      <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-amber-300 text-[9px] font-sans font-semibold">
                                        {missingCore} missing
                                      </span>
                                    )}
                                  </td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>
                                    {fmtUnit(isFinSector ? r.net_interest_income ?? r.total_revenue : r.total_revenue)}
                                  </td>
                                  {isFinSector && (
                                    <>
                                      <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.npl_ratio, 1)}</td>
                                      <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.capital_adequacy_ratio, 1)}</td>
                                    </>
                                  )}
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.net_profit)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.eps_basic)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_assets)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_equity)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_debt)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.operating_cash_flow)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.free_cash_flow)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.capex)}</td>
                                  <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.dividends_paid)}</td>
                                  <td className="py-2 pr-3 text-left whitespace-nowrap">
                                    <span
                                      title={`units_source=${r.units_source || 'legacy_unverified'} | profile=${r.profile_used || '—'}`}
                                      className={`px-1.5 py-0.5 rounded border text-[9px] ${trustBadgeClass(r.verification_method)}`}
                                    >
                                      {r.verification_method || 'rule'}
                                    </span>
                                    {r.has_derived_component && (
                                      <span className="ml-1 text-[9px] text-amber-300" title="Derived BS component">*</span>
                                    )}
                                    {r.has_ytd_adjustment && (
                                      <span className="ml-1 text-[9px] text-cyan-300" title="YTD-adjusted quarter">†</span>
                                    )}
                                  </td>
                                  <td className="py-2 text-center whitespace-nowrap">
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setAutoVerifyFeedback(null);
                                        setSelectedReport(r);
                                      }}
                                      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-400/30 text-sky-300 text-[10px] font-sans font-semibold transition-colors"
                                    >
                                      <Pencil className="w-3 h-3" />
                                      Edit / Inspect
                                    </button>
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </div>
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

              const ratio = ratiosNews?.ratio || null;
              const merged = ratiosNews?.merged || null;
              const scans = ratiosNews?.scans || [];
              const newsItems = ratiosNews?.announcements || [];

              const fmtNum = (val: any, digits = 2): string =>
                val == null || !Number.isFinite(Number(val)) ? '—' : Number(val).toFixed(digits);
              const fmtCompactLkr = (val: any): string => {
                const n = Number(val);
                if (val == null || !Number.isFinite(n)) return '—';
                const abs = Math.abs(n);
                if (abs >= 1e9) return `Rs. ${(n / 1e9).toFixed(2)}B`;
                if (abs >= 1e6) return `Rs. ${(n / 1e6).toFixed(1)}M`;
                return `Rs. ${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
              };
              const riskBadgeCls = (lvl: string) => {
                const l = (lvl || '').toLowerCase();
                if (l === 'high') return 'bg-rose-500/15 border-rose-500/35 text-rose-300';
                if (l === 'medium') return 'bg-amber-500/15 border-amber-500/35 text-amber-300';
                return 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300';
              };

              return (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  {/* Left Card: Key Ratios & Missing Explanations */}
                  <div className={`${t.card} p-4 space-y-2 text-xs font-mono`}>
                    <h2 className={`text-sm font-sans font-bold ${t.textHeading} mb-2`}>
                      Key Ratios &amp; Missing Explanations
                    </h2>
                    {ratiosNewsLoading ? (
                      <div className={`py-6 text-center ${t.textMuted}`}>Loading ratios...</div>
                    ) : (
                      [
                        ['P/E (TTM)', fmtNum(ratio?.pe_ttm, 1), ratio?.pe_reason],
                        ['P/B', fmtNum(ratio?.pb, 2), ratio?.pb_reason],
                        ['ROE %', fmtNum(ratio?.roe, 1), ratio?.roe_reason],
                        ['ROA % (TV)', fmtNum(merged?.return_on_assets, 1), null],
                        ['EPS TTM (TV)', fmtNum(merged?.earnings_per_share_basic_ttm, 2), null],
                        ['Net Margin %', isFinSector ? 'N/A — Financial' : fmtNum(ratio?.net_margin, 1), ratio?.net_margin_reason],
                        ['Debt / Equity', isFinSector ? 'N/A — Financial' : fmtNum(ratio?.debt_to_equity, 2), ratio?.de_reason],
                        ['Dividend Yield %', fmtNum(ratio?.div_yield, 1), ratio?.div_yield_reason],
                        ['Beta', fmtNum(ratio?.beta ?? merged?.beta, 2), null],
                        [
                          '52W High / Low',
                          `${fmtNum(ratio?.week_52_high ?? merged?.week_52_high)} / ${fmtNum(ratio?.week_52_low ?? merged?.week_52_low)}`,
                          null,
                        ],
                      ].map(([k, v, reason]) => (
                        <div key={k as string} className={`flex justify-between items-start py-1.5 border-b ${t.divider} gap-3`}>
                          <span className={t.textMuted}>{k as string}</span>
                          <div className="text-right">
                            <div className={t.textPrimary}>{v as string}</div>
                            {reason && (
                              <div className="text-[10px] font-sans text-amber-300/90 mt-0.5">
                                {String(reason)}
                              </div>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  {/* Right Card: Qualitative Scans & Announcements */}
                  <div className={`${t.card} p-4 space-y-3`}>
                    <h2 className={`text-sm font-bold ${t.textHeading}`}>
                      Qualitative Scans &amp; Announcements
                    </h2>
                    {ratiosNewsLoading ? (
                      <div className={`py-6 text-center text-xs ${t.textMuted}`}>Loading qualitative scans &amp; news...</div>
                    ) : (
                      <>
                        {scans.map((sc) => (
                          <div key={sc.id} className={`${t.subCard} p-3 text-xs space-y-1.5`}>
                            <div className="flex justify-between items-center text-[10px] font-mono">
                              <span className={`px-2 py-0.5 rounded-full border uppercase font-semibold ${riskBadgeCls(sc.overall_risk_level)}`}>
                                {sc.overall_risk_level}
                              </span>
                              <span className={t.textMuted}>{(sc.scanned_at || '').slice(0, 10)}</span>
                            </div>
                            <p className={`${t.textSecondary} leading-relaxed`}>{sc.summary_short || 'Scan completed.'}</p>
                            {sc.total_one_off_net_lkr != null && (
                              <div className="text-[10px] font-mono text-amber-300">
                                Net one-off items: {fmtCompactLkr(sc.total_one_off_net_lkr)}
                              </div>
                            )}
                            {Array.isArray(sc.one_off_items_json) && sc.one_off_items_json.length > 0 && (
                              <div className="text-[10px] text-amber-200/90">
                                One-off Items: {sc.one_off_items_json.map((x: any) => (typeof x === 'string' ? x : x?.label || x?.description || JSON.stringify(x))).join('; ')}
                              </div>
                            )}
                            {Array.isArray(sc.red_flags_json) && sc.red_flags_json.length > 0 && (
                              <div className="text-[10px] text-rose-300">
                                Red Flags: {sc.red_flags_json.map((x: any) => (typeof x === 'string' ? x : JSON.stringify(x))).join('; ')}
                              </div>
                            )}
                            {Array.isArray(sc.catalysts_json) && sc.catalysts_json.length > 0 && (
                              <div className="text-[10px] text-emerald-300">
                                Catalysts: {sc.catalysts_json.map((x: any) => (typeof x === 'string' ? x : JSON.stringify(x))).join('; ')}
                              </div>
                            )}
                          </div>
                        ))}
                        {newsItems.slice(0, 8).map((a) => (
                          <div key={a.id} className={`${t.subCard} p-2.5 text-xs`}>
                            <div className={`text-[10px] font-mono ${t.textMuted}`}>
                              {(a.published_at || '').slice(0, 10)} · {a.category}
                            </div>
                            <div className={t.textPrimary}>{a.title}</div>
                          </div>
                        ))}
                        {scans.length === 0 && newsItems.length === 0 && (
                          <div className={`text-xs ${t.textMuted} py-4`}>
                            No qualitative scans or announcements recorded for {selectedSymbol} yet.
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              );
            })()}

            {activeTab === 'valuation' && (
              <div className={`${t.card} flex flex-col items-center overflow-hidden`}>
                <div className={`w-full p-4 ${t.cardHeader} items-center justify-between flex`}>
                  <h2 className={`text-xs font-bold ${t.textHeading} uppercase`}>Intrinsic Valuation Engine</h2>
                  <StatusBadge variant="blue" className="tracking-widest">BETA v1.0</StatusBadge>
                </div>

                <div className="p-8 w-full space-y-6">
                  {fairValueSummary && (fairValueSummary.fair_value != null || fairValueSummary.stop_loss_atr != null) && (
                    <div className={`${t.subCard} p-4 space-y-3`}>
                      <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-2`}>
                        <div className="flex items-center gap-2">
                          <span className={`text-xs font-bold uppercase ${t.textHeading}`}>
                            Multi-Model Fair Value &amp; Margin of Safety
                          </span>
                          {fairValueSummary.fair_value_source && (
                            <StatusBadge variant="blue" className="text-[9px]">
                              {fairValueSummary.fair_value_source}
                            </StatusBadge>
                          )}
                        </div>
                        <StatusBadge
                          variant={
                            fairValueSummary.valuation_status === 'Undervalued'
                              ? 'emerald'
                              : fairValueSummary.valuation_status === 'Overvalued'
                                ? 'red'
                                : 'slate'
                          }
                        >
                          {fairValueSummary.valuation_status}
                        </StatusBadge>
                      </div>
                      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 text-[11px] font-mono">
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>COMPOSITE FV</span>
                          <strong className={t.textPrimary}>{fairValueSummary.fair_value != null ? `Rs. ${fairValueSummary.fair_value.toFixed(2)}` : 'N/A'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>MOS %</span>
                          <strong className={t.textPrimary}>
                            {fairValueSummary.margin_of_safety_pct != null
                              ? `${fairValueSummary.margin_of_safety_pct > 0 ? '+' : ''}${fairValueSummary.margin_of_safety_pct.toFixed(1)}%`
                              : 'N/A'}
                          </strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>
                            GRAHAM ({fairValueSummary.valuation_models.graham.source ?? '-'})
                          </span>
                          <strong className={t.textPrimary}>{fairValueSummary.valuation_models.graham.value != null ? `Rs. ${fairValueSummary.valuation_models.graham.value.toFixed(2)}` : '-'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>
                            NCAVPS ({fairValueSummary.valuation_models.ncavps.source ?? '-'})
                          </span>
                          <strong className={t.textPrimary}>{fairValueSummary.valuation_models.ncavps.value != null ? `Rs. ${fairValueSummary.valuation_models.ncavps.value.toFixed(2)}` : '-'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>
                            LYNCH ({fairValueSummary.valuation_models.lynch.source ?? '-'})
                          </span>
                          <strong className={t.textPrimary}>{fairValueSummary.valuation_models.lynch.value != null ? `Rs. ${fairValueSummary.valuation_models.lynch.value.toFixed(2)}` : '-'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>
                            DDM ({fairValueSummary.valuation_models.ddm.source ?? '-'})
                          </span>
                          <strong className={t.textPrimary}>{fairValueSummary.valuation_models.ddm.value != null ? `Rs. ${fairValueSummary.valuation_models.ddm.value.toFixed(2)}` : '-'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>STOP (2×ATR)</span>
                          <strong className={t.isDark ? 'text-amber-400' : 'text-amber-700'}>{fairValueSummary.stop_loss_atr != null ? `Rs. ${fairValueSummary.stop_loss_atr.toFixed(2)}` : '-'}</strong>
                        </div>
                        <div>
                          <span className={`${t.textMuted} block text-[10px]`}>RISK / SH</span>
                          <strong className={t.textPrimary}>{fairValueSummary.risk_per_share != null ? `Rs. ${fairValueSummary.risk_per_share.toFixed(2)}` : '-'}</strong>
                        </div>
                      </div>
                    </div>
                  )}
                  {(() => {
                    const annualReports = historicalData
                      .filter((d) => d.period_type === 'Annual')
                      .sort((a, b) => b.fiscal_year - a.fiscal_year);
                    const latest = annualReports[0] ?? null;
                    const refPrice =
                      dbClosePrice !== undefined
                        ? dbClosePrice
                        : liveQuotePrice !== undefined
                          ? liveQuotePrice
                          : tvFundamentals?.tv_close != null && Number(tvFundamentals.tv_close) > 0
                            ? Number(tvFundamentals.tv_close)
                            : undefined;
                    const priceSource =
                      dbClosePrice !== undefined || liveQuotePrice !== undefined
                        ? 'DB'
                        : tvFundamentals?.tv_close != null
                          ? 'TV Est.'
                          : null;
                    const marketCapVal =
                      symbolInfo.marketCap ??
                      (tvFundamentals?.market_cap != null ? Number(tvFundamentals.market_cap) : null);

                    const shares = latest
                      ? latest.shares_outstanding ||
                        symbolInfo.symbolIndexShareVolume ||
                        symbolInfo.quantity ||
                        0
                      : 0;
                    const annualEps =
                      latest && shares > 0
                        ? latest.eps_basic ?? (latest.net_profit != null ? latest.net_profit / shares : 0)
                        : 0;
                    const annualBvps = latest && shares > 0 && latest.total_equity ? latest.total_equity / shares : 0;

                    const effEpsVal =
                      fairValueSummary?.implied_eps != null
                        ? Number(fairValueSummary.implied_eps)
                        : annualEps !== 0
                          ? annualEps
                          : null;
                    const epsSource =
                      fairValueSummary?.implied_eps != null
                        ? fairValueSummary.implied_eps_source ?? 'DB'
                        : annualEps !== 0
                          ? 'DB'
                          : null;

                    const effBvpsVal =
                      fairValueSummary?.implied_bvps != null && Number(fairValueSummary.implied_bvps) > 0
                        ? Number(fairValueSummary.implied_bvps)
                        : annualBvps > 0
                          ? annualBvps
                          : null;
                    const bvpsSource =
                      fairValueSummary?.implied_bvps != null && Number(fairValueSummary.implied_bvps) > 0
                        ? fairValueSummary.implied_bvps_source ?? 'DB'
                        : annualBvps > 0
                          ? 'DB'
                          : null;

                    const dbPe =
                      fairValueSummary?.pe_ratio != null && Number(fairValueSummary.pe_ratio) > 0
                        ? Number(fairValueSummary.pe_ratio)
                        : effEpsVal !== null && effEpsVal > 0 && refPrice
                          ? refPrice / effEpsVal
                          : 0;
                    const dbPb =
                      fairValueSummary?.pb_ratio != null && Number(fairValueSummary.pb_ratio) > 0
                        ? Number(fairValueSummary.pb_ratio)
                        : effBvpsVal !== null && effBvpsVal > 0 && refPrice
                          ? refPrice / effBvpsVal
                          : 0;
                    const dbGraham =
                      effEpsVal !== null && effEpsVal > 0 && effBvpsVal !== null && effBvpsVal > 0
                        ? Math.sqrt(22.5 * effEpsVal * effBvpsVal)
                        : 0;

                    const tvPb =
                      tvFundamentals?.price_book_fq != null && Number(tvFundamentals.price_book_fq) > 0
                        ? Number(tvFundamentals.price_book_fq)
                        : 0;
                    const tvRoe =
                      tvFundamentals?.return_on_equity != null && Number.isFinite(Number(tvFundamentals.return_on_equity))
                        ? Number(tvFundamentals.return_on_equity)
                        : null;
                    const tvPeRaw =
                      tvFundamentals?.price_earnings_ttm != null && Number(tvFundamentals.price_earnings_ttm) > 0
                        ? Number(tvFundamentals.price_earnings_ttm)
                        : 0;
                    const tvPe =
                      tvPeRaw > 0
                        ? tvPeRaw
                        : tvPb > 0 && tvRoe !== null && tvRoe > 0
                          ? tvPb / (tvRoe / 100.0)
                          : 0;

                    const displayPe = dbPe > 0 ? dbPe : tvPe;
                    const peSource =
                      dbPe > 0
                        ? fairValueSummary?.pe_ratio != null
                          ? fairValueSummary.implied_eps_source ?? 'DB'
                          : epsSource ?? 'DB'
                        : tvPe > 0
                          ? 'TV Est.'
                          : null;
                    const displayPb = dbPb > 0 ? dbPb : tvPb;
                    const pbSource =
                      dbPb > 0
                        ? fairValueSummary?.pb_ratio != null
                          ? fairValueSummary.implied_bvps_source ?? 'DB'
                          : bvpsSource ?? 'DB'
                        : tvPb > 0
                          ? 'TV Est.'
                          : null;
                    const displayGraham =
                      fairValueSummary?.valuation_models.graham.value ?? (dbGraham > 0 ? dbGraham : 0);
                    const grahamSource =
                      fairValueSummary?.valuation_models.graham.source ?? (dbGraham > 0 ? 'DB' : null);
                    const grahamReason =
                      displayGraham > 0
                        ? null
                        : effEpsVal !== null && effEpsVal <= 0
                          ? 'N/A — Negative or zero EPS'
                          : effBvpsVal !== null && effBvpsVal <= 0
                            ? 'N/A — Negative or zero BVPS'
                            : 'N/A — Missing positive EPS or BVPS';

                    return (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                        <div className="space-y-6">
                          <div>
                            <h3 className={`text-[11px] font-bold uppercase ${t.textMuted} mb-2 tracking-wider border-b ${t.divider} pb-1`}>
                              Price Metrics
                            </h3>
                            <div className="grid grid-cols-2 gap-4">
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase flex items-center gap-1.5`}>
                                  Current Price
                                  {priceSource && (
                                    <StatusBadge variant="blue" className="text-[8px]">
                                      {priceSource}
                                    </StatusBadge>
                                  )}
                                </p>
                                <p className={`text-lg font-mono font-bold ${t.textPrimary}`}>
                                  Rs. {refPrice !== undefined ? refPrice.toFixed(2) : 'N/A'}
                                </p>
                              </div>
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase`}>Market Cap</p>
                                <p className={`text-lg font-mono font-bold ${t.textPrimary}`}>
                                  Rs.{' '}
                                  {marketCapVal && marketCapVal > 0
                                    ? (marketCapVal / 1000000000).toFixed(2) + 'B'
                                    : 'N/A'}
                                </p>
                              </div>
                            </div>
                          </div>

                          <div>
                            <h3 className={`text-[11px] font-bold uppercase ${t.textMuted} mb-2 tracking-wider border-b ${t.divider} pb-1 flex items-center justify-between gap-2`}>
                              <span>Derived Fundamentals</span>
                              {signalReportPeriod && (
                                <span className={`font-mono text-[10px] font-normal ${t.textMuted}`}>
                                  {signalReportPeriod}
                                </span>
                              )}
                            </h3>
                            <div className="grid grid-cols-2 gap-4">
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase flex items-center gap-1.5`}>
                                  Implied P/E
                                  {peSource && (
                                    <StatusBadge variant="blue" className="text-[8px]">
                                      {peSource}
                                    </StatusBadge>
                                  )}
                                </p>
                                <p className={`text-lg font-mono font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>
                                  {displayPe > 0 ? displayPe.toFixed(2) + 'x' : 'N/A'}
                                </p>
                              </div>
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase flex items-center gap-1.5`}>
                                  Implied P/B
                                  {pbSource && (
                                    <StatusBadge variant="blue" className="text-[8px]">
                                      {pbSource}
                                    </StatusBadge>
                                  )}
                                </p>
                                <p className={`text-lg font-mono font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>
                                  {displayPb > 0 ? displayPb.toFixed(2) + 'x' : 'N/A'}
                                </p>
                              </div>
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase flex items-center gap-1.5`}>
                                  Implied EPS
                                  {epsSource && (
                                    <StatusBadge variant="blue" className="text-[8px]">
                                      {epsSource}
                                    </StatusBadge>
                                  )}
                                </p>
                                <p className={`text-sm font-mono font-bold ${t.textPrimary}`}>
                                  {effEpsVal != null ? `Rs. ${effEpsVal.toFixed(2)}` : 'N/A'}
                                </p>
                              </div>
                              <div>
                                <p className={`text-[10px] ${t.textMuted} font-bold uppercase flex items-center gap-1.5`}>
                                  Implied BVPS
                                  {bvpsSource && (
                                    <StatusBadge variant="blue" className="text-[8px]">
                                      {bvpsSource}
                                    </StatusBadge>
                                  )}
                                </p>
                                <p className={`text-sm font-mono font-bold ${t.textPrimary}`}>
                                  {effBvpsVal != null && effBvpsVal > 0 ? `Rs. ${effBvpsVal.toFixed(2)}` : 'N/A'}
                                </p>
                              </div>
                              {tvFundamentals && (
                                <>
                                  <div>
                                    <p className={`text-[10px] ${t.textMuted} font-bold uppercase`}>TV ROE / Div %</p>
                                    <p className={`text-sm font-mono font-bold ${t.textPrimary}`}>
                                      {tvFundamentals.return_on_equity != null ? `${Number(tvFundamentals.return_on_equity).toFixed(1)}%` : '-'} /{' '}
                                      {tvFundamentals.dividends_yield != null ? `${Number(tvFundamentals.dividends_yield).toFixed(2)}%` : '-'}
                                    </p>
                                  </div>
                                  <div>
                                    <p className={`text-[10px] ${t.textMuted} font-bold uppercase`}>TV Debt / Equity</p>
                                    <p className={`text-sm font-mono font-bold ${t.textPrimary}`}>
                                      {tvFundamentals.debt_to_equity != null ? Number(tvFundamentals.debt_to_equity).toFixed(2) : '-'}
                                    </p>
                                  </div>
                                </>
                              )}
                              {(() => {
                                const rawSector = String(
                                  symbolInfo.sectorName ||
                                    symbolInfo.sector ||
                                    macroImpact?.sector ||
                                    companies.find((c) => c.symbol === selectedSymbol)?.sector ||
                                    ''
                                )
                                  .trim()
                                  .toLowerCase();
                                const isFinancialSector = [
                                  'banks',
                                  'diversified financials',
                                  'insurance',
                                ].includes(rawSector);
                                return (
                                  <div className="col-span-2 pt-2">
                                    <div className={`${t.subCard} p-3 flex justify-between items-center gap-3`}>
                                      <div>
                                        <p className={`text-[10px] ${t.textSecondary} font-bold uppercase flex items-center gap-1.5 flex-wrap`}>
                                          Graham Number (Fair Value)
                                          {isFinancialSector ? (
                                            <StatusBadge variant="slate" className="text-[8px]">
                                              SECTOR EXCLUDED
                                            </StatusBadge>
                                          ) : (
                                            <>
                                              {fairValueSummary?.used_core_earnings && (
                                                <span
                                                  className={`px-1 text-[8px] font-bold uppercase rounded ${getBadgeClass('amber', t.isDark)}`}
                                                  title={`Core (ex-one-off) earnings applied${fairValueSummary.core_pe != null ? ` | Core P/E: ${fairValueSummary.core_pe}x` : ''}`}
                                                >
                                                  CORE FV
                                                </span>
                                              )}
                                              {fairValueSummary?.valuation_guard_reason && (
                                                <span
                                                  className={`px-1 text-[8px] font-bold uppercase rounded ${getBadgeClass('red', t.isDark)}`}
                                                  title={fairValueSummary.valuation_guard_reason}
                                                >
                                                  VAL CAPPED
                                                </span>
                                              )}
                                              {grahamSource && (
                                                <StatusBadge variant="blue" className="text-[8px]">
                                                  {grahamSource}
                                                </StatusBadge>
                                              )}
                                            </>
                                          )}
                                        </p>
                                        <p className={`text-[9px] ${t.textMuted} font-mono mt-0.5 max-w-[260px]`}>
                                          {isFinancialSector
                                            ? 'Not applicable for Financial Sector (valued via Excess ROE & DDM)'
                                            : grahamReason
                                              ? `${grahamReason}${effBvpsVal != null ? ` · TV BVPS: Rs. ${effBvpsVal.toFixed(2)}` : ''}${tvRoe != null ? ` · TV ROE: ${tvRoe.toFixed(1)}%` : ''}`
                                              : 'SQRT(22.5 × EPS × BVPS)'}
                                        </p>
                                      </div>
                                      {isFinancialSector ? (
                                        <p className={`text-2xl font-mono font-bold ${t.textMuted}`}>N/A</p>
                                      ) : (
                                        <p className={`text-2xl font-mono font-bold ${t.isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                                          Rs. {displayGraham > 0 ? displayGraham.toFixed(2) : 'N/A'}
                                        </p>
                                      )}
                                    </div>
                                    {!isFinancialSector && displayGraham > 0 && refPrice && (
                                      <div className="mt-2 text-right">
                                        <StatusBadge variant={refPrice < displayGraham ? 'emerald' : 'red'}>
                                          {refPrice < displayGraham
                                            ? (((displayGraham - refPrice) / refPrice) * 100).toFixed(1) +
                                              '% UNDERVALUED'
                                            : (((refPrice - displayGraham) / displayGraham) * 100).toFixed(1) +
                                              '% OVERVALUED'}
                                        </StatusBadge>
                                      </div>
                                    )}
                                  </div>
                                );
                              })()}
                            </div>
                          </div>
                        </div>

                        <div className={`${t.subCard} p-5 text-center flex flex-col justify-center items-center h-full relative overflow-hidden space-y-4`}>
                          <div className="absolute top-0 w-full h-1 bg-gradient-to-r from-blue-500 to-emerald-500" />
                          <h4 className={`font-bold ${t.textHeading} uppercase tracking-widest text-xs`}>
                            Automated Valuation Notice
                          </h4>
                          <p className={`text-[11px] ${t.textSecondary} font-mono text-justify leading-relaxed`}>
                            {latest
                              ? 'The Intrinsic Valuation Engine blends verified DB filings with Graham, NCAVPS, Lynch, DDM, and ATR risk levels. Use the Signal tab for full pillar scoring.'
                              : 'Full verified PDF report extraction is pending for this company. Estimates shown with TV Est. badges use TradingView TTM/FQ snapshots and DB price/ATR until an annual report is verified.'}
                          </p>
                          {!latest && (
                            <button
                              onClick={() => handleSubTabChange('ingest')}
                              className={`${t.primaryBtn} px-4 py-2 text-[11px] font-bold uppercase tracking-wider cursor-pointer`}
                            >
                              Add Annual Report Data
                            </button>
                          )}
                          <div className={`${getBadgeClass('blue', t.isDark)} rounded-lg text-[10px] px-3 py-2 uppercase font-bold italic tracking-wider`}>
                            For Personal Research Only. Not Financial Advice.
                          </div>
                        </div>
                      </div>
                    );
                  })()}
                </div>
              </div>
            )}
            {activeTab === 'technical' && (
              <div className={`${t.card} p-4 space-y-4`}>
                <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-3`}>
                  <div>
                    <h2 className={`text-xs font-bold ${t.textHeading} uppercase tracking-wider`}>
                      Technical Analysis &amp; Confluence
                    </h2>
                    <p className={`text-[10px] font-mono ${t.textMuted} mt-0.5`}>
                      4-Dimension Technical Confluence + Local DB OHLCV Indicators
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
                      <>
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
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono">
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>RSI (14)</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.rsi_14 ?? '-'}</strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>MACD Hist</span>
                            <strong className={t.textPrimary}>{techConfluence.tech_breakdown.macd_hist ?? '-'}</strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>EMA 50 / 200</span>
                            <strong className={t.textPrimary}>
                              {techConfluence.tech_breakdown.ema_50 ?? '-'} / {techConfluence.tech_breakdown.ema_200 ?? '-'}
                            </strong>
                          </div>
                          <div className={`${t.card} p-2`}>
                            <span className={`${t.textMuted} block`}>ATR %</span>
                            <strong className={t.textPrimary}>
                              {techConfluence.tech_breakdown.atr_pct != null
                                ? `${techConfluence.tech_breakdown.atr_pct}%`
                                : '-'}
                            </strong>
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                ) : (
                  <p className={`text-[11px] font-mono ${t.textMuted}`}>
                    No 4-dimension confluence summary available yet for this symbol.
                  </p>
                )}

                {techSignals ? (
                  <div className="space-y-3">
                    <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 text-[11px] font-mono">
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>EMA 9 / 21</span>
                        <strong className={t.textPrimary}>
                          {techSignals.ema_9 != null ? Number(techSignals.ema_9).toFixed(2) : '-'} /{' '}
                          {techSignals.ema_21 != null ? Number(techSignals.ema_21).toFixed(2) : '-'}
                        </strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>EMA 50 / 200</span>
                        <strong className={t.textPrimary}>
                          {techSignals.ema_50 != null ? Number(techSignals.ema_50).toFixed(2) : '-'} /{' '}
                          {techSignals.ema_200 != null ? Number(techSignals.ema_200).toFixed(2) : '-'}
                        </strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>RSI (14)</span>
                        <strong className={t.textPrimary}>{techSignals.rsi_14 != null ? Number(techSignals.rsi_14).toFixed(2) : '-'}</strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>MACD / Sig</span>
                        <strong className={t.textPrimary}>
                          {techSignals.macd != null ? Number(techSignals.macd).toFixed(2) : '-'} /{' '}
                          {techSignals.macd_signal != null ? Number(techSignals.macd_signal).toFixed(2) : '-'}
                        </strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>Bollinger (L / M / U)</span>
                        <strong className={t.textPrimary}>
                          {techSignals.bb_lower != null ? Number(techSignals.bb_lower).toFixed(2) : '-'} /{' '}
                          {techSignals.bb_mid != null ? Number(techSignals.bb_mid).toFixed(2) : '-'} /{' '}
                          {techSignals.bb_upper != null ? Number(techSignals.bb_upper).toFixed(2) : '-'}
                        </strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>ATR (14)</span>
                        <strong className={t.textPrimary}>{techSignals.atr_14 != null ? Number(techSignals.atr_14).toFixed(2) : '-'}</strong>
                      </div>
                      <div>
                        <span className={`${t.textMuted} block text-[10px]`}>OBV</span>
                        <strong className={t.textPrimary}>{techSignals.obv != null ? Number(techSignals.obv).toLocaleString() : '-'}</strong>
                      </div>
                    </div>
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
                  </div>
                ) : (
                  <p className={`text-[11px] font-mono ${t.textMuted}`}>
                    No computed technical signals stored for this symbol yet.
                  </p>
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
