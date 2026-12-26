import { ArrowDownRight, ArrowUpRight, ShieldAlert, Sparkles } from 'lucide-react';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { formatCompactLkrSmart } from '../../lib/metricGlossary.ts';
import { fmtNum, fmtSigned, parseQualitativeItems, qualRiskBadgeClass } from '../../lib/format.ts';
import { extractQuantInsights, extractScoreDrivers, fmtDecPct, fmtMult, fmtPct, fmtScore } from '../../lib/quantInsights.ts';
import type { QualitativeScan, ScoreRow } from '../../types.ts';
import { DualConvictionBadges } from '../QuantInsights.tsx';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.tsx';

interface CompanyOverviewTabProps {
  symbol: string;
  sector: string;
  score: ScoreRow | null;
  latestScan: QualitativeScan | null;
}

const PILLAR_LABELS: Record<string, string> = {
  valuation: 'Valuation',
  quality: 'Quality',
  growth: 'Growth',
  momentum: 'Momentum',
  liquidity: 'Liquidity & Risk',
};

export default function CompanyOverviewTab({
  symbol,
  sector,
  score,
  latestScan,
}: CompanyOverviewTabProps) {
  const quant = extractQuantInsights(score as any);
  const drivers = extractScoreDrivers(score as any);
  const playbooks = Array.isArray(score?.playbooks_json) ? score.playbooks_json : [];
  const greenFlags = Array.isArray(score?.drivers_json?.green_flags) ? score.drivers_json.green_flags : [];
  const redFlags = Array.isArray(score?.drivers_json?.red_flags) ? score.drivers_json.red_flags : [];
  const systemFlags = Array.isArray(score?.flags_json) ? score.flags_json : [];

  const pillarKeys = ['valuation', 'quality', 'growth', 'momentum', 'liquidity'];
  const pillars = pillarKeys
    .map((k) => {
      const p = score?.pillars_json?.[k];
      return {
        key: k,
        label: PILLAR_LABELS[k] || k,
        score: p?.score ?? null,
        effectiveWeight: p?.effective_weight ?? p?.weight ?? 0,
        coverage: p?.coverage ?? null,
        isRiskMod: k === 'liquidity',
      };
    })
    .filter((p) => p.score !== null || p.key !== 'liquidity');

  const radarData = pillars.map((p) => ({
    pillar: p.label,
    score: p.score ?? 0,
    fullMark: 100,
  }));

  const showRatingDelta = score?.base_rating && score.rating && score.base_rating !== score.rating;
  const retShift = score?.macro_return_shift_pct ?? null;
  const qualRedFlags = parseQualitativeItems(latestScan?.red_flags_json);
  const qualCatalysts = parseQualitativeItems(latestScan?.catalysts_json);
  const qualOneOffs = parseQualitativeItems(latestScan?.one_off_items_json);
  const oneOffFmt = formatCompactLkrSmart(latestScan?.total_one_off_net_lkr);

  return (
    <div className="space-y-4">
      {/* 5-Pillar Radar + Breakdown Matrix */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <SectionCard
          title="5-Pillar Investment Radar"
          actions={<span className="text-[10px] font-mono text-[var(--text-muted)]">{symbol}</span>}
          bodyClassName="h-[270px] p-3 flex items-center justify-center"
        >
          <ResponsiveContainer width="100%" height="100%">
            <RadarChart data={radarData}>
              <PolarGrid stroke="rgba(148,163,184,0.22)" />
              <PolarAngleAxis dataKey="pillar" tick={{ fontSize: 10, fill: '#94a3b8', fontFamily: 'monospace' }} />
              <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fontSize: 9, fill: '#64748b' }} />
              <Radar name={symbol} dataKey="score" stroke="#60A5FA" fill="#60A5FA" fillOpacity={0.26} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  color: '#f8fafc',
                  borderRadius: '10px',
                  border: '1px solid rgba(255,255,255,0.14)',
                  fontSize: '11px',
                  fontFamily: 'monospace',
                }}
              />
            </RadarChart>
          </ResponsiveContainer>
        </SectionCard>

        <SectionCard
          title="Pillar Breakdown"
          actions={<span className="text-[10px] font-mono text-[var(--text-muted)]">Score · Weight</span>}
          bodyClassName="p-4 flex flex-col justify-between gap-3"
        >
          <div className="space-y-3">
            {pillars.map((p) => {
              const tone = p.score == null
                ? 'bg-slate-500/40'
                : p.isRiskMod
                  ? 'bg-slate-400'
                  : p.score >= 65
                    ? 'bg-emerald-500'
                    : p.score >= 45
                      ? 'bg-amber-500'
                      : 'bg-rose-500';
              return (
                <div key={p.key} className="space-y-1">
                  <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                    <div className="flex items-center gap-1.5">
                      <span className="font-sans font-semibold text-[var(--text-primary)]">{p.label}</span>
                      {p.isRiskMod && (
                        <span className="px-1.5 py-0.2 rounded border border-[var(--border-subtle)] text-[9px] font-sans text-[var(--text-muted)]">
                          Risk Modifier
                        </span>
                      )}
                      {p.coverage != null && (
                        <span className="text-[9px] text-[var(--text-muted)]">{Math.round(p.coverage * 100)}% data</span>
                      )}
                    </div>
                    <div className="tabular-nums">
                      <strong className={p.score == null ? 'text-[var(--text-muted)]' : 'text-[var(--text-primary)]'}>
                        {p.score != null ? p.score.toFixed(1) : 'N/A'}
                      </strong>
                      <span className="ml-1.5 text-[10px] text-[var(--text-muted)]">
                        {p.isRiskMod ? 'Modifier' : `(${p.effectiveWeight}%)`}
                      </span>
                    </div>
                  </div>
                  <div className="h-2 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                    {p.score != null && (
                      <div className={`h-full ${tone}`} style={{ width: `${Math.max(0, Math.min(100, p.score))}%` }} />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          {score?.rating_note && (
            <div className="pt-2 border-t border-[var(--border-subtle)] text-[11px] leading-relaxed text-amber-800 dark:text-amber-200">
              <strong className="uppercase text-[10px] tracking-wider">Rating Note:</strong> {score.rating_note}
            </div>
          )}
        </SectionCard>
      </div>

      {/* 1Y Macro-Conditioned Range Card */}
      {(score?.macro_impact_score != null || score?.macro_price_base != null || score?.macro_drivers) && (
        <SectionCard
          title={<MetricLabel label="SL Macro & Political Outlook" term="1y macro range" />}
          badge={
            <div className="flex flex-wrap items-center gap-1.5">
              {score?.macro_stance && (
                <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${
                  score.macro_stance.includes('Tailwind')
                    ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                    : score.macro_stance.includes('Headwind')
                      ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                      : 'border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300'
                }`}>
                  {score.macro_stance} ({fmtSigned(score.macro_impact_score, 1)}/100)
                </span>
              )}
              {showRatingDelta && (
                <span className="px-2 py-0.5 rounded border border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-200 text-[10px] font-semibold">
                  {score?.base_rating} → {score?.rating}
                </span>
              )}
            </div>
          }
          actions={
            score?.macro_risk_level ? (
              <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${
                score.macro_risk_level === 'Low'
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                  : score.macro_risk_level === 'Moderate'
                    ? 'border-sky-500/35 bg-sky-500/10 text-sky-700 dark:text-sky-300'
                    : score.macro_risk_level === 'Elevated'
                      ? 'border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300'
                      : 'border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300'
              }`}>
                Risk: {score.macro_risk_level}
              </span>
            ) : undefined
          }
          bodyClassName="p-4 space-y-3"
        >
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-[10px] font-mono tabular-nums">
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block">Score Impact</span>
              <strong className="text-[var(--text-primary)]">
                {score?.base_composite != null && score?.composite != null
                  ? `${score.base_composite.toFixed(1)} → ${score.composite.toFixed(1)}`
                  : score?.macro_adjustment_pts != null ? `${fmtSigned(score.macro_adjustment_pts, 1)} pts` : '—'}
              </strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block"><MetricLabel label="Ret Shift" term="ret shift" /></span>
              <strong className={retShift == null ? 'text-[var(--text-primary)]' : retShift >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}>
                {retShift != null ? `${fmtSigned(retShift, 2, '%')}` : '—'}
              </strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block">1Y Bear</span>
              <strong className="text-rose-600 dark:text-rose-400">{score?.macro_price_bear != null ? `Rs. ${fmtNum(score.macro_price_bear)}` : '—'}</strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block">1Y Base</span>
              <strong className="text-[var(--text-primary)]">{score?.macro_price_base != null ? `Rs. ${fmtNum(score.macro_price_base)}` : '—'}</strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block">1Y Bull</span>
              <strong className="text-emerald-600 dark:text-emerald-400">{score?.macro_price_bull != null ? `Rs. ${fmtNum(score.macro_price_bull)}` : '—'}</strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block">Up / Down %</span>
              <strong className="text-[var(--text-primary)]">
                {score?.macro_upside_pct != null ? fmtSigned(score.macro_upside_pct, 1, '%') : '—'} / {score?.macro_downside_pct != null ? `${score.macro_downside_pct.toFixed(1)}%` : '—'}
              </strong>
            </div>
            <div className="glass-sub p-2.5">
              <span className="font-sans uppercase text-[9px] text-[var(--text-muted)] block"><MetricLabel label="95% Risk / R:R" term="95% risk" /></span>
              <strong className="text-[var(--text-primary)]">
                {score?.macro_downside_risk_pct != null ? `-${score.macro_downside_risk_pct.toFixed(1)}%` : '—'} · {score?.macro_risk_reward_ratio != null ? `${score.macro_risk_reward_ratio.toFixed(2)}x` : '—'}
              </strong>
            </div>
          </div>
          {score?.macro_drivers && (
            <div className="glass-sub px-3 py-2 text-[11px] leading-relaxed text-[var(--text-secondary)]">
              <strong className="text-[var(--text-primary)]">1Y Macro-Conditioned Range (≠ Intrinsic FV) · {sector}:</strong>{' '}
              {score.macro_drivers}
            </div>
          )}
        </SectionCard>
      )}

      {/* Complete Investment Drivers (Zero Truncation) */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-stretch">
        <SectionCard
          icon={<ArrowUpRight size={14} className="text-emerald-500" />}
          title="Key Strengths & Positive Drivers"
          badge={<span className="px-1.5 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 text-[10px] font-mono font-bold">{drivers.positive.length}</span>}
          bodyClassName="p-4 space-y-2 max-h-[360px] overflow-auto"
        >
          {drivers.positive.length > 0 ? (
            drivers.positive.map((d, i) => (
              <div key={`${d.label}-${i}`} className="pl-2.5 border-l-2 border-emerald-500/70 pb-1.5 text-xs leading-relaxed">
                <div className="font-semibold text-emerald-700 dark:text-emerald-300">+ {d.label}</div>
                {d.detail && <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">{d.detail}</div>}
              </div>
            ))
          ) : (
            <div className="text-xs text-[var(--text-muted)]">No positive drivers recorded.</div>
          )}
        </SectionCard>

        <SectionCard
          icon={<ArrowDownRight size={14} className="text-rose-500" />}
          title="Key Risks & Negative Drivers"
          badge={<span className="px-1.5 py-0.5 rounded border border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300 text-[10px] font-mono font-bold">{drivers.negative.length}</span>}
          bodyClassName="p-4 space-y-2 max-h-[360px] overflow-auto"
        >
          {drivers.negative.length > 0 ? (
            drivers.negative.map((d, i) => (
              <div key={`${d.label}-${i}`} className="pl-2.5 border-l-2 border-rose-500/70 pb-1.5 text-xs leading-relaxed">
                <div className="font-semibold text-rose-700 dark:text-rose-300">− {d.label}</div>
                {d.detail && <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">{d.detail}</div>}
              </div>
            ))
          ) : (
            <div className="text-xs text-[var(--text-muted)]">No negative drivers recorded.</div>
          )}
        </SectionCard>
      </div>

      {/* Playbooks, Flags & 5Y-10Y Track Record */}
      {(playbooks.length > 0 || greenFlags.length > 0 || redFlags.length > 0 || systemFlags.length > 0) && (
        <SectionCard
          icon={<ShieldAlert size={14} className="text-amber-500" />}
          title="Investment Styles & Risk Flags"
          bodyClassName="p-4 space-y-2.5"
        >
          {playbooks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase w-24 shrink-0 text-[var(--text-muted)]">Playbooks</span>
              {playbooks.map((pb) => (
                <span key={pb} data-tag-explain={pb} className="px-2 py-0.5 accent-chip text-[10px] font-semibold cursor-pointer">{pb}</span>
              ))}
            </div>
          )}
          {greenFlags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase w-24 shrink-0 text-emerald-600 dark:text-emerald-400">Strengths</span>
              {greenFlags.map((gf) => (
                <span key={gf} data-tag-explain={gf} className="px-2 py-0.5 text-[10px] font-semibold tag-safe cursor-pointer">+ {gf}</span>
              ))}
            </div>
          )}
          {redFlags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase w-24 shrink-0 text-rose-600 dark:text-rose-400">Watchouts</span>
              {redFlags.map((rf) => (
                <span key={rf} data-tag-explain={rf} className="px-2 py-0.5 text-[10px] font-semibold tag-sell cursor-pointer">! {rf}</span>
              ))}
            </div>
          )}
          {systemFlags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase w-24 shrink-0 text-[var(--text-muted)]">Alerts</span>
              {systemFlags.map((fl) => (
                <span key={fl} data-tag-explain={fl} className="px-2 py-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[10px] text-[var(--text-secondary)] cursor-pointer">{fl}</span>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {/* 5Y-10Y Track Record Strip */}
      {quant.hasLongitudinalStripData && (
        <SectionCard
          title="5Y–10Y Historical Track Record"
          actions={score ? <DualConvictionBadges row={score as any} /> : undefined}
          bodyClassName="p-4 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2.5 text-xs font-mono tabular-nums"
        >
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">5Y Rev CAGR</span>
            <strong className="text-[var(--text-primary)]">{fmtDecPct(quant.revCagr5y, 1, true)}</strong>
          </div>
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">5Y EPS CAGR</span>
            <strong className="text-[var(--text-primary)]">{fmtDecPct(quant.epsCagr5y, 1, true)}</strong>
          </div>
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block"><MetricLabel label="5Y Cash Conv" term="5y cash conv" /></span>
            <strong className={quant.ccr5yCum != null && quant.ccr5yCum < 0.6 ? 'text-rose-500' : 'text-[var(--text-primary)]'}>{fmtMult(quant.ccr5yCum, 2)}</strong>
          </div>
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Crisis 2020–23</span>
            <strong className={quant.crisisSurvival != null && quant.crisisSurvival >= 80 ? 'text-emerald-500' : 'text-[var(--text-primary)]'}>
              {quant.crisisSurvival != null ? `${fmtScore(quant.crisisSurvival, 0)}/100` : '—'}
            </strong>
          </div>
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Dividend Record</span>
            <strong className="text-[var(--text-primary)]">
              {quant.dividendYearsPaid5y || '—'}{quant.dividendAristocrat ? ' · Aristocrat' : ''}
            </strong>
          </div>
          <div className="glass-sub p-2.5">
            <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Latest Q-YoY NP</span>
            <strong className={quant.qNpYoyPct == null ? 'text-[var(--text-primary)]' : quant.qNpYoyPct >= 0 ? 'text-emerald-500' : 'text-rose-500'}>
              {fmtPct(quant.qNpYoyPct, 1, true)}
            </strong>
          </div>
        </SectionCard>
      )}

      {/* Qualitative Business Review (NO AI model names / NO pipeline timestamps) */}
      <SectionCard
        icon={<Sparkles size={14} className="text-sky-500" />}
        title="Qualitative Business Review"
        badge={
          latestScan?.overall_risk_level && (
            <span className={`px-2 py-0.5 rounded border text-[10px] uppercase font-semibold ${qualRiskBadgeClass(latestScan.overall_risk_level)}`}>
              {latestScan.overall_risk_level}
            </span>
          )
        }
        bodyClassName="p-4 space-y-3"
      >
        {latestScan ? (
          <>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)] whitespace-pre-wrap">
              {latestScan.summary_short || 'Qualitative business review completed for latest financial filing.'}
            </p>
            {latestScan.total_one_off_net_lkr != null && (
              <div title={oneOffFmt.exact} className="text-[11px] font-mono text-amber-700 dark:text-amber-300">
                Net One-Off Impact: <strong>{oneOffFmt.short}</strong>
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="glass-sub p-3 space-y-1.5 border-l-2 border-emerald-500/70">
                <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
                  Catalysts ({qualCatalysts.length})
                </div>
                {qualCatalysts.length > 0 ? qualCatalysts.map((item, idx) => (
                  <div key={idx} className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    + <span className="text-[var(--text-primary)]">{item.summary}</span>
                  </div>
                )) : <div className="text-[11px] text-[var(--text-muted)]">None highlighted.</div>}
              </div>
              <div className="glass-sub p-3 space-y-1.5 border-l-2 border-rose-500/70">
                <div className="text-[10px] font-bold uppercase tracking-wider text-rose-700 dark:text-rose-400">
                  Key Risks ({qualRedFlags.length})
                </div>
                {qualRedFlags.length > 0 ? qualRedFlags.map((item, idx) => (
                  <div key={idx} className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    ! <span className="text-[var(--text-primary)]">{item.summary}</span>
                  </div>
                )) : <div className="text-[11px] text-[var(--text-muted)]">No material red flags noted.</div>}
              </div>
              <div className="glass-sub p-3 space-y-1.5 border-l-2 border-amber-500/70">
                <div className="text-[10px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400">
                  One-Off Items ({qualOneOffs.length})
                </div>
                {qualOneOffs.length > 0 ? qualOneOffs.map((item, idx) => (
                  <div key={idx} className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    • <span className="text-[var(--text-primary)]">{item.summary}</span>
                  </div>
                )) : <div className="text-[11px] text-[var(--text-muted)]">No material one-off items noted.</div>}
              </div>
            </div>
          </>
        ) : (
          <p className="text-xs text-[var(--text-muted)]">No qualitative business review available for this company yet.</p>
        )}
      </SectionCard>
    </div>
  );
}
