import { useMemo, useState } from 'react';
import { Pencil } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getChartTheme } from '../../lib/theme.js';
import { useThemeTokens } from '../../theme.js';
import type { FinancialData } from '../../types.js';
import { countMissingCoreFields } from '../ReportCompletenessModal.js';
import { AuditDrawer } from '../ui/MetricHelp.js';

interface ExplorerFinancialsTabProps {
  selectedSymbol: string;
  rawSector: string;
  isFinSector: boolean;
  historicalData: FinancialData[];
  finPeriodFilter: 'Annual' | 'Quarterly' | 'All';
  setFinPeriodFilter: (v: 'Annual' | 'Quarterly' | 'All') => void;
  finLevelFilter: 'Group' | 'Company';
  setFinLevelFilter: (v: 'Group' | 'Company') => void;
  finUnit: 'Mn' | 'K';
  setFinUnit: (v: 'Mn' | 'K') => void;
  onlyNeedsUnitConfirm: boolean;
  setOnlyNeedsUnitConfirm: (v: boolean) => void;
  tickerSyncStatus?: { pending: number; failed: number };
  onEditReport: (report: FinancialData) => void;
  onAddReport: () => void;
}

interface RowDef {
  key: keyof FinancialData;
  label: string;
  kind: 'unit' | 'num' | 'int' | 'pct';
  highlight?: boolean;
}

const IS_ROWS: RowDef[] = [
  { key: 'total_revenue', label: 'Total Revenue', kind: 'unit', highlight: true },
  { key: 'net_interest_income', label: 'Net Interest Income', kind: 'unit', highlight: true },
  { key: 'cost_of_sales', label: 'Cost of Sales', kind: 'unit' },
  { key: 'gross_profit', label: 'Gross Profit', kind: 'unit' },
  { key: 'results_from_operating_activities', label: 'Operating Profit (EBIT)', kind: 'unit', highlight: true },
  { key: 'ebit', label: 'EBIT (Reported)', kind: 'unit' },
  { key: 'finance_income', label: 'Finance Income', kind: 'unit' },
  { key: 'interest_expense', label: 'Interest Expense', kind: 'unit' },
  { key: 'fair_value_gains', label: 'Fair Value Gains / (Losses)', kind: 'unit' },
  { key: 'impairment_charges', label: 'Impairment Charges', kind: 'unit' },
  { key: 'depreciation_amortization', label: 'Depreciation & Amort.', kind: 'unit' },
  { key: 'profit_before_tax', label: 'Profit Before Tax', kind: 'unit' },
  { key: 'income_tax_expense', label: 'Income Tax Expense', kind: 'unit' },
  { key: 'net_profit', label: 'Net Profit', kind: 'unit', highlight: true },
  { key: 'profit_attributable_to_parent', label: 'Profit Attr. to Parent', kind: 'unit' },
];

const BS_ROWS: RowDef[] = [
  { key: 'total_assets', label: 'Total Assets', kind: 'unit', highlight: true },
  { key: 'total_current_assets', label: 'Current Assets', kind: 'unit' },
  { key: 'inventories', label: 'Inventories', kind: 'unit' },
  { key: 'trade_receivables', label: 'Trade Receivables', kind: 'unit' },
  { key: 'cash_at_end', label: 'Cash & Equivalents (End)', kind: 'unit' },
  { key: 'total_equity', label: 'Total Equity', kind: 'unit', highlight: true },
  { key: 'equity_attributable_to_parent', label: 'Equity Attr. to Parent', kind: 'unit' },
  { key: 'non_controlling_interest', label: 'Non-Controlling Interest', kind: 'unit' },
  { key: 'stated_capital', label: 'Stated Capital', kind: 'unit' },
  { key: 'retained_earnings', label: 'Retained Earnings', kind: 'unit' },
  { key: 'total_liabilities', label: 'Total Liabilities', kind: 'unit', highlight: true },
  { key: 'total_current_liabilities', label: 'Current Liabilities', kind: 'unit' },
  { key: 'total_non_current_liabilities', label: 'Non-Current Liabilities', kind: 'unit' },
  { key: 'short_term_debt', label: 'Short-Term Debt', kind: 'unit' },
  { key: 'long_term_debt', label: 'Long-Term Debt', kind: 'unit' },
  { key: 'lease_liabilities', label: 'Lease Liabilities', kind: 'unit' },
  { key: 'total_debt', label: 'Total Debt', kind: 'unit', highlight: true },
];

const CF_ROWS: RowDef[] = [
  { key: 'operating_cash_flow', label: 'Operating Cash Flow', kind: 'unit', highlight: true },
  { key: 'investing_cash_flow', label: 'Investing Cash Flow', kind: 'unit' },
  { key: 'financing_cash_flow', label: 'Financing Cash Flow', kind: 'unit' },
  { key: 'capex', label: 'CapEx', kind: 'unit' },
  { key: 'free_cash_flow', label: 'Free Cash Flow', kind: 'unit', highlight: true },
  { key: 'dividends_paid', label: 'Dividends Paid', kind: 'unit' },
];

const PER_SHARE_BANK_ROWS: RowDef[] = [
  { key: 'eps_basic', label: 'EPS (Basic)', kind: 'num', highlight: true },
  { key: 'eps_diluted', label: 'EPS (Diluted)', kind: 'num' },
  { key: 'dps', label: 'DPS (Dividends / Sh)', kind: 'num' },
  { key: 'net_asset_value_per_share', label: 'NAVPS', kind: 'num', highlight: true },
  { key: 'shares_outstanding', label: 'Shares Outstanding', kind: 'int' },
  { key: 'npl_ratio', label: 'NPL Ratio %', kind: 'pct' },
  { key: 'capital_adequacy_ratio', label: 'CAR %', kind: 'pct' },
];

function periodRank(p: string) {
  return p === 'Annual' ? 5 : p === 'Q4' ? 4 : p === 'Q3' ? 3 : p === 'Q2' ? 2 : p === 'Q1' ? 1 : 0;
}

export default function ExplorerFinancialsTab({
  selectedSymbol,
  rawSector,
  isFinSector,
  historicalData,
  finPeriodFilter,
  setFinPeriodFilter,
  finLevelFilter,
  setFinLevelFilter,
  finUnit,
  setFinUnit,
  onlyNeedsUnitConfirm,
  setOnlyNeedsUnitConfirm,
  tickerSyncStatus,
  onEditReport,
  onAddReport,
}: ExplorerFinancialsTabProps) {
  const t = useThemeTokens();
  const chart = getChartTheme(t.isDark ? 'dark' : 'light');
  const [viewMode, setViewMode] = useState<'statements' | 'compact'>('statements');
  const [rawPeriodId, setRawPeriodId] = useState<string>('');
  const [rawSearch, setRawSearch] = useState('');

  const sortedHistory = useMemo(() => {
    return [...historicalData].sort((a, b) => {
      if (b.fiscal_year !== a.fiscal_year) return b.fiscal_year - a.fiscal_year;
      const pr = periodRank(b.period_type) - periodRank(a.period_type);
      if (pr !== 0) return pr;
      return (b.period_end_date || '').localeCompare(a.period_end_date || '');
    });
  }, [historicalData]);

  const unconfirmedCount = sortedHistory.filter(
    (d) => d.needs_unit_confirmation || d.units_source === 'legacy_unverified'
  ).length;

  const filteredReports = useMemo(() => {
    return sortedHistory.filter((r) => {
      if (onlyNeedsUnitConfirm && !(r.needs_unit_confirmation || r.units_source === 'legacy_unverified')) {
        return false;
      }
      if (finPeriodFilter === 'Annual' && r.period_type !== 'Annual') return false;
      if (finPeriodFilter === 'Quarterly' && r.period_type === 'Annual') return false;
      if (r.reporting_level !== finLevelFilter) return false;
      return true;
    });
  }, [sortedHistory, onlyNeedsUnitConfirm, finPeriodFilter, finLevelFilter]);

  const fmtUnit = (val: unknown): string => {
    const n = Number(val);
    if (val == null || val === '' || !Number.isFinite(n)) return '—';
    const div = finUnit === 'Mn' ? 1_000_000 : 1_000;
    return (n / div).toLocaleString('en-US', {
      maximumFractionDigits: finUnit === 'Mn' ? 1 : 0,
      minimumFractionDigits: finUnit === 'Mn' ? 1 : 0,
    });
  };
  const fmtNum = (val: unknown, digits = 2): string => {
    const n = Number(val);
    if (val == null || val === '' || !Number.isFinite(n)) return '—';
    return n.toFixed(digits);
  };
  const fmtCell = (r: FinancialData, def: RowDef): string => {
    const val = r[def.key];
    if (def.kind === 'unit') return fmtUnit(val);
    if (def.kind === 'pct') {
      const n = Number(val);
      return val == null || !Number.isFinite(n) ? '—' : `${n.toFixed(2)}%`;
    }
    if (def.kind === 'int') {
      const n = Number(val);
      return val == null || !Number.isFinite(n) ? '—' : n.toLocaleString('en-US', { maximumFractionDigits: 0 });
    }
    return fmtNum(val, 2);
  };

  const trustBadgeClass = (method?: string) => {
    switch (method) {
      case 'manual':
        return t.isDark ? 'bg-purple-500/15 border-purple-500/35 text-purple-300' : 'bg-purple-50 border-purple-300 text-purple-800';
      case 'ai_verified':
        return t.isDark ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300' : 'bg-emerald-50 border-emerald-300 text-emerald-800';
      case 'pdfplumber':
        return 'bg-[var(--accent-soft)] border-[var(--accent)]/35 text-[var(--accent-text)]';
      default:
        return t.isDark ? 'bg-slate-500/15 border-slate-500/35 text-slate-300' : 'bg-slate-100 border-slate-300 text-slate-700';
    }
  };

  const chartSeries = useMemo(() => {
    return [...filteredReports]
      .reverse()
      .slice(-10)
      .map((r) => {
        const topRaw = isFinSector ? r.net_interest_income ?? r.total_revenue : r.total_revenue;
        return {
          lbl: r.period_type === 'Annual' ? `FY${r.fiscal_year}` : `${r.fiscal_year} ${r.period_type}`,
          top: topRaw != null ? Number((topRaw / 1e6).toFixed(1)) : 0,
          np: r.net_profit != null ? Number((r.net_profit / 1e6).toFixed(1)) : 0,
        };
      });
  }, [filteredReports, isFinSector]);

  const rawReport =
    filteredReports.find((r) => r._id === rawPeriodId) ||
    filteredReports[0] ||
    sortedHistory[0] ||
    null;

  const rawEntries = useMemo(() => {
    if (!rawReport) return [];
    const q = rawSearch.trim().toLowerCase();
    return Object.entries(rawReport)
      .sort(([a], [b]) => a.localeCompare(b))
      .filter(([k]) => !q || k.toLowerCase().includes(q) || k.replace(/_/g, ' ').toLowerCase().includes(q));
  }, [rawReport, rawSearch]);

  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const renderSection = (id: string, title: string, rows: RowDef[]) => {
    const visibleRows = rows.filter(
      (def) => isFinSector || (def.key !== 'npl_ratio' && def.key !== 'capital_adequacy_ratio')
    );
    return (
      <div id={id} className={`border ${t.divider} rounded-[var(--r-card)] overflow-hidden scroll-mt-4`}>
        <div className={`px-3.5 py-2.5 ${t.cardHeader} text-[10px] font-bold uppercase tracking-wider ${t.textHeading} flex items-center justify-between`}>
          <span>{title}</span>
          <span className={`font-mono font-normal ${t.textMuted}`}>{visibleRows.length} rows</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px] font-mono border-collapse">
            <thead>
              <tr className={`border-b ${t.divider} ${t.textMuted}`}>
                <th
                  className={`sticky left-0 z-10 py-2 px-3.5 text-left font-sans font-semibold min-w-[205px] ${
                    t.isDark ? 'bg-[#14171d]' : 'bg-white'
                  }`}
                >
                  Line Item ({finUnit === 'Mn' ? 'Rs. Mn' : "Rs. '000"})
                </th>
                {filteredReports.map((r) => {
                  const missingCore = countMissingCoreFields(r, rawSector);
                  const isVerified = !r.needs_review && r.status === 'valid';
                  return (
                    <th key={r._id || `${r.fiscal_year}-${r.period_type}`} className="py-2 px-2.5 text-right whitespace-nowrap align-top">
                      <div className={`font-bold inline-flex items-center justify-end gap-1.5 ${t.textHeading}`}>
                        <span
                          className={`w-1.5 h-1.5 rounded-full shrink-0 ${isVerified ? 'bg-emerald-500' : 'bg-amber-400'}`}
                          title={isVerified ? 'Verified valid filing' : 'Needs review'}
                        />
                        <span>{r.fiscal_year} {r.period_type}</span>
                      </div>
                      <div className="mt-0.5 flex items-center justify-end gap-1">
                        <span
                          title={`units_source=${r.units_source || 'legacy_unverified'} | profile=${r.profile_used || '—'} | end=${r.period_end_date || '—'}`}
                          className={`px-1 py-0.2 rounded-[var(--r-badge)] border text-[8px] font-sans ${trustBadgeClass(r.verification_method)}`}
                        >
                          {r.verification_method || 'rule'}
                        </span>
                        {missingCore > 0 && (
                          <span className="px-1 py-0.2 rounded-[var(--r-badge)] border border-amber-500/35 bg-amber-500/15 text-amber-400 text-[8px] font-sans">
                            {missingCore}m
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => onEditReport(r)}
                          title="Edit / Inspect Report"
                          className={`p-0.5 rounded hover:opacity-80 ${t.textMuted}`}
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((def) => (
                <tr
                  key={String(def.key)}
                  className={`border-b ${t.divider} last:border-b-0 ${t.tableRowHover} ${
                    def.highlight
                      ? t.isDark ? 'bg-white/[0.03]' : 'bg-slate-50/80'
                      : ''
                  }`}
                >
                  <td
                    className={`sticky left-0 z-10 py-1.5 px-3.5 text-left font-sans ${
                      def.highlight ? `font-bold ${t.textHeading}` : t.textSecondary
                    } ${t.isDark ? 'bg-[#111318]' : 'bg-white'}`}
                  >
                    {def.label}
                  </td>
                  {filteredReports.map((r) => (
                    <td
                      key={`${r._id || r.fiscal_year}-${String(def.key)}`}
                      className={`py-1.5 px-2.5 text-right tabular-nums whitespace-nowrap ${
                        def.highlight ? `font-bold ${t.textHeading}` : t.textPrimary
                      }`}
                    >
                      {fmtCell(r, def)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

  return (
    <div className={`${t.card} p-4 space-y-4`}>
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <div className="flex flex-wrap items-center gap-1.5">
          {(['Annual', 'Quarterly', 'All'] as const).map((pf) => (
            <button
              key={pf}
              type="button"
              onClick={() => setFinPeriodFilter(pf)}
              className={`px-3 py-1 rounded-[var(--r-btn)] text-xs font-semibold border transition-colors ${
                finPeriodFilter === pf ? 'accent-soft-btn' : t.secondaryBtn
              }`}
            >
              {pf}
            </button>
          ))}
          <span className={`mx-1 h-4 w-px ${t.isDark ? 'bg-white/10' : 'bg-slate-300'}`} />
          {(['Group', 'Company'] as const).map((b) => (
            <button
              key={b}
              type="button"
              onClick={() => setFinLevelFilter(b)}
              className={`px-3 py-1 rounded-[var(--r-btn)] text-xs font-semibold border transition-colors ${
                finLevelFilter === b ? 'accent-soft-btn' : t.secondaryBtn
              }`}
            >
              {b}
            </button>
          ))}
          {selectedSymbol && (() => {
            const failed = tickerSyncStatus?.failed ?? 0;
            const pending = tickerSyncStatus?.pending ?? 0;
            if (failed > 0) {
              return (
                <span className="ml-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border border-rose-500/40 bg-rose-500/15 text-rose-400">
                  Sync Failed ({failed})
                </span>
              );
            }
            if (pending > 0) {
              return (
                <span className="ml-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border border-amber-500/40 bg-amber-500/15 text-amber-400">
                  Pending ({pending})
                </span>
              );
            }
            return (
              <span className="ml-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border border-emerald-500/35 bg-emerald-500/10 text-emerald-400">
                Synced
              </span>
            );
          })()}
          {unconfirmedCount > 0 && (
            <label className={`ml-2 flex items-center gap-1.5 text-[10px] font-mono uppercase font-bold ${t.textSecondary} cursor-pointer`}>
              <input
                type="checkbox"
                checked={onlyNeedsUnitConfirm}
                onChange={(e) => setOnlyNeedsUnitConfirm(e.target.checked)}
                className="accent-amber-500"
              />
              Unconfirmed ({unconfirmedCount})
            </label>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode('statements')}
            className={`px-2.5 py-1 rounded-[var(--r-btn)] font-semibold border ${
              viewMode === 'statements' ? 'accent-soft-btn' : t.secondaryBtn
            }`}
          >
            Statements
          </button>
          <button
            type="button"
            onClick={() => setViewMode('compact')}
            className={`px-2.5 py-1 rounded-[var(--r-btn)] font-semibold border ${
              viewMode === 'compact' ? 'accent-soft-btn' : t.secondaryBtn
            }`}
          >
            Audit Table
          </button>
          <span className={`mx-1 h-4 w-px ${t.isDark ? 'bg-white/10' : 'bg-slate-300'}`} />
          <button
            type="button"
            onClick={() => setFinUnit('Mn')}
            className={`px-2.5 py-1 rounded-[var(--r-btn)] font-semibold border ${
              finUnit === 'Mn'
                ? t.isDark ? 'bg-white/20 text-white border-white/25' : 'bg-slate-800 text-white border-slate-800'
                : t.secondaryBtn
            }`}
          >
            Rs Mn
          </button>
          <button
            type="button"
            onClick={() => setFinUnit('K')}
            className={`px-2.5 py-1 rounded-[var(--r-btn)] font-semibold border ${
              finUnit === 'K'
                ? t.isDark ? 'bg-white/20 text-white border-white/25' : 'bg-slate-800 text-white border-slate-800'
                : t.secondaryBtn
            }`}
          >
            Rs &apos;000
          </button>
        </div>
      </div>

      {filteredReports.length > 0 && viewMode === 'statements' && (
        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
          <span className={`font-bold uppercase tracking-wider mr-1 ${t.textMuted}`}>Jump to:</span>
          {[
            ['fin-is', 'Income Statement'],
            ['fin-bs', 'Balance Sheet'],
            ['fin-cf', 'Cash Flow'],
            ['fin-ps', 'Per-Share & Sector'],
            ['fin-audit', 'Extraction Audit'],
          ].map(([id, lbl]) => (
            <button
              key={id}
              type="button"
              onClick={() => scrollToSection(id)}
              className={`${t.secondaryBtn} px-2 py-0.5 text-[10px] font-semibold`}
            >
              {lbl}
            </button>
          ))}
        </div>
      )}

      {filteredReports.length === 0 ? (
        <div className={`text-sm ${t.textMuted} py-10 text-center space-y-2`}>
          <div>
            No {finLevelFilter} {finPeriodFilter === 'All' ? '' : finPeriodFilter.toLowerCase() + ' '}reports available for {selectedSymbol}.
          </div>
          <button
            type="button"
            onClick={onAddReport}
            className={`${t.secondaryBtn} px-3 py-1.5 text-[11px] font-semibold`}
          >
            + Add Report
          </button>
        </div>
      ) : (
        <>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                <XAxis dataKey="lbl" stroke={chart.axis} fontSize={10} />
                <YAxis stroke={chart.axis} fontSize={10} />
                <RechartsTooltip
                  contentStyle={{
                    backgroundColor: chart.tooltipBg,
                    color: chart.tooltipText,
                    border: `1px solid ${chart.tooltipBorder}`,
                    borderRadius: '8px',
                    fontSize: 12,
                  }}
                />
                <Bar
                  dataKey="top"
                  name={isFinSector ? 'NII / Rev (Mn)' : 'Revenue (Mn)'}
                  fill={chart.linePrimary}
                  radius={[4, 4, 0, 0]}
                />
                <Bar dataKey="np" name="Net Profit (Mn)" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          {viewMode === 'statements' ? (
            <div className="space-y-3.5">
              {renderSection('fin-is', 'Income Statement', IS_ROWS)}
              {renderSection('fin-bs', 'Balance Sheet', BS_ROWS)}
              {renderSection('fin-cf', 'Cash Flow Statement', CF_ROWS)}
              {renderSection('fin-ps', 'Per-Share, Shares & Financial Sector Metrics', PER_SHARE_BANK_ROWS)}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono tabular-nums">
                <thead>
                  <tr className={`${t.textMuted} border-b ${t.divider} text-right`}>
                    <th className="py-2 pr-3 text-left font-sans">Period</th>
                    <th className="py-2 pr-3">{isFinSector ? 'NII / Rev' : 'Revenue'}</th>
                    {isFinSector && (
                      <>
                        <th className="py-2 pr-3">NPL%</th>
                        <th className="py-2 pr-3">CAR%</th>
                      </>
                    )}
                    <th className="py-2 pr-3">Net Profit</th>
                    <th className="py-2 pr-3">EPS</th>
                    <th className="py-2 pr-3">Assets</th>
                    <th className="py-2 pr-3">Equity</th>
                    <th className="py-2 pr-3">Total Debt</th>
                    <th className="py-2 pr-3">OCF</th>
                    <th className="py-2 pr-3">FCF</th>
                    <th className="py-2 pr-3">CapEx</th>
                    <th className="py-2 pr-3">Div Paid</th>
                    <th className="py-2 pr-3 text-left">Trust</th>
                    <th className="py-2 text-center">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredReports.map((r) => {
                    const missingCore = countMissingCoreFields(r, rawSector);
                    return (
                      <tr key={r._id} className={`border-b ${t.divider} ${t.tableRowHover} text-right transition-colors`}>
                        <td className={`py-2 pr-3 text-left whitespace-nowrap ${t.textPrimary}`}>
                          <div className="font-semibold">
                            {r.fiscal_year} {r.period_type}
                          </div>
                          {missingCore > 0 && (
                            <span className="inline-block mt-0.5 px-1.5 py-0.5 rounded-[var(--r-badge)] bg-amber-500/15 border border-amber-500/30 text-amber-300 text-[9px] font-sans font-semibold">
                              {missingCore} missing
                            </span>
                          )}
                        </td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>
                          {fmtUnit(isFinSector ? r.net_interest_income ?? r.total_revenue : r.total_revenue)}
                        </td>
                        {isFinSector && (
                          <>
                            <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.npl_ratio, 1)}</td>
                            <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.capital_adequacy_ratio, 1)}</td>
                          </>
                        )}
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.net_profit)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtNum(r.eps_basic)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_assets)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_equity)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.total_debt)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.operating_cash_flow)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.free_cash_flow)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.capex)}</td>
                        <td className={`py-2 pr-3 ${t.textPrimary}`}>{fmtUnit(r.dividends_paid)}</td>
                        <td className="py-2 pr-3 text-left whitespace-nowrap">
                          <span
                            title={`units_source=${r.units_source || 'legacy_unverified'} | profile=${r.profile_used || '—'}`}
                            className={`px-1.5 py-0.5 rounded-[var(--r-badge)] border text-[9px] ${trustBadgeClass(r.verification_method)}`}
                          >
                            {r.verification_method || 'rule'}
                          </span>
                          {r.has_derived_component && (
                            <span className="ml-1 text-[9px] text-amber-300" title="Derived BS component">*</span>
                          )}
                          {r.has_ytd_adjustment && (
                            <span className="ml-1 text-[9px] text-blue-400" title="YTD-adjusted quarter">†</span>
                          )}
                        </td>
                        <td className="py-2 text-center whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => onEditReport(r)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-[var(--r-btn)] accent-soft-btn text-[10px] font-sans font-semibold"
                          >
                            <Pencil className="w-3 h-3" />
                            Edit / Inspect
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <AuditDrawer
            id="fin-audit"
            title="Extraction Audit, Provenance & All Raw Extracted Columns"
            countLabel={rawReport ? `${Object.keys(rawReport).length} columns` : undefined}
            searchable
            searchValue={rawSearch}
            onSearchChange={setRawSearch}
            searchPlaceholder="Filter raw column names..."
            rightMeta={rawReport ? `${rawReport.fiscal_year} ${rawReport.period_type} (${rawReport.reporting_level})` : ''}
          >
            {rawReport && (
              <div className="space-y-3 text-[11px] font-mono">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <select
                    aria-label="Select period to inspect"
                    value={rawReport._id || ''}
                    onChange={(e) => setRawPeriodId(e.target.value)}
                    className={`${t.subCard} px-2.5 py-1 text-[11px] border ${t.divider} ${t.textPrimary}`}
                  >
                    {filteredReports.map((r) => (
                      <option key={r._id} value={r._id}>
                        {r.fiscal_year} {r.period_type} · {r.reporting_level} · {r.extraction_status || r.status || '—'}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => onEditReport(rawReport)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--r-btn)] accent-soft-btn text-[10px] font-sans font-semibold"
                  >
                    <Pencil className="w-3 h-3" />
                    Edit / Inspect Selected
                  </button>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2 text-[10px]">
                  {[
                    ['Source Filename', rawReport.source_filename || 'Not linked'],
                    ['Period End Date', rawReport.period_end_date || '—'],
                    ['Months Covered', rawReport.months_covered ?? '—'],
                    ['FYE Month', rawReport.fiscal_year_end_month ?? '—'],
                    ['Units Mult / Source', `${rawReport.units_multiplier ?? '—'} / ${rawReport.units_source || '—'}`],
                    ['Extraction Status', rawReport.extraction_status || rawReport.status || '—'],
                    ['Profile Used', rawReport.profile_used || '—'],
                    ['LLM Assisted', rawReport.llm_assisted == null ? '—' : rawReport.llm_assisted ? 'Yes' : 'No'],
                    ['Sync Status', rawReport.sync_status || '—'],
                    ['Last Synced', rawReport.last_synced_at || '—'],
                    ['Verified At', rawReport.verified_at || '—'],
                    ['Updated At', rawReport.updated_at || '—'],
                  ].map(([k, v]) => (
                    <div key={String(k)} className={`${t.subCard} p-2 break-all`}>
                      <span className={`${t.textMuted} block uppercase font-sans text-[9px]`}>{String(k)}</span>
                      <strong className={t.textPrimary}>{String(v)}</strong>
                    </div>
                  ))}
                </div>

                {Array.isArray(rawReport.validation_issues) && rawReport.validation_issues.length > 0 && (
                  <div className="p-2.5 rounded-[var(--r-badge)] border border-amber-500/35 bg-amber-500/10 text-amber-300 text-[10px]">
                    <strong>Validation Issues:</strong> {rawReport.validation_issues.join(' | ')}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-1.5 max-h-[360px] overflow-auto pr-1">
                  {rawEntries.map(([k, v]) => {
                    const display =
                      v == null ? 'null' : typeof v === 'object' ? JSON.stringify(v) : String(v);
                    return (
                      <div key={k} className={`${t.subCard} px-2.5 py-1.5 text-[10px] break-all`}>
                        <div className={t.textMuted}>{k}</div>
                        <div className={v == null ? `${t.textMuted} italic` : t.textPrimary}>
                          {display}
                        </div>
                      </div>
                    );
                  })}
                  {rawEntries.length === 0 && (
                    <div className={`${t.textMuted} text-[10px]`}>No columns match &ldquo;{rawSearch}&rdquo;.</div>
                  )}
                </div>
              </div>
            )}
          </AuditDrawer>
        </>
      )}
    </div>
  );
}
