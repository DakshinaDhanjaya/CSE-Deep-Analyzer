import { Activity, BarChart3, TrendingUp } from 'lucide-react';
import { formatExactLkr } from '../../lib/metricGlossary.js';
import { extractQuantInsights, fmtDecPct, fmtMult, fmtPct } from '../../lib/quantInsights.js';
import { useThemeTokens } from '../../theme.js';
import type { ScoreRecord, TechConfluence, TraderRadarSummary } from '../../types.js';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.js';
import { StatusBadge } from '../ui/PagePrimitives.js';

interface ExplorerTechnicalMatrixProps {
  techSignals: Record<string, any> | null;
  techConfluence: TechConfluence | null;
  traderRadar: TraderRadarSummary | null;
  score: ScoreRecord | null;
  tvFundamentals: Record<string, any> | null;
  price: number | null | undefined;
}

function fmtNum(v: any, digits = 2): string {
  const n = Number(v);
  if (v == null || v === '' || !Number.isFinite(n)) return '—';
  return n.toFixed(digits);
}

function fmtPctDist(price: number | null | undefined, ref: any): string {
  const p = Number(price);
  const r = Number(ref);
  if (price == null || ref == null || !Number.isFinite(p) || !Number.isFinite(r) || r <= 0) return 'Not available';
  const pct = ((p - r) / r) * 100;
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%`;
}

function fmtCompactLkr(v: any): { short: string; exact?: string } {
  const n = Number(v);
  if (v == null || !Number.isFinite(n)) return { short: 'Not reported' };
  const exact = formatExactLkr(n);
  if (Math.abs(n) >= 1e9) return { short: `Rs. ${(n / 1e9).toFixed(2)}B`, exact };
  if (Math.abs(n) >= 1e6) return { short: `Rs. ${(n / 1e6).toFixed(2)}M`, exact };
  if (Math.abs(n) >= 1e3) return { short: `Rs. ${(n / 1e3).toFixed(0)}K`, exact };
  return { short: `Rs. ${n.toFixed(0)}`, exact };
}

export default function ExplorerTechnicalMatrix({
  techSignals,
  techConfluence,
  traderRadar,
  score,
  tvFundamentals,
  price,
}: ExplorerTechnicalMatrixProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const q = extractQuantInsights(score as any);
  const drvMetrics = (score?.drivers?.metrics || {}) as Record<string, any>;
  const liqMetrics = (score?.pillars?.liquidity?.metrics || {}) as Record<string, any>;

  const week52High = tvFundamentals?.week_52_high ?? drvMetrics.week_52_high ?? null;
  const week52Low = tvFundamentals?.week_52_low ?? drvMetrics.week_52_low ?? null;
  const avgTurnover =
    liqMetrics.avg_daily_turnover ??
    drvMetrics.avg_daily_turnover ??
    score?.drivers?.avg_daily_turnover ??
    null;
  const tovFmt = fmtCompactLkr(avgTurnover);
  const daysTradedPct = q.zeroVolRatio60d != null ? (1 - q.zeroVolRatio60d) * 100 : null;
  const atrPct =
    techConfluence?.tech_breakdown?.atr_pct != null
      ? Number(techConfluence.tech_breakdown.atr_pct)
      : techSignals?.atr_14 != null && price != null && price > 0
        ? (Number(techSignals.atr_14) / price) * 100
        : null;

  const sma50 = techSignals?.sma_50 ?? drvMetrics.sma_50 ?? null;
  const sma200 = techSignals?.sma_200 ?? drvMetrics.sma_200 ?? null;
  const ema200 = techSignals?.ema_200 ?? null;
  const rsiNum = techSignals?.rsi_14 != null ? Number(techSignals.rsi_14) : null;
  const aboveRef = sma200 ?? ema200;
  const aboveLabel = sma200 != null ? 'SMA200' : 'EMA200';
  const isAboveLong = price != null && aboveRef != null && Number(aboveRef) > 0 ? price >= Number(aboveRef) : null;

  const rsiStatus =
    rsiNum == null ? null : rsiNum >= 70 ? 'Overbought' : rsiNum <= 30 ? 'Oversold' : 'Neutral';

  const kv = (
    label: string,
    value: string,
    options?: { term?: string; sub?: string; tone?: string; title?: string }
  ) => (
    <div key={label} title={options?.title} className={`${t.subCard} p-2.5 flex flex-col gap-0.5`}>
      <span className={`text-[10px] uppercase tracking-wider ${t.textMuted}`}>
        {options?.term ? <MetricLabel label={label} term={options.term} /> : label}
      </span>
      <strong className={`text-xs font-mono tabular-nums ${options?.tone || t.textPrimary}`}>{value}</strong>
      {options?.sub && <span className={`text-[10px] font-mono tabular-nums ${t.textMuted}`}>{options.sub}</span>}
    </div>
  );

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-stretch">
      <SectionCard
        icon={<TrendingUp size={14} className={isDark ? 'text-blue-400' : 'text-blue-600'} />}
        title="Trend & Moving Averages"
        badge={
          <div className="flex flex-wrap items-center gap-1">
            {isAboveLong != null && (
              <StatusBadge variant={isAboveLong ? 'emerald' : 'rose'} className="text-[9px]">
                {isAboveLong ? `Above ${aboveLabel}` : `Below ${aboveLabel}`}
              </StatusBadge>
            )}
            {traderRadar?.market_stage && (
              <StatusBadge
                variant={
                  traderRadar.market_stage.includes('Stage 2')
                    ? 'emerald'
                    : traderRadar.market_stage.includes('Stage 4')
                      ? 'rose'
                      : 'slate'
                }
                className="text-[9px]"
              >
                {traderRadar.market_stage}
              </StatusBadge>
            )}
          </div>
        }
        bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
      >
        {kv('EMA 9 / 21', `${fmtNum(techSignals?.ema_9)} / ${fmtNum(techSignals?.ema_21)}`, {
          sub: 'Short-term trend pair',
        })}
        {kv('EMA 50 / 200', `${fmtNum(techSignals?.ema_50)} / ${fmtNum(techSignals?.ema_200)}`, {
          sub: `vs50: ${fmtPctDist(price, techSignals?.ema_50)} · vs200: ${fmtPctDist(price, techSignals?.ema_200)}`,
        })}
        {kv('SMA 50 / 200', `${fmtNum(sma50)} / ${fmtNum(sma200)}`, {
          sub: sma50 != null || sma200 != null ? `vs50: ${fmtPctDist(price, sma50)} · vs200: ${fmtPctDist(price, sma200)}` : 'Not stored in DB',
        })}
        {kv('Market Stage', traderRadar?.market_stage || 'Unavailable', {
          term: 'stage 1–4',
          sub: 'Weinstein trend cycle',
        })}
        {kv('52W High / Dist %', week52High != null ? `Rs. ${fmtNum(week52High)}` : 'Not reported', {
          sub: traderRadar?.pct_from_52w_high != null ? `From high: ${traderRadar.pct_from_52w_high.toFixed(1)}%` : fmtPctDist(price, week52High),
        })}
        {kv('52W Low / Dist %', week52Low != null ? `Rs. ${fmtNum(week52Low)}` : 'Not reported', {
          sub: fmtPctDist(price, week52Low),
        })}
      </SectionCard>

      <SectionCard
        icon={<Activity size={14} className={isDark ? 'text-purple-400' : 'text-purple-600'} />}
        title="Momentum & Volatility"
        badge={
          rsiStatus && (
            <StatusBadge variant={rsiStatus === 'Overbought' ? 'rose' : rsiStatus === 'Oversold' ? 'emerald' : 'amber'} className="text-[9px]">
              RSI {rsiStatus}
            </StatusBadge>
          )
        }
        bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
      >
        {kv('RSI (14)', fmtNum(techSignals?.rsi_14), {
          sub: rsiStatus ? `${rsiStatus} (30–70 normal)` : 'No RSI stored',
          tone: rsiStatus === 'Overbought' ? (isDark ? 'text-rose-400' : 'text-rose-700') : rsiStatus === 'Oversold' ? (isDark ? 'text-emerald-400' : 'text-emerald-700') : undefined,
        })}
        {kv('MACD / Signal', `${fmtNum(techSignals?.macd)} / ${fmtNum(techSignals?.macd_signal)}`, {
          sub: `Hist: ${fmtNum(techSignals?.macd_hist ?? techConfluence?.tech_breakdown?.macd_hist, 3)}`,
        })}
        {kv('ATR (14)', fmtNum(techSignals?.atr_14), {
          sub: atrPct != null ? `${atrPct.toFixed(2)}% of price` : 'Volatility band',
        })}
        {kv('Bollinger (L / M / U)', `${fmtNum(techSignals?.bb_lower)} / ${fmtNum(techSignals?.bb_mid)}`, {
          sub: `Upper: ${fmtNum(techSignals?.bb_upper)}`,
        })}
        {kv('RS Rating / 63D', traderRadar?.rs_rating != null ? `${traderRadar.rs_rating} / 99` : '—', {
          term: 'rs rating',
          sub: traderRadar?.rs_vs_aspi_63d_pct != null ? `vs ASPI: ${traderRadar.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${traderRadar.rs_vs_aspi_63d_pct.toFixed(1)}%` : undefined,
        })}
        {kv('VCP Tightness', traderRadar?.vcp_tightness != null ? traderRadar.vcp_tightness.toFixed(2) : '—', {
          term: 'vcp',
          sub: 'Lower = coiled base',
        })}
        {kv('Annualized IVOL', fmtDecPct(q.ivolAnnualized, 1), {
          term: 'ivol',
          sub: 'Stock-specific vol',
        })}
        {kv('252D Max Drawdown', fmtPct(q.maxDrawdown252d, 1), {
          term: 'mdd (252d)',
          sub: q.maxDrawdown252d != null && q.maxDrawdown252d >= 75 ? 'Blocks Optimizer' : 'Peak-to-trough 1Y',
          tone: q.maxDrawdown252d != null && q.maxDrawdown252d >= 50 ? (isDark ? 'text-rose-400' : 'text-rose-700') : undefined,
        })}
      </SectionCard>

      <SectionCard
        icon={<BarChart3 size={14} className={isDark ? 'text-emerald-400' : 'text-emerald-600'} />}
        title="Volume, Liquidity & Smart Money"
        badge={
          traderRadar?.smart_money_signal && (
            <StatusBadge
              variant={
                traderRadar.smart_money_signal === 'Accumulation'
                  ? 'emerald'
                  : traderRadar.smart_money_signal === 'Distribution'
                    ? 'rose'
                    : 'slate'
              }
              className="text-[9px]"
            >
              {traderRadar.smart_money_signal}
            </StatusBadge>
          )
        }
        bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
      >
        {kv('Avg Daily TOV', tovFmt.short, {
          term: 'avg tov',
          sub: 'CSE liquidity basis',
          title: tovFmt.exact,
        })}
        {kv('Days Traded (60D)', daysTradedPct != null ? `${daysTradedPct.toFixed(1)}%` : '—', {
          term: 'days traded',
          sub: q.zeroVolRatio60d != null ? `Zero-vol: ${fmtDecPct(q.zeroVolRatio60d, 1)}` : undefined,
          tone: q.zeroVolRatio60d != null && q.zeroVolRatio60d > 0.35 ? (isDark ? 'text-rose-400' : 'text-rose-700') : undefined,
        })}
        {kv('RVOL (20D)', fmtMult(traderRadar?.rvol_20d ?? null, 2), {
          term: 'rvol 20d',
          sub: 'Vol vs 20D average',
        })}
        {kv('10D Accum Ratio', traderRadar?.accum_ratio_10d != null ? `${traderRadar.accum_ratio_10d.toFixed(2)}x` : '—', {
          term: '10d accum',
          sub: traderRadar?.smart_money_signal || 'No signal',
          tone: traderRadar?.smart_money_signal === 'Accumulation' ? (isDark ? 'text-emerald-400' : 'text-emerald-700') : traderRadar?.smart_money_signal === 'Distribution' ? (isDark ? 'text-rose-400' : 'text-rose-700') : undefined,
        })}
        {kv('OBV', techSignals?.obv != null ? Number(techSignals.obv).toLocaleString('en-US', { maximumFractionDigits: 0 }) : '—', {
          sub: 'On-balance volume',
        })}
        {kv('Amihud ILLIQ (60D)', q.amihudIlliq60d != null ? q.amihudIlliq60d.toFixed(4) : '—', {
          term: 'amihud illiq',
          sub: 'Price impact / LKR',
        })}
      </SectionCard>
    </div>
  );
}
