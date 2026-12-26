import { useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { fmtUnitValue } from '../../lib/format.ts';
import type { ReportRow } from '../../types.ts';

interface CompanyFinancialsTabProps {
  symbol: string;
  finSector: boolean;
  reports: ReportRow[];
}

interface RowDef {
  key: keyof ReportRow;
  label: string;
  kind: 'unit' | 'num' | 'int' | 'pct';
  highlight?: boolean;
}

const IS_ROWS: RowDef[] = [
  { key: 'revenue', label: 'Revenue', kind: 'unit', highlight: true },
  { key: 'net_interest_income', label: 'Net Interest Income', kind: 'unit', highlight: true },
  { key: 'cost_of_sales', label: 'Cost of Sales', kind: 'unit' },
  { key: 'gross_profit', label: 'Gross Profit', kind: 'unit' },
  { key: 'results_from_operating_activities', label: 'Operating Profit', kind: 'unit', highlight: true },
  { key: 'ebit', label: 'EBIT', kind: 'unit' },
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
  { key: 'current_assets', label: 'Current Assets', kind: 'unit' },
  { key: 'inventories', label: 'Inventories', kind: 'unit' },
  { key: 'trade_receivables', label: 'Trade Receivables', kind: 'unit' },
  { key: 'cash_at_end', label: 'Cash & Equivalents', kind: 'unit' },
  { key: 'total_equity', label: 'Total Equity', kind: 'unit', highlight: true },
  { key: 'equity_attributable_to_parent', label: 'Equity Attr. to Parent', kind: 'unit' },
  { key: 'non_controlling_interest', label: 'Non-Controlling Interest', kind: 'unit' },
  { key: 'stated_capital', label: 'Stated Capital', kind: 'unit' },
  { key: 'retained_earnings', label: 'Retained Earnings', kind: 'unit' },
  { key: 'total_liabilities', label: 'Total Liabilities', kind: 'unit', highlight: true },
  { key: 'current_liabilities', label: 'Current Liabilities', kind: 'unit' },
  { key: 'non_current_liabilities', label: 'Non-Current Liabilities', kind: 'unit' },
  { key: 'short_term_debt', label: 'Short-Term Debt', kind: 'unit' },
  { key: 'long_term_debt', label: 'Long-Term Debt', kind: 'unit' },
  { key: 'lease_liabilities', label: 'Lease Liabilities', kind: 'unit' },
  { key: 'total_debt', label: 'Total Debt', kind: 'unit', highlight: true },
];

const CF_ROWS: RowDef[] = [
  { key: 'operating_cash_flow', label: 'Operating Cash Flow', kind: 'unit', highlight: true },
  { key: 'investing_cash_flow', label: 'Investing Cash Flow', kind: 'unit' },
  { key: 'financing_cash_flow', label: 'Financing Cash Flow', kind: 'unit' },
  { key: 'capex', label: 'Capital Expenditure (CapEx)', kind: 'unit' },
  { key: 'free_cash_flow', label: 'Free Cash Flow', kind: 'unit', highlight: true },
  { key: 'dividends_paid', label: 'Dividends Paid', kind: 'unit' },
];

const PS_ROWS: RowDef[] = [
  { key: 'eps', label: 'EPS (Basic)', kind: 'num', highlight: true },
  { key: 'eps_diluted', label: 'EPS (Diluted)', kind: 'num' },
  { key: 'dividends_per_share', label: 'Dividends Per Share (DPS)', kind: 'num' },
  { key: 'shares_outstanding', label: 'Shares Outstanding', kind: 'int' },
  { key: 'npl_ratio', label: 'NPL Ratio %', kind: 'pct' },
  { key: 'capital_adequacy_ratio', label: 'Capital Adequacy (CAR) %', kind: 'pct' },
];

function periodRank(p: string): number {
  return p === 'Annual' ? 5 : p === 'Q4' ? 4 : p === 'Q3' ? 3 : p === 'Q2' ? 2 : p === 'Q1' ? 1 : 0;
}

export default function CompanyFinancialsTab({ symbol, finSector, reports }: CompanyFinancialsTabProps) {
  const [periodFilter, setPeriodFilter] = useState<'Annual' | 'Quarterly' | 'All'>('Annual');
  const [basis, setBasis] = useState<'Group' | 'Company'>(() =>
    !reports.some((r) => r.level === 'Group') && reports.some((r) => r.level === 'Company') ? 'Company' : 'Group',
  );
  const [unit, setUnit] = useState<'Mn' | 'K'>('Mn');

  const filtered = useMemo(() => {
    return [...reports]
      .filter((r) => r.level === basis)
      .filter((r) => periodFilter === 'All' || (periodFilter === 'Annual' ? r.period === 'Annual' : r.period !== 'Annual'))
      .sort((a, b) => {
        if (b.fiscal_year !== a.fiscal_year) return b.fiscal_year - a.fiscal_year;
        return periodRank(b.period) - periodRank(a.period);
      });
  }, [reports, basis, periodFilter]);

  const chartSeries = useMemo(() => {
    return [...filtered]
      .reverse()
      .slice(-10)
      .map((r) => {
        const topRaw = finSector ? r.net_interest_income ?? r.revenue : r.revenue;
        return {
          lbl: r.period === 'Annual' ? `FY${r.fiscal_year}` : `${r.fiscal_year} ${r.period}`,
          top: topRaw != null ? Number((topRaw / 1e6).toFixed(1)) : 0,
          np: r.net_profit != null ? Number((r.net_profit / 1e6).toFixed(1)) : 0,
        };
      });
  }, [filtered, finSector]);

  const fmtCell = (r: ReportRow, def: RowDef): string => {
    const val = r[def.key];
    if (val == null || val === '') return '—';
    const n = Number(val);
    if (!Number.isFinite(n)) return '—';
    if (def.kind === 'unit') return fmtUnitValue(n, unit);
    if (def.kind === 'pct') return `${n.toFixed(2)}%`;
    if (def.kind === 'int') return n.toLocaleString('en-US', { maximumFractionDigits: 0 });
    return n.toFixed(2);
  };

  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const renderSection = (id: string, title: string, rows: RowDef[]) => {
    const visible = rows.filter((d) => finSector || (d.key !== 'npl_ratio' && d.key !== 'capital_adequacy_ratio'));
    return (
      <div id={id} className="border border-[var(--border-subtle)] rounded-xl overflow-hidden scroll-mt-16">
        <div className="px-3.5 py-2.5 bg-[var(--bg-inset)] border-b border-[var(--border-subtle)] flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)]">
          <span>{title}</span>
          <span className="font-mono font-normal text-[var(--text-muted)]">{unit === 'Mn' ? 'Rs. Mn' : "Rs. '000"}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px] font-mono border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                <th className="sticky left-0 z-10 py-2 px-3.5 text-left font-sans font-semibold min-w-[205px] bg-[var(--bg-surface)]">
                  Line Item
                </th>
                {filtered.map((r) => (
                  <th key={r.id} className="py-2 px-2.5 text-right whitespace-nowrap text-[var(--text-primary)]">
                    <div className="font-bold">{r.fiscal_year} {r.period}</div>
                    {r.period_end_date && (
                      <div className="text-[9px] font-normal text-[var(--text-muted)]">{r.period_end_date}</div>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((def) => (
                <tr
                  key={String(def.key)}
                  className={`border-b border-[var(--border-subtle)]/60 last:border-b-0 hover:bg-[var(--bg-hover)]/50 ${
                    def.highlight ? 'bg-[var(--bg-inset)]/60' : ''
                  }`}
                >
                  <td
                    className={`sticky left-0 z-10 py-1.5 px-3.5 text-left font-sans bg-[var(--bg-surface)] ${
                      def.highlight ? 'font-bold text-[var(--text-primary)]' : 'text-[var(--text-secondary)]'
                    }`}
                  >
                    {def.label}
                  </td>
                  {filtered.map((r) => (
                    <td
                      key={`${r.id}-${String(def.key)}`}
                      className={`py-1.5 px-2.5 text-right tabular-nums whitespace-nowrap ${
                        def.highlight ? 'font-bold text-[var(--text-primary)]' : 'text-[var(--text-primary)]/90'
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
    <div className="glass-card p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-subtle)]">
        <div className="flex flex-wrap items-center gap-1.5">
          {(['Annual', 'Quarterly', 'All'] as const).map((pf) => (
            <button
              key={pf}
              type="button"
              onClick={() => setPeriodFilter(pf)}
              className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                periodFilter === pf ? 'accent-soft-btn' : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
              }`}
            >
              {pf}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-[var(--border-subtle)]" />
          {(['Group', 'Company'] as const).map((b) => (
            <button
              key={b}
              type="button"
              onClick={() => setBasis(b)}
              className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                basis === b ? 'accent-soft-btn' : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
              }`}
            >
              {b}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1 text-xs">
          {(['Mn', 'K'] as const).map((u) => (
            <button
              key={u}
              type="button"
              onClick={() => setUnit(u)}
              className={`px-2.5 py-1 rounded-lg font-semibold border ${
                unit === u
                  ? 'bg-slate-800 text-white border-slate-700 dark:bg-white/20'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
              }`}
            >
              {u === 'Mn' ? 'Rs Mn' : "Rs '000"}
            </button>
          ))}
        </div>
      </div>

      {filtered.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
          <span className="font-bold uppercase tracking-wider text-[var(--text-muted)] mr-1">Jump to:</span>
          {[
            ['cw-fin-is', 'Income Statement'],
            ['cw-fin-bs', 'Balance Sheet'],
            ['cw-fin-cf', 'Cash Flow'],
            ['cw-fin-ps', 'Per-Share & Sector'],
          ].map(([id, lbl]) => (
            <button
              key={id}
              type="button"
              onClick={() => scrollTo(id)}
              className="px-2 py-0.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] font-semibold"
            >
              {lbl}
            </button>
          ))}
        </div>
      )}

      {filtered.length === 0 ? (
        <div className="text-sm text-[var(--text-muted)] py-10 text-center">
          No {basis} {periodFilter === 'All' ? '' : `${periodFilter.toLowerCase()} `}financial statements available for {symbol}.
        </div>
      ) : (
        <>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                <XAxis dataKey="lbl" stroke="#94a3b8" fontSize={10} />
                <YAxis stroke="#94a3b8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', borderRadius: '10px', fontSize: 12 }} />
                <Bar dataKey="top" name={finSector ? 'NII / Revenue (Mn)' : 'Revenue (Mn)'} fill="#38bdf8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="np" name="Net Profit (Mn)" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="space-y-3.5">
            {renderSection('cw-fin-is', 'Income Statement', IS_ROWS)}
            {renderSection('cw-fin-bs', 'Balance Sheet', BS_ROWS)}
            {renderSection('cw-fin-cf', 'Cash Flow Statement', CF_ROWS)}
            {renderSection('cw-fin-ps', 'Per-Share & Sector Metrics', PS_ROWS)}
          </div>
        </>
      )}
    </div>
  );
}
