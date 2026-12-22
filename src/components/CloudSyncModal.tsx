import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cloud,
  CloudOff,
  Loader2,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { useTheme } from '../lib/theme.js';
import { formatColomboDateTime, cn } from '../lib/utils.js';

export interface SyncStatusResponse {
  configured: boolean;
  total_pending: number;
  total_failed: number;
  total_synced: number;
  latest_synced_at: string | null;
  per_table: Record<string, { pending: number; failed: number; synced: number }>;
  per_ticker: Record<string, { pending: number; failed: number }>;
  available_tables: string[];
}

interface PreviewTableRow {
  table: string;
  to_insert: number;
  to_update: number;
  to_skip: number;
  total: number;
}

interface PreviewResponse {
  scope: string;
  conflict_mode: string;
  verified_only: boolean;
  tables: PreviewTableRow[];
  total_to_insert: number;
  total_to_update: number;
  total_to_skip: number;
}

interface PushResult {
  synced: number;
  skipped: number;
  failed: number;
  synced_at: string;
  tables: { table: string; synced: number; skipped: number; failed: number }[];
  errors: { table: string; ticker: string | null; pk: string | null; message: string }[];
}

interface SyncLogItem {
  id: number;
  ticker: string | null;
  table_name: string;
  action: string;
  status: string;
  message: string;
  synced_at: string;
}

interface CloudSyncModalProps {
  open: boolean;
  onClose: () => void;
  status: SyncStatusResponse | null;
  onStatusRefresh: () => Promise<void> | void;
}

const DEFAULT_CORE_TABLES = [
  'companies',
  'reports',
  'computed_ratios',
  'merged_fundamentals',
  'scores',
  'sector_benchmarks',
  'macro_official_indicators',
  'macro_regime_snapshots',
  'calibration',
  'announcements',
  'report_qualitative_scans',
];

const DERIVED_PRICE_TABLES = [
  'prices_daily',
  'price_monthly',
  'optimizer_inputs',
  'technical_signals_latest',
];

export const CloudSyncModal: React.FC<CloudSyncModalProps> = ({
  open,
  onClose,
  status,
  onStatusRefresh,
}) => {
  const [themeMode] = useTheme();
  const isDark = themeMode === 'dark';
  const [activeTab, setActiveTab] = useState<'sync' | 'logs'>('sync');
  const [scope, setScope] = useState<'all_pending' | 'selected_tickers' | 'full_resync'>('all_pending');
  const [selectedTickers, setSelectedTickers] = useState<string[]>([]);
  const [tickerSearch, setTickerSearch] = useState('');
  const [selectedTables, setSelectedTables] = useState<string[]>(DEFAULT_CORE_TABLES);
  const [verifiedOnly, setVerifiedOnly] = useState(true);
  const [conflictMode, setConflictMode] = useState<'upsert' | 'skip'>('upsert');

  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [pushing, setPushing] = useState(false);
  const [pushResult, setPushResult] = useState<PushResult | null>(null);
  const [showErrors, setShowErrors] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [logs, setLogs] = useState<SyncLogItem[]>([]);
  const [logsLoading, setLogsLoading] = useState(false);

  const tickerEntries = useMemo(() => {
    const entries = (Object.entries(status?.per_ticker || {}) as [string, { pending: number; failed: number }][]).sort(
      (a, b) => (b[1].failed + b[1].pending) - (a[1].failed + a[1].pending)
    );
    const q = tickerSearch.trim().toUpperCase();
    return q ? entries.filter(([sym]) => sym.includes(q)) : entries;
  }, [status, tickerSearch]);

  const loadLogs = useCallback(async () => {
    setLogsLoading(true);
    try {
      const res = await fetch('/api/sync/logs?limit=100');
      if (res.ok) {
        const data = await res.json();
        setLogs(Array.isArray(data.items) ? data.items : []);
      }
    } catch {
      // ignore transient network error
    } finally {
      setLogsLoading(false);
    }
  }, []);

  const pendingOrFailedTables = useMemo(() => {
    const out: string[] = [];
    for (const tbl of DEFAULT_CORE_TABLES) {
      const tc = status?.per_table?.[tbl];
      if (tc && (tc.pending > 0 || tc.failed > 0)) {
        out.push(tbl);
      }
    }
    return out;
  }, [status]);

  const totalPendingOrFailed = (status?.total_pending ?? 0) + (status?.total_failed ?? 0);

  useEffect(() => {
    if (open && activeTab === 'logs') {
      void loadLogs();
    }
  }, [open, activeTab, loadLogs]);

  useEffect(() => {
    if (!open) {
      setPreview(null);
      setErrorMsg(null);
      return;
    }
    if (scope === 'all_pending' && pendingOrFailedTables.length > 0) {
      setSelectedTables(pendingOrFailedTables);
    }
  }, [open, scope, pendingOrFailedTables]);

  const handleQuickSyncPending = async () => {
    const targetTables = pendingOrFailedTables.length > 0 ? pendingOrFailedTables : selectedTables;
    if (targetTables.length === 0) return;
    setErrorMsg(null);
    setPushing(true);
    try {
      const res = await fetch('/api/sync/push', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope: 'all_pending',
          tickers: [],
          tables: targetTables,
          verified_only: true,
          conflict_mode: 'upsert',
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || `Quick sync failed (HTTP ${res.status})`);
      } else {
        setPushResult(data);
        setPreview(null);
        await onStatusRefresh();
        if (activeTab === 'logs') await loadLogs();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Quick sync request failed');
    } finally {
      setPushing(false);
    }
  };

  if (!open) return null;

  const toggleTable = (tbl: string) => {
    setPreview(null);
    setSelectedTables((prev) =>
      prev.includes(tbl) ? prev.filter((x) => x !== tbl) : [...prev, tbl]
    );
  };

  const toggleTicker = (sym: string) => {
    setPreview(null);
    setSelectedTickers((prev) =>
      prev.includes(sym) ? prev.filter((x) => x !== sym) : [...prev, sym]
    );
  };

  const handlePreview = async () => {
    setErrorMsg(null);
    setPushResult(null);
    if (selectedTables.length === 0) {
      setErrorMsg('Select at least one table to sync.');
      return;
    }
    if (scope === 'selected_tickers' && selectedTickers.length === 0) {
      setErrorMsg('Select at least one ticker for Selected Tickers scope.');
      return;
    }
    setPreviewing(true);
    try {
      const res = await fetch('/api/sync/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope,
          tickers: scope === 'selected_tickers' ? selectedTickers : [],
          tables: selectedTables,
          verified_only: verifiedOnly,
          conflict_mode: conflictMode,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || `Preview failed (HTTP ${res.status})`);
      } else {
        setPreview(data);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Preview request failed');
    } finally {
      setPreviewing(false);
    }
  };

  const handlePush = async () => {
    setErrorMsg(null);
    setPushing(true);
    try {
      const res = await fetch('/api/sync/push', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope,
          tickers: scope === 'selected_tickers' ? selectedTickers : [],
          tables: selectedTables,
          verified_only: verifiedOnly,
          conflict_mode: conflictMode,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || `Sync failed (HTTP ${res.status})`);
      } else {
        setPushResult(data);
        setPreview(null);
        await onStatusRefresh();
        if (activeTab === 'logs') await loadLogs();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Sync push request failed');
    } finally {
      setPushing(false);
    }
  };

  const cardBg = isDark ? 'bg-slate-900 border-slate-700 text-slate-100' : 'bg-white border-slate-200 text-slate-900';
  const subBg = isDark ? 'bg-slate-800/70 border-slate-700/80' : 'bg-slate-50 border-slate-200';
  const muted = isDark ? 'text-slate-400' : 'text-slate-500';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className={cn('w-full max-w-2xl max-h-[88vh] flex flex-col rounded-xl border shadow-2xl overflow-hidden', cardBg)}>
        {/* Header */}
        <div className={cn('flex items-center justify-between px-4 py-3 border-b', isDark ? 'border-slate-700' : 'border-slate-200')}>
          <div className="flex items-center gap-2.5">
            {status?.configured === false ? (
              <CloudOff size={18} className="text-rose-400" />
            ) : (
              <Cloud size={18} className="text-sky-400" />
            )}
            <div>
              <h2 className="text-sm font-bold tracking-tight">Cloud Sync (Local → Supabase)</h2>
              <p className={cn('text-[11px] font-mono', muted)}>
                Pending: {status?.total_pending ?? 0} · Failed: {status?.total_failed ?? 0} · Last Sync:{' '}
                {status?.latest_synced_at ? formatColomboDateTime(status.latest_synced_at) : 'Never'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={cn('p-1.5 rounded-lg transition-colors', isDark ? 'hover:bg-slate-800 text-slate-400' : 'hover:bg-slate-100 text-slate-500')}
            aria-label="Close Cloud Sync modal"
          >
            <X size={16} />
          </button>
        </div>

        {/* Tabs */}
        <div className={cn('flex items-center gap-1 px-4 pt-2 border-b text-xs font-semibold', isDark ? 'border-slate-800' : 'border-slate-200')}>
          <button
            type="button"
            onClick={() => setActiveTab('sync')}
            className={cn(
              'px-3 py-1.5 border-b-2 transition-colors',
              activeTab === 'sync'
                ? 'border-blue-500 text-blue-500'
                : 'border-transparent opacity-60 hover:opacity-100'
            )}
          >
            Sync Controls
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('logs')}
            className={cn(
              'px-3 py-1.5 border-b-2 transition-colors',
              activeTab === 'logs'
                ? 'border-blue-500 text-blue-500'
                : 'border-transparent opacity-60 hover:opacity-100'
            )}
          >
            Recent Logs
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          {!status?.configured && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-300 px-3 py-2 text-[11px]">
              <strong>Backend Credentials Missing:</strong> Set <code>SUPABASE_URL</code> and{' '}
              <code>SUPABASE_SERVICE_ROLE_KEY</code> in root <code>.env</code> (never in React).
            </div>
          )}

          {activeTab === 'sync' ? (
            <>
              {/* 1-Click Quick Sync Banner when pending/failed exist */}
              {totalPendingOrFailed > 0 && (
                <div className={cn('flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2', isDark ? 'border-amber-500/40 bg-amber-500/10' : 'border-amber-300 bg-amber-50')}>
                  <div className="text-[11px]">
                    <strong className={isDark ? 'text-amber-300' : 'text-amber-800'}>
                      {totalPendingOrFailed} pending/failed record(s)
                    </strong>{' '}
                    <span className={muted}>
                      in {pendingOrFailedTables.length} table(s) ready to push (verified only, upsert).
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={handleQuickSyncPending}
                    disabled={pushing || previewing || !status?.configured}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-[11px] font-bold transition-colors disabled:opacity-50"
                  >
                    {pushing && <Loader2 size={12} className="animate-spin" />}
                    {pushing ? 'Syncing...' : `Quick Sync Pending (${totalPendingOrFailed})`}
                  </button>
                </div>
              )}

              {/* Scope */}
              <div className="space-y-1.5">
                <label className={cn('block text-[10px] font-bold uppercase tracking-wider', muted)}>Sync Scope</label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: 'all_pending', label: 'Only Pending / Modified' },
                    { id: 'selected_tickers', label: 'Selected Tickers' },
                    { id: 'full_resync', label: 'Full Resync' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => {
                        setScope(opt.id as typeof scope);
                        setPreview(null);
                      }}
                      className={cn(
                        'px-2.5 py-2 rounded-lg border text-[11px] font-semibold transition-colors',
                        scope === opt.id
                          ? 'bg-blue-600/20 border-blue-500 text-blue-400'
                          : cn(subBg, 'hover:border-slate-500')
                      )}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Searchable Ticker Picker */}
              {scope === 'selected_tickers' && (
                <div className={cn('rounded-lg border p-2.5 space-y-2', subBg)}>
                  <div className="relative">
                    <Search size={13} className={cn('absolute left-2.5 top-2', muted)} />
                    <input
                      type="text"
                      value={tickerSearch}
                      onChange={(e) => setTickerSearch(e.target.value)}
                      placeholder="Search pending/failed tickers (e.g. JKH, HNB)..."
                      className={cn(
                        'w-full pl-7 pr-2.5 py-1.5 rounded border text-[11px] font-mono outline-none',
                        isDark ? 'bg-slate-900 border-slate-700 text-slate-100' : 'bg-white border-slate-300 text-slate-900'
                      )}
                    />
                  </div>
                  <div className="max-h-32 overflow-y-auto grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                    {tickerEntries.length === 0 ? (
                      <div className={cn('col-span-full py-2 text-center text-[11px]', muted)}>
                        No pending/failed tickers match your search.
                      </div>
                    ) : (
                      tickerEntries.map(([sym, counts]) => (
                        <label
                          key={sym}
                          className={cn(
                            'flex items-center justify-between gap-1 px-2 py-1 rounded border cursor-pointer text-[11px] font-mono',
                            selectedTickers.includes(sym)
                              ? 'border-blue-500 bg-blue-500/15'
                              : isDark ? 'border-slate-700 bg-slate-900/60' : 'border-slate-200 bg-white'
                          )}
                        >
                          <span className="flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={selectedTickers.includes(sym)}
                              onChange={() => toggleTicker(sym)}
                              className="accent-blue-600"
                            />
                            {sym}
                          </span>
                          <span className="text-[10px] text-amber-400">
                            {counts.pending}{counts.failed > 0 ? `/${counts.failed}!` : ''}
                          </span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
              )}

              {/* Modules / Tables */}
              <div className="space-y-1.5">
                <label className={cn('block text-[10px] font-bold uppercase tracking-wider', muted)}>Tables / Modules</label>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                  {DEFAULT_CORE_TABLES.map((tbl) => {
                    const tc = status?.per_table?.[tbl];
                    return (
                      <label
                        key={tbl}
                        className={cn('flex items-center justify-between gap-1 px-2 py-1 rounded border cursor-pointer text-[11px] font-mono', subBg)}
                      >
                        <span className="flex items-center gap-1.5 truncate">
                          <input
                            type="checkbox"
                            checked={selectedTables.includes(tbl)}
                            onChange={() => toggleTable(tbl)}
                            className="accent-blue-600"
                          />
                          <span className="truncate">{tbl}</span>
                        </span>
                        {tc && (tc.pending > 0 || tc.failed > 0) && (
                          <span className={cn('text-[10px] font-bold', tc.failed > 0 ? 'text-rose-400' : 'text-amber-400')}>
                            {tc.pending + tc.failed}
                          </span>
                        )}
                      </label>
                    );
                  })}
                </div>
                <div className={cn('text-[10px] font-bold uppercase tracking-wider pt-1', muted)}>
                  Optional Price & Derived Tables (Full Resync / Selected)
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                  {DERIVED_PRICE_TABLES.map((tbl) => (
                    <label
                      key={tbl}
                      className={cn('flex items-center gap-1.5 px-2 py-1 rounded border cursor-pointer text-[10px] font-mono', subBg)}
                    >
                      <input
                        type="checkbox"
                        checked={selectedTables.includes(tbl)}
                        onChange={() => toggleTable(tbl)}
                        className="accent-blue-600"
                      />
                      <span className="truncate">{tbl}</span>
                    </label>
                  ))}
                </div>
              </div>

              {/* Options */}
              <div className={cn('flex flex-wrap items-center justify-between gap-3 rounded-lg border px-3 py-2', subBg)}>
                <label className="flex items-center gap-2 cursor-pointer font-semibold">
                  <input
                    type="checkbox"
                    checked={verifiedOnly}
                    onChange={(e) => {
                      setVerifiedOnly(e.target.checked);
                      setPreview(null);
                    }}
                    className="accent-emerald-600"
                  />
                  Verified Reports Only (Recommended)
                </label>
                <div className="flex items-center gap-2">
                  <span className={cn('text-[10px] font-bold uppercase', muted)}>Conflict Mode:</span>
                  <select
                    value={conflictMode}
                    onChange={(e) => {
                      setConflictMode(e.target.value as 'upsert' | 'skip');
                      setPreview(null);
                    }}
                    className={cn(
                      'px-2 py-1 rounded border text-[11px] font-mono',
                      isDark ? 'bg-slate-900 border-slate-700 text-slate-100' : 'bg-white border-slate-300 text-slate-900'
                    )}
                  >
                    <option value="upsert">Upsert (Overwrite existing)</option>
                    <option value="skip">Skip existing</option>
                  </select>
                </div>
              </div>

              {errorMsg && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 text-rose-300 px-3 py-2 flex items-center gap-2 text-[11px]">
                  <AlertCircle size={14} className="shrink-0" />
                  <span>{errorMsg}</span>
                </div>
              )}

              {/* Preview Box */}
              {preview && (
                <div className={cn('rounded-lg border p-3 space-y-2', isDark ? 'border-sky-500/40 bg-sky-500/10' : 'border-sky-300 bg-sky-50')}>
                  <div className="flex items-center justify-between font-bold text-[11px]">
                    <span>Dry-Run Preview</span>
                    <span className="font-mono">
                      Insert: {preview.total_to_insert} · Update: {preview.total_to_update} · Skip: {preview.total_to_skip}
                    </span>
                  </div>
                  <div className="max-h-36 overflow-y-auto divide-y divide-slate-700/30 font-mono text-[10px]">
                    {preview.tables
                      .filter((r) => r.total > 0 || r.to_skip > 0)
                      .map((r) => (
                        <div key={r.table} className="flex justify-between py-1">
                          <span>{r.table}</span>
                          <span>
                            +{r.to_insert} / ~{r.to_update} / skip {r.to_skip}
                          </span>
                        </div>
                      ))}
                  </div>
                </div>
              )}

              {/* Push Result Summary */}
              {pushResult && (
                <div
                  className={cn(
                    'rounded-lg border p-3 space-y-2',
                    pushResult.failed > 0
                      ? 'border-amber-500/40 bg-amber-500/10'
                      : 'border-emerald-500/40 bg-emerald-500/10'
                  )}
                >
                  <div className="flex items-center justify-between font-bold text-[11px]">
                    <span className="flex items-center gap-1.5">
                      <CheckCircle2 size={14} className={pushResult.failed > 0 ? 'text-amber-400' : 'text-emerald-400'} />
                      Sync Complete
                    </span>
                    <span className="font-mono">
                      Synced: {pushResult.synced} · Skipped: {pushResult.skipped} · Failed: {pushResult.failed}
                    </span>
                  </div>
                  {pushResult.errors.length > 0 && (
                    <div>
                      <button
                        type="button"
                        onClick={() => setShowErrors((p) => !p)}
                        className="flex items-center gap-1 text-[10px] font-bold text-rose-400 hover:underline"
                      >
                        {showErrors ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                        {showErrors ? 'Hide' : 'Show'} {pushResult.errors.length} error(s)
                      </button>
                      {showErrors && (
                        <div className="mt-1.5 max-h-32 overflow-y-auto space-y-1 font-mono text-[10px] text-rose-300">
                          {pushResult.errors.map((e, i) => (
                            <div key={i} className="p-1.5 rounded bg-rose-950/40 border border-rose-500/20">
                              [{e.table}] {e.ticker || e.pk || ''}: {e.message}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            /* Recent Logs Tab */
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className={cn('text-[10px] font-bold uppercase tracking-wider', muted)}>Recent Sync History</span>
                <button
                  type="button"
                  onClick={loadLogs}
                  disabled={logsLoading}
                  className={cn('inline-flex items-center gap-1 px-2 py-1 rounded border text-[10px] font-semibold', subBg)}
                >
                  <RefreshCw size={11} className={logsLoading ? 'animate-spin' : ''} />
                  Refresh
                </button>
              </div>
              <div className={cn('rounded-lg border overflow-hidden divide-y', subBg, isDark ? 'divide-slate-700/60' : 'divide-slate-200')}>
                {logs.length === 0 ? (
                  <div className={cn('py-8 text-center text-[11px]', muted)}>
                    No cloud sync logs recorded yet.
                  </div>
                ) : (
                  logs.map((l) => (
                    <div key={l.id} className="px-3 py-2 flex items-start justify-between gap-3 text-[11px]">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 font-mono">
                          <span
                            className={cn(
                              'px-1.5 py-0.5 rounded text-[9px] font-bold uppercase',
                              l.status === 'synced'
                                ? 'bg-emerald-500/20 text-emerald-400'
                                : 'bg-rose-500/20 text-rose-400'
                            )}
                          >
                            {l.status}
                          </span>
                          <span className="font-semibold">{l.table_name}</span>
                          {l.ticker && <span className={muted}>{l.ticker}</span>}
                        </div>
                        <p className={cn('text-[10px] mt-0.5 break-words', muted)}>{l.message}</p>
                      </div>
                      <span className={cn('text-[10px] font-mono whitespace-nowrap', muted)}>
                        {formatColomboDateTime(l.synced_at)}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer Actions */}
        {activeTab === 'sync' && (
          <div className={cn('flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-t', isDark ? 'border-slate-700 bg-slate-900' : 'border-slate-200 bg-slate-50')}>
            <span className={cn('text-[10px]', muted)}>
              {selectedTables.length === 0
                ? 'Select at least one table and click Preview Changes first.'
                : !preview
                  ? 'Click Preview Changes first, or use Quick Sync Pending above.'
                  : preview.total_to_insert + preview.total_to_update === 0
                    ? 'Nothing new to sync for the current selection.'
                    : `Ready to sync ${preview.total_to_insert + preview.total_to_update} row(s).`}
            </span>
            <div className="flex items-center gap-2 ml-auto">
              <button
                type="button"
                onClick={onClose}
                className={cn('px-3 py-1.5 rounded-lg border text-xs font-semibold', subBg)}
              >
                Close
              </button>
              <button
                type="button"
                onClick={handlePreview}
                disabled={previewing || pushing}
                className={cn(
                  'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold transition-colors disabled:opacity-50',
                  isDark ? 'border-sky-500/50 text-sky-300 hover:bg-sky-500/15' : 'border-sky-500 text-sky-700 hover:bg-sky-50'
                )}
              >
                {previewing && <Loader2 size={13} className="animate-spin" />}
                Preview Changes
              </button>
              <button
                type="button"
                onClick={handlePush}
                disabled={pushing || previewing || !preview || preview.total_to_insert + preview.total_to_update === 0}
                title={
                  selectedTables.length === 0
                    ? 'Select at least one table first'
                    : !preview
                      ? 'Click Preview Changes first'
                      : undefined
                }
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold transition-colors disabled:opacity-40"
              >
                {pushing && <Loader2 size={13} className="animate-spin" />}
                {pushing ? 'Syncing...' : 'Sync Now'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default CloudSyncModal;
