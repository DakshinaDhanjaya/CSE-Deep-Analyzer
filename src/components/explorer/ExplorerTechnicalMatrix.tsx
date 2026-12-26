import { extractQuantInsights, fmtDecPct, fmtMult, fmtPct } from '../../lib/quantInsights.js';
import { useThemeTokens } from '../../theme.js';
import type { ScoreRecord, TechConfluence, TraderRadarSummary } from '../../types.js';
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
  if (price == null || ref == null || !Number.isFinite(p) || !Number.isFinite(r) || r <= 0) return '—';
  const pct = ((p - r) / r) * 100;
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%`;
}

function fmtCompactLkr(v: any): string {
  const n = Number(v);
  if (v == null || !Number.isFinite(n)) return '—';
  if (Math.abs(n) >= 1e9) return `Rs. ${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `Rs. ${(n / 1e6).toFixed(2)}M`;
  if (Math.abs(n) >= 1e3) return `Rs. ${(n / 1e3).toFixed(0)}K`;
  return `Rs. ${n.toFixed(0)}`;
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
  const daysTradedPct =
    q.zeroVolRatio60d != null ? (1 - q.zeroVolRatio60d) * 100 : null;
  const atrPct =
    techConfluence?.tech_breakdown?.atr_pct != null
      ? Number(techConfluence.tech_breakdown.atr_pct)
      : techSignals?.atr_14 != null && price != null && price > 0
        ? (Number(techSignals.atr_14) / price) * 100
        : null;

  const sma50 = techSignals?.sma_50 ?? drvMetrics.sma_50 ?? null;
  const sma200 = techSignals?.sma_200 ?? drvMetrics.sma_200 ?? null;

  const kv = (label: string, value: string, sub?: string, tone?: string) => (
    <div key={label} className={`${t.subCard} p-2.5 flex flex-col gap-0.5`}>
      <span className={`text-[10px] uppercase tracking-wider ${t.textMuted}`}>{label}</span>
      <strong className={`text-xs font-mono tabular-nums ${tone || t.textPrimary}`}>{value}</strong>
      {sub && <span className={`text-[10px] font-mono ${t.textMuted}`}>{sub}</span>}
    </div>
  );

  return (
    <div className="space-y-4">
      <div className={`${t.subCard} p-3.5 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className={`text-[11px] font-bold uppercase tracking-wider ${t.textHeading}`}>
            Trend, Momentum &amp; Volatility Matrix
          </h3>
          {traderRadar?.market_stage && (
            <StatusBadge variant={traderRadar.market_stage.includes('Stage 2') ? 'emerald' : traderRadar.market_stage.includes('Stage 4') ? 'rose' : 'slate'}>
              {traderRadar.market_stage}
            </StatusBadge>
          )}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
          {kv('EMA 9 / 21', `${fmtNum(techSignals?.ema_9)} / ${fmtNum(techSignals?.ema_21)}`)}
          {kv(
            'EMA 50 / 200',
            `${fmtNum(techSignals?.ema_50)} / ${fmtNum(techSignals?.ema_200)}`,
            `vs 50: ${fmtPctDist(price, techSignals?.ema_50)} | 200: ${fmtPctDist(price, techSignals?.ema_200)}`
          )}
          {kv(
            'SMA 50 / 200',
            `${fmtNum(sma50)} / ${fmtNum(sma200)}`,
            sma50 != null || sma200 != null
              ? `vs 50: ${fmtPctDist(price, sma50)} | 200: ${fmtPctDist(price, sma200)}`
              : 'Not stored in DB'
          )}
          {kv(
            'RSI (14)',
            fmtNum(techSignals?.rsi_14),
            techSignals?.rsi_14 != null
              ? Number(techSignals.rsi_14) >= 70
                ? 'Overbought'
                : Number(techSignals.rsi_14) <= 30
                  ? 'Oversold'
                  : 'Neutral zone'
              : undefined,
            techSignals?.rsi_14 != null
              ? Number(techSignals.rsi_14) >= 70
                ? t.isDark ? 'text-rose-400' : 'text-rose-700'
                : Number(techSignals.rsi_14) <= 30
                  ? t.isDark ? 'text-emerald-400' : 'text-emerald-700'
                  : undefined
              : undefined
          )}
          {kv(
            'MACD / Signal / Hist',
            `${fmtNum(techSignals?.macd)} / ${fmtNum(techSignals?.macd_signal)}`,
            `Hist: ${fmtNum(techSignals?.macd_hist ?? techConfluence?.tech_breakdown?.macd_hist, 3)}`
          )}
          {kv(
            'ATR (14) / %',
            fmtNum(techSignals?.atr_14),
            atrPct != null ? `${atrPct.toFixed(2)}% of price` : undefined
          )}
          {kv(
            'Bollinger (L / M / U)',
            `${fmtNum(techSignals?.bb_lower)} / ${fmtNum(techSignals?.bb_mid)}`,
            `Upper: ${fmtNum(techSignals?.bb_upper)}`
          )}
          {kv(
            'OBV',
            techSignals?.obv != null ? Number(techSignals.obv).toLocaleString('en-US', { maximumFractionDigits: 0 }) : '—'
          )}
          {kv(
            'RS Rating / 63D',
            traderRadar?.rs_rating != null ? `${traderRadar.rs_rating} / 99` : '—',
            traderRadar?.rs_vs_aspi_63d_pct != null
              ? `vs ASPI: ${traderRadar.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${traderRadar.rs_vs_aspi_63d_pct.toFixed(1)}%`
              : undefined
          )}
          {kv(
            'Annualized IVOL',
            fmtDecPct(q.ivolAnnualized, 1),
            'Idiosyncratic volatility'
          )}
          {kv(
            '252D Max Drawdown',
            fmtPct(q.maxDrawdown252d, 1),
            undefined,
            q.maxDrawdown252d != null && q.maxDrawdown252d >= 50
              ? t.isDark ? 'text-rose-400' : 'text-rose-700'
              : undefined
          )}
          {kv(
            'VCP Tightness',
            traderRadar?.vcp_tightness != null ? traderRadar.vcp_tightness.toFixed(2) : '—',
            'Lower = tighter contraction'
          )}
        </div>
      </div>

      <div className={`${t.subCard} p-3.5 space-y-3`}>
        <h3 className={`text-[11px] font-bold uppercase tracking-wider ${t.textHeading}`}>
          52-Week Structure, Liquidity &amp; Smart Money Flow
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
          {kv(
            '52W High / Dist %',
            week52High != null ? `Rs. ${fmtNum(week52High)}` : '—',
            traderRadar?.pct_from_52w_high != null
              ? `From high: ${traderRadar.pct_from_52w_high.toFixed(1)}%`
              : fmtPctDist(price, week52High)
          )}
          {kv(
            '52W Low / Dist %',
            week52Low != null ? `Rs. ${fmtNum(week52Low)}` : '—',
            fmtPctDist(price, week52Low)
          )}
          {kv(
            'Avg Daily Turnover',
            fmtCompactLkr(avgTurnover),
            'CSE liquidity basis'
          )}
          {kv(
            'Days Traded (60D)',
            daysTradedPct != null ? `${daysTradedPct.toFixed(1)}%` : '—',
            q.zeroVolRatio60d != null ? `Zero-vol: ${fmtDecPct(q.zeroVolRatio60d, 1)}` : undefined,
            q.zeroVolRatio60d != null && q.zeroVolRatio60d > 0.35
              ? t.isDark ? 'text-rose-400' : 'text-rose-700'
              : undefined
          )}
          {kv(
            'RVOL (20D)',
            fmtMult(traderRadar?.rvol_20d ?? null, 2),
            'Relative 20D volume'
          )}
          {kv(
            '10D Smart Money Flow',
            traderRadar?.smart_money_signal || '—',
            traderRadar?.accum_ratio_10d != null ? `Accum: ${traderRadar.accum_ratio_10d.toFixed(2)}x` : undefined,
            traderRadar?.smart_money_signal === 'Accumulation'
              ? t.isDark ? 'text-emerald-400' : 'text-emerald-700'
              : traderRadar?.smart_money_signal === 'Distribution'
                ? t.isDark ? 'text-rose-400' : 'text-rose-700'
                : undefined
          )}
        </div>
        {q.amihudIlliq60d != null && (
          <div className={`text-[10px] font-mono ${t.textMuted}`}>
            Amihud ILLIQ (60D): <strong className={t.textPrimary}>{q.amihudIlliq60d.toFixed(4)}</strong>
          </div>
        )}
      </div>
    </div>
  );
}
