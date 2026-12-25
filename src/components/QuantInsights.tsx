import { extractQuantInsights, fmtDecPct, fmtMult, fmtPct, fmtScore, type QuantInsights } from '../lib/quantInsights.js';

function scoreTone(v: number | null): string {
  if (v === null) return 'bg-slate-500/10 text-slate-500 border-slate-500/20';
  if (v >= 75) return 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30';
  if (v >= 50) return 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30';
  return 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30';
}

export function DualConvictionBadges({ row }: { row: Record<string, any> }) {
  const q = extractQuantInsights(row);
  if (q.investorConviction === null && q.traderSetup === null) return null;
  return (
    <span className="inline-flex items-center gap-1 flex-wrap">
      {q.investorConviction !== null && (
        <span
          data-tag-explain="Inv"
          title={`Investor Conviction: ${fmtScore(q.investorConviction, 1)}/100`}
          className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold tabular-nums whitespace-nowrap ${scoreTone(q.investorConviction)}`}
        >
          Inv: {fmtScore(q.investorConviction, 0)}
        </span>
      )}
      {q.traderSetup !== null && (
        <span
          data-tag-explain="Trd"
          title={`Trader Setup: ${fmtScore(q.traderSetup, 1)}/100`}
          className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold tabular-nums whitespace-nowrap ${scoreTone(q.traderSetup)}`}
        >
          Trd: {fmtScore(q.traderSetup, 0)}
        </span>
      )}
    </span>
  );
}

export function ForensicWarningPills({ q }: { q: QuantInsights }) {
  const pills: Array<{ label: string; tip: string; key: string }> = [];
  if (q.beneishFlag) {
    pills.push(
      q.accrualDivergenceOnly
        ? { key: 'accrual', label: 'Accrual Divergence', tip: 'High Accrual / Negative OCF Divergence' }
        : { key: 'beneish', label: 'Beneish Risk', tip: `Earnings Manipulation Risk (M5: ${q.beneishM5 !== null ? q.beneishM5.toFixed(2) : 'flagged'})` }
    );
  }
  if (q.valueTrapFlag) {
    pills.push({ key: 'trap', label: 'Value Trap', tip: 'Cheap multiples masked by deteriorating fundamentals/trend' });
  }
  if (q.quarterlyDeterioration) {
    pills.push({ key: 'qdet', label: 'Q-Deterioration', tip: `Latest quarterly profit YoY ${fmtPct(q.qNpYoyPct, 1, true)}` });
  }
  if (q.shareDilution5yPct !== null && q.shareDilution5yPct > 25) {
    pills.push({ key: 'dil', label: 'Heavy Dilution', tip: `5Y Share Dilution: ${fmtPct(q.shareDilution5yPct, 1, true)}` });
  }
  if (q.severelyStale) {
    pills.push({ key: 'stale', label: 'Stale >18m', tip: 'Effective financial filing is older than 18 months' });
  }
  if (pills.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {pills.map((p) => (
        <span
          key={p.key}
          data-tag-explain={p.label}
          title={p.tip}
          className="inline-flex items-center px-1.5 py-0.5 rounded border border-rose-500/35 bg-rose-500/12 text-rose-700 dark:text-rose-300 text-[10px] font-semibold whitespace-nowrap"
        >
          {p.label}
        </span>
      ))}
    </div>
  );
}

export function QuantInsightsStrip({ row }: { row: Record<string, any> }) {
  const q = extractQuantInsights(row);
  if (!q.hasLongitudinalStripData && !q.beneishFlag && !q.valueTrapFlag && !q.quarterlyDeterioration && !q.severelyStale) {
    return null;
  }
  const chipCls = 'inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-500/20 bg-slate-500/5 text-[10px] font-mono text-slate-700 dark:text-slate-300 whitespace-nowrap';
  return (
    <div className="flex flex-col gap-1.5 pt-2 border-t border-slate-500/15">
      {q.hasLongitudinalStripData && (
        <div className="flex flex-wrap items-center gap-1.5">
          {q.timelineTier && (
            <span className={chipCls} title={`Annual history: ${q.annualYearsCount ?? '—'} yrs`}>
              <span className="opacity-65">Timeline</span>
              <strong className="font-semibold">{q.timelineTier}</strong>
            </span>
          )}
          {q.revCagr5y !== null && (
            <span
              className={chipCls}
              title={`Real 5Y Rev CAGR vs SL inflation: ${fmtDecPct(q.realRevCagr5y, 1, true)}`}
            >
              <span className="opacity-65">5Y Rev CAGR</span>
              <strong className="font-semibold">{fmtDecPct(q.revCagr5y, 1, true)}</strong>
            </span>
          )}
          {q.ccr5yCum !== null && (
            <span
              data-tag-explain="5Y Cash Conv"
              className={`${chipCls} ${q.ccr5yCum < 0.6 ? 'border-rose-500/35 text-rose-700 dark:text-rose-300 bg-rose-500/10' : ''}`}
              title="5Y Cumulative Operating Cash Flow / Net Profit"
            >
              <span className="opacity-65">5Y Cash Conv</span>
              <strong className="font-semibold">{fmtMult(q.ccr5yCum, 2)}</strong>
            </span>
          )}
          {q.crisisSurvival !== null && (
            <span
              data-tag-explain="Crisis Survivor"
              className={`${chipCls} ${q.crisisSurvival >= 80 ? 'border-emerald-500/35 text-emerald-700 dark:text-emerald-300 bg-emerald-500/10' : ''}`}
              title="Sri Lanka 2020–2023 Crisis Survival Score (0–100)"
            >
              <span className="opacity-65">Crisis 20–23</span>
              <strong className="font-semibold">{fmtScore(q.crisisSurvival, 0)}/100</strong>
            </span>
          )}
          {q.dividendYearsPaid5y && (
            <span
              data-tag-explain={q.dividendAristocrat ? 'Dividend Aristocrat' : undefined}
              className={`${chipCls} ${q.dividendAristocrat ? 'border-emerald-500/35 text-emerald-700 dark:text-emerald-300 bg-emerald-500/10' : ''}`}
              title={q.dividendAristocrat ? 'Paid dividends ≥4/5 yrs with sustainable payout & coverage' : 'Years paying dividends in trailing 5Y'}
            >
              <span className="opacity-65">Div 5Y</span>
              <strong className="font-semibold">{q.dividendYearsPaid5y}</strong>
              {q.dividendAristocrat && <span className="ml-0.5 text-[9px] uppercase tracking-wider font-bold">Aristocrat</span>}
            </span>
          )}
          {q.qNpYoyPct !== null && (
            <span
              className={`${chipCls} ${
                q.qNpYoyPct >= 0
                  ? 'border-emerald-500/30 text-emerald-700 dark:text-emerald-300'
                  : 'border-rose-500/30 text-rose-700 dark:text-rose-300'
              }`}
              title={`Latest Quarter Same-Period YoY Net Profit Growth (Rev YoY: ${fmtPct(q.qRevYoyPct, 1, true)})`}
            >
              <span className="opacity-65">Q-YoY NP</span>
              <strong className="font-semibold">{fmtPct(q.qNpYoyPct, 1, true)}</strong>
            </span>
          )}
          {q.costOfEquity !== null && (
            <span
              data-tag-explain="Ke"
              className={chipCls}
              title={`Cost of Equity (CBSL Rf: ${fmtDecPct(q.tbillRfUsed, 2)})`}
            >
              <span className="opacity-65">Ke</span>
              <strong className="font-semibold">{fmtDecPct(q.costOfEquity, 1)}</strong>
            </span>
          )}
          {q.bankJustifiedPb !== null && (
            <span
              data-tag-explain="Just. P/B"
              className={chipCls}
              title="Gordon-style Bank Justified P/B from normalized ROE & Ke"
            >
              <span className="opacity-65">Just. P/B</span>
              <strong className="font-semibold">{fmtMult(q.bankJustifiedPb, 2)}</strong>
            </span>
          )}
        </div>
      )}
      <ForensicWarningPills q={q} />
    </div>
  );
}

export function QuantLongitudinalCard({ row, cardClass = '' }: { row: Record<string, any>; cardClass?: string }) {
  const q = extractQuantInsights(row);
  if (!q.hasAnyProfileData) return null;

  const kv = (label: string, val: string, tone?: string, tip?: string) => (
    <div key={label} title={tip} className="flex items-center justify-between gap-2 py-1 border-b border-slate-500/10 last:border-b-0 text-[11px]">
      <span className="text-slate-500 dark:text-slate-400">{label}</span>
      <span className={`font-mono font-semibold tabular-nums ${tone || 'text-slate-800 dark:text-slate-100'}`}>{val}</span>
    </div>
  );

  return (
    <div className={`${cardClass || 'rounded-xl border border-slate-500/20 bg-slate-500/5'} p-4 space-y-3`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-100">
            5–10Y Longitudinal &amp; Forensic Profile
          </h3>
          <p className="text-[10px] font-mono text-slate-500 dark:text-slate-400">
            Multi-year compounding, cash reality, Sri Lanka 2020–2023 crisis survival, and valuation risk anchors.
          </p>
        </div>
        <DualConvictionBadges row={row} />
      </div>

      <ForensicWarningPills q={q} />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-lg border border-slate-500/15 bg-slate-500/5 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1.5">
            Compounding &amp; Cash Reality
          </div>
          {kv('Timeline Tier', q.timelineTier || '—')}
          {kv('5Y Rev CAGR', fmtDecPct(q.revCagr5y, 1, true), undefined, `Real CAGR: ${fmtDecPct(q.realRevCagr5y, 1, true)}`)}
          {kv('Real 5Y Rev CAGR', fmtDecPct(q.realRevCagr5y, 1, true))}
          {kv('5Y EPS CAGR', fmtDecPct(q.epsCagr5y, 1, true))}
          {kv('5Y BVPS CAGR', fmtDecPct(q.bvpsCagr5y, 1, true))}
          {kv('Profitable Years', fmtDecPct(q.profitableYearsRatio, 0))}
          {kv('5Y Cash Conv (CCR)', fmtMult(q.ccr5yCum, 2), q.ccr5yCum !== null && q.ccr5yCum < 0.6 ? 'text-rose-600 dark:text-rose-400' : undefined)}
          {kv('GP / Assets (Novy-Marx)', q.gpToAssets !== null ? q.gpToAssets.toFixed(2) : '—')}
          {kv('5Y ROIIC', fmtDecPct(q.roiic5y, 1, true))}
          {kv('5Y Share Dilution', fmtPct(q.shareDilution5yPct, 1, true), q.shareDilution5yPct !== null && q.shareDilution5yPct > 25 ? 'text-rose-600 dark:text-rose-400' : undefined)}
          {kv('Earnings Stability', q.earningsStability !== null ? `${fmtScore(q.earningsStability, 0)}/100` : '—')}
        </div>

        <div className="rounded-lg border border-slate-500/15 bg-slate-500/5 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1.5">
            Resilience, Dividends &amp; Inflection
          </div>
          {kv('SL Crisis (2020–23)', q.crisisSurvival !== null ? `${fmtScore(q.crisisSurvival, 0)}/100` : '—', q.crisisSurvival !== null && q.crisisSurvival >= 80 ? 'text-emerald-600 dark:text-emerald-400' : undefined)}
          {kv('Dividend Streak (5Y)', q.dividendYearsPaid5y || '—')}
          {kv('Dividend Aristocrat', q.dividendAristocrat ? 'YES' : 'No', q.dividendAristocrat ? 'text-emerald-600 dark:text-emerald-400' : undefined)}
          {kv('Latest Q-YoY Rev', fmtPct(q.qRevYoyPct, 1, true))}
          {kv('Latest Q-YoY NP', fmtPct(q.qNpYoyPct, 1, true), q.qNpYoyPct !== null ? (q.qNpYoyPct >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400') : undefined)}
          {kv('YoY Growth Streak', q.qYoyGrowthStreak !== null ? `${fmtScore(q.qYoyGrowthStreak, 0)} Qtrs` : '—')}
          {kv('Q-Deterioration', q.quarterlyDeterioration ? 'ACTIVE' : 'Clear', q.quarterlyDeterioration ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-600 dark:text-emerald-400')}
          {kv('5Y ROE Median', fmtPct(q.roe5yMedian, 1))}
          {kv('5Y ROIC Median', fmtPct(q.roic5yMedian, 1))}
        </div>

        <div className="rounded-lg border border-slate-500/15 bg-slate-500/5 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1.5">
            Valuation &amp; Risk Anchors
          </div>
          {kv('CBSL Risk-Free (Rf)', fmtDecPct(q.tbillRfUsed, 2))}
          {kv('Cost of Equity (Ke)', fmtDecPct(q.costOfEquity, 1))}
          {kv('Bank Justified P/B', fmtMult(q.bankJustifiedPb, 2))}
          {kv('EY Spread vs T-Bill', fmtDecPct(q.eySpreadVsTbill, 1, true))}
          {kv('252D Max Drawdown', fmtPct(q.maxDrawdown252d, 1), q.maxDrawdown252d !== null && q.maxDrawdown252d >= 50 ? 'text-rose-600 dark:text-rose-400' : undefined)}
          {kv('Annualized IVOL', fmtDecPct(q.ivolAnnualized, 1))}
          {kv('60D Zero-Vol %', fmtDecPct(q.zeroVolRatio60d, 1), q.zeroVolRatio60d !== null && q.zeroVolRatio60d > 0.35 ? 'text-rose-600 dark:text-rose-400' : undefined)}
          {kv('Amihud ILLIQ (60D)', q.amihudIlliq60d !== null ? q.amihudIlliq60d.toFixed(4) : '—')}
          {kv('Beneish M5', q.beneishM5 !== null ? q.beneishM5.toFixed(2) : '—', q.beneishFlag ? 'text-rose-600 dark:text-rose-400' : undefined)}
          {kv('Value Trap Flag', q.valueTrapFlag ? 'ACTIVE' : 'Clear', q.valueTrapFlag ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-600 dark:text-emerald-400')}
        </div>
      </div>
    </div>
  );
}
