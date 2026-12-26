import { ArrowDownRight, ArrowUpRight, ShieldAlert } from 'lucide-react';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { extractScoreDrivers } from '../../lib/quantInsights.js';
import { getChartTheme } from '../../lib/theme.js';
import { useThemeTokens } from '../../theme.js';
import type {
  MacroImpactSummary,
  PillarScore,
  ScoreRecord,
  TraderRadarSummary,
  TvSignalReference,
} from '../../types.js';
import { DualConvictionBadges, QuantLongitudinalCard } from '../QuantInsights.js';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.js';
import {
  StatusBadge,
  getMacroBadgeVariant,
  getSafetyBadgeVariant,
} from '../ui/PagePrimitives.js';

export function ExplorerMacroCard({
  macroImpact,
  score,
  fallbackSector,
  compact = false,
}: {
  macroImpact: MacroImpactSummary | null;
  score?: ScoreRecord | null;
  fallbackSector?: string;
  compact?: boolean;
}) {
  const t = useThemeTokens();
  if (!macroImpact) return null;

  const isDark = t.isDark;
  const retShift = macroImpact.macro_return_shift_pct ?? macroImpact.macro_return_adj_pct ?? null;
  const covPct = macroImpact.macro_coverage != null ? macroImpact.macro_coverage * 100 : null;
  const sectorLabel = macroImpact.sector || fallbackSector || 'Unknown';
  const showRatingDelta =
    score?.base_rating && score.rating && score.base_rating !== score.rating;

  return (
    <SectionCard
      title={<MetricLabel label="SL Macro & Political Impact" term="1y macro range" />}
      badge={
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge variant={getMacroBadgeVariant(macroImpact.macro_stance)}>
            {macroImpact.macro_stance} ({macroImpact.macro_impact_score >= 0 ? '+' : ''}
            {Number(macroImpact.macro_impact_score ?? 0).toFixed(1)}/100)
          </StatusBadge>
          {macroImpact.macro_regime_version && (
            <StatusBadge variant="slate" className="text-[9px]">
              {macroImpact.macro_regime_version}
            </StatusBadge>
          )}
          {showRatingDelta && (
            <StatusBadge variant="amber" className="text-[9px]">
              {score?.base_rating} → {score?.rating}
            </StatusBadge>
          )}
        </div>
      }
      actions={
        <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
          {macroImpact.regime_label && (
            <span className={t.textMuted}>
              Regime: <strong className={t.textPrimary}>{macroImpact.regime_label}</strong> (
              {(macroImpact.overall_macro_score ?? 0) >= 0 ? '+' : ''}
              {macroImpact.overall_macro_score ?? 0}/100)
            </span>
          )}
          {covPct != null && (
            <span className={t.textMuted}>
              <MetricLabel label="Cov:" term="cov %" /> <strong className={t.textPrimary}>{covPct.toFixed(0)}%</strong>
            </span>
          )}
          {macroImpact.as_of_date && (
            <span className={t.textMuted}>As of {macroImpact.as_of_date}</span>
          )}
        </div>
      }
      bodyClassName={`${compact ? 'px-4 py-3' : 'p-4'} space-y-2.5 text-xs font-mono`}
    >
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-[10px] tabular-nums">
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>Macro Adj</span>
          <strong className={t.textPrimary}>
            {macroImpact.macro_adjustment_pts != null
              ? `${macroImpact.macro_adjustment_pts >= 0 ? '+' : ''}${macroImpact.macro_adjustment_pts.toFixed(1)} pts`
              : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>
            <MetricLabel label="Ret Shift" term="ret shift" />
          </span>
          <strong
            className={
              retShift == null
                ? t.textPrimary
                : retShift >= 0
                  ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                  : isDark ? 'text-rose-400' : 'text-rose-700'
            }
          >
            {retShift != null ? `${retShift >= 0 ? '+' : ''}${retShift.toFixed(2)}%` : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>1Y Bear</span>
          <strong className={isDark ? 'text-rose-400' : 'text-rose-700'}>
            {macroImpact.macro_price_bear != null ? `Rs. ${macroImpact.macro_price_bear.toFixed(2)}` : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>1Y Base</span>
          <strong className={t.textHeading}>
            {macroImpact.macro_price_base != null ? `Rs. ${macroImpact.macro_price_base.toFixed(2)}` : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>1Y Bull</span>
          <strong className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>
            {macroImpact.macro_price_bull != null ? `Rs. ${macroImpact.macro_price_bull.toFixed(2)}` : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>Up / Dn %</span>
          <strong className={t.textPrimary}>
            {macroImpact.macro_upside_pct != null ? `${macroImpact.macro_upside_pct >= 0 ? '+' : ''}${macroImpact.macro_upside_pct.toFixed(1)}%` : '—'}
            {' / '}
            {macroImpact.macro_downside_pct != null ? `${macroImpact.macro_downside_pct.toFixed(1)}%` : '—'}
          </strong>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <span className={`${t.textMuted} block uppercase font-sans`}>
            <MetricLabel label="95% Risk / R:R" term="95% risk" />
          </span>
          <strong className={t.textPrimary}>
            {macroImpact.macro_downside_risk_pct != null ? `-${macroImpact.macro_downside_risk_pct.toFixed(1)}%` : '—'}
            {' · '}
            {macroImpact.macro_risk_reward_ratio != null ? `${macroImpact.macro_risk_reward_ratio.toFixed(2)}x` : '—'}
          </strong>
        </div>
      </div>

      <div className={`flex flex-wrap items-center justify-between gap-2 text-[11px] leading-relaxed ${t.textSecondary} ${t.subCard} px-3 py-2`}>
        <span>
          <strong className="font-sans">
            1Y Macro Range <span className="font-normal opacity-75">(≠ Intrinsic FV)</span> · {sectorLabel}:
          </strong>{' '}
          {macroImpact.macro_drivers || 'No macro driver notes recorded.'}
        </span>
        {macroImpact.macro_risk_level && (
          <StatusBadge
            variant={
              macroImpact.macro_risk_level === 'Low'
                ? 'emerald'
                : macroImpact.macro_risk_level === 'Moderate'
                  ? 'blue'
                  : macroImpact.macro_risk_level === 'Elevated'
                    ? 'amber'
                    : 'rose'
            }
          >
            Risk: {macroImpact.macro_risk_level}
          </StatusBadge>
        )}
      </div>
    </SectionCard>
  );
}

export function ExplorerExecutiveStrip({
  score,
  traderRadar,
  macroImpact,
  optimizerEligible,
  optimizerExclusionReason,
}: {
  score: ScoreRecord | null;
  traderRadar: TraderRadarSummary | null;
  macroImpact?: MacroImpactSummary | null;
  optimizerEligible?: boolean | null;
  optimizerExclusionReason?: string | null;
}) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  if (!score) return null;

  const hasBaseDiff =
    score.base_composite != null &&
    score.composite != null &&
    Math.abs(score.base_composite - score.composite) >= 0.05;

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}>Composite Score</span>
        <div className={`text-lg font-mono font-bold tabular-nums ${t.textHeading}`}>
          {score.composite != null ? score.composite.toFixed(1) : 'N/A'}
          <span className={`text-[10px] font-normal ${t.textMuted}`}> / 100</span>
        </div>
        <span className={`text-[10px] font-mono ${t.textMuted}`}>
          {hasBaseDiff ? `Base ${score.base_composite!.toFixed(1)}` : `Conf: ${score.confidence}`}
        </span>
      </div>

      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}><MetricLabel label="Safety & Gate" term="optimizer gate" /></span>
        <div className="flex flex-wrap items-center gap-1">
          {score.drivers?.safety_grade && (
            <StatusBadge variant={getSafetyBadgeVariant(score.drivers.safety_grade)}>
              {score.drivers.safety_grade}
            </StatusBadge>
          )}
          {optimizerEligible != null && (
            <StatusBadge
              variant={optimizerEligible ? 'emerald' : 'rose'}
              title={optimizerExclusionReason || 'Passes all Portfolio Optimizer eligibility gates'}
            >
              {optimizerEligible ? 'Eligible' : 'Excluded'}
            </StatusBadge>
          )}
        </div>
        <span className={`text-[10px] font-mono truncate ${t.textMuted}`} title={optimizerExclusionReason || undefined}>
          {optimizerEligible === false ? (optimizerExclusionReason || 'Trap shield active') : 'Optimizer ready'}
        </span>
      </div>

      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}><MetricLabel label="Trade Net R:R" term="net r:r" /></span>
        {traderRadar?.net_rr_ratio != null && traderRadar.net_rr_ratio > 0 ? (
          <div className={`text-lg font-mono font-bold tabular-nums ${
            traderRadar.net_rr_ratio >= 2 ? (isDark ? 'text-emerald-400' : 'text-emerald-700')
              : traderRadar.net_rr_ratio >= 1.2 ? (isDark ? 'text-amber-400' : 'text-amber-700')
                : (isDark ? 'text-rose-400' : 'text-rose-700')
          }`}>
            {traderRadar.net_rr_ratio.toFixed(2)}x
          </div>
        ) : (
          <div className={`text-xs font-mono font-semibold ${isDark ? 'text-amber-300' : 'text-amber-800'}`}>
            <MetricLabel
              label={traderRadar?.net_rr_block_reason || 'No Target'}
              term={traderRadar?.net_rr_block_reason || 'no fv'}
            />
          </div>
        )}
        <span className={`text-[10px] font-mono ${t.textMuted}`}>CSE fee-adjusted</span>
      </div>

      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}><MetricLabel label="Macro 1Y R:R" term="macro 1y r:r" /></span>
        <div className={`text-lg font-mono font-bold tabular-nums ${t.textHeading}`}>
          {macroImpact?.macro_risk_reward_ratio != null ? `${macroImpact.macro_risk_reward_ratio.toFixed(2)}x` : '—'}
        </div>
        <span className={`text-[10px] font-mono ${t.textMuted}`}>
          {macroImpact?.macro_risk_level ? `Risk: ${macroImpact.macro_risk_level}` : 'No macro band'}
        </span>
      </div>

      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}>Conviction (Inv / Trd)</span>
        <div className="pt-0.5">
          <DualConvictionBadges row={score as any} />
        </div>
        <span className={`text-[10px] font-mono ${t.textMuted}`}>
          {score.base_rating && score.base_rating !== score.rating ? `${score.base_rating} → ${score.rating}` : `Confidence: ${score.confidence}`}
        </span>
      </div>

      <div className={`${t.card} p-3 flex flex-col justify-between gap-1`}>
        <span className={t.microLabel}>Active Filing Basis</span>
        <div className={`text-xs font-mono font-bold ${t.textHeading} leading-snug`}>
          {score.report_period_used || 'Pending'}
        </div>
        <span className={`text-[10px] font-mono ${t.textMuted}`}>
          {traderRadar?.market_stage || 'Stage unavailable'}
        </span>
      </div>
    </div>
  );
}

export function ExplorerRadarAndPillars({
  score,
  tvReference,
}: {
  score: ScoreRecord | null;
  tvReference?: TvSignalReference | null;
}) {
  const t = useThemeTokens();
  const chart = getChartTheme(t.isDark ? 'dark' : 'light');
  if (!score?.pillars) return null;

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

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
      <SectionCard
        title="5-Pillar Radar"
        actions={<span className={`text-[10px] font-mono ${t.textMuted}`}>{score.symbol}</span>}
        bodyClassName="h-[270px] p-3 flex items-center justify-center"
      >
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
      </SectionCard>

      <SectionCard
        title="Pillar Breakdown Matrix"
        actions={<span className={`text-[10px] font-mono ${t.textMuted}`}>Score · Raw · Weight · Cov</span>}
        bodyClassName="p-4 space-y-3 flex flex-col justify-between"
      >
        <div className="space-y-3">
          {pillarList.map((p) => {
            const isRiskModifier = p.key === 'liquidity' || p.role === 'risk_modifier';
            const covPct = p.coverage != null ? Math.round(p.coverage * 100) : null;
            return (
              <div key={p.key} className="space-y-1">
                <div className="flex justify-between items-center gap-2 text-[11px] font-mono">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`font-bold uppercase ${t.textHeading}`}>{p.label}</span>
                    {p.total_count != null && p.total_count > 0 && (
                      <span className={`text-[10px] ${t.textMuted}`}>
                        ({p.usable_count ?? 0}/{p.total_count})
                      </span>
                    )}
                    {covPct != null && (
                      <span className={`text-[9px] ${t.textMuted}`}>cov {covPct}%</span>
                    )}
                    {isRiskModifier && (
                      <StatusBadge variant="slate" className="text-[9px]">Risk Mod</StatusBadge>
                    )}
                    {p.score === null && p.anchor_present === false && (
                      <StatusBadge variant="slate" className="text-[9px]">Anchor Missing</StatusBadge>
                    )}
                  </div>
                  <div className="shrink-0 tabular-nums">
                    <strong
                      className={
                        p.score === null
                          ? t.textMuted
                          : isRiskModifier
                            ? t.textPrimary
                            : p.score >= 65
                              ? t.isDark ? 'text-emerald-400' : 'text-emerald-700'
                              : p.score >= 45
                                ? t.isDark ? 'text-amber-400' : 'text-amber-700'
                                : t.isDark ? 'text-rose-400' : 'text-rose-700'
                      }
                    >
                      {p.score != null ? p.score.toFixed(1) : 'N/A'}
                    </strong>
                    {p.raw_score != null && p.score != null && Math.abs(p.raw_score - p.score) >= 0.1 && (
                      <span className={`ml-1 text-[9px] ${t.textMuted}`}>(raw {p.raw_score.toFixed(1)})</span>
                    )}
                    <span className={`ml-1 text-[10px] ${t.textMuted}`}>
                      {isRiskModifier
                        ? `(-${(score.drivers?.liquidity_penalty ?? 0).toFixed(1)} pt)`
                        : `(${p.effective_weight}%)`}
                    </span>
                  </div>
                </div>
                <div className={`h-2 rounded-full overflow-hidden border ${t.isDark ? 'bg-slate-800 border-slate-700' : 'bg-slate-100 border-slate-200'}`}>
                  {p.score != null && (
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
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {score.rating_note && (
          <div className={`pt-2 border-t ${t.divider} text-[10px] leading-relaxed font-mono ${t.textSecondary}`}>
            <strong className="uppercase">Rating Note:</strong> {score.rating_note}
          </div>
        )}
      </SectionCard>
    </div>
  );
}

export function ExplorerDriversAndLongitudinal({
  score,
  traderRadar,
}: {
  score: ScoreRecord | null;
  traderRadar?: TraderRadarSummary | null;
}) {
  const t = useThemeTokens();
  if (!score) return null;

  const merged = extractScoreDrivers(score as any);
  const greenFlags = score.drivers?.green_flags || [];
  const redFlags = score.drivers?.red_flags || [];
  const flags = score.flags || [];
  const overrides = score.drivers?.overrides || [];
  const playbooks = traderRadar?.playbooks || score.playbooks || [];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-stretch">
        <SectionCard
          icon={<ArrowUpRight size={14} className={t.isDark ? 'text-emerald-400' : 'text-emerald-600'} />}
          title="All Positive Score Drivers"
          badge={<StatusBadge variant="emerald">{merged.positive.length}</StatusBadge>}
          bodyClassName="p-4 space-y-2 max-h-[340px] overflow-auto"
        >
          {merged.positive.length > 0 ? (
            merged.positive.map((d, i) => (
              <div key={i} className={`pl-2.5 border-l-2 border-emerald-500/70 pb-1.5 text-xs leading-relaxed`}>
                <div className={`font-mono font-bold ${t.isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
                  + {d.label}
                </div>
                {d.detail && <p className={`text-[11px] font-mono ${t.textMuted} mt-0.5`}>{d.detail}</p>}
              </div>
            ))
          ) : (
            <p className={`text-[11px] font-mono ${t.textMuted}`}>No positive drivers recorded.</p>
          )}
        </SectionCard>

        <SectionCard
          icon={<ArrowDownRight size={14} className={t.isDark ? 'text-rose-400' : 'text-red-600'} />}
          title="All Negative Score Drivers"
          badge={<StatusBadge variant="rose">{merged.negative.length}</StatusBadge>}
          bodyClassName="p-4 space-y-2 max-h-[340px] overflow-auto"
        >
          {merged.negative.length > 0 ? (
            merged.negative.map((d, i) => (
              <div key={i} className={`pl-2.5 border-l-2 border-rose-500/70 pb-1.5 text-xs leading-relaxed`}>
                <div className={`font-mono font-bold ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>
                  − {d.label}
                </div>
                {d.detail && <p className={`text-[11px] font-mono ${t.textMuted} mt-0.5`}>{d.detail}</p>}
              </div>
            ))
          ) : (
            <p className={`text-[11px] font-mono ${t.textMuted}`}>No negative drivers recorded.</p>
          )}
        </SectionCard>
      </div>

      {(greenFlags.length > 0 || redFlags.length > 0 || flags.length > 0 || overrides.length > 0 || playbooks.length > 0) && (
        <SectionCard
          icon={<ShieldAlert size={14} className={t.isDark ? 'text-amber-400' : 'text-amber-600'} />}
          title="Flags, Playbooks & Overrides"
          bodyClassName="p-4 space-y-2.5"
        >
          {playbooks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`text-[10px] font-bold uppercase w-24 shrink-0 ${t.textMuted}`}>Playbooks</span>
              {playbooks.map((pb) => (
                <StatusBadge key={`pb-${pb}`} variant="blue">{pb}</StatusBadge>
              ))}
            </div>
          )}
          {greenFlags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`text-[10px] font-bold uppercase w-24 shrink-0 ${t.isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>Green Flags</span>
              {greenFlags.map((gf) => (
                <StatusBadge key={`gf-${gf}`} variant="emerald">+ {gf}</StatusBadge>
              ))}
            </div>
          )}
          {redFlags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`text-[10px] font-bold uppercase w-24 shrink-0 ${t.isDark ? 'text-rose-400' : 'text-rose-700'}`}>Red Flags</span>
              {redFlags.map((rf) => (
                <StatusBadge key={`rf-${rf}`} variant="red">! {rf}</StatusBadge>
              ))}
            </div>
          )}
          {flags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`text-[10px] font-bold uppercase w-24 shrink-0 ${t.textMuted}`}>System Flags</span>
              {flags.map((f) => {
                const isDanger = /illiquid|distress|negative|going concern|warning|unconfirmed|stale|trap|<\s*1\.0x/i.test(f);
                return (
                  <StatusBadge key={`fl-${f}`} variant={isDanger ? 'red' : 'slate'}>
                    {f}
                  </StatusBadge>
                );
              })}
            </div>
          )}
          {overrides.length > 0 && (
            <ul className={`pt-2 border-t ${t.divider} space-y-1 text-[11px] font-mono ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>
              {overrides.map((o, i) => (
                <li key={i}>• {o}</li>
              ))}
            </ul>
          )}
        </SectionCard>
      )}

      <QuantLongitudinalCard row={score as any} cardClass={t.card} />
    </div>
  );
}
