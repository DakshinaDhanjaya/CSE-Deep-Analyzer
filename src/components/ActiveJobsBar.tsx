import { useState } from 'react';
import { Activity, ChevronDown, ChevronRight, Terminal } from 'lucide-react';
import type { OpsJobSnapshot } from '../lib/useOpsJobs.js';
import { useThemeTokens } from '../theme.js';
import { StatusBadge } from './ui/PagePrimitives.js';

export function ActiveJobsBar({
  jobsByKey,
  runtimeCount = 0,
  title = 'Active Background Processes',
}: {
  jobsByKey: Record<string, OpsJobSnapshot>;
  runtimeCount?: number;
  title?: string;
}) {
  const t = useThemeTokens();
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const allJobs = Object.values(jobsByKey).sort((a, b) => {
    if (a.running !== b.running) return a.running ? -1 : 1;
    return (b.updated_at || '').localeCompare(a.updated_at || '');
  });
  const runningJobs = allJobs.filter((j) => j.running);
  const recentJobs = runningJobs.length > 0 ? runningJobs : allJobs.slice(0, 2);

  if (recentJobs.length === 0 && runtimeCount === 0) return null;

  return (
    <div className={`${t.card} p-3 space-y-2`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
        <div className="flex items-center gap-2">
          <Activity
            size={13}
            className={runningJobs.length > 0 ? 'text-blue-500 animate-pulse' : t.muted}
          />
          <span className={`font-bold uppercase tracking-wider ${t.heading}`}>{title}</span>
          <StatusBadge variant={runningJobs.length > 0 ? 'blue' : 'emerald'}>
            {runningJobs.length > 0
              ? `${runningJobs.length} Running`
              : runtimeCount > 0
                ? `${runtimeCount} Worker Active`
                : 'Idle'}
          </StatusBadge>
        </div>
        <span className={`text-[10px] ${t.muted}`}>
          Non-blocking worker threads · other tabs remain responsive
        </span>
      </div>

      <div className="space-y-1.5">
        {recentJobs.map((j) => {
          const open = expandedKey === j.job_key;
          return (
            <div key={j.job_key} className={`${t.subCard} px-3 py-2 space-y-1.5`}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <StatusBadge
                    variant={
                      j.state === 'running'
                        ? 'blue'
                        : j.state === 'completed'
                          ? 'emerald'
                          : j.state === 'failed'
                            ? 'rose'
                            : 'slate'
                    }
                  >
                    {j.state}
                  </StatusBadge>
                  <strong className={t.heading}>{j.label}</strong>
                  <span className={`truncate max-w-[320px] text-[10px] ${t.muted}`}>
                    {j.stage} — {j.message}
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className={`text-[10px] tabular-nums ${t.muted}`}>{j.elapsed_sec.toFixed(1)}s</span>
                  <button
                    type="button"
                    onClick={() => setExpandedKey(open ? null : j.job_key)}
                    className={`px-2 py-0.5 text-[10px] inline-flex items-center gap-1 ${t.secondaryBtn}`}
                  >
                    <Terminal size={11} />
                    {open ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                    Logs
                  </button>
                </div>
              </div>
              {j.running && (
                <div className="w-full h-1 rounded-full overflow-hidden bg-slate-500/20">
                  <div
                    className="h-full bg-blue-500 transition-all duration-300"
                    style={{ width: `${Math.max(12, j.progress_pct)}%` }}
                  />
                </div>
              )}
              {open && (
                <div className="bg-slate-950 text-slate-100 border border-slate-800 rounded p-2 text-[10px] font-mono max-h-28 overflow-y-auto space-y-0.5">
                  {j.logs.length === 0 ? (
                    <div className="opacity-60">No log lines recorded yet.</div>
                  ) : (
                    j.logs.slice(-40).map((ln, idx) => <div key={idx}>{ln}</div>)
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function JobStatusPill({ job }: { job?: OpsJobSnapshot }) {
  if (!job || job.state === 'idle') {
    return <StatusBadge variant="slate">Idle</StatusBadge>;
  }
  if (job.state === 'running') {
    return <StatusBadge variant="blue">Running ({job.elapsed_sec.toFixed(0)}s)</StatusBadge>;
  }
  if (job.state === 'completed') {
    return <StatusBadge variant="emerald">Done ({job.elapsed_sec.toFixed(1)}s)</StatusBadge>;
  }
  return <StatusBadge variant="rose">Failed</StatusBadge>;
}
