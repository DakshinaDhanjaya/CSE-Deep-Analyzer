import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { formatColomboTime } from '../lib/utils';
import {
  AlertCircle,
  Copy,
  Database,
  Download,
  ExternalLink,
  HardDrive,
  Key,
  Loader2,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Sparkles,
  Square,
  Trash2,
  Zap,
} from 'lucide-react';
import type {
  AiControlSettings,
  ApiKeyPoolItem,
  CompanyCoverageRow,
  IngestionStatusResponse,
  PipelineReconciliation,
  VerificationReportItem,
  VerificationSummary,
} from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { useOpsJobs, type OpsJobSnapshot } from '../lib/useOpsJobs.js';
import { ActiveJobsBar, JobStatusPill } from './ActiveJobsBar.js';
import CompanySearchInput from './CompanySearchInput.js';
import { KpiCard, PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';
import { AuditDrawer, InfoHint, MetricLabel } from './ui/MetricHelp.js';
import { InlineActionFeedback, type InlineFeedbackItem } from './ui/InlineActionFeedback.js';
import DataQualityAuditPanel from './DataQualityAuditPanel.js';

type AiProvider = 'gemini' | 'groq' | 'openrouter' | 'cerebras' | 'mistral' | 'sambanova';

const PROVIDER_DISPLAY: Record<AiProvider, string> = {
  gemini: 'Gemini',
  openrouter: 'OpenRouter',
  groq: 'Groq',
  cerebras: 'Cerebras',
  mistral: 'Mistral',
  sambanova: 'SambaNova',
};

const MODEL_PRESETS: Record<AiProvider, string[]> = {
  gemini: ['gemini-3.1-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemma-3-27b-it'],
  openrouter: [
    'openrouter/free',
    'google/gemma-4-31b-it:free',
    'google/gemma-4-26b-a4b-it:free',
    'nvidia/nemotron-3-ultra-550b-a55b:free',
    'z-ai/glm-5.3:free',
  ],
  groq: ['llama-3.3-70b-versatile', 'llama-3.1-8b-instant', 'qwen/qwen3-32b', 'openai/gpt-oss-120b', 'openai/gpt-oss-20b'],
  cerebras: ['llama-3.3-70b', 'llama3.1-8b'],
  mistral: ['mistral-small-latest', 'open-mistral-nemo'],
  sambanova: ['Meta-Llama-3.3-70B-Instruct', 'Meta-Llama-3.1-8B-Instruct'],
};

function detectProviderFromKey(rawKey: string): AiProvider | null {
  const k = rawKey.trim();
  if (k.startsWith('AIza') || k.startsWith('AQ.')) return 'gemini';
  if (k.startsWith('sk-or-')) return 'openrouter';
  if (k.startsWith('gsk_')) return 'groq';
  if (k.startsWith('csk-')) return 'cerebras';
  return null;
}

function nextSequentialLabel(provider: AiProvider, existingKeys: ApiKeyPoolItem[]): string {
  const display = PROVIDER_DISPLAY[provider];
  let maxIdx = 0;
  const matches = existingKeys.filter((k) => k.provider === provider);
  for (const k of matches) {
    const m = /#(\d+)\s*$/.exec(k.label || '');
    if (m) maxIdx = Math.max(maxIdx, Number(m[1]));
  }
  if (maxIdx === 0 && matches.length > 0) maxIdx = matches.length;
  return `${display} Key #${maxIdx + 1}`;
}

function formatDuration(secs: number | null | undefined): string {
  const s = Math.max(0, Math.round(Number(secs || 0)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(rem).padStart(2, '0');
  return h > 0 ? `${h}h ${mm}m ${ss}s` : `${mm}m ${ss}s`;
}

function rowCoveragePct(row: CompanyCoverageRow): number {
  const total = row.valid_reports_count + row.needs_review_count;
  if (total <= 0) return 0;
  return Math.round((row.valid_reports_count / total) * 100);
}

function mapJobToFeedback(job: {
  state?: string;
  outcome?: string | null;
  summary?: string | null;
  message?: string | null;
  error?: string | null;
  error_reason?: string | null;
  before_status?: string | null;
  after_status?: string | null;
  fields_updated?: number;
}): InlineFeedbackItem {
  const failed = job.state === 'failed' || job.outcome === 'failed';
  if (failed) {
    const msg = job.summary || job.error_reason || job.error || job.message || 'Action failed';
    return {
      state: 'error',
      summary: msg,
      detail: job.error || job.error_reason || job.message || null,
      beforeStatus: job.before_status,
      afterStatus: job.after_status,
      updatedAt: Date.now(),
    };
  }
  if (job.outcome === 'no_change') {
    return {
      state: 'no_change',
      summary: job.summary || job.message || 'Completed · No changes needed',
      beforeStatus: job.before_status,
      afterStatus: job.after_status,
      fieldsUpdated: job.fields_updated,
      updatedAt: Date.now(),
    };
  }
  return {
    state: 'success',
    summary: job.summary || job.message || 'Completed',
    beforeStatus: job.before_status,
    afterStatus: job.after_status,
    fieldsUpdated: job.fields_updated,
    updatedAt: Date.now(),
  };
}

interface DataCoveragePageProps {
  onOpenExplorer: (symbol: string) => void;
  onOpenDownloader?: (symbols?: string[]) => void;
  onNavigateHub?: (hub: 'coverage' | 'downloader' | 'system') => void;
}

export default function DataCoveragePage({
  onOpenExplorer,
  onOpenDownloader,
  onNavigateHub,
}: DataCoveragePageProps) {
  const t = useThemeTokens();
  const [status, setStatus] = useState<IngestionStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [globalError, setGlobalError] = useState<string | null>(null);

  // Clean focused default: Company Coverage table first!
  const [activeSubTab, setActiveSubTab] = useState<'companies' | 'verification' | 'quality_audit'>('companies');

  // Sticky per-row / per-report / per-card inline feedback (NEVER auto-vanishes!)
  const [rowFeedback, setRowFeedback] = useState<Record<string, InlineFeedbackItem>>({});
  const [verFeedback, setVerFeedback] = useState<Record<string, InlineFeedbackItem>>({});
  const [cardFeedback, setCardFeedback] = useState<Record<string, InlineFeedbackItem>>({});
  const [keyFeedback, setKeyFeedback] = useState<Record<number, InlineFeedbackItem>>({});

  // Track which symbol owns an active single-symbol Recover or Re-Extract run
  const recoverSymbolRef = useRef<string | null>(null);
  const reextractSymbolRef = useRef<string | null>(null);

  const setFb = (
    setter: Dispatch<SetStateAction<Record<string, InlineFeedbackItem>>>,
    key: string,
    item: InlineFeedbackItem,
  ) => setter((prev) => ({ ...prev, [key]: item }));

  const clearFb = (
    setter: Dispatch<SetStateAction<Record<string, InlineFeedbackItem>>>,
    key: string,
  ) =>
    setter((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });

  // Company Coverage table filters & sorting (never reset by background refreshes)
  const [search, setSearch] = useState('');
  const [filterMode, setFilterMode] = useState<'all' | 'missing' | 'review' | 'complete' | 'spsl20' | 'eligible' | 'technical'>('all');
  const [sectorFilter, setSectorFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<'default' | 'coverage_asc' | 'review_desc' | 'symbol_asc'>('default');

  // Tier-3 AI Recovery Runner state
  const [tier3Status, setTier3Status] = useState<any>(null);
  const [tier3Triggering, setTier3Triggering] = useState(false);
  const [controlPending, setControlPending] = useState<'pause' | 'resume' | 'stop' | null>(null);
  const controlEpochRef = useRef(0);
  const [copiedTier3Logs, setCopiedTier3Logs] = useState(false);

  // Verification breakdown & Explorer
  const [verSummary, setVerSummary] = useState<VerificationSummary | null>(null);
  const [verBucket, setVerBucket] = useState<'complete' | 'partial' | 'unverified'>('partial');
  const [verSearch, setVerSearch] = useState('');
  const [verErrorCode, setVerErrorCode] = useState('');
  const [verReports, setVerReports] = useState<VerificationReportItem[]>([]);
  const [verTotal, setVerTotal] = useState(0);
  const [covExpanded, setCovExpanded] = useState(false);
  const [verExpanded, setVerExpanded] = useState(false);

  // Extract Unlinked job state
  const [unlinkedJob, setUnlinkedJob] = useState<{
    running: boolean;
    state?: string;
    total: number;
    processed: number;
    auto_verified: number;
    needs_review: number;
    errors: number;
    current_file: string | null;
    elapsed_sec?: number;
  } | null>(null);
  const [unlinkedPending, setUnlinkedPending] = useState<'start' | 'pause' | 'resume' | 'stop' | null>(null);

  // API Key Pool & AI Settings
  const [apiKeys, setApiKeys] = useState<ApiKeyPoolItem[]>([]);
  const [aiSettings, setAiSettings] = useState<AiControlSettings | null>(null);
  const [newProvider, setNewProvider] = useState<AiProvider>('gemini');
  const [providerManual, setProviderManual] = useState(false);
  const [newLabel, setNewLabel] = useState('');
  const [labelEdited, setLabelEdited] = useState(false);
  const [newKey, setNewKey] = useState('');
  const [newModel, setNewModel] = useState(MODEL_PRESETS.gemini[0]);
  const [useCustomAddModel, setUseCustomAddModel] = useState(false);
  const [newPriority, setNewPriority] = useState(1);
  const [testingKeyId, setTestingKeyId] = useState<number | null>(null);
  const [savingAiCfg, setSavingAiCfg] = useState(false);
  const [liveModelsByKey, setLiveModelsByKey] = useState<Record<number, string[]>>({});
  const [fetchingModelsKeyId, setFetchingModelsKeyId] = useState<number | null>(null);
  const [editingCustomModelKeyId, setEditingCustomModelKeyId] = useState<number | null>(null);
  const [customModelDraft, setCustomModelDraft] = useState('');

  // Persistent Error Log
  const [errorLogs, setErrorLogs] = useState<any[]>([]);
  const [errorSummary, setErrorSummary] = useState<Record<string, number>>({});
  const [errorTotalUnresolved, setErrorTotalUnresolved] = useState(0);
  const [errUnresolvedOnly, setErrUnresolvedOnly] = useState(true);
  const [errSource, setErrSource] = useState('');
  const [errType, setErrType] = useState('');
  const [errTicker, setErrTicker] = useState('');
  const [expandedErrId, setExpandedErrId] = useState<number | null>(null);

  // Batch recovery controls
  const [batchTarget, setBatchTarget] = useState<'partial_first' | 'newest_stale_first' | 'unverified_only' | 'all_needs_review' | 'symbol'>('partial_first');
  const [batchLimit, setBatchLimit] = useState(50);
  const [batchSymbol, setBatchSymbol] = useState('');
  const [batchRetryFailed, setBatchRetryFailed] = useState(false);
  const [batchAutoRecompute, setBatchAutoRecompute] = useState(true);

  const labelEditedRef = useRef(labelEdited);
  labelEditedRef.current = labelEdited;
  const newProviderRef = useRef(newProvider);
  newProviderRef.current = newProvider;

  const fetchTier3Status = useCallback(async (signal?: AbortSignal) => {
    const reqEpoch = controlEpochRef.current;
    try {
      const res = await fetch('/api/extraction/tier3-backfill/status', { signal });
      if (res.ok && reqEpoch === controlEpochRef.current) {
        const d = await res.json();
        setTier3Status(d);
        const targetSym = recoverSymbolRef.current;
        if (targetSym && d.running) {
          setRowFeedback((prev) => ({
            ...prev,
            [targetSym]: {
              state: 'running',
              action: 'AI Recovering…',
              stage: d.cooldown_message || d.current_symbol || `${d.processed || 0}/${d.total || '…'}`,
              elapsedSec: d.elapsed_seconds,
            },
          }));
        }
      }
    } catch {
      // Ignore abort / transient errors
    }
  }, []);

  const fetchAiCenterData = useCallback(async (signal?: AbortSignal) => {
    try {
      const [sumRes, keysRes, setRes] = await Promise.all([
        fetch('/api/extraction/verification-summary', { signal }),
        fetch('/api/extraction/ai-keys', { signal }),
        fetch('/api/extraction/ai-settings', { signal }),
      ]);
      if (sumRes.ok) setVerSummary(await sumRes.json());
      if (keysRes.ok) {
        const kd = await keysRes.json();
        const items: ApiKeyPoolItem[] = Array.isArray(kd.items) ? kd.items : [];
        setApiKeys(items);
        if (!labelEditedRef.current) {
          setNewLabel((curr) => curr || nextSequentialLabel(newProviderRef.current, items));
        }
      }
      if (setRes.ok) setAiSettings(await setRes.json());
    } catch {
      // Ignore abort / transient errors
    }
  }, []);

  const fetchVerReports = useCallback(async (signal?: AbortSignal) => {
    try {
      const params = new URLSearchParams({ bucket: verBucket, limit: '50', offset: '0' });
      if (verSearch.trim()) params.set('search', verSearch.trim());
      if (verErrorCode.trim()) params.set('error_code', verErrorCode.trim());
      const res = await fetch(`/api/extraction/verification-reports?${params.toString()}`, { signal });
      if (res.ok) {
        const d = await res.json();
        setVerReports(Array.isArray(d.items) ? d.items : []);
        setVerTotal(Number(d.total || 0));
      }
    } catch {
      // Ignore abort / transient errors
    }
  }, [verBucket, verSearch, verErrorCode]);

  const fetchStatus = useCallback(async (signal?: AbortSignal, silent = false) => {
    try {
      const res = await fetch('/api/ingestion/status', { signal });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to load ingestion status');
      setStatus(data);
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      if (!silent) setGlobalError(err.message || 'Failed to load ingestion status');
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const fetchErrorLogs = useCallback(async (signal?: AbortSignal) => {
    try {
      const params = new URLSearchParams({
        unresolved_only: String(errUnresolvedOnly),
        limit: '200',
      });
      if (errSource) params.set('source', errSource);
      if (errType) params.set('error_type', errType);
      if (errTicker.trim()) params.set('ticker', errTicker.trim());
      const res = await fetch(`/api/system/error-logs?${params.toString()}`, { signal });
      if (res.ok) {
        const d = await res.json();
        setErrorLogs(Array.isArray(d.items) ? d.items : []);
        setErrorSummary(d.summary_by_type || {});
        setErrorTotalUnresolved(Number(d.total_unresolved || 0));
      }
    } catch {
      // Ignore abort / transient errors
    }
  }, [errUnresolvedOnly, errSource, errType, errTicker]);

  // Silent background refresh ONLY on completion — preserves search, filters, sort & scroll position!
  const silentRefreshAll = useCallback(() => {
    void fetchAiCenterData();
    void fetchVerReports();
    void fetchStatus(undefined, true);
    void fetchTier3Status();
  }, [fetchAiCenterData, fetchVerReports, fetchStatus, fetchTier3Status]);

  const ops = useOpsJobs({
    onJobCompleted: (job) => {
      if (job.job_key.startsWith('tier3_single:')) {
        const repId = job.job_key.slice('tier3_single:'.length);
        setFb(setVerFeedback, repId, mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key.startsWith('smart_retry:')) {
        const repId = job.job_key.slice('smart_retry:'.length);
        setFb(setVerFeedback, repId, mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key.startsWith('smart_recover:')) {
        const sym = job.job_key.slice('smart_recover:'.length);
        setFb(setRowFeedback, sym, mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key === 'smart_recover_coverage') {
        setFb(setCardFeedback, 'smart_recover_coverage', mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key === 'smart_recover_verification') {
        setFb(setCardFeedback, 'smart_recover_verification', mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key === 'reevaluate_queue') {
        setFb(setCardFeedback, 'reevaluate_queue', mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key.startsWith('fetch_symbol:')) {
        const sym = job.job_key.slice('fetch_symbol:'.length);
        setFb(setRowFeedback, sym, mapJobToFeedback(job));
        silentRefreshAll();
      } else if (job.job_key === 'verify_all_keys') {
        setFb(setCardFeedback, 'verify_all_keys', mapJobToFeedback(job));
        void fetchAiCenterData();
        void fetchTier3Status();
      }
    },
    onJobFailed: (job) => {
      if (job.job_key.startsWith('tier3_single:')) {
        const repId = job.job_key.slice('tier3_single:'.length);
        setFb(setVerFeedback, repId, mapJobToFeedback({ ...job, state: 'failed' }));
        void fetchVerReports();
      } else if (job.job_key.startsWith('smart_retry:')) {
        const repId = job.job_key.slice('smart_retry:'.length);
        setFb(setVerFeedback, repId, mapJobToFeedback({ ...job, state: 'failed' }));
        void fetchVerReports();
      } else if (job.job_key.startsWith('smart_recover:')) {
        const sym = job.job_key.slice('smart_recover:'.length);
        setFb(setRowFeedback, sym, mapJobToFeedback({ ...job, state: 'failed' }));
      } else if (job.job_key === 'smart_recover_coverage') {
        setFb(setCardFeedback, 'smart_recover_coverage', mapJobToFeedback({ ...job, state: 'failed' }));
      } else if (job.job_key === 'smart_recover_verification') {
        setFb(setCardFeedback, 'smart_recover_verification', mapJobToFeedback({ ...job, state: 'failed' }));
      } else if (job.job_key === 'reevaluate_queue') {
        setFb(setCardFeedback, 'reevaluate_queue', mapJobToFeedback({ ...job, state: 'failed' }));
      } else if (job.job_key.startsWith('fetch_symbol:')) {
        const sym = job.job_key.slice('fetch_symbol:'.length);
        setFb(setRowFeedback, sym, mapJobToFeedback({ ...job, state: 'failed' }));
      } else if (job.job_key === 'verify_all_keys') {
        setFb(setCardFeedback, 'verify_all_keys', mapJobToFeedback({ ...job, state: 'failed' }));
        void fetchAiCenterData();
      }
    },
    onPipelineJobFinished: (pj) => {
      if (pj.job_key === 'local_reextract' && reextractSymbolRef.current) {
        const sym = reextractSymbolRef.current;
        reextractSymbolRef.current = null;
        setFb(
          setRowFeedback,
          sym,
          pj.state === 'failed'
            ? { state: 'error', summary: pj.error || pj.message || 'Re-extract failed', updatedAt: Date.now() }
            : pj.succeeded > 0
              ? { state: 'success', summary: `Re-extracted · ${pj.message}`, updatedAt: Date.now() }
              : { state: 'no_change', summary: `Checked · ${pj.message || 'No changes needed'}`, updatedAt: Date.now() },
        );
      }
      silentRefreshAll();
    },
  });

  // Stream live stage updates directly into the clicked Verification Explorer row & Company Coverage row
  useEffect(() => {
    for (const j of Object.values(ops.jobsByKey) as OpsJobSnapshot[]) {
      if (!j.running) continue;
      if (j.job_key.startsWith('tier3_single:')) {
        const repId = j.job_key.slice('tier3_single:'.length);
        setVerFeedback((prev) => ({
          ...prev,
          [repId]: {
            state: 'running',
            action: 'AI Retrying…',
            stage: j.stage || 'Running 5-gate verification',
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key.startsWith('smart_retry:')) {
        const repId = j.job_key.slice('smart_retry:'.length);
        setVerFeedback((prev) => ({
          ...prev,
          [repId]: {
            state: 'running',
            action: j.stage === 'ai_fallback' ? 'AI fallback…' : 'Python first…',
            stage: j.message || 'Smart Retry (Python → AI)',
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key.startsWith('smart_recover:')) {
        const sym = j.job_key.slice('smart_recover:'.length);
        setRowFeedback((prev) => ({
          ...prev,
          [sym]: {
            state: 'running',
            action: j.stage === 'ai_fallback' ? 'AI fallback…' : 'Python first…',
            stage: j.message || 'Smart Recover (Python → AI)',
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key === 'smart_recover_coverage' || j.job_key === 'smart_recover_verification') {
        const counts = `${j.fixed_by_python ?? 0} Python · ${j.fixed_by_ai ?? 0} AI${(j.ai_quota_skipped ?? 0) > 0 ? ` · ${j.ai_quota_skipped} skipped` : ''}`;
        setCardFeedback((prev) => ({
          ...prev,
          [j.job_key]: {
            state: 'running',
            action: j.stage === 'ai_fallback' ? 'AI fallback…' : 'Python → AI…',
            stage: `${j.processed ?? 0}/${j.total ?? '…'} · ${counts}${j.current_symbol ? ` · ${j.current_symbol}` : ''}`,
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key === 'reevaluate_queue') {
        setCardFeedback((prev) => ({
          ...prev,
          reevaluate_queue: {
            state: 'running',
            action: 'Re-evaluating…',
            stage: j.stage || 'Running SLFRS checks',
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key.startsWith('fetch_symbol:')) {
        const sym = j.job_key.slice('fetch_symbol:'.length);
        setRowFeedback((prev) => ({
          ...prev,
          [sym]: {
            state: 'running',
            action: 'Downloading…',
            stage: j.stage || 'Fetching latest filing',
            elapsedSec: j.elapsed_sec,
          },
        }));
      } else if (j.job_key === 'verify_all_keys') {
        setCardFeedback((prev) => ({
          ...prev,
          verify_all_keys: {
            state: 'running',
            action: 'Verifying keys…',
            stage: j.stage || 'Checking API providers',
            elapsedSec: j.elapsed_sec,
          },
        }));
      }
    }
  }, [ops.jobsByKey]);

  // Initial load with AbortController
  useEffect(() => {
    const ac = new AbortController();
    void fetchStatus(ac.signal);
    void fetchTier3Status(ac.signal);
    void fetchAiCenterData(ac.signal);
    fetch('/api/extraction/extract-unlinked/status', { signal: ac.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setUnlinkedJob(d);
      })
      .catch(() => null);
    return () => ac.abort();
  }, [fetchStatus, fetchTier3Status, fetchAiCenterData]);

  useEffect(() => {
    const ac = new AbortController();
    void fetchVerReports(ac.signal);
    return () => ac.abort();
  }, [verBucket, verErrorCode]);

  useEffect(() => {
    const ac = new AbortController();
    void fetchErrorLogs(ac.signal);
    return () => ac.abort();
  }, [errUnresolvedOnly, errSource, errType]);

  // Extract Unlinked polling (updates inline feedback right on Extract Unlinked action!)
  useEffect(() => {
    if (!unlinkedJob?.running) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();
    const tick = async () => {
      if (cancelled) return;
      try {
        const res = await fetch('/api/extraction/extract-unlinked/status', { signal: ac.signal });
        if (!cancelled && res.ok) {
          const d = await res.json();
          setUnlinkedJob(d);
          if (d.running) {
            setFb(setCardFeedback, 'extract_unlinked', {
              state: 'running',
              action: 'Extracting unlinked…',
              stage: `${d.processed || 0}/${d.total || '…'}${d.current_file ? ` · ${d.current_file}` : ''}`,
              elapsedSec: d.elapsed_sec,
            });
          } else {
            const v = Number(d.auto_verified || 0);
            const rev = Number(d.needs_review || 0);
            const errs = Number(d.errors || 0);
            setFb(
              setCardFeedback,
              'extract_unlinked',
              errs > 0 && v === 0 && rev === 0
                ? { state: 'error', summary: `Failed · ${d.last_error || `${errs} error(s)`}`, updatedAt: Date.now() }
                : v > 0 || rev > 0
                  ? { state: 'success', summary: `Extracted ${d.processed} · ${v} verified · ${rev} review${errs > 0 ? ` · ${errs} err` : ''}`, updatedAt: Date.now() }
                  : { state: 'no_change', summary: 'Completed · No unlinked PDFs left', updatedAt: Date.now() },
            );
            silentRefreshAll();
            return;
          }
        }
      } catch {
        if (cancelled) return;
      }
      if (!cancelled) timerId = window.setTimeout(tick, 2000);
    };
    timerId = window.setTimeout(tick, 1800);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [unlinkedJob?.running, silentRefreshAll]);

  const isBatchActive = Boolean(
    tier3Status?.running ||
      ['running', 'waiting_cooldown', 'paused', 'stopping'].includes(tier3Status?.state || ''),
  );

  // Transition running -> completed for batch / single-symbol AI Recovery
  const prevBatchActiveRef = useRef(false);
  useEffect(() => {
    const wasActive = prevBatchActiveRef.current;
    prevBatchActiveRef.current = isBatchActive;
    if (wasActive && !isBatchActive && tier3Status) {
      const targetSym = recoverSymbolRef.current;
      const upgraded = Number(tier3Status.upgraded || 0);
      const gateRej = Number(tier3Status.gate_rejected ?? tier3Status.rejected ?? 0);
      const errs = Number(tier3Status.errors || 0);
      const proc = Number(tier3Status.processed || 0);
      const fb: InlineFeedbackItem =
        tier3Status.last_error && proc === 0
          ? { state: 'error', summary: `Failed · ${tier3Status.last_error}`, detail: tier3Status.last_error, updatedAt: Date.now() }
          : upgraded > 0
            ? {
                state: 'success',
                summary: `Recovered · ${upgraded} verified${gateRej > 0 ? ` · ${gateRej} gate-rej` : ''}${errs > 0 ? ` · ${errs} err` : ''}`,
                updatedAt: Date.now(),
              }
            : errs > 0 || gateRej > 0
              ? {
                  state: 'error',
                  summary: `Not verified · ${gateRej} gate-rej · ${errs} err`,
                  detail: tier3Status.last_error || null,
                  updatedAt: Date.now(),
                }
              : {
                  state: 'no_change',
                  summary: 'Checked · No eligible filings upgraded',
                  updatedAt: Date.now(),
                };
      if (targetSym) {
        recoverSymbolRef.current = null;
        setFb(setRowFeedback, targetSym, fb);
      } else {
        setFb(setCardFeedback, 'tier3_batch', fb);
      }
      silentRefreshAll();
    }
  }, [isBatchActive, tier3Status, silentRefreshAll]);

  useEffect(() => {
    if (!isBatchActive) return;
    let cancelled = false;
    let timerId: number | null = null;
    const ac = new AbortController();
    const poll = async () => {
      if (cancelled) return;
      await fetchTier3Status(ac.signal);
      if (!cancelled) timerId = window.setTimeout(poll, 1800);
    };
    timerId = window.setTimeout(poll, 1800);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [isBatchActive, fetchTier3Status]);

  // Also track local_reextract live status for row-level Re-Extract action
  useEffect(() => {
    const sym = reextractSymbolRef.current;
    if (!sym) return;
    const lr = ops.pipelineJobs.find((p) => p.job_key === 'local_reextract');
    if (lr && lr.running) {
      setRowFeedback((prev) => ({
        ...prev,
        [sym]: {
          state: 'running',
          action: 'Re-extracting…',
          stage: `${lr.processed}/${lr.total || '…'} PDF(s)`,
          elapsedSec: lr.elapsed_sec,
        },
      }));
    }
  }, [ops.pipelineJobs]);

  const handleExtractUnlinked = async () => {
    setUnlinkedPending('start');
    setFb(setCardFeedback, 'extract_unlinked', { state: 'running', action: 'Starting…', stage: 'Scanning unlinked PDFs' });
    try {
      const res = await fetch('/api/extraction/extract-unlinked', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit: 1000 }),
      });
      const d = await res.json().catch(() => ({} as any));
      if (!res.ok) throw new Error(d?.detail || d?.error || `HTTP ${res.status}`);
      if (d.status) setUnlinkedJob(d.status);
      void ops.refreshJobs();
    } catch (err: any) {
      setFb(setCardFeedback, 'extract_unlinked', {
        state: 'error',
        summary: `Failed · ${err?.message || 'unknown error'}`,
        updatedAt: Date.now(),
      });
    } finally {
      setUnlinkedPending(null);
    }
  };

  const handleUnlinkedControl = async (action: 'pause' | 'resume' | 'stop') => {
    setUnlinkedPending(action);
    try {
      const res = await fetch(`/api/extraction/extract-unlinked/${action}`, { method: 'POST' });
      const d = await res.json().catch(() => ({} as any));
      if (res.ok && d.status) setUnlinkedJob(d.status);
      void ops.refreshJobs();
    } finally {
      setUnlinkedPending(null);
    }
  };

  const handleRunTier3 = async (overrideTarget?: { target: typeof batchTarget; symbol?: string; limit?: number }) => {
    setTier3Triggering(true);
    const effTarget = overrideTarget?.target ?? batchTarget;
    const effLimit = overrideTarget?.limit ?? batchLimit;
    const effSym = overrideTarget?.symbol ?? batchSymbol;
    if (effTarget === 'symbol' && effSym.trim()) {
      const cleanSym = effSym.trim().toUpperCase();
      recoverSymbolRef.current = cleanSym;
      setFb(setRowFeedback, cleanSym, { state: 'running', action: 'AI Recovering…', stage: 'Starting Tier-3 check' });
    } else {
      recoverSymbolRef.current = null;
      setFb(setCardFeedback, 'tier3_batch', { state: 'running', action: 'Starting batch…', stage: `Target: ${effTarget}` });
    }
    try {
      const params = new URLSearchParams({
        limit: String(effLimit),
        target: effTarget,
        retry_failed: String(batchRetryFailed),
        auto_recompute: String(batchAutoRecompute),
      });
      if (effTarget === 'symbol' && effSym.trim()) params.set('symbol', effSym.trim());
      const res = await fetch(`/api/extraction/tier3-backfill?${params.toString()}`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || `HTTP ${res.status} starting AI recovery`);
      if (data.error) {
        const fb: InlineFeedbackItem = { state: 'error', summary: data.error, updatedAt: Date.now() };
        if (effTarget === 'symbol' && effSym.trim()) {
          recoverSymbolRef.current = null;
          setFb(setRowFeedback, effSym.trim().toUpperCase(), fb);
        } else {
          setFb(setCardFeedback, 'tier3_batch', fb);
        }
      }
      if (data.status) setTier3Status(data.status);
      else await fetchTier3Status();
      void ops.refreshJobs();
    } catch (err: any) {
      const fb: InlineFeedbackItem = { state: 'error', summary: err.message || 'Failed to start AI recovery', updatedAt: Date.now() };
      if (effTarget === 'symbol' && effSym.trim()) {
        recoverSymbolRef.current = null;
        setFb(setRowFeedback, effSym.trim().toUpperCase(), fb);
      } else {
        setFb(setCardFeedback, 'tier3_batch', fb);
      }
    } finally {
      setTier3Triggering(false);
    }
  };

  const handleBatchControl = async (action: 'pause' | 'resume' | 'stop') => {
    controlEpochRef.current += 1;
    setControlPending(action);
    try {
      const res = await fetch(`/api/extraction/tier3-backfill/${action}`, { method: 'POST' });
      if (res.ok) {
        const d = await res.json();
        if (d.status) setTier3Status(d.status);
      }
      void ops.refreshJobs();
    } finally {
      setControlPending(null);
    }
  };

  const handleAddKey = async (e: any) => {
    e.preventDefault();
    if (!newKey.trim()) return;
    setFb(setCardFeedback, 'add_key', { state: 'running', action: 'Saving key…' });
    try {
      const res = await fetch('/api/extraction/ai-keys', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: newProvider,
          label: newLabel.trim(),
          api_key: newKey.trim(),
          model: newModel,
          priority: newPriority,
        }),
      });
      const d = await res.json();
      if (!res.ok || d.error) throw new Error(d.error || 'Failed to add key');
      setNewKey('');
      setNewLabel('');
      setLabelEdited(false);
      setProviderManual(false);
      setFb(setCardFeedback, 'add_key', {
        state: 'success',
        summary: `Added ${d.item.label} (${d.item.masked_key})`,
        updatedAt: Date.now(),
      });
      void fetchAiCenterData();
      void fetchTier3Status();
    } catch (err: any) {
      setFb(setCardFeedback, 'add_key', { state: 'error', summary: err.message || 'Failed to add key', updatedAt: Date.now() });
    }
  };

  const handleToggleKey = async (item: ApiKeyPoolItem) => {
    try {
      await fetch(`/api/extraction/ai-keys/${item.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !item.enabled }),
      });
      setKeyFeedback((prev) => ({
        ...prev,
        [item.id]: {
          state: 'success',
          summary: item.enabled ? 'Disabled' : 'Enabled',
          updatedAt: Date.now(),
        },
      }));
      void fetchAiCenterData();
      void fetchTier3Status();
    } catch {
      // ignore
    }
  };

  const handleTestKey = async (keyId: number) => {
    setTestingKeyId(keyId);
    setKeyFeedback((prev) => ({ ...prev, [keyId]: { state: 'running', action: 'Testing…' } }));
    try {
      const res = await fetch(`/api/extraction/ai-keys/${keyId}/test`, { method: 'POST' });
      const d = await res.json();
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: d.ok
          ? { state: 'success', summary: 'Ready · API check passed', updatedAt: Date.now() }
          : { state: 'error', summary: d.last_error || d.error || 'Key check failed', updatedAt: Date.now() },
      }));
      void fetchAiCenterData();
      void fetchTier3Status();
    } catch (err: any) {
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'error', summary: err.message || 'Key test failed', updatedAt: Date.now() },
      }));
    } finally {
      setTestingKeyId(null);
    }
  };

  const handleBulkVerifyKeys = async (exhaustedOnly: boolean) => {
    setFb(setCardFeedback, 'verify_all_keys', {
      state: 'running',
      action: exhaustedOnly ? 'Re-checking exhausted…' : 'Verifying all keys…',
      stage: 'Running parallel API checks',
    });
    const res = await ops.triggerJob('verify_all_keys', '/api/keys/enable-and-verify-all?background=true', {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ include_manual: true, exhausted_only: exhaustedOnly }),
    });
    if (!res.ok) {
      setFb(setCardFeedback, 'verify_all_keys', { state: 'error', summary: res.error || 'Failed to start verification', updatedAt: Date.now() });
    }
  };

  const handleDeleteKey = async (keyId: number, label?: string) => {
    if (!window.confirm(`Delete API key "${label || `#${keyId}`}"?`)) return;
    try {
      const res = await fetch(`/api/ai/keys/${keyId}`, { method: 'DELETE' });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Failed to delete key');
      setFb(setCardFeedback, 'verify_all_keys', { state: 'no_change', summary: `Deleted ${label || `key #${keyId}`}`, updatedAt: Date.now() });
      void fetchAiCenterData();
      void fetchTier3Status();
    } catch (err: any) {
      setFb(setCardFeedback, 'verify_all_keys', { state: 'error', summary: err.message || 'Failed to delete key', updatedAt: Date.now() });
    }
  };

  const handleChangeKeyModel = async (keyId: number, model: string) => {
    const trimmed = model.trim();
    if (!trimmed) return;
    try {
      const res = await fetch(`/api/extraction/keys/${keyId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: trimmed }),
      });
      const d = await res.json();
      if (!res.ok || d.error) throw new Error(d.error || 'Failed to update model');
      setEditingCustomModelKeyId(null);
      setCustomModelDraft('');
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'success', summary: `Model → ${trimmed}`, updatedAt: Date.now() },
      }));
      void fetchAiCenterData();
    } catch (err: any) {
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'error', summary: err.message || 'Model update failed', updatedAt: Date.now() },
      }));
    }
  };

  const handleFetchKeyModels = async (keyId: number) => {
    setFetchingModelsKeyId(keyId);
    setKeyFeedback((prev) => ({ ...prev, [keyId]: { state: 'running', action: 'Loading models…' } }));
    try {
      const res = await fetch(`/api/extraction/keys/${keyId}/models`);
      const d = await res.json();
      if (!res.ok || !d.ok) throw new Error(d.error || 'Failed to fetch live models');
      const list = Array.isArray(d.models) ? d.models : [];
      setLiveModelsByKey((prev) => ({ ...prev, [keyId]: list }));
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'success', summary: `Loaded ${list.length} live model(s)`, updatedAt: Date.now() },
      }));
    } catch (err: any) {
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'error', summary: err.message || 'Model fetch failed', updatedAt: Date.now() },
      }));
    } finally {
      setFetchingModelsKeyId(null);
    }
  };

  const handleSaveAiSettings = async () => {
    if (!aiSettings) return;
    setSavingAiCfg(true);
    setFb(setCardFeedback, 'ai_settings', { state: 'running', action: 'Saving settings…' });
    try {
      const res = await fetch('/api/extraction/ai-settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(aiSettings),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setAiSettings(await res.json());
      setFb(setCardFeedback, 'ai_settings', { state: 'success', summary: 'Settings saved (applies to next batch)', updatedAt: Date.now() });
    } catch (err: any) {
      setFb(setCardFeedback, 'ai_settings', { state: 'error', summary: err?.message || 'Save failed', updatedAt: Date.now() });
    } finally {
      setSavingAiCfg(false);
    }
  };

  // Inline row-level AI Retry (Verification Queue)
  const handleRetrySingle = async (reportId: string, label: string) => {
    setFb(setVerFeedback, reportId, { state: 'running', action: 'AI Retrying…', stage: 'Running 5-gate verification' });
    const res = await ops.triggerJob(
      `tier3_single:${reportId}`,
      `/api/extraction/tier3-retry-single/${encodeURIComponent(reportId)}?background=true`,
    );
    if (!res.ok) {
      setFb(setVerFeedback, reportId, { state: 'error', summary: res.error || `AI Retry failed for ${label}`, updatedAt: Date.now() });
    }
  };

  // Combined Smart Recover / Smart Retry (Python FIRST 0 API -> conditional AI fallback)
  const handleSmartRecover = async (opts: {
    scope: 'coverage' | 'verification';
    symbols?: string[];
    reportIds?: string[];
    label: string;
  }) => {
    const singleRep = opts.reportIds?.length === 1 ? opts.reportIds[0] : null;
    const singleSym = opts.symbols?.length === 1 ? opts.symbols[0].toUpperCase() : null;
    const jobKey = singleRep
      ? `smart_retry:${singleRep}`
      : singleSym
        ? `smart_recover:${singleSym}`
        : opts.scope === 'verification'
          ? 'smart_recover_verification'
          : 'smart_recover_coverage';

    const initFb: InlineFeedbackItem = {
      state: 'running',
      action: 'Python first…',
      stage: `Starting Smart ${singleRep ? 'Retry' : 'Recover'} (0 API first)`,
    };
    if (singleRep) setFb(setVerFeedback, singleRep, initFb);
    else if (singleSym) setFb(setRowFeedback, singleSym, initFb);
    else setFb(setCardFeedback, jobKey, initFb);

    const payload: Record<string, unknown> = {
      mode: 'python_then_ai',
      scope: opts.scope,
      limit: singleRep ? 1 : singleSym ? 10 : batchLimit,
      auto_recompute: batchAutoRecompute,
    };
    if (opts.symbols && opts.symbols.length > 0) payload.symbols = opts.symbols;
    if (opts.reportIds && opts.reportIds.length > 0) payload.report_ids = opts.reportIds;
    if (!singleRep && !singleSym && opts.scope === 'verification') {
      if (verBucket !== 'complete') payload.bucket = verBucket;
      if (verErrorCode.trim()) payload.error_code = verErrorCode.trim();
      if (verSearch.trim()) payload.search = verSearch.trim();
    }

    const res = await ops.triggerJob(jobKey, '/api/extraction/smart-recover?background=true', {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const errFb: InlineFeedbackItem = { state: 'error', summary: res.error || `${opts.label} failed to start`, updatedAt: Date.now() };
      if (singleRep) setFb(setVerFeedback, singleRep, errFb);
      else if (singleSym) setFb(setRowFeedback, singleSym, errFb);
      else setFb(setCardFeedback, jobKey, errFb);
    }
  };

  const handleReevaluateQueue = async () => {
    setFb(setCardFeedback, 'reevaluate_queue', { state: 'running', action: 'Re-evaluating…', stage: 'SLFRS validation check (0 API)' });
    const res = await ops.triggerJob('reevaluate_queue', '/api/label-review/reevaluate?background=true', {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reextract_pdfs: false }),
    });
    if (!res.ok) {
      setFb(setCardFeedback, 'reevaluate_queue', { state: 'error', summary: res.error || 'Re-evaluate failed', updatedAt: Date.now() });
    }
  };

  // Inline row-level Re-Extract PDF (0 API, deterministic Python)
  const handleReextractSymbol = async (symbol: string) => {
    reextractSymbolRef.current = symbol;
    setFb(setRowFeedback, symbol, { state: 'running', action: 'Re-extracting…', stage: 'Queueing local PDFs (0 API)' });
    try {
      const res = await fetch('/api/downloader/extract-local', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'pending_and_review', symbols: [symbol], auto_recompute: true }),
      });
      const d = await res.json().catch(() => ({} as any));
      if (!res.ok) throw new Error(d?.detail || d?.error || `HTTP ${res.status}`);
      void ops.refreshJobs();
    } catch (err: any) {
      reextractSymbolRef.current = null;
      setFb(setRowFeedback, symbol, { state: 'error', summary: err?.message || 'Failed to start re-extraction', updatedAt: Date.now() });
    }
  };

  // Inline row-level Download Latest PDF (non-blocking background job right inside that row!)
  const handleDownloadSymbolInline = async (symbol: string) => {
    setFb(setRowFeedback, symbol, { state: 'running', action: 'Downloading…', stage: 'Checking CSE filings' });
    const res = await ops.triggerJob(
      `fetch_symbol:${symbol}`,
      '/api/downloader/fetch-extract-symbol?background=true',
      {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol }),
      },
    );
    if (!res.ok) {
      setFb(setRowFeedback, symbol, { state: 'error', summary: res.error || 'Download failed to start', updatedAt: Date.now() });
    }
  };

  const handleCopyTier3Events = async () => {
    const lines = (tier3Status?.recent_events || []).map(
      (ev: any) => `[${ev.outcome}] ${ev.symbol} ${ev.period} (${ev.key_label}) — ${ev.detail}`,
    );
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopiedTier3Logs(true);
      window.setTimeout(() => setCopiedTier3Logs(false), 1500);
    } catch {
      // Clipboard blocked
    }
  };

  const recon: PipelineReconciliation | undefined = verSummary?.reconciliation || status?.reconciliation;

  const missingSymbols = useMemo(
    () => (status?.coverage || []).filter((r) => r.annual_reports_saved + r.quarterly_reports_saved === 0).map((r) => r.symbol),
    [status?.coverage],
  );

  const sectorOptions = useMemo(() => {
    const set = new Set<string>();
    for (const r of status?.coverage || []) {
      if (r.sector) set.add(r.sector);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [status?.coverage]);

  const coverageRows: CompanyCoverageRow[] = useMemo(() => {
    const rows = (status?.coverage || []).filter((row) => {
      const totalRep = row.annual_reports_saved + row.quarterly_reports_saved;
      if (filterMode === 'missing' && totalRep > 0) return false;
      if (filterMode === 'review' && row.needs_review_count === 0) return false;
      if (filterMode === 'complete' && (totalRep === 0 || row.needs_review_count > 0)) return false;
      if (filterMode === 'spsl20' && !row.is_sp_sl20) return false;
      if (filterMode === 'eligible' && !row.rating_eligible) return false;
      if (filterMode === 'technical' && row.rating_eligible) return false;
      if (sectorFilter !== 'all' && row.sector !== sectorFilter) return false;
      if (!search.trim()) return true;
      const q = search.trim().toLowerCase();
      return (
        row.symbol.toLowerCase().includes(q) ||
        row.name.toLowerCase().includes(q) ||
        row.sector.toLowerCase().includes(q)
      );
    });
    const out = [...rows];
    if (sortBy === 'coverage_asc') {
      out.sort((a, b) => rowCoveragePct(a) - rowCoveragePct(b) || b.needs_review_count - a.needs_review_count || a.symbol.localeCompare(b.symbol));
    } else if (sortBy === 'review_desc') {
      out.sort((a, b) => b.needs_review_count - a.needs_review_count || rowCoveragePct(a) - rowCoveragePct(b) || a.symbol.localeCompare(b.symbol));
    } else if (sortBy === 'symbol_asc') {
      out.sort((a, b) => a.symbol.localeCompare(b.symbol));
    }
    return out;
  }, [status?.coverage, filterMode, sectorFilter, search, sortBy]);

  const totalUniverse = recon?.total_companies ?? status?.summary.total_companies ?? 0;
  const fullCovPct = recon?.complete_pct ?? verSummary?.complete.pct ?? 0;
  const unlinkedCount = recon?.unlinked_pdfs ?? 0;
  const missingCompaniesCount = recon?.missing_companies ?? missingSymbols.length;
  const needsRecoveryCount = (verSummary?.partial.count ?? 0) + (verSummary?.unverified.count ?? 0);
  const aiRecoveredCount = recon?.ai_recovered_reports ?? verSummary?.complete.methods['AI-Verified'] ?? 0;
  const actionableQueue = recon?.actionable_queue ?? needsRecoveryCount + unlinkedCount;

  return (
    <PageShell>
      <PageHeader
        icon={<Database className="text-blue-500" size={24} />}
        title="Data Coverage &amp; AI Recovery"
        subtitle="Check coverage gaps, run inline recovery or re-extraction per company, and verify filings right in place."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {onOpenDownloader && (
              <button
                type="button"
                onClick={() => onOpenDownloader(missingSymbols.length > 0 ? missingSymbols.slice(0, 50) : undefined)}
                className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5`}
              >
                <Download size={12} /> Downloader
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                void fetchStatus(undefined, true);
                void fetchTier3Status();
                void fetchAiCenterData();
                void fetchVerReports();
                void ops.refreshJobs();
              }}
              disabled={loading}
              className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5`}
            >
              <RefreshCw size={12} /> Refresh
            </button>
          </div>
        }
      />

      {globalError && (
        <div className={`${getBadgeClass('red', t.isDark)} rounded-xl px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
          <AlertCircle size={14} className="shrink-0" /> <span>{globalError}</span>
        </div>
      )}

      {/* Quiet Unified Top Bar — hidden when idle; single-line count for row actions */}
      <ActiveJobsBar
        jobsByKey={ops.jobsByKey}
        pipelineJobs={ops.pipelineJobs}
        runtimeCount={Object.keys(ops.runtimeJobs).length}
        hideJobKeys={['verify_all_keys']}
        quietRowPrefixes={['tier3_single:', 'fetch_symbol:', 'smart_recover:', 'smart_retry:']}
        onCancelJob={(jk) => void ops.cancelJob(jk)}
        isCancelling={ops.isCancelling}
        onNavigateHub={onNavigateHub}
      />

      {/* 1. Coverage Health KPI Strip (100% unified with Downloader counts) */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 tabular-nums">
        <KpiCard
          label={<MetricLabel label="Total Universe" term="universe" customHelp="Common share classes (.N0000/.X0000) matching Downloader." />}
          value={totalUniverse}
          subtext={`${recon?.covered_companies ?? Math.max(0, totalUniverse - missingCompaniesCount)} covered`}
        />
        <KpiCard
          label={<MetricLabel label="Verified %" term="coverage pct" customHelp="Auto-verified unique fiscal periods." />}
          value={`${fullCovPct.toFixed(1)}%`}
          subtext={`${(verSummary?.complete.count ?? 0).toLocaleString()} / ${(verSummary?.total_reports ?? 0).toLocaleString()}`}
          tone={fullCovPct >= 80 ? 'emerald' : 'blue'}
        />
        <KpiCard
          label={<MetricLabel label="Unlinked PDFs" term="unlinked pdfs" customHelp="Downloaded PDFs on disk not yet linked into reports." />}
          value={unlinkedCount}
          subtext={`${missingCompaniesCount} w/ 0 reports`}
          tone={unlinkedCount > 0 || missingCompaniesCount > 0 ? 'amber' : 'emerald'}
        />
        <KpiCard
          label={<MetricLabel label="Needs Recovery" term="needs recovery" customHelp="Partial + unverified unique periods." />}
          value={needsRecoveryCount}
          subtext={`${verSummary?.partial.count ?? 0} partial · ${verSummary?.unverified.count ?? 0} failed`}
          tone={needsRecoveryCount > 0 ? 'amber' : 'emerald'}
        />
        <KpiCard
          label={<MetricLabel label="AI-Recovered" term="ai verified" customHelp="Reports upgraded by 5-gate math-verified AI recovery." />}
          value={aiRecoveredCount}
          subtext="5-gate verified"
          tone="blue"
        />
        <KpiCard
          label={<MetricLabel label="Actionable Queue" term="actionable queue" customHelp="Partial + unverified + unlinked PDFs." />}
          value={actionableQueue}
          subtext={(recon?.paused_download_jobs ?? 0) > 0 ? `${recon?.paused_download_jobs} paused DL` : 'Both hubs'}
          tone={actionableQueue > 0 ? 'blue' : 'emerald'}
        />
      </div>

      {/* 2. Quick Action Bar (clean, uncluttered, inline feedback right below clicked button) */}
      <div className={`${t.card} p-3 space-y-2.5`}>
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          {/* Sub-tab Switcher */}
          <div className={`inline-flex border rounded-[var(--r-control)] overflow-hidden text-[10px] font-bold uppercase ${t.isDark ? 'border-slate-700 bg-slate-950' : 'border-slate-300 bg-white'}`}>
            <button
              type="button"
              onClick={() => setActiveSubTab('companies')}
              className={`px-3 py-1.5 ${activeSubTab === 'companies' ? t.tabActive : t.tabInactive}`}
            >
              Company Coverage ({coverageRows.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('verification')}
              className={`px-3 py-1.5 ${activeSubTab === 'verification' ? t.tabActive : t.tabInactive}`}
            >
              Verification Queue ({needsRecoveryCount})
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('quality_audit')}
              className={`px-3 py-1.5 ${activeSubTab === 'quality_audit' ? t.tabActive : t.tabInactive}`}
            >
              Quality Audit
            </button>
          </div>

          {/* Primary Quick Actions — Separate Python & AI kept intact + Combined Smart Recover */}
          <div className="flex flex-col items-end gap-1">
            <div className="flex flex-wrap items-center gap-2">
              {unlinkedJob?.running ? (
                <div className="flex items-center gap-1.5">
                  {unlinkedJob.state === 'paused' ? (
                    <button
                      type="button"
                      disabled={unlinkedPending !== null}
                      onClick={() => void handleUnlinkedControl('resume')}
                      className={`px-2.5 py-1.5 text-[10px] font-bold uppercase ${t.secondaryBtn} flex items-center gap-1`}
                    >
                      <Play size={11} /> Resume
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={unlinkedPending !== null}
                      onClick={() => void handleUnlinkedControl('pause')}
                      className={`px-2.5 py-1.5 text-[10px] font-bold uppercase ${t.secondaryBtn} flex items-center gap-1`}
                    >
                      <Pause size={11} /> Pause
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={unlinkedPending !== null}
                    onClick={() => void handleUnlinkedControl('stop')}
                    className="px-2.5 py-1.5 text-[10px] font-bold uppercase rounded-[var(--r-btn)] bg-rose-600 text-white hover:bg-rose-700 flex items-center gap-1"
                  >
                    <Square size={11} /> Stop
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={unlinkedPending !== null || unlinkedCount === 0}
                  onClick={() => void handleExtractUnlinked()}
                  className={`px-3 py-1.5 text-[10px] font-bold uppercase disabled:opacity-50 ${t.secondaryBtn} flex items-center gap-1.5`}
                  title="Run deterministic Local Python extraction (0 AI quota) on unlinked downloaded PDFs"
                >
                  <HardDrive size={11} /> Local Python Extract ({unlinkedCount})
                </button>
              )}

              {isBatchActive ? (
                <button
                  type="button"
                  disabled={controlPending !== null}
                  onClick={() => void handleBatchControl('stop')}
                  className="px-3 py-1.5 text-[10px] font-bold uppercase rounded-[var(--r-btn)] bg-rose-600 text-white hover:bg-rose-700 flex items-center gap-1.5"
                >
                  <Square size={11} /> Stop AI ({tier3Status?.processed || 0}/{tier3Status?.total || '…'})
                </button>
              ) : (
                <button
                  type="button"
                  disabled={tier3Triggering || needsRecoveryCount === 0}
                  onClick={() => void handleRunTier3({ target: 'partial_first', limit: batchLimit })}
                  className={`px-3 py-1.5 text-[10px] font-bold uppercase disabled:opacity-50 ${t.secondaryBtn} flex items-center gap-1.5`}
                  title="Run Tier-3 AI recovery directly on needs_review filings"
                >
                  <Sparkles size={11} /> AI Recover ({batchLimit})
                </button>
              )}

              <JobStatusPill job={ops.jobsByKey['smart_recover_coverage']} />
              {ops.isJobBusy('smart_recover_coverage') ? (
                <button
                  type="button"
                  onClick={() => void ops.cancelJob('smart_recover_coverage')}
                  className="px-3 py-1.5 text-[10px] font-bold uppercase rounded-[var(--r-btn)] bg-rose-600 text-white hover:bg-rose-700 flex items-center gap-1.5"
                >
                  <Square size={11} /> Stop Smart Recover
                </button>
              ) : (
                <button
                  type="button"
                  disabled={needsRecoveryCount === 0}
                  onClick={() => void handleSmartRecover({ scope: 'coverage', label: 'Smart Recover (Python → AI)' })}
                  className={`px-3 py-1.5 text-[10px] font-bold uppercase disabled:opacity-50 ${t.primaryBtn} flex items-center gap-1.5`}
                  title="Runs fast Local Python first (0 API); falls back to AI only if needed."
                >
                  <Zap size={11} /> Smart Recover (Python → AI)
                </button>
              )}
            </div>
            <span className={`text-[10px] font-mono ${t.textMuted}`}>
              Runs fast Local Python first (0 API); falls back to AI only if needed.
            </span>
          </div>
        </div>

        {/* Inline feedback directly inside the Quick Action Bar */}
        {(cardFeedback['extract_unlinked'] || cardFeedback['tier3_batch'] || cardFeedback['smart_recover_coverage']) && (
          <div className="flex flex-wrap gap-2">
            {cardFeedback['smart_recover_coverage'] && (
              <InlineActionFeedback
                variant="card"
                item={cardFeedback['smart_recover_coverage']}
                onDismiss={cardFeedback['smart_recover_coverage']?.state === 'running' ? undefined : () => clearFb(setCardFeedback, 'smart_recover_coverage')}
                className="flex-1 min-w-[260px]"
              />
            )}
            {cardFeedback['extract_unlinked'] && (
              <InlineActionFeedback
                variant="card"
                item={cardFeedback['extract_unlinked']}
                onDismiss={cardFeedback['extract_unlinked']?.state === 'running' ? undefined : () => clearFb(setCardFeedback, 'extract_unlinked')}
                className="flex-1 min-w-[260px]"
              />
            )}
            {cardFeedback['tier3_batch'] && (
              <InlineActionFeedback
                variant="card"
                item={cardFeedback['tier3_batch']}
                onDismiss={cardFeedback['tier3_batch']?.state === 'running' ? undefined : () => clearFb(setCardFeedback, 'tier3_batch')}
                className="flex-1 min-w-[260px]"
              />
            )}
          </div>
        )}
      </div>

      {/* 3A. PRIMARY SCREEN — Company Coverage Table with Inline Row Feedback */}
      {activeSubTab === 'companies' && (
        <div className={`${t.card} overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2.5`}>
            <div className="flex flex-wrap items-center gap-2">
              <CompanySearchInput
                mode="filter"
                value={search}
                onChange={setSearch}
                onSelect={(sym) => setSearch(sym)}
                placeholder="Search symbol or company..."
                className="w-52"
                inputClassName={`${t.input} py-1.5`}
              />
              <select
                value={sectorFilter}
                onChange={(e) => setSectorFilter(e.target.value)}
                className={`${t.input} px-2 py-1.5 text-[11px] font-mono`}
              >
                <option value="all">All Sectors</option>
                {sectorOptions.map((sec) => (
                  <option key={sec} value={sec}>{sec}</option>
                ))}
              </select>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as any)}
                className={`${t.input} px-2 py-1.5 text-[11px] font-mono`}
              >
                <option value="default">Sort: SL20 &amp; Mkt Cap</option>
                <option value="coverage_asc">Sort: Lowest Coverage</option>
                <option value="review_desc">Sort: Most Needs Review</option>
                <option value="symbol_asc">Sort: Symbol A–Z</option>
              </select>
            </div>
            <div className="flex flex-wrap gap-1">
              {(
                [
                  { id: 'all', label: 'All' },
                  { id: 'missing', label: `Missing (${missingCompaniesCount})` },
                  { id: 'review', label: 'Needs Review' },
                  { id: 'complete', label: 'Complete' },
                  { id: 'spsl20', label: 'SL20' },
                  { id: 'eligible', label: 'Eligible' },
                  { id: 'technical', label: 'Tech Only' },
                ] as const
              ).map((f) => (
                <button
                  type="button"
                  key={f.id}
                  onClick={() => setFilterMode(f.id)}
                  className={`px-2 py-1 text-[10px] font-bold uppercase border rounded-[var(--r-btn)] ${
                    filterMode === f.id ? t.tabActive : t.tabInactive
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="px-3 py-2 flex items-center justify-between gap-2 text-[10px] font-mono border-b border-[var(--border-subtle)]">
            <span className={t.textMuted}>
              Showing <strong className={t.textHeading}>{Math.min(coverageRows.length, covExpanded ? coverageRows.length : 250)}</strong> of <strong className={t.textHeading}>{coverageRows.length}</strong> companies
            </span>
            <button
              type="button"
              onClick={() => setCovExpanded((v) => !v)}
              className={`px-2 py-0.5 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
            >
              {covExpanded ? 'Scroll Box' : 'Expand Full List'}
            </button>
          </div>

          <div className={`overflow-x-auto ${covExpanded ? '' : 'max-h-[580px] overflow-y-auto overscroll-contain'} rounded-b-lg`}>
            <table className="w-full text-left tabular-nums">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-muted)] border-b border-[var(--border-subtle)] sticky top-0 z-10 text-[10px] uppercase font-bold">
                <tr>
                  <th className="px-3 py-2">Company</th>
                  <th className="px-3 py-2">Sector</th>
                  <th className="px-3 py-2 text-center">Filings</th>
                  <th className="px-3 py-2 text-center">Coverage</th>
                  <th className="px-3 py-2 text-center">TTM / Status</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
                {coverageRows.slice(0, 250).map((row) => {
                  const covPct = rowCoveragePct(row);
                  const totalRep = row.annual_reports_saved + row.quarterly_reports_saved;
                  const fb = rowFeedback[row.symbol];
                  const isRowRunning = fb?.state === 'running';
                  return (
                    <Fragment key={row.symbol}>
                      <tr className={t.tableRowHover}>
                        <td className="px-3 py-2 min-w-[200px]">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'} whitespace-nowrap`}>
                              {row.symbol}
                            </span>
                            {row.is_sp_sl20 && <StatusBadge variant="blue" className="text-[9px]">SL20</StatusBadge>}
                          </div>
                          <div className={`text-[10px] ${t.textMuted} truncate max-w-[220px]`}>{row.name}</div>
                        </td>
                        <td className={`px-3 py-2 text-[11px] ${t.textMuted} max-w-[140px] truncate`}>{row.sector}</td>
                        <td className={`px-3 py-2 text-center text-[11px] whitespace-nowrap ${t.textPrimary}`}>
                          <strong>{row.annual_reports_saved}</strong>A · <strong>{row.quarterly_reports_saved}</strong>Q
                        </td>
                        <td className="px-3 py-2 text-center min-w-[96px]">
                          <div className="flex flex-col items-center gap-0.5">
                            <span className={`text-[10px] font-bold ${totalRep === 0 ? (t.isDark ? 'text-rose-400' : 'text-rose-700') : covPct >= 90 ? (t.isDark ? 'text-emerald-400' : 'text-emerald-700') : t.textPrimary}`}>
                              {totalRep === 0 ? 'Missing' : `${covPct}%`}
                            </span>
                            <div className={`w-14 h-1 rounded-full overflow-hidden ${t.isDark ? 'bg-slate-800' : 'bg-slate-200'}`}>
                              <div
                                className={`h-full ${totalRep === 0 ? 'bg-rose-500' : covPct >= 80 ? 'bg-emerald-500' : 'bg-amber-500'}`}
                                style={{ width: `${totalRep === 0 ? 0 : covPct}%` }}
                              />
                            </div>
                          </div>
                        </td>
                        <td className="px-3 py-2 text-center whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <StatusBadge variant={row.ttm_available ? 'emerald' : 'slate'} className="text-[9px]">
                              {row.ttm_available ? 'TTM' : 'No TTM'}
                            </StatusBadge>
                            {row.needs_review_count > 0 && (
                              <StatusBadge variant="rose" className="text-[9px]">
                                {row.needs_review_count} review
                              </StatusBadge>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            {row.needs_review_count > 0 && (
                              <button
                                type="button"
                                disabled={isRowRunning || ops.isJobBusy(`smart_recover:${row.symbol}`)}
                                onClick={() => void handleSmartRecover({ scope: 'coverage', symbols: [row.symbol], label: `Smart Recover ${row.symbol}` })}
                                className={`px-2 py-1 text-[9.5px] font-bold uppercase ${t.primaryBtn} disabled:opacity-50 inline-flex items-center gap-1`}
                                title="Run Local Python first (0 API); fall back to AI only if still unresolved"
                              >
                                {isRowRunning && fb.action?.includes('Python') ? <Loader2 size={10} className="animate-spin" /> : null}
                                Smart Recover
                              </button>
                            )}
                            {row.needs_review_count > 0 && (
                              <button
                                type="button"
                                disabled={isRowRunning || isBatchActive}
                                onClick={() => void handleRunTier3({ target: 'symbol', symbol: row.symbol, limit: 10 })}
                                className={`px-2 py-1 text-[9.5px] font-bold uppercase ${t.secondaryBtn} disabled:opacity-50 inline-flex items-center gap-1`}
                                title="AI recover needs_review filings for this company"
                              >
                                {isRowRunning && fb.action?.includes('AI') ? <Loader2 size={10} className="animate-spin" /> : null}
                                AI Recover
                              </button>
                            )}
                            {totalRep > 0 && (
                              <button
                                type="button"
                                disabled={isRowRunning}
                                onClick={() => void handleReextractSymbol(row.symbol)}
                                className={`px-2 py-1 text-[9.5px] font-bold uppercase ${t.secondaryBtn} disabled:opacity-50 inline-flex items-center gap-1`}
                                title="Re-extract local PDFs with Python (0 API)"
                              >
                                {isRowRunning && fb.action?.includes('Re-extract') ? <Loader2 size={10} className="animate-spin" /> : null}
                                Re-Extract PDF
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={isRowRunning}
                              onClick={() => void handleDownloadSymbolInline(row.symbol)}
                              className={`px-2 py-1 text-[9.5px] font-bold uppercase ${t.secondaryBtn} disabled:opacity-50 inline-flex items-center gap-1`}
                              title="Fetch & extract latest CSE filing directly in this row"
                            >
                              {isRowRunning && fb.action?.includes('Download') ? <Loader2 size={10} className="animate-spin" /> : null}
                              Download PDF
                            </button>
                            <button
                              type="button"
                              onClick={() => onOpenExplorer(row.symbol)}
                              aria-label={`Open ${row.symbol} in Explorer`}
                              className={`px-1.5 py-1 text-[9.5px] ${t.secondaryBtn} inline-flex items-center`}
                              title="Open in Company Explorer"
                            >
                              <ExternalLink size={10} />
                            </button>
                          </div>
                        </td>
                      </tr>
                      {fb && (
                        <tr className={t.isDark ? 'bg-white/[0.02]' : 'bg-slate-50/70'}>
                          <td colSpan={6} className="px-3 py-1.5">
                            <InlineActionFeedback
                              item={fb}
                              onDismiss={fb.state === 'running' ? undefined : () => clearFb(setRowFeedback, row.symbol)}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
                {!loading && coverageRows.length === 0 && (
                  <tr>
                    <td colSpan={6} className={`px-4 py-8 text-center ${t.textMuted} text-[11px] uppercase`}>
                      No matching companies
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 3B. Verification Queue (Smart Retry + AI Retry + Bounded Scroll Container) */}
      {activeSubTab === 'verification' && (
        <div className={`${t.card} overflow-hidden`}>
          <div className={`p-3 ${t.cardHeader} space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5 items-center">
                {(
                  [
                    { id: 'partial' as const, label: `Partial (${verSummary?.partial.count ?? 0})` },
                    { id: 'unverified' as const, label: `Failed (${verSummary?.unverified.count ?? 0})` },
                    { id: 'complete' as const, label: `Verified (${verSummary?.complete.count ?? 0})` },
                  ]
                ).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => setVerBucket(b.id)}
                    className={`px-2.5 py-1 text-[10px] font-bold uppercase border rounded-[var(--r-btn)] ${
                      verBucket === b.id ? t.tabActive : t.tabInactive
                    }`}
                  >
                    {b.label}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={ops.isJobBusy('reevaluate_queue')}
                  onClick={() => void handleReevaluateQueue()}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase disabled:opacity-50`}
                  title="Re-evaluate needs_review rows with updated SLFRS rules (0 API)"
                >
                  {ops.isJobBusy('reevaluate_queue') ? 'Re-evaluating…' : 'Re-evaluate (0 API)'}
                </button>
                <button
                  type="button"
                  disabled={tier3Triggering || isBatchActive || needsRecoveryCount === 0}
                  onClick={() => void handleRunTier3({ target: verBucket === 'unverified' ? 'unverified_only' : 'partial_first', limit: batchLimit })}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase disabled:opacity-50`}
                  title="Run AI Recovery directly on this queue"
                >
                  AI Recover Batch
                </button>
                <JobStatusPill job={ops.jobsByKey['smart_recover_verification']} />
                {ops.isJobBusy('smart_recover_verification') ? (
                  <button
                    type="button"
                    onClick={() => void ops.cancelJob('smart_recover_verification')}
                    className="px-2.5 py-1 bg-rose-600 text-white rounded-[var(--r-btn)] text-[10px] font-bold uppercase flex items-center gap-1"
                  >
                    <Square size={10} /> Stop
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={verReports.length === 0 && verBucket !== 'complete'}
                    onClick={() => void handleSmartRecover({ scope: 'verification', label: 'Smart Retry Batch (Python → AI)' })}
                    className={`px-3 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase disabled:opacity-50 inline-flex items-center gap-1`}
                    title="Runs Local Python first (0 API); escalates to AI Retry only if still failing verification"
                  >
                    <Zap size={10} /> Smart Retry (Python → AI)
                  </button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
              <div className="flex flex-wrap gap-2 items-center">
                <CompanySearchInput
                  mode="filter"
                  value={verSearch}
                  onChange={setVerSearch}
                  onSelect={(sym) => setVerSearch(sym)}
                  onSubmit={() => void fetchVerReports()}
                  placeholder="Search symbol/year..."
                  className="w-44"
                  inputClassName={`${t.input} py-1`}
                />
                <select value={verErrorCode} onChange={(e) => setVerErrorCode(e.target.value)} className={`${t.input} px-2 py-1`}>
                  <option value="">All Error Codes</option>
                  <option value="alias_not_found">alias_not_found</option>
                  <option value="statement_not_found">statement_not_found</option>
                  <option value="comparative_mismatch">comparative_mismatch</option>
                  <option value="eps_consistency_mismatch">eps_consistency_mismatch</option>
                  <option value="period_column_ambiguous">period_column_ambiguous</option>
                  <option value="unit_mismatch">unit_mismatch</option>
                </select>
                <button type="button" onClick={() => void fetchVerReports()} className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}>
                  Filter
                </button>
              </div>
              <div className="flex items-center gap-2 text-[10px]">
                <span className={t.textMuted}>
                  Showing <strong className={t.textHeading}>{verReports.length}</strong> of <strong className={t.textHeading}>{verTotal}</strong> items
                </span>
                <button
                  type="button"
                  onClick={() => setVerExpanded((v) => !v)}
                  className={`px-2 py-0.5 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
                >
                  {verExpanded ? 'Scroll Box' : 'Expand Full List'}
                </button>
              </div>
            </div>

            {(cardFeedback['smart_recover_verification'] || cardFeedback['reevaluate_queue']) && (
              <div className="flex flex-wrap gap-2">
                {cardFeedback['smart_recover_verification'] && (
                  <InlineActionFeedback
                    variant="card"
                    item={cardFeedback['smart_recover_verification']}
                    onDismiss={cardFeedback['smart_recover_verification']?.state === 'running' ? undefined : () => clearFb(setCardFeedback, 'smart_recover_verification')}
                    className="flex-1 min-w-[260px]"
                  />
                )}
                {cardFeedback['reevaluate_queue'] && (
                  <InlineActionFeedback
                    variant="card"
                    item={cardFeedback['reevaluate_queue']}
                    onDismiss={cardFeedback['reevaluate_queue']?.state === 'running' ? undefined : () => clearFb(setCardFeedback, 'reevaluate_queue')}
                    className="flex-1 min-w-[260px]"
                  />
                )}
              </div>
            )}
          </div>

          <div className={`overflow-x-auto ${verExpanded ? '' : 'max-h-[560px] overflow-y-auto overscroll-contain'} rounded-b-lg`}>
            <table className="w-full text-left text-xs font-mono tabular-nums">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-muted)] border-b border-[var(--border-subtle)] sticky top-0 z-10 text-[10px] uppercase">
                <tr>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2">Period</th>
                  <th className="px-3 py-2">Core Fields</th>
                  <th className="px-3 py-2">Method</th>
                  <th className="px-3 py-2">Issue / Reason</th>
                  <th className="px-3 py-2 text-right">Action ({verTotal})</th>
                </tr>
              </thead>
              <tbody className={`divide-y ${t.divider}`}>
                {verReports.map((vr) => {
                  const fb = verFeedback[vr.id];
                  const running = fb?.state === 'running' || ops.isJobBusy(`tier3_single:${vr.id}`);
                  return (
                    <Fragment key={vr.id}>
                      <tr className={t.tableRowHover}>
                        <td className={`px-3 py-2 font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>{vr.symbol}</td>
                        <td className={`px-3 py-2 ${t.textPrimary}`}>{vr.fiscal_year} {vr.period} ({vr.level})</td>
                        <td className="px-3 py-2">
                          <StatusBadge variant={vr.core_fields_count >= 6 ? 'emerald' : 'amber'}>
                            {vr.core_fields_count}/8
                          </StatusBadge>
                        </td>
                        <td className={`px-3 py-2 ${t.textSecondary}`}>{vr.extraction_method}</td>
                        <td className={`px-3 py-2 text-[10px] ${t.textMuted} max-w-md truncate`} title={[...vr.error_codes, vr.ai_gate_reason].filter(Boolean).join(' | ')}>
                          {vr.error_codes.length > 0 ? vr.error_codes.join(', ') : (vr.ai_gate_reason || 'OK')}
                        </td>
                        <td className="px-3 py-2 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            {vr.bucket !== 'complete' && (
                              <button
                                type="button"
                                onClick={() => void handleSmartRecover({ scope: 'verification', reportIds: [vr.id], label: `Smart Retry ${vr.symbol}` })}
                                disabled={running || ops.isJobBusy(`smart_retry:${vr.id}`)}
                                className={`px-2 py-1 ${t.primaryBtn} text-[10px] font-bold uppercase disabled:opacity-50 inline-flex items-center gap-1`}
                                title="Runs Local Python first (0 API); falls back to AI Retry only if needed"
                              >
                                {ops.isJobBusy(`smart_retry:${vr.id}`) ? <Loader2 size={10} className="animate-spin" /> : null}
                                Smart Retry
                              </button>
                            )}
                            {vr.bucket !== 'complete' && (
                              <button
                                type="button"
                                onClick={() => void handleRetrySingle(vr.id, `${vr.symbol} ${vr.fiscal_year} ${vr.period}`)}
                                disabled={running || ops.isJobBusy(`smart_retry:${vr.id}`)}
                                className={`px-2 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase disabled:opacity-50 inline-flex items-center gap-1`}
                              >
                                {running && !ops.isJobBusy(`smart_retry:${vr.id}`) ? <Loader2 size={10} className="animate-spin" /> : null}
                                {running && !ops.isJobBusy(`smart_retry:${vr.id}`) ? 'Retrying…' : 'AI Retry'}
                              </button>
                            )}
                            <button type="button" onClick={() => onOpenExplorer(vr.symbol)} className={`px-2 py-1 ${t.secondaryBtn} text-[10px] uppercase`}>
                              Open
                            </button>
                          </div>
                        </td>
                      </tr>
                      {fb && (
                        <tr className={t.isDark ? 'bg-white/[0.02]' : 'bg-slate-50/70'}>
                          <td colSpan={6} className="px-3 py-1.5">
                            <InlineActionFeedback
                              item={fb}
                              onDismiss={fb.state === 'running' ? undefined : () => clearFb(setVerFeedback, vr.id)}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
                {verReports.length === 0 && (
                  <tr>
                    <td colSpan={6} className={`px-3 py-6 text-center text-[11px] ${t.textMuted}`}>
                      No reports match this filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 3C. Quality Audit Tab */}
      {activeSubTab === 'quality_audit' && (
        <DataQualityAuditPanel onInspectSymbol={onOpenExplorer} />
      )}

      {/* 4. SINGLE COLLAPSIBLE ADVANCED / BULK EXTRA HANDLING DRAWER (Collapsed by default; 0 features removed!) */}
      <AuditDrawer
        title="Advanced / Bulk Extra Handling"
        countLabel={`${apiKeys.length} key(s) · ${errorTotalUnresolved} error(s)`}
        defaultOpen={false}
        rightMeta="Bulk AI queue, API key pool, routing settings, reconciliation & error log"
      >
        <div className="space-y-4">
          {/* Reconciliation & 3-Tier Breakdown */}
          {verSummary && (
            <div className={`${t.subCard} p-3 space-y-2.5`}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
                <span className={`font-bold uppercase ${t.textHeading}`}>
                  3-Tier Breakdown ({verSummary.total_reports.toLocaleString()} unique periods)
                </span>
                <span className={t.textMuted}>
                  {verSummary.goal_80_remaining > 0 ? `${verSummary.goal_80_remaining} more for 80% target` : '80%+ achieved'}
                </span>
              </div>
              <div className={`h-2 w-full ${t.isDark ? 'bg-slate-800' : 'bg-slate-200'} overflow-hidden flex rounded-full`}>
                <div className="bg-emerald-500 h-full" style={{ width: `${verSummary.complete.pct}%` }} />
                <div className="bg-amber-400 h-full" style={{ width: `${verSummary.partial.pct}%` }} />
                <div className="bg-rose-500 h-full" style={{ width: `${verSummary.unverified.pct}%` }} />
              </div>
              {recon && (
                <div className={`flex flex-wrap gap-x-4 gap-y-1 text-[10px] font-mono ${t.textMuted} tabular-nums`}>
                  <span>Disk PDFs: <strong className={t.textHeading}>{recon.disk_pdfs.toLocaleString()}</strong></span>
                  <span>Tracked: <strong className={t.textHeading}>{recon.tracked_downloaded_files.toLocaleString()}</strong></span>
                  <span>Linked Reports: <strong className={t.textHeading}>{recon.linked_reports.toLocaleString()}</strong></span>
                  <span>Unlinked on Disk: <strong className={t.textHeading}>{recon.unlinked_pdfs.toLocaleString()}</strong></span>
                  <span>Dual-Class Siblings: <strong className={t.textHeading}>{recon.dual_class_sibling_rows.toLocaleString()}</strong></span>
                  {(recon.failed_download_items ?? 0) > 0 && <span>Failed DL Items: <strong>{recon.failed_download_items}</strong></span>}
                </div>
              )}
            </div>
          )}

          {/* Custom Bulk AI Recovery Controls */}
          <div className={`${t.subCard} p-3 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`text-[11px] font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-1.5`}>
                <Sparkles size={13} className="text-blue-500" />
                Bulk AI Recovery Queue Controls
                <InfoHint term="target queue" customText="Choose queue priority, batch size, retry behavior, and auto-recompute before launching a batch." />
              </div>
              <StatusBadge variant={tier3Status?.state === 'running' ? 'blue' : tier3Status?.state === 'paused' || tier3Status?.state === 'waiting_cooldown' ? 'amber' : 'slate'}>
                {tier3Status?.state || 'idle'}
              </StatusBadge>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-end text-xs font-mono">
              <div className="lg:col-span-2">
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Target Queue</label>
                <select value={batchTarget} onChange={(e) => setBatchTarget(e.target.value as any)} className={`w-full ${t.input} px-2 py-1.5`}>
                  <option value="partial_first">Partially Verified First</option>
                  <option value="newest_stale_first">Newest &amp; Stale First</option>
                  <option value="unverified_only">Unverified PDFs Only</option>
                  <option value="all_needs_review">All Needs Review</option>
                  <option value="symbol">Single Symbol</option>
                </select>
              </div>
              {batchTarget === 'symbol' ? (
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Symbol</label>
                  <input type="text" value={batchSymbol} onChange={(e) => setBatchSymbol(e.target.value)} placeholder="e.g. CINS.X0000" className={`w-full ${t.input} px-2 py-1.5`} />
                </div>
              ) : (
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Batch Size</label>
                  <select value={batchLimit} onChange={(e) => setBatchLimit(Number(e.target.value))} className={`w-full ${t.input} px-2 py-1.5`}>
                    <option value={25}>25 PDFs</option>
                    <option value={50}>50 PDFs</option>
                    <option value={100}>100 PDFs</option>
                    <option value={250}>250 PDFs</option>
                    <option value={1500}>All Remaining</option>
                  </select>
                </div>
              )}
              <div className={`flex flex-col gap-1 text-[10px] font-bold uppercase ${t.textSecondary}`}>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={batchRetryFailed} onChange={(e) => setBatchRetryFailed(e.target.checked)} className="accent-blue-600" />
                  Retry Failed
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={batchAutoRecompute} onChange={(e) => setBatchAutoRecompute(e.target.checked)} className="accent-blue-600" />
                  Auto-Recompute
                </label>
              </div>
              <div className="lg:col-span-2 flex flex-wrap gap-2">
                {!isBatchActive ? (
                  <button type="button" onClick={() => void handleRunTier3()} disabled={tier3Triggering} className={`flex-1 px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase disabled:opacity-50 flex items-center justify-center gap-1.5`}>
                    <Play size={12} /> {tier3Triggering ? 'Starting…' : 'Start Custom Batch'}
                  </button>
                ) : (
                  <>
                    {tier3Status.paused ? (
                      <button type="button" onClick={() => void handleBatchControl('resume')} disabled={controlPending !== null} className={`flex-1 px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center justify-center gap-1`}>
                        <Play size={12} /> Resume
                      </button>
                    ) : (
                      <button type="button" onClick={() => void handleBatchControl('pause')} disabled={controlPending !== null} className={`flex-1 px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center justify-center gap-1`}>
                        <Pause size={12} /> Pause
                      </button>
                    )}
                    <button type="button" onClick={() => void handleBatchControl('stop')} disabled={controlPending !== null} className="flex-1 px-3 py-1.5 bg-rose-600 text-white text-[10px] font-bold uppercase rounded-[var(--r-btn)] hover:bg-rose-700 flex items-center justify-center gap-1">
                      <Square size={12} /> Stop
                    </button>
                  </>
                )}
              </div>
            </div>
            {tier3Status?.pause_reason && (
              <div className={`${getBadgeClass('amber', t.isDark)} rounded-lg px-2.5 py-1.5 text-[10px] font-mono`}>
                <strong>Paused:</strong> {tier3Status.pause_reason}
              </div>
            )}
            {tier3Status && (isBatchActive || tier3Status.processed > 0) && (
              <div className={`text-[10px] font-mono ${t.textMuted} flex flex-wrap gap-3 tabular-nums`}>
                <span>Progress: <strong className={t.textHeading}>{tier3Status.processed}/{tier3Status.total || tier3Status.limit}</strong></span>
                <span>Verified: <strong className={t.isDark ? 'text-emerald-400' : 'text-emerald-700'}>{tier3Status.upgraded}</strong></span>
                <span>Gate-Rej: <strong>{tier3Status.gate_rejected ?? tier3Status.rejected}</strong></span>
                <span>Errors: <strong>{tier3Status.errors}</strong></span>
                <span>Speed: <strong>{Number(tier3Status.pdfs_per_min ?? 0).toFixed(1)}/min</strong></span>
                <span>Elapsed: <strong>{formatDuration(tier3Status.elapsed_seconds)}</strong></span>
              </div>
            )}
            {Array.isArray(tier3Status?.recent_events) && tier3Status.recent_events.length > 0 && (
              <div className="space-y-1">
                <div className="flex justify-end">
                  <button type="button" onClick={() => void handleCopyTier3Events()} className={`px-2 py-0.5 text-[9px] font-bold uppercase inline-flex items-center gap-1 ${t.secondaryBtn}`}>
                    <Copy size={10} /> {copiedTier3Logs ? 'Copied' : 'Copy Log'}
                  </button>
                </div>
                <div className="bg-slate-950 text-slate-100 border border-slate-800 p-2 rounded-lg max-h-36 overflow-y-auto text-[10px] font-mono space-y-1">
                  {tier3Status.recent_events.slice(0, 25).map((ev: any, idx: number) => (
                    <div key={idx} className="flex flex-wrap justify-between gap-2 border-b border-slate-800/80 pb-0.5">
                      <span>
                        <strong className={ev.outcome === 'auto_verified' ? 'text-emerald-400' : ev.outcome === 'gate_rejected' ? 'text-amber-400' : 'text-rose-400'}>[{ev.outcome}]</strong>{' '}
                        {ev.symbol} {ev.period} ({ev.key_label})
                      </span>
                      <span className="text-slate-400 truncate max-w-md">{ev.detail}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* API Key Pool */}
          <div className={`${t.subCard} p-3 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`text-[11px] font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-1.5`}>
                <Key size={13} className="text-blue-500" /> AI Provider &amp; Multi-Key Pool
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <JobStatusPill job={ops.jobsByKey['verify_all_keys']} />
                {apiKeys.length > 0 && (
                  <button type="button" onClick={() => void handleBulkVerifyKeys(false)} disabled={ops.isJobBusy('verify_all_keys')} className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center gap-1 disabled:opacity-50`}>
                    <RefreshCw size={11} className={ops.isJobBusy('verify_all_keys') ? 'animate-spin' : ''} />
                    Verify All Keys
                  </button>
                )}
                {apiKeys.some((k) => !k.enabled || k.last_status !== 'ready') && (
                  <button type="button" onClick={() => void handleBulkVerifyKeys(true)} disabled={ops.isJobBusy('verify_all_keys')} className={`px-2.5 py-1 ${getBadgeClass('amber', t.isDark)} text-[10px] font-bold uppercase rounded-[var(--r-btn)] flex items-center gap-1 disabled:opacity-50`}>
                    <Zap size={11} /> Re-check Exhausted
                  </button>
                )}
                {apiKeys.some((k) => !k.enabled && k.last_status !== 'quota_exhausted') && (
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm('Remove all manually disabled / broken keys?')) return;
                      try {
                        const res = await fetch('/api/ai/keys/cleanup-disabled', { method: 'DELETE' });
                        const d = await res.json();
                        if (!res.ok) throw new Error(d.error || 'Cleanup failed');
                        setFb(setCardFeedback, 'verify_all_keys', { state: 'no_change', summary: `Removed ${d.deleted ?? 0} disabled key(s)`, updatedAt: Date.now() });
                        void fetchAiCenterData();
                      } catch (err: any) {
                        setFb(setCardFeedback, 'verify_all_keys', { state: 'error', summary: err.message || 'Cleanup failed', updatedAt: Date.now() });
                      }
                    }}
                    className={`px-2 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                  >
                    Cleanup Disabled
                  </button>
                )}
              </div>
            </div>

            {cardFeedback['verify_all_keys'] && (
              <InlineActionFeedback variant="card" item={cardFeedback['verify_all_keys']} onDismiss={() => clearFb(setCardFeedback, 'verify_all_keys')} />
            )}

            <form onSubmit={handleAddKey} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2 items-end text-xs font-mono">
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Provider</label>
                <select
                  value={newProvider}
                  onChange={(e) => {
                    const p = e.target.value as AiProvider;
                    setProviderManual(true);
                    setNewProvider(p);
                    setNewModel(MODEL_PRESETS[p][0]);
                    setUseCustomAddModel(false);
                    if (!labelEdited) setNewLabel(nextSequentialLabel(p, apiKeys));
                  }}
                  className={`w-full ${t.input} px-2 py-1.5`}
                >
                  <option value="gemini">Google Gemini (Free)</option>
                  <option value="openrouter">OpenRouter (:free)</option>
                  <option value="groq">Groq (Free Fast)</option>
                  <option value="cerebras">Cerebras (Free)</option>
                  <option value="mistral">Mistral (Free)</option>
                  <option value="sambanova">SambaNova (Free)</option>
                </select>
              </div>
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Label</label>
                <input type="text" value={newLabel} onChange={(e) => { setLabelEdited(true); setNewLabel(e.target.value); }} placeholder={nextSequentialLabel(newProvider, apiKeys)} className={`w-full ${t.input} px-2 py-1.5`} />
              </div>
              <div className="lg:col-span-2">
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>API Key</label>
                <input
                  type="password"
                  value={newKey}
                  onChange={(e) => {
                    const val = e.target.value;
                    setNewKey(val);
                    if (!providerManual) {
                      const detected = detectProviderFromKey(val);
                      if (detected && detected !== newProvider) {
                        setNewProvider(detected);
                        setNewModel(MODEL_PRESETS[detected][0]);
                        setUseCustomAddModel(false);
                        if (!labelEdited) setNewLabel(nextSequentialLabel(detected, apiKeys));
                      } else if (!labelEdited && !newLabel) {
                        setNewLabel(nextSequentialLabel(newProvider, apiKeys));
                      }
                    }
                  }}
                  placeholder="Paste API key..."
                  className={`w-full ${t.input} px-2 py-1.5`}
                />
              </div>
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Model</label>
                {useCustomAddModel ? (
                  <div className="flex gap-1">
                    <input type="text" value={newModel} onChange={(e) => setNewModel(e.target.value)} placeholder="Custom ID" className={`w-full ${t.input} px-2 py-1.5`} />
                    <button type="button" onClick={() => { setUseCustomAddModel(false); setNewModel(MODEL_PRESETS[newProvider][0]); }} className={`px-2 py-1 ${t.secondaryBtn} text-[10px]`}>List</button>
                  </div>
                ) : (
                  <select
                    value={MODEL_PRESETS[newProvider].includes(newModel) ? newModel : '__custom__'}
                    onChange={(e) => {
                      if (e.target.value === '__custom__') { setUseCustomAddModel(true); setNewModel(''); }
                      else setNewModel(e.target.value);
                    }}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  >
                    {MODEL_PRESETS[newProvider].map((m) => <option key={m} value={m}>{m}</option>)}
                    <option value="__custom__">+ Custom model ID...</option>
                  </select>
                )}
              </div>
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Priority</label>
                <input type="number" min={1} max={10} value={newPriority} onChange={(e) => setNewPriority(Number(e.target.value))} className={`w-full ${t.input} px-2 py-1.5`} />
              </div>
              <button type="submit" className={`px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center justify-center gap-1`}>
                <Plus size={12} /> Add Key
              </button>
            </form>
            {cardFeedback['add_key'] && (
              <InlineActionFeedback item={cardFeedback['add_key']} onDismiss={() => clearFb(setCardFeedback, 'add_key')} />
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono tabular-nums">
                <thead className={`${t.tableHeader} text-[10px] uppercase`}>
                  <tr>
                    <th className="px-2 py-1.5">Provider</th>
                    <th className="px-2 py-1.5">Label</th>
                    <th className="px-2 py-1.5">Model</th>
                    <th className="px-2 py-1.5">Usage</th>
                    <th className="px-2 py-1.5">Status</th>
                    <th className="px-2 py-1.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {apiKeys.length === 0 ? (
                    <tr><td colSpan={6} className={`px-3 py-4 text-center ${t.textMuted}`}>No API keys configured.</td></tr>
                  ) : (
                    apiKeys.map((k) => {
                      const limit = k.limit_requests_header ?? k.daily_request_limit;
                      const used = k.remaining_requests_header != null && limit > 0 ? Math.max(0, limit - k.remaining_requests_header) : k.requests_today;
                      const kf = keyFeedback[k.id];
                      return (
                        <Fragment key={k.id}>
                          <tr className={t.tableRowHover}>
                            <td className={`px-2 py-1.5 uppercase font-bold ${t.textPrimary}`}>{k.provider}</td>
                            <td className={`px-2 py-1.5 ${t.textPrimary}`}>{k.label} <span className={t.textMuted}>{k.masked_key}</span></td>
                            <td className="px-2 py-1.5 text-[11px]">
                              {editingCustomModelKeyId === k.id ? (
                                <div className="flex items-center gap-1">
                                  <input type="text" value={customModelDraft} onChange={(e) => setCustomModelDraft(e.target.value)} className={`${t.input} px-1.5 py-0.5 text-[10px] w-40`} />
                                  <button type="button" onClick={() => void handleChangeKeyModel(k.id, customModelDraft)} className={`px-1.5 py-0.5 ${t.primaryBtn} text-[9px]`}>Save</button>
                                  <button type="button" onClick={() => setEditingCustomModelKeyId(null)} className={`px-1.5 py-0.5 ${t.secondaryBtn} text-[9px]`}>Cancel</button>
                                </div>
                              ) : (
                                <div className="flex items-center gap-1">
                                  <select
                                    value={k.model}
                                    onChange={(e) => {
                                      if (e.target.value === '__custom__') { setEditingCustomModelKeyId(k.id); setCustomModelDraft(k.model); }
                                      else void handleChangeKeyModel(k.id, e.target.value);
                                    }}
                                    className={`${t.input} px-1.5 py-0.5 text-[10px] max-w-[180px]`}
                                  >
                                    {Array.from(new Set([k.model, ...(MODEL_PRESETS[k.provider] || []), ...(liveModelsByKey[k.id] || [])])).map((m) => (
                                      <option key={m} value={m}>{m}</option>
                                    ))}
                                    <option value="__custom__">+ Custom...</option>
                                  </select>
                                  <button type="button" onClick={() => void handleFetchKeyModels(k.id)} disabled={fetchingModelsKeyId === k.id} className={`px-1.5 py-0.5 ${t.secondaryBtn} text-[9px]`}>
                                    {fetchingModelsKeyId === k.id ? '…' : 'Fetch'}
                                  </button>
                                </div>
                              )}
                            </td>
                            <td className="px-2 py-1.5 text-[10px]">{used}/{limit}</td>
                            <td className="px-2 py-1.5">
                              <StatusBadge variant={k.last_status === 'quota_exhausted' ? 'red' : !k.enabled ? 'slate' : k.last_status === 'ready' ? 'emerald' : 'amber'}>
                                {k.last_status === 'quota_exhausted' ? 'QUOTA' : !k.enabled ? 'Off' : k.last_status}
                              </StatusBadge>
                            </td>
                            <td className="px-2 py-1.5 text-right whitespace-nowrap space-x-1">
                              <button type="button" onClick={() => void handleToggleKey(k)} className={`px-2 py-0.5 text-[10px] ${t.secondaryBtn}`}>{k.enabled ? 'Disable' : 'Enable'}</button>
                              <button type="button" onClick={() => void handleTestKey(k.id)} disabled={testingKeyId === k.id} className={`px-2 py-0.5 text-[10px] ${getBadgeClass('blue', t.isDark)} rounded-[var(--r-btn)] inline-flex items-center gap-1`}>
                                {testingKeyId === k.id ? <Loader2 size={10} className="animate-spin" /> : <Zap size={10} />}
                                Test
                              </button>
                              <button type="button" onClick={() => void handleDeleteKey(k.id, k.label)} aria-label={`Delete key ${k.label}`} className={`p-1 ${t.isDark ? 'text-rose-400' : 'text-red-600'} rounded inline-flex`}>
                                <Trash2 size={12} />
                              </button>
                            </td>
                          </tr>
                          {kf && (
                            <tr>
                              <td colSpan={6} className="px-2 py-1">
                                <InlineActionFeedback item={kf} onDismiss={kf.state === 'running' ? undefined : () => setKeyFeedback((prev) => { const n = { ...prev }; delete n[k.id]; return n; })} />
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {aiSettings && (
              <div className={`pt-3 border-t ${t.divider} space-y-2`}>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2 items-end text-xs font-mono">
                  <div>
                    <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Rotation</label>
                    <select value={aiSettings.rotation_mode} onChange={(e) => setAiSettings({ ...aiSettings, rotation_mode: e.target.value as any })} className={`w-full ${t.input} px-2 py-1.5`}>
                      <option value="exhaust_first">Exhaust-First</option>
                      <option value="round_robin">Round-Robin</option>
                    </select>
                  </div>
                  <div>
                    <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Order</label>
                    <select value={aiSettings.provider_order.join(',')} onChange={(e) => setAiSettings({ ...aiSettings, provider_order: e.target.value.split(',') })} className={`w-full ${t.input} px-2 py-1.5`}>
                      <option value="groq,gemini,openrouter">Groq → Gemini → OR</option>
                      <option value="gemini,groq,openrouter">Gemini → Groq → OR</option>
                      <option value="openrouter,groq,gemini">OR → Groq → Gemini</option>
                    </select>
                  </div>
                  <div>
                    <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Max Pages</label>
                    <select
                      value={aiSettings.max_pages <= 0 ? 'auto' : String(aiSettings.max_pages)}
                      onChange={(e) => {
                        const v = e.target.value;
                        if (v === 'auto') setAiSettings({ ...aiSettings, max_pages: 0, page_mode: 'auto' });
                        else setAiSettings({ ...aiSettings, max_pages: Number(v), page_mode: 'manual' });
                      }}
                      className={`w-full ${t.input} px-2 py-1.5`}
                    >
                      <option value="auto">Auto</option>
                      {[6, 8, 10, 12, 14, 16, 18, 20].map((n) => <option key={n} value={String(n)}>{n} pages</option>)}
                    </select>
                  </div>
                  <div>
                    <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Delay (s)</label>
                    <input type="number" min={0} max={5} step={0.5} value={aiSettings.request_delay_sec} onChange={(e) => setAiSettings({ ...aiSettings, request_delay_sec: Number(e.target.value) })} className={`w-full ${t.input} px-2 py-1.5`} />
                  </div>
                  <div>
                    <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Workers</label>
                    <input type="number" min={1} max={8} value={aiSettings.concurrency ?? 4} onChange={(e) => setAiSettings({ ...aiSettings, concurrency: Number(e.target.value) })} className={`w-full ${t.input} px-2 py-1.5`} />
                  </div>
                  <div className={`flex flex-col gap-1 text-[10px] font-bold uppercase ${t.textSecondary}`}>
                    <label className="flex items-center gap-1 cursor-pointer">
                      <input type="checkbox" checked={aiSettings.smart_vision_routing} onChange={(e) => setAiSettings({ ...aiSettings, smart_vision_routing: e.target.checked })} className="accent-blue-600" />
                      Smart Vision
                    </label>
                    <label className="flex items-center gap-1 cursor-pointer">
                      <input type="checkbox" checked={aiSettings.multimodal_enabled} onChange={(e) => setAiSettings({ ...aiSettings, multimodal_enabled: e.target.checked })} className="accent-blue-600" />
                      Multimodal
                    </label>
                  </div>
                  <button type="button" onClick={() => void handleSaveAiSettings()} disabled={savingAiCfg} className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}>
                    {savingAiCfg ? 'Saving…' : 'Save Settings'}
                  </button>
                </div>
                {cardFeedback['ai_settings'] && (
                  <InlineActionFeedback item={cardFeedback['ai_settings']} onDismiss={() => clearFb(setCardFeedback, 'ai_settings')} />
                )}
              </div>
            )}
          </div>

          {/* Persistent Error Log */}
          <AuditDrawer
            title="Persistent Pipeline Error Log"
            countLabel={`${errorTotalUnresolved} unresolved`}
            defaultOpen={false}
            rightMeta="API, gate, and quota failures"
          >
            <div className="space-y-2.5">
              <div className="flex flex-wrap gap-2 items-center justify-between text-[10px] font-mono">
                <div className="flex flex-wrap gap-2 items-center">
                  <label className={`flex items-center gap-1 cursor-pointer font-bold uppercase ${t.textSecondary}`}>
                    <input type="checkbox" checked={errUnresolvedOnly} onChange={(e) => setErrUnresolvedOnly(e.target.checked)} className="accent-blue-600" />
                    Unresolved Only
                  </label>
                  <select value={errSource} onChange={(e) => setErrSource(e.target.value)} className={`${t.input} px-1.5 py-1`}>
                    <option value="">All Sources</option>
                    <option value="tier3_backfill">tier3_backfill</option>
                    <option value="qualitative_scan">qualitative_scan</option>
                    <option value="key_pool">key_pool</option>
                  </select>
                  <CompanySearchInput mode="select" value={errTicker} onChange={setErrTicker} onSelect={(sym) => setErrTicker(sym)} onSubmit={() => void fetchErrorLogs()} placeholder="Ticker..." showIcon={false} uppercase className="w-32" inputClassName={`${t.input} py-1`} />
                </div>
                <div className="flex flex-wrap gap-1.5 items-center">
                  <button type="button" onClick={() => void fetchErrorLogs()} className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}>Refresh</button>
                  <a href={`/api/system/error-logs/export?format=json&unresolved_only=${errUnresolvedOnly}`} download="cse_error_logs.json" className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}>Export JSON</a>
                  <button type="button" onClick={async () => { await fetch('/api/system/error-logs/clear?resolved_only=true', { method: 'DELETE' }); void fetchErrorLogs(); }} className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}>Clear Resolved</button>
                </div>
              </div>
              {Object.keys(errorSummary).length > 0 && (
                <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                  <button type="button" onClick={() => setErrType('')} className={`px-2 py-0.5 border rounded-[var(--r-btn)] font-bold ${errType === '' ? t.tabActive : t.tabInactive}`}>All Types</button>
                  {Object.entries(errorSummary).map(([etype, cnt]) => (
                    <button key={etype} type="button" onClick={() => setErrType(errType === etype ? '' : etype)} className={`px-2 py-0.5 rounded-[var(--r-btn)] font-bold ${errType === etype ? 'bg-rose-600 text-white border border-rose-600' : getBadgeClass('red', t.isDark)}`}>
                      {etype}: {String(cnt)}
                    </button>
                  ))}
                </div>
              )}
              <div className={`overflow-x-auto max-h-72 overflow-y-auto border ${t.divider} rounded-lg`}>
                <table className="w-full text-left text-[11px] font-mono">
                  <thead className={`${t.tableHeader} text-[10px] uppercase sticky top-0`}>
                    <tr>
                      <th className="px-2 py-1.5">Time</th>
                      <th className="px-2 py-1.5">Ticker / Period</th>
                      <th className="px-2 py-1.5">Stage</th>
                      <th className="px-2 py-1.5">Error Type</th>
                      <th className="px-2 py-1.5">Message</th>
                      <th className="px-2 py-1.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className={`divide-y ${t.divider}`}>
                    {errorLogs.length === 0 ? (
                      <tr><td colSpan={6} className={`px-3 py-4 text-center ${t.textMuted}`}>No matching error logs.</td></tr>
                    ) : (
                      errorLogs.map((el) => {
                        const isExp = expandedErrId === el.id;
                        return (
                          <tr key={el.id} onClick={() => setExpandedErrId(isExp ? null : el.id)} className={`${t.tableRowHover} cursor-pointer`}>
                            <td className={`px-2 py-1.5 whitespace-nowrap ${t.textMuted}`}>{formatColomboTime(el.created_at)}</td>
                            <td className={`px-2 py-1.5 whitespace-nowrap font-bold ${t.textPrimary}`}>{el.ticker ? `${el.ticker} ${el.period_label || ''}` : el.source}</td>
                            <td className={`px-2 py-1.5 whitespace-nowrap ${t.textSecondary}`}>{el.stage}</td>
                            <td className="px-2 py-1.5 whitespace-nowrap"><StatusBadge variant="red" className="text-[9px]">{el.error_type}</StatusBadge></td>
                            <td className={`px-2 py-1.5 ${t.textSecondary} ${isExp ? 'whitespace-pre-wrap break-all' : 'max-w-xs truncate'}`}>{el.error_message}</td>
                            <td className="px-2 py-1.5 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                              {!el.resolved ? (
                                <button type="button" onClick={async () => { await fetch(`/api/system/error-logs/${el.id}/resolve`, { method: 'POST' }); void fetchErrorLogs(); }} className={`px-2 py-0.5 ${getBadgeClass('emerald', t.isDark)} rounded text-[9px] font-bold uppercase`}>Resolve</button>
                              ) : (
                                <span className={`text-[9px] ${t.isDark ? 'text-emerald-400' : 'text-emerald-600'} uppercase font-bold`}>Resolved</span>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </AuditDrawer>
        </div>
      </AuditDrawer>
    </PageShell>
  );
}
