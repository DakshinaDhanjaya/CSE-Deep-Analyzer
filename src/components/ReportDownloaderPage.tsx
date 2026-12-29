import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { formatColomboDateTime } from '../lib/utils';
import {
  AlertTriangle,
  Archive,
  Bookmark,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Download,
  FileCheck,
  FolderOpen,
  HardDrive,
  Pause,
  Play,
  RotateCcw,
  Save,
  Search,
  Square,
  Trash2,
  XCircle,
} from 'lucide-react';
import type {
  DownloadActionMode,
  DownloadJobDetail,
  DownloadJobRecord,
  DownloadPresetRecord,
  DownloadPreviewItem,
  DownloadScanState,
  DownloadScopeConfig,
  DownloaderLookupResponse,
  LibraryTreeResponse,
  PipelineReconciliation,
  ReorganizePlanResponse,
} from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import CompanySearchInput from './CompanySearchInput.js';
import { KpiCard, PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';
import { AuditDrawer, MetricLabel, SectionCard } from './ui/MetricHelp.js';
import { InlineActionFeedback, type InlineFeedbackItem } from './ui/InlineActionFeedback.js';
import { useOpsJobs, type OpsJobSnapshot } from '../lib/useOpsJobs.js';
import { ActiveJobsBar, JobStatusPill } from './ActiveJobsBar.js';

const DEFAULT_CONFIG: DownloadScopeConfig = {
  who_mode: 'spsl20',
  symbols: [],
  sectors: [],
  what: 'both',
  include_amended: true,
  range_mode: 'latest',
  last_n_years: 3,
  fy_from: 2024,
  fy_to: 2027,
  date_from: '',
  date_to: '',
  action_mode: 'download_only',
  throttle_ms: 1500,
};

interface ReportDownloaderPageProps {
  initialSymbols?: string[];
  onOpenCoverage?: () => void;
  onNavigateHub?: (hub: 'coverage' | 'downloader' | 'system') => void;
}

export default function ReportDownloaderPage({
  initialSymbols,
  onOpenCoverage,
  onNavigateHub,
}: ReportDownloaderPageProps = {}) {
  const t = useThemeTokens();
  const [lookup, setLookup] = useState<DownloaderLookupResponse | null>(null);
  const [pipelineCounts, setPipelineCounts] = useState<PipelineReconciliation | null>(null);
  const [config, setConfig] = useState<DownloadScopeConfig>(() =>
    initialSymbols && initialSymbols.length > 0
      ? { ...DEFAULT_CONFIG, who_mode: 'companies', symbols: initialSymbols }
      : DEFAULT_CONFIG,
  );
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [companySearch, setCompanySearch] = useState('');
  const [sectorSearch, setSectorSearch] = useState('');

  const [scanState, setScanState] = useState<DownloadScanState | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(new Set());
  const [previewSearch, setPreviewSearch] = useState('');
  const [previewFilter, setPreviewFilter] = useState<'all' | 'new' | 'annual' | 'quarterly'>('all');
  const [previewSectorFilter, setPreviewSectorFilter] = useState<string>('all');
  const [previewYearFilter, setPreviewYearFilter] = useState<string>('all');
  const [previewAmendedOnly, setPreviewAmendedOnly] = useState<boolean>(false);

  const [presets, setPresets] = useState<DownloadPresetRecord[]>([]);
  const [presetName, setPresetName] = useState('');
  const [activePresetId, setActivePresetId] = useState<string | null>(null);

  const [recentJobs, setRecentJobs] = useState<DownloadJobRecord[]>([]);
  const [activeJobDetail, setActiveJobDetail] = useState<DownloadJobDetail | null>(null);
  const [progressExpanded, setProgressExpanded] = useState(true);
  const [showAllCompanies, setShowAllCompanies] = useState(false);
  const [progressFilter, setProgressFilter] = useState<'all' | 'errors' | 'done'>('all');
  const [progressSearch, setProgressSearch] = useState('');
  const pollAbortRef = useRef<AbortController | null>(null);
  const controlEpochRef = useRef(0);
  const [libraryTree, setLibraryTree] = useState<LibraryTreeResponse | null>(null);
  const [libraryExpanded, setLibraryExpanded] = useState(false);
  const [reorgPlan, setReorgPlan] = useState<ReorganizePlanResponse | null>(null);

  const [exportDir, setExportDir] = useState('data/exports');
  const [busy, setBusy] = useState<string | null>(null);
  const [jobControlPending, setJobControlPending] = useState<'pause' | 'resume' | 'cancel' | 'retry' | null>(null);
  const [includeUpstreamBlocked, setIncludeUpstreamBlocked] = useState<boolean>(false);
  const [offlineMode, setOfflineMode] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cardFeedback, setCardFeedback] = useState<Record<string, InlineFeedbackItem>>({});

  const clearCardFb = (key: string) =>
    setCardFeedback((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });

  // Standalone 0-API Local Python Re-Extraction state
  const [localExtMode, setLocalExtMode] = useState<'pending_and_review' | 'backfill_missing_fields' | 'force_all'>('pending_and_review');
  const [localExtSymbols, setLocalExtSymbols] = useState('');
  const [localExtAutoRecompute, setLocalExtAutoRecompute] = useState(true);
  const [localExtStatus, setLocalExtStatus] = useState<any>(null);
  const [localExtPending, setLocalExtPending] = useState<'start' | 'pause' | 'resume' | 'stop' | null>(null);

  const ops = useOpsJobs({
    onJobCompleted: (j) => {
      const isNoChange = j.outcome === 'no_change';
      setCardFeedback((prev) => ({
        ...prev,
        [j.job_key]: {
          state: isNoChange ? 'no_change' : 'success',
          summary: j.summary || j.message || `${j.label} completed.`,
          updatedAt: Date.now(),
        },
      }));
      if (j.job_key === 'library_reorg_apply' || j.job_key === 'reevaluate_queue' || j.job_key === 'sync_prices') {
        void refreshMeta();
      }
    },
    onJobFailed: (j) => {
      setCardFeedback((prev) => ({
        ...prev,
        [j.job_key]: {
          state: 'error',
          summary: j.summary || j.error || j.message || `${j.label} failed.`,
          detail: j.error || j.error_reason || null,
          updatedAt: Date.now(),
        },
      }));
    },
    onPipelineJobFinished: (pj) => {
      if (pj.job_key === 'extract_unlinked') {
        setCardFeedback((prev) => ({
          ...prev,
          extract_unlinked:
            pj.state === 'failed'
              ? { state: 'error', summary: pj.error || pj.message || 'Unlinked extraction failed', updatedAt: Date.now() }
              : pj.succeeded > 0 || pj.processed > 0
                ? { state: 'success', summary: pj.message || `Extracted ${pj.processed} PDF(s)`, updatedAt: Date.now() }
                : { state: 'no_change', summary: 'Completed · No unlinked PDFs left', updatedAt: Date.now() },
        }));
      }
      void refreshMeta();
    },
  });

  // Stream live elapsed/stage directly into each Downloader card while running
  useEffect(() => {
    for (const j of Object.values(ops.jobsByKey) as OpsJobSnapshot[]) {
      if (!j.running) continue;
      if (
        j.job_key === 'sync_prices' ||
        j.job_key === 'sync_tv' ||
        j.job_key === 'compute_technical' ||
        j.job_key === 'sync_announcements' ||
        j.job_key === 'reevaluate_queue'
      ) {
        setCardFeedback((prev) => ({
          ...prev,
          [j.job_key]: {
            state: 'running',
            action: 'Running…',
            stage: j.stage || 'Working in background',
            elapsedSec: j.elapsed_sec,
          },
        }));
      }
    }
    const ul = ops.pipelineJobs.find((p) => p.job_key === 'extract_unlinked');
    if (ul && ul.running) {
      setCardFeedback((prev) => ({
        ...prev,
        extract_unlinked: {
          state: 'running',
          action: 'Extracting…',
          stage: `${ul.processed}/${ul.total || '…'}${ul.current_symbol ? ` · ${ul.current_symbol}` : ''}`,
          elapsedSec: ul.elapsed_sec,
        },
      }));
    }
  }, [ops.jobsByKey, ops.pipelineJobs]);

  useEffect(() => {
    if (initialSymbols && initialSymbols.length > 0) {
      setConfig((prev) => ({ ...prev, who_mode: 'companies', symbols: initialSymbols }));
      setStep(1);
    }
  }, [initialSymbols]);

  const handleBgFeed = async (jobKey: string, url: string, label: string, body?: Record<string, unknown>) => {
    setCardFeedback((prev) => ({
      ...prev,
      [jobKey]: { state: 'running', action: 'Starting…', stage: `Queueing ${label}` },
    }));
    const res = await ops.triggerJob(
      jobKey,
      url,
      body
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : undefined,
    );
    if (!res.ok) {
      setCardFeedback((prev) => ({
        ...prev,
        [jobKey]: { state: 'error', summary: res.error || `${label} failed to start`, updatedAt: Date.now() },
      }));
    }
  };

  const fetchLocalExtStatus = async () => {
    try {
      const r = await fetch('/api/downloader/extract-local/status');
      if (r.ok) {
        const d = await r.json();
        setLocalExtStatus(d);
      }
    } catch {
      return;
    }
  };

  useEffect(() => {
    fetchLocalExtStatus();
  }, []);

  useEffect(() => {
    if (!localExtStatus || !localExtStatus.running) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();
    const tick = async () => {
      if (cancelled) return;
      try {
        const r = await fetch('/api/downloader/extract-local/status', { signal: ac.signal });
        if (!cancelled && r.ok) {
          const d = await r.json();
          setLocalExtStatus(d);
          if (!d.running) return;
        }
      } catch {
        if (cancelled) return;
      }
      if (!cancelled) {
        timerId = window.setTimeout(tick, 1500);
      }
    };
    timerId = window.setTimeout(tick, 1500);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [localExtStatus?.running]);

  const handleStartLocalExtract = async () => {
    setError(null);
    setLocalExtPending('start');
    try {
      const syms = localExtSymbols
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean);
      const res = await fetch('/api/downloader/extract-local', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode: localExtMode,
          symbols: syms.length > 0 ? syms : null,
          auto_recompute: localExtAutoRecompute,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to start local extraction');
      setLocalExtStatus(data.status);
      setNotice('Started 0-API local Python extraction.');
    } catch (err: any) {
      setError(err.message || 'Failed to start local extraction');
    } finally {
      setLocalExtPending(null);
    }
  };

  const handleLocalExtControl = async (action: 'pause' | 'resume' | 'stop') => {
    setLocalExtPending(action);
    try {
      const res = await fetch(`/api/downloader/extract-local/${action}`, { method: 'POST' });
      const data = await res.json();
      if (res.ok && data.status) setLocalExtStatus(data.status);
    } catch {
      return;
    } finally {
      setLocalExtPending(null);
    }
  };

  const refreshMeta = async () => {
    try {
      const [lRes, pRes, jRes, tRes, sRes] = await Promise.all([
        fetch('/api/downloader/lookup').then((r) => r.json()),
        fetch('/api/downloader/presets').then((r) => r.json()),
        fetch('/api/downloader/jobs').then((r) => r.json()),
        fetch('/api/downloader/library-tree').then((r) => r.json()),
        fetch('/api/system/status').then((r) => (r.ok ? r.json() : null)),
      ]);
      setLookup(lRes);
      setPresets(pRes.presets || []);
      setLibraryTree(tRes);
      if (sRes && typeof sRes.offline_mode === 'boolean') setOfflineMode(sRes.offline_mode);
      if (jRes && jRes.pipeline_counts) setPipelineCounts(jRes.pipeline_counts);
      const jobs: DownloadJobRecord[] = jRes.jobs || [];
      setRecentJobs(jobs);
      if (!activeJobDetail && jobs.length > 0) {
        const dRes = await fetch(`/api/downloader/jobs/${jobs[0].id}`).then((r) => r.json());
        if (dRes && dRes.job) setActiveJobDetail(dRes);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load downloader workspace');
    }
  };

  useEffect(() => {
    refreshMeta();
  }, []);

  useEffect(() => {
    if (!scanState || scanState.status !== 'scanning' || !scanState.scan_id) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();
    const scanId = scanState.scan_id;

    const tick = async () => {
      if (cancelled) return;
      try {
        const res = await fetch(`/api/downloader/scan/${scanId}`, { signal: ac.signal });
        if (cancelled) return;
        if (res.ok) {
          const data: DownloadScanState = await res.json();
          if (cancelled) return;
          setScanState(data);
          if (data.status === 'completed') {
            const autoKeys = new Set(data.items.filter((i) => !i.already_downloaded).map((i) => i.key));
            setSelectedKeys(autoKeys);
            return;
          }
          if (data.status === 'failed') {
            return;
          }
        }
      } catch {
        if (cancelled) return;
      }
      if (!cancelled) {
        timerId = window.setTimeout(tick, 750);
      }
    };

    timerId = window.setTimeout(tick, 600);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [scanState?.status, scanState?.scan_id]);

  useEffect(() => {
    const status = activeJobDetail?.job.status;
    const jobId = activeJobDetail?.job.id;
    if (!jobId || (status !== 'running' && status !== 'pending')) return;
    let cancelled = false;
    let timerId: number | null = null;

    const tick = async () => {
      if (cancelled) return;
      const epoch = controlEpochRef.current;
      const ac = new AbortController();
      pollAbortRef.current = ac;
      try {
        const dRes = await fetch(`/api/downloader/jobs/${jobId}`, { signal: ac.signal }).then((r) => r.json());
        if (cancelled || epoch !== controlEpochRef.current) return;
        if (dRes && dRes.job) setActiveJobDetail(dRes);
        const listRes = await fetch('/api/downloader/jobs', { signal: ac.signal }).then((r) => r.json());
        if (cancelled || epoch !== controlEpochRef.current) return;
        if (listRes.jobs) setRecentJobs(listRes.jobs);
        if (dRes?.job?.status && dRes.job.status !== 'running' && dRes.job.status !== 'pending') {
          const tRes = await fetch('/api/downloader/library-tree', { signal: ac.signal }).then((r) => r.json());
          if (!cancelled && tRes && tRes.companies) setLibraryTree(tRes);
          return;
        }
      } catch {
        // Ignore aborted or transient poll failures
      } finally {
        if (pollAbortRef.current === ac) pollAbortRef.current = null;
      }
      if (!cancelled) {
        timerId = window.setTimeout(tick, 1200);
      }
    };

    timerId = window.setTimeout(tick, 1000);
    return () => {
      cancelled = true;
      if (timerId !== null) window.clearTimeout(timerId);
      pollAbortRef.current?.abort();
    };
  }, [activeJobDetail?.job.id, activeJobDetail?.job.status]);

  const estimatedScopeCount = useMemo(() => {
    if (!lookup) return 0;
    if (config.who_mode === 'all') return lookup.total_companies;
    if (config.who_mode === 'spsl20') return lookup.sp_sl20_count;
    if (config.who_mode === 'companies') return config.symbols.length;
    const chosen = new Set(config.sectors);
    return lookup.companies.filter((c) => chosen.has(c.canonical_sector)).length;
  }, [lookup, config.who_mode, config.symbols, config.sectors]);

  const filteredCompanies = useMemo(() => {
    const list = lookup?.companies || [];
    const q = companySearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (c) =>
        c.symbol.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.canonical_sector.toLowerCase().includes(q)
    );
  }, [lookup, companySearch]);

  const filteredSectors = useMemo(() => {
    const list = lookup?.sectors || [];
    const q = sectorSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter((s) => s.name.toLowerCase().includes(q));
  }, [lookup, sectorSearch]);

  const previewSectorOptions = useMemo(() => {
    const items = scanState?.items || [];
    return Array.from(new Set(items.map((i) => i.canonical_sector))).sort();
  }, [scanState]);

  const previewYearOptions = useMemo(() => {
    const items = scanState?.items || [];
    return Array.from(
      new Set(items.map((i) => (i.fiscal_year ? String(i.fiscal_year) : '')).filter(Boolean))
    ).sort((a, b) => Number(b) - Number(a));
  }, [scanState]);

  const filteredPreviewItems = useMemo(() => {
    const items = scanState?.items || [];
    const q = previewSearch.trim().toLowerCase();
    return items.filter((item) => {
      if (previewFilter === 'new' && item.already_downloaded) return false;
      if (previewFilter === 'annual' && item.report_type !== 'Annual') return false;
      if (previewFilter === 'quarterly' && item.report_type !== 'Quarterly') return false;
      if (previewSectorFilter !== 'all' && item.canonical_sector !== previewSectorFilter) return false;
      if (previewYearFilter !== 'all' && String(item.fiscal_year || '') !== previewYearFilter) return false;
      if (previewAmendedOnly && !item.is_amended) return false;
      if (!q) return true;
      return (
        item.symbol.toLowerCase().includes(q) ||
        item.company_name.toLowerCase().includes(q) ||
        item.fiscal_period_label.toLowerCase().includes(q) ||
        item.file_text.toLowerCase().includes(q)
      );
    });
  }, [scanState, previewSearch, previewFilter, previewSectorFilter, previewYearFilter, previewAmendedOnly]);

  const selectedItemsList = useMemo(
    () => (scanState?.items || []).filter((it) => selectedKeys.has(it.key)),
    [scanState, selectedKeys]
  );

  const toggleSymbol = (sym: string) => {
    setConfig((prev) => {
      const next = prev.symbols.includes(sym)
        ? prev.symbols.filter((s) => s !== sym)
        : [...prev.symbols, sym];
      return { ...prev, symbols: next };
    });
  };

  const toggleSector = (sec: string) => {
    setConfig((prev) => {
      const next = prev.sectors.includes(sec)
        ? prev.sectors.filter((s) => s !== sec)
        : [...prev.sectors, sec];
      return { ...prev, sectors: next };
    });
  };

  const triggerScan = async (overrideCfg?: DownloadScopeConfig, onlyNew = false) => {
    const targetCfg = overrideCfg || config;
    setStep(4);
    setError(null);
    setNotice(null);
    setBusy('scan');
    try {
      const res = await fetch(`/api/downloader/scan?only_new=${onlyNew ? 'true' : 'false'}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...targetCfg,
          date_from: targetCfg.date_from || null,
          date_to: targetCfg.date_to || null,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.detail) throw new Error(data.detail || 'Scan failed');
      setScanState(data.state);
    } catch (err: any) {
      setError(err.message || 'Scan failed');
    } finally {
      setBusy(null);
    }
  };

  const handleStartDownload = async (mode: DownloadActionMode) => {
    if (selectedItemsList.length === 0) {
      setError('Select at least one filing row in Preview.');
      return;
    }
    setBusy('start');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/downloader/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          throttle_ms: Math.max(1500, Number(config.throttle_ms) || 1500),
          preset_id: activePresetId,
          items: selectedItemsList,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.detail?.detail || typeof data.detail === 'string') {
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Failed to start download job');
      }
      if (data.detail) setActiveJobDetail(data.detail);
      await refreshMeta();
      setNotice(`Started ${mode === 'download_and_extract' ? 'Download & Extract' : 'Download'} job for ${selectedItemsList.length} filings.`);
    } catch (err: any) {
      setError(err.message || 'Failed to start job');
    } finally {
      setBusy(null);
    }
  };

  const runJobControl = async (jobId: string, action: 'pause' | 'resume' | 'cancel' | 'retry') => {
    // Abort any in-flight poll immediately so POST never waits behind stale GET
    controlEpochRef.current += 1;
    pollAbortRef.current?.abort();
    setBusy(action);
    setJobControlPending(action);
    setError(null);
    // 0ms optimistic state transition before network round-trip
    const optimisticState =
      action === 'pause' ? 'pausing' : action === 'cancel' ? 'stopping' : action === 'resume' ? 'running' : 'running';
    setActiveJobDetail((prev) =>
      prev && prev.job.id === jobId ? { ...prev, job: { ...prev.job, state: optimisticState } as any } : prev
    );
    try {
      const query = action === 'retry' && includeUpstreamBlocked ? '?include_upstream_blocked=true' : '';
      const res = await fetch(`/api/downloader/jobs/${jobId}/${action}${query}`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `Failed to ${action}`);
      if (data.detail) setActiveJobDetail(data.detail);
      refreshMeta();
    } catch (err: any) {
      setError(err.message || `Action ${action} failed`);
    } finally {
      setBusy(null);
      setJobControlPending(null);
    }
  };

  const handleSavePreset = async () => {
    if (!presetName.trim()) {
      setError('Enter a preset name first.');
      return;
    }
    setBusy('preset');
    setError(null);
    try {
      const res = await fetch('/api/downloader/presets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: presetName.trim(), config }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to save preset');
      setPresetName('');
      setActivePresetId(data.preset.id);
      await refreshMeta();
      setNotice(`Saved preset "${data.preset.name}".`);
    } catch (err: any) {
      setError(err.message || 'Failed to save preset');
    } finally {
      setBusy(null);
    }
  };

  const handleLoadPreset = (preset: DownloadPresetRecord) => {
    setConfig({
      ...DEFAULT_CONFIG,
      ...preset.config,
      date_from: preset.config.date_from || '',
      date_to: preset.config.date_to || '',
    });
    setActivePresetId(preset.id);
    setNotice(`Loaded preset "${preset.name}".`);
  };

  const handleDeletePreset = async (id: string) => {
    setBusy('preset-del');
    try {
      await fetch(`/api/downloader/presets/${id}`, { method: 'DELETE' });
      if (activePresetId === id) setActivePresetId(null);
      await refreshMeta();
    } finally {
      setBusy(null);
    }
  };

  const handleCheckPresetNew = async (preset: DownloadPresetRecord) => {
    handleLoadPreset(preset);
    setStep(4);
    setBusy('check-new');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/downloader/presets/${preset.id}/check-new`, { method: 'POST' });
      const data: DownloadScanState = await res.json();
      if (!res.ok) throw new Error((data as any).detail || 'Failed to check preset');
      setScanState(data);
      setSelectedKeys(new Set(data.items.map((i) => i.key)));
      setNotice(`Found ${data.items.length} new undownloaded filing(s) for "${preset.name}".`);
    } catch (err: any) {
      setError(err.message || 'Check failed');
    } finally {
      setBusy(null);
    }
  };

  const handleRunPresetNow = async (preset: DownloadPresetRecord) => {
    setBusy('run-preset');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/downloader/presets/${preset.id}/run`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to run preset');
      if (!data.started) {
        setNotice(data.message || 'No new filings found.');
      } else {
        if (data.detail) setActiveJobDetail(data.detail);
        setNotice(`Started preset "${preset.name}" (${data.job.total_items} new filing(s)).`);
      }
      await refreshMeta();
    } catch (err: any) {
      setError(err.message || 'Failed to run preset');
    } finally {
      setBusy(null);
    }
  };

  const handleOpenFile = async (path: string) => {
    setError(null);
    try {
      const res = await fetch('/api/downloader/library/open-file', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to open file');
    } catch (err: any) {
      setError(err.message || 'Could not open file');
    }
  };

  const handleReorganizeDryRun = async () => {
    setBusy('reorg-plan');
    setError(null);
    try {
      const res = await fetch('/api/downloader/library/reorganize-plan', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to compute reorganization plan');
      setReorgPlan(data);
    } catch (err: any) {
      setError(err.message || 'Reorganization dry run failed');
    } finally {
      setBusy(null);
    }
  };

  const handleReorganizeApply = async () => {
    setBusy('reorg-apply');
    setError(null);
    try {
      const res = await fetch('/api/downloader/library/reorganize-apply', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to apply reorganization');
      setReorgPlan(null);
      await refreshMeta();
      setNotice(`Library organized: ${data.moved} moved, ${data.deduplicated} deduplicated, ${data.conflicts} conflict(s).`);
    } catch (err: any) {
      setError(err.message || 'Apply failed');
    } finally {
      setBusy(null);
    }
  };

  const handleOpenFolder = async (path?: string | null, symbol?: string) => {
    setError(null);
    try {
      const res = await fetch('/api/downloader/open-folder', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: path || null, symbol: symbol || null }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to open folder');
      setNotice(`Opened folder: ${data.opened_path}`);
    } catch (err: any) {
      setError(err.message || 'Could not open folder');
    }
  };

  const handleExportCopy = async () => {
    if (!activeJobDetail) return;
    setBusy('export-copy');
    setError(null);
    try {
      const res = await fetch('/api/downloader/export-copy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_dir: exportDir, job_id: activeJobDetail.job.id }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Export failed');
      setNotice(`Exported ${data.copied} PDF(s) to ${data.target_dir}.`);
    } catch (err: any) {
      setError(err.message || 'Export failed');
    } finally {
      setBusy(null);
    }
  };

  const job = activeJobDetail?.job;
  const doneAndSkipped = (job?.completed_items || 0) + (job?.skipped_items || 0);
  const overallDone = doneAndSkipped + (job?.failed_items || 0);
  const overallPct = job && job.total_items > 0 ? Math.round((overallDone / job.total_items) * 100) : 0;

  return (
    <PageShell>
      <PageHeader
        icon={<Download className="text-blue-500" size={24} />}
        title="Report Downloader"
        subtitle="Select companies or sectors, preview filings with fiscal period labels, download with SHA-256 dedupe, and run deterministic extraction."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {onOpenCoverage && (
              <button
                type="button"
                onClick={onOpenCoverage}
                className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5`}
              >
                <FileCheck size={12} /> Open Data Coverage
              </button>
            )}
            <button
              type="button"
              onClick={() => handleOpenFolder(null)}
              className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5`}
            >
              <FolderOpen size={12} /> Open PDFs Folder
            </button>
          </div>
        }
      />

      {offlineMode && (
        <div className={`${getBadgeClass('amber', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
          <AlertTriangle size={14} /> Offline mode is on. Turn it off in System to download.
        </div>
      )}

      {error && (
        <div className={`${getBadgeClass('red', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
          <AlertTriangle size={14} /> {error}
        </div>
      )}
      {notice && (
        <div className={`${getBadgeClass('emerald', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
          <FileCheck size={14} /> {notice}
        </div>
      )}

      {/* Quiet Top Bar — hides download jobs, local extraction & feed cards already rendered inline on this page */}
      <ActiveJobsBar
        jobsByKey={ops.jobsByKey}
        pipelineJobs={ops.pipelineJobs}
        runtimeCount={Object.keys(ops.runtimeJobs).length}
        hideJobKeys={['local_reextract', 'extract_unlinked', 'sync_prices', 'sync_tv', 'compute_technical', 'sync_announcements', 'reevaluate_queue']}
        hideJobKeyPrefixes={['download:']}
        onCancelJob={(jk) => void ops.cancelJob(jk)}
        isCancelling={ops.isCancelling}
        onNavigateHub={onNavigateHub}
      />

      {/* Shared Pipeline Health Strip (100% Unified with Data Coverage & AI Recovery) */}
      {pipelineCounts && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 tabular-nums">
          <KpiCard
            label={<MetricLabel label="Total Universe" term="universe" customHelp="Common share classes (.N0000/.X0000) matching Data Coverage identically." />}
            value={pipelineCounts.total_companies ?? lookup?.total_companies ?? 0}
            subtext={`${pipelineCounts.covered_companies ?? 0} covered`}
          />
          <KpiCard
            label={<MetricLabel label="Verified %" term="coverage pct" customHelp="Auto-verified unique fiscal periods matching Data Coverage." />}
            value={`${(pipelineCounts.complete_pct ?? 0).toFixed(1)}%`}
            subtext={`${(pipelineCounts.complete_reports ?? 0).toLocaleString()} / ${(pipelineCounts.total_unique_reports ?? 0).toLocaleString()}`}
            tone={(pipelineCounts.complete_pct ?? 0) >= 80 ? 'emerald' : 'blue'}
          />
          <KpiCard
            label={<MetricLabel label="Unlinked PDFs" term="unlinked pdfs" customHelp="Existing PDFs on disk in downloaded_files not yet extracted into reports." />}
            value={pipelineCounts.unlinked_pdfs}
            subtext={`${pipelineCounts.missing_companies ?? 0} company(s) w/ 0 reports`}
            tone={pipelineCounts.unlinked_pdfs > 0 ? 'amber' : 'emerald'}
          />
          <KpiCard
            label={<MetricLabel label="Needs Recovery" term="needs recovery" customHelp="Partial + unverified unique periods ready for extraction or AI recovery." />}
            value={(pipelineCounts.partial_reports ?? 0) + (pipelineCounts.unverified_reports ?? 0)}
            subtext={`${pipelineCounts.partial_reports ?? 0} partial · ${pipelineCounts.unverified_reports ?? 0} unv`}
            tone={((pipelineCounts.partial_reports ?? 0) + (pipelineCounts.unverified_reports ?? 0)) > 0 ? 'amber' : 'emerald'}
          />
          <KpiCard
            label={<MetricLabel label="AI-Recovered" term="ai verified" customHelp="Verified reports upgraded via 5-gate math-verified Tier-3 AI extraction." />}
            value={pipelineCounts.ai_recovered_reports ?? 0}
            subtext="5-gate verified"
            tone="blue"
          />
          <KpiCard
            label={<MetricLabel label="Actionable Queue" term="actionable queue" customHelp="Pending workload across partial, unverified, and unlinked PDFs." />}
            value={pipelineCounts.actionable_queue ?? 0}
            subtext={(pipelineCounts.paused_download_jobs ?? 0) > 0 ? `${pipelineCounts.paused_download_jobs} paused DL job` : `${pipelineCounts.tracked_downloaded_files.toLocaleString()} tracked`}
            tone={(pipelineCounts.actionable_queue ?? 0) > 0 ? 'blue' : 'emerald'}
          />
        </div>
      )}

      {/* SECTION 1 — Market Prices & Corporate Feeds (Non-Blocking) */}
      <SectionCard
        icon={<HardDrive size={14} className="text-blue-500" />}
        title="1. Market Prices & Corporate Feeds"
        subtitle="Update CSE daily prices, TradingView ratios, technical indicators, and corporate announcements independently in background threads"
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            {
              key: 'sync_prices',
              url: '/api/screener/sync?background=true',
              label: 'Sync CSE Prices',
              desc: 'Pulls daily OHLCV bars for all stocks & updates stale technical signals.',
              primary: true,
            },
            {
              key: 'sync_tv',
              url: '/api/pipelines/sync-tradingview?background=true',
              label: 'Sync TV Ratios',
              desc: 'Refreshes TradingView Sri Lanka P/E, P/B, ROE & dividend estimates.',
              primary: false,
            },
            {
              key: 'compute_technical',
              url: '/api/pipelines/compute-technical?background=true',
              label: 'Compute Technicals',
              desc: 'Recalculates EMA, RSI, MACD, Bollinger & RS from local prices.',
              primary: false,
            },
            {
              key: 'sync_announcements',
              url: '/api/announcements/sync-all?background=true',
              label: 'Sync Announcements',
              desc: 'Fetches latest CSE dividends, rights issues & corporate alerts.',
              primary: false,
            },
          ].map((feed) => (
            <div key={feed.key} className={`${t.subCard} p-3 flex flex-col justify-between gap-2.5`}>
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className={`text-xs font-bold ${t.textHeading}`}>{feed.label}</span>
                  <JobStatusPill job={ops.jobsByKey[feed.key]} />
                </div>
                <p className={`text-[10px] font-mono mt-1 leading-relaxed ${t.textMuted}`}>{feed.desc}</p>
              </div>
              <div className="space-y-2">
                <button
                  type="button"
                  disabled={ops.isJobBusy(feed.key)}
                  onClick={() => void handleBgFeed(feed.key, feed.url, feed.label)}
                  className={`w-full px-3 py-1.5 text-[10px] uppercase font-bold disabled:opacity-50 ${feed.primary ? t.primaryBtn : t.secondaryBtn}`}
                >
                  {ops.isJobBusy(feed.key) ? 'Running…' : feed.label}
                </button>
                {cardFeedback[feed.key] && (
                  <InlineActionFeedback
                    item={cardFeedback[feed.key]}
                    onDismiss={cardFeedback[feed.key]?.state === 'running' ? undefined : () => clearCardFb(feed.key)}
                  />
                )}
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <div className="px-1 pt-1">
        <div className={`text-xs font-bold uppercase tracking-wider ${t.textHeading}`}>
          2. CSE Financial Reports &amp; Extraction Pipeline
        </div>
        <div className={`text-[10px] font-mono ${t.textMuted}`}>
          Load saved presets or walk through Who → What → Range → Preview to download &amp; extract filings with SHA-256 dedupe.
        </div>
      </div>

      <div className={`${t.card} p-4 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className={`text-[11px] font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-1.5`}>
            <Bookmark size={14} className={t.isDark ? 'text-blue-400' : 'text-blue-600'} /> Saved Presets
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={presetName}
              onChange={(e) => setPresetName(e.target.value)}
              placeholder='Preset name (e.g. "Banks last 3 years")'
              className={`${t.input} px-2.5 py-1 text-[11px] font-mono w-64`}
            />
            <button
              type="button"
              onClick={handleSavePreset}
              disabled={busy === 'preset'}
              className={`px-3 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1`}
            >
              <Save size={12} /> Save Preset
            </button>
          </div>
        </div>
        {presets.length === 0 ? (
          <div className={`text-[11px] font-mono ${t.textMuted}`}>No saved presets yet.</div>
        ) : (
          <div className="flex flex-wrap gap-2">
            {presets.map((p) => (
              <div
                key={p.id}
                className={`border rounded-lg px-2.5 py-1.5 text-[11px] font-mono flex items-center gap-2 ${
                  activePresetId === p.id
                    ? t.isDark
                      ? 'border-blue-500/60 bg-blue-950/30'
                      : 'border-blue-400 bg-blue-50'
                    : t.subCard
                }`}
              >
                <button type="button" onClick={() => handleLoadPreset(p)} className={`font-bold ${t.textPrimary} hover:text-blue-500`}>
                  {p.name}
                </button>
                <button
                  type="button"
                  onClick={() => handleCheckPresetNew(p)}
                  disabled={busy !== null}
                  className={`px-2 py-0.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                >
                  Check for new filings
                </button>
                <button
                  type="button"
                  onClick={() => handleRunPresetNow(p)}
                  disabled={busy !== null}
                  className="px-2 py-0.5 btn-primary text-[10px] font-bold uppercase"
                >
                  Run preset now
                </button>
                <button
                  type="button"
                  onClick={() => handleDeletePreset(p.id)}
                  className={`${t.textMuted} hover:text-rose-500`}
                  title="Delete preset"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className={`${t.card} p-4 space-y-4`}>
        <div className={`grid grid-cols-2 sm:grid-cols-4 gap-2 border-b ${t.divider} pb-3`}>
          {[
            { id: 1 as const, label: '1. Who' },
            { id: 2 as const, label: '2. What' },
            { id: 3 as const, label: '3. How far back' },
            { id: 4 as const, label: '4. Preview & Start' },
          ].map((s) => (
            <button
              type="button"
              key={s.id}
              onClick={() => setStep(s.id)}
              className={`px-3 py-2 text-left rounded-lg text-[11px] font-bold uppercase tracking-wider transition-colors ${
                step === s.id ? t.tabActive : `${t.subCard} ${t.tabInactive}`
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        {step === 1 && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    { id: 'companies', label: 'Companies' },
                    { id: 'sectors', label: 'Sector' },
                    { id: 'spsl20', label: `Index (S&P SL20: ${lookup?.sp_sl20_count ?? 0})` },
                    { id: 'all', label: `All Companies (${lookup?.total_companies ?? 0})` },
                  ] as const
                ).map((mode) => (
                  <button
                    type="button"
                    key={mode.id}
                    onClick={() => setConfig((prev) => ({ ...prev, who_mode: mode.id }))}
                    className={`px-3 py-1.5 rounded-lg text-[11px] font-bold uppercase border ${
                      config.who_mode === mode.id ? t.tabActive : `${t.secondaryBtn}`
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
              <span className={`text-[11px] font-mono ${t.textSecondary}`}>
                Selected scope: <strong className={t.textPrimary}>{estimatedScopeCount}</strong> company(s)
              </span>
            </div>

            {config.who_mode === 'companies' && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <CompanySearchInput
                    mode="filter"
                    value={companySearch}
                    onChange={setCompanySearch}
                    onSelect={(sym) => setCompanySearch(sym)}
                    placeholder="Search symbol or company name..."
                    className="flex-1 max-w-sm"
                    inputClassName={`${t.input} py-1.5 text-[11px]`}
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setConfig((prev) => ({
                        ...prev,
                        symbols: Array.from(new Set([...prev.symbols, ...filteredCompanies.map((c) => c.symbol)])),
                      }))
                    }
                    className={`px-2.5 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                  >
                    Select Visible ({filteredCompanies.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfig((prev) => ({ ...prev, symbols: [] }))}
                    className={`px-2.5 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                  >
                    Clear ({config.symbols.length})
                  </button>
                </div>
                <div className={`max-h-60 overflow-y-auto border ${t.divider} rounded-lg divide-y ${t.divider}`}>
                  {filteredCompanies.map((c) => {
                    const checked = config.symbols.includes(c.symbol);
                    return (
                      <label
                        key={c.symbol}
                        className={`px-3 py-1.5 flex items-center justify-between gap-2 ${t.tableRowHover} cursor-pointer text-[11px] font-mono`}
                      >
                        <div className="flex items-center gap-2">
                          <input type="checkbox" checked={checked} onChange={() => toggleSymbol(c.symbol)} className="accent-blue-600" />
                          <span className={`font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>{c.symbol}</span>
                          <span className={t.textPrimary}>{c.name}</span>
                        </div>
                        <div className={`flex items-center gap-2 text-[10px] ${t.textMuted}`}>
                          {c.is_sp_sl20 && (
                            <StatusBadge variant="blue">S&amp;P SL20</StatusBadge>
                          )}
                          <span>{c.canonical_sector}</span>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            {config.who_mode === 'sectors' && (
              <div className="space-y-2">
                <div className="relative max-w-sm">
                  <Search size={13} className={`absolute left-2.5 top-2 ${t.textMuted}`} />
                  <input
                    type="text"
                    value={sectorSearch}
                    onChange={(e) => setSectorSearch(e.target.value)}
                    placeholder="Filter canonical sectors..."
                    className={`w-full ${t.input} pl-8 pr-3 py-1.5 text-[11px] font-mono`}
                  />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 max-h-64 overflow-y-auto">
                  {filteredSectors.map((sec) => {
                    const checked = config.sectors.includes(sec.name);
                    return (
                      <label
                        key={sec.name}
                        className={`p-2.5 border rounded-lg cursor-pointer flex items-start justify-between gap-2 text-[11px] font-mono ${
                          checked
                            ? t.isDark
                              ? 'border-blue-500/60 bg-blue-950/30'
                              : 'border-blue-400 bg-blue-50'
                            : `${t.subCard} ${t.tableRowHover}`
                        }`}
                      >
                        <div className="flex items-start gap-2">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleSector(sec.name)}
                            className="mt-0.5 accent-blue-600"
                          />
                          <div>
                            <div className={`font-bold ${t.textPrimary}`}>{sec.name}</div>
                            {sec.raw_sectors.length > 1 && (
                              <div className={`text-[10px] ${t.textMuted}`}>
                                Merges: {sec.raw_sectors.join(', ')}
                              </div>
                            )}
                          </div>
                        </div>
                        <StatusBadge variant="slate">{sec.company_count}</StatusBadge>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            {config.who_mode === 'spsl20' && (
              <div className={`p-3 ${getBadgeClass('blue', t.isDark)} rounded-lg text-[11px] font-mono space-y-2`}>
                <div>
                  Includes all <strong>{lookup?.sp_sl20_count ?? 0}</strong> S&amp;P Sri Lanka 20 member share classes currently tracked in the database:
                </div>
                <div className="flex flex-wrap gap-1">
                  {(lookup?.companies || [])
                    .filter((c) => c.is_sp_sl20)
                    .map((c) => (
                      <StatusBadge key={c.symbol} variant="blue" className="text-[10px]">
                        {c.symbol}
                      </StatusBadge>
                    ))}
                </div>
              </div>
            )}

            {config.who_mode === 'all' && (
              <div className={`p-3 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[11px] font-mono`}>
                Includes all <strong>{lookup?.total_companies ?? 0}</strong> common equity listings. Scanning &amp; downloading runs at a polite throttle (&ge;1.5s/request).
              </div>
            )}

            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setStep(2)}
                className={`px-4 py-1.5 ${t.primaryBtn} text-[11px] font-bold uppercase tracking-wider`}
              >
                Next: What
              </button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-3">
              {(
                [
                  { id: 'annual', label: 'Annual Reports' },
                  { id: 'quarterly', label: 'Quarterly / Interim Reports' },
                  { id: 'both', label: 'Both Annual & Quarterly' },
                ] as const
              ).map((opt) => (
                <button
                  type="button"
                  key={opt.id}
                  onClick={() => setConfig((prev) => ({ ...prev, what: opt.id }))}
                  className={`px-4 py-2 rounded-lg text-[11px] font-bold uppercase ${
                    config.what === opt.id ? t.tabActive : t.secondaryBtn
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <label className={`flex items-center gap-2 text-[12px] font-mono ${t.textPrimary} cursor-pointer`}>
              <input
                type="checkbox"
                checked={config.include_amended}
                onChange={(e) => setConfig((prev) => ({ ...prev, include_amended: e.target.checked }))}
                className="accent-blue-600"
              />
              <span>Include amended or revised filings</span>
            </label>
            <div className="flex justify-between">
              <button type="button" onClick={() => setStep(1)} className={`px-3 py-1.5 ${t.secondaryBtn} text-[11px] font-bold uppercase`}>
                Back
              </button>
              <button
                type="button"
                onClick={() => setStep(3)}
                className={`px-4 py-1.5 ${t.primaryBtn} text-[11px] font-bold uppercase tracking-wider`}
              >
                Next: How Far Back
              </button>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <label className={`p-3 border rounded-lg cursor-pointer flex items-center gap-2 text-[11px] font-mono ${t.textPrimary} ${config.range_mode === 'latest' ? (t.isDark ? 'border-blue-500/60 bg-blue-950/30' : 'border-blue-400 bg-blue-50') : t.subCard}`}>
                <input
                  type="radio"
                  checked={config.range_mode === 'latest'}
                  onChange={() => setConfig((prev) => ({ ...prev, range_mode: 'latest' }))}
                  className="accent-blue-600"
                />
                <span>Latest only (newest per selected report type)</span>
              </label>

              <label className={`p-3 border rounded-lg cursor-pointer flex items-center gap-2 text-[11px] font-mono ${t.textPrimary} ${config.range_mode === 'last_n_years' ? (t.isDark ? 'border-blue-500/60 bg-blue-950/30' : 'border-blue-400 bg-blue-50') : t.subCard}`}>
                <input
                  type="radio"
                  checked={config.range_mode === 'last_n_years'}
                  onChange={() => setConfig((prev) => ({ ...prev, range_mode: 'last_n_years' }))}
                  className="accent-blue-600"
                />
                <span>Last N fiscal years:</span>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={config.last_n_years}
                  onChange={(e) => setConfig((prev) => ({ ...prev, range_mode: 'last_n_years', last_n_years: Number(e.target.value) || 1 }))}
                  className={`w-16 ${t.input} px-2 py-0.5 text-right`}
                />
              </label>

              <label className={`p-3 border rounded-lg cursor-pointer flex flex-wrap items-center gap-2 text-[11px] font-mono ${t.textPrimary} ${config.range_mode === 'fy_range' ? (t.isDark ? 'border-blue-500/60 bg-blue-950/30' : 'border-blue-400 bg-blue-50') : t.subCard}`}>
                <input
                  type="radio"
                  checked={config.range_mode === 'fy_range'}
                  onChange={() => setConfig((prev) => ({ ...prev, range_mode: 'fy_range' }))}
                  className="accent-blue-600"
                />
                <span>Fiscal year range:</span>
                <input
                  type="number"
                  value={config.fy_from ?? 2024}
                  onChange={(e) => setConfig((prev) => ({ ...prev, range_mode: 'fy_range', fy_from: Number(e.target.value) }))}
                  className={`w-20 ${t.input} px-2 py-0.5 text-right`}
                />
                <span>to</span>
                <input
                  type="number"
                  value={config.fy_to ?? 2027}
                  onChange={(e) => setConfig((prev) => ({ ...prev, range_mode: 'fy_range', fy_to: Number(e.target.value) }))}
                  className={`w-20 ${t.input} px-2 py-0.5 text-right`}
                />
              </label>

              <label className={`p-3 border rounded-lg cursor-pointer flex flex-wrap items-center gap-2 text-[11px] font-mono ${t.textPrimary} ${config.range_mode === 'date_range' ? (t.isDark ? 'border-blue-500/60 bg-blue-950/30' : 'border-blue-400 bg-blue-50') : t.subCard}`}>
                <input
                  type="radio"
                  checked={config.range_mode === 'date_range'}
                  onChange={() => setConfig((prev) => ({ ...prev, range_mode: 'date_range' }))}
                  className="accent-blue-600"
                />
                <span>Period-end range:</span>
                <input
                  type="date"
                  value={config.date_from || ''}
                  onChange={(e) => setConfig((prev) => ({ ...prev, range_mode: 'date_range', date_from: e.target.value }))}
                  className={`${t.input} px-2 py-0.5`}
                />
                <span>to</span>
                <input
                  type="date"
                  value={config.date_to || ''}
                  onChange={(e) => setConfig((prev) => ({ ...prev, range_mode: 'date_range', date_to: e.target.value }))}
                  className={`${t.input} px-2 py-0.5`}
                />
              </label>
            </div>
            <div className={`text-[11px] font-mono ${t.textMuted}`}>
              Fiscal quarters and fiscal years are always labeled using each company&apos;s Fiscal Year End (e.g. 31 March vs 31 December), never raw calendar quarters.
            </div>
            <div className="flex justify-between">
              <button type="button" onClick={() => setStep(2)} className={`px-3 py-1.5 ${t.secondaryBtn} text-[11px] font-bold uppercase`}>
                Back
              </button>
              <button
                type="button"
                onClick={() => triggerScan()}
                disabled={estimatedScopeCount === 0}
                className={`px-4 py-1.5 ${t.primaryBtn} text-[11px] font-bold uppercase tracking-wider disabled:opacity-40`}
              >
                Scan &amp; Preview ({estimatedScopeCount} companies)
              </button>
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => triggerScan()}
                  disabled={busy !== null || estimatedScopeCount === 0}
                  className={`px-3 py-1.5 ${t.primaryBtn} text-[11px] font-bold uppercase tracking-wider disabled:opacity-40`}
                >
                  Re-Scan Filings ({estimatedScopeCount})
                </button>
                {scanState && (
                  <span className={`text-[11px] font-mono ${t.textSecondary}`}>
                    {scanState.progress_label}
                    {scanState.current_symbol ? ` (${scanState.current_symbol})` : ''}
                  </span>
                )}
              </div>
              <div className={`flex items-center gap-2 text-[11px] font-mono ${t.textSecondary}`}>
                <label className="flex items-center gap-1.5">
                  <span>Throttle (ms, &ge;1500)</span>
                  <input
                    type="number"
                    min={1500}
                    max={60000}
                    value={config.throttle_ms}
                    onChange={(e) => setConfig((prev) => ({ ...prev, throttle_ms: Math.max(1500, Number(e.target.value) || 1500) }))}
                    className={`w-20 ${t.input} px-2 py-1 text-right`}
                  />
                </label>
              </div>
            </div>

            {scanState?.summary && (
              <div className="space-y-2">
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                  <KpiCard label="Matched Files" value={scanState.summary.total_files} />
                  <KpiCard label="New Files" value={scanState.summary.new_files} tone="blue" />
                  <KpiCard label="Already Saved" value={scanState.summary.already_downloaded_count} tone="emerald" />
                  <KpiCard label="Est. Time" value={`${scanState.summary.estimated_seconds}s`} />
                  <KpiCard
                    label="Free Disk"
                    value={`${scanState.summary.free_disk_gb} GB`}
                    tone={scanState.summary.low_disk_warning ? 'amber' : 'default'}
                  />
                </div>
                {scanState.summary.low_disk_warning && (
                  <div className={`p-2 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[11px] font-mono flex items-center gap-2`}>
                    <AlertTriangle size={14} /> Low free disk space warning ({scanState.summary.free_disk_mb} MB remaining).
                  </div>
                )}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setSelectedKeys(new Set(filteredPreviewItems.map((i) => i.key)))}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center gap-1`}
                >
                  <CheckSquare size={12} /> Select All
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedKeys(new Set(filteredPreviewItems.filter((i) => !i.already_downloaded).map((i) => i.key)))}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                >
                  Select New Only
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedKeys(new Set())}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center gap-1`}
                >
                  <Square size={12} /> Clear Selection
                </button>
                {(['all', 'new', 'annual', 'quarterly'] as const).map((f) => (
                  <button
                    type="button"
                    key={f}
                    onClick={() => setPreviewFilter(f)}
                    className={`px-2 py-1 text-[10px] font-bold uppercase rounded-lg ${
                      previewFilter === f ? t.tabActive : t.tabInactive
                    }`}
                  >
                    {f}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={previewSectorFilter}
                  onChange={(e) => setPreviewSectorFilter(e.target.value)}
                  className={`${t.input} px-2 py-1 text-[10px] font-mono`}
                >
                  <option value="all">All Sectors</option>
                  {previewSectorOptions.map((sec) => (
                    <option key={sec} value={sec}>
                      {sec}
                    </option>
                  ))}
                </select>
                <select
                  value={previewYearFilter}
                  onChange={(e) => setPreviewYearFilter(e.target.value)}
                  className={`${t.input} px-2 py-1 text-[10px] font-mono`}
                >
                  <option value="all">All FYs</option>
                  {previewYearOptions.map((yr) => (
                    <option key={yr} value={yr}>
                      FY{yr}
                    </option>
                  ))}
                </select>
                <label className={`flex items-center gap-1 text-[10px] font-mono ${t.textSecondary}`}>
                  <input
                    type="checkbox"
                    checked={previewAmendedOnly}
                    onChange={(e) => setPreviewAmendedOnly(e.target.checked)}
                    className="accent-blue-600"
                  />
                  <span>Amended only</span>
                </label>
                <input
                  type="text"
                  value={previewSearch}
                  onChange={(e) => setPreviewSearch(e.target.value)}
                  placeholder="Filter table..."
                  className={`${t.input} px-2.5 py-1 text-[11px] font-mono w-48`}
                />
              </div>
            </div>

            <div className={`border ${t.divider} rounded-lg max-h-80 overflow-y-auto`}>
              <table className="w-full text-left border-collapse text-[11px] font-mono">
                <thead className={`${t.tableHeader} sticky top-0 text-[10px] uppercase`}>
                  <tr>
                    <th className="p-2 w-8">Sel</th>
                    <th className="p-2">Company</th>
                    <th className="p-2">Type</th>
                    <th className="p-2">Fiscal Period</th>
                    <th className="p-2">Period End</th>
                    <th className="p-2">Filed Date</th>
                    <th className="p-2">Downloaded</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {filteredPreviewItems.map((it: DownloadPreviewItem) => (
                    <tr key={it.key} className={t.tableRowHover}>
                      <td className="p-2">
                        <input
                          type="checkbox"
                          checked={selectedKeys.has(it.key)}
                          onChange={() =>
                            setSelectedKeys((prev) => {
                              const next = new Set(prev);
                              if (next.has(it.key)) next.delete(it.key);
                              else next.add(it.key);
                              return next;
                            })
                          }
                          className="accent-blue-600"
                        />
                      </td>
                      <td className="p-2">
                        <div className={`font-bold ${t.textPrimary}`}>{it.symbol}</div>
                        <div className={`text-[10px] ${t.textMuted} truncate max-w-[200px]`}>{it.company_name}</div>
                      </td>
                      <td className="p-2">
                        <StatusBadge variant="slate">{it.report_type}</StatusBadge>
                        {it.is_amended && (
                          <StatusBadge variant="amber" className="ml-1">Amended</StatusBadge>
                        )}
                      </td>
                      <td className={`p-2 font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>{it.fiscal_period_label}</td>
                      <td className={`p-2 ${t.textSecondary}`}>{it.period_end_date || '—'}</td>
                      <td className={`p-2 ${t.textMuted}`}>{it.filed_date || '—'}</td>
                      <td className="p-2">
                        <StatusBadge variant={it.already_downloaded ? 'emerald' : 'slate'}>
                          {it.already_downloaded ? 'Yes' : 'No'}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                  {filteredPreviewItems.length === 0 && (
                    <tr>
                      <td colSpan={7} className={`p-4 text-center ${t.textMuted}`}>
                        {scanState?.status === 'scanning' ? 'Scanning filings feed...' : 'No matching filings found.'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className={`flex flex-wrap items-center justify-between gap-2 pt-2 border-t ${t.divider}`}>
              <button type="button" onClick={() => setStep(3)} className={`px-3 py-1.5 ${t.secondaryBtn} text-[11px] font-bold uppercase`}>
                Back
              </button>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => handleStartDownload('download_only')}
                  disabled={selectedItemsList.length === 0 || busy !== null}
                  className={`px-4 py-2 ${t.primaryBtn} text-[11px] font-bold uppercase tracking-wider disabled:opacity-40 flex items-center gap-1.5`}
                >
                  <Download size={13} /> Download Only ({selectedItemsList.length})
                </button>
                <button
                  type="button"
                  onClick={() => handleStartDownload('download_and_extract')}
                  disabled={selectedItemsList.length === 0 || busy !== null}
                  className={`px-4 py-2 ${t.secondaryBtn} text-[11px] font-bold uppercase tracking-wider disabled:opacity-40 flex items-center gap-1.5`}
                >
                  <FileCheck size={13} /> Download &amp; Extract Deterministic ({selectedItemsList.length})
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {activeJobDetail && job && (
        <div className={`${t.card} p-4 space-y-4`}>
          <div className={`flex flex-wrap items-center justify-between gap-2 border-b ${t.divider} pb-3`}>
            <div className="flex items-center gap-2">
              <span className={`text-xs font-bold uppercase tracking-wider ${t.textHeading}`}>
                Download Job {job.id.slice(0, 8)}
              </span>
              <StatusBadge variant="blue">{job.status} ({job.mode})</StatusBadge>
              <span className={`text-[11px] font-mono ${t.textSecondary}`}>
                {job.completed_items} done, {job.skipped_items} skipped, {job.failed_items} failed / {job.total_items} total
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {recentJobs.length > 1 && (
                <select
                  value={job.id}
                  onChange={async (e) => {
                    const d = await fetch(`/api/downloader/jobs/${e.target.value}`).then((r) => r.json());
                    if (d && d.job) setActiveJobDetail(d);
                  }}
                  className={`${t.input} px-2 py-1 text-[10px] font-mono`}
                >
                  {recentJobs.map((rj) => (
                    <option key={rj.id} value={rj.id}>
                      {formatColomboDateTime(rj.created_at)} — {rj.status} ({rj.completed_items + rj.skipped_items}/{rj.total_items})
                    </option>
                  ))}
                </select>
              )}
              <button
                type="button"
                onClick={() => runJobControl(job.id, 'pause')}
                disabled={job.status !== 'running' || jobControlPending !== null}
                className={`px-2.5 py-1 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[10px] font-bold uppercase disabled:opacity-40 flex items-center gap-1`}
              >
                <Pause size={11} /> {jobControlPending === 'pause' || (job as any).state === 'pausing' ? 'Pausing...' : 'Pause'}
              </button>
              <button
                type="button"
                onClick={() => runJobControl(job.id, 'resume')}
                disabled={(job.status !== 'paused' && job.status !== 'pending') || jobControlPending !== null}
                className={`px-2.5 py-1 ${getBadgeClass('emerald', t.isDark)} rounded-lg text-[10px] font-bold uppercase disabled:opacity-40 flex items-center gap-1`}
              >
                <Play size={11} /> {jobControlPending === 'resume' ? 'Resuming...' : 'Resume'}
              </button>
              <button
                type="button"
                onClick={() => runJobControl(job.id, 'cancel')}
                disabled={job.status === 'cancelled' || job.status === 'completed' || jobControlPending !== null}
                className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase disabled:opacity-40 flex items-center gap-1`}
              >
                <XCircle size={11} /> {jobControlPending === 'cancel' || (job as any).state === 'stopping' ? 'Stopping...' : 'Stop'}
              </button>
              {job.failed_items > 0 && (() => {
                const blockedCnt = job.upstream_blocked_items ?? 0;
                const retryableCnt = job.retryable_failed_items ?? Math.max(0, job.failed_items - blockedCnt);
                const targetRetryCnt = includeUpstreamBlocked ? job.failed_items : retryableCnt;
                return (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {blockedCnt > 0 && (
                      <span
                        title="Permanent HTTP 403/404/410 CDN blocks — skipped by default on retry unless opted in"
                        className={`px-2 py-0.5 rounded-md text-[10px] font-mono ${getBadgeClass('amber', t.isDark)}`}
                      >
                        Blocked 403/404: {blockedCnt}
                      </span>
                    )}
                    <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono ${getBadgeClass('red', t.isDark)}`}>
                      Retryable: {retryableCnt}
                    </span>
                    {blockedCnt > 0 && (
                      <label
                        className={`inline-flex items-center gap-1 text-[10px] font-mono cursor-pointer select-none ${t.textMuted}`}
                        title="Include permanently blocked HTTP 403/404/410 URLs when retrying"
                      >
                        <input
                          type="checkbox"
                          checked={includeUpstreamBlocked}
                          onChange={(e) => setIncludeUpstreamBlocked(e.target.checked)}
                          className="rounded border-slate-500"
                        />
                        Include 403/404
                      </label>
                    )}
                    <button
                      type="button"
                      onClick={() => runJobControl(job.id, 'retry')}
                      disabled={targetRetryCnt === 0 || jobControlPending !== null}
                      title={
                        targetRetryCnt === 0
                          ? 'All failed items are upstream-blocked (HTTP 403/404/410). Enable "Include 403/404" to force retry.'
                          : includeUpstreamBlocked
                          ? 'Retry all failed items including HTTP 403/404/410'
                          : 'Retry only retryable failures (skips HTTP 403/404/410)'
                      }
                      className={`px-2.5 py-1 ${getBadgeClass('red', t.isDark)} rounded-lg text-[10px] font-bold uppercase disabled:opacity-40 flex items-center gap-1`}
                    >
                      <RotateCcw size={11} /> Retry Failed ({targetRetryCnt})
                    </button>
                  </div>
                );
              })()}
              {job.failed_items === 0 && (
                <button
                  type="button"
                  onClick={() => runJobControl(job.id, 'retry')}
                  disabled
                  className={`px-2.5 py-1 ${getBadgeClass('red', t.isDark)} rounded-lg text-[10px] font-bold uppercase disabled:opacity-40 flex items-center gap-1`}
                >
                  <RotateCcw size={11} /> Retry Failed (0)
                </button>
              )}
            </div>
          </div>

          <div className="space-y-1">
            {(job.status === 'paused' || Boolean((job as any).pause_reason)) && (
              <div className={`p-2.5 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[11px] font-mono flex flex-wrap items-center justify-between gap-2`}>
                <span>
                  {(job as any).pause_reason
                    ? <><strong>Paused:</strong> {(job as any).pause_reason}</>
                    : <>Job paused (resumable across restarts). Click <strong>Resume</strong> to continue remaining pending files.</>}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => runJobControl(job.id, 'resume')}
                    disabled={jobControlPending !== null}
                    className="px-2 py-0.5 btn-primary text-[10px] font-bold uppercase disabled:opacity-50"
                  >
                    {jobControlPending === 'resume' ? 'Resuming...' : 'Resume'}
                  </button>
                  <button
                    type="button"
                    onClick={() => runJobControl(job.id, 'cancel')}
                    disabled={jobControlPending !== null}
                    className="px-2 py-0.5 rounded bg-rose-600 text-white text-[10px] font-bold uppercase hover:bg-rose-500 disabled:opacity-50"
                  >
                    {jobControlPending === 'cancel' ? 'Stopping...' : 'Stop'}
                  </button>
                </div>
              </div>
            )}
            <div className={`flex justify-between text-[10px] font-mono ${t.textSecondary}`}>
              <span>Overall Progress</span>
              <span>{overallPct}%</span>
            </div>
            <div className={`w-full h-2.5 ${t.isDark ? 'bg-slate-800 border-slate-700' : 'bg-slate-100 border-slate-200'} border rounded-full overflow-hidden`}>
              <div className="h-full bg-blue-500 transition-all" style={{ width: `${overallPct}%` }} />
            </div>
          </div>

          {/* Quick Jump Anchor Pills */}
          <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider">
            <span className={t.textMuted}>Jump:</span>
            {([
              ['dl-section-progress', 'Progress'],
              ['dl-section-files', 'Files'],
              ['dl-section-logs', 'Logs'],
              ['dl-section-library', 'PDF Library'],
            ] as const).map(([targetId, label]) => (
              <button
                key={targetId}
                type="button"
                onClick={() =>
                  document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }
                className={`px-2 py-0.5 rounded-full border transition-colors ${
                  t.isDark
                    ? 'bg-white/5 hover:bg-white/10 border-white/10 text-slate-300'
                    : 'bg-slate-100 hover:bg-slate-200 border-slate-200 text-slate-700'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div id="dl-section-progress" className="space-y-2 scroll-mt-4">
            {(() => {
              const allCompanies = activeJobDetail.per_company;
              const errCount = allCompanies.filter((cp) => cp.failed > 0).length;
              const doneCount = allCompanies.filter((cp) => cp.failed === 0 && cp.pending === 0).length;
              const q = progressSearch.trim().toLowerCase();
              const filteredCompanies = allCompanies.filter((cp) => {
                if (progressFilter === 'errors' && cp.failed === 0) return false;
                if (progressFilter === 'done' && (cp.failed > 0 || cp.pending > 0)) return false;
                if (q && !cp.symbol.toLowerCase().includes(q) && !(cp.company_name || '').toLowerCase().includes(q)) {
                  return false;
                }
                return true;
              });
              return (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setProgressExpanded((v) => !v)}
                        className={`inline-flex items-center gap-1 px-2 py-1 rounded border font-bold uppercase ${t.secondaryBtn}`}
                      >
                        {progressExpanded ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                        {progressExpanded ? 'Collapse' : 'Expand'} ({allCompanies.length})
                      </button>
                      {(
                        [
                          { id: 'all', label: `All (${allCompanies.length})` },
                          { id: 'errors', label: `Errors Only (${errCount})` },
                          { id: 'done', label: `Done (${doneCount})` },
                        ] as const
                      ).map((f) => (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => setProgressFilter(f.id)}
                          className={`px-2 py-1 rounded border font-bold uppercase transition-colors ${
                            progressFilter === f.id
                              ? f.id === 'errors'
                                ? getBadgeClass('red', t.isDark)
                                : t.tabActive
                              : t.tabInactive
                          }`}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                    <input
                      type="text"
                      value={progressSearch}
                      onChange={(e) => setProgressSearch(e.target.value)}
                      placeholder="Filter ticker..."
                      className={`${t.input} px-2 py-1 w-40 text-[10px]`}
                    />
                  </div>
                  {progressExpanded && (() => {
                    const sortedCompanies = [...filteredCompanies].sort((a, b) => {
                      const rank = (cp: typeof a) => (cp.failed > 0 ? 0 : cp.pending > 0 ? 1 : 2);
                      return rank(a) - rank(b) || a.symbol.localeCompare(b.symbol);
                    });
                    const visibleCompanies = showAllCompanies ? sortedCompanies : sortedCompanies.slice(0, 30);
                    const hiddenCount = Math.max(0, sortedCompanies.length - visibleCompanies.length);
                    return (
                    <div className="max-h-[420px] overflow-y-auto pr-1 space-y-2">
                      {sortedCompanies.length === 0 ? (
                        <div className={`text-center py-6 text-[11px] font-mono ${t.textMuted}`}>
                          No companies match the current filter.
                        </div>
                      ) : (
                        <>
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                            {visibleCompanies.map((cp) => (
                              <CompanyProgressCard
                                key={cp.symbol}
                                cp={cp}
                                isDark={t.isDark}
                                textPrimary={t.textPrimary}
                                textMuted={t.textMuted}
                                onOpenFolder={handleOpenFolder}
                              />
                            ))}
                          </div>
                          {hiddenCount > 0 && (
                            <div className="flex justify-center pt-1">
                              <button
                                type="button"
                                onClick={() => setShowAllCompanies(true)}
                                className={`px-3 py-1 rounded border text-[10px] font-bold uppercase ${t.secondaryBtn}`}
                              >
                                Show all {sortedCompanies.length} companies (+{hiddenCount} more)
                              </button>
                            </div>
                          )}
                          {showAllCompanies && sortedCompanies.length > 30 && (
                            <div className="flex justify-center pt-1">
                              <button
                                type="button"
                                onClick={() => setShowAllCompanies(false)}
                                className={`px-3 py-1 rounded border text-[10px] font-bold uppercase ${t.secondaryBtn}`}
                              >
                                Show first 30 only
                              </button>
                            </div>
                          )}
                        </>
                      )}
                    </div>
                    );
                  })()}
                </>
              );
            })()}
          </div>

          <div className={`flex flex-wrap items-center justify-between gap-2 ${t.subCard} p-2.5 text-[11px] font-mono`}>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={exportDir}
                onChange={(e) => setExportDir(e.target.value)}
                placeholder="Export folder path..."
                className={`${t.input} px-2 py-1 w-64`}
              />
              <button
                type="button"
                onClick={handleExportCopy}
                disabled={busy === 'export-copy'}
                className={`px-3 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
              >
                Export Copy to Folder
              </button>
            </div>
            <div className="flex items-center gap-2">
              {activeJobDetail.job.mode === 'download_only' &&
                activeJobDetail.items.some((it) => (it.status === 'done' || it.status === 'skipped') && !it.extraction_status) && (
                  <button
                    type="button"
                    disabled={busy === 'extract-now'}
                    onClick={async () => {
                      setBusy('extract-now');
                      try {
                        const res = await fetch('/api/extraction/extract-unlinked', {
                          method: 'POST',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({ job_id: activeJobDetail.job.id, limit: 1000 }),
                        });
                        if (res.ok) {
                          setNotice('Started deterministic rule-only extraction for this job. Refresh in a moment to see updated statuses.');
                        } else {
                          const errBody = await res.json().catch(() => ({} as any));
                          const detail = errBody?.detail || errBody?.error || res.statusText || 'Request failed';
                          setError(`Failed to start extraction (HTTP ${res.status}): ${detail}`);
                        }
                      } catch (err: any) {
                        setError(`Network error starting extraction: ${err?.message || 'unknown error'}`);
                      } finally {
                        setBusy(null);
                      }
                    }}
                    className={`px-3 py-1 rounded text-[10px] font-bold uppercase flex items-center gap-1 disabled:opacity-50 ${
                      t.isDark
                        ? 'bg-amber-500/20 border border-amber-500/40 text-amber-300 hover:bg-amber-500/30'
                        : 'bg-amber-100 border border-amber-300 text-amber-800 hover:bg-amber-200'
                    }`}
                  >
                    <FileCheck size={12} /> Extract Now (
                    {activeJobDetail.items.filter((it) => (it.status === 'done' || it.status === 'skipped') && !it.extraction_status).length}
                    )
                  </button>
                )}
              <a
                href={`/api/downloader/jobs/${job.id}/export-zip`}
                className={`px-3 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center gap-1.5`}
              >
                <Archive size={12} /> Download ZIP
              </a>
            </div>
          </div>

          <div id="dl-section-files" className={`border ${t.divider} rounded-lg max-h-52 overflow-y-auto scroll-mt-4`}>
            <table className="w-full text-left border-collapse text-[11px] font-mono">
              <thead className={`${t.tableHeader} sticky top-0 text-[10px] uppercase`}>
                <tr>
                  <th className="p-2">Symbol</th>
                  <th className="p-2">Period</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Extract</th>
                  <th className="p-2">Stored Path / Error</th>
                </tr>
              </thead>
              <tbody className={`divide-y ${t.divider}`}>
                {activeJobDetail.items.map((it) => (
                  <tr key={it.id} className={t.tableRowHover}>
                    <td className={`p-2 font-bold ${t.textPrimary}`}>{it.symbol}</td>
                    <td className={`p-2 ${t.textSecondary}`}>
                      {it.fiscal_year ? `FY${it.fiscal_year} ` : ''}
                      {it.fiscal_period || it.report_type}
                    </td>
                    <td className="p-2">
                      <StatusBadge
                        variant={it.status === 'done' ? 'emerald' : it.status === 'failed' ? 'red' : 'slate'}
                      >
                        {it.status}
                      </StatusBadge>
                    </td>
                    <td className={`p-2 text-[10px] ${t.textMuted}`}>
                      {it.extraction_status ? (
                        it.extraction_status
                      ) : it.status === 'done' ? (
                        <StatusBadge variant="amber">Not extracted</StatusBadge>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="p-2 text-[10px] truncate max-w-md">
                      {it.error ? (
                        <span className="inline-flex items-center gap-1.5">
                          {it.failure_category === 'upstream_blocked' && (
                            <StatusBadge variant="amber">403/404 Blocked</StatusBadge>
                          )}
                          {it.failure_category === 'retryable' && (
                            <StatusBadge variant="red">Retryable</StatusBadge>
                          )}
                          <span className={t.isDark ? 'text-rose-400' : 'text-red-700'}>{it.error}</span>
                        </span>
                      ) : (
                        <span className={`${t.textSecondary} inline-flex items-center gap-1.5`}>
                          <span>
                            {it.target_path}
                            {it.deduped_from_path ? ' (deduped)' : ''}
                          </span>
                          {it.target_path && (it.status === 'done' || it.status === 'skipped') && (
                            <button
                              type="button"
                              onClick={() => handleOpenFolder(it.target_path, it.symbol)}
                              className={`${t.isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline font-bold`}
                            >
                              [Open]
                            </button>
                          )}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <AuditDrawer
            id="dl-section-logs"
            title="Live Activity & Job Log"
            countLabel={`${job.logs.length} lines`}
            defaultOpen={false}
            rightMeta="Toggle to inspect raw downloader & extractor output"
          >
            <div className="bg-slate-950 text-slate-100 border border-slate-800 rounded-lg p-2.5 text-[10px] font-mono max-h-48 overflow-y-auto space-y-0.5 scroll-mt-4">
              {job.logs.slice(-250).map((line, i) => (
                <div key={i}>{line}</div>
              ))}
            </div>
          </AuditDrawer>
        </div>
      )}

      {/* SECTION 3 — Extra Handling, Re-Extraction & Recovery Tools */}
      <div className={`${t.card} p-4 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2.5 border-[var(--border-subtle)]">
          <div>
            <div className={`text-xs font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-1.5`}>
              <HardDrive size={14} className={t.isDark ? 'text-emerald-400' : 'text-emerald-600'} />
              3. Extra Handling &amp; Recovery — Local Python Extract (0 API)
            </div>
            <div className={`text-[10px] font-mono ${t.textMuted}`}>
              Re-run Tier 1 PyMuPDF + Tier 2 pdfplumber + Secondary SOCE/Notes/Shares/Dividends extractor on local PDFs — zero downloads, zero AI quota.
            </div>
          </div>
          {localExtStatus?.state && localExtStatus.state !== 'idle' && (
            <StatusBadge
              variant={
                localExtStatus.state === 'running'
                  ? 'blue'
                  : localExtStatus.state === 'completed'
                  ? 'emerald'
                  : localExtStatus.state === 'paused' || localExtStatus.state === 'pausing'
                  ? 'amber'
                  : localExtStatus.state === 'failed'
                  ? 'red'
                  : 'slate'
              }
            >
              {String(localExtStatus.state).toUpperCase()}
            </StatusBadge>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={localExtMode}
            onChange={(e) => setLocalExtMode(e.target.value as any)}
            disabled={!!localExtStatus?.running}
            className={`${t.input} px-2.5 py-1.5 text-[11px] font-mono`}
          >
            <option value="pending_and_review">Pending / Needs Review</option>
            <option value="backfill_missing_fields">Backfill Missing Fields (Shares/Dividends)</option>
            <option value="force_all">Force Re-Extract All Local PDFs</option>
          </select>
          <input
            type="text"
            value={localExtSymbols}
            onChange={(e) => setLocalExtSymbols(e.target.value)}
            disabled={!!localExtStatus?.running}
            placeholder="Symbols (blank = all, e.g. HNB.N0000,DIPD.N0000)"
            className={`${t.input} px-2.5 py-1.5 text-[11px] font-mono w-72`}
          />
          <label className={`flex items-center gap-1.5 text-[11px] font-mono ${t.textSecondary} cursor-pointer`}>
            <input
              type="checkbox"
              checked={localExtAutoRecompute}
              onChange={(e) => setLocalExtAutoRecompute(e.target.checked)}
              disabled={!!localExtStatus?.running}
            />
            Auto-recompute scores after extraction
          </label>
          <div className="flex items-center gap-1.5 ml-auto">
            {!localExtStatus?.running ? (
              <button
                type="button"
                onClick={handleStartLocalExtract}
                disabled={localExtPending !== null}
                className="px-3 py-1.5 btn-primary text-[10px] font-bold uppercase tracking-wider disabled:opacity-50 flex items-center gap-1"
              >
                <Play size={12} /> Run Local Extraction (0 API)
              </button>
            ) : (
              <>
                {localExtStatus.state === 'paused' ? (
                  <button
                    type="button"
                    onClick={() => handleLocalExtControl('resume')}
                    disabled={localExtPending !== null}
                    className={`px-2.5 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center gap-1`}
                  >
                    <Play size={12} /> Resume
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleLocalExtControl('pause')}
                    disabled={localExtPending !== null || localExtStatus.state === 'pausing'}
                    className={`px-2.5 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center gap-1`}
                  >
                    <Pause size={12} /> {localExtStatus.state === 'pausing' ? 'Pausing...' : 'Pause'}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleLocalExtControl('stop')}
                  disabled={localExtPending !== null || localExtStatus.state === 'stopping'}
                  className="px-2.5 py-1.5 bg-rose-600 text-white rounded-lg text-[10px] font-bold uppercase hover:bg-rose-700 disabled:opacity-50 flex items-center gap-1"
                >
                  <Square size={12} /> {localExtStatus.state === 'stopping' ? 'Stopping...' : 'Stop'}
                </button>
              </>
            )}
          </div>
        </div>
        {localExtStatus && (localExtStatus.total > 0 || localExtStatus.running || localExtStatus.state === 'completed' || localExtStatus.state === 'stopped') && (
          <div className="space-y-1.5">
            <div className="w-full h-1.5 rounded-full overflow-hidden bg-slate-500/20">
              <div
                className="h-full bg-emerald-500 transition-all duration-300"
                style={{
                  width: `${localExtStatus.total > 0 ? Math.min(100, Math.round((localExtStatus.processed / localExtStatus.total) * 100)) : 0}%`,
                }}
              />
            </div>
            <div className={`flex flex-wrap items-center gap-3 text-[10px] font-mono ${t.textMuted}`}>
              <span>{localExtStatus.processed} / {localExtStatus.total} processed</span>
              <span className="text-emerald-500">valid: {localExtStatus.valid_count}</span>
              <span className="text-blue-500">fields recovered: {localExtStatus.fields_filled}</span>
              <span className="text-amber-500">needs_review: {localExtStatus.needs_review_count}</span>
              <span>skipped: {localExtStatus.skipped}</span>
              {localExtStatus.errors > 0 && <span className="text-rose-500">errors: {localExtStatus.errors}</span>}
              {localExtStatus.current_symbol && <span>current: {localExtStatus.current_symbol}</span>}
            </div>
          </div>
        )}
        <div className={`grid grid-cols-1 md:grid-cols-2 gap-2.5 pt-2 border-t ${t.divider}`}>
          <div className={`${t.subCard} p-2.5 space-y-2`}>
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className={`text-[11px] font-bold ${t.textHeading}`}>Extract All Unlinked PDFs</div>
                <div className={`text-[10px] font-mono ${t.textMuted}`}>
                  Runs deterministic rule-only extraction on downloaded PDFs missing a linked report row.
                </div>
              </div>
              <button
                type="button"
                disabled={busy === 'extract-all-unlinked' || cardFeedback['extract_unlinked']?.state === 'running'}
                onClick={async () => {
                  setBusy('extract-all-unlinked');
                  setCardFeedback((prev) => ({
                    ...prev,
                    extract_unlinked: { state: 'running', action: 'Starting…', stage: 'Scanning unlinked PDFs' },
                  }));
                  try {
                    const res = await fetch('/api/extraction/extract-unlinked', {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ limit: 1000 }),
                    });
                    if (!res.ok) throw new Error(`HTTP ${res.status}`);
                    void ops.refreshJobs();
                  } catch (err: any) {
                    setCardFeedback((prev) => ({
                      ...prev,
                      extract_unlinked: { state: 'error', summary: `Failed · ${err?.message || 'error'}`, updatedAt: Date.now() },
                    }));
                  } finally {
                    setBusy(null);
                  }
                }}
                className={`px-2.5 py-1.5 text-[10px] uppercase font-bold shrink-0 disabled:opacity-50 ${t.secondaryBtn}`}
              >
                {cardFeedback['extract_unlinked']?.state === 'running' ? 'Running…' : 'Extract Unlinked'}
              </button>
            </div>
            {cardFeedback['extract_unlinked'] && (
              <InlineActionFeedback
                item={cardFeedback['extract_unlinked']}
                onDismiss={cardFeedback['extract_unlinked']?.state === 'running' ? undefined : () => clearCardFb('extract_unlinked')}
              />
            )}
          </div>
          <div className={`${t.subCard} p-2.5 space-y-2`}>
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className={`text-[11px] font-bold ${t.textHeading}`}>Re-evaluate Review Queue</div>
                <div className={`text-[10px] font-mono ${t.textMuted}`}>
                  Re-runs updated SLFRS validation guards across needs_review rows in background.
                </div>
              </div>
              <button
                type="button"
                disabled={ops.isJobBusy('reevaluate_queue')}
                onClick={() => void handleBgFeed('reevaluate_queue', '/api/label-review/reevaluate?background=true', 'Re-evaluate Review Queue')}
                className={`px-2.5 py-1.5 text-[10px] uppercase font-bold shrink-0 disabled:opacity-50 ${t.secondaryBtn}`}
              >
                {ops.isJobBusy('reevaluate_queue') ? 'Running…' : 'Re-evaluate'}
              </button>
            </div>
            {cardFeedback['reevaluate_queue'] && (
              <InlineActionFeedback
                item={cardFeedback['reevaluate_queue']}
                onDismiss={cardFeedback['reevaluate_queue']?.state === 'running' ? undefined : () => clearCardFb('reevaluate_queue')}
              />
            )}
          </div>
        </div>
      </div>

      <div id="dl-section-library" className={`${t.card} overflow-hidden scroll-mt-4`}>
        <button
          type="button"
          onClick={() => setLibraryExpanded((v) => !v)}
          className={`w-full px-4 py-2.5 flex items-center justify-between text-left ${t.tableRowHover}`}
        >
          <div className={`flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider ${t.textHeading}`}>
            {libraryExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            <span>4. PDF Library</span>
            <StatusBadge variant="blue">{libraryTree?.total_files ?? 0} file(s)</StatusBadge>
          </div>
          <span className={`text-[10px] font-mono ${t.textMuted}`}>data/pdfs/&lt;SYMBOL&gt;/FY&lt;YEAR&gt;/</span>
        </button>
        {libraryExpanded && (
          <div className={`p-4 border-t ${t.divider} space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={exportDir}
                  onChange={(e) => setExportDir(e.target.value)}
                  className={`${t.input} px-2 py-1 w-56`}
                />
                <button
                  type="button"
                  onClick={async () => {
                    setBusy('export-lib');
                    try {
                      const res = await fetch('/api/downloader/export-copy', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ target_dir: exportDir }),
                      });
                      const data = await res.json();
                      setNotice(`Exported ${data.copied} library PDF(s) to ${data.target_dir}.`);
                    } finally {
                      setBusy(null);
                    }
                  }}
                  disabled={(libraryTree?.total_files ?? 0) === 0 || busy !== null}
                  className={`px-3 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase disabled:opacity-40`}
                >
                  Export Library Copy
                </button>
                <button
                  type="button"
                  onClick={handleReorganizeDryRun}
                  disabled={busy !== null}
                  className={`px-3 py-1 ${getBadgeClass('amber', t.isDark)} rounded-lg text-[10px] font-bold uppercase hover:opacity-90`}
                >
                  Reorganize Library (Dry Run)
                </button>
              </div>
              <a
                href="/api/downloader/files/export-zip"
                className={`px-3 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center gap-1.5`}
              >
                <Archive size={12} /> Download Library ZIP
              </a>
            </div>

            {reorgPlan && (
              <div className={`${getBadgeClass('amber', t.isDark)} rounded-lg p-3 space-y-2 text-[11px] font-mono`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <strong>Dry Run Plan:</strong> {reorgPlan.summary.total_scanned} scanned ·{' '}
                    {reorgPlan.summary.to_move} to move · {reorgPlan.summary.to_deduplicate} dedupe ·{' '}
                    {reorgPlan.summary.conflicts} conflict · {reorgPlan.summary.unidentified.length} unidentified
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleReorganizeApply}
                      disabled={busy === 'reorg-apply'}
                      className={`px-3 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase`}
                    >
                      Apply Reorganization
                    </button>
                    <button
                      type="button"
                      onClick={() => setReorgPlan(null)}
                      className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                    >
                      Close
                    </button>
                  </div>
                </div>
                <div className={`max-h-40 overflow-y-auto border ${t.divider} rounded-lg ${t.isDark ? 'bg-slate-900' : 'bg-white'}`}>
                  <table className="w-full text-left border-collapse text-[10px]">
                    <thead className={`${t.tableHeader} sticky top-0`}>
                      <tr>
                        <th className="p-1.5">Current</th>
                        <th className="p-1.5">New</th>
                        <th className="p-1.5">Symbol</th>
                        <th className="p-1.5">Action</th>
                      </tr>
                    </thead>
                    <tbody className={`divide-y ${t.divider}`}>
                      {reorgPlan.entries
                        .filter((e) => e.action !== 'keep')
                        .slice(0, 50)
                        .map((e, i) => (
                          <tr key={i} className={t.tableRowHover}>
                            <td className={`p-1.5 truncate max-w-[200px] ${t.textPrimary}`}>{e.current_name}</td>
                            <td className={`p-1.5 truncate max-w-[200px] ${t.textSecondary}`}>{e.new_name || '—'}</td>
                            <td className={`p-1.5 ${t.textPrimary}`}>{e.symbol || '—'}</td>
                            <td className={`p-1.5 font-bold ${t.textPrimary}`}>{e.action}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="space-y-2 max-h-96 overflow-y-auto">
              {(libraryTree?.companies || []).map((comp) => (
                <div key={comp.symbol} className={`${t.subCard} p-2.5 space-y-2`}>
                  <div className="flex items-center justify-between text-xs font-mono">
                    <div>
                      <strong className={t.isDark ? 'text-blue-400' : 'text-blue-600'}>{comp.symbol}</strong>{' '}
                      <span className={t.textSecondary}>{comp.company_name}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleOpenFolder(null, comp.symbol)}
                      className={`text-[10px] ${t.isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline font-bold flex items-center gap-1`}
                    >
                      <FolderOpen size={11} /> Open Folder
                    </button>
                  </div>
                  {comp.years.map((yr) => (
                    <div key={yr.fiscal_year_label} className={`pl-3 border-l-2 ${t.divider} space-y-1`}>
                      <div className={`text-[10px] font-mono font-bold uppercase ${t.textMuted}`}>
                        {yr.fiscal_year_label}
                      </div>
                      {yr.files.map((f) => (
                        <div
                          key={f.id}
                          className={`flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono ${t.card} px-2 py-1`}
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <span className={`font-bold ${t.textPrimary}`}>{f.filename}</span>
                            <StatusBadge variant="slate">{f.report_type}</StatusBadge>
                            <span className={t.textMuted}>{f.period_end_date || '—'}</span>
                            <span className={t.textMuted}>{Math.round(f.file_size_bytes / 1024)} KB</span>
                            {f.extraction_status && (
                              <StatusBadge variant={f.extraction_status === 'auto_verified' ? 'emerald' : 'amber'}>
                                {f.extraction_status}
                              </StatusBadge>
                            )}
                          </div>
                          <div className="flex items-center gap-2 text-[10px]">
                            <button
                              type="button"
                              onClick={() => handleOpenFile(f.local_path)}
                              className={`${t.isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline font-bold`}
                            >
                              Open File
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOpenFolder(f.local_path, f.symbol)}
                              className={`${t.textSecondary} hover:underline font-bold`}
                            >
                              Open Folder
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              ))}
              {(!libraryTree || libraryTree.companies.length === 0) && (
                <div className={`p-4 text-center text-[11px] font-mono ${t.textMuted} ${t.subCard}`}>
                  No downloaded files indexed yet.
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </PageShell>
  );
}

const CompanyProgressCard = memo(function CompanyProgressCard({
  cp,
  isDark,
  textPrimary,
  textMuted,
  onOpenFolder,
}: {
  cp: { symbol: string; done: number; skipped: number; failed: number; total: number };
  isDark: boolean;
  textPrimary: string;
  textMuted: string;
  onOpenFolder: (path: string | null, symbol: string) => void;
}) {
  const cDone = cp.done + cp.skipped + cp.failed;
  const cPct = cp.total > 0 ? Math.round((cDone / cp.total) * 100) : 0;
  return (
    <div
      className={`rounded-lg border p-2 text-[10px] font-mono space-y-1 ${
        isDark
          ? 'bg-slate-900/60 border-white/10'
          : 'bg-slate-50 border-slate-200'
      }`}
    >
      <div className="flex justify-between items-center">
        <span className={`font-bold ${textPrimary}`}>{cp.symbol}</span>
        <button
          type="button"
          onClick={() => onOpenFolder(null, cp.symbol)}
          className={`${isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline flex items-center gap-1`}
        >
          <FolderOpen size={10} /> Folder
        </button>
      </div>
      <div className={`w-full h-1.5 ${isDark ? 'bg-slate-800' : 'bg-slate-200'} rounded-full overflow-hidden`}>
        <div
          className={`h-full ${cp.failed > 0 ? 'bg-amber-500' : 'bg-emerald-500'}`}
          style={{ width: `${cPct}%` }}
        />
      </div>
      <div className={textMuted}>
        {cp.done} done · {cp.skipped} skip · {cp.failed} err / {cp.total}
      </div>
    </div>
  );
});
