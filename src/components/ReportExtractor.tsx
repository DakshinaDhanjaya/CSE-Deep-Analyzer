import React, { useEffect, useState } from 'react';
import { CheckCircle, AlertCircle, AlertTriangle } from 'lucide-react';
import { FinancialData, UnitMultiplier, UnitsSource } from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';

const FIELD_DEFINITIONS: Array<{ key: keyof FinancialData; label: string; group: 'Core' | 'Extended (Optional)' }> = [
  { key: 'total_revenue', label: 'Total Revenue', group: 'Core' },
  { key: 'gross_profit', label: 'Gross Profit', group: 'Extended (Optional)' },
  { key: 'ebit', label: 'EBIT / Operating Profit', group: 'Extended (Optional)' },
  { key: 'interest_expense', label: 'Interest Expense', group: 'Extended (Optional)' },
  { key: 'net_profit', label: 'Net Profit', group: 'Core' },
  { key: 'eps_basic', label: 'Basic EPS', group: 'Core' },
  { key: 'dividends_per_share', label: 'Dividends per Share (DPS)', group: 'Extended (Optional)' },
  { key: 'shares_outstanding', label: 'Shares Outstanding', group: 'Extended (Optional)' },
  { key: 'total_assets', label: 'Total Assets', group: 'Core' },
  { key: 'total_current_assets', label: 'Current Assets', group: 'Extended (Optional)' },
  { key: 'total_current_liabilities', label: 'Current Liabilities', group: 'Extended (Optional)' },
  { key: 'total_non_current_liabilities', label: 'Non-Current Liabilities', group: 'Core' },
  { key: 'long_term_debt', label: 'Long-Term Debt', group: 'Extended (Optional)' },
  { key: 'total_liabilities', label: 'Total Liabilities', group: 'Core' },
  { key: 'total_equity', label: 'Total Equity', group: 'Core' },
  { key: 'retained_earnings', label: 'Retained Earnings', group: 'Extended (Optional)' },
  { key: 'operating_cash_flow', label: 'Operating Cash Flow', group: 'Core' },
  { key: 'cash_at_end', label: 'Cash at End', group: 'Core' },
  { key: 'net_interest_income', label: 'Net Interest Income (Banks)', group: 'Extended (Optional)' },
  { key: 'npl_ratio', label: 'NPL Ratio % (Banks)', group: 'Extended (Optional)' },
  { key: 'capital_adequacy_ratio', label: 'Capital Adequacy Ratio % (Banks)', group: 'Extended (Optional)' },
];

const UNIT_OPTIONS: Array<{ label: string; multiplier: UnitMultiplier }> = [
  { label: 'Rs.', multiplier: 1 },
  { label: "Rs. '000", multiplier: 1000 },
  { label: 'Rs. Mn', multiplier: 1000000 },
];

export default function ReportExtractor({ symbol, onSaved }: { symbol: string; onSaved: () => void }) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [fiscalYear, setFiscalYear] = useState(new Date().getFullYear() - 1);
  const [periodType, setPeriodType] = useState('Annual');
  const [reportingLevel, setReportingLevel] = useState('Group');
  const [unitsMultiplier, setUnitsMultiplier] = useState<UnitMultiplier>(1000);
  const [unitsSource, setUnitsSource] = useState<UnitsSource>('manual');
  const [unitWarning, setUnitWarning] = useState<string | null>(null);
  const [extractedData, setExtractedData] = useState<Partial<FinancialData>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!extractedData) {
      setUnitWarning(null);
      return;
    }
    const np = extractedData.net_profit;
    const eps = extractedData.eps_basic;
    if (np === undefined || eps === undefined || eps === 0) {
      setUnitWarning(null);
      return;
    }

    const timer = setTimeout(async () => {
      try {
        const res = await fetch('/api/financials/check-units', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            symbol,
            period: periodType,
            net_profit: extractedData.net_profit,
            total_equity: extractedData.total_equity,
            total_assets: extractedData.total_assets,
            eps: extractedData.eps_basic,
            shares_outstanding: extractedData.shares_outstanding,
          }),
        });
        if (!res.ok) return;
        const check = await res.json();
        if (check.status === 'detected' && check.multiplier && check.multiplier !== unitsMultiplier) {
          const detectedLabel = UNIT_OPTIONS.find((u) => u.multiplier === check.multiplier)?.label ?? `x${check.multiplier}`;
          const selectedLabel = UNIT_OPTIONS.find((u) => u.multiplier === unitsMultiplier)?.label ?? `x${unitsMultiplier}`;
          setUnitWarning(
            `Unit sanity check suggests ${detectedLabel} instead of ${selectedLabel} (${check.reason}).`
          );
        } else {
          setUnitWarning(null);
        }
      } catch {
        setUnitWarning(null);
      }
    }, 350);

    return () => clearTimeout(timer);
  }, [
    symbol,
    periodType,
    unitsMultiplier,
    extractedData?.net_profit,
    extractedData?.total_equity,
    extractedData?.total_assets,
    extractedData?.eps_basic,
    extractedData?.shares_outstanding,
  ]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!extractedData) return;
    setSaving(true);
    setError(null);

    let needsReview = false;
    const a = Number(extractedData.total_assets) || 0;
    const eVal = Number(extractedData.total_equity) || 0;
    const cl = Number(extractedData.total_current_liabilities) || 0;
    const ncl = Number(extractedData.total_non_current_liabilities) || 0;
    const explicitL = Number(extractedData.total_liabilities) || 0;
    const l = explicitL > 0 ? explicitL : cl + ncl;

    if (a > 0 && l > 0 && Math.abs(a - (eVal + l)) / a > 0.05) {
      needsReview = true;
    }

    const payload = {
      ...extractedData,
      company_symbol: symbol,
      fiscal_year: fiscalYear,
      period_type: periodType,
      reporting_level: reportingLevel,
      units_multiplier: unitsMultiplier,
      units_source: unitsSource,
      needs_review: needsReview,
    };

    try {
      const res = await fetch('/api/financials', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      const text = await res.text();
      let resData: any;
      try {
        resData = JSON.parse(text);
      } catch {
        throw new Error('Invalid response from server when saving');
      }

      if (!res.ok || resData.error) throw new Error(resData.error || 'Failed to save report');

      setExtractedData({});
      setUnitWarning(null);
      onSaved();
    } catch (err: any) {
      setError(err.message || 'Failed to save data to DB');
    } finally {
      setSaving(false);
    }
  };

  const updateField = (key: keyof FinancialData, raw: string) => {
    setExtractedData((prev) => {
      const next: Partial<FinancialData> = { ...(prev || {}) };
      if (raw.trim() === '') {
        delete next[key];
      } else {
        const parsed = Number(raw);
        if (Number.isFinite(parsed)) {
          (next as any)[key] = parsed;
        }
      }
      return next;
    });
  };

  return (
    <div className={`${t.card} overflow-hidden flex flex-col col-span-1`}>
      <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
        <h2 className={`text-xs font-bold uppercase ${t.heading}`}>Manual Financial Report Entry</h2>
      </div>

      <div className="p-4 flex flex-col gap-4">
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div>
            <label className={`mb-1 block ${t.microLabel}`}>Fiscal Year</label>
            <input
              type="number"
              value={fiscalYear}
              onChange={(e) => setFiscalYear(Number(e.target.value))}
              className={`px-2.5 py-1.5 text-xs font-mono w-full ${t.input}`}
            />
          </div>
          <div>
            <label className={`mb-1 block ${t.microLabel}`}>Period</label>
            <select
              value={periodType}
              onChange={(e) => setPeriodType(e.target.value)}
              className={`px-2.5 py-1.5 text-xs font-mono w-full ${t.input}`}
            >
              <option>Annual</option>
              <option>Q1</option>
              <option>Q2</option>
              <option>Q3</option>
              <option>Q4</option>
            </select>
          </div>
          <div>
            <label className={`mb-1 block ${t.microLabel}`}>Level</label>
            <select
              value={reportingLevel}
              onChange={(e) => setReportingLevel(e.target.value)}
              className={`px-2.5 py-1.5 text-xs font-mono w-full ${t.input}`}
            >
              <option>Group</option>
              <option>Company</option>
            </select>
          </div>
          <div>
            <label className={`mb-1 block ${t.microLabel}`}>
              Statement Units *
            </label>
            <select
              value={unitsMultiplier}
              onChange={(e) => {
                setUnitsMultiplier(Number(e.target.value) as UnitMultiplier);
                setUnitsSource('manual');
              }}
              className={`px-2.5 py-1.5 text-xs font-mono w-full ${t.input}`}
            >
              {UNIT_OPTIONS.map((u) => (
                <option key={u.multiplier} value={u.multiplier}>
                  {u.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {error && (
          <div className={`p-3 border rounded-lg flex items-start gap-2 font-mono text-[11px] ${getBadgeClass('rose', isDark)}`}>
            <AlertCircle size={14} className="shrink-0 mt-0.5" />
            <p className="font-bold uppercase tracking-wide">{error}</p>
          </div>
        )}

        <form onSubmit={handleSave} className={`border-t ${t.border} pt-4 mt-2`}>
          <div className="flex justify-between items-center mb-3">
            <h4 className={`font-bold text-[11px] uppercase flex items-center gap-1 ${isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>
              <CheckCircle size={14} /> Enter Fields (Scaled by x{unitsMultiplier.toLocaleString()} to full Rs. on save)
            </h4>
            <button
              type="button"
              onClick={() => setExtractedData({})}
              className={`text-[10px] font-mono uppercase px-2 py-1 ${t.secondaryBtn}`}
            >
              Clear Form
            </button>
          </div>

            {unitWarning && (
              <div className={`mb-3 p-3 border rounded-lg font-mono text-[11px] flex items-start gap-2 ${getBadgeClass('amber', isDark)}`}>
                <AlertTriangle size={14} className="shrink-0 mt-0.5" />
                <span>{unitWarning}</span>
              </div>
            )}

            {(['Core', 'Extended (Optional)'] as const).map((groupName) => (
              <div key={groupName} className="mb-4">
                <div className={`${t.microLabel} border-b ${t.border} pb-1 mb-2`}>
                  {groupName}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2">
                  {FIELD_DEFINITIONS.filter((f) => f.group === groupName).map((field) => {
                    const val = (extractedData as any)[field.key];
                    return (
                      <div
                        key={String(field.key)}
                        className={`flex justify-between items-center text-[11px] border-b ${t.border} pb-1.5`}
                      >
                        <label className={`font-mono uppercase font-bold ${t.muted}`}>
                          {field.label}
                        </label>
                        <input
                          type="number"
                          step="any"
                          placeholder="Optional"
                          value={val === undefined || val === null ? '' : val}
                          onChange={(e) => updateField(field.key, e.target.value)}
                          className={`text-right font-mono font-bold w-32 px-2 py-1 ${t.input}`}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={saving}
                className={`px-5 py-2.5 text-[11px] uppercase tracking-widest disabled:opacity-50 ${t.primaryBtn}`}
              >
                {saving ? 'COMMITTING...' : 'SAVE TO DATABASE'}
              </button>
            </div>
          </form>
      </div>
    </div>
  );
}
