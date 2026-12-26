import { useCallback, useEffect, useRef, useState } from 'react';

export interface OpsJobSnapshot {
  job_key: string;
  source_hub?: 'coverage' | 'downloader' | 'system' | string;
  job_type?: string;
  current_symbol?: string | null;
  processed?: number;
  total?: number;
  succeeded?: number;
  failed?: number;
  label: string;
  state: 'idle' | 'running' | 'paused' | 'waiting_cooldown' | 'stopping' | 'stopped' | 'completed' | 'failed';
  running: boolean;
  stage: string;
  progress_pct: number;
  message: string;
  outcome?: 'verified' | 'updated' | 'no_change' | 'failed' | null;
  summary?: string | null;
  before_status?: string | null;
  after_status?: string | null;
  fields_updated?: number;
  error_reason?: string | null;
  error: string | null;
  fixed_by_python?: number;
  fixed_by_ai?: number;
  ai_quota_skipped?: number;
  still_unresolved?: number;
  ai_quota_exhausted?: boolean;
  result: any;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string | null;
  elapsed_sec: number;
  logs: string[];
  total_log_lines?: number;
  error_log_count?: number;
  cancellable?: boolean;
}

export interface PipelineJobSnapshot {
  job_key: string;
  job_type: string;
  source_hub: 'coverage' | 'downloader' | 'system' | string;
  label: string;
  state: string;
  running: boolean;
  stage: string;
  current_symbol: string | null;
  processed: number;
  total: number;
  succeeded: number;
  failed: number;
  progress_pct: number;
  message: string;
  outcome?: 'verified' | 'updated' | 'no_change' | 'failed' | null;
  summary?: string | null;
  before_status?: string | null;
  after_status?: string | null;
  fields_updated?: number;
  error_reason?: string | null;
  error: string | null;
  fixed_by_python?: number;
  fixed_by_ai?: number;
  ai_quota_skipped?: number;
  still_unresolved?: number;
  ai_quota_exhausted?: boolean;
  started_at: string | null;
  updated_at: string | null;
  elapsed_sec: number;
  logs: string[];
  total_log_lines?: number;
  error_log_count?: number;
  cancellable: boolean;
}

export interface UseOpsJobsOptions {
  onJobCompleted?: (job: OpsJobSnapshot) => void;
  onJobFailed?: (job: OpsJobSnapshot) => void;
  onPipelineJobFinished?: (job: PipelineJobSnapshot) => void;
  pollWhenIdleMs?: number;
}

export function useOpsJobs(options?: UseOpsJobsOptions) {
  const [jobsByKey, setJobsByKey] = useState<Record<string, OpsJobSnapshot>>({});
  const [pipelineJobs, setPipelineJobs] = useState<PipelineJobSnapshot[]>([]);
  const [runtimeJobs, setRuntimeJobs] = useState<Record<string, any>>({});
  const [activePipelineCount, setActivePipelineCount] = useState(0);
  const [pausedPipelineCount, setPausedPipelineCount] = useState(0);
  const [startingKeys, setStartingKeys] = useState<Record<string, boolean>>({});
  const [cancellingKeys, setCancellingKeys] = useState<Record<string, boolean>>({});
  const prevStateRef = useRef<Record<string, string>>({});
  const prevPipeStateRef = useRef<Record<string, boolean>>({});
  const cbRef = useRef<UseOpsJobsOptions | undefined>(options);
  cbRef.current = options;

  const fetchSnapshot = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await fetch('/api/ops/jobs', { signal });
      if (!res.ok) return;
      const data = await res.json();
      const list: OpsJobSnapshot[] = Array.isArray(data.jobs) ? data.jobs : [];
      const map: Record<string, OpsJobSnapshot> = {};
      for (const j of list) {
        map[j.job_key] = j;
        const prev = prevStateRef.current[j.job_key];
        if (prev === 'running' && j.state === 'completed' && j.outcome !== 'failed') {
          cbRef.current?.onJobCompleted?.(j);
        } else if (prev === 'running' && (j.state === 'failed' || j.outcome === 'failed')) {
          cbRef.current?.onJobFailed?.(j);
        }
        prevStateRef.current[j.job_key] = j.state;
      }
      setJobsByKey(map);

      const pList: PipelineJobSnapshot[] = Array.isArray(data.pipeline_jobs) ? data.pipeline_jobs : [];
      for (const pj of pList) {
        const wasRunning = prevPipeStateRef.current[pj.job_key];
        if (wasRunning === true && !pj.running && pj.state !== 'paused') {
          cbRef.current?.onPipelineJobFinished?.(pj);
        }
        prevPipeStateRef.current[pj.job_key] = Boolean(pj.running);
      }
      setPipelineJobs(pList);
      setActivePipelineCount(
        typeof data.active_pipeline_count === 'number'
          ? data.active_pipeline_count
          : pList.filter((p) => p.running).length,
      );
      setPausedPipelineCount(
        typeof data.paused_pipeline_count === 'number'
          ? data.paused_pipeline_count
          : pList.filter((p) => p.state === 'paused').length,
      );

      if (data.runtime && typeof data.runtime === 'object') {
        setRuntimeJobs(data.runtime);
      }
    } catch {
      // Ignore transient network/abort errors during background polling
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void fetchSnapshot(ac.signal);
    return () => ac.abort();
  }, [fetchSnapshot]);

  const activeJobs = (Object.values(jobsByKey) as OpsJobSnapshot[]).filter((j) => j.running);
  const hasAnyActive = activeJobs.length > 0 || activePipelineCount > 0;
  const idleMs = options?.pollWhenIdleMs ?? 0;

  useEffect(() => {
    if (!hasAnyActive && idleMs <= 0) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();

    const tick = async () => {
      if (cancelled) return;
      await fetchSnapshot(ac.signal);
      if (!cancelled) {
        timerId = window.setTimeout(tick, hasAnyActive ? 1500 : idleMs);
      }
    };
    timerId = window.setTimeout(tick, hasAnyActive ? 1200 : idleMs);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [hasAnyActive, idleMs, fetchSnapshot]);

  const triggerJob = useCallback(
    async (
      jobKey: string,
      url: string,
      init?: RequestInit,
    ): Promise<{ ok: boolean; alreadyRunning?: boolean; message?: string; error?: string }> => {
      setStartingKeys((prev) => ({ ...prev, [jobKey]: true }));
      try {
        const res = await fetch(url, { method: 'POST', ...init });
        const data = await res.json().catch(() => ({} as any));
        if (!res.ok) {
          return {
            ok: false,
            error: data?.error || data?.detail || `Request failed (HTTP ${res.status})`,
          };
        }
        if (data?.job && data.job.job_key) {
          const j = data.job as OpsJobSnapshot;
          prevStateRef.current[j.job_key] = j.state;
          prevPipeStateRef.current[j.job_key] = Boolean(j.running);
          setJobsByKey((prev) => ({ ...prev, [j.job_key]: j }));
        }
        void fetchSnapshot();
        return {
          ok: true,
          alreadyRunning: Boolean(data?.already_running),
          message: data?.message || data?.job?.message,
        };
      } catch (err: any) {
        return { ok: false, error: err?.message || 'Network error starting job' };
      } finally {
        setStartingKeys((prev) => {
          const next = { ...prev };
          delete next[jobKey];
          return next;
        });
      }
    },
    [fetchSnapshot],
  );

  const cancelJob = useCallback(
    async (jobKey: string): Promise<{ ok: boolean; message?: string }> => {
      setCancellingKeys((prev) => ({ ...prev, [jobKey]: true }));
      try {
        const res = await fetch(`/api/ops/jobs/${encodeURIComponent(jobKey)}/cancel`, { method: 'POST' });
        const data = await res.json().catch(() => ({} as any));
        void fetchSnapshot();
        return { ok: res.ok && Boolean(data?.success), message: data?.message || data?.error };
      } catch (err: any) {
        return { ok: false, message: err?.message || 'Failed to cancel job' };
      } finally {
        setCancellingKeys((prev) => {
          const next = { ...prev };
          delete next[jobKey];
          return next;
        });
      }
    },
    [fetchSnapshot],
  );

  const isJobBusy = useCallback(
    (jobKey: string) =>
      Boolean(
        startingKeys[jobKey] ||
          jobsByKey[jobKey]?.running ||
          pipelineJobs.some((p) => p.job_key === jobKey && p.running),
      ),
    [startingKeys, jobsByKey, pipelineJobs],
  );

  const isCancelling = useCallback(
    (jobKey: string) => Boolean(cancellingKeys[jobKey]),
    [cancellingKeys],
  );

  return {
    jobsByKey,
    activeJobs,
    pipelineJobs,
    runtimeJobs,
    activePipelineCount,
    pausedPipelineCount,
    hasAnyActive,
    isJobBusy,
    isCancelling,
    triggerJob,
    cancelJob,
    refreshJobs: fetchSnapshot,
  };
}
