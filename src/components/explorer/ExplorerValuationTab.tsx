import { extractQuantInsights, fmtDecPct, fmtMult } from '../../lib/quantInsights.js';
import { getBadgeClass, useThemeTokens } from '../../theme.js';
import type {
  ExplorerValuationInputs,
  FairValueSummary,
  FinancialData,
  MacroImpactSummary,
  ScoreRecord,
} from '../../types.js';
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

function fmtCompactLkr(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const abs = Math.abs(v);
  if (abs >= 1e9) return `Rs. ${(v / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `Rs. ${(v / 1e6).toFixed(1)}M`;
  return `Rs. ${v.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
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
    score?.fair_value_source ??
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
      value: fairValueSummary?.valuation_models?.graham?.value ?? null,
      source: fairValueSummary?.valuation_models?.graham?.source ?? null,
      note: isFinancialSector ? 'Excluded for Financials (Excess ROE & Justified P/B used)' : 'sqrt(22.5 × EPS × BVPS)',
      excluded: isFinancialSector,
    },
    {
      name: 'NCAVPS (Net-Net)',
      value: fairValueSummary?.valuation_models?.ncavps?.value ?? null,
      source: fairValueSummary?.valuation_models?.ncavps?.source ?? null,
      note: '(Current Assets − Total Liabilities) / Shares',
      excluded: isFinancialSector,
    },
    {
      name: 'Peter Lynch Fair Value',
      value: fairValueSummary?.valuation_models?.lynch?.value ?? null,
      source: fairValueSummary?.valuation_models?.lynch?.source ?? null,
      note: 'EPS × sustainable growth & yield multiple',
      excluded: false,
    },
    {
      name: 'Dividend Discount (DDM)',
      value: fairValueSummary?.valuation_models?.ddm?.value ?? null,
      source: fairValueSummary?.valuation_models?.ddm?.source ?? null,
      note: 'DPS × (1 + g) / (Ke − g)',
      excluded: false,
    },
    {
      name: 'Bank Justified P/B',
      value: justifiedPbFv,
      source: fairValueSummary?.valuation_models?.justified_pb?.source ?? (q.bankJustifiedPb != null ? 'DB' : null),
      note: q.bankJustifiedPb != null ? `Justified P/B ${q.bankJustifiedPb.toFixed(2)}× × BVPS` : 'Gordon-style (ROE − g) / (Ke − g)',
      excluded: !isFinancialSector && justifiedPbFv == null,
    },
    {
      name: 'Sector P/E Anchor',
      value: sectorPeModel?.value ?? null,
      source: sectorPeModel?.source ?? null,
      note: 'Sector median P/E × normalized EPS',
      excluded: false,
    },
  ];

  // Visual horizontal scale bar combining Price, Intrinsic FV, Stop, and 1Y Macro Bear/Base/Bull
  const scalePoints = [
    refPrice,
    authFv,
    fairValueSummary?.stop_loss_atr,
    macroImpact?.macro_price_bear,
    macroImpact?.macro_price_base,
    macroImpact?.macro_price_bull,
  ].filter((x): x is number => x != null && Number.isFinite(x) && x > 0);
  const scaleMin = scalePoints.length > 0 ? Math.min(...scalePoints) * 0.92 : 0;
  const scaleMax = scalePoints.length > 0 ? Math.max(...scalePoints) * 1.08 : 1;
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

  return (
    <div className={`${t.card} flex flex-col overflow-hidden`}>
      <div className={`w-full p-4 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2`}>
        <div>
          <h2 className={`text-xs font-bold ${t.textHeading} uppercase tracking-wider`}>
            Intrinsic Valuation Engine &amp; 1Y Range Scale
          </h2>
          <p className={`text-[10px] font-mono ${t.textMuted}`}>
            Authoritative score Fair Value vs pre-blend models vs 1Y Macro-Conditioned Range (≠ Intrinsic FV)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {authSource && <StatusBadge variant={authSource === 'DB' ? 'emerald' : 'blue'}>{authSource}</StatusBadge>}
          {valuationInputs?.is_non_voting_discount && (
            <StatusBadge variant="amber">.X0000 0.85× Discount</StatusBadge>
          )}
          <StatusBadge
            variant={valuationStatus === 'Undervalued' ? 'emerald' : valuationStatus === 'Overvalued' ? 'red' : 'slate'}
          >
            {valuationStatus}
          </StatusBadge>
        </div>
      </div>

      <div className="p-5 w-full space-y-5">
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
            <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Margin of Safety</span>
            <strong
              className={`text-sm ${
                (authMos ?? 0) >= 15
                  ? isDark ? 'text-emerald-400' : 'text-emerald-700'
                  : (authMos ?? 0) <= -15
                    ? isDark ? 'text-rose-400' : 'text-rose-700'
                    : t.textPrimary
              }`}
            >
              {authMos != null ? `${authMos >= 0 ? '+' : ''}${authMos.toFixed(1)}%` : '—'}
            </strong>
            {baseMos != null && (
              <span className={`block text-[9px] ${t.textMuted}`}>
                Base MoS: {baseMos >= 0 ? '+' : ''}{baseMos.toFixed(1)}%
              </span>
            )}
          </div>
          <div className={`${t.subCard} p-3`}>
            <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>Market Cap</span>
            <strong className={`text-sm ${t.textHeading}`}>
              {marketCapVal && marketCapVal > 0 ? `Rs. ${(marketCapVal / 1e9).toFixed(2)}B` : '—'}
            </strong>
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
              {fairValueSummary?.valuation_confidence || '—'} conf
            </span>
          </div>
        </div>

        {scalePoints.length >= 2 && (
          <div className={`${t.subCard} p-4 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
              <span className={`font-sans font-bold uppercase tracking-wider ${t.textHeading}`}>
                Price vs Intrinsic FV vs 1Y Macro Range <span className="font-normal normal-case opacity-75">(≠ Intrinsic FV)</span>
              </span>
              <div className="flex flex-wrap items-center gap-3">
                {curPos != null && <span className="text-blue-400 font-semibold">● Price {fmtRs(refPrice)}</span>}
                {fvPos != null && <span className="text-emerald-400 font-semibold">◆ FV {fmtRs(authFv)}</span>}
                {stopPos != null && <span className="text-amber-400">▲ Stop {fmtRs(fairValueSummary?.stop_loss_atr)}</span>}
                {macroImpact?.macro_price_bear != null && macroImpact?.macro_price_bull != null && (
                  <span className={t.textMuted}>
                    Range: {fmtRs(macroImpact.macro_price_bear)} – {fmtRs(macroImpact.macro_price_bull)}
                  </span>
                )}
              </div>
            </div>
            <div className={`relative h-5 rounded-full overflow-hidden border ${t.divider} ${isDark ? 'bg-slate-900' : 'bg-slate-200'}`}>
              {bearPos != null && bullPos != null && bullPos > bearPos && (
                <div
                  className="absolute top-1 bottom-1 rounded-full bg-gradient-to-r from-rose-500/50 via-slate-400/50 to-emerald-500/50"
                  style={{ left: `${bearPos}%`, width: `${bullPos - bearPos}%` }}
                />
              )}
              {basePos != null && (
                <div
                  title={`1Y Macro Base: ${fmtRs(macroImpact?.macro_price_base)}`}
                  className={`absolute top-0 bottom-0 w-0.5 ${isDark ? 'bg-slate-300' : 'bg-slate-700'}`}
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
                  className="absolute top-0.5 bottom-0.5 w-2.5 -ml-1 rounded-full bg-blue-500 border border-white"
                  style={{ left: `${curPos}%` }}
                />
              )}
              {fvPos != null && (
                <div
                  title={`Authoritative Intrinsic FV: ${fmtRs(authFv)}`}
                  className="absolute top-0 bottom-0 w-2 -ml-1 bg-emerald-400 border border-slate-900"
                  style={{ left: `${fvPos}%` }}
                />
              )}
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 space-y-4">
            <div className={`border ${t.divider} rounded-xl overflow-hidden`}>
              <div className={`px-3 py-2 ${t.cardHeader} flex justify-between items-center text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}>
                <span>Multi-Model Valuation Breakdown</span>
                {signalReportPeriod && <span className={`font-mono font-normal ${t.textMuted}`}>{signalReportPeriod}</span>}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-[11px] font-mono">
                  <thead>
                    <tr className={`border-b ${t.divider} ${t.textMuted} text-right`}>
                      <th className="py-2 px-3 text-left font-sans">Model</th>
                      <th className="py-2 px-2">Estimate</th>
                      <th className="py-2 px-2 text-center">Source</th>
                      <th className="py-2 px-3 text-left font-sans">Basis / Exclusion</th>
                    </tr>
                  </thead>
                  <tbody>
                    {models.map((m) => (
                      <tr key={m.name} className={`border-b ${t.divider} last:border-b-0 ${t.tableRowHover}`}>
                        <td className={`py-2 px-3 text-left font-sans font-semibold ${t.textPrimary}`}>{m.name}</td>
                        <td className={`py-2 px-2 text-right tabular-nums font-bold ${m.excluded ? t.textMuted : t.textHeading}`}>
                          {m.excluded ? 'N/A' : fmtRs(m.value)}
                        </td>
                        <td className="py-2 px-2 text-center">
                          {m.source ? (
                            <StatusBadge variant={m.source === 'DB' ? 'emerald' : 'blue'} className="text-[8px]">
                              {m.source}
                            </StatusBadge>
                          ) : (
                            <span className={t.textMuted}>—</span>
                          )}
                        </td>
                        <td className={`py-2 px-3 text-left font-sans text-[10px] ${t.textMuted}`}>{m.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className={`${t.subCard} p-3.5 space-y-2`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className={`text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}>
                  Exact Valuation Inputs &amp; Cost of Equity Anchors
                </h3>
                <span className={`text-[10px] font-mono ${t.textMuted}`}>Sector: {rawSector || 'Unknown'}</span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono tabular-nums">
                {[
                  ['CBSL Rf Used', fmtDecPct(q.tbillRfUsed ?? valuationInputs?.tbill_rf_used ?? null, 2)],
                  ['Configured Rf', fmtDecPct(valuationInputs?.risk_free_rate ?? null, 2)],
                  ['Market Risk Prem.', fmtDecPct(valuationInputs?.market_risk_premium ?? null, 2)],
                  ['Cost of Equity (Ke)', fmtDecPct(q.costOfEquity ?? valuationInputs?.cost_of_equity ?? null, 2)],
                  ['Beta', valuationInputs?.beta != null ? Number(valuationInputs.beta).toFixed(2) : tvFundamentals?.beta != null ? Number(tvFundamentals.beta).toFixed(2) : '—'],
                  ['5Y Median ROE', q.roe5yMedian != null ? `${q.roe5yMedian.toFixed(1)}%` : '—'],
                  ['Bank Justified P/B', fmtMult(q.bankJustifiedPb ?? valuationInputs?.bank_justified_pb ?? null, 2)],
                  ['EY Spread vs T-Bill', fmtDecPct(q.eySpreadVsTbill ?? valuationInputs?.ey_spread_vs_tbill ?? null, 1, true)],
                  [`Implied EPS (${epsSource || '—'})`, effEpsVal != null ? fmtRs(effEpsVal) : '—'],
                  [`Implied BVPS (${bvpsSource || '—'})`, effBvpsVal != null ? fmtRs(effBvpsVal) : '—'],
                  ['P/E (Model)', fairValueSummary?.pe_ratio != null ? `${Number(fairValueSummary.pe_ratio).toFixed(2)}x` : '—'],
                  ['P/B (Model)', fairValueSummary?.pb_ratio != null ? `${Number(fairValueSummary.pb_ratio).toFixed(2)}x` : '—'],
                  ['TV ROE / Div %', `${tvFundamentals?.return_on_equity != null ? `${Number(tvFundamentals.return_on_equity).toFixed(1)}%` : '—'} / ${tvFundamentals?.dividends_yield != null ? `${Number(tvFundamentals.dividends_yield).toFixed(2)}%` : '—'}`],
                  ['TV Debt / Equity', tvFundamentals?.debt_to_equity != null ? Number(tvFundamentals.debt_to_equity).toFixed(2) : '—'],
                  ['Core P/E (ex-1-off)', fairValueSummary?.core_pe != null ? `${Number(fairValueSummary.core_pe).toFixed(2)}x` : '—'],
                  ['Net One-Offs', fmtCompactLkr(valuationInputs?.total_one_off_net_lkr)],
                ].map(([k, v]) => (
                  <div key={String(k)} className={`${t.card} p-2`}>
                    <span className={`${t.textMuted} block text-[9px] font-sans uppercase`}>{String(k)}</span>
                    <strong className={t.textPrimary}>{String(v)}</strong>
                  </div>
                ))}
              </div>
              {(fairValueSummary?.valuation_guard_reason || score?.rating_note) && (
                <div className={`text-[10px] font-mono ${isDark ? 'text-amber-300' : 'text-amber-800'} pt-1`}>
                  <strong>Guard / Rating Note:</strong>{' '}
                  {fairValueSummary?.valuation_guard_reason || score?.rating_note}
                </div>
              )}
              {fairValueSummary?.used_core_earnings && (
                <div className="text-[10px] font-mono text-amber-400">
                  Core (ex-one-off) earnings adjustment active
                  {fairValueSummary.core_net_profit != null ? ` · Core NP: ${fmtCompactLkr(fairValueSummary.core_net_profit)}` : ''}.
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
            <div className={`${getBadgeClass('blue', isDark)} rounded-lg text-[10px] px-3 py-2 uppercase font-bold italic tracking-wider`}>
              For Personal Research Only. Not Financial Advice.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
