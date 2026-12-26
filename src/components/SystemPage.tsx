import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle,
  Cpu,
  Database,
  HardDrive,
  RefreshCw,
  Sliders,
  WifiOff,
  Wrench,
} from 'lucide-react';
import type { AppSettings, PerformanceProfile, SystemStatusResponse } from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';
import MacroControlPanel from './MacroControlPanel.js';

const CSE_DEFAULT_SETTINGS = {
  pillar_weights: { valuation: 0.30, quality: 0.30, growth: 0.20, momentum: 0.20, liquidity: 0 },
  risk_free_rate: 0.095,
  stale_filing_warn_days: 110,
  stale_filing_cap_days: 390,
  tv_divergence_threshold_pct: 35.0,
};

export default function SystemPage() {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSettings = async () => {
    try {
      const res = await fetch('/api/settings');
      const data = await res.json();
      if (res.ok) setAppSettings(data);
    } catch {
    }
  };

  const loadStatus = async () => {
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
  };

  useEffect(() => {
    loadStatus();
    loadSettings();
  }, []);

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
    setBusy('scoring_settings');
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
      setNotice('Scoring & guard settings saved and all scores recomputed.');
    } catch (err: any) {
      setError(err.message || 'Failed to save scoring settings');
    } finally {
      setBusy(null);
    }
  };

  const handleMaintenanceAction = async (key: string, url: string, label: string) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(url, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || `${label} failed`);
      setNotice(`${label} completed successfully.`);
    } catch (err: any) {
      setError(err.message || `${label} failed`);
    } finally {
      setBusy(null);
    }
  };

  const handleSelectProfile = async (profile: PerformanceProfile) => {
    setBusy('profile');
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
      setBusy(null);
    }
  };

  const handleToggleOffline = async (nextOffline: boolean) => {
    setBusy('offline');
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
          : 'Offline mode is OFF. Downloader and CSE proxy network calls are enabled.'
      );
    } catch (err: any) {
      setError(err.message || 'Failed to update offline mode');
    } finally {
      setBusy(null);
    }
  };

  const handleBackup = async () => {
    setBusy('backup');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/system/backup', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Backup failed');
      if (data.status) setStatus(data.status);
      setNotice(`Database backup created: ${data.backup_path}`);
    } catch (err: any) {
      setError(err.message || 'Backup failed');
    } finally {
      setBusy(null);
    }
  };

  return (
    <PageShell>
      <PageHeader
        icon={<Cpu size={18} className="text-blue-500" />}
        title="System & Performance"
        subtitle="Local deterministic execution profile, hardware resources, disk usage, backups, and scoring guards"
        actions={
          <button
            type="button"
            onClick={loadStatus}
            disabled={loading}
            className={`px-3 py-1.5 text-[11px] uppercase tracking-wider flex items-center gap-1.5 ${t.secondaryBtn}`}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Refresh
          </button>
        }
      />

      {error && (
        <div className={`border rounded-xl px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('rose', isDark)}`}>
          <AlertTriangle size={14} /> {error}
        </div>
      )}
      {notice && (
        <div className={`border rounded-xl px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('emerald', isDark)}`}>
          <CheckCircle size={14} /> {notice}
        </div>
      )}

      {status && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className={`${t.card} p-4 space-y-2.5`}>
              <div className={`${t.microLabel} flex items-center gap-1.5`}>
                <Cpu size={14} className="text-blue-500" /> Processor &amp; Memory
              </div>
              <div className={`font-mono text-xs space-y-1.5 ${t.heading}`}>
                <div>
                  CPU Cores: <strong>{status.hardware.cpu_physical}</strong> physical /{' '}
                  <strong>{status.hardware.cpu_logical}</strong> logical
                </div>
                <div>
                  System RAM: <strong>{status.hardware.total_ram_gb} GB</strong> total (
                  <strong>{status.hardware.free_ram_gb} GB</strong> / {status.hardware.free_ram_pct}% free)
                </div>
                <div>
                  GPU:{' '}
                  <strong>
                    {status.hardware.has_gpu && status.hardware.gpu_name
                      ? `${status.hardware.gpu_name}${
                          status.hardware.vram_total_mb ? ` (${status.hardware.vram_total_mb} MiB)` : ''
                        }`
                      : 'Not detected / CPU only'}
                  </strong>
                </div>
              </div>
            </div>

            <div className={`${t.card} p-4 space-y-2.5`}>
              <div className={`${t.microLabel} flex items-center gap-1.5`}>
                <HardDrive size={14} className="text-blue-500" /> Disk Usage
              </div>
              <div className={`font-mono text-xs space-y-1.5 ${t.heading}`}>
                <div>
                  SQLite DB: <strong>{status.storage.db_size_mb} MB</strong>
                </div>
                <div>
                  PDFs ({status.storage.pdfs_dir}): <strong>{status.storage.pdfs_count}</strong> file(s),{' '}
                  <strong>{status.storage.pdfs_size_mb} MB</strong>
                </div>
                <div>
                  Volume Free Space: <strong>{status.storage.free_disk_gb} GB</strong> ({status.storage.free_disk_mb} MB)
                </div>
              </div>
            </div>

            <div className={`${t.card} p-4 space-y-3 flex flex-col justify-between`}>
              <div className="space-y-1.5">
                <div className={`${t.microLabel} flex items-center gap-1.5`}>
                  <Database size={14} className="text-blue-500" /> Database Backups
                </div>
                <div className={`font-mono text-xs ${t.heading}`}>
                  Stored Backups: <strong>{status.storage.backups_count}</strong> / 10 retained
                </div>
                <div className={`font-mono text-[10px] truncate ${t.muted}`}>{status.storage.backups_dir}</div>
              </div>
              <button
                type="button"
                onClick={handleBackup}
                disabled={busy === 'backup'}
                className={`w-full px-3 py-2 text-[11px] uppercase tracking-wider disabled:opacity-50 flex items-center justify-center gap-1.5 ${t.primaryBtn}`}
              >
                <Archive size={13} /> Create Backup Now
              </button>
            </div>
          </div>

          <div className={`${t.card} p-4 flex flex-wrap items-center justify-between gap-3`}>
            <div>
              <div className={`text-xs font-bold uppercase tracking-wider flex items-center gap-2 ${t.heading}`}>
                <WifiOff size={14} className={status.offline_mode ? 'text-amber-500' : 'text-emerald-500'} />
                <span>Offline Mode</span>
                <StatusBadge variant={status.offline_mode ? 'amber' : 'emerald'}>
                  {status.offline_mode ? 'ON' : 'OFF'}
                </StatusBadge>
              </div>
              <p className={`text-xs font-mono mt-1 ${t.muted}`}>
                {status.offline_mode
                  ? 'All CSE feed scans, PDF downloads, and proxy network calls are blocked.'
                  : 'Network calls to CSE API and cdn.cse.lk are permitted.'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => handleToggleOffline(!status.offline_mode)}
              disabled={busy === 'offline'}
              className={`px-3.5 py-1.5 text-xs font-semibold uppercase border rounded-lg transition-colors ${
                status.offline_mode ? getBadgeClass('amber', isDark) : getBadgeClass('emerald', isDark)
              }`}
            >
              {status.offline_mode ? 'Turn Offline Mode OFF' : 'Turn Offline Mode ON'}
            </button>
          </div>

          <div className={`${t.card} p-4 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`text-xs font-bold uppercase tracking-wider ${t.heading}`}>
                Performance Profile (Active Workers: {status.parse_workers})
              </div>
              <StatusBadge variant="blue">Active: {status.performance_profile}</StatusBadge>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {status.profiles.map((prof) => {
                const active = status.performance_profile === prof.profile;
                return (
                  <button
                    type="button"
                    key={prof.profile}
                    onClick={() => handleSelectProfile(prof.profile)}
                    disabled={busy === 'profile'}
                    className={`p-3.5 border rounded-xl text-left transition-colors ${
                      active
                        ? isDark
                          ? 'border-blue-500 bg-blue-500/15'
                          : 'border-blue-500 bg-blue-50/70'
                        : `${t.subCard} hover:opacity-90`
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className={`text-xs font-bold uppercase ${t.heading}`}>{prof.label}</span>
                      <StatusBadge variant={active ? 'blue' : 'slate'}>
                        {prof.parse_workers} worker(s)
                      </StatusBadge>
                    </div>
                    <p className={`text-[11px] font-mono mt-1.5 ${t.muted}`}>{prof.description}</p>
                  </button>
                );
              })}
            </div>
          </div>
        </>
      )}

      {appSettings && (
        <div className={`${t.card} p-4 space-y-4`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className={`text-xs font-bold uppercase tracking-wider flex items-center gap-1.5 ${t.heading}`}>
                <Sliders size={14} className="text-blue-500" />
                CSE Scoring &amp; Guard Customization
              </h3>
              <p className={`text-[11px] font-mono mt-0.5 ${t.muted}`}>
                Tune 4-pillar weights (sum = 1.00), Sri Lankan risk-free rate, filing staleness thresholds, and TV divergence alert.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => {
                  const reset = { ...appSettings, ...CSE_DEFAULT_SETTINGS };
                  setAppSettings(reset);
                  handleSaveScoringSettings(CSE_DEFAULT_SETTINGS);
                }}
                className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
              >
                Reset to CSE Defaults
              </button>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => handleSaveScoringSettings()}
                className={`px-3.5 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.primaryBtn}`}
              >
                {busy === 'scoring_settings' ? 'Saving & Recomputing...' : 'Save & Recompute Scores'}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 text-xs font-mono">
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Valuation Wt</label>
              <input
                type="number"
                step={0.05}
                min={0}
                max={1}
                value={appSettings.pillar_weights.valuation}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    pillar_weights: { ...appSettings.pillar_weights, valuation: Number(e.target.value) },
                  })
                }
                className={`w-full px-2.5 py-1.5 ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Quality Wt</label>
              <input
                type="number"
                step={0.05}
                min={0}
                max={1}
                value={appSettings.pillar_weights.quality}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    pillar_weights: { ...appSettings.pillar_weights, quality: Number(e.target.value) },
                  })
                }
                className={`w-full px-2.5 py-1.5 ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Growth Wt</label>
              <input
                type="number"
                step={0.05}
                min={0}
                max={1}
                value={appSettings.pillar_weights.growth}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    pillar_weights: { ...appSettings.pillar_weights, growth: Number(e.target.value) },
                  })
                }
                className={`w-full px-2.5 py-1.5 ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Momentum Wt</label>
              <input
                type="number"
                step={0.05}
                min={0}
                max={1}
                value={appSettings.pillar_weights.momentum}
                onChange={(e) =>
                  setAppSettings({
                    ...appSettings,
                    pillar_weights: { ...appSettings.pillar_weights, momentum: Number(e.target.value) },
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

      <MacroControlPanel />

      <div className={`${t.card} p-4 space-y-3`}>
        <div>
          <h3 className={`text-xs font-bold uppercase tracking-wider flex items-center gap-1.5 ${t.heading}`}>
            <Wrench size={14} className="text-blue-500" />
            1-Click Maintenance Actions
          </h3>
          <p className={`text-[11px] font-mono mt-0.5 ${t.muted}`}>
            Manual maintenance actions (for scheduled refreshes and verified-only auto Quick Sync, use Data &amp; Sync Hub in Recommendations).
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleMaintenanceAction('sync_prices', '/api/screener/sync', 'Sync Prices')}
            className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
          >
            {busy === 'sync_prices' ? 'Syncing Prices...' : 'Sync Prices'}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleMaintenanceAction('sync_tv', '/api/pipelines/sync-tradingview', 'Sync TV Ratios')}
            className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
          >
            {busy === 'sync_tv' ? 'Syncing TV Ratios...' : 'Sync TV Ratios'}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleMaintenanceAction('sync_announcements', '/api/announcements/sync-all', 'Sync Announcements')}
            className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
          >
            {busy === 'sync_announcements' ? 'Syncing Announcements...' : 'Sync Announcements'}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleMaintenanceAction('reevaluate', '/api/label-review/reevaluate', 'Re-evaluate Queue')}
            className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.secondaryBtn}`}
          >
            {busy === 'reevaluate' ? 'Re-evaluating...' : 'Re-evaluate Queue'}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleMaintenanceAction('recompute_all', '/api/screener/recompute-all', 'Recompute All Scores')}
            className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.primaryBtn}`}
          >
            {busy === 'recompute_all' ? 'Recomputing...' : 'Recompute All Scores'}
          </button>
        </div>
      </div>
    </PageShell>
  );
}
