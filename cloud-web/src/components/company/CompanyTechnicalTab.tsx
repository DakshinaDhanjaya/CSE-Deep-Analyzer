import { Activity, BarChart3, TrendingUp } from 'lucide-react';
import { formatCompactLkrSmart } from '../../lib/metricGlossary.ts';
import { fmtNum, fmtSigned } from '../../lib/format.ts';
import { extractQuantInsights, fmtDecPct, fmtMult, fmtPct } from '../../lib/quantInsights.ts';
import type { ComputedRatio, MergedFundamental, PriceDaily, ScoreRow, TechnicalSignalLatest } from '../../types.ts';
import TradingViewChart from '../TradingViewChart.tsx';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.tsx';

interface CompanyTechnicalTabProps {
  symbol: string;
  score: ScoreRow | null;
  signal: TechnicalSignalLatest | null;
  ratio: ComputedRatio | null;
  merged: MergedFundamental | null;
  prices: PriceDaily[];
  avgDailyTurnover: number | null;
}

function distPct(price: number | null, ref: number | null | undefined): string {
  if (price == null || ref == null || !Number.isFinite(price) || !Number.isFinite(ref) || ref <= 0) return '—';
  return `${fmtSigned(((price - ref) / ref) * 100, 1, '%')}`;
}

export default function CompanyTechnicalTab({
  symbol,
  score,
  signal,
  ratio,
  merged,
  prices,
  avgDailyTurnover,
}: CompanyTechnicalTabProps) {
  const q = extractQuantInsights(score as any);
  const price = ratio?.latest_price ?? signal?.close ?? merged?.cse_close ?? merged?.tv_close ?? null;
  const week52High = ratio?.week_52_high ?? merged?.week_52_high ?? null;
  const week52Low = ratio?.week_52_low ?? merged?.week_52_low ?? null;
  const sma50 = (signal as any)?.sma_50 ?? null;
  const sma200 = (signal as any)?.sma_200 ?? null;
  const aboveRef = sma200 ?? signal?.ema_200 ?? null;
  const aboveLbl = sma200 != null ? 'SMA200' : 'EMA200';
  const isAboveLong = price != null && aboveRef != null && aboveRef > 0 ? price >= aboveRef : null;
  const rsiNum = signal?.rsi_14 ?? null;
  const rsiStatus = rsiNum == null ? null : rsiNum >= 70 ? 'Overbought' : rsiNum <= 30 ? 'Oversold' : 'Neutral';
  const tovFmt = formatCompactLkrSmart(avgDailyTurnover);
  const daysTradedPct = q.zeroVolRatio60d != null ? (1 - q.zeroVolRatio60d) * 100 : null;
  const atrPct = signal?.atr_14 != null && price != null && price > 0 ? (signal.atr_14 / price) * 100 : null;

  const kv = (label: string, val: string, opt?: { term?: string; sub?: string; tone?: string; title?: string }) => (
    <div key={label} title={opt?.title} className="glass-sub p-2.5 flex flex-col gap-0.5">
      <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
        {opt?.term ? <MetricLabel label={label} term={opt.term} /> : label}
      </span>
      <strong className={`text-xs font-mono tabular-nums ${opt?.tone || 'text-[var(--text-primary)]'}`}>{val}</strong>
      {opt?.sub && <span className="text-[10px] font-mono tabular-nums text-[var(--text-muted)]">{opt.sub}</span>}
    </div>
  );

  return (
    <div className="space-y-4">
      <TradingViewChart
        symbol={symbol}
        tvTicker={merged?.tv_ticker}
        prices={prices}
        entryLow={score?.entry_zone_low}
        entryHigh={score?.entry_zone_high}
        stopLoss={score?.stop_loss}
        targetPrice={score?.target_price}
        fairValue={score?.fair_value}
      />

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-stretch">
        <SectionCard
          icon={<TrendingUp size={14} className="text-sky-500" />}
          title="Trend & Moving Averages"
          badge={
            <div className="flex flex-wrap gap-1">
              {isAboveLong != null && (
                <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold uppercase ${
                  isAboveLong
                    ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                    : 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                }`}>
                  {isAboveLong ? `Above ${aboveLbl}` : `Below ${aboveLbl}`}
                </span>
              )}
              {score?.market_stage && (
                <span className="px-1.5 py-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[9px] font-semibold">
                  {score.market_stage}
                </span>
              )}
            </div>
          }
          bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
        >
          {kv('EMA 9 / 21', `${fmtNum(signal?.ema_9)} / ${fmtNum(signal?.ema_21)}`, { sub: 'Short-term trend' })}
          {kv('EMA 50 / 200', `${fmtNum(signal?.ema_50)} / ${fmtNum(signal?.ema_200)}`, {
            sub: `vs50: ${distPct(price, signal?.ema_50)} · vs200: ${distPct(price, signal?.ema_200)}`,
          })}
          {kv('SMA 50 / 200', `${fmtNum(sma50)} / ${fmtNum(sma200)}`, {
            sub: sma50 != null || sma200 != null ? `vs50: ${distPct(price, sma50)} · vs200: ${distPct(price, sma200)}` : 'Not reported',
          })}
          {kv('Market Stage', score?.market_stage || 'Not reported', { term: 'stage 1–4', sub: 'Trend cycle' })}
          {kv('52W High / Dist', week52High != null ? `Rs. ${fmtNum(week52High)}` : 'Not reported', {
            sub: score?.pct_from_52w_high != null ? `From high: ${score.pct_from_52w_high.toFixed(1)}%` : distPct(price, week52High),
          })}
          {kv('52W Low / Dist', week52Low != null ? `Rs. ${fmtNum(week52Low)}` : 'Not reported', { sub: distPct(price, week52Low) })}
        </SectionCard>

        <SectionCard
          icon={<Activity size={14} className="text-purple-500" />}
          title="Momentum & Volatility"
          badge={
            rsiStatus && (
              <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold uppercase ${
                rsiStatus === 'Overbought'
                  ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                  : rsiStatus === 'Oversold'
                    ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                    : 'border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300'
              }`}>
                RSI {rsiStatus}
              </span>
            )
          }
          bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
        >
          {kv('RSI (14)', fmtNum(signal?.rsi_14, 1), {
            sub: rsiStatus ? `${rsiStatus} (30–70 normal)` : 'Not reported',
            tone: rsiStatus === 'Overbought' ? 'text-rose-500' : rsiStatus === 'Oversold' ? 'text-emerald-500' : undefined,
          })}
          {kv('MACD / Signal', `${fmtNum(signal?.macd)} / ${fmtNum(signal?.macd_signal)}`, { sub: `Hist: ${fmtSigned(signal?.macd_hist, 3)}` })}
          {kv('ATR (14)', fmtNum(signal?.atr_14), { sub: atrPct != null ? `${atrPct.toFixed(2)}% of price` : 'Daily range' })}
          {kv('Bollinger (L / M / U)', `${fmtNum(signal?.bb_lower)} / ${fmtNum(signal?.bb_mid)}`, { sub: `Upper: ${fmtNum(signal?.bb_upper)}` })}
          {kv('RS Rating / 63D', score?.rs_rating != null ? `${score.rs_rating} / 99` : '—', {
            term: 'rs rating',
            sub: score?.rs_vs_aspi_63d_pct != null ? `vs ASPI: ${fmtSigned(score.rs_vs_aspi_63d_pct, 1, '%')}` : undefined,
          })}
          {kv('VCP Tightness', fmtNum(score?.vcp_tightness, 2), { term: 'vcp', sub: 'Lower = coiled' })}
          {kv('Annualized IVOL', fmtDecPct(q.ivolAnnualized, 1), { term: 'ivol', sub: 'Stock-specific vol' })}
          {kv('252D Max Drawdown', fmtPct(q.maxDrawdown252d, 1), {
            term: 'mdd (252d)',
            sub: 'Peak-to-trough 1Y',
            tone: q.maxDrawdown252d != null && q.maxDrawdown252d >= 50 ? 'text-rose-500' : undefined,
          })}
        </SectionCard>

        <SectionCard
          icon={<BarChart3 size={14} className="text-emerald-500" />}
          title="Volume, Liquidity & Smart Money"
          badge={
            score?.smart_money_signal && (
              <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold uppercase ${
                score.smart_money_signal === 'Accumulation'
                  ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : score.smart_money_signal === 'Distribution'
                    ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                    : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
              }`}>
                {score.smart_money_signal}
              </span>
            )
          }
          bodyClassName="p-3.5 grid grid-cols-2 gap-2.5"
        >
          {kv('Avg Daily Turnover', tovFmt.short, { term: 'avg tov', sub: 'Liquidity basis', title: tovFmt.exact })}
          {kv('Days Traded (60D)', daysTradedPct != null ? `${daysTradedPct.toFixed(1)}%` : '—', {
            term: 'days traded',
            sub: q.zeroVolRatio60d != null ? `Inactive: ${fmtDecPct(q.zeroVolRatio60d, 1)}` : undefined,
            tone: q.zeroVolRatio60d != null && q.zeroVolRatio60d > 0.35 ? 'text-rose-500' : undefined,
          })}
          {kv('RVOL (20D)', fmtMult(score?.rvol_20d ?? null, 2), { term: 'rvol 20d', sub: 'vs 20D avg volume' })}
          {kv('10D Flow Ratio', score?.accum_ratio_10d != null ? `${score.accum_ratio_10d.toFixed(2)}x` : '—', {
            term: '10d accum',
            sub: score?.smart_money_signal || 'No signal',
            tone: score?.smart_money_signal === 'Accumulation' ? 'text-emerald-500' : score?.smart_money_signal === 'Distribution' ? 'text-rose-500' : undefined,
          })}
          {kv('OBV', signal?.obv != null ? Math.round(signal.obv).toLocaleString() : '—', { sub: 'On-balance volume' })}
          {kv('Impact Cost (60D)', q.amihudIlliq60d != null ? q.amihudIlliq60d.toFixed(4) : '—', { term: 'amihud illiq', sub: 'Lower = deeper book' })}
        </SectionCard>
      </div>
    </div>
  );
}
