import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, Bookmark, GitCompare, Info, PieChart } from 'lucide-react';
import { MacroReferenceModal, type MacroReferenceTarget } from '../components/MacroReferenceModal.tsx';
import CompanyFinancialsTab from '../components/company/CompanyFinancialsTab.tsx';
import CompanyOverviewTab from '../components/company/CompanyOverviewTab.tsx';
import CompanyRatiosNewsTab from '../components/company/CompanyRatiosNewsTab.tsx';
import CompanySignalTab from '../components/company/CompanySignalTab.tsx';
import CompanyTechnicalTab from '../components/company/CompanyTechnicalTab.tsx';
import CompanyValuationTab from '../components/company/CompanyValuationTab.tsx';
import { DualConvictionBadges } from '../components/QuantInsights.tsx';
import { MetricLabel } from '../components/ui/MetricHelp.tsx';
import { useAuth } from '../lib/auth.tsx';
import { fetchActiveMacroEvents, fetchCompanies, fetchCompanyBundle, fetchLatestMacroRegime, fetchMacroOfficialIndicators } from '../lib/data.ts';
import { buildMacroReferencePayload } from '../lib/macroReference.ts';
import { computeReferenceTradeLevels } from '../lib/tradeLevels.ts';
import {
  fmtMonth,
  fmtNum,
  fmtSigned,
  getShareClass,
  getSiblingSymbol,
  isFinancialSector,
  ratingBadgeClass,
  safetyBadgeClass,
} from '../lib/format.ts';
import { extractQuantInsights } from '../lib/quantInsights.ts';
import { supabase } from '../lib/supabase.ts';
import type {
  AnnouncementRow,
  Company,
  ComputedRatio,
  MacroEventOverlay,
  MacroOfficialIndicator,
  MacroRegimeSnapshot,
  MergedFundamental,
  PriceDaily,
  QualitativeScan,
  ReportRow,
  ScoreRow,
  TechnicalSignalLatest,
} from '../types.ts';

type DetailTab = 'overview' | 'signal' | 'technical' | 'financials' | 'valuation' | 'ratios';

function computeDetailNetRrBlockReason(score: ScoreRow | null, latestPrice: number | null): string {
  if (!score) return 'No Data';
  if (score.rating === 'Insufficient data') return 'No Data';
  if (score.rating === 'Sell' || score.rating === 'Strong Sell') return 'Sell';
  if (score.safety_tier === 'High Risk') return 'High Risk';
  const flags = Array.isArray(score.flags_json) ? score.flags_json : [];
  const note = String(score.rating_note || '').toLowerCase();
  if (flags.some((f) => String(f).includes('Severely stale')) || note.includes('severely stale')) return 'Stale >18m';
  const q = extractQuantInsights(score as any);
  const redFlags = Array.isArray(score.drivers_json?.red_flags) ? score.drivers_json.red_flags : [];
  if (q.valueTrapFlag || redFlags.includes('Value Trap Risk')) return 'Value Trap';
  if (
    (score.market_stage || '').startsWith('Stage 4') &&
    (score.action_status === 'AVOID / EXIT' ||
      ((score.safety_tier === 'Caution' || score.safety_tier === 'High Risk') &&
        (q.beneishFlag || q.valueTrapFlag || (q.maxDrawdown252d != null && q.maxDrawdown252d >= 50))))
  ) {
    return 'Stage 4';
  }
  if (score.fair_value != null && latestPrice != null && latestPrice > 0 && score.fair_value <= latestPrice * 1.023) {
    return 'FV < Px';
  }
  if (score.net_rr_ratio === 0) return 'FV < Px';
  if (score.fair_value == null && !(score.market_stage || '').startsWith('Stage 2')) return 'No FV';
  return 'No Stop/Target';
}

function computeOptExclusion(score: ScoreRow | null): string | null {
  if (!score) return null;
  if (score.rating !== 'Strong Buy' && score.rating !== 'Buy') return null;
  if ((score.market_stage || '').startsWith('Stage 4')) return 'Downtrend (Stage 4)';
  if (score.safety_tier === 'High Risk') return 'High Risk safety tier';
  const flags = Array.isArray(score.flags_json) ? score.flags_json : [];
  if (flags.includes('Illiquid')) return 'Thin liquidity';
  if (flags.some((f) => String(f).includes('Severely stale'))) return 'Outdated filing (>18m)';
  const q = extractQuantInsights(score as any);
  if (q.beneishFlag) return 'Earnings quality warning';
  if (q.valueTrapFlag) return 'Value Trap Risk';
  return null;
}

export default function CompanyDetailPage() {
  const { symbol = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const decodedSym = decodeURIComponent(symbol).toUpperCase();
  const navigate = useNavigate();
  const { user } = useAuth();

  const initialTab = (searchParams.get('tab') as DetailTab | null);
  const validTabs: DetailTab[] = ['overview', 'signal', 'technical', 'financials', 'valuation', 'ratios'];
  const [tab, setTab] = useState<DetailTab>(initialTab && validTabs.includes(initialTab) ? initialTab : 'overview');
  const [loading, setLoading] = useState(true);
  const [allCompanies, setAllCompanies] = useState<Company[]>([]);
  const [company, setCompany] = useState<Company | null>(null);
  const [score, setScore] = useState<ScoreRow | null>(null);
  const [ratio, setRatio] = useState<ComputedRatio | null>(null);
  const [merged, setMerged] = useState<MergedFundamental | null>(null);
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [prices, setPrices] = useState<PriceDaily[]>([]);
  const [signal, setSignal] = useState<TechnicalSignalLatest | null>(null);
  const [scans, setScans] = useState<QualitativeScan[]>([]);
  const [announcements, setAnnouncements] = useState<AnnouncementRow[]>([]);
  const [macro, setMacro] = useState<MacroRegimeSnapshot | null>(null);
  const [macroIndicators, setMacroIndicators] = useState<MacroOfficialIndicator[]>([]);
  const [macroEvents, setMacroEvents] = useState<MacroEventOverlay[]>([]);
  const [refTarget, setRefTarget] = useState<MacroReferenceTarget | null>(null);
  const [watchNotice, setWatchNotice] = useState<string | null>(null);

  useEffect(() => {
    const qTab = searchParams.get('tab') as DetailTab | null;
    if (qTab && validTabs.includes(qTab) && qTab !== tab) setTab(qTab);
  }, [searchParams]);

  useEffect(() => {
    setLoading(true);
    setWatchNotice(null);
    Promise.all([
      fetchCompanyBundle(decodedSym),
      fetchCompanies(),
      fetchLatestMacroRegime(),
      fetchMacroOfficialIndicators(),
      fetchActiveMacroEvents(),
    ]).then(([b, list, m, ind, evs]) => {
      setCompany(b.company);
      setScore(b.score);
      setRatio(b.ratio);
      setMerged(b.merged);
      setReports(b.reports);
      setPrices(b.prices);
      setSignal(b.signal);
      setScans(b.scans);
      setAnnouncements(b.announcements);
      setAllCompanies(list);
      setMacro(m);
      setMacroIndicators(ind);
      setMacroEvents(evs);
      setLoading(false);
    });
  }, [decodedSym]);

  const macroRef = useMemo(
    () => (macroIndicators.length > 0 || macro ? buildMacroReferencePayload(macroIndicators, macro, macroEvents) : null),
    [macroIndicators, macro, macroEvents],
  );

  const changeTab = (next: DetailTab) => {
    setTab(next);
    setSearchParams(next === 'overview' ? {} : { tab: next }, { replace: true });
  };

  const siblingSym = useMemo(() => {
    const cand = getSiblingSymbol(decodedSym);
    return cand && allCompanies.some((c) => c.symbol === cand) ? cand : null;
  }, [decodedSym, allCompanies]);

  const peerSymbols = useMemo(() => {
    if (!company) return [];
    return allCompanies
      .filter((c) => c.sector === company.sector && c.symbol !== company.symbol)
      .slice(0, 2)
      .map((c) => c.symbol);
  }, [allCompanies, company]);

  const avgTurnover60d = useMemo(() => {
    const slice = prices.slice(-60).map((p) => p.turnover).filter((v): v is number => v !== null && Number.isFinite(v));
    if (!slice.length) return null;
    const sorted = [...slice].sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
  }, [prices]);

  const handleAddWatchlist = async () => {
    if (!user || !supabase) {
      setWatchNotice('Sign in with Google to save to your synced watchlist.');
      return;
    }
    await supabase.from('user_watchlist').upsert({
      user_id: user.id,
      symbol: decodedSym,
      last_seen_rating: score?.rating || null,
    });
    setWatchNotice(`Saved ${decodedSym} to your watchlist.`);
  };

  if (loading) return <div className="glass-card p-8 text-center text-sm text-[var(--text-muted)]">Loading {decodedSym}...</div>;
  if (!company) {
    return (
      <div className="glass-card p-8 text-center space-y-3">
        <div className="text-lg font-bold text-[var(--text-primary)]">Company {decodedSym} not found</div>
        <Link to="/recommendations" className="text-xs text-sky-400 hover:underline">Back to Screener</Link>
      </div>
    );
  }

  const finSector = isFinancialSector(company.sector);
  const curPrice = ratio?.latest_price ?? signal?.close ?? merged?.cse_close ?? merged?.tv_close ?? null;
  const refLevels = computeReferenceTradeLevels(score, curPrice);
  const netRrBlockReason = refLevels.setup_gate_reason || computeDetailNetRrBlockReason(score, curPrice);
  const optEx = computeOptExclusion(score);
  const latestScan = scans[0] || null;
  const marketCap = ratio?.market_cap ?? merged?.market_cap ?? company.market_cap ?? null;

  return (
    <div className="space-y-4">
      {/* Executive Header */}
      <section className="glass-card p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-lg font-bold text-sky-600 dark:text-sky-300">{company.symbol}</span>
              <span className="px-2 py-0.5 rounded-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[10px] font-semibold text-[var(--text-secondary)]">
                {getShareClass(company.symbol)}
              </span>
              {company.is_sp_sl20 && (
                <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-700 dark:text-amber-300 text-[10px] font-semibold">
                  S&amp;P SL20
                </span>
              )}
              {siblingSym && (
                <button
                  type="button"
                  onClick={() => navigate(`/company/${encodeURIComponent(siblingSym)}`)}
                  className="px-2 py-0.5 accent-chip text-[10px] font-mono inline-flex items-center gap-1"
                >
                  <ArrowLeftRight size={10} /> Switch to {siblingSym}
                </button>
              )}
            </div>
            <h1 className="text-xl sm:text-2xl font-bold text-[var(--text-primary)]">{company.name}</h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
              <span>{company.sector}</span>
              <span>· FY End: {fmtMonth(company.fiscal_year_end_month)}</span>
              {score?.report_period_used && <span>· Latest Period: {score.report_period_used}</span>}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <div className="text-right">
              <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                Price ({ratio?.latest_price_date || signal?.trade_date || '—'})
              </div>
              <div className="text-2xl font-mono font-bold tabular-nums text-[var(--text-primary)]">
                Rs {fmtNum(curPrice)}
              </div>
            </div>
            <div className="text-right">
              <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Rating &amp; Score</div>
              <div className="flex items-center justify-end gap-2">
                <span className="text-2xl font-mono font-bold tabular-nums text-[var(--text-primary)]">
                  {fmtNum(score?.composite, 1)}
                </span>
                <span className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${ratingBadgeClass(score?.rating)}`}>
                  {score?.rating || 'Insufficient data'}
                </span>
              </div>
              {score?.base_rating && score.base_rating !== score.rating && (
                <div className="text-[10px] font-mono text-amber-600 dark:text-amber-300">
                  {score.base_rating} → {score.rating}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Hero KPI Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 pt-3 border-t border-[var(--border-subtle)] text-xs font-mono tabular-nums">
          <div className="glass-sub p-2.5">
            <div className="text-[9px] font-sans uppercase text-[var(--text-muted)]"><MetricLabel label="Intrinsic FV" term="fair value" /></div>
            <div className="font-bold text-[var(--text-primary)] mt-0.5">{score?.fair_value != null ? `Rs ${fmtNum(score.fair_value, 2)}` : 'No FV'}</div>
            <div className={`text-[10px] ${(score?.mos_pct ?? 0) >= 15 ? 'text-emerald-500' : (score?.mos_pct ?? 0) <= -15 ? 'text-rose-500' : 'text-[var(--text-muted)]'}`}>
              MoS {score?.mos_pct != null ? fmtSigned(score.mos_pct, 1, '%') : '—'}
              {score?.base_mos_pct != null && score?.mos_pct != null && Math.abs(score.base_mos_pct - score.mos_pct) >= 0.1 ? ` (Base ${fmtSigned(score.base_mos_pct, 1, '%')})` : ''}
            </div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[9px] font-sans uppercase text-[var(--text-muted)]"><MetricLabel label="Safety Tier" term="optimizer gate" /></div>
            <div className="mt-1">
              <span className={`px-2 py-0.5 rounded border text-[10px] font-sans font-semibold ${safetyBadgeClass(score?.safety_tier)}`}>
                {score?.safety_tier || '—'}
              </span>
            </div>
            {optEx && <div className="text-[9px] font-sans text-amber-600 dark:text-amber-300 mt-1 truncate" title={optEx}>Shield: {optEx}</div>}
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[9px] font-sans uppercase text-[var(--text-muted)]"><MetricLabel label="Trade Net R:R" term="net r:r" /></div>
            {refLevels.is_actionable_setup && score?.net_rr_ratio != null ? (
              <div className={`font-bold text-sm mt-0.5 ${score.net_rr_ratio >= 2 ? 'text-emerald-500' : score.net_rr_ratio >= 1.2 ? 'text-amber-500' : 'text-rose-500'}`}>
                {score.net_rr_ratio.toFixed(2)}x
              </div>
            ) : refLevels.ref_net_rr_ratio != null ? (
              <div className="mt-0.5 space-y-0.5">
                <div className="flex items-center gap-1 flex-wrap">
                  <span className="font-bold text-xs text-[var(--text-secondary)]">{refLevels.ref_net_rr_ratio.toFixed(2)}x</span>
                  <span className="px-1 py-0 rounded border border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-300 text-[8px] font-sans font-semibold">Ref</span>
                  <span className="px-1 py-0 rounded border text-[8px] font-sans tag-neutral">
                    <MetricLabel label={netRrBlockReason} term={netRrBlockReason} />
                  </span>
                </div>
                <div className="text-[9px] text-[var(--text-muted)]">
                  SL {refLevels.ref_stop_loss != null ? refLevels.ref_stop_loss.toFixed(2) : '—'} · T {refLevels.ref_target_price != null ? refLevels.ref_target_price.toFixed(2) : '—'}
                </div>
              </div>
            ) : (
              <div className="mt-1 space-y-0.5">
                <div className="text-[10px] font-sans font-semibold text-amber-600 dark:text-amber-300">
                  <MetricLabel label={netRrBlockReason} term={netRrBlockReason} />
                </div>
                {(refLevels.ref_stop_loss != null || refLevels.ref_target_price != null) && (
                  <div className="text-[9px] text-[var(--text-muted)]">
                    SL {refLevels.ref_stop_loss != null ? refLevels.ref_stop_loss.toFixed(2) : '—'} · T {refLevels.ref_target_price != null ? refLevels.ref_target_price.toFixed(2) : '—'}
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="glass-sub p-2.5">
            <div className="flex items-center justify-between gap-1">
              <div className="text-[9px] font-sans uppercase text-[var(--text-muted)]"><MetricLabel label="Macro 1Y R:R" term="macro 1y r:r" /></div>
              <button
                type="button"
                onClick={() => setRefTarget({ kind: 'sector', sector: company.sector })}
                className="inline-flex items-center gap-0.5 text-[9px] font-sans text-sky-600 dark:text-sky-400 hover:underline"
                title={`Why ${company.sector} macro score?`}
              >
                <Info size={10} /> Why?
              </button>
            </div>
            <div className="font-bold text-sm mt-0.5 text-[var(--text-primary)]">
              {score?.macro_risk_reward_ratio != null ? `${score.macro_risk_reward_ratio.toFixed(2)}x` : '—'}
            </div>
            <div className="text-[10px] font-sans text-[var(--text-muted)]">{score?.macro_risk_level || '—'}</div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[9px] font-sans uppercase text-[var(--text-muted)]">Conviction</div>
            <div className="mt-1">{score && <DualConvictionBadges row={score as any} />}</div>
          </div>
          <div className="glass-sub p-2.5 flex flex-col justify-between gap-1.5">
            <div className="flex flex-wrap gap-1.5">
              <button type="button" onClick={() => void handleAddWatchlist()} className="px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[10px] font-sans font-semibold inline-flex items-center gap-1">
                <Bookmark size={11} /> Save
              </button>
              <Link to={`/compare?s=${encodeURIComponent([company.symbol, ...peerSymbols].join(','))}`} className="px-2 py-1 accent-soft-btn text-[10px] font-sans font-semibold inline-flex items-center gap-1">
                <GitCompare size={11} /> Compare
              </Link>
              <Link to={`/optimizer?symbols=${encodeURIComponent(company.symbol)}`} className="px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[10px] font-sans font-semibold inline-flex items-center gap-1">
                <PieChart size={11} /> Plan
              </Link>
            </div>
            {watchNotice && <span className="text-[9px] font-sans text-emerald-500 leading-tight">{watchNotice}</span>}
          </div>
        </div>
      </section>

      {/* 6-Tab Investor Bar */}
      <div className="flex items-center overflow-x-auto gap-1.5 pb-0.5">
        {([
          ['overview', 'Overview'],
          ['signal', 'Signal & Quality'],
          ['technical', 'Technical'],
          ['financials', `Financials (${reports.length})`],
          ['valuation', 'Valuation'],
          ['ratios', `Ratios & News (${announcements.length})`],
        ] as [DetailTab, string][]).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => changeTab(k)}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold border whitespace-nowrap shrink-0 transition-colors ${
              tab === k
                ? 'bg-blue-500/20 border-sky-400/50 text-sky-700 dark:text-sky-200'
                : 'glass-sub text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <CompanyOverviewTab symbol={company.symbol} sector={company.sector} score={score} latestScan={latestScan} />
      )}
      {tab === 'signal' && (
        <CompanySignalTab score={score} curPrice={curPrice} netRrBlockReason={netRrBlockReason} />
      )}
      {tab === 'technical' && (
        <CompanyTechnicalTab
          symbol={company.symbol}
          score={score}
          signal={signal}
          ratio={ratio}
          merged={merged}
          prices={prices}
          avgDailyTurnover={avgTurnover60d}
        />
      )}
      {tab === 'financials' && (
        <CompanyFinancialsTab symbol={company.symbol} finSector={finSector} reports={reports} />
      )}
      {tab === 'valuation' && (
        <CompanyValuationTab
          symbol={company.symbol}
          sector={company.sector}
          finSector={finSector}
          curPrice={curPrice}
          marketCap={marketCap}
          score={score}
          ratio={ratio}
          merged={merged}
          latestScan={latestScan}
        />
      )}
      {tab === 'ratios' && (
        <CompanyRatiosNewsTab
          symbol={company.symbol}
          finSector={finSector}
          score={score}
          ratio={ratio}
          merged={merged}
          scans={scans}
          announcements={announcements}
        />
      )}

      <MacroReferenceModal target={refTarget} payload={macroRef} onClose={() => setRefTarget(null)} />
    </div>
  );
}
