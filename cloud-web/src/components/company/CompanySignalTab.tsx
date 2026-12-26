import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { actionBadgeClass, fmtNum, fmtSigned, humanizeSnakeCase, stageBadgeClass } from '../../lib/format.ts';
import { extractQuantInsights, fmtMult } from '../../lib/quantInsights.ts';
import type { ScoreRow } from '../../types.ts';
import { DetailSection, MetricLabel, SectionCard } from '../ui/MetricHelp.tsx';

interface CompanySignalTabProps {
  score: ScoreRow | null;
  curPrice: number | null;
  netRrBlockReason: string;
}

const PILLAR_TITLES: Record<string, string> = {
  valuation: 'Valuation',
  quality: 'Quality',
  growth: 'Growth',
  momentum: 'Momentum',
  liquidity: 'Liquidity & Risk',
};

export default function CompanySignalTab({
  score,
  curPrice,
  netRrBlockReason,
}: CompanySignalTabProps) {
  const [filterText, setFilterText] = useState('');
  const [activeGroup, setActiveGroup] = useState<string>('ALL');

  const q = extractQuantInsights(score as any);
  const metrics = ((score?.drivers_json?.metrics || {}) as Record<string, number | string | null>);
  const numM = (k: string): number | null => {
    const v = metrics[k];
    if (v == null || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const flags = Array.isArray(score?.flags_json) ? score.flags_json : [];
  const isIlliquid = flags.includes('Illiquid');
  const altmanZ = numM('altman_z2') ?? numM('altman_z_prime') ?? numM('altman_z');
  const piotroskiF = numM('piotroski_f');
  const liqPen = numM('liquidity_penalty');
  const playbooks = Array.isArray(score?.playbooks_json) ? score.playbooks_json : [];

  const shields: Array<{ label: string; term: string; val: string; status: 'PASS' | 'WARN' | 'FAIL' | 'N/A' }> = [
    {
      label: 'Beneish M-Score',
      term: 'beneish m-score',
      val: q.beneishM5 != null ? q.beneishM5.toFixed(2) : q.beneishFlag ? 'Flagged' : 'Clear',
      status: q.beneishFlag ? 'FAIL' : q.beneishM5 != null ? 'PASS' : 'N/A',
    },
    {
      label: "Altman Z''",
      term: "altman z''",
      val: altmanZ != null ? altmanZ.toFixed(2) : 'Bank / N/A',
      status: altmanZ == null ? 'N/A' : altmanZ < 1.1 ? 'FAIL' : altmanZ < 2.6 ? 'WARN' : 'PASS',
    },
    {
      label: 'Piotroski F-Score',
      term: 'piotroski f-score',
      val: piotroskiF != null ? `${Math.round(piotroskiF)} / 9` : 'N/A',
      status: piotroskiF == null ? 'N/A' : piotroskiF <= 3 ? 'FAIL' : piotroskiF <= 6 ? 'WARN' : 'PASS',
    },
    {
      label: 'Cash Conversion',
      term: '5y cash conv',
      val: q.ccr5yCum != null ? fmtMult(q.ccr5yCum, 2) : 'N/A',
      status: q.ccr5yCum == null ? 'N/A' : q.ccr5yCum < 0.6 ? 'FAIL' : q.ccr5yCum < 0.85 ? 'WARN' : 'PASS',
    },
    {
      label: 'Value Trap Check',
      term: 'value trap',
      val: q.valueTrapFlag ? 'Flagged' : 'Clear',
      status: q.valueTrapFlag ? 'FAIL' : 'PASS',
    },
    {
      label: 'Filing Freshness',
      term: 'stale >18m',
      val: q.severelyStale ? 'Outdated' : 'Current',
      status: q.severelyStale ? 'FAIL' : 'PASS',
    },
    {
      label: 'Quarterly Trend',
      term: 'q-drop',
      val: q.quarterlyDeterioration ? 'Softening' : 'Steady',
      status: q.quarterlyDeterioration ? 'WARN' : 'PASS',
    },
    {
      label: 'Market Liquidity',
      term: 'avg tov',
      val: isIlliquid ? 'Illiquid' : q.zeroVolRatio60d != null ? `${((1 - q.zeroVolRatio60d) * 100).toFixed(0)}% days` : 'Liquid',
      status: isIlliquid || (q.zeroVolRatio60d != null && q.zeroVolRatio60d > 0.35) ? 'FAIL' : (liqPen != null && liqPen >= 4) ? 'WARN' : 'PASS',
    },
  ];

  const badgeCls = (st: 'PASS' | 'WARN' | 'FAIL' | 'N/A') => {
    if (st === 'PASS') return 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35';
    if (st === 'WARN') return 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/35';
    if (st === 'FAIL') return 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/35';
    return 'bg-slate-500/15 text-[var(--text-muted)] border-[var(--border-subtle)]';
  };

  // Friendly metric breakdown grouped by pillar
  const groups: Record<string, Array<[string, string]>> = {
    valuation: [
      ['P/E Ratio', numM('pe') != null ? `${numM('pe')!.toFixed(2)}x` : '—'],
      ['P/B Ratio', numM('pb') != null ? `${numM('pb')!.toFixed(2)}x` : '—'],
      ['Parent P/B', numM('parent_pb') != null ? `${numM('parent_pb')!.toFixed(2)}x` : '—'],
      ['EV / EBIT', numM('ev_ebit') != null ? `${numM('ev_ebit')!.toFixed(1)}x` : '—'],
      ['EV / EBITDA', numM('ev_ebitda') != null ? `${numM('ev_ebitda')!.toFixed(1)}x` : '—'],
      ['FCF Yield', numM('fcf_yield') != null ? `${numM('fcf_yield')!.toFixed(1)}%` : '—'],
      ['Dividend Yield', numM('dividend_yield') != null ? `${numM('dividend_yield')!.toFixed(2)}%` : '—'],
      ['Bank Justified P/B', q.bankJustifiedPb != null ? `${q.bankJustifiedPb.toFixed(2)}x` : '—'],
    ],
    quality: [
      ['ROE', numM('roe') != null ? `${numM('roe')!.toFixed(1)}%` : '—'],
      ['ROIC', numM('roic') != null ? `${numM('roic')!.toFixed(1)}%` : '—'],
      ['ROCE', numM('roce') != null ? `${numM('roce')!.toFixed(1)}%` : '—'],
      ['Net Margin', numM('net_margin') != null ? `${numM('net_margin')!.toFixed(1)}%` : '—'],
      ['Interest Coverage', numM('interest_coverage') != null ? `${numM('interest_coverage')!.toFixed(1)}x` : '—'],
      ['Debt / Equity', numM('debt_equity') != null ? `${numM('debt_equity')!.toFixed(2)}` : '—'],
      ['Cash Conversion (CCR)', numM('cash_conversion') != null ? `${numM('cash_conversion')!.toFixed(2)}x` : '—'],
      ['Gross Profit / Assets', q.gpToAssets != null ? q.gpToAssets.toFixed(2) : '—'],
    ],
    growth: [
      ['5Y Revenue CAGR', q.revCagr5y != null ? `${(q.revCagr5y * 100).toFixed(1)}%` : '—'],
      ['Real 5Y Rev CAGR', q.realRevCagr5y != null ? `${(q.realRevCagr5y * 100).toFixed(1)}%` : '—'],
      ['5Y EPS CAGR', q.epsCagr5y != null ? `${(q.epsCagr5y * 100).toFixed(1)}%` : '—'],
      ['5Y BVPS CAGR', q.bvpsCagr5y != null ? `${(q.bvpsCagr5y * 100).toFixed(1)}%` : '—'],
      ['Quarterly Rev YoY', q.qRevYoyPct != null ? fmtSigned(q.qRevYoyPct, 1, '%') : '—'],
      ['Quarterly Profit YoY', q.qNpYoyPct != null ? fmtSigned(q.qNpYoyPct, 1, '%') : '—'],
      ['Earnings Stability', q.earningsStability != null ? `${q.earningsStability.toFixed(0)} / 100` : '—'],
      ['Crisis Survival (20–23)', q.crisisSurvival != null ? `${q.crisisSurvival.toFixed(0)} / 100` : '—'],
    ],
    momentum: [
      ['RS Rating (vs ASPI)', score?.rs_rating != null ? `${score.rs_rating} / 99` : '—'],
      ['63D Relative Strength', score?.rs_vs_aspi_63d_pct != null ? fmtSigned(score.rs_vs_aspi_63d_pct, 1, '%') : '—'],
      ['Relative Volume (20D)', score?.rvol_20d != null ? `${score.rvol_20d.toFixed(2)}x` : '—'],
      ['10D Accumulation', score?.accum_ratio_10d != null ? `${score.accum_ratio_10d.toFixed(2)}x` : '—'],
      ['52W High Distance', score?.pct_from_52w_high != null ? `${score.pct_from_52w_high.toFixed(1)}%` : '—'],
      ['VCP Tightness', score?.vcp_tightness != null ? score.vcp_tightness.toFixed(2) : '—'],
    ],
    liquidity: [
      ['Days Traded (60D)', q.zeroVolRatio60d != null ? `${((1 - q.zeroVolRatio60d) * 100).toFixed(1)}%` : '—'],
      ['252D Max Drawdown', q.maxDrawdown252d != null ? `${q.maxDrawdown252d.toFixed(1)}%` : '—'],
      ['Annualized IVOL', q.ivolAnnualized != null ? `${(q.ivolAnnualized * 100).toFixed(1)}%` : '—'],
      ['Liquidity Impact Cost', q.amihudIlliq60d != null ? q.amihudIlliq60d.toFixed(4) : '—'],
      ['Market Stage', score?.market_stage || '—'],
    ],
  };

  // Add any remaining non-internal numeric metrics nicely humanized
  const qLow = filterText.trim().toLowerCase();
  const visibleGroupKeys = activeGroup === 'ALL' ? Object.keys(groups) : [activeGroup];
  const totalMetricCount = Object.values(groups).reduce((a, arr) => a + arr.length, 0);

  const stop = score?.stop_loss ?? null;
  const target = score?.target_price ?? null;
  const markerPct = stop != null && target != null && curPrice != null && target > stop
    ? Math.max(4, Math.min(96, ((curPrice - stop) / (target - stop)) * 100))
    : null;

  return (
    <div className="space-y-4">
      {/* Forensic & Safety Shield Grid */}
      <SectionCard
        icon={<ShieldCheck size={14} className="text-emerald-500" />}
        title={<MetricLabel label="Forensic & Safety Shield Audit" term="optimizer gate" />}
        bodyClassName="p-4 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 text-[10px] font-mono"
      >
        {shields.map((s) => (
          <div
            key={s.label}
            className={`rounded-xl border p-2.5 flex flex-col justify-between gap-1.5 ${
              s.status === 'FAIL'
                ? 'border-rose-500/35 bg-rose-500/10'
                : s.status === 'WARN'
                  ? 'border-amber-500/35 bg-amber-500/10'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-inset)]'
            }`}
          >
            <span className="font-sans uppercase text-[9px] text-[var(--text-muted)]">
              <MetricLabel label={s.label} term={s.term} />
            </span>
            <div className="flex items-center justify-between gap-1">
              <strong className="text-[var(--text-primary)] tabular-nums truncate">{s.val}</strong>
              <span className={`px-1 py-0.2 rounded border text-[8px] font-sans font-bold shrink-0 ${badgeCls(s.status)}`}>
                {s.status}
              </span>
            </div>
          </div>
        ))}
      </SectionCard>

      {/* Trade Execution & Timing Card */}
      <SectionCard
        title="Trade Execution & Timing Plan"
        badge={
          <div className="flex flex-wrap items-center gap-1.5">
            {score?.action_status && (
              <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${actionBadgeClass(score.action_status)}`}>
                {score.action_status}
              </span>
            )}
            {score?.market_stage && (
              <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${stageBadgeClass(score.market_stage)}`}>
                {score.market_stage}
              </span>
            )}
            {score?.smart_money_signal && (
              <span className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                score.smart_money_signal === 'Accumulation'
                  ? 'bg-emerald-500/20 text-emerald-700 dark:text-emerald-300'
                  : score.smart_money_signal === 'Distribution'
                    ? 'bg-rose-500/20 text-rose-700 dark:text-rose-300'
                    : 'bg-[var(--bg-inset)] text-[var(--text-secondary)]'
              }`}>
                {score.smart_money_signal}
              </span>
            )}
          </div>
        }
        actions={
          <div className="flex flex-wrap gap-1">
            {playbooks.map((pb) => (
              <span key={pb} className="px-2 py-0.5 accent-chip text-[10px] font-semibold">{pb}</span>
            ))}
          </div>
        }
        bodyClassName="p-4 space-y-3"
      >
        {score?.action_reason && (
          <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{score.action_reason}</p>
        )}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono tabular-nums">
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]">Entry Zone</div>
            <div className="font-bold text-[var(--text-primary)]">
              {score?.entry_zone_low != null && score?.entry_zone_high != null
                ? `${score.entry_zone_low.toFixed(2)} – ${score.entry_zone_high.toFixed(2)}`
                : 'Not active'}
            </div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]">Stop-Loss / Target</div>
            <div className="font-bold">
              <span className="text-rose-500">{fmtNum(stop)}</span>
              <span className="mx-1 text-[var(--text-muted)]">/</span>
              <span className="text-emerald-500">{fmtNum(target)}</span>
            </div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]"><MetricLabel label="Net R:R" term="net r:r" /></div>
            {score?.net_rr_ratio != null && score.net_rr_ratio > 0 ? (
              <div className="font-bold text-[var(--text-primary)]">{score.net_rr_ratio.toFixed(2)}x</div>
            ) : (
              <span className="inline-flex px-1.5 py-0.5 mt-0.5 rounded border text-[9px] font-sans font-semibold tag-neutral">
                <MetricLabel label={netRrBlockReason} term={netRrBlockReason} />
              </span>
            )}
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]"><MetricLabel label="RS vs ASPI" term="rs rating" /></div>
            <div className="font-bold text-[var(--text-primary)]">
              {score?.rs_rating ?? '—'} / 99
              <span className="block text-[10px] text-[var(--text-muted)] font-normal">63D: {fmtSigned(score?.rs_vs_aspi_63d_pct, 1, '%')}</span>
            </div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]"><MetricLabel label="10D Flow" term="10d accum" /></div>
            <div className="font-bold text-[var(--text-primary)]">
              {score?.accum_ratio_10d != null ? `${score.accum_ratio_10d.toFixed(2)}x` : '—'}
              <span className="block text-[10px] text-[var(--text-muted)] font-normal">RVOL: {score?.rvol_20d != null ? `${score.rvol_20d.toFixed(2)}x` : '—'}</span>
            </div>
          </div>
          <div className="glass-sub p-2.5">
            <div className="text-[10px] font-sans text-[var(--text-muted)]"><MetricLabel label="52W Prox / VCP" term="vcp" /></div>
            <div className="font-bold text-[var(--text-primary)]">
              {score?.pct_from_52w_high != null ? `${score.pct_from_52w_high.toFixed(1)}%` : '—'}
              <span className="block text-[10px] text-[var(--text-muted)] font-normal">VCP: {fmtNum(score?.vcp_tightness, 2)}</span>
            </div>
          </div>
        </div>

        {markerPct != null && stop != null && target != null && curPrice != null && (
          <div className="pt-1">
            <div className="flex justify-between text-[10px] font-mono mb-1">
              <span className="text-rose-500">Stop: Rs. {stop.toFixed(2)}</span>
              <span className="font-bold text-[var(--text-primary)]">Price: Rs. {curPrice.toFixed(2)}</span>
              <span className="text-emerald-500">Target: Rs. {target.toFixed(2)}</span>
            </div>
            <div className="relative h-2.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
              <div className="absolute inset-0 bg-gradient-to-r from-rose-500/70 via-amber-400/70 to-emerald-500/70" />
              <div className="absolute top-0 bottom-0 w-1.5 -ml-0.5 rounded-full bg-slate-900 dark:bg-white" style={{ left: `${markerPct}%` }} />
            </div>
          </div>
        )}
      </SectionCard>

      {/* Collapsible, Searchable Investor Pillar Sub-Metric Breakdown */}
      <DetailSection
        title="Pillar Sub-Metric Breakdown"
        countLabel={`${totalMetricCount} metrics`}
        searchable
        searchValue={filterText}
        onSearchChange={setFilterText}
        searchPlaceholder="Search indicator or ratio..."
      >
        <div className="flex flex-wrap gap-1.5">
          {['ALL', ...Object.keys(groups)].map((gk) => (
            <button
              key={gk}
              type="button"
              onClick={() => setActiveGroup(gk)}
              className={`px-2.5 py-0.5 rounded-lg text-[10px] font-semibold uppercase border transition-colors ${
                activeGroup === gk ? 'accent-soft-btn' : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
              }`}
            >
              {gk === 'ALL' ? 'All Pillars' : PILLAR_TITLES[gk] || humanizeSnakeCase(gk)}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {visibleGroupKeys.map((gk) => {
            const rows = (groups[gk] || []).filter(([label]) => !qLow || label.toLowerCase().includes(qLow));
            return (
              <div key={gk} className="glass-sub p-3 space-y-1.5">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)] pb-1 border-b border-[var(--border-subtle)]">
                  {PILLAR_TITLES[gk] || gk}
                </div>
                {rows.length > 0 ? rows.map(([lbl, val]) => (
                  <div key={lbl} className="flex justify-between gap-2 text-[11px] py-0.5 border-b border-[var(--border-subtle)]/50 last:border-b-0">
                    <span className="text-[var(--text-secondary)]">{lbl}</span>
                    <span className="font-mono font-semibold tabular-nums text-[var(--text-primary)]">{val}</span>
                  </div>
                )) : (
                  <div className="text-[11px] text-[var(--text-muted)]">No matching metrics.</div>
                )}
              </div>
            );
          })}
        </div>
      </DetailSection>
    </div>
  );
}
