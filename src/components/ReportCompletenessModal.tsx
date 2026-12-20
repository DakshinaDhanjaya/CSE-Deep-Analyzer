import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Loader2,
  Save,
  Sparkles,
  X,
} from 'lucide-react';
import type { FinancialData, UnitMultiplier } from '../types.js';
import { useThemeTokens } from '../theme.js';

type FieldGroupKey = 'income' | 'balance' | 'cashflow' | 'pershare' | 'bank';

interface FieldSpec {
  /** Backend DB column name accepted by PATCH /api/reports/{id} */
  dbKey: string;
  /** Key in FinancialData legacy shape */
  uiKey: keyof FinancialData;
  label: string;
  group: FieldGroupKey;
  /** If true, do NOT scale by unit multiplier (EPS, DPS, shares, ratios %) */
  unscaled?: boolean;
  suffix?: string;
}

const GROUP_META: Array<{ key: FieldGroupKey; title: string }> = [
  { key: 'income', title: 'Income Statement' },
  { key: 'balance', title: 'Balance Sheet' },
  { key: 'cashflow', title: 'Cash Flow' },
  { key: 'pershare', title: 'Per-Share & Share Count' },
  { key: 'bank', title: 'Banking / Financial Metrics' },
];

export const REPORT_FIELD_SPECS: FieldSpec[] = [
  // Income Statement
  { dbKey: 'revenue', uiKey: 'total_revenue', label: 'Revenue', group: 'income' },
  { dbKey: 'cost_of_sales', uiKey: 'cost_of_sales', label: 'Cost of Sales', group: 'income' },
  { dbKey: 'gross_profit', uiKey: 'gross_profit', label: 'Gross Profit', group: 'income' },
  { dbKey: 'results_from_operating_activities', uiKey: 'results_from_operating_activities', label: 'Operating Profit', group: 'income' },
  { dbKey: 'ebit', uiKey: 'ebit', label: 'EBIT', group: 'income' },
  { dbKey: 'finance_income', uiKey: 'finance_income', label: 'Finance Income', group: 'income' },
  { dbKey: 'interest_expense', uiKey: 'interest_expense', label: 'Interest Expense', group: 'income' },
  { dbKey: 'profit_before_tax', uiKey: 'profit_before_tax', label: 'Profit Before Tax', group: 'income' },
  { dbKey: 'income_tax_expense', uiKey: 'income_tax_expense', label: 'Income Tax Expense', group: 'income' },
  { dbKey: 'net_profit', uiKey: 'net_profit', label: 'Net Profit', group: 'income' },
  { dbKey: 'profit_attributable_to_parent', uiKey: 'profit_attributable_to_parent', label: 'Profit Attr. to Parent', group: 'income' },
  { dbKey: 'depreciation_amortization', uiKey: 'depreciation_amortization', label: 'Depreciation & Amort.', group: 'income' },
  { dbKey: 'fair_value_gains', uiKey: 'fair_value_gains', label: 'Fair Value Gains', group: 'income' },
  { dbKey: 'impairment_charges', uiKey: 'impairment_charges', label: 'Impairment Charges', group: 'income' },
  // Balance Sheet
  { dbKey: 'total_assets', uiKey: 'total_assets', label: 'Total Assets', group: 'balance' },
  { dbKey: 'current_assets', uiKey: 'total_current_assets', label: 'Current Assets', group: 'balance' },
  { dbKey: 'inventories', uiKey: 'inventories', label: 'Inventories', group: 'balance' },
  { dbKey: 'trade_receivables', uiKey: 'trade_receivables', label: 'Trade Receivables', group: 'balance' },
  { dbKey: 'cash_at_end', uiKey: 'cash_at_end', label: 'Cash & Equivalents', group: 'balance' },
  { dbKey: 'total_equity', uiKey: 'total_equity', label: 'Total Equity', group: 'balance' },
  { dbKey: 'equity_attributable_to_parent', uiKey: 'equity_attributable_to_parent', label: 'Parent Equity', group: 'balance' },
  { dbKey: 'non_controlling_interest', uiKey: 'non_controlling_interest', label: 'Non-Controlling Interest', group: 'balance' },
  { dbKey: 'stated_capital', uiKey: 'stated_capital', label: 'Stated Capital', group: 'balance' },
  { dbKey: 'retained_earnings', uiKey: 'retained_earnings', label: 'Retained Earnings', group: 'balance' },
  { dbKey: 'total_liabilities', uiKey: 'total_liabilities', label: 'Total Liabilities', group: 'balance' },
  { dbKey: 'current_liabilities', uiKey: 'total_current_liabilities', label: 'Current Liabilities', group: 'balance' },
  { dbKey: 'non_current_liabilities', uiKey: 'total_non_current_liabilities', label: 'Non-Current Liabilities', group: 'balance' },
  { dbKey: 'short_term_debt', uiKey: 'short_term_debt', label: 'Short-Term Debt', group: 'balance' },
  { dbKey: 'long_term_debt', uiKey: 'long_term_debt', label: 'Long-Term Debt', group: 'balance' },
  { dbKey: 'lease_liabilities', uiKey: 'lease_liabilities', label: 'Lease Liabilities', group: 'balance' },
  { dbKey: 'total_debt', uiKey: 'total_debt', label: 'Total Debt', group: 'balance' },
  // Cash Flow
  { dbKey: 'operating_cash_flow', uiKey: 'operating_cash_flow', label: 'Operating Cash Flow', group: 'cashflow' },
  { dbKey: 'investing_cash_flow', uiKey: 'investing_cash_flow', label: 'Investing Cash Flow', group: 'cashflow' },
  { dbKey: 'financing_cash_flow', uiKey: 'financing_cash_flow', label: 'Financing Cash Flow', group: 'cashflow' },
  { dbKey: 'capex', uiKey: 'capex', label: 'CapEx', group: 'cashflow' },
  { dbKey: 'free_cash_flow', uiKey: 'free_cash_flow', label: 'Free Cash Flow', group: 'cashflow' },
  { dbKey: 'dividends_paid', uiKey: 'dividends_paid', label: 'Dividends Paid', group: 'cashflow' },
  // Per-Share
  { dbKey: 'eps', uiKey: 'eps_basic', label: 'EPS (Basic)', group: 'pershare', unscaled: true, suffix: 'Rs.' },
  { dbKey: 'eps_diluted', uiKey: 'eps_diluted', label: 'EPS (Diluted)', group: 'pershare', unscaled: true, suffix: 'Rs.' },
  { dbKey: 'dividends_per_share', uiKey: 'dividends_per_share', label: 'DPS', group: 'pershare', unscaled: true, suffix: 'Rs.' },
  { dbKey: 'shares_outstanding', uiKey: 'shares_outstanding', label: 'Shares Outstanding', group: 'pershare', unscaled: true },
  // Bank Metrics
  { dbKey: 'net_interest_income', uiKey: 'net_interest_income', label: 'Net Interest Income', group: 'bank' },
  { dbKey: 'npl_ratio', uiKey: 'npl_ratio', label: 'NPL Ratio', group: 'bank', unscaled: true, suffix: '%' },
  { dbKey: 'capital_adequacy_ratio', uiKey: 'capital_adequacy_ratio', label: 'CAR', group: 'bank', unscaled: true, suffix: '%' },
];

export type SectorArchetype =
  | 'banks'
  | 'div_financials'
  | 'insurance'
  | 'asset_heavy_agri'
  | 'operating_general'
  | 'units_funds';

export function classifySectorArchetype(sector?: string | null, symbol = ''): SectorArchetype {
  if (symbol.trim().toUpperCase().endsWith('.U0000')) return 'units_funds';
  const s = (sector || '').trim().toLowerCase();
  if (s === 'banks' || s.startsWith('bank')) return 'banks';
  if (s.includes('diversified financial') || s.includes('finance')) return 'div_financials';
  if (s.includes('insurance')) return 'insurance';
  if (
    s.includes('real estate') ||
    s.includes('plantation') ||
    s.includes('utilit') ||
    s.includes('energy') ||
    s.includes('telecomm') ||
    s.includes('food, beverage')
  ) {
    return 'asset_heavy_agri';
  }
  return 'operating_general';
}

/** Matches server/extraction/sector_rules.py NON_APPLICABLE_REPORT_FIELDS (by dbKey). */
const NON_APPLICABLE_DB_KEYS: Record<SectorArchetype, ReadonlySet<string>> = {
  banks: new Set([
    'cost_of_sales',
    'gross_profit',
    'inventories',
    'trade_receivables',
    'current_assets',
    'current_liabilities',
    'non_current_liabilities',
    'short_term_debt',
    'long_term_debt',
    'total_debt',
    'fair_value_gains',
  ]),
  div_financials: new Set(['cost_of_sales', 'gross_profit', 'inventories']),
  insurance: new Set([
    'cost_of_sales',
    'gross_profit',
    'inventories',
    'current_assets',
    'current_liabilities',
    'non_current_liabilities',
    'npl_ratio',
  ]),
  asset_heavy_agri: new Set(['net_interest_income', 'npl_ratio', 'capital_adequacy_ratio', 'impairment_charges']),
  operating_general: new Set(['net_interest_income', 'npl_ratio', 'capital_adequacy_ratio', 'impairment_charges']),
  units_funds: new Set([
    'cost_of_sales',
    'gross_profit',
    'inventories',
    'trade_receivables',
    'net_interest_income',
    'npl_ratio',
    'capital_adequacy_ratio',
    'impairment_charges',
  ]),
};

export const CORE_MISSING_KEYS: Array<{ uiKey: keyof FinancialData; dbKey: string }> = [
  { uiKey: 'total_revenue', dbKey: 'revenue' },
  { uiKey: 'net_profit', dbKey: 'net_profit' },
  { uiKey: 'eps_basic', dbKey: 'eps' },
  { uiKey: 'total_assets', dbKey: 'total_assets' },
  { uiKey: 'total_equity', dbKey: 'total_equity' },
  { uiKey: 'total_debt', dbKey: 'total_debt' },
  { uiKey: 'operating_cash_flow', dbKey: 'operating_cash_flow' },
  { uiKey: 'free_cash_flow', dbKey: 'free_cash_flow' },
  { uiKey: 'capex', dbKey: 'capex' },
  { uiKey: 'dividends_paid', dbKey: 'dividends_paid' },
  { uiKey: 'net_interest_income', dbKey: 'net_interest_income' },
  { uiKey: 'npl_ratio', dbKey: 'npl_ratio' },
  { uiKey: 'capital_adequacy_ratio', dbKey: 'capital_adequacy_ratio' },
];

export function countMissingCoreFields(r: FinancialData, sectorOrIsFin: string | boolean): number {
  const arch: SectorArchetype =
    typeof sectorOrIsFin === 'boolean'
      ? sectorOrIsFin
        ? 'banks'
        : 'operating_general'
      : classifySectorArchetype(sectorOrIsFin, r.company_symbol);
  const naSet = NON_APPLICABLE_DB_KEYS[arch];
  return CORE_MISSING_KEYS.filter(({ uiKey, dbKey }) => !naSet.has(dbKey) && r[uiKey] == null).length;
}

interface AiProposal {
  field: string;
  proposed_value: number;
  confidence: string;
  note: string;
}

interface ReportCompletenessModalProps {
  report: FinancialData;
  isFinancialSector: boolean;
  sector?: string;
  onClose: () => void;
  onSaved: (updated: FinancialData) => void;
  onConfirmUnits?: (report: FinancialData, multiplier: UnitMultiplier) => Promise<void>;
}

function getDisplayDivisor(displayUnit: 'Mn' | 'K' | 'Rs'): number {
  if (displayUnit === 'Mn') return 1_000_000;
  if (displayUnit === 'K') return 1_000;
  return 1;
}

function formatForInput(rawVal: number | null | undefined, spec: FieldSpec, displayUnit: 'Mn' | 'K' | 'Rs'): string {
  if (rawVal == null || !Number.isFinite(rawVal)) return '';
  if (spec.unscaled) return String(rawVal);
  const scaled = rawVal / getDisplayDivisor(displayUnit);
  // Keep readable precision without trailing noise
  return String(Number(scaled.toFixed(displayUnit === 'Rs' ? 2 : 4)));
}

function parseFromInput(rawStr: string, spec: FieldSpec, displayUnit: 'Mn' | 'K' | 'Rs'): number | null {
  const clean = rawStr.replace(/,/g, '').trim();
  if (!clean) return null;
  const num = Number(clean);
  if (!Number.isFinite(num)) return null;
  if (spec.unscaled) return num;
  return num * getDisplayDivisor(displayUnit);
}

export default function ReportCompletenessModal({
  report,
  isFinancialSector,
  sector,
  onClose,
  onSaved,
  onConfirmUnits,
}: ReportCompletenessModalProps) {
  const t = useThemeTokens();
  const [displayUnit, setDisplayUnit] = useState<'Mn' | 'K' | 'Rs'>('Mn');
  const [filterMode, setFilterMode] = useState<'all' | 'missing' | 'extracted'>('all');
  const [draftValues, setDraftValues] = useState<Record<string, string>>({});
  const [aiProposals, setAiProposals] = useState<Record<string, AiProposal>>({});
  const [dirtyFields, setDirtyFields] = useState<Set<string>>(new Set());

  const [saving, setSaving] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'err' | 'warn'; msg: string } | null>(null);
  const [unitMult, setUnitMult] = useState<UnitMultiplier>(
    report.units_multiplier === 1000000 ? 1000000 : report.units_multiplier === 1000 ? 1000 : 1
  );
  const [confirmingUnit, setConfirmingUnit] = useState(false);

  const archetype = useMemo(
    () =>
      sector
        ? classifySectorArchetype(sector, report.company_symbol)
        : isFinancialSector
          ? 'banks'
          : 'operating_general',
    [sector, isFinancialSector, report.company_symbol]
  );
  const naKeys = NON_APPLICABLE_DB_KEYS[archetype];

  const activeSpecs = useMemo(
    () => REPORT_FIELD_SPECS.filter((s) => !naKeys.has(s.dbKey)),
    [naKeys]
  );

  // Initialize draft strings whenever report or displayUnit changes (preserving dirty/AI edits by converting via raw)
  useEffect(() => {
    const next: Record<string, string> = {};
    for (const spec of activeSpecs) {
      const proposal = aiProposals[spec.dbKey];
      if (proposal && !dirtyFields.has(spec.dbKey)) {
        next[spec.dbKey] = formatForInput(proposal.proposed_value, spec, displayUnit);
      } else {
        const val = report[spec.uiKey];
        next[spec.dbKey] = typeof val === 'number' ? formatForInput(val, spec, displayUnit) : '';
      }
    }
    setDraftValues(next);
    setDirtyFields(new Set());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [report._id, displayUnit]);

  const extractedCount = useMemo(
    () => activeSpecs.filter((s) => report[s.uiKey] != null).length,
    [activeSpecs, report]
  );
  const missingCount = activeSpecs.length - extractedCount;
  const proposedCount = Object.keys(aiProposals).length;

  const handleFieldChange = (spec: FieldSpec, value: string) => {
    setDraftValues((prev) => ({ ...prev, [spec.dbKey]: value }));
    setDirtyFields((prev) => {
      const n = new Set(prev);
      n.add(spec.dbKey);
      return n;
    });
  };

  const handleAiFillMissing = async () => {
    if (!report._id) return;
    setAiLoading(true);
    setFeedback(null);
    try {
      const res = await fetch(`/api/reports/${encodeURIComponent(report._id)}/ai-fill-missing`, {
        method: 'POST',
      });
      const json = await res.json();
      if (!res.ok || !json.ok) {
        setFeedback({
          kind: 'err',
          msg: json.error || `AI Fill failed (HTTP ${res.status})`,
        });
        return;
      }
      const list: AiProposal[] = Array.isArray(json.proposals) ? json.proposals : [];
      if (list.length === 0) {
        setFeedback({
          kind: 'warn',
          msg: json.message || 'AI did not find any additional missing values in the PDF.',
        });
        return;
      }
      const map: Record<string, AiProposal> = {};
      const nextDrafts = { ...draftValues };
      const nextDirty = new Set(dirtyFields);
      for (const p of list) {
        const spec = activeSpecs.find((s) => s.dbKey === p.field);
        if (!spec) continue;
        // Strictly never overwrite already extracted non-NULL fields
        if (report[spec.uiKey] != null) continue;
        map[p.field] = p;
        nextDrafts[p.field] = formatForInput(p.proposed_value, spec, displayUnit);
        nextDirty.add(p.field);
      }
      setAiProposals((prev) => ({ ...prev, ...map }));
      setDraftValues(nextDrafts);
      setDirtyFields(nextDirty);
      const via = json.meta?.provider ? ` via ${json.meta.provider}${json.meta.model ? ` (${json.meta.model})` : ''}` : '';
      setFeedback({
        kind: 'ok',
        msg: `AI proposed ${Object.keys(map).length} missing field(s)${via}. Review highlighted values below, then click Save Changes or Accept All & Save.`,
      });
    } catch (err: any) {
      setFeedback({ kind: 'err', msg: err?.message || 'Network error calling AI Fill Missing.' });
    } finally {
      setAiLoading(false);
    }
  };

  const handleSave = async (onlyProposed = false) => {
    if (!report._id) return;
    const fieldsPayload: Record<string, number | null> = {};
    for (const spec of activeSpecs) {
      if (onlyProposed && !aiProposals[spec.dbKey] && !dirtyFields.has(spec.dbKey)) continue;
      if (!onlyProposed && !dirtyFields.has(spec.dbKey)) continue;
      fieldsPayload[spec.dbKey] = parseFromInput(draftValues[spec.dbKey] ?? '', spec, displayUnit);
    }
    if (Object.keys(fieldsPayload).length === 0) {
      setFeedback({ kind: 'warn', msg: 'No changes to save yet.' });
      return;
    }

    setSaving(true);
    setFeedback(null);
    try {
      const res = await fetch(`/api/reports/${encodeURIComponent(report._id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fields: fieldsPayload, recompute: true }),
      });
      const json = await res.json();
      if (!res.ok || !json.success) {
        setFeedback({ kind: 'err', msg: json.error || `Save failed (HTTP ${res.status})` });
        return;
      }
      setDirtyFields(new Set());
      setAiProposals({});
      setFeedback({
        kind: 'ok',
        msg: `Saved ${json.changed_fields?.length ?? Object.keys(fieldsPayload).length} field(s)${json.recomputed ? ' and refreshed ratios & score' : ''}.`,
      });
      if (json.data) {
        onSaved(json.data);
      }
    } catch (err: any) {
      setFeedback({ kind: 'err', msg: err?.message || 'Network error saving report changes.' });
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmUnitClick = async () => {
    if (!onConfirmUnits) return;
    setConfirmingUnit(true);
    try {
      await onConfirmUnits(report, unitMult);
      setFeedback({ kind: 'ok', msg: `Confirmed unit multiplier x${unitMult.toLocaleString()}.` });
    } catch (err: any) {
      setFeedback({ kind: 'err', msg: err?.message || 'Failed to confirm units.' });
    } finally {
      setConfirmingUnit(false);
    }
  };

  const unitBadgeLabel =
    report.units_multiplier === 1000000
      ? 'Rs. Mn'
      : report.units_multiplier === 1000
        ? "Rs. '000"
        : 'Rs.';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm p-3 sm:p-6">
      <div className={`${t.card} w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden shadow-2xl border ${t.isDark ? 'border-white/15 bg-[#0f172a]/95' : 'border-slate-300 bg-white'}`}>
        {/* Header */}
        <div className={`px-5 py-3.5 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2 shrink-0`}>
          <div>
            <h2 className={`text-sm font-bold ${t.textHeading} flex items-center gap-2`}>
              <FileText className="w-4 h-4 text-sky-400" />
              {report.company_symbol} · FY{report.fiscal_year} {report.period_type} ({report.reporting_level})
            </h2>
            <p className={`text-[11px] font-mono ${t.textMuted}`}>
              Report Completeness Editor · Manual Save &amp; AI Fill Missing
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={`p-1.5 rounded-lg transition-colors ${t.isDark ? 'hover:bg-white/10 text-slate-300' : 'hover:bg-slate-200 text-slate-600'}`}
            aria-label="Close editor"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Summary Strip */}
        <div className={`px-5 py-3 border-b ${t.divider} flex flex-wrap items-center justify-between gap-3 text-xs shrink-0 ${t.isDark ? 'bg-slate-900/50' : 'bg-slate-50'}`}>
          <div className="flex flex-wrap items-center gap-2.5 font-mono">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 font-semibold">
              <CheckCircle2 className="w-3.5 h-3.5" />
              {extractedCount} Extracted
            </span>
            <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg font-semibold ${
              missingCount > 0
                ? 'bg-amber-500/15 border border-amber-500/30 text-amber-400'
                : 'bg-slate-500/15 border border-slate-500/30 text-slate-400'
            }`}>
              <AlertTriangle className="w-3.5 h-3.5" />
              {missingCount} Missing
            </span>
            {proposedCount > 0 && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-sky-500/15 border border-sky-500/30 text-sky-400 font-semibold">
                <Sparkles className="w-3.5 h-3.5" />
                {proposedCount} AI Proposed
              </span>
            )}
            <span className={`px-2 py-1 rounded border text-[10px] uppercase ${t.isDark ? 'border-white/15 text-slate-300' : 'border-slate-300 text-slate-700'}`}>
              Trust: {report.verification_method || 'rule'}
            </span>
            <span className={`px-2 py-1 rounded border text-[10px] ${t.isDark ? 'border-white/15 text-slate-300' : 'border-slate-300 text-slate-700'}`}>
              Stored: {unitBadgeLabel} · {report.units_source || 'legacy_unverified'}
            </span>
            <span className={`px-2 py-1 rounded border text-[10px] ${
              report.has_pdf
                ? 'border-emerald-500/30 text-emerald-400 bg-emerald-500/10'
                : 'border-rose-500/30 text-rose-400 bg-rose-500/10'
            }`}>
              {report.has_pdf ? 'PDF On Disk' : 'PDF Missing'}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Filter toggle */}
            <div className={`inline-flex rounded-lg border overflow-hidden text-[10px] font-bold uppercase ${t.isDark ? 'border-white/15 bg-slate-950' : 'border-slate-300 bg-white'}`}>
              {([
                { id: 'all', label: 'All Fields' },
                { id: 'missing', label: 'Missing Only' },
                { id: 'extracted', label: 'Extracted Only' },
              ] as const).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFilterMode(opt.id)}
                  className={`px-2.5 py-1 transition-colors ${filterMode === opt.id ? t.tabActive : t.tabInactive}`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {/* Display Unit */}
            <div className={`inline-flex rounded-lg border overflow-hidden text-[10px] font-bold ${t.isDark ? 'border-white/15 bg-slate-950' : 'border-slate-300 bg-white'}`}>
              {(['Mn', 'K', 'Rs'] as const).map((u) => (
                <button
                  key={u}
                  type="button"
                  onClick={() => setDisplayUnit(u)}
                  className={`px-2 py-1 transition-colors ${displayUnit === u ? t.tabActive : t.tabInactive}`}
                >
                  {u === 'Mn' ? 'Rs Mn' : u === 'K' ? "Rs '000" : 'Full Rs'}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Unit Confirmation Warning if needed */}
        {report.needs_unit_confirmation && onConfirmUnits && (
          <div className={`px-5 py-2.5 border-b ${t.divider} bg-amber-500/10 flex flex-wrap items-center justify-between gap-2 text-xs shrink-0`}>
            <span className="text-amber-400 font-medium">
              Units for this report are unconfirmed. Confirm original filing unit multiplier before trusting ratios:
            </span>
            <div className="flex items-center gap-2">
              <select
                value={unitMult}
                onChange={(e) => setUnitMult(Number(e.target.value) as UnitMultiplier)}
                className={`px-2 py-1 rounded border text-xs ${t.input}`}
              >
                <option value={1}>Full Rs. (x1)</option>
                <option value={1000}>Rs. &apos;000 (x1,000)</option>
                <option value={1000000}>Rs. Mn (x1,000,000)</option>
              </select>
              <button
                type="button"
                disabled={confirmingUnit}
                onClick={handleConfirmUnitClick}
                className="px-3 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold disabled:opacity-50"
              >
                {confirmingUnit ? 'Confirming...' : 'Confirm Units'}
              </button>
            </div>
          </div>
        )}

        {/* Inline Feedback Banner */}
        {feedback && (
          <div
            className={`mx-5 mt-3 px-3.5 py-2.5 rounded-xl border text-xs shrink-0 ${
              feedback.kind === 'ok'
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                : feedback.kind === 'warn'
                  ? 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                  : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
            }`}
          >
            {feedback.msg}
          </div>
        )}

        {/* Scrollable Checklist */}
        <div className="p-5 overflow-y-auto flex-1 space-y-5">
          {GROUP_META.map((grp) => {
            const specs = activeSpecs.filter((s) => {
              if (s.group !== grp.key) return false;
              const isExtracted = report[s.uiKey] != null;
              if (filterMode === 'missing') return !isExtracted;
              if (filterMode === 'extracted') return isExtracted;
              return true;
            });
            if (specs.length === 0) return null;
            return (
              <div key={grp.key} className="space-y-2.5">
                <h3 className={`text-[11px] font-bold uppercase tracking-wider ${t.textMuted} border-b ${t.divider} pb-1`}>
                  {grp.title}
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {specs.map((spec) => {
                    const isExtracted = report[spec.uiKey] != null;
                    const proposal = aiProposals[spec.dbKey];
                    const isDirty = dirtyFields.has(spec.dbKey);
                    const unitLabel = spec.unscaled
                      ? spec.suffix || 'count'
                      : displayUnit === 'Mn'
                        ? 'Rs Mn'
                        : displayUnit === 'K'
                          ? "Rs '000"
                          : 'Rs';

                    return (
                      <div
                        key={spec.dbKey}
                        className={`rounded-xl border p-2.5 transition-colors ${
                          proposal
                            ? 'border-sky-400/50 bg-sky-500/10'
                            : !isExtracted
                              ? 'border-amber-500/35 bg-amber-500/5'
                              : isDirty
                                ? 'border-emerald-400/50 bg-emerald-500/10'
                                : t.isDark
                                  ? 'border-white/10 bg-white/[0.03]'
                                  : 'border-slate-200 bg-slate-50/70'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1.5 mb-1">
                          <label className={`text-[11px] font-medium flex items-center gap-1.5 ${t.textSecondary}`}>
                            <span
                              className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                                proposal
                                  ? 'bg-sky-400'
                                  : isExtracted
                                    ? 'bg-emerald-400'
                                    : 'bg-amber-400'
                              }`}
                            />
                            {spec.label}
                          </label>
                          {proposal ? (
                            <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 text-[9px] font-bold uppercase">
                              AI proposed
                            </span>
                          ) : !isExtracted ? (
                            <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[9px] font-bold uppercase">
                              Missing
                            </span>
                          ) : null}
                        </div>
                        <div className="relative flex items-center">
                          <input
                            type="text"
                            inputMode="decimal"
                            value={draftValues[spec.dbKey] ?? ''}
                            onChange={(e) => handleFieldChange(spec, e.target.value)}
                            placeholder="—"
                            className={`w-full rounded-lg border px-2.5 py-1.5 pr-12 text-xs font-mono ${t.input}`}
                          />
                          <span className={`absolute right-2 text-[9px] font-mono pointer-events-none ${t.textMuted}`}>
                            {unitLabel}
                          </span>
                        </div>
                        {proposal?.note && (
                          <div className="mt-1 text-[10px] text-sky-300/80 truncate" title={proposal.note}>
                            {proposal.note}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* Footer Actions */}
        <div className={`px-5 py-3.5 border-t ${t.divider} flex flex-wrap items-center justify-between gap-2 shrink-0 ${t.isDark ? 'bg-slate-900/60' : 'bg-slate-50'}`}>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleAiFillMissing}
              disabled={aiLoading || saving || missingCount === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 transition-colors"
              title={
                !report.has_pdf
                  ? 'PDF not found on local disk'
                  : missingCount === 0
                    ? 'No missing fields'
                    : 'Scan PDF for NULL fields only'
              }
            >
              {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              {aiLoading ? 'Scanning PDF with AI...' : 'AI Fill Missing'}
            </button>
            <span className={`text-[10px] ${t.textMuted}`}>
              AI only fills empty (NULL) fields &amp; never overwrites saved values.
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className={`${t.secondaryBtn} px-3.5 py-2 text-xs font-semibold`}
            >
              Close
            </button>
            {proposedCount > 0 && (
              <button
                type="button"
                onClick={() => handleSave(true)}
                disabled={saving || aiLoading}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-sky-600 hover:bg-sky-500 text-white disabled:opacity-50 transition-colors"
              >
                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Accept All &amp; Save
              </button>
            )}
            <button
              type="button"
              onClick={() => handleSave(false)}
              disabled={saving || aiLoading || dirtyFields.size === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-50 transition-colors"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
              Save Changes{dirtyFields.size > 0 ? ` (${dirtyFields.size})` : ''}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
