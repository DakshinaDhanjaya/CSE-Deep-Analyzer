import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  ExternalLink,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useThemeTokens } from '../theme.js';

interface TvMetricSummary {
  compared: number;
  within_5_pct: number | null;
  within_20_pct: number | null;
}

interface FiscalYearSummary {
  fiscal_year: number;
  total: number;
  clean: number;
  accuracy_pct: number;
  critical: number;
  high: number;
}

interface AuditSummary {
  total_reports: number;
  clean_reports: number;
  clean_accuracy_pct: number;
  critical_count: number;
  high_count: number;
  auto_verified_count: number;
  needs_review_count: number;
  by_issue_type: Record<string, number>;
  by_fiscal_year: FiscalYearSummary[];
  tv_cross_check: {
    pe_ttm?: TvMetricSummary;
    pb?: TvMetricSummary;
    roe?: TvMetricSummary;
  };
}

interface FlaggedRow {
  report_id: string;
  symbol: string;
  is_sp_sl20: boolean;
  sector: string;
  fiscal_year: number;
  period: string;
  level: string;
  verification_status: string;
  issue_type: string;
  severity: 'CRITICAL' | 'HIGH';
  detail: string;
  revenue: number | null;
  gross_profit: number | null;
  net_profit: number | null;
  total_assets: number | null;
  total_equity: number | null;
}

interface TvOutlierRow {
  symbol: string;
  is_sp_sl20: boolean;
  sector: string;
  local_pe: number | null;
  tv_pe: number | null;
  local_pb: number | null;
  tv_pb: number | null;
  local_roe: number | null;
  tv_roe: number | null;
  reason: string;
}

interface DataQualityAuditResponse {
  generated_at: string;
  summary: AuditSummary;
  flagged_rows: FlaggedRow[];
  tv_outliers: TvOutlierRow[];
}

interface DataQualityAuditPanelProps {
  onInspectSymbol: (symbol: string) => void;
}

const PAGE_SIZE = 25;

function fmtCompact(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const abs = Math.abs(v);
  if (abs >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(v / 1e3).toFixed(0)}K`;
  return v.toFixed(0);
}

function csvEscape(v: string | number | boolean | null | undefined): string {
  const s = v === null || v === undefined ? '' : String(v);
  if (s.includes(',') || s.includes('"') || s.includes('\n')) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export default function DataQualityAuditPanel({ onInspectSymbol }: DataQualityAuditPanelProps) {
  const t = useThemeTokens();
  const [data, setData] = useState<DataQualityAuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [severityFilter, setSeverityFilter] = useState<'ALL' | 'CRITICAL' | 'HIGH'>('ALL');
  const [issueFilter, setIssueFilter] = useState<string>('ALL');
  const [sl20Only, setSl20Only] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [tvOpen, setTvOpen] = useState(true);

  const runAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/audit/data-quality');
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(`HTTP ${res.status}: ${txt || 'Audit failed'}`);
      }
      const json: DataQualityAuditResponse = await res.json();
      setData(json);
      setPage(1);
    } catch (err: any) {
      setError(err?.message || 'Failed to load data quality audit');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    runAudit();
  }, [runAudit]);

  const issueTypes = useMemo(() => {
    if (!data) return [];
    return Object.keys(data.summary.by_issue_type).filter((k) => k !== 'tv_extreme_outlier');
  }, [data]);

  const filteredRows = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toUpperCase();
    return data.flagged_rows.filter((r) => {
      if (severityFilter !== 'ALL' && r.severity !== severityFilter) return false;
      if (issueFilter !== 'ALL' && r.issue_type !== issueFilter) return false;
      if (sl20Only && !r.is_sp_sl20) return false;
      if (q && !r.symbol.toUpperCase().includes(q) && !r.sector.toUpperCase().includes(q)) return false;
      return true;
    });
  }, [data, severityFilter, issueFilter, sl20Only, search]);

  useEffect(() => {
    setPage(1);
  }, [severityFilter, issueFilter, sl20Only, search]);

  const totalPages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE));
  const pagedRows = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return filteredRows.slice(start, start + PAGE_SIZE);
  }, [filteredRows, page]);

  const handleExportCsv = () => {
    const headers = [
      'report_id',
      'symbol',
      'is_sp_sl20',
      'sector',
      'fiscal_year',
      'period',
      'level',
      'verification_status',
      'severity',
      'issue_type',
      'detail',
      'revenue',
      'gross_profit',
      'net_profit',
      'total_assets',
      'total_equity',
    ];
    const lines = [headers.join(',')];
    for (const r of filteredRows) {
      lines.push(
        [
          r.report_id,
          r.symbol,
          r.is_sp_sl20,
          r.sector,
          r.fiscal_year,
          r.period,
          r.level,
          r.verification_status,
          r.severity,
          r.issue_type,
          r.detail,
          r.revenue,
          r.gross_profit,
          r.net_profit,
          r.total_assets,
          r.total_equity,
        ]
          .map(csvEscape)
          .join(',')
      );
    }
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cse_data_quality_audit_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const summary = data?.summary;
  const pe20 = summary?.tv_cross_check?.pe_ttm?.within_20_pct;
  const pb20 = summary?.tv_cross_check?.pb?.within_20_pct;
  const roe20 = summary?.tv_cross_check?.roe?.within_20_pct;

  return (
    <div className="space-y-4">
      {/* Header Controls & KPI Strip */}
      <div className="glass-surface rounded-xl p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="w-5 h-5 text-emerald-500" />
            <div>
              <h2 className={`text-sm font-bold tracking-wide uppercase ${t.textPrimary}`}>
                Data Quality &amp; Accuracy Audit
              </h2>
              <p className={`text-[11px] ${t.textMuted}`}>
                Read-only SQLite audit excluding SLFRS fair-value / tax-driven false positives.
                {data?.generated_at ? ` · Last run: ${data.generated_at.slice(0, 19).replace('T', ' ')} UTC` : ''}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={runAudit}
              disabled={loading}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition cursor-pointer disabled:opacity-60 ${
                t.isDark
                  ? 'border-blue-500/40 bg-blue-500/15 text-blue-300 hover:bg-blue-500/25'
                  : 'border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100'
              }`}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              {loading ? 'Running…' : 'Run Fresh Audit'}
            </button>
            <button
              type="button"
              onClick={handleExportCsv}
              disabled={!filteredRows.length}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition cursor-pointer disabled:opacity-40 ${
                t.isDark
                  ? 'border-slate-700 bg-slate-800/60 text-slate-200 hover:bg-slate-700/70'
                  : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Download className="w-3.5 h-3.5" />
              Export CSV ({filteredRows.length})
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-400">
            {error}
          </div>
        )}

        {summary && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {/* Clean Accuracy */}
              <div className="glass-subsurface rounded-lg p-3 space-y-1.5">
                <div className={`text-[10px] font-bold uppercase tracking-wider ${t.textMuted}`}>
                  Clean Accuracy
                </div>
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-xl font-bold text-emerald-500">
                    {summary.clean_accuracy_pct.toFixed(2)}%
                  </span>
                  <span className={`text-[11px] font-medium ${t.textMuted}`}>
                    {summary.clean_reports.toLocaleString()} / {summary.total_reports.toLocaleString()}
                  </span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-emerald-500 transition-all"
                    style={{ width: `${Math.min(100, Math.max(0, summary.clean_accuracy_pct))}%` }}
                  />
                </div>
              </div>

              {/* Critical Issues */}
              <div className="glass-subsurface rounded-lg p-3 space-y-1">
                <div className={`text-[10px] font-bold uppercase tracking-wider ${t.textMuted}`}>
                  Critical Issues
                </div>
                <div className="flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-red-500" />
                  <span className="text-xl font-bold text-red-500">{summary.critical_count}</span>
                  <span className={`text-[10px] ${t.textMuted}`}>incl. {data?.tv_outliers.length ?? 0} TV outliers</span>
                </div>
              </div>

              {/* High Issues */}
              <div className="glass-subsurface rounded-lg p-3 space-y-1">
                <div className={`text-[10px] font-bold uppercase tracking-wider ${t.textMuted}`}>
                  High Issues
                </div>
                <div className="flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-500" />
                  <span className="text-xl font-bold text-amber-500">{summary.high_count}</span>
                  <span className={`text-[10px] ${t.textMuted}`}>GP&gt;Rev, Q4 leaks, neg rev</span>
                </div>
              </div>

              {/* TradingView Alignment */}
              <div className="glass-subsurface rounded-lg p-3 space-y-1">
                <div className={`text-[10px] font-bold uppercase tracking-wider ${t.textMuted}`}>
                  TradingView Alignment (±20%)
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold">
                  <span className={t.textPrimary}>
                    P/E: <span className="text-blue-400">{pe20 !== null && pe20 !== undefined ? `${pe20}%` : '—'}</span>
                  </span>
                  <span className={t.textPrimary}>
                    P/B: <span className="text-blue-400">{pb20 !== null && pb20 !== undefined ? `${pb20}%` : '—'}</span>
                  </span>
                  <span className={t.textPrimary}>
                    ROE: <span className="text-blue-400">{roe20 !== null && roe20 !== undefined ? `${roe20}%` : '—'}</span>
                  </span>
                </div>
                <div className={`text-[10px] ${t.textMuted}`}>
                  Auto-verified: {summary.auto_verified_count.toLocaleString()} · Needs review: {summary.needs_review_count.toLocaleString()}
                </div>
              </div>
            </div>

            {/* By Fiscal Year Strip */}
            {summary.by_fiscal_year.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                <span className={`text-[10px] font-bold uppercase tracking-wider mr-1 ${t.textMuted}`}>
                  By FY:
                </span>
                {summary.by_fiscal_year.slice(0, 9).map((fy) => (
                  <span
                    key={fy.fiscal_year}
                    className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[10px] font-semibold border ${
                      fy.accuracy_pct >= 98
                        ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-500'
                        : fy.accuracy_pct >= 95
                        ? 'border-blue-500/30 bg-blue-500/10 text-blue-400'
                        : 'border-amber-500/30 bg-amber-500/10 text-amber-500'
                    }`}
                  >
                    <span>FY{fy.fiscal_year}</span>
                    <span>{fy.accuracy_pct}%</span>
                  </span>
                ))}
              </div>
            )}
          </>
        )}
      </div>

      {/* TradingView Extreme Outliers Mini-Table */}
      {data && (
        <div className="glass-surface rounded-xl overflow-hidden">
          <button
            type="button"
            onClick={() => setTvOpen((o) => !o)}
            className={`w-full flex items-center justify-between px-4 py-2.5 text-left border-b ${
              t.isDark ? 'border-slate-800/80 hover:bg-slate-800/40' : 'border-slate-200 hover:bg-slate-50'
            }`}
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-500" />
              <span className={`text-xs font-bold uppercase tracking-wider ${t.textPrimary}`}>
                TradingView Extreme Outliers ({data.tv_outliers.length})
              </span>
              <span className={`text-[10px] ${t.textMuted}`}>
                Companies where local P/E or P/B diverges &gt; 5× from TradingView
              </span>
            </div>
            {tvOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>

          {tvOpen && (
            <div className="overflow-x-auto">
              {data.tv_outliers.length === 0 ? (
                <div className={`px-4 py-4 text-xs flex items-center gap-2 ${t.textMuted}`}>
                  <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                  No extreme TradingView outliers found.
                </div>
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className={`border-b text-[10px] uppercase tracking-wider ${t.isDark ? 'border-slate-800 text-slate-400' : 'border-slate-200 text-slate-500'}`}>
                      <th className="px-3 py-2 text-left">Symbol</th>
                      <th className="px-3 py-2 text-left">Sector</th>
                      <th className="px-3 py-2 text-right">Local P/E</th>
                      <th className="px-3 py-2 text-right">TV P/E</th>
                      <th className="px-3 py-2 text-right">Local P/B</th>
                      <th className="px-3 py-2 text-right">TV P/B</th>
                      <th className="px-3 py-2 text-right">Local ROE</th>
                      <th className="px-3 py-2 text-right">TV ROE</th>
                      <th className="px-3 py-2 text-left">Reason</th>
                      <th className="px-3 py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.tv_outliers.map((o) => (
                      <tr
                        key={o.symbol}
                        className={`border-b last:border-b-0 ${t.isDark ? 'border-slate-800/60 hover:bg-slate-800/30' : 'border-slate-100 hover:bg-slate-50'}`}
                      >
                        <td className="px-3 py-2 font-bold">
                          <span className={t.textPrimary}>{o.symbol}</span>
                          {o.is_sp_sl20 && (
                            <span className="ml-1.5 px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/15 text-amber-500 border border-amber-500/30">
                              SL20
                            </span>
                          )}
                        </td>
                        <td className={`px-3 py-2 ${t.textMuted}`}>{o.sector}</td>
                        <td className="px-3 py-2 text-right font-mono">{o.local_pe ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono text-blue-400">{o.tv_pe ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono">{o.local_pb ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono text-blue-400">{o.tv_pb ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono">{o.local_roe ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono text-blue-400">{o.tv_roe ?? '—'}</td>
                        <td className="px-3 py-2 text-red-400 font-medium">{o.reason}</td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => onInspectSymbol(o.symbol)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded text-[10px] font-semibold border border-blue-500/30 bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 cursor-pointer"
                          >
                            Inspect <ExternalLink className="w-3 h-3" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </div>
      )}

      {/* Flagged Reports Table */}
      <div className="glass-surface rounded-xl overflow-hidden">
        <div className={`p-3 border-b flex flex-wrap items-center justify-between gap-2 ${t.isDark ? 'border-slate-800/80' : 'border-slate-200'}`}>
          <div className="flex flex-wrap items-center gap-2">
            {/* Severity Pills */}
            <div className={`inline-flex rounded-lg border overflow-hidden text-[10px] font-bold uppercase ${t.isDark ? 'border-slate-700 bg-slate-950/60' : 'border-slate-300 bg-white'}`}>
              {(['ALL', 'CRITICAL', 'HIGH'] as const).map((sev) => (
                <button
                  key={sev}
                  type="button"
                  onClick={() => setSeverityFilter(sev)}
                  className={`px-2.5 py-1 cursor-pointer ${
                    severityFilter === sev
                      ? sev === 'CRITICAL'
                        ? 'bg-red-500/20 text-red-400'
                        : sev === 'HIGH'
                        ? 'bg-amber-500/20 text-amber-500'
                        : t.tabActive
                      : t.tabInactive
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>

            {/* Issue Type Dropdown */}
            <select
              value={issueFilter}
              onChange={(e) => setIssueFilter(e.target.value)}
              className={`rounded-lg border px-2 py-1 text-xs outline-none ${
                t.isDark ? 'border-slate-700 bg-slate-900 text-slate-200' : 'border-slate-300 bg-white text-slate-800'
              }`}
            >
              <option value="ALL">All Issue Types</option>
              {issueTypes.map((it) => (
                <option key={it} value={it}>
                  {it} ({summary?.by_issue_type[it] ?? 0})
                </option>
              ))}
            </select>

            {/* S&P SL20 Only */}
            <label className={`inline-flex items-center gap-1.5 text-xs font-semibold cursor-pointer px-2 py-1 rounded-lg border ${
              sl20Only
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-500'
                : t.isDark
                ? 'border-slate-700 text-slate-300'
                : 'border-slate-300 text-slate-600'
            }`}>
              <input
                type="checkbox"
                checked={sl20Only}
                onChange={(e) => setSl20Only(e.target.checked)}
                className="rounded"
              />
              S&amp;P SL20 Only
            </label>
          </div>

          {/* Search */}
          <div className="relative">
            <Search className={`w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 ${t.textMuted}`} />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ticker or sector…"
              className={`pl-8 pr-3 py-1 rounded-lg border text-xs outline-none w-48 ${
                t.isDark
                  ? 'border-slate-700 bg-slate-900/80 text-slate-100 placeholder:text-slate-500'
                  : 'border-slate-300 bg-white text-slate-800 placeholder:text-slate-400'
              }`}
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className={`border-b text-[10px] uppercase tracking-wider ${t.isDark ? 'border-slate-800 text-slate-400' : 'border-slate-200 text-slate-500'}`}>
                <th className="px-3 py-2 text-left">Severity</th>
                <th className="px-3 py-2 text-left">Symbol</th>
                <th className="px-3 py-2 text-left">Period</th>
                <th className="px-3 py-2 text-left">Issue</th>
                <th className="px-3 py-2 text-left">Detail</th>
                <th className="px-3 py-2 text-right">Rev</th>
                <th className="px-3 py-2 text-right">NP</th>
                <th className="px-3 py-2 text-right">TA</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {pagedRows.length === 0 ? (
                <tr>
                  <td colSpan={9} className={`px-4 py-8 text-center text-xs ${t.textMuted}`}>
                    {loading ? 'Running audit across SQLite…' : 'No flagged reports match current filters.'}
                  </td>
                </tr>
              ) : (
                pagedRows.map((r, idx) => (
                  <tr
                    key={`${r.report_id}-${r.issue_type}-${idx}`}
                    className={`border-b last:border-b-0 ${t.isDark ? 'border-slate-800/60 hover:bg-slate-800/30' : 'border-slate-100 hover:bg-slate-50'}`}
                  >
                    <td className="px-3 py-2 whitespace-nowrap">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${
                          r.severity === 'CRITICAL'
                            ? 'bg-red-500/15 text-red-400 border-red-500/30'
                            : 'bg-amber-500/15 text-amber-500 border-amber-500/30'
                        }`}
                      >
                        {r.severity}
                      </span>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap font-bold">
                      <span className={t.textPrimary}>{r.symbol}</span>
                      {r.is_sp_sl20 && (
                        <span className="ml-1 px-1 py-0.5 rounded text-[9px] font-bold bg-amber-500/15 text-amber-500 border border-amber-500/30">
                          SL20
                        </span>
                      )}
                      <div className={`text-[10px] font-normal ${t.textMuted}`}>{r.sector}</div>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <div className="font-semibold">
                        FY{r.fiscal_year} {r.period}
                      </div>
                      <div className={`text-[10px] ${t.textMuted}`}>
                        {r.level} · {r.verification_status}
                      </div>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap font-mono text-[11px]">{r.issue_type}</td>
                    <td className={`px-3 py-2 max-w-[300px] ${t.textMuted}`}>{r.detail}</td>
                    <td className="px-3 py-2 text-right font-mono whitespace-nowrap">{fmtCompact(r.revenue)}</td>
                    <td className="px-3 py-2 text-right font-mono whitespace-nowrap">{fmtCompact(r.net_profit)}</td>
                    <td className="px-3 py-2 text-right font-mono whitespace-nowrap">{fmtCompact(r.total_assets)}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onInspectSymbol(r.symbol)}
                        title="Open this company's financials to inspect or fix the report"
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[10px] font-semibold border border-blue-500/30 bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 cursor-pointer"
                      >
                        Inspect / Fix <ExternalLink className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className={`px-4 py-2.5 border-t flex items-center justify-between text-xs ${t.isDark ? 'border-slate-800/80 text-slate-400' : 'border-slate-200 text-slate-600'}`}>
          <span>
            Showing {filteredRows.length === 0 ? 0 : (page - 1) * PAGE_SIZE + 1}–
            {Math.min(page * PAGE_SIZE, filteredRows.length)} of {filteredRows.length} flagged issues
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="p-1 rounded border border-slate-700/50 disabled:opacity-30 cursor-pointer"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="px-2 font-semibold">
              Page {page} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="p-1 rounded border border-slate-700/50 disabled:opacity-30 cursor-pointer"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
