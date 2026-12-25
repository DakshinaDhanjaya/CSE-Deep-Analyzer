import { useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  BellOff,
  Bell,
  Cloud,
  Database,
  Globe,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Square,
  X,
} from 'lucide-react';
import { getBadgeClass, useThemeTokens } from '../theme.js';

type TaskId = 'tv_ratios' | 'macro_values' | 'qual_scan_top25' | 'quick_sync';

interface HubTaskStatus {
  id: TaskId;
  enabled: boolean;
  interval_hours: number;
  trigger_after_recompute: boolean | null;
  verified_only: boolean | null;
  muted: boolean;
  running: boolean;
  last_run_at: string | null;
  last_status: string;
  last_message: string;
  last_duration_ms: number | null;
  next_run_at: string | null;
  progress: {
    running?: boolean;
    processed?: number;
    total?: number;
    current_ticker?: string | null;
  } | null;
}

export interface SyncHubStatus {
  offline_mode: boolean;
  qual_muted: boolean;
  scheduler_active: boolean;
  tasks: Record<TaskId, HubTaskStatus>;
}

const INTERVAL_PRESETS: Record<TaskId, Array<{ label: string; hours: number }>> = {
  tv_ratios: [
    { label: '6h', hours: 6 },
    { label: '12h', hours: 12 },
    { label: '24h (1d)', hours: 24 },
    { label: '48h (2d)', hours: 48 },
    { label: '168h (7d)', hours: 168 },
  ],
  macro_values: [
    { label: '24h (1d)', hours: 24 },
    { label: '72h (3d)', hours: 72 },
    { label: '168h (7d)', hours: 168 },
    { label: '336h (14d)', hours: 336 },
  ],
  qual_scan_top25: [
    { label: '168h (7d)', hours: 168 },
    { label: '336h (14d)', hours: 336 },
    { label: '720h (30d)', hours: 720 },
  ],
  quick_sync: [
    { label: '1h', hours: 1 },
    { label: '6h', hours: 6 },
    { label: '12h', hours: 12 },
    { label: '24h (1d)', hours: 24 },
  ],
};

function fmtTime(iso: string | null | undefined): string {
  if (!iso) return 'Never';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function statusVariant(st: string): 'emerald' | 'amber' | 'rose' | 'blue' | 'slate' {
  switch (st) {
    case 'ok':
    case 'completed':
      return 'emerald';
    case 'running':
      return 'blue';
    case 'partial':
    case 'skipped_offline':
    case 'skipped_muted':
    case 'skipped_no_keys':
    case 'skipped_unconfigured':
    case 'skipped_already_running':
    case 'stopped':
      return 'amber';
    case 'error':
      return 'rose';
    default:
      return 'slate';
  }
}

interface DataSyncHubModalProps {
  open: boolean;
  onClose: () => void;
  onDataChanged?: () => void;
  onOpenCloudSync?: () => void;
}

export default function DataSyncHubModal({
  open,
  onClose,
  onDataChanged,
  onOpenCloudSync,
}: DataSyncHubModalProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [status, setStatus] = useState<SyncHubStatus | null>(null);
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyTask, setBusyTask] = useState<TaskId | null>(null);

  const load = useCallback(async () => {
    try {
      const [hubRes, syncRes] = await Promise.all([
        fetch('/api/sync-hub/status'),
        fetch('/api/sync/status'),
      ]);
      if (hubRes.ok) setStatus((await hubRes.json()) as SyncHubStatus);
      if (syncRes.ok) {
        const sd = await syncRes.json();
        setPendingCount(Number(sd?.total_pending ?? 0));
      }
    } catch {
      // keep existing state when offline
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    void load();
    const timer = window.setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [open, load]);

  if (!open) return null;

  const updateConfig = async (patch: Record<string, unknown>) => {
    setError(null);
    try {
      const res = await fetch('/api/sync-hub/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to update schedule');
      setStatus(data as SyncHubStatus);
    } catch (err: any) {
      setError(err.message || 'Failed to save schedule');
    }
  };

  const toggleMute = async () => {
    if (!status) return;
    setError(null);
    try {
      const res = await fetch('/api/sync-hub/mute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ muted: !status.qual_muted }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to update mute');
      setStatus(data as SyncHubStatus);
      setNotice(!status.qual_muted ? 'Qualitative AI scans muted.' : 'Qualitative AI scans unmuted.');
    } catch (err: any) {
      setError(err.message || 'Failed to toggle mute');
    }
  };

  const runTask = async (taskId: TaskId) => {
    setBusyTask(taskId);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/sync-hub/run/${taskId}?background=true`, { method: 'POST' });
      const data = await res.json();
      if (res.status === 409) {
        setNotice(`${taskId} is already running.`);
      } else if (!res.ok) {
        throw new Error(data.error || `Failed to start ${taskId}`);
      } else if (data.started) {
        setNotice(`Started ${taskId}...`);
      } else if (data.message) {
        setNotice(data.message);
      }
      await load();
      onDataChanged?.();
    } catch (err: any) {
      setError(err.message || `Failed to run ${taskId}`);
    } finally {
      setBusyTask(null);
    }
  };

  const stopTask = async (taskId: TaskId) => {
    setError(null);
    try {
      await fetch(`/api/sync-hub/stop/${taskId}`, { method: 'POST' });
      setNotice(`Stop requested for ${taskId}.`);
      await load();
    } catch (err: any) {
      setError(err.message || 'Failed to stop task');
    }
  };

  const renderTaskRow = (
    taskId: TaskId,
    title: string,
    desc: string,
    icon: ReactNode,
    extraControls?: ReactNode,
  ) => {
    const task = status?.tasks?.[taskId];
    const running = Boolean(task?.running);
    const variant = statusVariant(task?.last_status || 'idle');
    const prog = task?.progress;
    const progPct =
      prog && prog.total && prog.total > 0
        ? Math.max(0, Math.min(100, Math.round(((prog.processed || 0) / prog.total) * 100)))
        : 0;

    return (
      <div
        key={taskId}
        className={`rounded-[var(--radius-card)] border p-3.5 space-y-2.5 ${
          isDark ? 'border-white/10 bg-slate-900/50' : 'border-slate-200 bg-slate-50/70'
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex items-start gap-2.5 min-w-0">
            <div className={`p-2 rounded-[var(--radius-control)] border shrink-0 ${isDark ? 'border-white/10 bg-slate-800' : 'border-slate-200 bg-white'}`}>
              {icon}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`font-bold text-xs ${t.heading}`}>{title}</span>
                <span className={`px-1.5 py-0.5 text-[9px] font-mono font-bold uppercase rounded border ${getBadgeClass(variant, isDark)}`}>
                  {task?.last_status || 'idle'}
                </span>
                {task?.verified_only && (
                  <span className={`px-1.5 py-0.5 text-[9px] font-mono font-semibold uppercase rounded border inline-flex items-center gap-1 ${getBadgeClass('emerald', isDark)}`}>
                    <ShieldCheck size={9} /> Verified Only
                  </span>
                )}
              </div>
              <div className={`text-[11px] ${t.muted} mt-0.5`}>{desc}</div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {running && taskId === 'qual_scan_top25' ? (
              <button
                type="button"
                onClick={() => void stopTask(taskId)}
                className={`px-2.5 py-1.5 text-[11px] font-semibold btn-destructive inline-flex items-center gap-1`}
              >
                <Square size={11} /> Stop
              </button>
            ) : (
              <button
                type="button"
                disabled={running || busyTask === taskId || Boolean(status?.offline_mode) || (taskId === 'qual_scan_top25' && Boolean(status?.qual_muted))}
                onClick={() => void runTask(taskId)}
                className={`px-2.5 py-1.5 text-[11px] uppercase tracking-wider inline-flex items-center gap-1 disabled:opacity-45 ${
                  taskId === 'quick_sync' ? t.primaryBtn : t.secondaryBtn
                }`}
              >
                <RefreshCw size={11} className={running || busyTask === taskId ? 'animate-spin' : ''} />
                {running ? 'Running...' : 'Run Now'}
              </button>
            )}
          </div>
        </div>

        {running && taskId === 'qual_scan_top25' && prog && (
          <div className="space-y-1">
            <div className="flex justify-between text-[10px] font-mono text-slate-400">
              <span>{prog.current_ticker ? `Scanning ${prog.current_ticker}` : 'Scanning...'}</span>
              <span>{prog.processed || 0}/{prog.total || 25} ({progPct}%)</span>
            </div>
            <div className={`h-1.5 rounded-full overflow-hidden ${isDark ? 'bg-slate-800' : 'bg-slate-200'}`}>
              <div className="h-full bg-emerald-500 transition-all" style={{ width: `${progPct}%` }} />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-500/15 text-[10px] font-mono">
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-1.5 cursor-pointer font-sans font-semibold text-[11px]">
              <input
                type="checkbox"
                checked={Boolean(task?.enabled)}
                onChange={(e) => void updateConfig({ [taskId]: { enabled: e.target.checked } })}
                className="accent-emerald-500"
              />
              <span>Auto</span>
            </label>
            <select
              value={task?.interval_hours ?? INTERVAL_PRESETS[taskId][0].hours}
              onChange={(e) => void updateConfig({ [taskId]: { interval_hours: Number(e.target.value) } })}
              className={`px-2 py-1 rounded-[var(--r-btn)] border text-[10px] font-mono ${isDark ? 'bg-slate-900 border-white/15 text-slate-200' : 'bg-white border-slate-300 text-slate-800'}`}
            >
              {INTERVAL_PRESETS[taskId].map((opt) => (
                <option key={opt.hours} value={opt.hours}>
                  Every {opt.label}
                </option>
              ))}
            </select>
            {extraControls}
          </div>
          <div className={t.muted}>
            Last: <strong className={t.heading}>{fmtTime(task?.last_run_at)}</strong>
            {task?.last_message ? ` · ${task.last_message}` : ''}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Data and Sync Hub"
        className={`w-full max-w-2xl max-h-[88vh] overflow-y-auto rounded-[var(--radius-panel)] border shadow-2xl p-5 space-y-4 ${
          isDark ? 'bg-slate-950 border-white/15 text-slate-100' : 'bg-white border-slate-200 text-slate-900'
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className={`text-base font-bold flex items-center gap-2 ${t.heading}`}>
              <Database size={16} className="text-emerald-500" />
              Data &amp; Sync Hub
            </h2>
            <p className={`text-xs ${t.muted}`}>
              Unified refresh controls, auto-refresh scheduler, and verified-only Supabase Quick Sync.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Data & Sync Hub"
            className={`p-1.5 rounded-lg border ${isDark ? 'border-white/10 hover:bg-white/10' : 'border-slate-200 hover:bg-slate-100'}`}
          >
            <X size={15} />
          </button>
        </div>

        {status?.offline_mode && (
          <div className={`px-3 py-2 rounded-[var(--r-btn)] border text-xs font-mono ${getBadgeClass('amber', isDark)}`}>
            Offline mode is enabled — scheduled and manual network refreshes/syncs are paused safely.
          </div>
        )}
        {error && <div className={`px-3 py-2 rounded-[var(--r-btn)] border text-xs font-mono ${getBadgeClass('rose', isDark)}`}>{error}</div>}
        {notice && <div className={`px-3 py-2 rounded-[var(--r-btn)] border text-xs font-mono ${getBadgeClass('emerald', isDark)}`}>{notice}</div>}

        <div className="space-y-2.5">
          <div className={`text-[10px] font-mono font-bold uppercase tracking-wider ${t.muted}`}>
            Refresh Sources
          </div>
          {renderTaskRow(
            'tv_ratios',
            'TV Ratios (TradingView)',
            'Cross-check P/E, P/B, ROE, Div Yield & close prices against TradingView Sri Lanka.',
            <RefreshCw size={14} className="text-emerald-500" />,
          )}
          {renderTaskRow(
            'macro_values',
            'Macro Values (SL Regime)',
            'Refresh CBSL, IMF, inflation, FX & political macro regime snapshot.',
            <Globe size={14} className="text-amber-500" />,
          )}
          {renderTaskRow(
            'qual_scan_top25',
            'Scan Top 25 (Qualitative AI)',
            'Scan top 25 ranked PDFs for one-offs, red flags & catalysts (quota-capped >= 7d).',
            <Sparkles size={14} className="text-emerald-500" />,
            <button
              type="button"
              onClick={() => void toggleMute()}
              className={`px-2 py-0.5 rounded-[var(--r-btn)] border text-[10px] font-sans font-semibold inline-flex items-center gap-1 ${
                status?.qual_muted ? getBadgeClass('amber', isDark) : getBadgeClass('slate', isDark)
              }`}
            >
              {status?.qual_muted ? <BellOff size={10} /> : <Bell size={10} />}
              {status?.qual_muted ? 'Muted' : 'Mute'}
            </button>,
          )}
        </div>

        <div className="space-y-2.5 pt-2 border-t border-slate-500/20">
          <div className="flex items-center justify-between">
            <div className={`text-[10px] font-mono font-bold uppercase tracking-wider ${t.muted}`}>
              Cloud Sync ({pendingCount} pending)
            </div>
            {onOpenCloudSync && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onOpenCloudSync();
                }}
                className="text-[11px] font-semibold text-emerald-500 hover:underline"
              >
                Open Advanced Sync →
              </button>
            )}
          </div>
          {renderTaskRow(
            'quick_sync',
            'Quick Sync — Verified Only',
            'Push only verified/valid rows (never needs_review or failed) to Supabase.',
            <Cloud size={14} className="text-emerald-500" />,
            <label className="inline-flex items-center gap-1.5 cursor-pointer font-sans text-[10px]">
              <input
                type="checkbox"
                checked={Boolean(status?.tasks?.quick_sync?.trigger_after_recompute)}
                onChange={(e) =>
                  void updateConfig({
                    quick_sync: { trigger_after_recompute: e.target.checked },
                  })
                }
                className="accent-emerald-500"
              />
              <span>After recompute/scan</span>
            </label>,
          )}
        </div>
      </div>
    </div>
  );
}
