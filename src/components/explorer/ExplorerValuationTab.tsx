import { Calculator } from 'lucide-react';
import { formatExactLkr } from '../../lib/metricGlossary.js';
import { extractQuantInsights, fmtDecPct, fmtMult } from '../../lib/quantInsights.js';
import { getBadgeClass, useThemeTokens } from '../../theme.js';
import type {
  ExplorerValuationInputs,
  FairValueSummary,
  FinancialData,
  MacroImpactSummary,
  ScoreRecord,
} from '../../types.js';
import { MetricLabel, SectionCard } from '../ui/MetricHelp.js';
import { StatusBadge } from '../ui/PagePrimitives.js';

interface ExplorerValuationTabProps {
  selectedSymbol: string;
  rawSector: string;
  isFinancialSector: boolean;
  historicalData: FinancialData[];
  symbolInfo: Record<string, any>;
  dbClosePrice?: number;
  liveQuotePrice?: number;
  tvFundamentals: Record<string, any> | null;
  fairValueSummary: FairValueSummary | null;
  score: ScoreRecord | null;
  valuationInputs: ExplorerValuationInputs | null;
  macroImpact: MacroImpactSummary | null;
  signalReportPeriod: string | null;
  onAddReport: () => void;
}

function fmtRs(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return '—';
  return `Rs. ${v.toFixed(digits)}`;
}

function fmtDeltaPct(target: number | null | undefined, ref: number | null | undefined): string {
  if (target == null || ref == null || !Number.isFinite(target) || !Number.isFinite(ref) || ref <= 0) return '—';
  const pct = ((target - ref) / ref) * 100;
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%`;
}

function fmtCompactLkr(v: number | null | undefined): { short: string; exact?: string } {
  if (v == null || !Number.isFinite(v)) return { short: 'Not reported' };
  const abs = Math.abs(v);
  const exact = formatExactLkr(v);
  if (abs >= 1e9) return { short: `Rs. ${(v / 1e9).toFixed(2)}B`, exact };
  if (abs >= 1e6) return { short: `Rs. ${(v / 1e6).toFixed(1)}M`, exact };
  return { short: `Rs. ${v.toLocaleString('en-US', { maximumFractionDigits: 0 })}`, exact };
}

export default function ExplorerValuationTab({
  selectedSymbol,
  rawSector,
  isFinancialSector,
  historicalData,
  symbolInfo,
  dbClosePrice,
  liveQuotePrice,
  tvFundamentals,
  fairValueSummary,
  score,
  valuationInputs,
  macroImpact,
  signalReportPeriod,
  onAddReport,
}: ExplorerValuationTabProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const q = extractQuantInsights(score as any);

  const annualReports = historicalData
    .filter((d) => d.period_type === 'Annual')
    .sort((a, b) => b.fiscal_year - a.fiscal_year);
  const latest = annualReports[0] ?? null;

  const refPrice =
    dbClosePrice !== undefined
      ? dbClosePrice
      : liveQuotePrice !== undefined
        ? liveQuotePrice
        : tvFundamentals?.tv_close != null && Number(tvFundamentals.tv_close) > 0
          ? Number(tvFundamentals.tv_close)
          : undefined;

  const priceSource =
    dbClosePrice !== undefined || liveQuotePrice !== undefined
      ? 'DB'
      : tvFundamentals?.tv_close != null
        ? 'TV Est.'
        : null;

  const marketCapVal =
    symbolInfo.marketCap ??
    (tvFundamentals?.market_cap != null ? Number(tvFundamentals.market_cap) : null);
  const mcapFmt = fmtCompactLkr(marketCapVal);

  const shares = latest
    ? latest.shares_outstanding || symbolInfo.symbolIndexShareVolume || symbolInfo.quantity || 0
    : 0;
  const annualEps =
    latest && shares > 0
      ? latest.eps_basic ?? (latest.net_profit != null ? latest.net_profit / shares : 0)
      : 0;
  const annualBvps = latest && shares > 0 && latest.total_equity ? latest.total_equity / shares : 0;

  const effEpsVal =
    fairValueSummary?.implied_eps != null
      ? Number(fairValueSummary.implied_eps)
      : annualEps !== 0
        ? annualEps
        : null;
  const epsSource =
    fairValueSummary?.implied_eps != null ? fairValueSummary.implied_eps_source ?? 'DB' : annualEps !== 0 ? 'DB' : null;

  const effBvpsVal =
    fairValueSummary?.implied_bvps != null && Number(fairValueSummary.implied_bvps) > 0
      ? Number(fairValueSummary.implied_bvps)
      : annualBvps > 0
        ? annualBvps
        : null;
  const bvpsSource =
    fairValueSummary?.implied_bvps != null && Number(fairValueSummary.implied_bvps) > 0
      ? fairValueSummary.implied_bvps_source ?? 'DB'
      : annualBvps > 0
        ? 'DB'
        : null;

  const authFv =
    valuationInputs?.authoritative_fair_value ??
    score?.fair_value ??
    fairValueSummary?.fair_value ??
    null;
  const authMos =
    valuationInputs?.authoritative_mos_pct ??
    score?.mos_pct ??
    fairValueSummary?.margin_of_safety_pct ??
    null;
  const baseMos =
    valuationInputs?.base_mos_pct ??
    score?.base_mos_pct ??
    fairValueSummary?.base_mos_pct ??
    null;
  const authSource =
    valuationInputs?.authoritative_fv_source ??
    fairValueSummary?.fair_value_source ??
    null;
  const fvDiffersFromPreBlend =
    authFv != null &&
    fairValueSummary?.fair_value != null &&
    Math.abs(authFv - fairValueSummary.fair_value) >= 0.05;

  const justifiedPbFv =
    fairValueSummary?.valuation_models?.justified_pb?.value ??
    (q.bankJustifiedPb != null && effBvpsVal != null && effBvpsVal > 0
      ? q.bankJustifiedPb * effBvpsVal * (selectedSymbol.endsWith('.X0000') ? 0.85 : 1)
      : null);

  const sectorPeModel = fairValueSummary?.valuation_models?.sector_pe ?? null;

  const models = [
    {
      name: 'Graham Number',
      term: 'graham',
      value: fairValueSummary?.valuation_models?.graham?.value ?? null,
      source: fairValueSummary?.valuation_models?.graham?.source ?? null,
      note: isFinancialSector ? 'Excluded for Financials (Excess ROE & Justified P/B used)' : 'sqrt(22.5 × EPS × BVPS)',
      excluded: isFinancialSector,
    },
    {
      name: 'NCAVPS (Net-Net)',
      term: 'ncavps',
      value: fairValueSummary?.valuation_models?.ncavps?.value ?? null,
      source: fairValueSummary?.valuation_models?.ncavps?.source ?? null,
      note: '(Current Assets − Total Liabilities) / Shares',
      excluded: isFinancialSector,
    },
    {
      name: 'Peter Lynch Fair Value',
      term: 'lynch',
      value: fairValueSummary?.valuation_models?.lynch?.value ?? null,
      source: fairValueSummary?.valuation_models?.lynch?.source ?? null,
      note: 'EPS × sustainable growth & yield multiple',
      excluded: false,
    },
    {
      name: 'Dividend Discount (DDM)',
      term: 'ddm',
      value: fairValueSummary?.valuation_models?.ddm?.value ?? null,
      source: fairValueSummary?.valuation_models?.ddm?.source ?? null,
      note: 'DPS × (1 + g) / (Ke − g)',
      excluded: false,
    },
    {
      name: 'Bank Justified P/B',
      term: 'justified p/b',
      value: justifiedPbFv,
      source: fairValueSummary?.valuation_models?.justified_pb?.source ?? (q.bankJustifiedPb != null ? 'DB' : null),
      note: q.bankJustifiedPb != null ? `Justified P/B ${q.bankJustifiedPb.toFixed(2)}× × BVPS` : 'Gordon-style (ROE − g) / (Ke − g)',
      excluded: !isFinancialSector && justifiedPbFv == null,
    },
    {
      name: 'Sector P/E Anchor',
      term: 'sector p/e',
      value: sectorPeModel?.value ?? null,
      source: sectorPeModel?.source ?? null,
      note: 'Sector median P/E × normalized EPS',
      excluded: false,
    },
  ];

  // Visual horizontal range scale with overflow-safe clamping & non-overlapping bottom legend cards
  const scalePoints = [
    refPrice,
    authFv,
    fairValueSummary?.stop_loss_atr,
    macroImpact?.macro_price_bear,
    macroImpact?.macro_price_base,
    macroImpact?.macro_price_bull,
  ].filter((x): x is number => x != null && Number.isFinite(x) && x > 0);
  const rawMin = scalePoints.length > 0 ? Math.min(...scalePoints) : 0;
  const rawMax = scalePoints.length > 0 ? Math.max(...scalePoints) : 1;
  const span = Math.max(rawMax - rawMin, rawMax * 0.1, 1);
  const scaleMin = Math.max(0, rawMin - span * 0.08);
  const scaleMax = rawMax + span * 0.08;
  const posPct = (val: number | null | undefined) => {
    if (val == null || !Number.isFinite(val) || scaleMax <= scaleMin) return null;
    return Math.max(2, Math.min(98, ((val - scaleMin) / (scaleMax - scaleMin)) * 100));
  };

  const bearPos = posPct(macroImpact?.macro_price_bear);
  const bullPos = posPct(macroImpact?.macro_price_bull);
  const basePos = posPct(macroImpact?.macro_price_base);
  const curPos = posPct(refPrice);
  const fvPos = posPct(authFv);
  const stopPos = posPct(fairValueSummary?.stop_loss_atr);

  const valuationStatus =
    authMos == null
      ? fairValueSummary?.valuation_status || 'N/A'
      : authMos >= 15
        ? 'Undervalued'
        : authMos <= -15
          ? 'Overvalued'
          : 'Fairly Valued';

  const betaVal = valuationInputs?.beta ?? tvFundamentals?.beta ?? null;
  const oneOffFmt = fmtCompactLkr(valuationInputs?.total_one_off_net_lkr);
  const coreNpFmt = fmtCompactLkr(fairValueSummary?.core_net_profit);

  return (
    <SectionCard
      icon={<Calculator size={14} className={isDark ? 'text-blue-400' : 'text-blue-600'} />}
      title="Intrinsic Valuation Engine & 1Y Range Scale"
      subtitle="Authoritative blended Fair Value vs underlying models vs 1Y Macro-Conditioned Range (≠ Intrinsic FV)"
      actions={
        <div className="flex flex-wrap items-center gap-1.5">
          {authSource && <StatusBadge variant={authSource === 'DB' ? 'emerald' : 'blue'}>{authSource}</StatusBadge>}
          {valuationInputs?.is_non_voting_discount && (
            <StatusBadge variant="amber">
              <MetricLabel label=".X0000 0.85×" term="dual-class 0.85x" />
            </StatusBadge>
          )}
          <StatusBadge
            variant={valuationStatus === 'Undervalued' ? 'emerald' : valuationStatus === 'Overvalued' ? 'red' : 'slate'}
          >
            {valuationStatus}
          </StatusBadge>
        </div>
      }
      bodyClassName="p-5 space-y-5"
    >
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-[11px] font-mono tabular-nums">
        <div className={`${t.subCard} p-3`}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Current Price ({priceSource || '—'})</span>
          <strong className={`text-sm ${t.textHeading}`}>{fmtRs(refPrice)}</strong>
        </div>
        <div className={`${t.subCard} p-3`}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Authoritative FV</span>
          <strong className={`text-sm ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>{fmtRs(authFv)}</strong>
          {fvDiffersFromPreBlend && (
            <span className={`block text-[9px] ${t.textMuted}`}>
              Pre-blend: {fmtRs(fairValueSummary?.fair_value)}
            </span>
          )}
        </div>
        <div className={`${t.subCard} p-3`}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>
            <MetricLabel label="Margin of Safety" term="mos %" />
          </span>
          <strong
            className={`text-sm ${
              (authMos ?? 0) >= 15
                ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                : (authMos ?? 0) <= -15
                  ? isDark ? 'text-rose-400' : 'text-rose-700'
                  : t.textPrimary
            }`}
          >
            {authMos != null ? `${authMos >= 0 ? '+' : ''}${authMos.toFixed(1)}%` : 'No FV'}
          </strong>
          {baseMos != null && (
            <span className={`block text-[9px] ${t.textMuted}`}>
              <MetricLabel label={`Base: ${baseMos >= 0 ? '+' : ''}${baseMos.toFixed(1)}%`} term="base mos" />
            </span>
          )}
        </div>
        <div className={`${t.subCard} p-3`} title={mcapFmt.exact}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Market Cap</span>
          <strong className={`text-sm ${t.textHeading}`}>{mcapFmt.short}</strong>
        </div>
        <div className={`${t.subCard} p-3`}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Stop (2×ATR)</span>
          <strong className={`text-sm ${isDark ? 'text-amber-400' : 'text-amber-700'}`}>
            {fmtRs(fairValueSummary?.stop_loss_atr)}
          </strong>
          <span className={`block text-[9px] ${t.textMuted}`}>
            Risk/Sh: {fmtRs(fairValueSummary?.risk_per_share)}
          </span>
        </div>
        <div className={`${t.subCard} p-3`}>
          <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>ATR (14)</span>
          <strong className={`text-sm ${t.textPrimary}`}>{fmtRs(fairValueSummary?.atr_14)}</strong>
          <span className={`block text-[9px] ${t.textMuted}`}>
            {fairValueSummary?.valuation_confidence || 'Standard'} conf
          </span>
        </div>
      </div>

      {scalePoints.length >= 2 && (
        <div className={`${t.subCard} p-4 space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
            <span className={`font-bold uppercase tracking-wider ${t.textHeading}`}>
              <MetricLabel label="Price vs Intrinsic FV vs 1Y Macro Range" term="1y macro range" />{' '}
              <span className="font-normal normal-case opacity-75">(≠ Intrinsic FV)</span>
            </span>
            <span className={`font-mono ${t.textMuted}`}>
              Scale: {fmtRs(scaleMin, 0)} — {fmtRs(scaleMax, 0)}
            </span>
          </div>

          <div className={`relative h-6 rounded-full overflow-hidden border ${t.divider} ${isDark ? 'bg-slate-900' : 'bg-slate-200'}`}>
            {bearPos != null && bullPos != null && bullPos > bearPos && (
              <div
                title={`1Y Macro Band: ${fmtRs(macroImpact?.macro_price_bear)} – ${fmtRs(macroImpact?.macro_price_bull)}`}
                className="absolute top-1.5 bottom-1.5 rounded-full bg-gradient-to-r from-rose-500/55 via-slate-400/55 to-emerald-500/55"
                style={{ left: `${bearPos}%`, width: `${bullPos - bearPos}%` }}
              />
            )}
            {basePos != null && (
              <div
                title={`1Y Macro Base: ${fmtRs(macroImpact?.macro_price_base)}`}
                className={`absolute top-0 bottom-0 w-0.5 ${isDark ? 'bg-slate-200' : 'bg-slate-700'}`}
                style={{ left: `${basePos}%` }}
              />
            )}
            {stopPos != null && (
              <div
                title={`ATR Stop: ${fmtRs(fairValueSummary?.stop_loss_atr)}`}
                className="absolute top-0 bottom-0 w-1 bg-amber-400"
                style={{ left: `${stopPos}%` }}
              />
            )}
            {curPos != null && (
              <div
                title={`Current Price: ${fmtRs(refPrice)}`}
                className="absolute top-1 bottom-1 w-3 -ml-1.5 rounded-full bg-blue-500 border-2 border-white shadow"
                style={{ left: `${curPos}%` }}
              />
            )}
            {fvPos != null && (
              <div
                title={`Authoritative Intrinsic FV: ${fmtRs(authFv)}`}
                className="absolute top-0 bottom-0 w-2.5 -ml-1 bg-emerald-400 border border-slate-900 shadow"
                style={{ left: `${fvPos}%` }}
              />
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-[10px] font-mono tabular-nums">
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className="text-amber-400 font-sans font-bold uppercase text-[9px] block">▲ ATR Stop</span>
              <strong className={t.textPrimary}>{fmtRs(fairValueSummary?.stop_loss_atr)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>{fmtDeltaPct(fairValueSummary?.stop_loss_atr, refPrice)}</span>
            </div>
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className="text-rose-400 font-sans font-bold uppercase text-[9px] block">1Y Bear</span>
              <strong className={t.textPrimary}>{fmtRs(macroImpact?.macro_price_bear)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>{fmtDeltaPct(macroImpact?.macro_price_bear, refPrice)}</span>
            </div>
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className="text-blue-400 font-sans font-bold uppercase text-[9px] block">● Price</span>
              <strong className={t.textPrimary}>{fmtRs(refPrice)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>Current</span>
            </div>
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className={`${t.textSecondary} font-sans font-bold uppercase text-[9px] block`}>│ 1Y Base</span>
              <strong className={t.textPrimary}>{fmtRs(macroImpact?.macro_price_base)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>{fmtDeltaPct(macroImpact?.macro_price_base, refPrice)}</span>
            </div>
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className="text-emerald-400 font-sans font-bold uppercase text-[9px] block">1Y Bull</span>
              <strong className={t.textPrimary}>{fmtRs(macroImpact?.macro_price_bull)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>{fmtDeltaPct(macroImpact?.macro_price_bull, refPrice)}</span>
            </div>
            <div className={`${t.card} px-2.5 py-1.5`}>
              <span className="text-emerald-400 font-sans font-bold uppercase text-[9px] block">◆ Intrinsic FV</span>
              <strong className={isDark ? 'text-emerald-300' : 'text-emerald-800'}>{fmtRs(authFv)}</strong>
              <span className={`block text-[9px] ${t.textMuted}`}>{fmtDeltaPct(authFv, refPrice)} upside</span>
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-stretch">
        <div className="lg:col-span-2 space-y-4">
          <div className={`border ${t.divider} rounded-[var(--r-card)] overflow-hidden`}>
            <div className={`px-3.5 py-2.5 ${t.cardHeader} flex justify-between items-center text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}>
              <span>Multi-Model Valuation Breakdown</span>
              {signalReportPeriod && <span className={`font-mono font-normal ${t.textMuted}`}>{signalReportPeriod}</span>}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono">
                <thead>
                  <tr className={`border-b ${t.divider} ${t.textMuted} text-right`}>
                    <th className="py-2 px-3 text-left font-sans">Model</th>
                    <th className="py-2 px-2">Estimate</th>
                    <th className="py-2 px-2">vs Price</th>
                    <th className="py-2 px-2 text-center font-sans">Role / Source</th>
                    <th className="py-2 px-3 text-left font-sans">Basis / Exclusion</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((m) => (
                    <tr key={m.name} className={`border-b ${t.divider} last:border-b-0 ${t.tableRowHover}`}>
                      <td className={`py-2 px-3 text-left font-sans font-semibold ${t.textPrimary}`}>
                        <MetricLabel label={m.name} term={m.term} />
                      </td>
                      <td className={`py-2 px-2 text-right tabular-nums font-bold ${m.excluded || m.value == null ? t.textMuted : t.textHeading}`}>
                        {m.excluded ? 'N/A' : m.value != null ? fmtRs(m.value) : 'No data'}
                      </td>
                      <td className={`py-2 px-2 text-right tabular-nums ${t.textMuted}`}>
                        {!m.excluded && m.value != null ? fmtDeltaPct(m.value, refPrice) : '—'}
                      </td>
                      <td className="py-2 px-2 text-center whitespace-nowrap">
                        {m.excluded ? (
                          <StatusBadge variant="slate" className="text-[8px]">Excluded</StatusBadge>
                        ) : m.value != null && m.source ? (
                          <StatusBadge variant={m.source === 'DB' ? 'emerald' : 'blue'} className="text-[8px]">
                            Included · {m.source}
                          </StatusBadge>
                        ) : (
                          <span className={`text-[9px] font-sans ${t.textMuted}`}>No Data</span>
                        )}
                      </td>
                      <td className={`py-2 px-3 text-left font-sans text-[10px] ${t.textMuted}`}>{m.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={`${t.subCard} p-3.5 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className={`text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}>
                Exact Valuation Inputs &amp; Adjustments
              </h3>
              <span className={`text-[10px] font-mono ${t.textMuted}`}>Sector: {rawSector || 'Unknown'}</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono tabular-nums">
              {[
                { k: 'CBSL Rf Used', v: fmtDecPct(q.tbillRfUsed ?? valuationInputs?.tbill_rf_used ?? null, 2) },
                { k: 'Configured Rf', v: fmtDecPct(valuationInputs?.risk_free_rate ?? null, 2) },
                { k: 'Market Risk Prem.', v: fmtDecPct(valuationInputs?.market_risk_premium ?? null, 2) },
                { k: 'Cost of Equity (Ke)', v: fmtDecPct(q.costOfEquity ?? valuationInputs?.cost_of_equity ?? null, 2), term: 'ke' },
                { k: 'Beta', v: betaVal != null && Number.isFinite(Number(betaVal)) ? Number(betaVal).toFixed(2) : 'Not reported' },
                { k: 'Normalized ROE', v: q.roe5yMedian != null ? `${q.roe5yMedian.toFixed(1)}%` : '—', term: 'normalized roe' },
                { k: 'Bank Justified P/B', v: fmtMult(q.bankJustifiedPb ?? valuationInputs?.bank_justified_pb ?? null, 2), term: 'justified p/b' },
                { k: 'EY Spread vs T-Bill', v: fmtDecPct(q.eySpreadVsTbill ?? valuationInputs?.ey_spread_vs_tbill ?? null, 1, true) },
                { k: `Implied EPS (${epsSource || '—'})`, v: effEpsVal != null ? fmtRs(effEpsVal) : 'Not reported' },
                { k: `Implied BVPS (${bvpsSource || '—'})`, v: effBvpsVal != null ? fmtRs(effBvpsVal) : 'Not reported' },
                { k: 'P/E (Model)', v: fairValueSummary?.pe_ratio != null ? `${Number(fairValueSummary.pe_ratio).toFixed(2)}x` : 'N/A' },
                { k: 'P/B (Model)', v: fairValueSummary?.pb_ratio != null ? `${Number(fairValueSummary.pb_ratio).toFixed(2)}x` : 'N/A' },
                { k: 'TV ROE / Div %', v: `${tvFundamentals?.return_on_equity != null ? `${Number(tvFundamentals.return_on_equity).toFixed(1)}%` : '—'} / ${tvFundamentals?.dividends_yield != null ? `${Number(tvFundamentals.dividends_yield).toFixed(2)}%` : '—'}` },
                { k: 'TV Debt / Equity', v: tvFundamentals?.debt_to_equity != null ? Number(tvFundamentals.debt_to_equity).toFixed(2) : '—' },
                { k: 'Core P/E (ex-1-off)', v: fairValueSummary?.core_pe != null ? `${Number(fairValueSummary.core_pe).toFixed(2)}x` : '—' },
                { k: 'Net One-Offs', v: oneOffFmt.short, title: oneOffFmt.exact },
              ].map((item) => (
                <div key={item.k} title={item.title} className={`${t.card} p-2`}>
                  <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>
                    {item.term ? <MetricLabel label={item.k} term={item.term} /> : item.k}
                  </span>
                  <strong className={item.v === 'Not reported' ? t.textMuted : t.textPrimary}>{item.v}</strong>
                </div>
              ))}
            </div>
            {(fairValueSummary?.valuation_guard_reason || score?.rating_note) && (
              <div className={`text-[10px] leading-relaxed font-mono ${isDark ? 'text-amber-300' : 'text-amber-800'} pt-1`}>
                <strong>Guard / Cap / Rating Note:</strong>{' '}
                {fairValueSummary?.valuation_guard_reason || score?.rating_note}
              </div>
            )}
            {fairValueSummary?.used_core_earnings && (
              <div className="text-[10px] font-mono text-amber-400" title={coreNpFmt.exact}>
                Core (ex-one-off) earnings adjustment active
                {fairValueSummary.core_net_profit != null ? ` · Core NP: ${coreNpFmt.short}` : ''}.
              </div>
            )}
          </div>
        </div>

        <div className={`${t.subCard} p-5 text-center flex flex-col justify-center items-center relative overflow-hidden space-y-4`}>
          <div className="absolute top-0 w-full h-1 bg-gradient-to-r from-blue-500 to-emerald-500" />
          <h4 className={`font-bold ${t.textHeading} uppercase tracking-widest text-xs`}>
            Automated Valuation Notice
          </h4>
          <p className={`text-[11px] ${t.textSecondary} font-mono text-justify leading-relaxed`}>
            {latest
              ? 'The Intrinsic Valuation Engine blends verified DB filings with Graham, NCAVPS, Lynch, DDM, Bank Justified P/B, Sector P/E, and ATR risk levels. Authoritative FV reflects post-blend bank and .X0000 voting adjustments.'
              : 'Full verified PDF report extraction is pending for this company. Estimates shown with TV Est. badges use TradingView TTM/FQ snapshots and DB price/ATR until an annual report is verified.'}
          </p>
          {!latest && (
            <button
              type="button"
              onClick={onAddReport}
              className={`${t.primaryBtn} px-4 py-2 text-[11px] font-bold uppercase tracking-wider cursor-pointer`}
            >
              Add Annual Report Data
            </button>
          )}
          <div className={`${getBadgeClass('blue', isDark)} rounded-[var(--r-btn)] text-[10px] px-3 py-2 uppercase font-bold italic tracking-wider`}>
            For Personal Research Only. Not Financial Advice.
          </div>
        </div>
      </div>
    </SectionCard>
  );
}
