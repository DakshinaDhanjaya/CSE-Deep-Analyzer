import { useEffect, useRef, useState } from 'react';
import { formatColomboTime } from '../lib/utils';
import {
  AlertCircle,
  CheckCircle,
  Database,
  ExternalLink,
  Key,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Square,
  Trash2,
  Zap,
} from 'lucide-react';
import type {
  AiControlSettings,
  ApiKeyPoolItem,
  BulkVerifyKeysResponse,
  CompanyCoverageRow,
  IngestionStatusResponse,
  VerificationReportItem,
  VerificationSummary,
} from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import CompanySearchInput from './CompanySearchInput.js';
import { KpiCard, PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';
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

interface DataCoveragePageProps {
  onOpenExplorer: (symbol: string) => void;
}

export default function DataCoveragePage({ onOpenExplorer }: DataCoveragePageProps) {
  const t = useThemeTokens();
  const [status, setStatus] = useState<IngestionStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [filterMode, setFilterMode] = useState<'all' | 'eligible' | 'technical' | 'review' | 'spsl20'>('all');
  const [activeSubTab, setActiveSubTab] = useState<'ai_center' | 'companies' | 'quality_audit'>('ai_center');
  const [tier3Status, setTier3Status] = useState<any>(null);
  const [tier3Triggering, setTier3Triggering] = useState(false);
  const [controlPending, setControlPending] = useState<'pause' | 'resume' | 'stop' | null>(null);
  const controlEpochRef = useRef(0);

  const [verSummary, setVerSummary] = useState<VerificationSummary | null>(null);
  const [verBucket, setVerBucket] = useState<'complete' | 'partial' | 'unverified'>('partial');
  const [verSearch, setVerSearch] = useState('');
  const [verErrorCode, setVerErrorCode] = useState('');
  const [verReports, setVerReports] = useState<VerificationReportItem[]>([]);
  const [verTotal, setVerTotal] = useState(0);
  const [unlinkedJob, setUnlinkedJob] = useState<{
    running: boolean;
    total: number;
    processed: number;
    auto_verified: number;
    needs_review: number;
    errors: number;
    current_file: string | null;
  } | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);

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
  const [verifyingAllMode, setVerifyingAllMode] = useState<'all' | 'exhausted' | null>(null);
  const [savingAiCfg, setSavingAiCfg] = useState(false);
  const [liveModelsByKey, setLiveModelsByKey] = useState<Record<number, string[]>>({});
  const [fetchingModelsKeyId, setFetchingModelsKeyId] = useState<number | null>(null);
  const [editingCustomModelKeyId, setEditingCustomModelKeyId] = useState<number | null>(null);
  const [customModelDraft, setCustomModelDraft] = useState('');
  const [errorLogs, setErrorLogs] = useState<any[]>([]);
  const [errorSummary, setErrorSummary] = useState<Record<string, number>>({});
  const [errorTotalUnresolved, setErrorTotalUnresolved] = useState(0);
  const [errUnresolvedOnly, setErrUnresolvedOnly] = useState(true);
  const [errSource, setErrSource] = useState('');
  const [errType, setErrType] = useState('');
  const [errTicker, setErrTicker] = useState('');
  const [expandedErrId, setExpandedErrId] = useState<number | null>(null);
  const [showErrorPanel, setShowErrorPanel] = useState(true);

  const [batchTarget, setBatchTarget] = useState<'partial_first' | 'newest_stale_first' | 'unverified_only' | 'all_needs_review' | 'symbol'>('partial_first');
  const [batchLimit, setBatchLimit] = useState(50);
  const [batchSymbol, setBatchSymbol] = useState('');
  const [batchRetryFailed, setBatchRetryFailed] = useState(false);
  const [batchAutoRecompute, setBatchAutoRecompute] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  const fetchTier3Status = async () => {
    const reqEpoch = controlEpochRef.current;
    try {
      const res = await fetch('/api/extraction/tier3-backfill/status');
      if (res.ok && reqEpoch === controlEpochRef.current) {
        setTier3Status(await res.json());
      }
    } catch {
    }
  };

  const fetchAiCenterData = async () => {
    try {
      const [sumRes, keysRes, setRes] = await Promise.all([
        fetch('/api/extraction/verification-summary'),
        fetch('/api/extraction/ai-keys'),
        fetch('/api/extraction/ai-settings'),
      ]);
      if (sumRes.ok) setVerSummary(await sumRes.json());
      if (keysRes.ok) {
        const kd = await keysRes.json();
        const items: ApiKeyPoolItem[] = Array.isArray(kd.items) ? kd.items : [];
        setApiKeys(items);
        if (!labelEdited) {
          setNewLabel((curr) => curr || nextSequentialLabel(newProvider, items));
        }
      }
      if (setRes.ok) setAiSettings(await setRes.json());
    } catch {
    }
  };

  const fetchVerReports = async () => {
    try {
      const params = new URLSearchParams({ bucket: verBucket, limit: '50', offset: '0' });
      if (verSearch.trim()) params.set('search', verSearch.trim());
      if (verErrorCode.trim()) params.set('error_code', verErrorCode.trim());
      const res = await fetch(`/api/extraction/verification-reports?${params.toString()}`);
      if (res.ok) {
        const d = await res.json();
        setVerReports(Array.isArray(d.items) ? d.items : []);
        setVerTotal(Number(d.total || 0));
      }
    } catch {
    }
  };

  const handleExtractUnlinked = async () => {
    try {
      const res = await fetch('/api/extraction/extract-unlinked', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit: 1000 }),
      });
      if (res.ok) {
        const d = await res.json();
        if (d.status) setUnlinkedJob(d.status);
      } else {
        const errBody = await res.json().catch(() => ({} as any));
        const detail = errBody?.detail || errBody?.error || res.statusText || 'Request failed';
        setError(`Extract Unlinked failed (HTTP ${res.status}): ${detail}`);
      }
    } catch (err: any) {
      setError(`Extract Unlinked network error: ${err?.message || 'unknown'}`);
    }
  };

  useEffect(() => {
    fetch('/api/extraction/extract-unlinked/status')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setUnlinkedJob(d);
      })
      .catch(() => null);
  }, []);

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
          if (!d.running) {
            fetchAiCenterData();
            fetchVerReports();
            return;
          }
        }
      } catch {
        if (cancelled) return;
      }
      if (!cancelled) {
        timerId = window.setTimeout(tick, 2000);
      }
    };
    timerId = window.setTimeout(tick, 2000);
    return () => {
      cancelled = true;
      ac.abort();
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [unlinkedJob?.running]);

  const handleRunTier3 = async () => {
    setTier3Triggering(true);
    setError(null);
    setNotice(null);
    try {
      const params = new URLSearchParams({
        limit: String(batchLimit),
        target: batchTarget,
        retry_failed: String(batchRetryFailed),
        auto_recompute: String(batchAutoRecompute),
      });
      if (batchTarget === 'symbol' && batchSymbol.trim()) params.set('symbol', batchSymbol.trim());
      const res = await fetch(`/api/extraction/tier3-backfill?${params.toString()}`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || `HTTP ${res.status} starting AI recovery`);
      if (data.error) setError(data.error);
      if (data.status) setTier3Status(data.status);
      else await fetchTier3Status();
      if (data.started) setNotice('AI Recovery batch started.');
    } catch (err: any) {
      setError(err.message || 'Failed to start AI recovery');
    } finally {
      setTier3Triggering(false);
    }
  };

  const handleBatchControl = async (action: 'pause' | 'resume' | 'stop') => {
    // Bump epoch immediately so stale in-flight polls cannot overwrite this action
    controlEpochRef.current += 1;
    setControlPending(action);
    try {
      const res = await fetch(`/api/extraction/tier3-backfill/${action}`, { method: 'POST' });
      if (res.ok) {
        const d = await res.json();
        if (d.status) setTier3Status(d.status);
      }
    } catch {
    } finally {
      setControlPending(null);
    }
  };

  const handleAddKey = async (e: any) => {
    e.preventDefault();
    if (!newKey.trim()) return;
    setError(null);
    setNotice(null);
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
      setNotice(`Added ${d.item.label} (${d.item.masked_key}) — RPD Auto (${d.item.daily_request_limit}).`);
      fetchAiCenterData();
      fetchTier3Status();
    } catch (err: any) {
      setError(err.message || 'Failed to add key');
    }
  };

  const handleToggleKey = async (item: ApiKeyPoolItem) => {
    try {
      await fetch(`/api/extraction/ai-keys/${item.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !item.enabled }),
      });
      fetchAiCenterData();
      fetchTier3Status();
    } catch {
    }
  };

  const handleTestKey = async (keyId: number) => {
    setTestingKeyId(keyId);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/extraction/ai-keys/${keyId}/test`, { method: 'POST' });
      const d = await res.json();
      if (d.ok) setNotice(`Key #${keyId} verified OK!`);
      else setError(`Key #${keyId} failed: ${d.last_error || d.error || 'Unknown error'}`);
      fetchAiCenterData();
      fetchTier3Status();
    } catch (err: any) {
      setError(err.message || 'Key test failed');
    } finally {
      setTestingKeyId(null);
    }
  };

  const handleBulkVerifyKeys = async (exhaustedOnly: boolean) => {
    setVerifyingAllMode(exhaustedOnly ? 'exhausted' : 'all');
    setError(null);
    setNotice(null);
    try {
      const res = await fetch('/api/keys/enable-and-verify-all', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ include_manual: true, exhausted_only: exhaustedOnly }),
      });
      const d: BulkVerifyKeysResponse & { error?: string; detail?: string } = await res.json();
      if (!res.ok) throw new Error(d.error || d.detail || `HTTP ${res.status} verifying keys`);
      if (Array.isArray(d.items)) {
        setApiKeys(d.items);
      }
      if (d.total_checked === 0) {
        setNotice(exhaustedOnly ? 'No exhausted or failed keys to re-check.' : 'No API keys configured to verify.');
      } else {
        const parts: string[] = [];
        if (d.exhausted_count > 0) parts.push(`${d.exhausted_count} still quota-limited`);
        if (d.error_count > 0) parts.push(`${d.error_count} failed`);
        const suffix = parts.length > 0 ? ` (${parts.join(', ')})` : '';
        setNotice(`${d.ready_count} / ${d.total_checked} keys enabled & READY${suffix}`);
      }
      fetchAiCenterData();
      fetchTier3Status();
    } catch (err: any) {
      setError(err.message || 'Bulk key verification failed');
    } finally {
      setVerifyingAllMode(null);
    }
  };

  const fetchErrorLogs = async () => {
    try {
      const params = new URLSearchParams({
        unresolved_only: String(errUnresolvedOnly),
        limit: '200',
      });
      if (errSource) params.set('source', errSource);
      if (errType) params.set('error_type', errType);
      if (errTicker.trim()) params.set('ticker', errTicker.trim());
      const res = await fetch(`/api/system/error-logs?${params.toString()}`);
      if (res.ok) {
        const d = await res.json();
        setErrorLogs(Array.isArray(d.items) ? d.items : []);
        setErrorSummary(d.summary_by_type || {});
        setErrorTotalUnresolved(Number(d.total_unresolved || 0));
      }
    } catch {
    }
  };

  const handleDeleteKey = async (keyId: number, label?: string) => {
    if (!window.confirm(`Delete API key "${label || `#${keyId}`}"?`)) return;
    setError(null);
    try {
      const res = await fetch(`/api/ai/keys/${keyId}`, { method: 'DELETE' });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Failed to delete key');
      setNotice(`Deleted API key ${label || `#${keyId}`}.`);
      fetchAiCenterData();
      fetchTier3Status();
    } catch (err: any) {
      setError(err.message || 'Failed to delete key');
    }
  };

  const handleChangeKeyModel = async (keyId: number, model: string) => {
    const trimmed = model.trim();
    if (!trimmed) return;
    setError(null);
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
      setNotice(`Key #${keyId} model updated to ${trimmed}.`);
      fetchAiCenterData();
    } catch (err: any) {
      setError(err.message || 'Failed to update model');
    }
  };

  const handleFetchKeyModels = async (keyId: number) => {
    setFetchingModelsKeyId(keyId);
    setError(null);
    try {
      const res = await fetch(`/api/extraction/keys/${keyId}/models`);
      const d = await res.json();
      if (!res.ok || !d.ok) {
        throw new Error(d.error || 'Failed to fetch live models');
      }
      const list = Array.isArray(d.models) ? d.models : [];
      setLiveModelsByKey((prev) => ({ ...prev, [keyId]: list }));
      setNotice(`Fetched ${list.length} live model(s) for Key #${keyId}.`);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch live models');
    } finally {
      setFetchingModelsKeyId(null);
    }
  };

  const handleSaveAiSettings = async () => {
    if (!aiSettings) return;
    setSavingAiCfg(true);
    setNotice(null);
    try {
      const res = await fetch('/api/extraction/ai-settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(aiSettings),
      });
      if (res.ok) {
        setAiSettings(await res.json());
        setNotice('AI routing & rotation settings saved.');
      }
    } finally {
      setSavingAiCfg(false);
    }
  };

  const handleRetrySingle = async (reportId: string) => {
    setRetryingId(reportId);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/extraction/tier3-retry-single/${encodeURIComponent(reportId)}`, { method: 'POST' });
      const d = await res.json();
      if (d.ok) setNotice(`Verified via ${d.provider || 'AI'}: ${d.message}`);
      else setError(`Retry rejected/failed: ${d.error || d.message}`);
      fetchAiCenterData();
      fetchVerReports();
      fetchStatus();
    } catch (err: any) {
      setError(err.message || 'Single retry failed');
    } finally {
      setRetryingId(null);
    }
  };

  const fetchStatus = async () => {
    try {
      const res = await fetch('/api/ingestion/status');
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to load ingestion status');
      setStatus(data);
    } catch (err: any) {
      setError(err.message || 'Failed to load ingestion status');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchStatus();
    fetchTier3Status();
    fetchAiCenterData();
  }, []);

  useEffect(() => {
    fetchVerReports();
  }, [verBucket, verErrorCode]);

  useEffect(() => {
    fetchErrorLogs();
  }, [errUnresolvedOnly, errSource, errType]);

  const isBatchActive = Boolean(
    tier3Status?.running ||
      ['running', 'waiting_cooldown', 'paused', 'stopping'].includes(tier3Status?.state || '')
  );

  useEffect(() => {
    if (!isBatchActive) return;
    let cancelled = false;
    let timerId: number | null = null;
    let tickCount = 0;
    const poll = async () => {
      if (cancelled) return;
      tickCount += 1;
      try {
        // Fast <2ms in-memory status poll every cycle; heavy DB refreshes throttled sequentially every 4th tick (~10s)
        await fetchTier3Status();
        if (!cancelled && tickCount % 4 === 0) {
          await fetchAiCenterData();
          if (!cancelled) await fetchVerReports();
          if (!cancelled) await fetchStatus();
        }
      } catch {
        // ignore transient poll error
      }
      if (!cancelled) {
        timerId = window.setTimeout(poll, 2500);
      }
    };
    timerId = window.setTimeout(poll, 2500);
    return () => {
      cancelled = true;
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [isBatchActive]);

  const coverageRows: CompanyCoverageRow[] = (status?.coverage || []).filter((row) => {
    if (filterMode === 'eligible' && !row.rating_eligible) return false;
    if (filterMode === 'technical' && row.rating_eligible) return false;
    if (filterMode === 'review' && row.needs_review_count === 0) return false;
    if (filterMode === 'spsl20' && !row.is_sp_sl20) return false;
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return (
      row.symbol.toLowerCase().includes(q) ||
      row.name.toLowerCase().includes(q) ||
      row.sector.toLowerCase().includes(q)
    );
  });

  return (
    <PageShell>
      <PageHeader
        icon={<Database className="text-blue-500" size={24} />}
        title="Data Coverage &amp; AI Recovery"
        subtitle="Coverage of extracted annual and quarterly filings, AI multi-key pool, and verification pipeline."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className={`inline-flex border rounded-lg overflow-hidden text-[10px] font-bold uppercase ${t.isDark ? 'border-slate-700 bg-slate-950' : 'border-slate-300 bg-white'}`}>
              <button
                type="button"
                onClick={() => setActiveSubTab('ai_center')}
                className={`px-3 py-1.5 ${activeSubTab === 'ai_center' ? t.tabActive : t.tabInactive}`}
              >
                AI Recovery &amp; Keys
              </button>
              <button
                type="button"
                onClick={() => setActiveSubTab('companies')}
                className={`px-3 py-1.5 ${activeSubTab === 'companies' ? t.tabActive : t.tabInactive}`}
              >
                Company Coverage
              </button>
              <button
                type="button"
                onClick={() => setActiveSubTab('quality_audit')}
                className={`px-3 py-1.5 ${activeSubTab === 'quality_audit' ? t.tabActive : t.tabInactive}`}
              >
                Quality Audit
              </button>
            </div>
            <button
              onClick={() => {
                fetchStatus();
                fetchTier3Status();
                fetchAiCenterData();
                fetchVerReports();
              }}
              disabled={loading}
              className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5`}
            >
              <RefreshCw size={12} /> Refresh
            </button>
          </div>
        }
      />

      {notice && (
        <div className={`${getBadgeClass('emerald', t.isDark)} rounded-xl px-3 py-2 text-xs font-mono flex items-center gap-2`}>
          <CheckCircle size={14} /> <span>{notice}</span>
        </div>
      )}

      {verSummary && (
        <div className={`${t.card} p-4 space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
            <span className={`font-bold uppercase ${t.textHeading}`}>
              3-Tier PDF Verification Breakdown ({verSummary.total_reports.toLocaleString()} Unique Periods)
              {verSummary.reconciliation && verSummary.reconciliation.linked_reports > verSummary.total_reports && (
                <span className={`ml-2 font-normal normal-case ${t.textMuted}`}>
                  ({(verSummary.reconciliation.linked_reports - verSummary.total_reports).toLocaleString()} Company/Group dupes deduped from {verSummary.reconciliation.linked_reports.toLocaleString()} rows)
                </span>
              )}
            </span>
            <span className={t.textMuted}>
              {verSummary.goal_80_remaining > 0
                ? `${verSummary.goal_80_remaining.toLocaleString()} more reports needed for 80% target`
                : '80%+ Verification Target Achieved!'}
            </span>
          </div>
          <div className={`h-3 w-full ${t.isDark ? 'bg-slate-800' : 'bg-slate-100'} overflow-hidden flex rounded-full`}>
            <div
              className="bg-emerald-500 h-full"
              style={{ width: `${verSummary.complete.pct}%` }}
              title={`Completely Verified: ${verSummary.complete.count} (${verSummary.complete.pct}%)`}
            />
            <div
              className="bg-amber-400 h-full"
              style={{ width: `${verSummary.partial.pct}%` }}
              title={`Partially Verified: ${verSummary.partial.count} (${verSummary.partial.pct}%)`}
            />
            <div
              className="bg-rose-500 h-full"
              style={{ width: `${verSummary.unverified.pct}%` }}
              title={`Unverified: ${verSummary.unverified.count} (${verSummary.unverified.pct}%)`}
            />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <button
              type="button"
              onClick={() => {
                setVerBucket('complete');
                setActiveSubTab('ai_center');
              }}
              className={`p-3 rounded-xl border text-left transition-colors ${
                verBucket === 'complete'
                  ? getBadgeClass('emerald', t.isDark)
                  : `${t.subCard} hover:opacity-90`
              }`}
            >
              <div className="flex justify-between items-center">
                <span className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-emerald-400' : 'text-emerald-700'}`}>Completely Verified</span>
                <span className={`text-lg font-mono font-bold ${t.isDark ? 'text-emerald-300' : 'text-emerald-700'}`}>{verSummary.complete.count} ({verSummary.complete.pct}%)</span>
              </div>
              <div className={`text-[10px] font-mono ${t.textMuted} mt-1`}>
                Rule: {verSummary.complete.methods.Rule || 0} | PDFPlumber: {verSummary.complete.methods.PDFPlumber || 0} | AI: {verSummary.complete.methods['AI-Verified'] || 0}
              </div>
            </button>
            <button
              type="button"
              onClick={() => {
                setVerBucket('partial');
                setActiveSubTab('ai_center');
              }}
              className={`p-3 rounded-xl border text-left transition-colors ${
                verBucket === 'partial'
                  ? getBadgeClass('amber', t.isDark)
                  : `${t.subCard} hover:opacity-90`
              }`}
            >
              <div className="flex justify-between items-center">
                <span className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-amber-400' : 'text-amber-800'}`}>Partially Verified</span>
                <span className={`text-lg font-mono font-bold ${t.isDark ? 'text-amber-300' : 'text-amber-800'}`}>{verSummary.partial.count} ({verSummary.partial.pct}%)</span>
              </div>
              <div className={`text-[10px] font-mono ${t.textMuted} mt-1`}>
                Missing 1–2 fields: {verSummary.partial.missing_1_2_fields} | Math/Unit check: {verSummary.partial.math_or_unit_only}
                {(verSummary.partial.other_partial ?? 0) > 0 ? ` | Other: ${verSummary.partial.other_partial}` : ''}
              </div>
            </button>
            <button
              type="button"
              onClick={() => {
                setVerBucket('unverified');
                setActiveSubTab('ai_center');
              }}
              className={`p-3 rounded-xl border text-left transition-colors ${
                verBucket === 'unverified'
                  ? getBadgeClass('red', t.isDark)
                  : `${t.subCard} hover:opacity-90`
              }`}
            >
              <div className="flex justify-between items-center">
                <span className={`text-[10px] font-bold uppercase ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>Unverified / Failed</span>
                <span className={`text-lg font-mono font-bold ${t.isDark ? 'text-rose-300' : 'text-red-700'}`}>{verSummary.unverified.count} ({verSummary.unverified.pct}%)</span>
              </div>
              <div className={`text-[10px] font-mono ${t.textMuted} mt-1`}>
                No Stmt: {verSummary.unverified.statement_not_found} | Scanned: {verSummary.unverified.scanned} | AI Gate: {verSummary.unverified.ai_gate_failed}
                {verSummary.unverified.other > 0 ? ` | Other: ${verSummary.unverified.other}` : ''}
              </div>
            </button>
          </div>
          {verSummary.reconciliation && (
            <div className={`flex flex-wrap items-center gap-x-4 gap-y-1 pt-2 border-t ${t.isDark ? 'border-white/10' : 'border-slate-200'} text-[10px] font-mono ${t.textMuted}`}>
              <span>Disk PDFs: <strong className={t.textHeading}>{verSummary.reconciliation.disk_pdfs.toLocaleString()}</strong></span>
              <span>Tracked (downloaded_files): <strong className={t.textHeading}>{verSummary.reconciliation.tracked_downloaded_files.toLocaleString()}</strong></span>
              <span>Linked Reports: <strong className={t.textHeading}>{verSummary.reconciliation.linked_reports.toLocaleString()}</strong></span>
              <span title="PDFs on disk in downloaded_files not yet extracted into reports (run Download & Extract or deterministic extraction to queue for AI Recovery)">
                Unlinked PDFs (not extracted):{' '}
                <strong className={verSummary.reconciliation.unlinked_pdfs > 0 ? (t.isDark ? 'text-amber-400' : 'text-amber-700') : (t.isDark ? 'text-emerald-400' : 'text-emerald-700')}>
                  {verSummary.reconciliation.unlinked_pdfs.toLocaleString()}
                </strong>
              </span>
              {(verSummary.reconciliation.unlinked_pdfs > 0 || unlinkedJob?.running) && (
                <button
                  type="button"
                  onClick={handleExtractUnlinked}
                  disabled={Boolean(unlinkedJob?.running)}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded font-bold uppercase text-[9px] transition-colors disabled:opacity-60 ${
                    t.isDark
                      ? 'bg-amber-500/20 border border-amber-500/40 text-amber-300 hover:bg-amber-500/30'
                      : 'bg-amber-100 border border-amber-300 text-amber-800 hover:bg-amber-200'
                  }`}
                  title="Run deterministic rule-only extraction (zero LLM cost) on unlinked PDFs so they enter reports and AI Recovery"
                >
                  <RefreshCw size={10} className={unlinkedJob?.running ? 'animate-spin' : ''} />
                  {unlinkedJob?.running
                    ? `Extracting ${unlinkedJob.processed}/${unlinkedJob.total || '...'}...`
                    : `Extract Unlinked (${verSummary.reconciliation.unlinked_pdfs.toLocaleString()})`}
                </button>
              )}
              <span>Dual-Class Sibling PDFs: <strong className={t.textHeading}>{verSummary.reconciliation.dual_class_sibling_rows.toLocaleString()}</strong></span>
            </div>
          )}
        </div>
      )}

      {activeSubTab === 'ai_center' && (
        <div className="space-y-4">
          <div className={`${t.card} p-4 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`text-xs font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-2`}>
                <Sparkles size={15} className={t.isDark ? 'text-blue-400' : 'text-blue-600'} />
                Live AI Recovery Runner (5-Gate Math Verified)
              </div>
              <div className="flex items-center gap-2">
                {tier3Status?.state === 'waiting_cooldown' && tier3Status?.cooldown_message && (
                  <StatusBadge variant="amber">{tier3Status.cooldown_message}</StatusBadge>
                )}
                <StatusBadge
                  variant={
                    tier3Status?.state === 'waiting_cooldown'
                      ? 'amber'
                      : tier3Status?.state === 'running'
                        ? 'blue'
                        : 'slate'
                  }
                >
                  State: {tier3Status?.state === 'waiting_cooldown' ? 'WAITING COOLDOWN' : (tier3Status?.state || 'idle')}
                </StatusBadge>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-end text-xs font-mono">
              <div className="lg:col-span-2">
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Target Queue</label>
                <select
                  value={batchTarget}
                  onChange={(e) => setBatchTarget(e.target.value as any)}
                  className={`w-full ${t.input} px-2 py-1.5`}
                >
                  <option value="partial_first">Partially Verified First (Fastest to 80%)</option>
                  <option value="newest_stale_first">Newest &amp; Stale Companies First</option>
                  <option value="unverified_only">Unverified PDFs Only</option>
                  <option value="all_needs_review">All Needs Review</option>
                  <option value="symbol">Single Symbol</option>
                </select>
              </div>
              {batchTarget === 'symbol' ? (
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Symbol</label>
                  <input
                    type="text"
                    value={batchSymbol}
                    onChange={(e) => setBatchSymbol(e.target.value)}
                    placeholder="e.g. CINS.X0000"
                    className={`w-full ${t.input} px-2 py-1.5`}
                  />
                </div>
              ) : (
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Batch Size</label>
                  <select
                    value={batchLimit}
                    onChange={(e) => setBatchLimit(Number(e.target.value))}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  >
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
                  <button
                    type="button"
                    onClick={handleRunTier3}
                    disabled={tier3Triggering}
                    className={`flex-1 px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase disabled:opacity-50 flex items-center justify-center gap-1.5`}
                  >
                    <Play size={12} /> {tier3Triggering ? 'Starting...' : 'Start Batch'}
                  </button>
                ) : (
                  <>
                    {tier3Status.paused ? (
                      <button
                        type="button"
                        onClick={() => handleBatchControl('resume')}
                        disabled={controlPending !== null}
                        className="flex-1 px-3 py-1.5 bg-emerald-600 text-white text-[10px] font-bold uppercase rounded-lg hover:bg-emerald-700 disabled:opacity-50 flex items-center justify-center gap-1"
                      >
                        <Play size={12} /> {controlPending === 'resume' ? 'Resuming...' : 'Resume'}
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleBatchControl('pause')}
                        disabled={controlPending !== null || tier3Status.state === 'stopping'}
                        className="flex-1 px-3 py-1.5 bg-amber-600 text-white text-[10px] font-bold uppercase rounded-lg hover:bg-amber-700 disabled:opacity-50 flex items-center justify-center gap-1"
                      >
                        <Pause size={12} /> {controlPending === 'pause' ? 'Pausing...' : 'Pause'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleBatchControl('stop')}
                      disabled={controlPending !== null || tier3Status.state === 'stopping'}
                      className="flex-1 px-3 py-1.5 bg-rose-600 text-white text-[10px] font-bold uppercase rounded-lg hover:bg-rose-700 disabled:opacity-50 flex items-center justify-center gap-1"
                    >
                      <Square size={12} /> {controlPending === 'stop' || tier3Status.state === 'stopping' ? 'Stopping...' : 'Stop'}
                    </button>
                  </>
                )}
              </div>
            </div>

            {tier3Status?.pause_reason && (
              <div className={`${getBadgeClass('amber', t.isDark)} rounded-lg px-3 py-2 text-[11px] font-mono flex flex-wrap items-center justify-between gap-2`}>
                <span className="flex items-center gap-2">
                  <AlertCircle size={14} />
                  <span><strong>Paused:</strong> {tier3Status.pause_reason}</span>
                </span>
                {tier3Status.paused && (
                  <button
                    type="button"
                    onClick={() => handleBatchControl('resume')}
                    disabled={controlPending !== null}
                    className="px-2.5 py-1 rounded bg-emerald-600 text-white text-[10px] font-bold uppercase hover:bg-emerald-500 disabled:opacity-50"
                  >
                    {controlPending === 'resume' ? 'Resuming...' : 'Resume'}
                  </button>
                )}
              </div>
            )}

            {tier3Status?.last_error && (
              <div className={`${getBadgeClass('red', t.isDark)} rounded-lg px-3 py-2 text-[11px] font-mono flex items-center gap-2`}>
                <AlertCircle size={14} /> {tier3Status.last_error}
              </div>
            )}

            {tier3Status && (isBatchActive || tier3Status.processed > 0 || (tier3Status.recent_events?.length ?? 0) > 0) && (
              <div className={`space-y-2 pt-2 border-t ${t.divider}`}>
                <div className={`flex flex-wrap justify-between items-center gap-2 text-[11px] font-mono ${t.textSecondary}`}>
                  <span>
                    Progress:{' '}
                    <strong className={t.textPrimary}>
                      {tier3Status.processed}/{tier3Status.total || tier3Status.limit} (
                      {(
                        tier3Status.completion_pct ??
                        ((tier3Status.total || tier3Status.limit) > 0
                          ? Number(((tier3Status.processed / (tier3Status.total || tier3Status.limit)) * 100).toFixed(1))
                          : 0)
                      ).toFixed(1)}
                      %)
                    </strong>{' '}
                    | <span className={`${t.isDark ? 'text-emerald-400' : 'text-emerald-700'} font-bold`}>{tier3Status.upgraded} verified</span> |{' '}
                    <span className={t.isDark ? 'text-amber-400' : 'text-amber-700'}>{tier3Status.gate_rejected ?? tier3Status.rejected} gate-rejected</span> |{' '}
                    <span className={t.isDark ? 'text-rose-400' : 'text-red-700'}>{tier3Status.errors} errors</span>
                  </span>
                  <span className={`text-[10px] ${t.textMuted} flex flex-wrap items-center gap-2`}>
                    <span>Speed: <strong className={t.textPrimary}>{Number(tier3Status.pdfs_per_min ?? 0).toFixed(1)} PDFs/min</strong></span>
                    <span>| Elapsed: <strong className={t.textPrimary}>{formatDuration(tier3Status.elapsed_seconds)}</strong></span>
                    <span>
                      |{' '}
                      {tier3Status.running ? (
                        tier3Status.eta_seconds == null ? (
                          <span>ETA: calculating...</span>
                        ) : (
                          <span>ETA: <strong className={t.textPrimary}>~{formatDuration(tier3Status.eta_seconds)}</strong></span>
                        )
                      ) : (
                        <span>Completed in <strong className={t.textPrimary}>{formatDuration(tier3Status.elapsed_seconds)}</strong></span>
                      )}
                    </span>
                    {tier3Status.running && tier3Status.active_workers > 0 && (
                      <span>| Workers: <strong className={t.textPrimary}>{tier3Status.active_workers}</strong></span>
                    )}
                    {tier3Status.active_key_label && (
                      <span className={t.textMuted}>
                        | {tier3Status.active_key_label} ({tier3Status.active_provider})
                      </span>
                    )}
                  </span>
                </div>
                {tier3Status.limit > 0 && (
                  <div className={`h-2 w-full ${t.isDark ? 'bg-slate-800' : 'bg-slate-100'} rounded-full overflow-hidden`}>
                    <div
                      className="h-full bg-blue-500 transition-all"
                      style={{
                        width: `${Math.min(
                          100,
                          tier3Status.completion_pct ??
                            Math.round((tier3Status.processed / (tier3Status.total || tier3Status.limit)) * 100)
                        )}%`,
                      }}
                    />
                  </div>
                )}
                {Array.isArray(tier3Status.recent_events) && tier3Status.recent_events.length > 0 && (
                  <div className="bg-slate-950 text-slate-100 border border-slate-800 p-2.5 rounded-lg max-h-40 overflow-y-auto text-[10px] font-mono space-y-1">
                    {tier3Status.recent_events.slice(0, 12).map((ev: any, idx: number) => (
                      <div key={idx} className="flex flex-wrap justify-between gap-2 border-b border-slate-800/80 pb-0.5">
                        <span>
                          <strong className={ev.outcome === 'auto_verified' ? 'text-emerald-400' : ev.outcome === 'gate_rejected' ? 'text-amber-400' : 'text-rose-400'}>
                            [{ev.outcome}]
                          </strong>{' '}
                          {ev.symbol} {ev.period} ({ev.key_label})
                        </span>
                        <span className="text-slate-400 truncate max-w-md">{ev.detail}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className={`${t.card} p-4 space-y-4`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`text-xs font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-2`}>
                <Key size={15} className={t.isDark ? 'text-blue-400' : 'text-blue-600'} />
                AI Provider &amp; Multi-Key Auto-Rotation Pool
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {apiKeys.length > 0 && (
                  <button
                    type="button"
                    onClick={() => handleBulkVerifyKeys(false)}
                    disabled={verifyingAllMode !== null}
                    className={`px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5 disabled:opacity-60`}
                    title="Re-enable all keys, restore primary free models, and run parallel live API checks"
                  >
                    <RefreshCw size={12} className={verifyingAllMode === 'all' ? 'animate-spin' : ''} />
                    {verifyingAllMode === 'all' ? 'Verifying All Keys...' : 'Enable & Verify All Keys'}
                  </button>
                )}
                {apiKeys.some((k) => !k.enabled || k.last_status !== 'ready') && (
                  <button
                    type="button"
                    onClick={() => handleBulkVerifyKeys(true)}
                    disabled={verifyingAllMode !== null}
                    className={`px-2.5 py-1.5 ${getBadgeClass('amber', t.isDark)} text-[10px] font-bold uppercase rounded-lg hover:opacity-90 flex items-center gap-1.5 disabled:opacity-60`}
                    title="Re-enable and test only exhausted, rate-limited, or failed keys"
                  >
                    <Zap size={12} className={verifyingAllMode === 'exhausted' ? 'animate-pulse' : ''} />
                    {verifyingAllMode === 'exhausted' ? 'Re-checking...' : 'Re-check Exhausted'}
                  </button>
                )}
                {apiKeys.some((k) => !k.enabled && k.last_status !== 'quota_exhausted') && (
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm('Remove all manually disabled / broken keys?')) return;
                      setError(null);
                      try {
                        const res = await fetch('/api/ai/keys/cleanup-disabled', { method: 'DELETE' });
                        const d = await res.json();
                        if (!res.ok) throw new Error(d.error || 'Cleanup failed');
                        setNotice(`Removed ${d.deleted ?? 0} disabled key(s).`);
                        fetchAiCenterData();
                        fetchTier3Status();
                      } catch (err: any) {
                        setError(err.message || 'Cleanup failed');
                      }
                    }}
                    className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                  >
                    Cleanup Disabled
                  </button>
                )}
              </div>
            </div>

            <form onSubmit={handleAddKey} className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2 items-end text-xs font-mono ${t.subCard} p-3`}>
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
                    if (!labelEdited) {
                      setNewLabel(nextSequentialLabel(p, apiKeys));
                    }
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
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Label (Auto)</label>
                <input
                  type="text"
                  value={newLabel}
                  onChange={(e) => {
                    setLabelEdited(true);
                    setNewLabel(e.target.value);
                  }}
                  placeholder={nextSequentialLabel(newProvider, apiKeys)}
                  className={`w-full ${t.input} px-2 py-1.5`}
                />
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
                        if (!labelEdited) {
                          setNewLabel(nextSequentialLabel(detected, apiKeys));
                        }
                      } else if (!labelEdited && !newLabel) {
                        setNewLabel(nextSequentialLabel(newProvider, apiKeys));
                      }
                    }
                  }}
                  placeholder="Paste API key (auto-detects provider)..."
                  className={`w-full ${t.input} px-2 py-1.5`}
                />
              </div>
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Free Model</label>
                {useCustomAddModel ? (
                  <div className="flex gap-1">
                    <input
                      type="text"
                      value={newModel}
                      onChange={(e) => setNewModel(e.target.value)}
                      placeholder="Custom model ID..."
                      className={`w-full ${t.input} px-2 py-1.5`}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        setUseCustomAddModel(false);
                        setNewModel(MODEL_PRESETS[newProvider][0]);
                      }}
                      title="Back to preset list"
                      className={`px-2 py-1 ${t.secondaryBtn} text-[10px]`}
                    >
                      List
                    </button>
                  </div>
                ) : (
                  <select
                    value={MODEL_PRESETS[newProvider].includes(newModel) ? newModel : '__custom__'}
                    onChange={(e) => {
                      if (e.target.value === '__custom__') {
                        setUseCustomAddModel(true);
                        setNewModel('');
                      } else {
                        setNewModel(e.target.value);
                      }
                    }}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  >
                    {MODEL_PRESETS[newProvider].map((m) => (
                      <option key={m} value={m}>{m}</option>
                    ))}
                    <option value="__custom__">+ Custom model ID...</option>
                  </select>
                )}
              </div>
              <div>
                <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Priority (RPD Auto)</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={newPriority}
                  onChange={(e) => setNewPriority(Number(e.target.value))}
                  className={`w-full ${t.input} px-2 py-1.5`}
                />
              </div>
              <button
                type="submit"
                className={`px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center justify-center gap-1`}
              >
                <Plus size={12} /> Add Key
              </button>
            </form>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead className={`${t.tableHeader} text-[10px] uppercase`}>
                  <tr>
                    <th className="px-2.5 py-2">Provider</th>
                    <th className="px-2.5 py-2">Label</th>
                    <th className="px-2.5 py-2">Key</th>
                    <th className="px-2.5 py-2">Model</th>
                    <th className="px-2.5 py-2">Quota / Usage</th>
                    <th className="px-2.5 py-2">Status</th>
                    <th className="px-2.5 py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {apiKeys.length === 0 ? (
                    <tr>
                      <td colSpan={7} className={`px-3 py-6 text-center ${t.textMuted}`}>
                        No API keys in pool yet. Add a free Google AI Studio, Groq, or OpenRouter key above.
                      </td>
                    </tr>
                  ) : (
                    apiKeys.map((k) => {
                      const limit = k.limit_requests_header ?? k.daily_request_limit;
                      const used = k.remaining_requests_header != null && limit > 0
                        ? Math.max(0, limit - k.remaining_requests_header)
                        : k.requests_today;
                      const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
                      return (
                        <tr key={k.id} className={t.tableRowHover}>
                          <td className={`px-2.5 py-2 uppercase font-bold ${t.textPrimary}`}>{k.provider}</td>
                          <td className={`px-2.5 py-2 ${t.textPrimary}`}>{k.label}</td>
                          <td className={`px-2.5 py-2 ${t.textMuted}`}>{k.masked_key}</td>
                          <td className="px-2.5 py-2 text-[11px]">
                            {editingCustomModelKeyId === k.id ? (
                              <div className="flex items-center gap-1">
                                <input
                                  type="text"
                                  value={customModelDraft}
                                  onChange={(e) => setCustomModelDraft(e.target.value)}
                                  placeholder="Custom model ID"
                                  className={`${t.input} px-1.5 py-0.5 text-[11px] w-44`}
                                />
                                <button
                                  type="button"
                                  onClick={() => handleChangeKeyModel(k.id, customModelDraft)}
                                  className={`px-1.5 py-0.5 ${t.primaryBtn} text-[10px] font-bold`}
                                >
                                  Save
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingCustomModelKeyId(null)}
                                  className={`px-1.5 py-0.5 ${t.secondaryBtn} text-[10px]`}
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <div className="flex items-center gap-1">
                                <select
                                  value={k.model}
                                  onChange={(e) => {
                                    if (e.target.value === '__custom__') {
                                      setEditingCustomModelKeyId(k.id);
                                      setCustomModelDraft(k.model);
                                    } else {
                                      handleChangeKeyModel(k.id, e.target.value);
                                    }
                                  }}
                                  className={`${t.input} px-1.5 py-0.5 text-[11px] max-w-[200px]`}
                                >
                                  {Array.from(
                                    new Set([
                                      k.model,
                                      ...(MODEL_PRESETS[k.provider] || []),
                                      ...(liveModelsByKey[k.id] || []),
                                    ])
                                  ).map((m) => (
                                    <option key={m} value={m}>{m}</option>
                                  ))}
                                  <option value="__custom__">+ Custom model ID...</option>
                                </select>
                                <button
                                  type="button"
                                  onClick={() => handleFetchKeyModels(k.id)}
                                  disabled={fetchingModelsKeyId === k.id}
                                  title="Fetch live accessible models"
                                  className={`px-1.5 py-0.5 ${t.secondaryBtn} text-[10px] inline-flex items-center gap-0.5 whitespace-nowrap`}
                                >
                                  <RefreshCw size={10} className={fetchingModelsKeyId === k.id ? 'animate-spin' : ''} />
                                  {fetchingModelsKeyId === k.id ? '...' : 'Fetch'}
                                </button>
                              </div>
                            )}
                            {k.auto_rotated_from && (
                              <div className={`text-[9px] mt-1 ${t.isDark ? 'text-amber-400' : 'text-amber-700'}`}>
                                Auto-rotated from {k.auto_rotated_from}
                              </div>
                            )}
                          </td>
                          <td className="px-2.5 py-2 min-w-[155px]">
                            <div className={`flex justify-between items-center text-[10px] ${t.textSecondary}`}>
                              <span className="inline-flex items-center gap-1">
                                {used}/{limit} req
                                <span className={`px-1 rounded text-[8px] font-bold uppercase ${getBadgeClass('blue', t.isDark)}`}>
                                  Auto
                                </span>
                              </span>
                              <span>{k.tokens_today.toLocaleString()} tok</span>
                            </div>
                            <div className={`h-1.5 ${t.isDark ? 'bg-slate-800' : 'bg-slate-100'} rounded-full overflow-hidden mt-0.5`}>
                              <div className="h-full bg-blue-500" style={{ width: `${pct}%` }} />
                            </div>
                          </td>
                          <td className="px-2.5 py-2">
                            <span title={k.last_error || undefined}>
                              <StatusBadge
                                variant={
                                  k.last_status === 'quota_exhausted'
                                    ? 'red'
                                    : !k.enabled
                                      ? 'slate'
                                      : k.last_status === 'ready'
                                        ? 'emerald'
                                        : k.last_status === 'rate_limited'
                                          ? 'amber'
                                          : 'red'
                                }
                              >
                                {k.last_status === 'quota_exhausted'
                                  ? 'QUOTA DISABLED'
                                  : !k.enabled
                                    ? 'Disabled'
                                    : k.last_status}
                              </StatusBadge>
                            </span>
                            {k.last_error && k.last_status !== 'ready' && (
                              <div className={`text-[10px] ${t.isDark ? 'text-rose-400' : 'text-red-600'} mt-1 max-w-[240px] break-words leading-tight`}>
                                {k.last_error}
                              </div>
                            )}
                          </td>
                          <td className="px-2.5 py-2 text-right whitespace-nowrap space-x-1">
                            <button
                              type="button"
                              onClick={() => handleToggleKey(k)}
                              className={`px-2 py-0.5 text-[10px] ${t.secondaryBtn}`}
                            >
                              {k.enabled ? 'Disable' : 'Enable'}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleTestKey(k.id)}
                              disabled={testingKeyId === k.id}
                              className={`px-2 py-0.5 text-[10px] ${getBadgeClass('blue', t.isDark)} rounded-lg hover:opacity-80 inline-flex items-center gap-1`}
                            >
                              <Zap size={10} /> {testingKeyId === k.id ? 'Testing...' : 'Test'}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteKey(k.id, k.label)}
                              className={`p-1 ${t.isDark ? 'text-rose-400 hover:bg-rose-950/50' : 'text-red-600 hover:bg-red-50'} rounded inline-flex items-center`}
                              title="Delete key"
                            >
                              <Trash2 size={12} />
                            </button>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {aiSettings && (
              <div className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2.5 items-end pt-3 border-t ${t.divider} text-xs font-mono`}>
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Rotation Mode</label>
                  <select
                    value={aiSettings.rotation_mode}
                    onChange={(e) => setAiSettings({ ...aiSettings, rotation_mode: e.target.value as any })}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  >
                    <option value="exhaust_first">Exhaust-First (Priority)</option>
                    <option value="round_robin">Round-Robin</option>
                  </select>
                </div>
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Provider Order</label>
                  <select
                    value={aiSettings.provider_order.join(',')}
                    onChange={(e) => setAiSettings({ ...aiSettings, provider_order: e.target.value.split(',') })}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  >
                    <option value="groq,gemini,openrouter">Groq → Gemini → OpenRouter</option>
                    <option value="gemini,groq,openrouter">Gemini → Groq → OpenRouter</option>
                    <option value="openrouter,groq,gemini">OpenRouter → Groq → Gemini</option>
                  </select>
                </div>
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Max Pages</label>
                  <select
                    value={aiSettings.max_pages <= 0 ? 'auto' : String(aiSettings.max_pages)}
                    onChange={(e) => {
                      const v = e.target.value;
                      if (v === 'auto') {
                        setAiSettings({ ...aiSettings, max_pages: 0, page_mode: 'auto' });
                      } else {
                        setAiSettings({ ...aiSettings, max_pages: Number(v), page_mode: 'manual' });
                      }
                    }}
                    className={`w-full ${t.input} px-2 py-1.5`}
                    title="Auto (Adaptive) sends all pages for <=14p PDFs and up to 16 scored pages for larger filings"
                  >
                    <option value="auto">Auto (Adaptive)</option>
                    {[6, 8, 10, 12, 14, 16, 18, 20].map((n) => (
                      <option key={n} value={String(n)}>Manual: {n} pages</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Delay (sec)</label>
                  <input
                    type="number"
                    min={0}
                    max={5}
                    step={0.5}
                    value={aiSettings.request_delay_sec}
                    onChange={(e) => setAiSettings({ ...aiSettings, request_delay_sec: Number(e.target.value) })}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  />
                </div>
                <div>
                  <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Workers (1–8)</label>
                  <input
                    type="number"
                    min={1}
                    max={8}
                    value={aiSettings.concurrency ?? 4}
                    onChange={(e) => setAiSettings({ ...aiSettings, concurrency: Number(e.target.value) })}
                    className={`w-full ${t.input} px-2 py-1.5`}
                  />
                </div>
                <div className={`flex flex-col gap-1 text-[10px] font-bold uppercase ${t.textSecondary}`}>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={aiSettings.smart_vision_routing}
                      onChange={(e) => setAiSettings({ ...aiSettings, smart_vision_routing: e.target.checked })}
                      className="accent-blue-600"
                    />
                    Smart Vision Routing
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={aiSettings.multimodal_enabled}
                      onChange={(e) => setAiSettings({ ...aiSettings, multimodal_enabled: e.target.checked })}
                      className="accent-blue-600"
                    />
                    Multimodal Scanned
                  </label>
                </div>
                <button
                  type="button"
                  onClick={handleSaveAiSettings}
                  disabled={savingAiCfg}
                  className={`px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase`}
                >
                  {savingAiCfg ? 'Saving...' : 'Save AI Settings'}
                </button>
              </div>
            )}
          </div>

          <div className={`${t.card} overflow-hidden`}>
            <div className={`p-3 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2`}>
              <div className={`text-xs font-bold uppercase ${t.textHeading}`}>
                Verification Explorer — {verBucket.toUpperCase()} ({verTotal.toLocaleString()})
              </div>
              <div className="flex flex-wrap gap-2 items-center text-xs font-mono">
                <CompanySearchInput
                  mode="filter"
                  value={verSearch}
                  onChange={setVerSearch}
                  onSelect={(sym) => {
                    setVerSearch(sym);
                  }}
                  onSubmit={() => fetchVerReports()}
                  placeholder="Search symbol/year..."
                  className="w-48"
                  inputClassName={`${t.input} py-1`}
                />
                <select
                  value={verErrorCode}
                  onChange={(e) => setVerErrorCode(e.target.value)}
                  className={`${t.input} px-2 py-1`}
                >
                  <option value="">All Error Codes</option>
                  <option value="alias_not_found">alias_not_found</option>
                  <option value="statement_not_found">statement_not_found</option>
                  <option value="comparative_mismatch">comparative_mismatch</option>
                  <option value="eps_consistency_mismatch">eps_consistency_mismatch</option>
                  <option value="period_column_ambiguous">period_column_ambiguous</option>
                  <option value="unit_mismatch">unit_mismatch</option>
                </select>
                <button
                  type="button"
                  onClick={fetchVerReports}
                  className={`px-2.5 py-1 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
                >
                  Filter
                </button>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead className={`${t.tableHeader} text-[10px] uppercase`}>
                  <tr>
                    <th className="px-3 py-2">Symbol</th>
                    <th className="px-3 py-2">Period</th>
                    <th className="px-3 py-2">Core Fields</th>
                    <th className="px-3 py-2">Method</th>
                    <th className="px-3 py-2">Blockers / AI Gate</th>
                    <th className="px-3 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {verReports.map((vr) => (
                    <tr key={vr.id} className={t.tableRowHover}>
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
                      <td className="px-3 py-2 text-right">
                        {vr.bucket !== 'complete' && (
                          <button
                            type="button"
                            onClick={() => handleRetrySingle(vr.id)}
                            disabled={retryingId === vr.id}
                            className={`px-2 py-0.5 ${getBadgeClass('blue', t.isDark)} rounded-lg text-[10px] font-bold uppercase hover:opacity-80`}
                          >
                            {retryingId === vr.id ? 'Retrying...' : 'AI Retry'}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={`${t.card} overflow-hidden`}>
            <div className={`p-3 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2`}>
              <button
                type="button"
                onClick={() => setShowErrorPanel((v) => !v)}
                className={`text-xs font-bold uppercase ${t.textHeading} flex items-center gap-2 hover:text-blue-500`}
              >
                <AlertCircle size={14} className={t.isDark ? 'text-rose-400' : 'text-red-600'} />
                Persistent Error Log ({errorTotalUnresolved} unresolved) {showErrorPanel ? '▲' : '▼'}
              </button>
              <div className="flex flex-wrap gap-2 items-center text-[10px] font-mono">
                <label className={`flex items-center gap-1 cursor-pointer font-bold uppercase ${t.textSecondary}`}>
                  <input
                    type="checkbox"
                    checked={errUnresolvedOnly}
                    onChange={(e) => setErrUnresolvedOnly(e.target.checked)}
                    className="accent-blue-600"
                  />
                  Unresolved Only
                </label>
                <select
                  value={errSource}
                  onChange={(e) => setErrSource(e.target.value)}
                  className={`${t.input} px-1.5 py-1`}
                >
                  <option value="">All Sources</option>
                  <option value="tier3_backfill">tier3_backfill</option>
                  <option value="qualitative_scan">qualitative_scan</option>
                  <option value="key_pool">key_pool</option>
                </select>
                <CompanySearchInput
                  mode="select"
                  value={errTicker}
                  onChange={setErrTicker}
                  onSelect={(sym) => {
                    setErrTicker(sym);
                  }}
                  onSubmit={() => fetchErrorLogs()}
                  placeholder="Ticker..."
                  showIcon={false}
                  uppercase
                  className="w-32"
                  inputClassName={`${t.input} py-1`}
                />
                <button
                  type="button"
                  onClick={fetchErrorLogs}
                  className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}
                >
                  Refresh
                </button>
                <a
                  href={`/api/system/error-logs/export?format=json&unresolved_only=${errUnresolvedOnly}`}
                  download="cse_error_logs.json"
                  className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}
                >
                  Export JSON
                </a>
                <button
                  type="button"
                  onClick={async () => {
                    await fetch('/api/system/error-logs/clear?resolved_only=true', { method: 'DELETE' });
                    fetchErrorLogs();
                  }}
                  className={`px-2 py-1 ${t.secondaryBtn} font-bold uppercase`}
                >
                  Clear Resolved
                </button>
              </div>
            </div>

            {showErrorPanel && (
              <div className="p-3 space-y-2.5">
                {Object.keys(errorSummary).length > 0 && (
                  <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                    <button
                      type="button"
                      onClick={() => setErrType('')}
                      className={`px-2 py-0.5 border rounded-lg font-bold ${errType === '' ? t.tabActive : t.tabInactive}`}
                    >
                      All Types
                    </button>
                    {Object.entries(errorSummary).map(([etype, cnt]) => (
                      <button
                        key={etype}
                        type="button"
                        onClick={() => setErrType(errType === etype ? '' : etype)}
                        className={`px-2 py-0.5 rounded-lg font-bold ${
                          errType === etype
                            ? 'bg-rose-600 text-white border border-rose-600'
                            : getBadgeClass('red', t.isDark)
                        }`}
                      >
                        {etype}: {String(cnt)}
                      </button>
                    ))}
                  </div>
                )}

                <div className={`overflow-x-auto max-h-80 overflow-y-auto border ${t.divider} rounded-lg`}>
                  <table className="w-full text-left text-[11px] font-mono">
                    <thead className={`${t.tableHeader} text-[10px] uppercase sticky top-0`}>
                      <tr>
                        <th className="px-2.5 py-1.5">Time</th>
                        <th className="px-2.5 py-1.5">Ticker / Period</th>
                        <th className="px-2.5 py-1.5">Stage</th>
                        <th className="px-2.5 py-1.5">Key / Model</th>
                        <th className="px-2.5 py-1.5">Error Type</th>
                        <th className="px-2.5 py-1.5">Error Message</th>
                        <th className="px-2.5 py-1.5 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className={`divide-y ${t.divider}`}>
                      {errorLogs.length === 0 ? (
                        <tr>
                          <td colSpan={7} className={`px-3 py-6 text-center ${t.textMuted}`}>
                            No matching error logs.
                          </td>
                        </tr>
                      ) : (
                        errorLogs.map((el) => {
                          const isExp = expandedErrId === el.id;
                          return (
                            <tr
                              key={el.id}
                              onClick={() => setExpandedErrId(isExp ? null : el.id)}
                              className={`${t.tableRowHover} cursor-pointer`}
                            >
                              <td className={`px-2.5 py-1.5 whitespace-nowrap ${t.textMuted}`}>
                                {formatColomboTime(el.created_at)}
                              </td>
                              <td className={`px-2.5 py-1.5 whitespace-nowrap font-bold ${t.textPrimary}`}>
                                {el.ticker ? `${el.ticker} ${el.period_label || ''}` : el.source}
                              </td>
                              <td className={`px-2.5 py-1.5 whitespace-nowrap ${t.textSecondary}`}>{el.stage}</td>
                              <td className={`px-2.5 py-1.5 whitespace-nowrap ${t.textMuted}`}>
                                {el.key_label || el.provider || '-'} {el.model ? `(${el.model})` : ''}
                              </td>
                              <td className="px-2.5 py-1.5 whitespace-nowrap">
                                <StatusBadge variant="red" className="text-[9px]">{el.error_type}</StatusBadge>
                              </td>
                              <td className={`px-2.5 py-1.5 ${t.textSecondary} ${isExp ? 'whitespace-pre-wrap break-all' : 'max-w-xs truncate'}`}>
                                {el.error_message}
                              </td>
                              <td className="px-2.5 py-1.5 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                                {!el.resolved ? (
                                  <button
                                    type="button"
                                    onClick={async () => {
                                      await fetch(`/api/system/error-logs/${el.id}/resolve`, { method: 'POST' });
                                      fetchErrorLogs();
                                    }}
                                    className={`px-2 py-0.5 ${getBadgeClass('emerald', t.isDark)} rounded text-[9px] font-bold uppercase hover:opacity-80`}
                                  >
                                    Mark Resolved
                                  </button>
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
            )}
          </div>
        </div>
      )}

      {activeSubTab === 'quality_audit' && (
        <DataQualityAuditPanel onInspectSymbol={onOpenExplorer} />
      )}

      {activeSubTab === 'companies' && (
      <>

      {status && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <KpiCard label="Universe" value={status.summary.total_companies} subtext="Active Common" />
          <KpiCard label="Annual Saved" value={status.summary.annual_reports_saved} subtext="Reports" tone="blue" />
          <KpiCard label="Quarterly Saved" value={status.summary.quarterly_reports_saved} subtext="Interim Filings" tone="blue" />
          <KpiCard label="TTM Available" value={status.summary.ttm_available_companies} subtext="4-Quarter Series" tone="emerald" />
          <KpiCard label="Units Confirmed" value={status.summary.units_confirmed_reports} subtext="Checked Reports" />
          <KpiCard
            label="Rating Eligible"
            value={status.summary.rating_eligible_companies}
            subtext={`${status.summary.technical_only_companies} Technical Only`}
            tone="emerald"
          />
        </div>
      )}

      {error && (
        <div className={`p-2.5 ${getBadgeClass('red', t.isDark)} rounded-xl text-[11px] font-mono flex items-center gap-2`}>
          <AlertCircle size={14} className="shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {status && status.failed_jobs.length > 0 && (
        <div className={`${t.card} border ${t.isDark ? 'border-rose-500/40' : 'border-rose-200'} overflow-hidden`}>
          <div className={`p-3 ${getBadgeClass('red', t.isDark)} border-b flex justify-between items-center`}>
            <h3 className="text-xs font-bold uppercase">
              Failed Ingestion Jobs ({status.failed_jobs.length})
            </h3>
          </div>
          <div className="overflow-x-auto max-h-60">
            <table className="w-full text-left">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                <tr>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Filing</th>
                  <th className="px-3 py-2 text-right">Attempts</th>
                  <th className="px-3 py-2">Error</th>
                </tr>
              </thead>
              <tbody className={`text-[11px] font-mono divide-y ${t.divider}`}>
                {status.failed_jobs.map((job) => (
                  <tr key={job.id} className={t.tableRowHover}>
                    <td className={`px-3 py-2 font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`}>{job.symbol}</td>
                    <td className={`px-3 py-2 ${t.textPrimary}`}>{job.report_type}</td>
                    <td className={`px-3 py-2 max-w-xs truncate ${t.textSecondary}`}>
                      {job.file_text || job.report_path}
                    </td>
                    <td className={`px-3 py-2 text-right ${t.textPrimary}`}>{job.attempts}</td>
                    <td className={`px-3 py-2 ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>{job.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className={`${t.card} overflow-hidden`}>
        <div className={`p-3 ${t.cardHeader} flex flex-wrap items-center justify-between gap-3`}>
          <CompanySearchInput
            mode="filter"
            value={search}
            onChange={setSearch}
            onSelect={(sym) => setSearch(sym)}
            placeholder="Filter symbol, company, sector..."
            className="w-full sm:w-72"
            inputClassName={`${t.input} py-1.5`}
          />
          <div className="flex flex-wrap gap-1">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'spsl20', label: 'S&P SL20' },
                { id: 'eligible', label: 'Rating Eligible' },
                { id: 'technical', label: 'Ineligible / Tech' },
                { id: 'review', label: 'Needs Review' },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                onClick={() => setFilterMode(f.id)}
                className={`px-2.5 py-1 text-[10px] font-bold uppercase border rounded-lg ${
                  filterMode === f.id ? t.tabActive : t.tabInactive
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
              <tr>
                <th className="px-3 py-2">Symbol</th>
                <th className="px-3 py-2">Company</th>
                <th className="px-3 py-2">Sector</th>
                <th className="px-3 py-2 text-center">Annual Saved</th>
                <th className="px-3 py-2 text-center">Quarterly Saved</th>
                <th className="px-3 py-2 text-center">TTM Available</th>
                <th className="px-3 py-2 text-center">Units Confirmed</th>
                <th className="px-3 py-2 text-center">Rating Eligible</th>
                <th className="px-3 py-2">Signal</th>
                <th className="px-3 py-2 text-right">Review</th>
              </tr>
            </thead>
            <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
              {coverageRows.slice(0, 200).map((row) => (
                <tr key={row.symbol} className={t.tableRowHover}>
                  <td className={`px-3 py-2 font-bold ${t.isDark ? 'text-blue-400' : 'text-blue-600'} whitespace-nowrap`}>
                    {row.symbol}
                    {row.is_sp_sl20 && (
                      <StatusBadge variant="blue" className="ml-1.5 text-[9px]">SL20</StatusBadge>
                    )}
                  </td>
                  <td className={`px-3 py-2 ${t.textPrimary} max-w-[200px] truncate`}>{row.name}</td>
                  <td className={`px-3 py-2 text-[11px] ${t.textMuted} max-w-[140px] truncate`}>
                    {row.sector}
                  </td>
                  <td className={`px-3 py-2 text-center font-bold ${t.textPrimary}`}>
                    {row.annual_reports_saved}
                  </td>
                  <td className={`px-3 py-2 text-center font-bold ${t.textPrimary}`}>
                    {row.quarterly_reports_saved}
                  </td>
                  <td className="px-3 py-2 text-center">
                    <StatusBadge variant={row.ttm_available ? 'emerald' : 'slate'} className="text-[9px]">
                      {row.ttm_available ? 'Yes' : 'No'}
                    </StatusBadge>
                  </td>
                  <td className="px-3 py-2 text-center">
                    {row.units_confirmed_count > 0 ? (
                      <span className={`${t.isDark ? 'text-emerald-400' : 'text-emerald-700'} font-bold`}>
                        {row.units_confirmed_count}
                      </span>
                    ) : (
                      <span className={t.textMuted}>0</span>
                    )}
                    {row.needs_review_count > 0 && (
                      <span className={`ml-1 text-[9px] ${t.isDark ? 'text-rose-400' : 'text-red-600'}`}>
                        ({row.needs_review_count} rev)
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-center">
                    <StatusBadge variant={row.rating_eligible ? 'emerald' : 'amber'} className="text-[9px]">
                      {row.rating_eligible ? 'Eligible' : 'No'}
                    </StatusBadge>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {row.rating_eligible ? (
                      <span className={`font-bold ${t.textPrimary}`}>{row.rating}</span>
                    ) : row.technical_only ? (
                      <span className={`text-[10px] ${t.textSecondary}`}>
                        Tech: {row.momentum_label || 'Neutral'}
                      </span>
                    ) : (
                      <span className={`text-[10px] ${t.textMuted}`}>Insufficient data</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button
                      onClick={() => onOpenExplorer(row.symbol)}
                      className={`inline-flex items-center gap-1 px-2 py-1 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
                    >
                      Reports <ExternalLink size={10} />
                    </button>
                  </td>
                </tr>
              ))}
              {!loading && coverageRows.length === 0 && (
                <tr>
                  <td colSpan={10} className={`px-4 py-8 text-center ${t.textMuted} text-[11px] uppercase`}>
                    No matching companies in coverage table
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
        </>
      )}
    </PageShell>
  );
}
