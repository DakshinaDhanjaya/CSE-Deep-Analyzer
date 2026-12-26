import type { TraderRadarSummary } from '../../types.js';
import { useThemeTokens } from '../../theme.js';
import { MetricLabel } from './MetricHelp.js';
import { StatusBadge } from './PagePrimitives.js';

interface TraderRadarCardProps {
  radar: TraderRadarSummary | null | undefined;
  price?: number | null;
}

export default function TraderRadarCard({ radar, price }: TraderRadarCardProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;

  if (!radar || (!radar.action_status && radar.stop_loss == null && radar.rs_rating == null)) {
    return null;
  }

  const st = radar.action_status;
  const actionVariant =
    st === 'BUY NOW (Aligned)'
      ? 'emerald'
      : st === 'ACCUMULATE (Value Dip)'
        ? 'blue'
        : st === 'WAIT FOR BREAKOUT'
          ? 'amber'
          : st === 'TRADER MOMENTUM'
            ? 'purple'
            : st === 'AVOID / EXIT'
              ? 'rose'
              : 'slate';

  const stop = radar.stop_loss;
  const target = radar.target_price;
  const cur = price ?? (radar.entry_zone_low != null && radar.entry_zone_high != null ? (radar.entry_zone_low + radar.entry_zone_high) / 2 : null);

  let markerPct = 35;
  if (stop != null && target != null && cur != null && target > stop) {
    markerPct = Math.max(5, Math.min(95, ((cur - stop) / (target - stop)) * 100));
  }

  return (
    <div className={`${t.card} p-4 space-y-3`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className={`text-xs font-bold uppercase tracking-wider ${t.heading}`}>
            Smart Money &amp; Trade Execution Plan
          </h3>
          {st && <StatusBadge variant={actionVariant}>{st}</StatusBadge>}
          {radar.market_stage && <StatusBadge variant="slate">{radar.market_stage}</StatusBadge>}
          {radar.smart_money_signal && radar.smart_money_signal !== 'Neutral' && (
            <StatusBadge variant={radar.smart_money_signal === 'Accumulation' ? 'emerald' : 'rose'}>
              {radar.smart_money_signal}
            </StatusBadge>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {(radar.playbooks ?? []).length > 0 ? (
            radar.playbooks.map((pb) => (
              <StatusBadge key={pb} variant="blue">
                {pb}
              </StatusBadge>
            ))
          ) : (
            <span className={`text-[10px] ${t.muted}`}>No playbook match</span>
          )}
        </div>
      </div>

      {radar.action_reason && (
        <div className={`text-xs ${t.muted}`}>{radar.action_reason}</div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}><MetricLabel label="RS Rating vs ASPI" term="rs rating" /></div>
          <div className={`text-sm font-bold font-mono tabular-nums ${t.heading}`}>
            {radar.rs_rating != null ? `${radar.rs_rating} / 99` : '—'}
          </div>
          <div className={`text-[10px] font-mono tabular-nums ${t.muted}`}>
            63D: {radar.rs_vs_aspi_63d_pct != null ? `${radar.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${radar.rs_vs_aspi_63d_pct.toFixed(1)}%` : '—'}
          </div>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}><MetricLabel label="10D Accum Ratio" term="10d accum" /></div>
          <div className={`text-sm font-bold font-mono tabular-nums ${t.heading}`}>
            {radar.accum_ratio_10d != null ? `${radar.accum_ratio_10d.toFixed(2)}x` : '—'}
          </div>
          <div className={`text-[10px] font-mono tabular-nums ${t.muted}`}>
            <MetricLabel label="RVOL 20D:" term="rvol 20d" /> {radar.rvol_20d != null ? `${radar.rvol_20d.toFixed(2)}x` : '—'}
          </div>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}><MetricLabel label="52W High / VCP" term="vcp" /></div>
          <div className={`text-sm font-bold font-mono tabular-nums ${t.heading}`}>
            {radar.pct_from_52w_high != null ? `${radar.pct_from_52w_high.toFixed(1)}%` : '—'}
          </div>
          <div className={`text-[10px] font-mono tabular-nums ${t.muted}`}>
            VCP: {radar.vcp_tightness != null ? radar.vcp_tightness.toFixed(2) : '—'}
          </div>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}>Entry Zone</div>
          <div className={`text-xs font-bold font-mono tabular-nums ${t.heading}`}>
            {radar.entry_zone_low != null && radar.entry_zone_high != null
              ? `${radar.entry_zone_low.toFixed(2)} – ${radar.entry_zone_high.toFixed(2)}`
              : '—'}
          </div>
          <div className={`text-[10px] font-mono ${t.muted}`}>LKR per share</div>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}>Stop-Loss / Target</div>
          <div className="text-xs font-bold font-mono tabular-nums">
            <span className={isDark ? 'text-rose-400' : 'text-rose-700'}>
              {stop != null ? stop.toFixed(2) : '—'}
            </span>
            <span className={`mx-1 ${t.muted}`}>/</span>
            <span className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>
              {target != null ? target.toFixed(2) : '—'}
            </span>
          </div>
          <div className={`text-[10px] font-mono tabular-nums ${t.muted}`}>
            Risk {radar.net_risk_pct != null ? `${radar.net_risk_pct.toFixed(1)}%` : '—'} | Up {radar.net_upside_pct != null ? `${radar.net_upside_pct.toFixed(1)}%` : '—'}
          </div>
        </div>
        <div className={`${t.subCard} p-2.5`}>
          <div className={t.microLabel}><MetricLabel label="Net R:R (fees incl.)" term="net r:r" /></div>
          <div
            className={`text-sm font-bold font-mono tabular-nums ${
              (radar.net_rr_ratio ?? 0) >= 2.0
                ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                : (radar.net_rr_ratio ?? 0) >= 1.2
                  ? isDark ? 'text-amber-400' : 'text-amber-700'
                  : isDark ? 'text-rose-400' : 'text-rose-700'
            }`}
          >
            {radar.net_rr_ratio != null && radar.net_rr_ratio > 0 ? `1 : ${radar.net_rr_ratio.toFixed(2)}` : '—'}
          </div>
          <div className={`text-[10px] font-mono ${t.muted}`}>
            {radar.net_rr_ratio != null && radar.net_rr_ratio > 0
              ? 'CSE fee-adjusted'
              : radar.net_rr_block_reason
                ? (
                  <span
                    title={radar.net_rr_block_reason}
                    className={`inline-flex items-center gap-1 mt-0.5 px-1.5 py-0.5 rounded-[var(--r-badge)] border text-[9px] font-sans font-semibold ${
                      isDark
                        ? 'border-amber-500/35 bg-amber-500/12 text-amber-300'
                        : 'border-amber-500/40 bg-amber-50 text-amber-800'
                    }`}
                  >
                    <MetricLabel label={radar.net_rr_block_reason} term={radar.net_rr_block_reason} />
                  </span>
                )
                : 'No stop/target'}
          </div>
        </div>
      </div>

      {stop != null && target != null && cur != null && (
        <div className="pt-1">
          <div className="flex items-center justify-between text-[10px] font-mono mb-1">
            <span className={isDark ? 'text-rose-400' : 'text-rose-700'}>
              Stop-Loss: Rs. {stop.toFixed(2)}
            </span>
            <span className={`font-bold ${t.heading}`}>
              Entry / Current: Rs. {cur.toFixed(2)}
            </span>
            <span className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>
              Target: Rs. {target.toFixed(2)}
            </span>
          </div>
          <div className={`relative h-2.5 rounded-full overflow-hidden ${isDark ? 'bg-slate-800' : 'bg-slate-200'}`}>
            <div
              className="absolute inset-y-0 left-0 bg-gradient-to-r from-rose-500 via-amber-400 to-emerald-500 opacity-75"
              style={{ width: '100%' }}
            />
            <div
              className={`absolute top-0 bottom-0 w-1.5 -ml-0.5 rounded-full ${isDark ? 'bg-white' : 'bg-slate-900'}`}
              style={{ left: `${markerPct}%` }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
