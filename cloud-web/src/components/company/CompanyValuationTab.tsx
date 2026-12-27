import { Calculator } from 'lucide-react';
import { formatCompactLkrSmart } from '../../lib/metricGlossary.ts';
import { fmtNum, fmtSigned } from '../../lib/format.ts';
import { extractQuantInsights, fmtDecPct, fmtMult } from '../../lib/quantInsights.ts';
import type { ComputedRatio, MergedFundamental, QualitativeScan, ScoreRow } from '../../types.ts';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.tsx';

interface CompanyValuationTabProps {
  symbol: string;
  sector: string;
  finSector: boolean;
  curPrice: number | null;
  marketCap: number | null;
  score: ScoreRow | null;
  ratio: ComputedRatio | null;
  merged: MergedFundamental | null;
  latestScan: QualitativeScan | null;
}

function deltaPct(target: number | null | undefined, ref: number | null): string {
  if (target == null || ref == null || !Number.isFinite(target) || !Number.isFinite(ref) || ref <= 0) return '—';
  return fmtSigned(((target - ref) / ref) * 100, 1, '%');
}

export default function CompanyValuationTab({
  symbol,
  sector,
  finSector,
  curPrice,
  marketCap,
  score,
  ratio,
  merged,
  latestScan,
}: CompanyValuationTabProps) {
  const q = extractQuantInsights(score as any);
  const drv = (score?.drivers_json || {}) as Record<string, any>;
  const metrics = ((drv.metrics || {}) as Record<string, any>);
  const numM = (k: string): number | null => {
    const v = metrics[k];
    if (v == null || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };

  const authFv = score?.fair_value ?? null;
  const authMos = score?.mos_pct ?? null;
  const baseMos = score?.base_mos_pct ?? null;
  const isNonVoting = symbol.endsWith('.X0000');
  const mcapFmt = formatCompactLkrSmart(marketCap);
  const oneOffFmt = formatCompactLkrSmart(latestScan?.total_one_off_net_lkr);
  const eps = numM('eps') ?? merged?.earnings_per_share_basic_ttm ?? null;
  const pb = numM('pb') ?? ratio?.pb ?? merged?.price_book_fq ?? null;
  const bvps = numM('bvps') ?? (curPrice != null && pb != null && pb > 0 ? curPrice / pb : null);
  const dps = numM('dps') ?? null;
  const ke = q.costOfEquity ?? 0.14;
  const beta = ratio?.beta ?? merged?.beta ?? null;

  // Derived investor-facing valuation models when not stored separately in drivers_json
  const grahamEst = !finSector && eps != null && eps > 0 && bvps != null && bvps > 0
    ? Math.sqrt(22.5 * eps * bvps) * (isNonVoting ? 0.85 : 1)
    : null;
  const justifiedPbEst = q.bankJustifiedPb != null && bvps != null && bvps > 0
    ? q.bankJustifiedPb * bvps * (isNonVoting ? 0.85 : 1)
    : null;
  const lynchEst = finSector
    ? null
    : (numM('lynch_fv') ?? (eps != null && eps > 0 ? eps * Math.min(15, Math.max(6, (q.epsCagr5y ?? 0.08) * 100 + (ratio?.div_yield ?? 0))) * (isNonVoting ? 0.85 : 1) : null));
  const ddmEst = numM('ddm_fv') ?? (dps != null && dps > 0 && ke > 0.06 ? (dps * 1.05) / (ke - 0.05) * (isNonVoting ? 0.85 : 1) : null);
  const ncavEst = !finSector ? numM('ncavps') : null;
  const sectorPeEst = numM('sector_pe_fv') ?? null;

  const models = [
    { name: 'Graham Number', term: 'graham', val: grahamEst, excluded: finSector, note: finSector ? 'Not applicable for financial institutions' : '√(22.5 × EPS × BVPS)' },
    { name: 'NCAVPS (Net-Net)', term: 'ncavps', val: ncavEst, excluded: finSector, note: '(Current Assets − Total Liabilities) / Shares' },
    { name: 'Peter Lynch Fair Value', term: 'lynch', val: lynchEst, excluded: finSector, note: finSector ? 'Not applicable for financial institutions' : 'EPS scaled by sustainable growth & dividend yield (capped at 15×)' },
    { name: 'Dividend Discount (DDM)', term: 'ddm', val: ddmEst, excluded: false, note: 'Discounted dividend stream at Cost of Equity' },
    { name: 'Bank Justified P/B', term: 'justified p/b', val: justifiedPbEst, excluded: !finSector && justifiedPbEst == null, note: q.bankJustifiedPb != null ? `Justified ${q.bankJustifiedPb.toFixed(2)}× × BVPS` : '(ROE − g) / (Ke − g)' },
    { name: 'Sector P/E Anchor', term: 'sector p/e', val: sectorPeEst, excluded: false, note: 'Peer median P/E × normalized EPS' },
  ];

  const stopLoss = score?.stop_loss ?? null;
  const pts = [curPrice, authFv, stopLoss, score?.macro_price_bear, score?.macro_price_base, score?.macro_price_bull]
    .filter((x): x is number => x != null && Number.isFinite(x) && x > 0);
  const rawMin = pts.length ? Math.min(...pts) : 0;
  const rawMax = pts.length ? Math.max(...pts) : 1;
  const span = Math.max(rawMax - rawMin, rawMax * 0.1, 1);
  const minBound = Math.max(0, rawMin - span * 0.08);
  const maxBound = rawMax + span * 0.08;
  const pos = (v: number | null | undefined) => {
    if (v == null || !Number.isFinite(v) || maxBound <= minBound) return null;
    return Math.max(2, Math.min(98, ((v - minBound) / (maxBound - minBound)) * 100));
  };

  const bearPos = pos(score?.macro_price_bear);
  const bullPos = pos(score?.macro_price_bull);
  const basePos = pos(score?.macro_price_base);
  const curPos = pos(curPrice);
  const fvPos = pos(authFv);
  const stopPos = pos(stopLoss);

  const status = authMos == null ? 'Not Rated' : authMos >= 15 ? 'Undervalued' : authMos <= -15 ? 'Overvalued' : 'Fairly Valued';

  return (
    <SectionCard
      icon={<Calculator size={14} className="text-sky-500" />}
      title="Intrinsic Valuation & 1Y Range Scale"
      subtitle="Authoritative Fair Value compared with underlying models and 1Y Macro-Conditioned Range (≠ Intrinsic FV)"
      actions={
        <div className="flex flex-wrap items-center gap-1.5">
          {isNonVoting && (
            <span className="px-2 py-0.5 rounded border border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300 text-[10px] font-semibold">
              <MetricLabel label="Non-Voting 0.85×" term="dual-class 0.85x" />
            </span>
          )}
          <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${
            status === 'Undervalued'
              ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
              : status === 'Overvalued'
                ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
          }`}>
            {status}
          </span>
        </div>
      }
      bodyClassName="p-4 sm:p-5 space-y-5"
    >
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono tabular-nums">
        <div className="glass-sub p-3"><span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Current Price</span><strong className="text-sm text-[var(--text-primary)]">{curPrice != null ? `Rs. ${fmtNum(curPrice)}` : '—'}</strong></div>
        <div className="glass-sub p-3"><span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block"><MetricLabel label="Intrinsic FV" term="fair value" /></span><strong className="text-sm text-emerald-600 dark:text-emerald-400">{authFv != null ? `Rs. ${fmtNum(authFv)}` : 'No FV'}</strong></div>
        <div className="glass-sub p-3">
          <span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block"><MetricLabel label="Margin of Safety" term="mos %" /></span>
          <strong className={`text-sm ${(authMos ?? 0) >= 15 ? 'text-emerald-500' : (authMos ?? 0) <= -15 ? 'text-rose-500' : 'text-[var(--text-primary)]'}`}>
            {authMos != null ? fmtSigned(authMos, 1, '%') : '—'}
          </strong>
          {baseMos != null && Math.abs(baseMos - (authMos ?? baseMos)) >= 0.1 && (
            <span className="block text-[9px] text-[var(--text-muted)]">Base: {fmtSigned(baseMos, 1, '%')}</span>
          )}
        </div>
        <div className="glass-sub p-3" title={mcapFmt.exact}><span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Market Cap</span><strong className="text-sm text-[var(--text-primary)]">{mcapFmt.short}</strong></div>
        <div className="glass-sub p-3"><span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">Stop-Loss</span><strong className="text-sm text-amber-600 dark:text-amber-400">{stopLoss != null ? `Rs. ${fmtNum(stopLoss)}` : '—'}</strong></div>
        <div className="glass-sub p-3"><span className="font-sans text-[9px] uppercase text-[var(--text-muted)] block">1Y Macro Base</span><strong className="text-sm text-[var(--text-primary)]">{score?.macro_price_base != null ? `Rs. ${fmtNum(score.macro_price_base)}` : '—'}</strong></div>
      </div>

      {pts.length >= 2 && (
        <div className="glass-sub p-4 space-y-3">
          <div className="flex flex-wrap justify-between gap-2 text-[10px]">
            <span className="font-bold uppercase tracking-wider text-[var(--text-primary)]">
              <MetricLabel label="Price vs Intrinsic FV vs 1Y Macro Range" term="1y macro range" />{' '}
              <span className="font-normal normal-case opacity-75">(≠ Intrinsic FV)</span>
            </span>
            <span className="font-mono text-[var(--text-muted)]">Scale: Rs. {fmtNum(minBound, 0)} — Rs. {fmtNum(maxBound, 0)}</span>
          </div>
          <div className="relative h-6 rounded-full bg-slate-200 dark:bg-slate-900 border border-[var(--border-subtle)] overflow-hidden">
            {bearPos != null && bullPos != null && bullPos > bearPos && (
              <div className="absolute top-1.5 bottom-1.5 rounded-full bg-gradient-to-r from-rose-500/55 via-slate-400/55 to-emerald-500/55" style={{ left: `${bearPos}%`, width: `${bullPos - bearPos}%` }} />
            )}
            {basePos != null && <div className="absolute top-0 bottom-0 w-0.5 bg-slate-700 dark:bg-slate-200" style={{ left: `${basePos}%` }} />}
            {stopPos != null && <div className="absolute top-0 bottom-0 w-1 bg-amber-400" style={{ left: `${stopPos}%` }} />}
            {curPos != null && <div className="absolute top-1 bottom-1 w-3 -ml-1.5 rounded-full bg-blue-500 border-2 border-white shadow" style={{ left: `${curPos}%` }} />}
            {fvPos != null && <div className="absolute top-0 bottom-0 w-2.5 -ml-1 bg-emerald-400 border border-slate-900 shadow" style={{ left: `${fvPos}%` }} />}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-[10px] font-mono tabular-nums">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-amber-500 font-sans font-bold uppercase text-[9px] block">▲ Stop</span><strong>{stopLoss != null ? `Rs. ${fmtNum(stopLoss)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">{deltaPct(stopLoss, curPrice)}</span></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-rose-500 font-sans font-bold uppercase text-[9px] block">1Y Bear</span><strong>{score?.macro_price_bear != null ? `Rs. ${fmtNum(score.macro_price_bear)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">{deltaPct(score?.macro_price_bear, curPrice)}</span></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-blue-500 font-sans font-bold uppercase text-[9px] block">● Price</span><strong>{curPrice != null ? `Rs. ${fmtNum(curPrice)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">Current</span></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-[var(--text-secondary)] font-sans font-bold uppercase text-[9px] block">│ 1Y Base</span><strong>{score?.macro_price_base != null ? `Rs. ${fmtNum(score.macro_price_base)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">{deltaPct(score?.macro_price_base, curPrice)}</span></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-emerald-500 font-sans font-bold uppercase text-[9px] block">1Y Bull</span><strong>{score?.macro_price_bull != null ? `Rs. ${fmtNum(score.macro_price_bull)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">{deltaPct(score?.macro_price_bull, curPrice)}</span></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"><span className="text-emerald-500 font-sans font-bold uppercase text-[9px] block">◆ Intrinsic FV</span><strong>{authFv != null ? `Rs. ${fmtNum(authFv)}` : '—'}</strong><span className="block text-[9px] text-[var(--text-muted)]">{deltaPct(authFv, curPrice)} upside</span></div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 border border-[var(--border-subtle)] rounded-xl overflow-hidden">
          <div className="px-3.5 py-2.5 bg-[var(--bg-inset)] border-b border-[var(--border-subtle)] text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)]">
            Multi-Model Fair Value Breakdown
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-muted)] text-right">
                  <th className="py-2 px-3 text-left font-sans">Model</th>
                  <th className="py-2 px-2">Estimate</th>
                  <th className="py-2 px-2">vs Price</th>
                  <th className="py-2 px-2 text-center font-sans">Status</th>
                  <th className="py-2 px-3 text-left font-sans">Methodology</th>
                </tr>
              </thead>
              <tbody>
                {models.map((m) => (
                  <tr key={m.name} className="border-b border-[var(--border-subtle)]/60 last:border-b-0 hover:bg-[var(--bg-hover)]/40">
                    <td className="py-2 px-3 text-left font-sans font-semibold text-[var(--text-primary)]">
                      <MetricLabel label={m.name} term={m.term} />
                    </td>
                    <td className={`py-2 px-2 text-right tabular-nums font-bold ${m.excluded || m.val == null ? 'text-[var(--text-muted)]' : 'text-[var(--text-primary)]'}`}>
                      {m.excluded ? 'N/A' : m.val != null ? `Rs. ${fmtNum(m.val)}` : 'Not reported'}
                    </td>
                    <td className="py-2 px-2 text-right tabular-nums text-[var(--text-muted)]">
                      {!m.excluded && m.val != null ? deltaPct(m.val, curPrice) : '—'}
                    </td>
                    <td className="py-2 px-2 text-center">
                      <span className={`px-1.5 py-0.5 rounded border text-[9px] font-sans font-semibold ${
                        m.excluded
                          ? 'border-[var(--border-subtle)] text-[var(--text-muted)]'
                          : m.val != null
                            ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                            : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
                      }`}>
                        {m.excluded ? 'Not Applicable' : m.val != null ? 'Active' : 'Insufficient'}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-left font-sans text-[10px] text-[var(--text-muted)]">{m.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="glass-sub p-4 space-y-2.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)]">
            Key Valuation Assumptions
          </div>
          <div className="text-[10px] font-mono space-y-1.5">
            {[
              { k: 'Sector', v: sector },
              { k: 'Risk-Free Rate (T-Bill)', v: fmtDecPct(q.tbillRfUsed, 2) },
              { k: 'Cost of Equity (Ke)', v: fmtDecPct(q.costOfEquity, 2), term: 'ke' },
              { k: 'Beta (vs ASPI)', v: beta != null ? Number(beta).toFixed(2) : 'Not reported' },
              { k: 'Normalized ROE (5Y)', v: q.roe5yMedian != null ? `${q.roe5yMedian.toFixed(1)}%` : '—', term: 'normalized roe' },
              { k: 'Bank Justified P/B', v: fmtMult(q.bankJustifiedPb, 2), term: 'justified p/b' },
              { k: 'Book Value / Share', v: bvps != null ? `Rs. ${fmtNum(bvps)}` : 'Not reported' },
              { k: 'EPS (Trailing)', v: eps != null ? `Rs. ${fmtNum(eps)}` : 'Not reported' },
              { k: 'Share Class Factor', v: isNonVoting ? '0.85× (.X0000)' : '1.00× (Voting)' },
              { k: 'Net One-Off Impact', v: latestScan?.total_one_off_net_lkr != null ? oneOffFmt.short : 'None noted', title: oneOffFmt.exact },
            ].map((row) => (
              <div key={row.k} title={row.title} className="flex justify-between gap-2 py-1 border-b border-[var(--border-subtle)]/50 last:border-b-0">
                <span className="font-sans text-[var(--text-secondary)]">
                  {row.term ? <MetricLabel label={row.k} term={row.term} /> : row.k}
                </span>
                <strong className="tabular-nums text-[var(--text-primary)]">{row.v}</strong>
              </div>
            ))}
          </div>
          <p className="text-[10px] text-[var(--text-muted)] leading-relaxed pt-1">
            For personal investment research only. Intrinsic estimates and 1-year macro scenario bands are not financial advice.
          </p>
        </div>
      </div>
    </SectionCard>
  );
}
