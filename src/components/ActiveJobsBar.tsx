import { useState } from 'react';
import { Activity, ChevronDown, ChevronRight, Copy, Square, Terminal } from 'lucide-react';
import type { OpsJobSnapshot, PipelineJobSnapshot } from '../lib/useOpsJobs.js';
import { useThemeTokens } from '../theme.js';
import { formatElapsed } from '../lib/timeFormat.js';
import { StatusBadge } from './ui/PagePrimitives.js';

function hubBadge(hub: string) {
  if (hub === 'coverage') return { label: 'Data Coverage', variant: 'blue' as const };
  if (hub === 'downloader') return { label: 'Downloader', variant: 'emerald' as const };
  return { label: 'System', variant: 'slate' as const };
}

function stateVariant(state: string): 'blue' | 'emerald' | 'amber' | 'rose' | 'slate' {
  if (state === 'running') return 'blue';
  if (state === 'waiting_cooldown' || state === 'paused' || state === 'pausing' || state === 'stopping') return 'amber';
  if (state === 'completed') return 'emerald';
  if (state === 'failed') return 'rose';
  return 'slate';
}

export function ActiveJobsBar({
  jobsByKey,
  pipelineJobs,
  runtimeCount = 0,
  title = 'Active Background Jobs',
  onCancelJob,
  isCancelling,
  onNavigateHub,
  hideJobKeys = [],
  hideJobKeyPrefixes = [],
  quietRowPrefixes = ['tier3_single:', 'fetch_symbol:', 'smart_recover:', 'smart_retry:'],
}: {
  jobsByKey: Record<string, OpsJobSnapshot>;
  pipelineJobs?: PipelineJobSnapshot[];
  runtimeCount?: number;
  title?: string;
  onCancelJob?: (jobKey: string) => void;
  isCancelling?: (jobKey: string) => boolean;
  onNavigateHub?: (hub: 'coverage' | 'downloader' | 'system') => void;
  hideJobKeys?: string[];
  hideJobKeyPrefixes?: string[];
  quietRowPrefixes?: string[];
}) {
  const t = useThemeTokens();
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [copiedState, setCopiedState] = useState<Record<string, string>>({});

  const fetchAndCopyLog = async (jobKey: string, fallbackLogs: string[], errorsOnly: boolean) => {
    const btnKey = `${jobKey}:${errorsOnly ? 'err' : 'all'}`;
    try {
      const url =
        jobKey === 'tier3_backfill'
          ? `/api/extraction/bulk-log?source=tier3&errors_only=${errorsOnly}`
          : jobKey === 'local_reextract'
            ? `/api/extraction/bulk-log?source=local_reextract&errors_only=${errorsOnly}`
            : `/api/ops/jobs/${encodeURIComponent(jobKey)}/log?errors_only=${errorsOnly}`;
      const res = await fetch(url);
      let text = '';
      let count = 0;
      if (res.ok) {
        const d = await res.json();
        text = String(d.text || '');
        count = Number(d.returned_lines ?? 0);
      } else {
        const src = errorsOnly
          ? fallbackLogs.filter((ln) => /error|failed|gate_rejected|skipped|unresolved|cooldown|timeout/i.test(ln))
          : fallbackLogs;
        text = src.join('\n');
        count = src.length;
      }
      await navigator.clipboard.writeText(text);
      setCopiedState((prev) => ({
        ...prev,
        [btnKey]: errorsOnly ? `Copied ${count} error${count === 1 ? '' : 's'} ✓` : `Copied ${count} line${count === 1 ? '' : 's'} ✓`,
      }));
      window.setTimeout(() => {
        setCopiedState((prev) => {
          const next = { ...prev };
          delete next[btnKey];
          return next;
        });
      }, 2200);
    } catch {
      // Clipboard blocked
    }
  };

  const normalizedList: PipelineJobSnapshot[] =
    pipelineJobs && pipelineJobs.length > 0
      ? pipelineJobs
      : (Object.values(jobsByKey) as OpsJobSnapshot[]).map((j) => ({
          job_key: j.job_key,
          job_type: j.job_type || 'ops',
          source_hub: j.source_hub || 'system',
          label: j.label,
          state: j.state,
          running: j.running,
          stage: j.stage,
          current_symbol: j.current_symbol ?? null,
          processed: j.processed ?? 0,
          total: j.total ?? 0,
          succeeded: j.succeeded ?? 0,
          failed: j.failed ?? 0,
          progress_pct: j.progress_pct,
          message: j.message,
          error: j.error,
          started_at: j.started_at,
          updated_at: j.updated_at,
          elapsed_sec: j.elapsed_sec,
          logs: j.logs || [],
          cancellable: j.cancellable ?? j.running,
        }));

  const isHidden = (jk: string) =>
    hideJobKeys.includes(jk) || hideJobKeyPrefixes.some((p) => jk.startsWith(p));
  const isQuietRow = (jk: string) =>
    quietRowPrefixes.some((p) => jk.startsWith(p));

  const sorted = [...normalizedList].sort((a, b) => {
    const rank = (x: PipelineJobSnapshot) => (x.running ? 0 : x.state === 'paused' ? 1 : 2);
    if (rank(a) !== rank(b)) return rank(a) - rank(b);
    return (b.updated_at || '').localeCompare(a.updated_at || '');
  });
  const runningAll = sorted.filter((j) => j.running && !isHidden(j.job_key));
  const quietRowRunningCount = runningAll.filter((j) => isQuietRow(j.job_key)).length;
  const visibleRunning = runningAll.filter((j) => !isQuietRow(j.job_key));
  const visiblePaused = sorted.filter((j) => j.state === 'paused' && !isHidden(j.job_key) && !isQuietRow(j.job_key));
  const visibleJobs = [...visibleRunning, ...visiblePaused];

  // Quiet when idle: hide completely when no active/paused global jobs exist
  if (visibleJobs.length === 0 && quietRowRunningCount === 0 && runtimeCount === 0) return null;
  if (visibleJobs.length === 0 && quietRowRunningCount > 0) {
    return (
      <div className={`${t.subCard} px-3 py-1.5 flex items-center justify-between gap-2 text-[10px] font-mono`}>
        <span className={`flex items-center gap-1.5 ${t.muted}`}>
          <Activity size={11} className="text-blue-500 animate-pulse" />
          <strong className={t.heading}>{quietRowRunningCount} row action{quietRowRunningCount > 1 ? 's' : ''} running</strong>
          <span>· live status shown directly on each row below</span>
        </span>
      </div>
    );
  }
  if (visibleJobs.length === 0) return null;

  return (
    <div className={`${t.card} p-3 space-y-2`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
        <div className="flex flex-wrap items-center gap-2">
          <Activity
            size={13}
            className={visibleRunning.length > 0 ? 'text-blue-500 animate-pulse' : t.muted}
          />
          <span className={`font-bold uppercase tracking-wider ${t.heading}`}>{title}</span>
          <StatusBadge variant={visibleRunning.length > 0 ? 'blue' : visiblePaused.length > 0 ? 'amber' : 'emerald'}>
            {visibleRunning.length > 0
              ? `${visibleRunning.length} Running`
              : `${visiblePaused.length} Paused`}
          </StatusBadge>
          {quietRowRunningCount > 0 && (
            <StatusBadge variant="slate" className="text-[9px]">
              +{quietRowRunningCount} row action{quietRowRunningCount > 1 ? 's' : ''}
            </StatusBadge>
          )}
        </div>
        <span className={`text-[10px] ${t.muted}`}>
          Live progress persists across tabs
        </span>
      </div>

      <div className="space-y-1.5">
        {visibleJobs.map((j) => {
          const open = expandedKey === j.job_key;
          const hb = hubBadge(j.source_hub);
          const hasCounts = j.total > 0;
          const pct = hasCounts
            ? Math.min(100, Math.max(0, j.progress_pct || Math.round((j.processed / j.total) * 100)))
            : j.running
              ? Math.max(12, j.progress_pct)
              : j.progress_pct;
          return (
            <div key={j.job_key} className={`${t.subCard} px-3 py-2 space-y-1.5`}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <StatusBadge variant={stateVariant(j.state)}>{j.state}</StatusBadge>
                  {onNavigateHub && (j.source_hub === 'coverage' || j.source_hub === 'downloader' || j.source_hub === 'system') ? (
                    <button
                      type="button"
                      onClick={() => onNavigateHub(j.source_hub as 'coverage' | 'downloader' | 'system')}
                      className="hover:opacity-80"
                    >
                      <StatusBadge variant={hb.variant}>{hb.label}</StatusBadge>
                    </button>
                  ) : (
                    <StatusBadge variant={hb.variant}>{hb.label}</StatusBadge>
                  )}
                  <strong className={t.heading}>{j.label}</strong>
                  {j.current_symbol && (
                    <StatusBadge variant="slate" className="text-[9px]">{j.current_symbol}</StatusBadge>
                  )}
                  <span className={`truncate max-w-[300px] text-[10px] ${t.muted}`}>
                    {hasCounts ? `${j.processed}/${j.total}` : j.stage}
                    {j.succeeded > 0 ? ` · ${j.succeeded} ok` : ''}
                    {j.failed > 0 ? ` · ${j.failed} err` : ''}
                    {!hasCounts && j.message ? ` — ${j.message}` : ''}
                  </span>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {j.elapsed_sec > 0 && (
                    <span className={`text-[10px] tabular-nums ${t.muted}`}>{formatElapsed(j.elapsed_sec)}</span>
                  )}
                  <button
                    type="button"
                    onClick={() => setExpandedKey(open ? null : j.job_key)}
                    className={`px-2 py-0.5 text-[10px] inline-flex items-center gap-1 ${t.secondaryBtn}`}
                  >
                    <Terminal size={11} />
                    {open ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                    Logs
                  </button>
                  {onCancelJob && j.cancellable && (
                    <button
                      type="button"
                      disabled={isCancelling?.(j.job_key)}
                      onClick={() => onCancelJob(j.job_key)}
                      className="px-2 py-0.5 text-[10px] font-bold uppercase inline-flex items-center gap-1 rounded-[var(--r-btn)] border border-rose-500/40 bg-rose-600/90 text-white hover:bg-rose-600 disabled:opacity-50"
                    >
                      <Square size={10} />
                      {isCancelling?.(j.job_key) ? 'Stopping…' : 'Stop'}
                    </button>
                  )}
                </div>
              </div>
              {(j.running || hasCounts) && (
                <div className="w-full h-1.5 rounded-full overflow-hidden bg-slate-500/20">
                  <div
                    className={`h-full transition-all duration-300 ${
                      j.state === 'paused' ? 'bg-amber-500' : j.state === 'failed' ? 'bg-rose-500' : 'bg-blue-500'
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              )}
              {j.error && (
                <div className={`text-[10px] font-mono ${t.isDark ? 'text-rose-400' : 'text-rose-700'}`}>
                  {j.error}
                </div>
              )}
              {open && (
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className={`text-[9.5px] font-mono ${t.muted}`}>
                      Showing latest {Math.min(50, j.logs.length)} of {j.total_log_lines ?? j.logs.length} lines
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => void fetchAndCopyLog(j.job_key, j.logs, false)}
                        className={`px-2 py-0.5 text-[9px] font-bold uppercase inline-flex items-center gap-1 ${t.secondaryBtn}`}
                      >
                        <Copy size={10} />{' '}
                        {copiedState[`${j.job_key}:all`] || `Copy Full (${j.total_log_lines ?? j.logs.length})`}
                      </button>
                      <button
                        type="button"
                        disabled={(j.error_log_count ?? 0) === 0 && j.logs.length > 0 && (j.total_log_lines ?? 0) > 0 && !j.logs.some((ln) => /error|failed|gate_rejected|skipped|unresolved/i.test(ln))}
                        onClick={() => void fetchAndCopyLog(j.job_key, j.logs, true)}
                        className={`px-2 py-0.5 text-[9px] font-bold uppercase inline-flex items-center gap-1 disabled:opacity-50 ${t.secondaryBtn}`}
                      >
                        <Copy size={10} />{' '}
                        {copiedState[`${j.job_key}:err`] || `Copy Errors (${j.error_log_count ?? 0})`}
                      </button>
                    </div>
                  </div>
                  <div className="bg-slate-950 text-slate-100 border border-slate-800 rounded p-2 text-[10px] font-mono max-h-32 overflow-y-auto space-y-0.5">
                    {j.logs.length === 0 ? (
                      <div className="opacity-60">No log lines recorded yet.</div>
                    ) : (
                      j.logs.slice(-50).map((ln, idx) => <div key={idx}>{ln}</div>)
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function CompactPipelineBanner({
  pipelineJobs,
  onOpenHub,
}: {
  pipelineJobs: PipelineJobSnapshot[];
  onOpenHub: (hub: 'coverage' | 'downloader' | 'system') => void;
}) {
  const t = useThemeTokens();
  const active = pipelineJobs.filter((j) => j.running);
  if (active.length === 0) return null;
  const top = active[0];
  const hub = top.source_hub === 'coverage' || top.source_hub === 'downloader' ? top.source_hub : 'system';
  return (
    <div className={`${t.card} px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono border-blue-500/40`}>
      <div className="flex items-center gap-2 min-w-0">
        <Activity size={12} className="text-blue-500 animate-pulse shrink-0" />
        <strong className={t.heading}>{active.length} running job(s):</strong>
        <span className={`truncate ${t.muted}`}>
          {top.label}
          {top.total > 0 ? ` (${top.processed}/${top.total})` : ''}
          {top.current_symbol ? ` · ${top.current_symbol}` : ''}
        </span>
      </div>
      <button
        type="button"
        onClick={() => onOpenHub(hub)}
        className={`px-2.5 py-0.5 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
      >
        View Pipeline
      </button>
    </div>
  );
}

export function JobStatusPill({ job }: { job?: OpsJobSnapshot | PipelineJobSnapshot }) {
  if (!job || job.state === 'idle') {
    return <StatusBadge variant="slate">Idle</StatusBadge>;
  }
  if (job.state === 'running') {
    return <StatusBadge variant="blue">Running ({formatElapsed(job.elapsed_sec)})</StatusBadge>;
  }
  if (job.state === 'waiting_cooldown') {
    return <StatusBadge variant="amber">Cooldown</StatusBadge>;
  }
  if (job.state === 'paused') {
    return <StatusBadge variant="amber">Paused</StatusBadge>;
  }
  if (job.state === 'completed') {
    return <StatusBadge variant="emerald">Done ({formatElapsed(job.elapsed_sec)})</StatusBadge>;
  }
  if (job.state === 'stopped') {
    return <StatusBadge variant="amber">Stopped</StatusBadge>;
  }
  return <StatusBadge variant="rose">Failed</StatusBadge>;
}
