import { useCallback, useEffect, useRef, useState } from 'react';

export interface OpsJobSnapshot {
  job_key: string;
  label: string;
  state: 'idle' | 'running' | 'completed' | 'failed';
  running: boolean;
  stage: string;
  progress_pct: number;
  message: string;
  error: string | null;
  result: any;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string | null;
  elapsed_sec: number;
  logs: string[];
}

export interface UseOpsJobsOptions {
  onJobCompleted?: (job: OpsJobSnapshot) => void;
  onJobFailed?: (job: OpsJobSnapshot) => void;
}

export function useOpsJobs(options?: UseOpsJobsOptions) {
  const [jobsByKey, setJobsByKey] = useState<Record<string, OpsJobSnapshot>>({});
  const [runtimeJobs, setRuntimeJobs] = useState<Record<string, any>>({});
  const [startingKeys, setStartingKeys] = useState<Record<string, boolean>>({});
  const prevStateRef = useRef<Record<string, string>>({});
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
        if (prev === 'running' && j.state === 'completed') {
          cbRef.current?.onJobCompleted?.(j);
        } else if (prev === 'running' && j.state === 'failed') {
          cbRef.current?.onJobFailed?.(j);
        }
        prevStateRef.current[j.job_key] = j.state;
      }
      setJobsByKey(map);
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
  const hasAnyActive = activeJobs.length > 0;

  useEffect(() => {
    if (!hasAnyActive) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();

    const tick = async () => {
      if (cancelled) return;
      await fetchSnapshot(ac.signal);
      if (!cancelled) {
        timerId = window.setTimeout(tick, 1500);
      }
    };
    timerId = window.setTimeout(tick, 1200);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [hasAnyActive, fetchSnapshot]);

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
          setJobsByKey((prev) => ({ ...prev, [j.job_key]: j }));
        } else {
          void fetchSnapshot();
        }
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

  const isJobBusy = useCallback(
    (jobKey: string) => Boolean(startingKeys[jobKey] || jobsByKey[jobKey]?.running),
    [startingKeys, jobsByKey],
  );

  return {
    jobsByKey,
    activeJobs,
    runtimeJobs,
    hasAnyActive,
    isJobBusy,
    triggerJob,
    refreshJobs: fetchSnapshot,
  };
}
