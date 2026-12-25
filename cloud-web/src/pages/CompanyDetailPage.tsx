import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeftRight, Bookmark, GitCompare, ShieldCheck } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { DualConvictionBadges, QuantLongitudinalCard } from '../components/QuantInsights.tsx';
import {
  extractQuantInsights,
  extractScoreDrivers,
  fmtDecPct,
  fmtMult,
  fmtPct,
  fmtScore,
} from '../lib/quantInsights.ts';
import TradingViewChart from '../components/TradingViewChart.tsx';
import type {
  AnnouncementRow,
  Company,
  ComputedRatio,
  MergedFundamental,
  PriceDaily,
  QualitativeScan,
  ReportRow,
  ScoreRow,
  TechnicalSignalLatest,
} from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchCompanyBundle, fetchCompanies } from '../lib/data.ts';
import {
  actionBadgeClass,
  fmtCompactLkr,
  fmtMonth,
  fmtNum,
  fmtSigned,
  fmtUnitValue,
  getShareClass,
  getSiblingSymbol,
  humanizeSnakeCase,
  isFinancialSector,
  parseQualitativeItems,
  qualRiskBadgeClass,
  ratingBadgeClass,
  safetyBadgeClass,
  techBadgeClass,
  verificationBadgeInfo,
} from '../lib/format.ts';
import { supabase } from '../lib/supabase.ts';

type DetailTab = 'overview' | 'radar' | 'financials' | 'ratios';

function computeDetailNetRrBlockReason(score: ScoreRow | null, latestPrice: number | null): string {
  if (!score) return 'No Data';
  if (score.rating === 'Insufficient data') return 'No Data';
  if (score.rating === 'Sell' || score.rating === 'Strong Sell') return 'Sell';
  if (score.safety_tier === 'High Risk') return 'High Risk';
  const flags = Array.isArray(score.flags_json) ? score.flags_json : [];
  const note = String(score.rating_note || '').toLowerCase();
  if (flags.some((f) => String(f).includes('Severely stale')) || note.includes('severely stale')) {
    return 'Stale >18m';
  }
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

export default function CompanyDetailPage() {
  const { symbol = '' } = useParams();
  const decodedSym = decodeURIComponent(symbol).toUpperCase();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [tab, setTab] = useState<DetailTab>('overview');
  const [unit, setUnit] = useState<'Mn' | 'K'>('Mn');
  const [basis, setBasis] = useState<'Group' | 'Company'>('Group');
  const [periodFilter, setPeriodFilter] = useState<'Annual' | 'Quarterly'>('Annual');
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
  const [watchNotice, setWatchNotice] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setWatchNotice(null);
    Promise.all([fetchCompanyBundle(decodedSym), fetchCompanies()]).then(([b, list]) => {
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
      const hasGroup = b.reports.some((r) => r.level === 'Group');
      setBasis(!hasGroup && b.reports.some((r) => r.level === 'Company') ? 'Company' : 'Group');
      setLoading(false);
    });
  }, [decodedSym]);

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

  const filteredReports = useMemo(() => {
    return reports
      .filter((r) => r.level === basis)
      .filter((r) => (periodFilter === 'Annual' ? r.period === 'Annual' : r.period !== 'Annual'))
      .sort((a, b) => b.fiscal_year - a.fiscal_year || b.period.localeCompare(a.period));
  }, [reports, basis, periodFilter]);

  const latestReport = reports[0] || null;
  const finSector = isFinancialSector(company?.sector);
  const curPrice = ratio?.latest_price ?? signal?.close ?? null;
  const playbooks = Array.isArray(score?.playbooks_json) ? score.playbooks_json : [];
  const quant = useMemo(() => extractQuantInsights(score as any), [score]);
  const mergedDrivers = useMemo(() => extractScoreDrivers(score as any), [score]);
  const latestScan = scans[0] || null;
  const scoreMetrics = useMemo(() => {
    const raw = score?.drivers_json as unknown;
    if (!raw) return {} as Record<string, number | string | null>;
    const obj = typeof raw === 'string'
      ? (() => {
          try {
            return JSON.parse(raw) as Record<string, any>;
          } catch {
            return {};
          }
        })()
      : (raw as Record<string, any>);
    return (obj?.metrics && typeof obj.metrics === 'object' ? obj.metrics : {}) as Record<string, number | string | null>;
  }, [score]);
  const numMetric = (k: string): number | null => {
    const v = scoreMetrics[k];
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const stopClamped = useMemo(() => {
    const txt = `${score?.action_reason || ''} ${(score?.flags_json || []).join(' ')}`.toLowerCase();
    return txt.includes('clamp') || txt.includes('-15%');
  }, [score]);
  const verifiedReportsCount = useMemo(
    () => reports.filter((r) => r.status === 'valid' || r.status === 'verified' || r.verification_method === 'manual' || r.verification_method === 'ai_verified').length || reports.length,
    [reports],
  );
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

  if (loading) return <div className="glass-card p-8 text-center text-sm text-slate-400">Loading {decodedSym}...</div>;
  if (!company) {
    return (
      <div className="glass-card p-8 text-center space-y-3">
        <div className="text-lg font-bold text-white">Company {decodedSym} not found</div>
        <Link to="/recommendations" className="text-xs text-sky-400 hover:underline">Back to Screener</Link>
      </div>
    );
  }

  const bbMarkerPct =
    signal && signal.bb_lower != null && signal.bb_upper != null && signal.bb_upper > signal.bb_lower
      ? Math.max(2, Math.min(98, ((signal.close - signal.bb_lower) / (signal.bb_upper - signal.bb_lower)) * 100))
      : 50;

  return (
    <div className="space-y-4">
      <section className="glass-card p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-lg font-bold text-sky-300">{company.symbol}</span>
              <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] font-semibold text-slate-200">{getShareClass(company.symbol)}</span>
              {company.is_sp_sl20 && <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-[10px] font-semibold">S&amp;P SL20</span>}
              {siblingSym && (
                <button type="button" onClick={() => navigate(`/company/${encodeURIComponent(siblingSym)}`)} className="px-2 py-0.5 accent-chip text-[10px] font-mono-num inline-flex items-center gap-1">
                  <ArrowLeftRight size={10} /> Switch to {siblingSym}
                </button>
              )}
            </div>
            <h1 className="text-xl sm:text-2xl font-bold text-white">{company.name}</h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span>{company.sector}</span>
              <span>· FY End: {fmtMonth(company.fiscal_year_end_month)}</span>
              {latestReport && (
                <span className={`px-2 py-0.5 rounded-full border text-[10px] inline-flex items-center gap-1 ${verificationBadgeInfo(latestReport.verification_method).cls}`}>
                  <ShieldCheck size={11} /> {verificationBadgeInfo(latestReport.verification_method).label}
                </span>
              )}
              {latestReport?.has_derived_component && (
                <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-200 text-[10px]">Derived BS</span>
              )}
              {latestReport?.has_ytd_adjustment && (
                <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-cyan-200 text-[10px]">YTD-adjusted Qtr</span>
              )}
              {latestReport?.llm_assisted && (
                <span className="px-2 py-0.5 rounded-full bg-purple-500/15 border border-purple-500/30 text-purple-200 text-[10px]">LLM-assisted</span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <div className="text-right">
              <div className="text-[11px] text-slate-400">Price ({ratio?.latest_price_date || signal?.trade_date || '—'})</div>
              <div className="text-2xl font-mono font-bold text-white">Rs {fmtNum(curPrice)}</div>
            </div>
            <div className="text-right">
              <div className="text-[11px] text-slate-400">Composite Score</div>
              <div className="flex items-center justify-end gap-2">
                <span className="text-2xl font-mono font-bold text-white">{fmtNum(score?.composite, 1)}</span>
                <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${ratingBadgeClass(score?.rating)}`}>{score?.rating || 'Insufficient data'}</span>
              </div>
              {score?.base_composite != null && score.composite != null && Math.abs(score.composite - score.base_composite) >= 0.1 && (
                <div className="text-[10px] font-mono text-slate-400">Base: {fmtNum(score.base_composite, 1)} ({score.base_rating})</div>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-2 pt-2 border-t border-white/10">
          <button type="button" onClick={() => void handleAddWatchlist()} className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs font-semibold flex items-center gap-1.5">
            <Bookmark size={13} /> Watchlist
          </button>
          <Link to={`/compare?s=${encodeURIComponent([company.symbol, ...peerSymbols].join(','))}`} className="px-3 py-1.5 accent-soft-btn text-xs font-semibold flex items-center gap-1.5">
            <GitCompare size={13} /> Compare Peers
          </Link>
          {watchNotice && <span className="text-xs text-emerald-300 self-center">{watchNotice}</span>}
        </div>
      </section>

      <div className="flex flex-wrap gap-1.5">
        {([
          ['overview', 'Overview, Trade Setup & Playbooks'],
          ['radar', 'Technical & Trader Radar'],
          ['financials', 'Financial Statements'],
          ['ratios', 'Ratios, Qualitative & News'],
        ] as [DetailTab, string][]).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors ${tab === k ? 'bg-blue-500/25 border-sky-400/40 text-sky-200' : 'glass-sub text-slate-300 hover:bg-white/10'}`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div className="space-y-4">
          {/* Smart Money & Trade Execution Plan */}
          <section className="glass-card p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xs font-bold uppercase tracking-wider text-white">Smart Money &amp; Trade Execution Plan</h2>
                {score?.action_status && <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${actionBadgeClass(score.action_status)}`}>{score.action_status}</span>}
                {score?.market_stage && <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] text-slate-200">{score.market_stage}</span>}
                {score?.smart_money_signal && (
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${score.smart_money_signal === 'Accumulation' ? 'bg-emerald-500/20 text-emerald-300' : score.smart_money_signal === 'Distribution' ? 'bg-rose-500/20 text-rose-300' : 'bg-white/10 text-slate-300'}`}>
                    {score.smart_money_signal}
                  </span>
                )}
                {score && <DualConvictionBadges row={score as any} />}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {playbooks.length > 0 ? playbooks.map((pb) => (
                  <span key={pb} className="px-2 py-0.5 accent-chip text-[10px] font-semibold">{pb}</span>
                )) : <span className="text-[10px] text-slate-500">No playbook match</span>}
              </div>
            </div>
            {score?.action_reason && <div className="text-xs text-slate-300">{score.action_reason}</div>}
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono">
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Entry Zone</div><div className="font-bold text-white">{score?.entry_zone_low != null && score?.entry_zone_high != null ? `${score.entry_zone_low.toFixed(2)} – ${score.entry_zone_high.toFixed(2)}` : '—'}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Stop / Target</div><div className="font-bold"><span className="text-rose-400">{fmtNum(score?.stop_loss)}</span> / <span className="text-emerald-400">{fmtNum(score?.target_price)}</span></div></div>
              <div className="glass-sub p-2.5">
                <div className="text-[10px] text-slate-400">Net R:R</div>
                <div className="font-bold text-white">
                  {score?.net_rr_ratio != null && score.net_rr_ratio > 0 ? (
                    `${score.net_rr_ratio.toFixed(2)}x`
                  ) : (
                    <span
                      className="inline-flex px-1.5 py-0.5 rounded border text-[9px] font-sans font-normal tag-neutral whitespace-nowrap"
                      title={`Trade Net R:R unavailable: ${computeDetailNetRrBlockReason(score, curPrice)}`}
                    >
                      {computeDetailNetRrBlockReason(score, curPrice)}
                    </span>
                  )}
                </div>
              </div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Upside / Risk</div><div className="font-bold"><span className="text-emerald-400">{fmtSigned(score?.net_upside_pct, 1, '%')}</span> / <span className="text-rose-400">{fmtNum(score?.net_risk_pct, 1)}%</span></div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Fair Value / MoS</div><div className="font-bold text-white">Rs {fmtNum(score?.fair_value, 1)} <span className={(score?.mos_pct ?? 0) >= 10 ? 'text-emerald-400' : 'text-slate-300'}>({fmtSigned(score?.mos_pct, 1, '%')})</span></div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Base MoS / Macro</div><div className="font-bold text-slate-200">{fmtSigned(score?.base_mos_pct, 1, '%')} · {fmtSigned(score?.macro_impact_score, 1)}</div></div>
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 glass-card p-4 space-y-4">
              <h2 className="text-sm font-bold text-white">4-Pillar Score Breakdown</h2>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {['valuation', 'quality', 'growth', 'momentum'].map((pk) => {
                  const p = score?.pillars_json?.[pk];
                  return (
                    <div key={pk} className="glass-sub p-3 space-y-1">
                      <div className="text-[11px] uppercase text-slate-400 font-mono">{pk}</div>
                      <div className="text-xl font-mono font-bold text-white">{fmtNum(p?.score, 1)}</div>
                      <div className="h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                        <div className={`h-full ${(p?.score ?? 0) >= 65 ? 'bg-emerald-400' : (p?.score ?? 0) >= 45 ? 'bg-amber-400' : 'bg-rose-400'}`} style={{ width: `${Math.min(100, Math.max(0, p?.score ?? 0))}%` }} />
                      </div>
                      <div className="text-[10px] text-slate-400">Wt: {p?.effective_weight ?? 0}%</div>
                    </div>
                  );
                })}
              </div>
              {score?.rating_note && <div className="text-xs text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-xl p-3">{score.rating_note}</div>}
              {(score?.flags_json || []).length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {score!.flags_json.map((fl) => (
                    <span key={fl} className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-rose-200 text-[10px]">{fl}</span>
                  ))}
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="glass-sub p-3 space-y-1.5">
                  <div className="font-semibold text-emerald-700 dark:text-emerald-300">Positive Drivers ({mergedDrivers.positive.length})</div>
                  {mergedDrivers.positive.map((d, i) => (
                    <div key={`${d.label}-${i}`} className="text-[var(--text-primary)] leading-snug">
                      • <span className={d.synthesized ? 'text-emerald-700 dark:text-emerald-300 font-medium' : ''}>{d.label}</span>
                      {d.detail && <span className="text-emerald-700/90 dark:text-emerald-300/90">: {d.detail}</span>}
                    </div>
                  ))}
                  {mergedDrivers.positive.length === 0 && <div className="text-[var(--text-muted)]">None recorded</div>}
                </div>
                <div className="glass-sub p-3 space-y-1.5">
                  <div className="font-semibold text-rose-700 dark:text-rose-300">Risks / Negative Drivers ({mergedDrivers.negative.length})</div>
                  {mergedDrivers.negative.map((d, i) => (
                    <div key={`${d.label}-${i}`} className="text-[var(--text-primary)] leading-snug">
                      • <span className={d.synthesized ? 'text-rose-700 dark:text-rose-300 font-medium' : ''}>{d.label}</span>
                      {d.detail && <span className="text-rose-700/90 dark:text-rose-300/90">: {d.detail}</span>}
                    </div>
                  ))}
                  {mergedDrivers.negative.length === 0 && <div className="text-[var(--text-muted)]">None recorded</div>}
                </div>
              </div>
            </div>

            <div className="glass-card p-4 space-y-2 text-xs font-mono">
              <h2 className="text-sm font-sans font-bold text-white">Safety &amp; Macro Context</h2>
              <div className="flex justify-between"><span className="text-slate-400">Safety Tier</span><span className={`px-2 py-0.5 rounded border text-[10px] font-sans ${safetyBadgeClass(score?.safety_tier)}`}>{score?.safety_tier || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Confidence</span><span>{score?.confidence || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Data Source</span><span>{score?.data_source || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Report Period</span><span>{score?.report_period_used || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Market Cap</span><span>{fmtCompactLkr(ratio?.market_cap ?? company.market_cap)}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Macro Stance</span><span>{score?.macro_stance || '—'}</span></div>
              {score?.base_composite != null && score?.composite != null && (
                <div className="flex justify-between">
                  <span className="text-slate-400">Base → Final</span>
                  <span>
                    {fmtNum(score.base_composite, 1)} → {fmtNum(score.composite, 1)}
                    {score.macro_adjustment_pts != null ? ` (${fmtSigned(score.macro_adjustment_pts, 1)} pts)` : ` (${fmtSigned(score.macro_impact_score, 1)})`}
                  </span>
                </div>
              )}
              {score?.base_rating && score?.rating && score.base_rating !== score.rating && (
                <div className="flex justify-between"><span className="text-slate-400">Rating Shift</span><span className="text-amber-300">{score.base_rating} → {score.rating}</span></div>
              )}
              {(score?.macro_price_bear != null || score?.macro_price_base != null || score?.macro_price_bull != null) && (
                <div className="pt-2 border-t border-white/10 space-y-1">
                  <div className="flex items-center justify-between text-[10px] font-sans">
                    <span className="uppercase tracking-wider text-slate-400 font-semibold">Macro Price Band (1Y)</span>
                    <span className="text-slate-500">≠ Intrinsic FV</span>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-rose-400">Bear {fmtNum(score.macro_price_bear, 2)}</span>
                    <span className="text-white font-bold">Base {fmtNum(score.macro_price_base, 2)}</span>
                    <span className="text-emerald-400">Bull {fmtNum(score.macro_price_bull, 2)}</span>
                  </div>
                  <div className="flex justify-between text-[10px] text-slate-400">
                    <span>95% Risk: {score.macro_downside_risk_pct != null ? `-${score.macro_downside_risk_pct.toFixed(1)}%` : '—'}</span>
                    <span>R:R: {score.macro_risk_reward_ratio != null ? `${score.macro_risk_reward_ratio.toFixed(2)}x` : '—'}</span>
                    <span>{score.macro_risk_level || '—'}</span>
                  </div>
                </div>
              )}
              {quant.tbillRfUsed !== null && (
                <div className="flex justify-between"><span className="text-slate-400">CBSL Rf</span><span>{fmtDecPct(quant.tbillRfUsed, 2)}</span></div>
              )}
              {quant.costOfEquity !== null && (
                <div className="flex justify-between"><span className="text-slate-400">Cost of Equity (Ke)</span><span>{fmtDecPct(quant.costOfEquity, 1)}</span></div>
              )}
              {quant.bankJustifiedPb !== null && (
                <div className="flex justify-between"><span className="text-slate-400">Bank Just. P/B</span><span>{fmtMult(quant.bankJustifiedPb, 2)}</span></div>
              )}
              {quant.eySpreadVsTbill !== null && (
                <div className="flex justify-between"><span className="text-slate-400">EY Spread vs T-Bill</span><span className={quant.eySpreadVsTbill >= 0 ? 'text-emerald-400' : 'text-rose-400'}>{fmtDecPct(quant.eySpreadVsTbill, 1, true)}</span></div>
              )}
              {score?.macro_drivers && <div className="text-[11px] font-sans text-slate-300 pt-2 border-t border-white/10">{score.macro_drivers}</div>}
              {latestScan && (
                <div className="pt-2 border-t border-white/10 space-y-1 font-sans">
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="uppercase tracking-wider text-slate-400 font-semibold">Qualitative Scan</span>
                    <span className={`px-1.5 py-0.5 rounded border uppercase font-semibold ${qualRiskBadgeClass(latestScan.overall_risk_level)}`}>{latestScan.overall_risk_level}</span>
                  </div>
                  {latestScan.summary_short && <div className="text-[11px] text-[var(--text-secondary)] leading-snug">{latestScan.summary_short}</div>}
                </div>
              )}
            </div>
          </div>

          {score && <QuantLongitudinalCard row={score as any} cardClass="glass-card" />}
        </div>
      )}

      {tab === 'radar' && (
        <div className="space-y-4">
          <div className="glass-card p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-white">Trader Radar &amp; Signal Snapshot</h2>
                {score?.market_stage && <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] font-semibold text-slate-200">{score.market_stage}</span>}
                {score?.tech_signal && <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${techBadgeClass(score.tech_signal)}`}>{score.tech_signal}</span>}
                {score?.smart_money_signal && (
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${score.smart_money_signal === 'Accumulation' ? 'bg-emerald-500/20 text-emerald-300' : score.smart_money_signal === 'Distribution' ? 'bg-rose-500/20 text-rose-300' : 'bg-white/10 text-slate-300'}`}>
                    {score.smart_money_signal}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5 text-[10px] font-bold">
                {signal?.signal_golden_cross && <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300">Golden Cross</span>}
                {signal?.signal_golden_cross_entry && <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300">GC Entry</span>}
                {signal?.signal_rsi_oversold && <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300">RSI Oversold</span>}
                {signal?.signal_rsi_overbought && <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-300">RSI Overbought</span>}
                {signal?.signal_volume_spike && <span className="px-2 py-0.5 accent-chip">Volume Spike</span>}
                {quant.zeroVolRatio60d !== null && quant.zeroVolRatio60d > 0.35 && (
                  <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-300">Thin Trading</span>
                )}
                {stopClamped && (
                  <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300">Stop Clamped at -15%</span>
                )}
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2.5 text-xs font-mono">
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">RS Rating</div><div className="text-lg font-bold text-white">{score?.rs_rating ?? '—'} / 99</div><div className="text-[10px] text-slate-400">63D: {fmtSigned(score?.rs_vs_aspi_63d_pct, 1, '%')}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">RVOL / Accum</div><div className="font-bold text-white">{score?.rvol_20d != null ? `${score.rvol_20d.toFixed(2)}x` : '—'}</div><div className="text-[10px] text-slate-400">10D: {score?.accum_ratio_10d != null ? `${score.accum_ratio_10d.toFixed(2)}x` : '—'}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">52W Dist / VCP</div><div className="font-bold text-white">{fmtNum(score?.pct_from_52w_high, 1)}%</div><div className="text-[10px] text-slate-400">VCP: {fmtNum(score?.vcp_tightness, 2)}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">RSI (14)</div><div className="text-lg font-bold text-white">{fmtNum(signal?.rsi_14, 1)}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">MACD / Sig / Hist</div><div className="font-bold text-white">{fmtNum(signal?.macd, 2)} / {fmtNum(signal?.macd_signal, 2)}</div><div className="text-[10px] text-slate-400">Hist: {fmtSigned(signal?.macd_hist, 2)}</div></div>
              <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">ATR / OBV</div><div className="font-bold text-white">{fmtNum(signal?.atr_14, 2)}</div><div className="text-[10px] text-slate-400 truncate">OBV: {signal?.obv != null ? Math.round(signal.obv).toLocaleString() : '—'}</div></div>
              {(quant.riskAdjustedRs !== null || quant.cmf10d !== null || quant.maxDrawdown252d !== null || quant.ivolAnnualized !== null || quant.zeroVolRatio60d !== null || avgTurnover60d !== null || quant.amihudIlliq60d !== null) && (
                <>
                  {quant.riskAdjustedRs !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Risk-Adj RS</div><div className="font-bold text-white">{fmtNum(quant.riskAdjustedRs, 2)}</div></div>
                  )}
                  {quant.cmf10d !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">CMF-10D</div><div className={`font-bold ${quant.cmf10d >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{fmtSigned(quant.cmf10d, 2)}</div></div>
                  )}
                  {quant.maxDrawdown252d !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">252D Max DD</div><div className={`font-bold ${quant.maxDrawdown252d >= 50 ? 'text-rose-400' : 'text-white'}`}>{fmtPct(quant.maxDrawdown252d, 1)}</div></div>
                  )}
                  {quant.ivolAnnualized !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Ann. IVOL</div><div className="font-bold text-white">{fmtDecPct(quant.ivolAnnualized, 1)}</div></div>
                  )}
                  {quant.zeroVolRatio60d !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">60D Zero-Vol</div><div className={`font-bold ${quant.zeroVolRatio60d > 0.35 ? 'text-rose-400' : 'text-white'}`}>{fmtDecPct(quant.zeroVolRatio60d, 1)}</div></div>
                  )}
                  {avgTurnover60d !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">60D Med TOV</div><div className="font-bold text-white">{fmtCompactLkr(avgTurnover60d)}</div></div>
                  )}
                  {quant.amihudIlliq60d !== null && (
                    <div className="glass-sub p-2.5"><div className="text-[10px] text-slate-400">Amihud (60D)</div><div className="font-bold text-white">{quant.amihudIlliq60d.toFixed(4)}</div></div>
                  )}
                </>
              )}
            </div>

            {signal && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
                <div className="glass-sub p-3 space-y-1.5">
                  <div className="text-[10px] font-sans uppercase font-bold text-slate-400">Price vs EMAs</div>
                  <div className="grid grid-cols-4 gap-2">
                    {[['EMA 9', signal.ema_9], ['EMA 21', signal.ema_21], ['EMA 50', signal.ema_50], ['EMA 200', signal.ema_200]].map(([lbl, v]) => {
                      const val = v as number | null;
                      const diff = val && signal.close ? ((signal.close / val) - 1) * 100 : null;
                      return (
                        <div key={lbl as string}>
                          <div className="text-[10px] text-slate-400">{lbl as string}</div>
                          <div className="font-bold text-white">{fmtNum(val, 1)}</div>
                          <div className={`text-[10px] ${(diff ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{fmtSigned(diff, 1, '%')}</div>
                        </div>
                      );
                    })}
                  </div>
                </div>
                <div className="glass-sub p-3 space-y-2">
                  <div className="text-[10px] font-sans uppercase font-bold text-slate-400">Bollinger Band Position</div>
                  <div className="relative h-2.5 rounded-full bg-slate-200 dark:bg-slate-800">
                    <div className="absolute top-1/2 -translate-y-1/2 w-3 h-3 rounded-full bg-sky-400 border border-white" style={{ left: `calc(${bbMarkerPct}% - 6px)` }} />
                  </div>
                  <div className="flex justify-between text-[10px] text-slate-300">
                    <span>Low: {fmtNum(signal.bb_lower, 1)}</span>
                    <span>Mid: {fmtNum(signal.bb_mid, 1)}</span>
                    <span>Up: {fmtNum(signal.bb_upper, 1)}</span>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="glass-card p-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] font-mono">
            <span className="text-slate-400">Entry: <strong className="text-sky-300">{score?.entry_zone_low != null && score?.entry_zone_high != null ? `${score.entry_zone_low.toFixed(2)}–${score.entry_zone_high.toFixed(2)}` : '—'}</strong></span>
            <span className="text-slate-400">Stop: <strong className="text-rose-400">{fmtNum(score?.stop_loss)}</strong></span>
            <span className="text-slate-400">Target: <strong className="text-emerald-400">{fmtNum(score?.target_price)}</strong></span>
            <span className="text-slate-400">Fair Value: <strong className="text-purple-300">{fmtNum(score?.fair_value)}</strong></span>
            <span className="text-slate-400">52W H/L: <strong className="text-white">{fmtNum(ratio?.week_52_high ?? merged?.week_52_high, 1)} / {fmtNum(ratio?.week_52_low ?? merged?.week_52_low, 1)}</strong></span>
          </div>

          <TradingViewChart
            symbol={company.symbol}
            tvTicker={merged?.tv_ticker}
            prices={prices}
            entryLow={score?.entry_zone_low}
            entryHigh={score?.entry_zone_high}
            stopLoss={score?.stop_loss}
            targetPrice={score?.target_price}
            fairValue={score?.fair_value}
          />
        </div>
      )}

      {tab === 'financials' && (
        <div className="glass-card p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {(['Annual', 'Quarterly'] as const).map((pf) => (
                <button key={pf} type="button" onClick={() => setPeriodFilter(pf)} className={`px-3 py-1 text-xs font-semibold ${periodFilter === pf ? 'accent-chip' : 'rounded-[var(--radius-chip)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'}`}>{pf}</button>
              ))}
              {(['Group', 'Company'] as const).map((b) => (
                <button key={b} type="button" onClick={() => setBasis(b)} className={`px-3 py-1 rounded-lg text-xs font-semibold ${basis === b ? 'bg-indigo-500/25 text-indigo-200 border border-indigo-400/30' : 'bg-white/5 text-slate-300'}`}>{b}</button>
              ))}
            </div>
            <div className="flex gap-1 text-xs">
              <button type="button" onClick={() => setUnit('Mn')} className={`px-2.5 py-1 rounded-lg ${unit === 'Mn' ? 'bg-white/20 text-white' : 'bg-white/5 text-slate-400'}`}>Rs Mn</button>
              <button type="button" onClick={() => setUnit('K')} className={`px-2.5 py-1 rounded-lg ${unit === 'K' ? 'bg-white/20 text-white' : 'bg-white/5 text-slate-400'}`}>Rs &apos;000</button>
            </div>
          </div>

          {(quant.timelineTier || verifiedReportsCount > 0 || quant.profitableYearsRatio !== null || quant.ccr5yCum !== null) && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs font-mono">
              {quant.timelineTier && (
                <div className="glass-sub p-2.5">
                  <div className="text-[10px] text-slate-400">Timeline Tier</div>
                  <div className="font-bold text-white">{quant.timelineTier}</div>
                </div>
              )}
              <div className="glass-sub p-2.5">
                <div className="text-[10px] text-slate-400">Verified Reports</div>
                <div className="font-bold text-white">{verifiedReportsCount}</div>
              </div>
              {quant.profitableYearsRatio !== null && (
                <div className="glass-sub p-2.5">
                  <div className="text-[10px] text-slate-400">Profitable Years</div>
                  <div className="font-bold text-emerald-400">{fmtDecPct(quant.profitableYearsRatio, 0)}</div>
                </div>
              )}
              {quant.ccr5yCum !== null && (
                <div className="glass-sub p-2.5">
                  <div className="text-[10px] text-slate-400">5Y Cash Conv (CCR)</div>
                  <div className={`font-bold ${quant.ccr5yCum < 0.6 ? 'text-rose-400' : 'text-emerald-400'}`}>{fmtMult(quant.ccr5yCum, 2)}</div>
                </div>
              )}
            </div>
          )}

          {filteredReports.length === 0 ? (
            <div className="text-sm text-slate-400 py-8 text-center">No {basis} {periodFilter.toLowerCase()} reports available for {company.symbol}.</div>
          ) : (
            <>
              <div className="h-52 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...filteredReports].reverse().slice(-8).map((r) => ({
                    lbl: r.period === 'Annual' ? `FY${r.fiscal_year}` : `${r.fiscal_year} ${r.period}`,
                    top: (finSector ? r.net_interest_income ?? r.revenue : r.revenue) ? Number(((finSector ? r.net_interest_income ?? r.revenue : r.revenue)! / 1e6).toFixed(1)) : 0,
                    np: r.net_profit ? Number((r.net_profit / 1e6).toFixed(1)) : 0,
                  }))}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="lbl" stroke="#94a3b8" fontSize={10} />
                    <YAxis stroke="#94a3b8" fontSize={10} />
                    <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} />
                    <Bar dataKey="top" name={finSector ? 'NII / Rev (Mn)' : 'Revenue (Mn)'} fill="#38bdf8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="np" name="Net Profit (Mn)" fill="#10b981" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-[11px] font-mono">
                  <thead>
                    <tr className="text-slate-400 border-b border-white/10 text-right">
                      <th className="py-2 pr-3 text-left">Period ({basis})</th>
                      <th className="py-2 pr-3">{finSector ? 'NII / Rev' : 'Revenue'}</th>
                      {!finSector && <><th className="py-2 pr-3">Gross Profit</th><th className="py-2 pr-3">EBIT</th></>}
                      {finSector && <><th className="py-2 pr-3">NPL%</th><th className="py-2 pr-3">CAR%</th></>}
                      <th className="py-2 pr-3">Net Profit</th>
                      <th className="py-2 pr-3">EPS</th>
                      <th className="py-2 pr-3">Assets</th>
                      <th className="py-2 pr-3">Equity</th>
                      <th className="py-2 pr-3">Total Debt</th>
                      <th className="py-2 pr-3">Cash</th>
                      <th className="py-2 pr-3">OCF</th>
                      <th className="py-2 pr-3">FCF</th>
                      <th className="py-2 pr-3">CapEx</th>
                      <th className="py-2 pr-3">Div Paid</th>
                      <th className="py-2 pr-3">DPS</th>
                      <th className="py-2 pr-3">Shares (Mn)</th>
                      <th className="py-2 text-left">Trust</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredReports.map((r) => (
                      <tr key={r.id} className="border-b border-white/5 hover:bg-white/5 text-right">
                        <td className="py-2 pr-3 text-left text-white whitespace-nowrap">
                          <div>{r.fiscal_year} {r.period}</div>
                          {r.period_end_date && <div className="text-[9px] text-slate-400">{r.period_end_date}</div>}
                        </td>
                        <td className="py-2 pr-3">{fmtUnitValue(finSector ? r.net_interest_income ?? r.revenue : r.revenue, unit)}</td>
                        {!finSector && <><td className="py-2 pr-3">{fmtUnitValue(r.gross_profit, unit)}</td><td className="py-2 pr-3">{fmtUnitValue(r.ebit, unit)}</td></>}
                        {finSector && <><td className="py-2 pr-3">{fmtNum(r.npl_ratio, 1)}</td><td className="py-2 pr-3">{fmtNum(r.capital_adequacy_ratio, 1)}</td></>}
                        <td className="py-2 pr-3">{fmtUnitValue(r.net_profit, unit)}</td>
                        <td className="py-2 pr-3">{fmtNum(r.eps)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.total_assets, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.total_equity, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.total_debt, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.cash_at_end, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.operating_cash_flow, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.free_cash_flow, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.capex, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.dividends_paid, unit)}</td>
                        <td className="py-2 pr-3">{fmtNum(r.dividends_per_share, 2)}</td>
                        <td className="py-2 pr-3">{r.shares_outstanding != null ? fmtNum(r.shares_outstanding / 1e6, 1) : '—'}</td>
                        <td className="py-2 text-left whitespace-nowrap">
                          <span title={`units_source=${r.units_source} | profile=${r.profile_used || '—'}`} className={`px-1.5 py-0.5 rounded border text-[9px] ${verificationBadgeInfo(r.verification_method).cls}`}>
                            {r.verification_method}
                          </span>
                          {r.has_derived_component && <span className="ml-1 text-[9px] text-amber-300" title="Derived BS component">*</span>}
                          {r.has_ytd_adjustment && <span className="ml-1 text-[9px] text-cyan-300" title="YTD-adjusted quarter">†</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {tab === 'ratios' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="glass-card p-4 space-y-4 text-xs font-mono">
            <h2 className="text-sm font-sans font-bold text-white">Key Ratios &amp; Institutional Metrics</h2>
            {([
              [
                'Valuation',
                [
                  ['P/E (TTM)', fmtNum(ratio?.pe_ttm, 1), ratio?.pe_reason],
                  ['P/B', fmtNum(ratio?.pb, 2), ratio?.pb_reason],
                  ...(numMetric('parent_pb') !== null ? [['Parent P/B', fmtMult(numMetric('parent_pb'), 2), null]] : []),
                  ...(quant.bankJustifiedPb !== null ? [['Bank Justified P/B', fmtMult(quant.bankJustifiedPb, 2), null]] : []),
                  ...(quant.eySpreadVsTbill !== null ? [['EY Spread vs T-Bill', fmtDecPct(quant.eySpreadVsTbill, 1, true), null]] : []),
                  ...(numMetric('ev_ebit') !== null ? [['EV / EBIT', fmtMult(numMetric('ev_ebit'), 1), null]] : []),
                  ...(numMetric('fcf_yield') !== null ? [['FCF Yield %', fmtPct(numMetric('fcf_yield'), 1), null]] : []),
                  ['Beta', fmtNum(ratio?.beta ?? merged?.beta, 2), null],
                  ['52W High / Low', `${fmtNum(ratio?.week_52_high ?? merged?.week_52_high)} / ${fmtNum(ratio?.week_52_low ?? merged?.week_52_low)}`, null],
                ],
              ],
              [
                'Profitability & Capital Efficiency',
                [
                  ['ROE %', fmtNum(ratio?.roe, 1), ratio?.roe_reason],
                  ...(quant.roe5yMedian !== null ? [['5Y Median ROE', fmtPct(quant.roe5yMedian, 1), null]] : []),
                  ['ROA % (TV)', fmtNum(merged?.return_on_assets, 1), null],
                  ...(numMetric('roic') !== null ? [['ROIC %', fmtPct(numMetric('roic'), 1), null]] : []),
                  ...(quant.roic5yMedian !== null ? [['5Y Median ROIC', fmtPct(quant.roic5yMedian, 1), null]] : []),
                  ...(numMetric('roce') !== null ? [['ROCE %', fmtPct(numMetric('roce'), 1), null]] : []),
                  ...(quant.gpToAssets !== null ? [['GP / Assets (Novy-Marx)', quant.gpToAssets.toFixed(2), null]] : []),
                  ...(quant.roiic5y !== null ? [['5Y ROIIC', fmtDecPct(quant.roiic5y, 1, true), null]] : []),
                  ['Net Margin %', finSector ? 'N/A — Financial' : fmtNum(ratio?.net_margin, 1), ratio?.net_margin_reason],
                  ['EPS TTM (TV)', fmtNum(merged?.earnings_per_share_basic_ttm, 2), null],
                ],
              ],
              [
                'Multi-Year Growth & Stability',
                [
                  ...(quant.revCagr5y !== null ? [['5Y Rev CAGR', fmtDecPct(quant.revCagr5y, 1, true), null]] : []),
                  ...(quant.realRevCagr5y !== null ? [['Real 5Y Rev CAGR', fmtDecPct(quant.realRevCagr5y, 1, true), null]] : []),
                  ...(quant.epsCagr5y !== null ? [['5Y EPS CAGR', fmtDecPct(quant.epsCagr5y, 1, true), null]] : []),
                  ...(quant.bvpsCagr5y !== null ? [['5Y BVPS CAGR', fmtDecPct(quant.bvpsCagr5y, 1, true), null]] : []),
                  ...(quant.qRevYoyPct !== null ? [['Q-YoY Rev %', fmtPct(quant.qRevYoyPct, 1, true), null]] : []),
                  ...(quant.qNpYoyPct !== null ? [['Q-YoY NP %', fmtPct(quant.qNpYoyPct, 1, true), null]] : []),
                  ...(quant.earningsStability !== null ? [['Earnings Stability', `${fmtScore(quant.earningsStability, 0)}/100`, null]] : []),
                  ...(quant.crisisSurvival !== null ? [['Crisis Survival (2020–23)', `${fmtScore(quant.crisisSurvival, 0)}/100`, null]] : []),
                ],
              ],
              [
                'Solvency & Forensic Quality',
                [
                  ['Debt / Equity', finSector ? 'N/A — Financial' : fmtNum(ratio?.debt_to_equity, 2), ratio?.de_reason],
                  ...(numMetric('interest_coverage') !== null ? [['Interest Coverage', fmtMult(numMetric('interest_coverage'), 1), null]] : []),
                  ...(numMetric('altman_z2') !== null ? [["Altman Z''", fmtNum(numMetric('altman_z2'), 2), null]] : []),
                  ...(numMetric('piotroski_f') !== null ? [['Piotroski F-Score', `${fmtScore(numMetric('piotroski_f'), 0)}/9`, null]] : []),
                  ...(quant.beneishM5 !== null ? [['Beneish M5', quant.beneishM5.toFixed(2), quant.beneishFlag ? 'flagged' : null]] : []),
                  ...(quant.ccr5yCum !== null ? [['5Y Cash Conv (CCR)', fmtMult(quant.ccr5yCum, 2), null]] : []),
                ],
              ],
              [
                'Dividends',
                [
                  ['Dividend Yield %', fmtNum(ratio?.div_yield, 1), ratio?.div_yield_reason],
                  ...(quant.dividendYearsPaid5y ? [['Div Streak (5Y)', quant.dividendYearsPaid5y, null]] : []),
                  ...(quant.dividendAristocrat ? [['Dividend Aristocrat', 'YES', null]] : []),
                ],
              ],
            ] as Array<[string, Array<[string, string | null | undefined, string | null | undefined]>]>).map(([section, rows]) => (
              <div key={section} className="space-y-1">
                <div className="text-[10px] font-sans font-bold uppercase tracking-wider text-slate-400 pt-1">{section}</div>
                {rows.map(([k, v, reason]) => {
                  const displayVal = v === null || v === undefined || String(v).trim() === '' ? '—' : String(v);
                  const isMuted = displayVal === '—';
                  return (
                    <div key={k} className="flex justify-between items-start py-1.5 border-b border-[var(--border-subtle)] last:border-b-0 gap-3">
                      <span className="text-[var(--text-secondary)]">{k}</span>
                      <div className="text-right">
                        <div className={isMuted ? 'text-[var(--text-muted)]' : 'text-[var(--text-primary)] font-mono-num'}>{displayVal}</div>
                        {reason && (
                          <div className="text-[10px] font-sans text-amber-700 dark:text-amber-300/90">
                            {humanizeSnakeCase(reason)}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>

          <div className="glass-card p-4 space-y-3">
            <h2 className="text-sm font-bold text-[var(--text-primary)]">Qualitative Scans &amp; Announcements</h2>
            {scans.map((sc) => {
              const redFlags = parseQualitativeItems(sc.red_flags_json);
              const catalysts = parseQualitativeItems(sc.catalysts_json);
              return (
                <div key={sc.id} className="glass-sub p-3 text-xs space-y-2">
                  <div className="flex justify-between items-center text-[10px] font-mono-num">
                    <span className={`px-2 py-0.5 rounded-[var(--radius-chip)] border uppercase font-semibold ${qualRiskBadgeClass(sc.overall_risk_level)}`}>{sc.overall_risk_level}</span>
                    <span className="text-[var(--text-muted)]">{sc.scanned_at.slice(0, 10)}</span>
                  </div>
                  <p className="text-[var(--text-primary)] leading-relaxed">{sc.summary_short || 'Scan completed.'}</p>
                  {sc.total_one_off_net_lkr != null && (
                    <div className="text-[10px] font-mono-num text-amber-700 dark:text-amber-200">Net one-off items: {fmtCompactLkr(sc.total_one_off_net_lkr)}</div>
                  )}
                  {redFlags.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-700 dark:text-rose-400">Red Flags</div>
                      <ul className="space-y-1 pl-3 list-disc marker:text-rose-500/70">
                        {redFlags.map((item, idx) => (
                          <li key={idx} className="text-[11px] text-[var(--text-secondary)] leading-snug" title={item.quote}>
                            <span className="text-[var(--text-primary)]">{item.summary}</span>
                            {item.page != null && (
                              <span className="ml-1.5 px-1 py-0.2 rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[9px] font-mono-num text-[var(--text-muted)]">
                                p. {item.page}
                              </span>
                            )}
                            {item.quote && (
                              <div className="text-[10px] text-[var(--text-muted)] italic line-clamp-2 mt-0.5">&ldquo;{item.quote}&rdquo;</div>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {catalysts.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">Catalysts</div>
                      <ul className="space-y-1 pl-3 list-disc marker:text-emerald-500/70">
                        {catalysts.map((item, idx) => (
                          <li key={idx} className="text-[11px] text-[var(--text-secondary)] leading-snug" title={item.quote}>
                            <span className="text-[var(--text-primary)]">{item.summary}</span>
                            {item.page != null && (
                              <span className="ml-1.5 px-1 py-0.2 rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[9px] font-mono-num text-[var(--text-muted)]">
                                p. {item.page}
                              </span>
                            )}
                            {item.quote && (
                              <div className="text-[10px] text-[var(--text-muted)] italic line-clamp-2 mt-0.5">&ldquo;{item.quote}&rdquo;</div>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              );
            })}
            {announcements.slice(0, 6).map((a) => (
              <div key={a.id} className="glass-sub p-2.5 text-xs">
                <div className="text-[10px] font-mono text-slate-400">{a.published_at?.slice(0, 10)} · {a.category}</div>
                <div className="text-slate-200">{a.title}</div>
              </div>
            ))}
            {scans.length === 0 && announcements.length === 0 && (
              <div className="text-xs text-slate-400">No qualitative scans or announcements synced yet.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
