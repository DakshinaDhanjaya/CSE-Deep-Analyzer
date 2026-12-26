import { QuantLongitudinalCard } from './QuantInsights.js';
import { ExplorerMacroCard } from './explorer/ExplorerOverviewSections.js';
import { useEffect, useState } from 'react';
import { formatColomboDateTime } from '../lib/utils';
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import type {
  AnnouncementItem,
  CalibrationRecord,
  FairValueSummary,
  MacroImpactSummary,
  PillarScore,
  ScoreExplanation,
  ScoreRecord,
  TraderRadarSummary,
  TvSignalReference,
} from '../types.js';
import DisclaimerBanner from './DisclaimerBanner.js';
import TraderRadarCard from './ui/TraderRadarCard.js';
import { extractQuantInsights, fmtMult } from '../lib/quantInsights.js';
import { getChartTheme } from '../lib/theme.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { AuditDrawer, MetricLabel } from './ui/MetricHelp.js';
import {
  StatusBadge,
  getMacroBadgeVariant,
  getRatingBadgeVariant,
  getSafetyBadgeVariant,
} from './ui/PagePrimitives.js';

interface SignalViewProps {
  symbol: string;
  onOpenMethodology: () => void;
}

export default function SignalView({ symbol, onOpenMethodology }: SignalViewProps) {
  const t = useThemeTokens();
  const chart = getChartTheme(t.isDark ? 'dark' : 'light');
  const [score, setScore] = useState<ScoreRecord | null>(null);
  const [calibration, setCalibration] = useState<CalibrationRecord | null>(null);
  const [announcements, setAnnouncements] = useState<AnnouncementItem[]>([]);
  const [explanation, setExplanation] = useState<ScoreExplanation | null>(null);
  const [tvReference, setTvReference] = useState<TvSignalReference | null>(null);
  const [fairValueSummary, setFairValueSummary] = useState<FairValueSummary | null>(null);
  const [traderRadar, setTraderRadar] = useState<TraderRadarSummary | null>(null);
  const [macroImpact, setMacroImpact] = useState<MacroImpactSummary | null>(null);
  const [optimizerEligible, setOptimizerEligible] = useState<boolean | null>(null);
  const [optimizerExclusionReason, setOptimizerExclusionReason] = useState<string | null>(null);
  const [metricFilter, setMetricFilter] = useState<string>('');
  const [activePillarTab, setActivePillarTab] = useState<string>('ALL');
  const [reportsCount, setReportsCount] = useState<number>(0);
  const [hasNeedsReviewReports, setHasNeedsReviewReports] = useState<boolean>(false);
  const [stale, setStale] = useState(false);
  const [loading, setLoading] = useState(true);
  const [explaining, setExplaining] = useState(false);
  const [recomputing, setRecomputing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSignal = async () => {
    setLoading(true);
    setError(null);
    setExplanation(null);
    try {
      const res = await fetch(`/api/signals/${encodeURIComponent(symbol)}`);
      const data = await res.json();
      if (!res.ok || data.error) {
        throw new Error(data.error || `Failed to load signal (${res.status})`);
      }
      setScore(data.score ?? null);
      setCalibration(data.calibration ?? null);
      setAnnouncements(Array.isArray(data.announcements) ? data.announcements : []);
      setTvReference(data.tv_reference ?? null);
      setFairValueSummary(data.fair_value_summary ?? null);
      setTraderRadar(data.trader_radar ?? null);
      setMacroImpact(data.macro_impact ? { ...data.macro_impact, sector: data?.company?.sector } : null);
      setOptimizerEligible(typeof data.optimizer_eligible === 'boolean' ? data.optimizer_eligible : null);
      setOptimizerExclusionReason(data.optimizer_exclusion_reason ?? null);
      setReportsCount(Number(data.reports_count ?? 0));
      setHasNeedsReviewReports(Boolean(data.has_needs_review_reports));
      setStale(Boolean(data.stale));
    } catch (err: any) {
      setError(err.message || 'Failed to load signal');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSignal();
  }, [symbol]);

  const handleRecompute = async () => {
    setRecomputing(true);
    setError(null);
    try {
      const res = await fetch(`/api/signals/${encodeURIComponent(symbol)}/recompute`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        throw new Error(data.error || 'Failed to recompute signal');
      }
      setScore(data.score);
      setExplanation(null);
    } catch (err: any) {
      setError(err.message || 'Failed to recompute');
    } finally {
      setRecomputing(false);
    }
  };

  const handleExplain = async () => {
    setExplaining(true);
    setError(null);
    try {
      const res = await fetch(`/api/signals/${encodeURIComponent(symbol)}/explain`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        throw new Error(data.error || 'Failed to generate explanation');
      }
      setExplanation(data.explanation);
    } catch (err: any) {
      setError(err.message || 'Failed to explain signal');
    } finally {
      setExplaining(false);
    }
  };

  if (loading) {
    return (
      <div className={`${t.card} p-12 text-center font-mono text-xs ${t.textMuted}`}>
        <Loader2 className="animate-spin mx-auto mb-2 text-blue-500" size={24} />
        COMPUTING QUANTITATIVE SIGNAL...
      </div>
    );
  }

  if (error) {
    return (
      <div className={`${getBadgeClass('red', t.isDark)} rounded-xl p-4 font-mono text-xs flex items-center gap-3`}>
        <AlertCircle size={16} className="shrink-0" />
        <span>{error}</span>
      </div>
    );
  }

  if (!score) {
    return (
      <div className={`${t.card} p-8 text-center font-mono text-xs ${t.textMuted}`}>
        No quantitative score available yet.
      </div>
    );
  }

  const pillarList = Object.values(score.pillars) as PillarScore[];
  const radarData = pillarList.map((p) => {
    const tvPillar =
      p.key === 'valuation'
        ? tvReference?.tv_val
        : p.key === 'quality'
          ? tvReference?.tv_qual
          : p.key === 'growth'
            ? tvReference?.tv_grw
            : p.score;
    return {
      pillar: p.label,
      score: p.score ?? 0,
      tv_score: tvPillar ?? p.score ?? 0,
      fullMark: 100,
    };
  });

  const compositePct = score.composite ?? 0;
  const completeness = score.drivers.completeness;
  const basisLabel = score.drivers.calibration_basis ?? calibration?.active_basis ?? 'fixed';
  const benchmarkBasis = score.drivers.benchmark_basis ?? 'absolute';
  const cutoffs = calibration?.cutoffs ?? { strong_buy: 75, buy: 60, hold: 40, sell: 25 };

  return (
    <div className="space-y-4">
      <DisclaimerBanner />

      {stale && (
        <div className={`${getBadgeClass('amber', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
          <AlertCircle size={14} />
          <span>Data may be stale — showing last stored SQLite price and filing records.</span>
        </div>
      )}

      <ExplorerMacroCard macroImpact={macroImpact} score={score} compact />

      {(() => {
        const q = extractQuantInsights(score as any);
        const drvM = (score.drivers?.metrics || {}) as Record<string, any>;
        const altmanZ = drvM.altman_z_prime ?? drvM.altman_z ?? score.pillars?.quality?.metrics?.altman_z ?? null;
        const piotroskiF = drvM.piotroski_f ?? score.pillars?.quality?.metrics?.piotroski_f ?? null;
        const isIlliquid = (score.flags || []).includes('Illiquid') || (score.drivers?.liquidity_penalty ?? 0) >= 12;
        const shields: Array<{
          label: string;
          term: string;
          val: string;
          status: 'PASS' | 'WARN' | 'FAIL' | 'N/A';
        }> = [
          {
            label: 'Beneish M-Score',
            term: 'beneish m-score',
            val: q.beneishM5 != null ? q.beneishM5.toFixed(2) : q.beneishFlag ? 'Flagged' : 'Clear',
            status: q.beneishFlag ? 'FAIL' : q.beneishM5 != null ? 'PASS' : 'N/A',
          },
          {
            label: "Altman Z''",
            term: "altman z''",
            val: altmanZ != null && Number.isFinite(Number(altmanZ)) ? Number(altmanZ).toFixed(2) : 'Bank / N/A',
            status:
              altmanZ == null || !Number.isFinite(Number(altmanZ))
                ? 'N/A'
                : Number(altmanZ) < 1.1
                  ? 'FAIL'
                  : Number(altmanZ) < 2.6
                    ? 'WARN'
                    : 'PASS',
          },
          {
            label: 'Piotroski F',
            term: 'piotroski f-score',
            val: piotroskiF != null && Number.isFinite(Number(piotroskiF)) ? `${Number(piotroskiF).toFixed(0)} / 9` : 'N/A',
            status:
              piotroskiF == null || !Number.isFinite(Number(piotroskiF))
                ? 'N/A'
                : Number(piotroskiF) <= 3
                  ? 'FAIL'
                  : Number(piotroskiF) <= 6
                    ? 'WARN'
                    : 'PASS',
          },
          {
            label: 'Value Trap',
            term: 'value trap',
            val: q.valueTrapFlag ? 'ACTIVE' : 'Clear',
            status: q.valueTrapFlag ? 'FAIL' : 'PASS',
          },
          {
            label: 'Stale >18m',
            term: 'stale >18m',
            val: q.severelyStale ? 'ACTIVE' : 'Fresh',
            status: q.severelyStale ? 'FAIL' : 'PASS',
          },
          {
            label: 'Q-Drop',
            term: 'q-drop',
            val: q.quarterlyDeterioration ? 'ACTIVE' : 'Clear',
            status: q.quarterlyDeterioration ? 'WARN' : 'PASS',
          },
          {
            label: '5Y Cash Conv',
            term: '5y cash conv',
            val: q.ccr5yCum != null ? fmtMult(q.ccr5yCum, 2) : 'N/A',
            status: q.ccr5yCum == null ? 'N/A' : q.ccr5yCum < 0.6 ? 'FAIL' : q.ccr5yCum < 0.85 ? 'WARN' : 'PASS',
          },
          {
            label: 'Liquidity',
            term: 'avg tov',
            val: isIlliquid ? 'Illiquid' : `Pen -${(score.drivers?.liquidity_penalty ?? 0).toFixed(1)}`,
            status: isIlliquid ? 'FAIL' : (score.drivers?.liquidity_penalty ?? 0) >= 4 ? 'WARN' : 'PASS',
          },
        ];

        const statusBadgeCls = (st: 'PASS' | 'WARN' | 'FAIL' | 'N/A') => {
          if (st === 'PASS') return t.isDark ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35' : 'bg-emerald-50 text-emerald-800 border-emerald-300';
          if (st === 'WARN') return t.isDark ? 'bg-amber-500/15 text-amber-300 border-amber-500/35' : 'bg-amber-50 text-amber-800 border-amber-300';
          if (st === 'FAIL') return t.isDark ? 'bg-rose-500/15 text-rose-300 border-rose-500/35' : 'bg-rose-50 text-rose-800 border-rose-300';
          return t.isDark ? 'bg-slate-500/15 text-slate-400 border-slate-500/25' : 'bg-slate-100 text-slate-500 border-slate-300';
        };

        return (
          <div className={`${t.card} p-4 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className={`text-xs font-bold uppercase tracking-wider ${t.textHeading}`}>
                  <MetricLabel label="Institutional Verdict & Gate Audit" term="optimizer gate" />
                </h3>
                {score.base_composite != null && score.composite != null && (
                  <StatusBadge variant="slate" className="text-[10px] font-mono">
                    Score: {score.base_composite.toFixed(1)} → {score.composite.toFixed(1)}
                  </StatusBadge>
                )}
                {score.base_rating && (
                  <StatusBadge variant={score.base_rating !== score.rating ? 'amber' : 'slate'} className="text-[10px]">
                    Rating: {score.base_rating} → {score.rating}
                  </StatusBadge>
                )}
              </div>
              {optimizerEligible != null && (
                <StatusBadge
                  variant={optimizerEligible ? 'emerald' : 'rose'}
                  title={optimizerExclusionReason || 'Eligible for Portfolio Optimizer'}
                >
                  {optimizerEligible ? 'Optimizer Eligible' : `Optimizer Excluded${optimizerExclusionReason ? `: ${optimizerExclusionReason}` : ''}`}
                </StatusBadge>
              )}
            </div>
            {score.rating_note && (
              <div className={`${t.subCard} px-3 py-2 text-[11px] font-mono leading-relaxed ${t.textSecondary}`}>
                <strong className="uppercase">Rating / Gate Note:</strong> {score.rating_note}
              </div>
            )}
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-[10px] font-mono">
              {shields.map((s) => (
                <div
                  key={s.label}
                  className={`rounded-[var(--r-badge)] border p-2.5 flex flex-col justify-between gap-1 ${
                    s.status === 'FAIL'
                      ? t.isDark ? 'border-rose-500/35 bg-rose-500/10 text-rose-200' : 'border-rose-300 bg-rose-50 text-rose-900'
                      : s.status === 'WARN'
                        ? t.isDark ? 'border-amber-500/35 bg-amber-500/10 text-amber-200' : 'border-amber-300 bg-amber-50 text-amber-900'
                        : `${t.subCard} ${t.textPrimary}`
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-[9px] font-sans uppercase opacity-75 truncate">
                      <MetricLabel label={s.label} term={s.term} />
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-1">
                    <strong className="tabular-nums truncate">{s.val}</strong>
                    <span className={`px-1 py-0.2 rounded-[var(--r-badge)] border text-[8px] font-sans font-bold shrink-0 ${statusBadgeCls(s.status)}`}>
                      {s.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      })()}

      <TraderRadarCard radar={traderRadar} />

      {score.rating === 'Insufficient data' && (
        <div className={`${t.subCard} px-4 py-3 text-[11px] font-mono ${t.textSecondary} flex flex-wrap items-center justify-between gap-2`}>
          <div className="flex items-start gap-2">
            <AlertCircle size={14} className={`shrink-0 mt-0.5 ${t.textMuted}`} />
            <span>
              <strong>{score.drivers.technical_only ? 'Technical only (No BUY/HOLD/SELL rating):' : 'Insufficient data:'}</strong>{' '}
              {score.drivers.ineligibility_reason ||
                'At least one fundamental pillar (Valuation or Quality) AND at least 2 scored pillars are required.'}
              {reportsCount === 0
                ? ' Full verified PDF report extraction is pending (no reports in DB yet).'
                : hasNeedsReviewReports
                  ? ' Stored report is in needs_review — verify or fix unreadable rows to unlock official rating.'
                  : ''}
            </span>
          </div>
          {score.drivers.technical_only && score.drivers.momentum_label && (
            <StatusBadge variant="blue">Momentum: {score.drivers.momentum_label}</StatusBadge>
          )}
        </div>
      )}

      {score.rating === 'Insufficient data' && tvReference && (
        <div className={`${t.card} p-4 space-y-3`}>
          <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-2`}>
            <div className="flex items-center gap-2">
              <StatusBadge variant="blue">TV Est. Reference</StatusBadge>
              <h3 className={`text-xs font-bold uppercase ${t.textHeading}`}>
                TradingView Reference Metrics (Verified Report Pending)
              </h3>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
              {tvReference.tv_rating && (
                <StatusBadge variant={getRatingBadgeVariant(tvReference.tv_rating)}>
                  TV Est: {tvReference.tv_rating}
                </StatusBadge>
              )}
              {tvReference.tv_score != null && (
                <StatusBadge variant="slate">TV Score: {tvReference.tv_score.toFixed(1)} / 100</StatusBadge>
              )}
              {tvReference.conviction && (
                <StatusBadge variant={tvReference.conviction === 'Caution' ? 'amber' : 'slate'}>
                  Conviction: {tvReference.conviction}
                </StatusBadge>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 text-[11px] font-mono">
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>TV VAL</span>
              <strong className={t.textPrimary}>{tvReference.tv_val != null ? tvReference.tv_val.toFixed(1) : 'N/A'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>TV QUAL</span>
              <strong className={t.textPrimary}>{tvReference.tv_qual != null ? tvReference.tv_qual.toFixed(1) : 'N/A'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>TV GRW</span>
              <strong className={t.textPrimary}>{tvReference.tv_grw != null ? tvReference.tv_grw.toFixed(1) : 'N/A'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>P/E (TTM)</span>
              <strong className={t.textPrimary}>{tvReference.tv_pe_ttm != null ? `${tvReference.tv_pe_ttm.toFixed(2)}x` : '-'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>P/B (FQ)</span>
              <strong className={t.textPrimary}>{tvReference.tv_pb_fq != null ? `${tvReference.tv_pb_fq.toFixed(2)}x` : '-'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>ROE</span>
              <strong className={t.textPrimary}>{tvReference.tv_roe != null ? `${tvReference.tv_roe.toFixed(1)}%` : '-'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>D/E</span>
              <strong className={t.textPrimary}>{tvReference.tv_debt_to_equity != null ? tvReference.tv_debt_to_equity.toFixed(2) : '-'}</strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>DIV %</span>
              <strong className={t.textPrimary}>{tvReference.tv_div_yield != null ? `${tvReference.tv_div_yield.toFixed(2)}%` : '-'}</strong>
            </div>
          </div>

          {tvReference.risk_flags.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {tvReference.risk_flags.map((rf) => (
                <StatusBadge key={rf} variant="amber">
                  {rf}
                </StatusBadge>
              ))}
            </div>
          )}
        </div>
      )}

      {fairValueSummary && (fairValueSummary.fair_value != null || fairValueSummary.stop_loss_atr != null) && (
        <div className={`${t.card} p-4 space-y-3`}>
          <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-2`}>
            <div className="flex items-center gap-2">
              <h3 className={`text-xs font-bold uppercase ${t.textHeading}`}>
                Multi-Model Fair Value, Margin of Safety &amp; ATR Risk Levels
              </h3>
              {fairValueSummary.fair_value_source && (
                <StatusBadge variant={fairValueSummary.fair_value_source === 'DB' ? 'emerald' : 'blue'}>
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
              <strong className={t.textPrimary}>
                {fairValueSummary.fair_value != null ? `Rs. ${fairValueSummary.fair_value.toFixed(2)}` : 'N/A'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>MARGIN OF SAFETY</span>
              <strong
                className={
                  (fairValueSummary.margin_of_safety_pct ?? 0) >= 15
                    ? t.isDark
                      ? 'text-emerald-400'
                      : 'text-emerald-700'
                    : (fairValueSummary.margin_of_safety_pct ?? 0) <= -15
                      ? t.isDark
                        ? 'text-rose-400'
                        : 'text-red-700'
                      : t.textPrimary
                }
              >
                {fairValueSummary.margin_of_safety_pct != null
                  ? `${fairValueSummary.margin_of_safety_pct > 0 ? '+' : ''}${fairValueSummary.margin_of_safety_pct.toFixed(1)}%`
                  : 'N/A'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>
                GRAHAM ({fairValueSummary.valuation_models.graham.source ?? '-'})
              </span>
              <strong className={t.textPrimary}>
                {fairValueSummary.valuation_models.graham.value != null
                  ? `Rs. ${fairValueSummary.valuation_models.graham.value.toFixed(2)}`
                  : '-'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>
                NCAVPS ({fairValueSummary.valuation_models.ncavps.source ?? '-'})
              </span>
              <strong className={t.textPrimary}>
                {fairValueSummary.valuation_models.ncavps.value != null
                  ? `Rs. ${fairValueSummary.valuation_models.ncavps.value.toFixed(2)}`
                  : '-'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>
                LYNCH ({fairValueSummary.valuation_models.lynch.source ?? '-'})
              </span>
              <strong className={t.textPrimary}>
                {fairValueSummary.valuation_models.lynch.value != null
                  ? `Rs. ${fairValueSummary.valuation_models.lynch.value.toFixed(2)}`
                  : '-'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>
                DDM ({fairValueSummary.valuation_models.ddm.source ?? '-'})
              </span>
              <strong className={t.textPrimary}>
                {fairValueSummary.valuation_models.ddm.value != null
                  ? `Rs. ${fairValueSummary.valuation_models.ddm.value.toFixed(2)}`
                  : '-'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>STOP-LOSS (2×ATR)</span>
              <strong className={t.isDark ? 'text-amber-400' : 'text-amber-700'}>
                {fairValueSummary.stop_loss_atr != null ? `Rs. ${fairValueSummary.stop_loss_atr.toFixed(2)}` : '-'}
              </strong>
            </div>
            <div>
              <span className={`${t.textMuted} block text-[10px]`}>RISK / SHARE</span>
              <strong className={t.textPrimary}>
                {fairValueSummary.risk_per_share != null ? `Rs. ${fairValueSummary.risk_per_share.toFixed(2)}` : '-'}
              </strong>
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className={`${t.card} p-5 flex flex-col justify-between`}>
          <div className="flex justify-between items-start">
            <div>
              <div className={`text-[10px] font-bold uppercase ${t.textMuted}`}>Model Rating</div>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <StatusBadge variant={getRatingBadgeVariant(score.rating)} className="px-3 py-1.5 text-sm">
                  {score.rating}
                </StatusBadge>
                {score.drivers.safety_grade && (
                  <StatusBadge variant={getSafetyBadgeVariant(score.drivers.safety_grade)}>
                    Safety: {score.drivers.safety_grade}
                  </StatusBadge>
                )}
                {score.drivers.technical_only && (
                  <StatusBadge variant="blue">
                    Technical only • {score.drivers.momentum_label ?? 'Neutral'}
                  </StatusBadge>
                )}
              </div>
              {score.drivers.pre_override_rating &&
                score.drivers.pre_override_rating !== score.rating && (
                  <div className={`mt-1.5 text-[10px] font-mono font-bold ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>
                    Pre-override: {score.drivers.pre_override_rating}
                  </div>
                )}
            </div>
            <div className="text-right">
              <div className={`text-[10px] font-bold uppercase ${t.textMuted}`}>Confidence</div>
              <StatusBadge
                variant={
                  score.confidence === 'High'
                    ? 'emerald'
                    : score.confidence === 'Medium'
                      ? 'amber'
                      : 'slate'
                }
                className="mt-1"
              >
                {score.confidence}
              </StatusBadge>
              {completeness && (
                <div className={`mt-1.5 text-[10px] font-mono ${t.textMuted}`}>
                  {completeness.non_null_pillars} of {completeness.total_pillars} pillars,{' '}
                  {completeness.usable_metrics} of {completeness.total_metrics} metrics
                </div>
              )}
            </div>
          </div>

          <div className="my-5">
            <div className="flex justify-between items-end mb-1">
              <span className={`text-[10px] font-bold uppercase ${t.textMuted}`}>Composite Score</span>
              <span className={`text-3xl font-mono font-bold ${t.textPrimary}`}>
                {score.composite !== null ? score.composite.toFixed(1) : 'N/A'}
                <span className={`text-xs ${t.textMuted} font-normal`}> / 100</span>
              </span>
            </div>
            {score.composite === null && tvReference?.tv_score != null && (
              <div className="flex justify-between items-center text-[10px] font-mono mb-1.5">
                <StatusBadge variant="blue">TV Est. Preview</StatusBadge>
                <span className={`font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>
                  {tvReference.tv_score.toFixed(1)} / 100
                </span>
              </div>
            )}
            <div
              className={`h-3 w-full rounded-full overflow-hidden border ${
                t.isDark ? 'bg-slate-800 border-slate-700' : 'bg-slate-100 border-slate-200'
              }`}
            >
              {score.composite !== null ? (
                <div
                  className={`h-full transition-all ${
                    compositePct >= cutoffs.strong_buy
                      ? 'bg-emerald-500'
                      : compositePct >= cutoffs.buy
                        ? 'bg-green-500'
                        : compositePct >= cutoffs.hold
                          ? 'bg-amber-500'
                          : 'bg-rose-500'
                  }`}
                  style={{ width: `${Math.min(100, Math.max(0, compositePct))}%` }}
                />
              ) : tvReference?.tv_score != null ? (
                <div
                  className="h-full bg-blue-500/70 transition-all"
                  style={{ width: `${Math.min(100, Math.max(0, tvReference.tv_score))}%` }}
                />
              ) : null}
            </div>
            <div className={`flex justify-between text-[9px] font-mono ${t.textMuted} mt-1`}>
              <span>&lt;{cutoffs.sell} S.SELL</span>
              <span>{cutoffs.hold} HOLD</span>
              <span>{cutoffs.buy} BUY</span>
              <span>{cutoffs.strong_buy}+ S.BUY</span>
            </div>
          </div>

          <div className={`border-t ${t.divider} pt-3 space-y-1 text-[10px] font-mono ${t.textMuted}`}>
            <div className="flex justify-between">
              <span>LIQUIDITY PENALTY:</span>
              <span
                className={`font-bold uppercase ${
                  (score.drivers.liquidity_penalty ?? 0) > 0
                    ? t.isDark
                      ? 'text-amber-400'
                      : 'text-amber-700'
                    : t.textPrimary
                }`}
              >
                {(score.drivers.liquidity_penalty ?? 0) > 0
                  ? `-${score.drivers.liquidity_penalty?.toFixed(1)} pts`
                  : '0 pts'}
              </span>
            </div>
            <div className="flex justify-between">
              <span>CALIBRATION:</span>
              <span className={`font-bold ${t.textPrimary} uppercase`}>
                {basisLabel} ({cutoffs.sell}/{cutoffs.hold}/{cutoffs.buy}/{cutoffs.strong_buy})
              </span>
            </div>
            <div className="flex justify-between">
              <span>BENCHMARK BASIS:</span>
              <span className={`font-bold ${t.textPrimary} uppercase`}>
                {benchmarkBasis === 'sector'
                  ? 'Sector Median'
                  : benchmarkBasis === 'market'
                    ? 'Market Median'
                    : 'Absolute Bands'}
              </span>
            </div>
            <div className="flex justify-between">
              <span>DATA AS OF:</span>
              <span className={`font-bold ${t.textPrimary}`}>{score.drivers.data_as_of || 'N/A'}</span>
            </div>
            <div className="flex justify-between">
              <span>REPORT USED:</span>
              <span className={`font-bold ${t.textPrimary}`}>{score.report_period_used || 'None'}</span>
            </div>
            <div className="flex justify-between">
              <span>COMPUTED:</span>
              <span>{formatColomboDateTime(score.computed_at)} IST</span>
            </div>
          </div>

          <div className="flex gap-2 mt-4">
            <button
              type="button"
              onClick={handleRecompute}
              disabled={recomputing}
              className={`flex-1 flex items-center justify-center gap-1.5 ${t.secondaryBtn} px-3 py-2 text-[10px] font-bold uppercase tracking-wider`}
            >
              <RefreshCw size={12} className={recomputing ? 'animate-spin' : ''} />
              Recompute
            </button>
            <button
              type="button"
              onClick={onOpenMethodology}
              className={`flex items-center justify-center gap-1.5 ${getBadgeClass('blue', t.isDark)} rounded-lg px-3 py-2 text-[10px] font-bold uppercase tracking-wider hover:opacity-90`}
            >
              <BookOpen size={12} />
              Methodology
            </button>
          </div>
        </div>

        <div className={`${t.card} flex flex-col overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader}`}>
            <h3 className={`text-xs font-bold ${t.textHeading} uppercase`}>5-Pillar Radar</h3>
          </div>
          <div className="flex-1 min-h-[260px] p-2">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart data={radarData}>
                <PolarGrid stroke={chart.radarGrid} />
                <PolarAngleAxis
                  dataKey="pillar"
                  tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                />
                <PolarRadiusAxis
                  angle={30}
                  domain={[0, 100]}
                  tick={{ fontSize: 9, fill: chart.axis }}
                />
                <Radar
                  name={score.symbol}
                  dataKey="score"
                  stroke={chart.radarFill}
                  fill={chart.radarFill}
                  fillOpacity={0.25}
                />
                {score.rating === 'Insufficient data' && tvReference && (
                  <Radar
                    name="TV Est."
                    dataKey="tv_score"
                    stroke="#60a5fa"
                    strokeDasharray="4 4"
                    fill="#60a5fa"
                    fillOpacity={0.12}
                  />
                )}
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
              </RadarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className={`${t.card} flex flex-col overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader} flex justify-between items-center`}>
            <h3 className={`text-xs font-bold ${t.textHeading} uppercase`}>Pillar Breakdown</h3>
            <span className={`text-[10px] font-mono ${t.textMuted}`}>Coverage &amp; Eff. Weight</span>
          </div>
          <div className="p-4 space-y-3 flex-1">
            {pillarList.map((p) => {
              const usable = p.usable_count ?? 0;
              const total = p.total_count ?? 0;
              const cov = p.coverage ?? 0;
              const isLowCoverage = p.score !== null && cov < 0.5;
              const isRiskModifier = p.key === 'liquidity' || p.role === 'risk_modifier';
              return (
                <div key={p.key} className="space-y-1">
                  <div className="flex justify-between items-center text-[11px] font-mono gap-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className={`font-bold ${t.textHeading} uppercase`}>{p.label}</span>
                      {total > 0 && (
                        <span className={`text-[9px] ${t.textMuted}`}>
                          ({usable} of {total} metrics)
                        </span>
                      )}
                      {isRiskModifier && (
                        <StatusBadge variant="slate" className="text-[9px]">
                          Risk Modifier
                        </StatusBadge>
                      )}
                      {isLowCoverage && (
                        <StatusBadge variant="amber" className="text-[9px]">
                          Low coverage
                        </StatusBadge>
                      )}
                      {p.score === null && total > 0 && (
                        <StatusBadge variant="slate" className="text-[9px]">
                          {p.anchor_present === false
                            ? reportsCount === 0
                              ? 'Anchor Missing • Pending Report'
                              : 'Anchor Missing'
                            : 'Skipped'}
                        </StatusBadge>
                      )}
                      {p.score === null && tvReference && (p.key === 'valuation' || p.key === 'quality' || p.key === 'growth') && (() => {
                        const tvVal =
                          p.key === 'valuation'
                            ? tvReference.tv_val
                            : p.key === 'quality'
                              ? tvReference.tv_qual
                              : tvReference.tv_grw;
                        return tvVal != null ? (
                          <StatusBadge variant="blue" className="text-[9px]">
                            TV Est: {tvVal.toFixed(1)}
                          </StatusBadge>
                        ) : null;
                      })()}
                    </div>
                    <span className="shrink-0">
                      <strong
                        className={
                          p.score === null
                            ? t.textMuted
                            : isRiskModifier
                              ? t.isDark ? 'text-slate-300' : 'text-slate-700'
                              : p.score >= 65
                                ? t.isDark ? 'text-emerald-400' : 'text-emerald-700'
                                : p.score >= 45
                                  ? t.isDark ? 'text-amber-400' : 'text-amber-700'
                                  : t.isDark ? 'text-rose-400' : 'text-rose-700'
                        }
                      >
                        {p.score !== null ? p.score.toFixed(1) : 'N/A'}
                      </strong>{' '}
                      <span className={t.textMuted}>
                        {isRiskModifier
                          ? `(-${(score.drivers.liquidity_penalty ?? 0).toFixed(1)} pt)`
                          : `(${p.effective_weight}%)`}
                      </span>
                    </span>
                  </div>
                  <div
                    className={`h-2 rounded-full overflow-hidden border ${
                      t.isDark ? 'bg-slate-800 border-slate-700' : 'bg-slate-100 border-slate-200'
                    }`}
                  >
                    {p.score !== null ? (
                      <div
                        className={`h-full ${
                          isRiskModifier
                            ? 'bg-slate-500'
                            : p.score >= 65
                              ? 'bg-emerald-500'
                              : p.score >= 45
                                ? 'bg-amber-500'
                                : 'bg-rose-500'
                        }`}
                        style={{ width: `${Math.max(0, Math.min(100, p.score))}%` }}
                      />
                    ) : tvReference && (p.key === 'valuation' || p.key === 'quality' || p.key === 'growth') ? (
                      (() => {
                        const tvVal =
                          p.key === 'valuation'
                            ? tvReference.tv_val
                            : p.key === 'quality'
                              ? tvReference.tv_qual
                              : tvReference.tv_grw;
                        return tvVal != null ? (
                          <div
                            className="h-full bg-blue-400/70"
                            style={{ width: `${Math.min(100, Math.max(0, tvVal))}%` }}
                          />
                        ) : null;
                      })()
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {(score.flags.length > 0 ||
        score.drivers.overrides.length > 0 ||
        (score.drivers.red_flags && score.drivers.red_flags.length > 0) ||
        (score.drivers.green_flags && score.drivers.green_flags.length > 0)) && (
        <div className={`${t.card} p-4 space-y-2.5`}>
          <h3 className={`text-xs font-bold ${t.textHeading} uppercase flex items-center gap-2`}>
            <ShieldAlert size={14} className={t.isDark ? 'text-amber-400' : 'text-amber-600'} />
            Institutional Safety Flags, Data Quality &amp; Rating Overrides
          </h3>
          {score.drivers.green_flags && score.drivers.green_flags.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {score.drivers.green_flags.map((gf) => (
                <StatusBadge key={gf} variant="emerald">
                  + {gf}
                </StatusBadge>
              ))}
            </div>
          )}
          {score.drivers.red_flags && score.drivers.red_flags.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {score.drivers.red_flags.map((rf) => (
                <StatusBadge key={rf} variant="red">
                  ! {rf}
                </StatusBadge>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            {score.flags.map((f) => {
              const isDanger =
                f.includes('Illiquid') ||
                f.includes('Distress') ||
                f.includes('Negative') ||
                f.includes('Going Concern') ||
                f.includes('Profit Warning') ||
                f.includes('Unconfirmed') ||
                f.includes('Stale') ||
                f.includes('Trap') ||
                f.includes('< 1.0x');
              return (
                <StatusBadge key={f} variant={isDanger ? 'red' : 'blue'}>
                  {f}
                </StatusBadge>
              );
            })}
          </div>
          {score.drivers.overrides.length > 0 && (
            <ul className={`mt-2 space-y-1 text-[11px] font-mono ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>
              {score.drivers.overrides.map((o, i) => (
                <li key={i}>• {o}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className={`${t.card} overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader} flex items-center gap-2`}>
            <ArrowUpRight size={14} className={t.isDark ? 'text-emerald-400' : 'text-emerald-600'} />
            <h3 className={`text-xs font-bold ${t.textHeading} uppercase`}>Top Positive Drivers</h3>
          </div>
          <div className="p-4 space-y-2">
            {score.drivers.positive.length > 0 ? (
              score.drivers.positive.map((d, i) => (
                <div key={i} className={`border-b ${t.divider} pb-2 last:border-0`}>
                  <div className="flex justify-between text-xs font-mono">
                    <span className={`font-bold ${t.textPrimary}`}>{d.label}</span>
                    <span className={`${t.isDark ? 'text-emerald-400' : 'text-emerald-600'} font-bold`}>
                      +{d.impact.toFixed(1)}
                    </span>
                  </div>
                  <p className={`text-[11px] ${t.textMuted} font-mono mt-0.5`}>{d.detail}</p>
                </div>
              ))
            ) : (
              <p className={`text-[11px] ${t.textMuted} font-mono`}>No strong positive drivers identified.</p>
            )}
          </div>
        </div>

        <div className={`${t.card} overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader} flex items-center gap-2`}>
            <ArrowDownRight size={14} className={t.isDark ? 'text-rose-400' : 'text-red-600'} />
            <h3 className={`text-xs font-bold ${t.textHeading} uppercase`}>Top Negative Drivers</h3>
          </div>
          <div className="p-4 space-y-2">
            {score.drivers.negative.length > 0 ? (
              score.drivers.negative.map((d, i) => (
                <div key={i} className={`border-b ${t.divider} pb-2 last:border-0`}>
                  <div className="flex justify-between text-xs font-mono">
                    <span className={`font-bold ${t.textPrimary}`}>{d.label}</span>
                    <span className={`${t.isDark ? 'text-rose-400' : 'text-red-600'} font-bold`}>
                      {d.impact.toFixed(1)}
                    </span>
                  </div>
                  <p className={`text-[11px] ${t.textMuted} font-mono mt-0.5`}>{d.detail}</p>
                </div>
              ))
            ) : (
              <p className={`text-[11px] ${t.textMuted} font-mono`}>No major negative drivers identified.</p>
            )}
          </div>
        </div>
      </div>

      <div className={`${t.card} overflow-hidden`}>
        <div className={`p-3 ${t.cardHeader} flex justify-between items-center`}>
          <h3 className={`text-xs font-bold ${t.textHeading} uppercase flex items-center gap-2`}>
            <Sparkles size={14} className={t.isDark ? 'text-blue-400' : 'text-blue-600'} />
            AI Plain-Language Summary (Read-Only Narrative)
          </h3>
          <button
            type="button"
            onClick={handleExplain}
            disabled={explaining}
            className={`${t.primaryBtn} px-3 py-1 text-[10px] font-bold uppercase tracking-wider disabled:opacity-50`}
          >
            {explaining ? 'Generating...' : explanation ? 'Refresh Summary' : 'Explain Computed Signal'}
          </button>
        </div>
        <div className="p-4">
          {explanation ? (
            <div className="space-y-3 text-xs">
              <p className={`${t.textPrimary} leading-relaxed font-medium`}>{explanation.summary}</p>
              <div className={`grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t ${t.divider}`}>
                <div>
                  <h4 className={`text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Pillar Notes</h4>
                  <ul className={`space-y-1 text-[11px] ${t.textSecondary} font-mono`}>
                    {explanation.pillar_notes.map((n, i) => (
                      <li key={i}>• {n}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h4 className={`text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Key Risks</h4>
                  <ul className={`space-y-1 text-[11px] ${t.isDark ? 'text-rose-400' : 'text-red-700'} font-mono`}>
                    {explanation.risks.map((r, i) => (
                      <li key={i}>• {r}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          ) : (
            <p className={`text-[11px] font-mono ${t.textMuted}`}>
              Click &quot;Explain Computed Signal&quot; to summarize the deterministic scores above without altering any number or rating.
            </p>
          )}
        </div>
      </div>

      <QuantLongitudinalCard row={score as any} cardClass={t.card} />

      {(() => {
        const totalPillarMetrics = pillarList.reduce((acc, p) => acc + Object.keys(p.metrics || {}).length, 0);
        const rawDriverEntries = Object.entries(score.drivers?.metrics || {}).sort(([a], [b]) => a.localeCompare(b));
        const qText = metricFilter.trim().toLowerCase();
        const matchKey = (k: string) => !qText || k.toLowerCase().includes(qText) || k.replace(/_/g, ' ').toLowerCase().includes(qText);
        const tabKeys = ['ALL', ...pillarList.map((p) => p.key), 'RAW'];
        const visiblePillars =
          activePillarTab === 'RAW'
            ? []
            : activePillarTab === 'ALL'
              ? pillarList
              : pillarList.filter((p) => p.key === activePillarTab);
        const showRaw = activePillarTab === 'ALL' || activePillarTab === 'RAW';
        const filteredRaw = rawDriverEntries.filter(([k]) => matchKey(k));

        return (
          <AuditDrawer
            title="Complete Pillar Sub-Metric Inspector"
            countLabel={`${totalPillarMetrics} pillar · ${rawDriverEntries.length} driver metrics`}
            defaultOpen
            searchable
            searchValue={metricFilter}
            onSearchChange={setMetricFilter}
            searchPlaceholder="Filter metrics..."
          >
            <div className="flex flex-wrap items-center gap-1.5 pb-1">
              {tabKeys.map((tk) => (
                <button
                  key={tk}
                  type="button"
                  onClick={() => setActivePillarTab(tk)}
                  className={`px-2.5 py-0.5 text-[10px] font-semibold uppercase border transition-colors ${
                    activePillarTab === tk ? 'accent-soft-btn' : t.secondaryBtn
                  }`}
                >
                  {tk === 'ALL' ? 'All Pillars' : tk === 'RAW' ? `Raw Drivers (${rawDriverEntries.length})` : tk}
                </button>
              ))}
            </div>

            {visiblePillars.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {visiblePillars.map((p) => {
                  const entries = Object.entries(p.metrics || {}).filter(([mk]) => matchKey(mk));
                  return (
                    <div key={`pm-${p.key}`} className={`${t.subCard} p-3 space-y-1.5`}>
                      <div className="flex justify-between items-center text-[10px] font-bold uppercase tracking-wider">
                        <span className={t.textHeading}>{p.label}</span>
                        <span className={`font-mono ${t.textMuted}`}>
                          {p.score != null ? p.score.toFixed(1) : 'N/A'} ({p.usable_count ?? 0}/{p.total_count ?? Object.keys(p.metrics || {}).length})
                        </span>
                      </div>
                      <div className="space-y-1 text-[10px] font-mono">
                        {entries.length > 0 ? entries.map(([mk, mv]) => (
                          <div key={mk} className={`flex justify-between gap-2 border-b ${t.divider} pb-0.5 last:border-b-0`}>
                            <span className={`${t.textMuted} break-all`}>{mk}</span>
                            <span className={`${t.textPrimary} tabular-nums shrink-0`}>
                              {mv == null ? '—' : typeof mv === 'number' ? (Number.isInteger(mv) ? mv.toString() : mv.toFixed(3)) : String(mv)}
                            </span>
                          </div>
                        )) : (
                          <div className={t.textMuted}>{qText ? 'No matches.' : 'No sub-metrics stored.'}</div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {showRaw && rawDriverEntries.length > 0 && (
              <div className={`${t.subCard} p-3 space-y-2`}>
                <div className={`text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}>
                  All Raw Driver Metrics ({filteredRaw.length}/{rawDriverEntries.length})
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-1.5 text-[10px] font-mono tabular-nums">
                  {filteredRaw.map(([k, v]) => (
                    <div key={`dm-${k}`} className={`${t.card} px-2.5 py-1.5 break-all`}>
                      <div className={t.textMuted}>{k}</div>
                      <div className={v == null ? `${t.textMuted} italic` : t.textPrimary}>
                        {v == null ? '—' : typeof v === 'number' ? (Number.isInteger(v) ? v.toString() : v.toFixed(3)) : String(v)}
                      </div>
                    </div>
                  ))}
                  {filteredRaw.length === 0 && (
                    <div className={t.textMuted}>No raw metrics match &ldquo;{metricFilter}&rdquo;.</div>
                  )}
                </div>
              </div>
            )}
          </AuditDrawer>
        );
      })()}

      {announcements.length > 0 && (
        <div className={`${t.card} overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader}`}>
            <h3 className={`text-xs font-bold ${t.textHeading} uppercase`}>Classified Announcements</h3>
          </div>
          <div className={`divide-y ${t.divider} max-h-[240px] overflow-auto`}>
            {announcements.map((a) => (
              <div key={a.id} className="px-4 py-2 flex justify-between items-center gap-4 text-xs">
                <div>
                  <p className={`font-medium ${t.textPrimary}`}>{a.title}</p>
                  <p className={`text-[10px] font-mono ${t.textMuted}`}>{a.published_at}</p>
                </div>
                <StatusBadge variant="slate" className="shrink-0">
                  {a.category}
                </StatusBadge>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
