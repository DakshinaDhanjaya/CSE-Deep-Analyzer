import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle,
  CloudUpload,
  Cpu,
  Database,
  HardDrive,
  RefreshCw,
  Sliders,
  Sparkles,
  Square,
  WifiOff,
  Wrench,
} from 'lucide-react';
import type { AppSettings, PerformanceProfile, SystemStatusResponse } from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { useOpsJobs } from '../lib/useOpsJobs.js';
import { ActiveJobsBar, JobStatusPill } from './ActiveJobsBar.js';
import MacroControlPanel from './MacroControlPanel.js';
import CloudAccessCard from './CloudAccessCard.js';
import { AuditDrawer, InfoHint, SectionCard } from './ui/MetricHelp.js';
import { PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';

const CSE_DEFAULT_SETTINGS = {
  pillar_weights: { valuation: 30, quality: 25, growth: 20, momentum: 15, liquidity: 0 },
  risk_free_rate: 0.10,
  stale_filing_warn_days: 110,
  stale_filing_cap_days: 390,
  tv_divergence_threshold_pct: 35.0,
};

export default function SystemPage() {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [syncStatus, setSyncStatus] = useState<any>(null);
  const [qualStatus, setQualStatus] = useState<any>(null);
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    try {
      const res = await fetch('/api/settings');
      if (res.ok) setAppSettings(await res.json());
    } catch {
      // Non-fatal
    }
  }, []);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/system/status');
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to load system status');
      setStatus(data);
    } catch (err: any) {
      setError(err.message || 'Failed to load system status');
    } finally {
      setLoading(false);
    }
  }, []);

  const loadSyncStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/sync/status');
      if (res.ok) setSyncStatus(await res.json());
    } catch {
      // Non-fatal
    }
  }, []);

  const loadQualStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/qualitative/status');
      if (res.ok) setQualStatus(await res.json());
    } catch {
      // Non-fatal
    }
  }, []);

  useEffect(() => {
    void Promise.all([loadStatus(), loadSettings(), loadSyncStatus(), loadQualStatus()]);
  }, [loadStatus, loadSettings, loadSyncStatus, loadQualStatus]);

  // Poll qualitative batch status independently only while running
  useEffect(() => {
    if (!qualStatus?.running) return;
    const ac = new AbortController();
    const timer = window.setInterval(() => {
      void fetch('/api/qualitative/status', { signal: ac.signal })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d) setQualStatus(d);
        })
        .catch(() => {});
    }, 2000);
    return () => {
      ac.abort();
      window.clearInterval(timer);
    };
  }, [qualStatus?.running]);

  const ops = useOpsJobs({
    onJobCompleted: (job) => {
      setNotice(job.message || `${job.label} completed.`);
      if (job.job_key === 'backup_db') void loadStatus();
      if (job.job_key === 'cloud_quick_sync' || job.job_key === 'cloud_full_sync') void loadSyncStatus();
    },
    onJobFailed: (job) => {
      setError(job.error || job.message || `${job.label} failed.`);
    },
  });

  const handleSaveScoringSettings = async (override?: Partial<AppSettings>) => {
    if (!appSettings) return;
    const next = { ...appSettings, ...(override || {}) };
    const wSum =
      Number(next.pillar_weights.valuation) +
      Number(next.pillar_weights.quality) +
      Number(next.pillar_weights.growth) +
      Number(next.pillar_weights.momentum);
    if (Math.abs(wSum - 1.0) > 0.02) {
      setError(`Pillar weights must sum to 1.00 (currently ${wSum.toFixed(2)}).`);
      return;
    }
    setSavingKey('scoring_settings');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pillar_weights: next.pillar_weights,
          risk_free_rate: Number(next.risk_free_rate),
          stale_filing_warn_days: Number(next.stale_filing_warn_days),
          stale_filing_cap_days: Number(next.stale_filing_cap_days),
          tv_divergence_threshold_pct: Number(next.tv_divergence_threshold_pct),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Failed to save scoring settings');
      setAppSettings(data);
      // Kick off recompute asynchronously so saving never freezes the UI
      const r = await ops.triggerJob('recompute_all', '/api/screener/recompute-all?background=true');
      setNotice(
        r.ok
          ? 'Settings saved. Background score recompute started cleanly.'
          : 'Settings saved (note: background recompute could not start automatically).',
      );
    } catch (err: any) {
      setError(err.message || 'Failed to save scoring settings');
    } finally {
      setSavingKey(null);
    }
  };

  const handleBgAction = async (jobKey: string, url: string, label: string, body?: Record<string, unknown>) => {
    setError(null);
    setNotice(null);
    const res = await ops.triggerJob(
      jobKey,
      url,
      body
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : undefined,
    );
    if (!res.ok) {
      setError(res.error || `${label} failed to start`);
    } else if (res.alreadyRunning) {
      setNotice(`${label} is already running in the background.`);
    } else {
      setNotice(`Started ${label} in background — other tabs remain responsive.`);
    }
  };

  const handleStartQualTop = async () => {
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/qualitative/scan-top?limit=25', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Failed to start qualitative scan');
      setQualStatus(data.status || data);
      setNotice('Started Top 25 Qualitative PDF scan in background.');
    } catch (err: any) {
      setError(err.message || 'Failed to start qualitative scan');
    }
  };

  const handleStopQualTop = async () => {
    try {
      const res = await fetch('/api/qualitative/stop', { method: 'POST' });
      const data = await res.json();
      if (res.ok) setQualStatus(data);
    } catch {
      // Non-fatal
    }
  };

  const handleSelectProfile = async (profile: PerformanceProfile) => {
    setSavingKey('profile');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/system/profile', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ performance_profile: profile }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to update profile');
      setStatus(data);
      setNotice(`Performance profile set to ${profile.toUpperCase()} (${data.parse_workers} worker(s)).`);
    } catch (err: any) {
      setError(err.message || 'Failed to update performance profile');
    } finally {
      setSavingKey(null);
    }
  };

  const handleToggleOffline = async (nextOffline: boolean) => {
    setSavingKey('offline');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/system/offline', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ offline_mode: nextOffline }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to update offline mode');
      setStatus(data);
      setNotice(
        nextOffline
          ? 'Offline mode is ON. Downloader and CSE proxy network calls are blocked.'
          : 'Offline mode is OFF. Downloader and CSE proxy network calls are enabled.',
      );
    } catch (err: any) {
      setError(err.message || 'Failed to update offline mode');
    } finally {
      setSavingKey(null);
    }
  };

  const totalPendingSync = syncStatus?.total_pending ?? syncStatus?.pending_count ?? null;

  return (
    <PageShell>
      <PageHeader
        icon={<Cpu size={18} className="text-blue-500" />}
        title="System & Operations Hub"
        subtitle="Non-blocking background compute, Top-10 SL macro controls, cloud publishing, scoring guards, and database maintenance"
        actions={
          <div className="flex items-center gap-2">
            {totalPendingSync != null && (
              <StatusBadge variant={Number(totalPendingSync) > 0 ? 'amber' : 'emerald'}>
                {Number(totalPendingSync) > 0 ? `${totalPendingSync} Unsynced` : 'Cloud Up to Date'}
              </StatusBadge>
            )}
            <button
              type="button"
              onClick={() => void Promise.all([loadStatus(), loadSyncStatus(), loadQualStatus(), ops.refreshJobs()])}
              disabled={loading}
              className={`px-3 py-1.5 text-[11px] uppercase tracking-wider flex items-center gap-1.5 ${t.secondaryBtn}`}
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Refresh Status
            </button>
          </div>
        }
      />

      {error && (
        <div className={`border rounded-[var(--r-card)] px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('rose', isDark)}`}>
          <AlertTriangle size={14} className="shrink-0" /> {error}
        </div>
      )}
      {notice && (
        <div className={`border rounded-[var(--r-card)] px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('emerald', isDark)}`}>
          <CheckCircle size={14} className="shrink-0" /> {notice}
        </div>
      )}

      {/* Top Active Background Processes Bar */}
      <ActiveJobsBar jobsByKey={ops.jobsByKey} runtimeCount={Object.keys(ops.runtimeJobs).length} />

      {/* SECTION 1 — Scoring, Valuation & Qualitative Engine */}
      <SectionCard
        icon={<Sliders size={14} className="text-blue-500" />}
        title="1. Scoring, Valuation & Qualitative Engine"
        subtitle="Run non-blocking full-universe recomputes, qualitative PDF scans, and tune CSE pillar weights & staleness guards"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <JobStatusPill job={ops.jobsByKey['recompute_all']} />
            <button
              type="button"
              disabled={ops.isJobBusy('recompute_all')}
              onClick={() => void handleBgAction('recompute_all', '/api/screener/recompute-all?background=true', 'Recompute All Scores')}
              className={`px-3.5 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.primaryBtn}`}
            >
              {ops.isJobBusy('recompute_all') ? 'Recomputing...' : 'Recompute All Scores'}
            </button>
          </div>
        }
      >
        <div className="space-y-4">
          {/* Qualitative Scan Row */}
          <div className={`${t.subCard} p-3 flex flex-wrap items-center justify-between gap-3`}>
            <div className="min-w-0">
              <div className={`text-xs font-bold flex items-center gap-1.5 ${t.heading}`}>
                <Sparkles size={13} className="text-blue-500" />
                Top 25 Qualitative Report Scan
                <InfoHint term="qual scan" customText="Reads verified annual PDFs of the top 25 ranked stocks to detect red flags, related-party issues, and catalysts. Runs in an independent background thread." />
              </div>
              <p className={`text-[11px] font-mono mt-0.5 ${t.muted}`}>
                {qualStatus?.running
                  ? `Scanning ${qualStatus.processed}/${qualStatus.total}${qualStatus.current_ticker ? ` (${qualStatus.current_ticker})` : ''}…`
                  : 'Scan verified PDFs for narrative risk flags, audit notes & catalysts across the top 25 companies.'}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {qualStatus?.state && qualStatus.state !== 'idle' && (
                <StatusBadge variant={qualStatus.running ? 'blue' : qualStatus.state === 'completed' ? 'emerald' : 'amber'}>
                  {qualStatus.state}
                </StatusBadge>
              )}
              {qualStatus?.running ? (
                <button
                  type="button"
                  onClick={() => void handleStopQualTop()}
                  className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1 ${getBadgeClass('rose', isDark)}`}
                >
                  <Square size={11} /> Stop Scan
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void handleStartQualTop()}
                  className={`px-3 py-1.5 text-[11px] uppercase ${t.secondaryBtn}`}
                >
                  Scan Top 25 PDFs
                </button>
              )}
            </div>
          </div>

          {/* Pillar Weights & Guard Customization */}
          {appSettings && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className={`text-[11px] font-mono ${t.muted}`}>
                  Tune 4-pillar weights (0–100, auto-normalized; Liquidity penalty-only), Sri Lankan risk-free rate, filing staleness thresholds, and TV divergence alert.
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={savingKey === 'scoring_settings'}
                    onClick={() => {
                      const reset = { ...appSettings, ...CSE_DEFAULT_SETTINGS };
                      setAppSettings(reset);
                      void handleSaveScoringSettings(CSE_DEFAULT_SETTINGS);
                    }}
                    className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
                  >
                    Reset to CSE Defaults
                  </button>
                  <button
                    type="button"
                    disabled={savingKey === 'scoring_settings'}
                    onClick={() => void handleSaveScoringSettings()}
                    className={`px-3.5 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
                  >
                    {savingKey === 'scoring_settings' ? 'Saving...' : 'Save & Recompute Scores'}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 text-xs font-mono">
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Valuation Wt</label>
                  <input
                    type="number"
                    step={1}
                    min={0}
                    max={100}
                    value={appSettings.pillar_weights.valuation}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        pillar_weights: { ...appSettings.pillar_weights, valuation: Number(e.target.value), liquidity: 0 },
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Quality Wt</label>
                  <input
                    type="number"
                    step={1}
                    min={0}
                    max={100}
                    value={appSettings.pillar_weights.quality}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        pillar_weights: { ...appSettings.pillar_weights, quality: Number(e.target.value), liquidity: 0 },
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Growth Wt</label>
                  <input
                    type="number"
                    step={1}
                    min={0}
                    max={100}
                    value={appSettings.pillar_weights.growth}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        pillar_weights: { ...appSettings.pillar_weights, growth: Number(e.target.value), liquidity: 0 },
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Momentum Wt</label>
                  <input
                    type="number"
                    step={1}
                    min={0}
                    max={100}
                    value={appSettings.pillar_weights.momentum}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        pillar_weights: { ...appSettings.pillar_weights, momentum: Number(e.target.value), liquidity: 0 },
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Risk-Free %</label>
                  <input
                    type="number"
                    step={0.5}
                    min={0}
                    max={35}
                    value={Number(((appSettings.risk_free_rate ?? 0.095) * 100).toFixed(2))}
                    onChange={(e) => setAppSettings({ ...appSettings, risk_free_rate: Number(e.target.value) / 100 })}
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Stale Warn (d)</label>
                  <input
                    type="number"
                    min={60}
                    max={730}
                    value={appSettings.stale_filing_warn_days}
                    onChange={(e) => setAppSettings({ ...appSettings, stale_filing_warn_days: Number(e.target.value) })}
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Stale Cap (d)</label>
                  <input
                    type="number"
                    min={180}
                    max={1095}
                    value={appSettings.stale_filing_cap_days}
                    onChange={(e) => setAppSettings({ ...appSettings, stale_filing_cap_days: Number(e.target.value) })}
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>TV Div %</label>
                  <input
                    type="number"
                    step={5}
                    min={5}
                    max={100}
                    value={appSettings.tv_divergence_threshold_pct}
                    onChange={(e) => setAppSettings({ ...appSettings, tv_divergence_threshold_pct: Number(e.target.value) })}
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      </SectionCard>

      {/* SECTION 2 — Sri Lanka Top-10 Macro & Event Overlays */}
      <div className="space-y-2">
        <MacroControlPanel />
      </div>

      {/* SECTION 3 — Cloud Publishing & Sync Hub */}
      <SectionCard
        icon={<CloudUpload size={14} className="text-blue-500" />}
        title="3. Cloud Publishing & Supabase Sync"
        subtitle="Push verified local scores, ratios, macro snapshots, and events to the public cloud viewer without freezing the UI"
        badge={
          syncStatus ? (
            <StatusBadge variant={Number(totalPendingSync || 0) > 0 ? 'amber' : 'emerald'}>
              {syncStatus.configured ? `${totalPendingSync ?? 0} Pending` : 'Not Configured'}
            </StatusBadge>
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <JobStatusPill job={ops.jobsByKey['cloud_quick_sync']?.running ? ops.jobsByKey['cloud_quick_sync'] : ops.jobsByKey['cloud_full_sync'] || ops.jobsByKey['cloud_quick_sync']} />
            <button
              type="button"
              onClick={() => void loadSyncStatus()}
              className={`px-3 py-1.5 text-[11px] uppercase ${t.secondaryBtn}`}
            >
              Check Sync Queue
            </button>
          </div>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className={`${t.subCard} p-3.5 flex flex-col justify-between gap-3`}>
            <div>
              <div className={`text-xs font-bold ${t.heading}`}>Quick Sync (Verified Only)</div>
              <p className={`text-[11px] font-mono mt-1 ${t.muted}`}>
                Recommended routine publish: pushes only pending, verified rows to Supabase (skips unverified drafts).
              </p>
            </div>
            <div className="flex items-center justify-between gap-2">
              <JobStatusPill job={ops.jobsByKey['cloud_quick_sync']} />
              <button
                type="button"
                disabled={ops.isJobBusy('cloud_quick_sync')}
                onClick={() =>
                  void handleBgAction('cloud_quick_sync', '/api/sync/push?background=true', 'Quick Sync (Verified Only)', {
                    scope: 'all_pending',
                    verified_only: true,
                    conflict_mode: 'upsert',
                  })
                }
                className={`px-3.5 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.primaryBtn}`}
              >
                {ops.isJobBusy('cloud_quick_sync') ? 'Syncing...' : 'Quick Sync'}
              </button>
            </div>
          </div>

          <div className={`${t.subCard} p-3.5 flex flex-col justify-between gap-3`}>
            <div>
              <div className={`text-xs font-bold ${t.heading}`}>Full Cloud Sync (All Tables)</div>
              <p className={`text-[11px] font-mono mt-1 ${t.muted}`}>
                Heavier background upsert across all eligible synced tables; use after schema resets or major batch imports.
              </p>
            </div>
            <div className="flex items-center justify-between gap-2">
              <JobStatusPill job={ops.jobsByKey['cloud_full_sync']} />
              <button
                type="button"
                disabled={ops.isJobBusy('cloud_full_sync')}
                onClick={() =>
                  void handleBgAction('cloud_full_sync', '/api/sync/push?background=true', 'Full Cloud Sync', {
                    scope: 'full',
                    verified_only: true,
                    conflict_mode: 'upsert',
                  })
                }
                className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
              >
                {ops.isJobBusy('cloud_full_sync') ? 'Syncing...' : 'Run Full Sync'}
              </button>
            </div>
          </div>
        </div>
      </SectionCard>

      <CloudAccessCard />

      {/* SECTION 4 — Database Maintenance, Performance Profile & Extra Handling */}
      <SectionCard
        icon={<Wrench size={14} className="text-blue-500" />}
        title="4. Database Maintenance, Hardware Profile & Extra Handling"
        subtitle="Manage local SQLite backups, execution worker profile, offline safety switch, and on-demand background sync utilities"
      >
        <div className="space-y-4">
          {status && (
            <>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className={`${t.subCard} p-3.5 space-y-2`}>
                  <div className={`${t.microLabel} flex items-center gap-1.5`}>
                    <Cpu size={13} className="text-blue-500" /> Processor &amp; Memory
                  </div>
                  <div className={`font-mono text-xs space-y-1 ${t.heading}`}>
                    <div>CPU: <strong>{status.hardware.cpu_physical}</strong> phys / <strong>{status.hardware.cpu_logical}</strong> log</div>
                    <div>RAM: <strong>{status.hardware.total_ram_gb} GB</strong> ({status.hardware.free_ram_gb} GB free)</div>
                    <div>
                      GPU: <strong>{status.hardware.has_gpu && status.hardware.gpu_name ? status.hardware.gpu_name : 'CPU only'}</strong>
                    </div>
                  </div>
                </div>

                <div className={`${t.subCard} p-3.5 space-y-2`}>
                  <div className={`${t.microLabel} flex items-center gap-1.5`}>
                    <HardDrive size={13} className="text-blue-500" /> Disk Usage
                  </div>
                  <div className={`font-mono text-xs space-y-1 ${t.heading}`}>
                    <div>SQLite DB: <strong>{status.storage.db_size_mb} MB</strong></div>
                    <div>PDFs ({status.storage.pdfs_dir}): <strong>{status.storage.pdfs_count}</strong> ({status.storage.pdfs_size_mb} MB)</div>
                    <div>Volume Free: <strong>{status.storage.free_disk_gb} GB</strong></div>
                  </div>
                </div>

                <div className={`${t.subCard} p-3.5 flex flex-col justify-between gap-2`}>
                  <div className="space-y-1">
                    <div className={`${t.microLabel} flex items-center gap-1.5`}>
                      <Database size={13} className="text-blue-500" /> Backup &amp; Offline Safety
                    </div>
                    <p className={`text-[10px] font-mono ${t.muted}`}>
                      Create a non-blocking SQLite WAL backup or block all outbound network calls.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={ops.isJobBusy('backup_db')}
                      onClick={() => void handleBgAction('backup_db', '/api/system/backup?background=true', 'Backup Database')}
                      className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1.5 disabled:opacity-50 ${t.primaryBtn}`}
                    >
                      <Archive size={12} /> {ops.isJobBusy('backup_db') ? 'Backing Up...' : 'Backup Database'}
                    </button>
                    <button
                      type="button"
                      disabled={savingKey === 'offline'}
                      onClick={() => void handleToggleOffline(!status.offline_mode)}
                      className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1.5 disabled:opacity-50 ${status.offline_mode ? getBadgeClass('amber', isDark) : t.secondaryBtn}`}
                    >
                      <WifiOff size={12} /> {status.offline_mode ? 'Offline: ON' : 'Offline: OFF'}
                    </button>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {status.profiles.map((prof) => {
                  const active = status.performance_profile === prof.profile;
                  return (
                    <button
                      type="button"
                      key={prof.profile}
                      onClick={() => void handleSelectProfile(prof.profile)}
                      disabled={savingKey === 'profile'}
                      className={`p-3 border rounded-[var(--r-card)] text-left transition-colors ${
                        active
                          ? isDark
                            ? 'border-blue-500 bg-blue-500/15'
                            : 'border-blue-500 bg-blue-50/70'
                          : `${t.subCard} hover:opacity-90`
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className={`text-xs font-bold uppercase ${t.heading}`}>{prof.label}</span>
                        <StatusBadge variant={active ? 'blue' : 'slate'}>{prof.parse_workers} worker(s)</StatusBadge>
                      </div>
                      <p className={`text-[10px] font-mono mt-1 ${t.muted}`}>{prof.description}</p>
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {/* Grouped Advanced & Extra Handling Utilities (All Non-Blocking) */}
          <AuditDrawer
            title="Advanced & Extra Handling (Non-Blocking Maintenance)"
            countLabel="5 utilities"
            defaultOpen={true}
            rightMeta="Each runs independently on its own worker thread"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {[
                {
                  key: 'sync_prices',
                  url: '/api/screener/sync?background=true',
                  label: 'Sync CSE Prices',
                  desc: 'Downloads latest daily OHLCV bars for all listed stocks & refreshes stale technical signals.',
                },
                {
                  key: 'sync_tv',
                  url: '/api/pipelines/sync-tradingview?background=true',
                  label: 'Sync TV Ratios',
                  desc: 'Refreshes TradingView Sri Lanka valuation & ratio estimates into merged_fundamentals.',
                },
                {
                  key: 'compute_technical',
                  url: '/api/pipelines/compute-technical?background=true',
                  label: 'Compute Technical Signals',
                  desc: 'Rebuilds EMA, RSI, MACD, Bollinger, and RS indicators from local price history.',
                },
                {
                  key: 'sync_announcements',
                  url: '/api/announcements/sync-all?background=true',
                  label: 'Sync Announcements',
                  desc: 'Pulls recent CSE corporate filings, dividends, rights issues, and warnings.',
                },
                {
                  key: 'reevaluate_queue',
                  url: '/api/label-review/reevaluate?background=true',
                  label: 'Re-evaluate Review Queue',
                  desc: 'Re-checks pending needs_review rows against the latest SLFRS validation rules.',
                },
              ].map((util) => (
                <div key={util.key} className={`${t.subCard} p-3 flex flex-col justify-between gap-2.5`}>
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className={`text-xs font-bold ${t.heading}`}>{util.label}</span>
                      <JobStatusPill job={ops.jobsByKey[util.key]} />
                    </div>
                    <p className={`text-[10px] font-mono mt-1 leading-relaxed ${t.muted}`}>{util.desc}</p>
                  </div>
                  <button
                    type="button"
                    disabled={ops.isJobBusy(util.key)}
                    onClick={() => void handleBgAction(util.key, util.url, util.label)}
                    className={`w-full px-3 py-1.5 text-[10px] uppercase font-bold disabled:opacity-50 ${t.secondaryBtn}`}
                  >
                    {ops.isJobBusy(util.key) ? 'Running…' : `Run ${util.label}`}
                  </button>
                </div>
              ))}
            </div>
          </AuditDrawer>
        </div>
      </SectionCard>
    </PageShell>
  );
}
