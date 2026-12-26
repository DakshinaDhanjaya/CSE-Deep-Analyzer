import { Fragment, useEffect, useState } from 'react';
import { Activity, Key, Loader2, Plus, RefreshCw, RotateCcw, Trash2, Zap } from 'lucide-react';
import type {
  AiControlSettings,
  ApiKeyPoolItem,
  ApiPoolShiftEvent,
  ApiPoolSummary,
} from '../types.js';
import { formatColomboTime } from '../lib/utils.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import type { OpsJobSnapshot } from '../lib/useOpsJobs.js';
import { JobStatusPill } from './ActiveJobsBar.js';
import { InlineActionFeedback, type InlineFeedbackItem } from './ui/InlineActionFeedback.js';
import { AuditDrawer, MetricLabel } from './ui/MetricHelp.js';
import { KpiCard, StatusBadge } from './ui/PagePrimitives.js';

export type AiProvider = 'gemini' | 'groq' | 'openrouter' | 'cerebras' | 'mistral' | 'sambanova';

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
  groq: ['openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3.8-27b'],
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

function fmtCompactTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function liveCooldownSec(iso: string | null | undefined, nowMs: number): number {
  if (!iso) return 0;
  const target = Date.parse(iso);
  if (Number.isNaN(target)) return 0;
  return Math.max(0, Math.floor((target - nowMs) / 1000));
}

function shortModelName(model: string): string {
  const clean = model.replace(/:free$/, '').replace(/^.*\//, '');
  return clean.length > 20 ? `${clean.slice(0, 18)}…` : clean;
}

export default function ApiPoolPanel({
  apiKeys,
  poolSummary,
  recentShifts,
  aiSettings,
  setAiSettings,
  verifyJob,
  verifyBusy,
  onVerifyAll,
  onReenableAll,
  onCleanupDisabled,
  onRefresh,
  onSaveSettings,
  savingAiCfg,
  verifyFeedback,
  onDismissVerifyFeedback,
  settingsFeedback,
  onDismissSettingsFeedback,
}: {
  apiKeys: ApiKeyPoolItem[];
  poolSummary: ApiPoolSummary | null;
  recentShifts: ApiPoolShiftEvent[];
  aiSettings: AiControlSettings | null;
  setAiSettings: (next: AiControlSettings) => void;
  verifyJob?: OpsJobSnapshot;
  verifyBusy: boolean;
  onVerifyAll: (exhaustedOnly: boolean) => void;
  onReenableAll: () => Promise<void>;
  onCleanupDisabled: () => Promise<void>;
  onRefresh: () => void;
  onSaveSettings: () => Promise<void>;
  savingAiCfg: boolean;
  verifyFeedback?: InlineFeedbackItem;
  onDismissVerifyFeedback: () => void;
  settingsFeedback?: InlineFeedbackItem;
  onDismissSettingsFeedback: () => void;
}) {
  const t = useThemeTokens();
  const [newProvider, setNewProvider] = useState<AiProvider>('gemini');
  const [providerManual, setProviderManual] = useState(false);
  const [newLabel, setNewLabel] = useState('');
  const [labelEdited, setLabelEdited] = useState(false);
  const [newKey, setNewKey] = useState('');
  const [newModel, setNewModel] = useState(MODEL_PRESETS.gemini[0]);
  const [useCustomAddModel, setUseCustomAddModel] = useState(false);
  const [newPriority, setNewPriority] = useState(1);
  const [addFeedback, setAddFeedback] = useState<InlineFeedbackItem | null>(null);
  const [keyFeedback, setKeyFeedback] = useState<Record<number, InlineFeedbackItem>>({});
  const [testingKeyId, setTestingKeyId] = useState<number | null>(null);
  const [fetchingModelsKeyId, setFetchingModelsKeyId] = useState<number | null>(null);
  const [liveModelsByKey, setLiveModelsByKey] = useState<Record<number, string[]>>({});
  const [editingCustomModelKeyId, setEditingCustomModelKeyId] = useState<number | null>(null);
  const [customModelDraft, setCustomModelDraft] = useState('');
  const [reenabling, setReenabling] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const hasLiveCooldown = apiKeys.some(
    (k) =>
      liveCooldownSec(k.cooldown_until, nowMs) > 0 ||
      (k.model_states || []).some((ms) => liveCooldownSec(ms.cooldown_until, nowMs) > 0),
  );

  // Live 1s ticking countdown ONLY when at least one key/model is actively cooling down
  useEffect(() => {
    if (!hasLiveCooldown) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [hasLiveCooldown]);

  const handleAddKey = async (e: any) => {
    e.preventDefault();
    if (!newKey.trim()) return;
    setAddFeedback({ state: 'running', action: 'Saving key…' });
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
      setAddFeedback({
        state: 'success',
        summary: `Added ${d.item.label} (${d.item.masked_key}) — RPD Auto (${d.item.daily_request_limit})`,
        updatedAt: Date.now(),
      });
      onRefresh();
    } catch (err: any) {
      setAddFeedback({ state: 'error', summary: err.message || 'Failed to add key', updatedAt: Date.now() });
    }
  };

  const handleToggleKey = async (item: ApiKeyPoolItem) => {
    try {
      const res = await fetch(`/api/extraction/ai-keys/${item.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !item.enabled }),
      });
      const d = await res.json().catch(() => ({} as any));
      const newSt = d?.item?.last_status as string | undefined;
      setKeyFeedback((prev) => ({
        ...prev,
        [item.id]: {
          state: newSt === 'invalid_key' ? 'error' : 'success',
          summary: item.enabled
            ? 'Disabled'
            : newSt === 'invalid_key'
              ? 'Enabled flag set · still invalid_key (click Verify)'
              : 'Enabled & ready',
          updatedAt: Date.now(),
        },
      }));
      onRefresh();
    } catch {
      // ignore
    }
  };

  const handleTestKey = async (keyId: number) => {
    setTestingKeyId(keyId);
    setKeyFeedback((prev) => ({ ...prev, [keyId]: { state: 'running', action: 'Verifying…' } }));
    try {
      const res = await fetch(`/api/extraction/ai-keys/${keyId}/test`, { method: 'POST' });
      const d = await res.json();
      const latTxt = typeof d.latency_ms === 'number' ? ` (${d.latency_ms}ms)` : '';
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: d.ok
          ? { state: 'success', summary: `Healthy · Ready${latTxt}`, updatedAt: Date.now() }
          : { state: 'error', summary: `${d.last_error || d.error || 'Verification failed'}${latTxt}`, updatedAt: Date.now() },
      }));
      onRefresh();
    } catch (err: any) {
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'error', summary: err.message || 'Key test failed', updatedAt: Date.now() },
      }));
    } finally {
      setTestingKeyId(null);
    }
  };

  const handleDeleteKey = async (keyId: number, label?: string) => {
    if (!window.confirm(`Delete API key "${label || `#${keyId}`}"?`)) return;
    try {
      const res = await fetch(`/api/ai/keys/${keyId}`, { method: 'DELETE' });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Failed to delete key');
      onRefresh();
    } catch (err: any) {
      setKeyFeedback((prev) => ({
        ...prev,
        [keyId]: { state: 'error', summary: err.message || 'Delete failed', updatedAt: Date.now() },
      }));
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
      onRefresh();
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

  const totKeys = poolSummary?.total_keys ?? apiKeys.length;
  const readyKeys = poolSummary?.ready_keys ?? apiKeys.filter((k) => k.enabled && k.last_status === 'ready').length;
  const cdKeys = poolSummary?.cooldown_keys ?? 0;
  const exKeys = poolSummary?.exhausted_keys ?? 0;
  const invKeys = poolSummary?.invalid_keys ?? 0;
  const reqToday = poolSummary?.requests_today ?? apiKeys.reduce((s, k) => s + (k.requests_today || 0), 0);
  const reqTotal = poolSummary?.requests_total ?? apiKeys.reduce((s, k) => s + (k.requests_total ?? k.requests_today ?? 0), 0);
  const tokToday = poolSummary?.total_tokens_today ?? apiKeys.reduce((s, k) => s + (k.tokens_today || 0), 0);
  const pTokToday = poolSummary?.prompt_tokens_today ?? apiKeys.reduce((s, k) => s + (k.prompt_tokens_today || 0), 0);
  const oTokToday = poolSummary?.output_tokens_today ?? apiKeys.reduce((s, k) => s + (k.output_tokens_today || 0), 0);
  const nextActive = poolSummary?.next_active;

  return (
    <div className="space-y-4">
      {/* 1. Pool Summary KPI Strip (Requests + Tokens Restored!) */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 tabular-nums">
        <KpiCard
          label={<MetricLabel label="Active / Ready Keys" term="ready keys" customHelp="Healthy enabled keys ready for immediate routing; cooldown, exhausted, and invalid keys are counted separately." />}
          value={`${readyKeys} / ${totKeys}`}
          subtext={[
            cdKeys > 0 ? `${cdKeys} cooldown` : null,
            exKeys > 0 ? `${exKeys} exhausted` : null,
            invKeys > 0 ? `${invKeys} invalid` : null,
          ].filter(Boolean).join(' · ') || 'All healthy'}
          tone={readyKeys > 0 ? 'emerald' : 'amber'}
        />
        <KpiCard
          label={<MetricLabel label="Requests Used" term="requests used" customHelp="Successful API calls executed today and cumulatively across all keys and models." />}
          value={reqToday.toLocaleString()}
          subtext={`Total: ${reqTotal.toLocaleString()} req`}
          tone="blue"
        />
        <KpiCard
          label={<MetricLabel label="Tokens Used (Today)" term="tokens used" customHelp="Real provider token usage (with char/4 fallback if omitted) broken down into Input (prompt) and Output (completion) tokens." />}
          value={fmtCompactTokens(tokToday)}
          subtext={`${tokToday.toLocaleString()} · In ${fmtCompactTokens(pTokToday)} · Out ${fmtCompactTokens(oTokToday)}`}
          tone="blue"
        />
        <KpiCard
          label={<MetricLabel label="Active Routing Target" term="active route" customHelp="The exact (Key, Model) pair next in line based on priority, rotation mode, and cooldown isolation." />}
          value={nextActive ? nextActive.label : 'None Ready'}
          subtext={nextActive ? `${nextActive.provider.toUpperCase()} · ${shortModelName(nextActive.model)}` : 'Re-enable or verify keys'}
          tone={nextActive ? 'emerald' : 'amber'}
        />
      </div>

      {/* 2. Restored Action Toolbar */}
      <div className={`${t.subCard} p-3 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className={`text-xs font-bold uppercase tracking-wider ${t.textHeading} flex items-center gap-1.5`}>
            <Key size={13} className="text-blue-500" /> AI Provider &amp; 2D Key×Model Rotation Pool
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <JobStatusPill job={verifyJob} />
            {apiKeys.length > 0 && (
              <button
                type="button"
                onClick={() => onVerifyAll(false)}
                disabled={verifyBusy}
                title="Probes every key with a tiny check to verify health & quota availability."
                className={`px-3 py-1.5 ${t.primaryBtn} text-[10px] font-bold uppercase flex items-center gap-1.5 disabled:opacity-50`}
              >
                <RefreshCw size={11} className={verifyBusy ? 'animate-spin' : ''} />
                {verifyBusy ? 'Verifying…' : 'Enable & Verify All Keys'}
              </button>
            )}
            <button
              type="button"
              disabled={reenabling || apiKeys.length === 0}
              onClick={async () => {
                setReenabling(true);
                try {
                  await onReenableAll();
                } finally {
                  setReenabling(false);
                }
              }}
              title="Clears quota cooldowns and re-enables paused keys after quota reset."
              className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center gap-1.5 disabled:opacity-50`}
            >
              <RotateCcw size={11} className={reenabling ? 'animate-spin' : ''} />
              Re-enable All
            </button>
            {apiKeys.some((k) => !k.enabled || k.last_status !== 'ready') && (
              <button
                type="button"
                onClick={() => onVerifyAll(true)}
                disabled={verifyBusy}
                title="Re-enable and test only exhausted, rate-limited, or failed keys"
                className={`px-2.5 py-1.5 ${getBadgeClass('amber', t.isDark)} text-[10px] font-bold uppercase rounded-[var(--r-btn)] flex items-center gap-1 disabled:opacity-50`}
              >
                <Zap size={11} /> Re-check Exhausted
              </button>
            )}
            {apiKeys.some((k) => !k.enabled && k.last_status !== 'quota_exhausted') && (
              <button
                type="button"
                onClick={() => void onCleanupDisabled()}
                className={`px-2.5 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}
              >
                Cleanup Disabled
              </button>
            )}
            <button type="button" onClick={onRefresh} className={`px-2.5 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}>
              Refresh
            </button>
          </div>
        </div>

        {verifyFeedback && (
          <InlineActionFeedback variant="card" item={verifyFeedback} onDismiss={onDismissVerifyFeedback} />
        )}

        {/* Add Key Form (Preserved 100%) */}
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
                    if (!labelEdited) setNewLabel(nextSequentialLabel(detected, apiKeys));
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
                <input type="text" value={newModel} onChange={(e) => setNewModel(e.target.value)} placeholder="Custom ID" className={`w-full ${t.input} px-2 py-1.5`} />
                <button type="button" onClick={() => { setUseCustomAddModel(false); setNewModel(MODEL_PRESETS[newProvider][0]); }} className={`px-2 py-1 ${t.secondaryBtn} text-[10px]`}>List</button>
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
                {MODEL_PRESETS[newProvider].map((m) => <option key={m} value={m}>{m}</option>)}
                <option value="__custom__">+ Custom model ID...</option>
              </select>
            )}
          </div>
          <div>
            <label className={`block text-[10px] font-bold uppercase ${t.textMuted} mb-1`}>Priority (RPD Auto)</label>
            <input type="number" min={1} max={10} value={newPriority} onChange={(e) => setNewPriority(Number(e.target.value))} className={`w-full ${t.input} px-2 py-1.5`} />
          </div>
          <button type="submit" className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase flex items-center justify-center gap-1`}>
            <Plus size={12} /> Add Key
          </button>
        </form>
        {addFeedback && <InlineActionFeedback item={addFeedback} onDismiss={() => setAddFeedback(null)} />}

        {/* 3. Per-Key Usage & 2D (Key × Model) Shift Matrix */}
        <div className="overflow-x-auto border border-[var(--border-subtle)] rounded-lg">
          <table className="w-full text-left text-xs font-mono tabular-nums">
            <thead className="bg-[var(--bg-surface)] text-[var(--text-muted)] border-b border-[var(--border-subtle)] text-[10px] uppercase">
              <tr>
                <th className="px-2.5 py-2">Key</th>
                <th className="px-2.5 py-2">Active Model &amp; Slots</th>
                <th className="px-2.5 py-2">Requests (RPD)</th>
                <th className="px-2.5 py-2">Tokens (In / Out)</th>
                <th className="px-2.5 py-2">Status</th>
                <th className="px-2.5 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className={`divide-y ${t.divider}`}>
              {apiKeys.length === 0 ? (
                <tr><td colSpan={6} className={`px-3 py-6 text-center ${t.textMuted}`}>No API keys configured yet.</td></tr>
              ) : (
                apiKeys.map((k) => {
                  const limitSrc = (k.limit_source || (k.limit_requests_header ? 'header' : 'default')) as string;
                  const limit = k.effective_daily_limit ?? k.limit_requests_header ?? k.daily_request_limit;
                  const used = k.remaining_requests_header != null && limitSrc === 'header' && limit > 0
                    ? Math.max(0, limit - k.remaining_requests_header)
                    : k.requests_today;
                  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
                  const cdRem = liveCooldownSec(k.cooldown_until, nowMs);
                  const kf = keyFeedback[k.id];
                  const isPaused = k.last_status !== 'invalid_key' && (!k.enabled || k.last_status !== 'ready' || cdRem > 0);
                  const readySlots = k.ready_model_count ?? (k.model_states || []).filter((m) => m.status === 'ready').length;
                  const totalSlots = k.total_model_count ?? (k.model_states || []).length;
                  const srcMeta =
                    limitSrc === 'header'
                      ? { label: 'Header', tone: 'emerald' as const, tip: 'Live daily request limit reported directly by API response headers.' }
                      : limitSrc === 'observed_rpd'
                        ? { label: 'Obs. RPD', tone: 'amber' as const, tip: 'Daily quota hit today on this model; auto-resets at Sri Lanka midnight (00:00 SLT).' }
                        : limitSrc === 'manual'
                          ? { label: 'Manual', tone: 'blue' as const, tip: 'User-configured daily request cap.' }
                          : { label: 'Est. Free', tone: 'slate' as const, tip: 'Baseline per-model free-tier estimate (provider does not expose RPD headers).' };

                  return (
                    <Fragment key={k.id}>
                      <tr className={t.tableRowHover}>
                        <td className="px-2.5 py-2 whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-bold uppercase text-[10px] ${t.textPrimary}`}>{k.provider}</span>
                            <span className={t.textPrimary}>{k.label}</span>
                          </div>
                          <div className={`text-[10px] ${t.textMuted}`}>
                            {k.masked_key}
                            {totalSlots > 0 ? ` · ${readySlots}/${totalSlots} models ready` : ''}
                            {typeof k.last_latency_ms === 'number' ? ` · ${k.last_latency_ms}ms` : ''}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 min-w-[240px] space-y-1.5">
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
                                  if (e.target.value === '__custom__') {
                                    setEditingCustomModelKeyId(k.id);
                                    setCustomModelDraft(k.model);
                                  } else {
                                    void handleChangeKeyModel(k.id, e.target.value);
                                  }
                                }}
                                className={`${t.input} px-1.5 py-0.5 text-[10px] max-w-[185px]`}
                              >
                                {Array.from(new Set([k.model, ...(MODEL_PRESETS[k.provider] || []), ...(liveModelsByKey[k.id] || [])])).map((m) => (
                                  <option key={m} value={m}>{m}</option>
                                ))}
                                <option value="__custom__">+ Custom model ID...</option>
                              </select>
                              <button type="button" onClick={() => void handleFetchKeyModels(k.id)} disabled={fetchingModelsKeyId === k.id} title="Fetch live models" className={`px-1.5 py-0.5 ${t.secondaryBtn} text-[9px]`}>
                                {fetchingModelsKeyId === k.id ? '…' : 'Fetch'}
                              </button>
                            </div>
                          )}
                          {k.auto_rotated_from && (
                            <div className={`text-[9px] ${t.isDark ? 'text-amber-400' : 'text-amber-700'}`}>
                              Auto-rotated from {k.auto_rotated_from}
                            </div>
                          )}
                          {/* Per-Model Status Chips (2D Key×Model visibility) */}
                          {(k.model_states || []).length > 0 && (
                            <div className="flex flex-wrap gap-1">
                              {(k.model_states || []).slice(0, 5).map((ms) => {
                                const mCd = liveCooldownSec(ms.cooldown_until, nowMs);
                                const mLim = ms.model_daily_limit ?? limit;
                                const mSrc = ms.limit_source || 'default';
                                const chipVariant =
                                  ms.status === 'quota_exhausted' || ms.status === 'invalid_key'
                                    ? 'rose'
                                    : mCd > 0 || ms.status === 'rate_limited' || ms.status === 'error'
                                      ? 'amber'
                                      : ms.is_active
                                        ? 'emerald'
                                        : 'slate';
                                return (
                                  <span
                                    key={ms.model}
                                    title={`${ms.model} (${ms.supports_vision ? 'Vision + Text' : 'Text-only'}) — ${ms.status}${mCd > 0 ? ` (${mCd}s)` : ''} · ${ms.requests_today}/${mLim} req [${mSrc}] · ${ms.tokens_today.toLocaleString()} tok (In ${ms.prompt_tokens_today.toLocaleString()} / Out ${ms.output_tokens_today.toLocaleString()})`}
                                    className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[var(--r-badge)] text-[8.5px] border ${
                                      chipVariant === 'emerald'
                                        ? t.isDark ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300' : 'bg-emerald-50 border-emerald-300 text-emerald-800'
                                        : chipVariant === 'amber'
                                          ? t.isDark ? 'bg-amber-500/15 border-amber-500/35 text-amber-300' : 'bg-amber-50 border-amber-300 text-amber-800'
                                          : chipVariant === 'rose'
                                            ? t.isDark ? 'bg-rose-500/15 border-rose-500/35 text-rose-300' : 'bg-rose-50 border-rose-300 text-rose-800'
                                            : t.isDark ? 'bg-white/5 border-white/10 text-slate-400' : 'bg-slate-100 border-slate-200 text-slate-600'
                                    }`}
                                  >
                                    <span>{shortModelName(ms.model)}</span>
                                    {ms.supports_vision === false && k.provider === 'gemini' && (
                                      <span className="opacity-70 text-[7.5px] uppercase">Text</span>
                                    )}
                                    {mCd > 0 && <span className="font-bold">RPM {mCd}s</span>}
                                    {ms.status === 'quota_exhausted' && <span className="font-bold">RPD</span>}
                                  </span>
                                );
                              })}
                            </div>
                          )}
                        </td>
                        <td className="px-2.5 py-2 min-w-[145px]">
                          <div className={`flex items-center justify-between gap-1 text-[10px] ${t.textSecondary}`}>
                            <span className="font-bold">{used}/{limit} req</span>
                            <span
                              title={srcMeta.tip}
                              className={`px-1 rounded text-[8px] font-bold uppercase whitespace-nowrap ${getBadgeClass(srcMeta.tone, t.isDark)}`}
                            >
                              {srcMeta.label}
                            </span>
                          </div>
                          <div className={`h-1.5 ${t.isDark ? 'bg-slate-800' : 'bg-slate-200'} rounded-full overflow-hidden mt-1`}>
                            <div className="h-full bg-blue-500" style={{ width: `${pct}%` }} />
                          </div>
                          <div className={`text-[9px] mt-0.5 ${t.textMuted}`}>
                            Total: {(k.requests_total ?? k.requests_today).toLocaleString()}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 whitespace-nowrap">
                          <div className={`text-[11px] font-bold ${t.textPrimary}`}>
                            {fmtCompactTokens(k.tokens_today || 0)}{' '}
                            <span className={`font-normal text-[9.5px] ${t.textMuted}`}>({(k.tokens_today || 0).toLocaleString()})</span>
                          </div>
                          <div className={`text-[9.5px] ${t.textMuted}`}>
                            In {fmtCompactTokens(k.prompt_tokens_today || 0)} · Out {fmtCompactTokens(k.output_tokens_today || 0)}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 max-w-[200px]">
                          <StatusBadge
                            variant={
                              k.last_status === 'invalid_key' || k.last_status === 'quota_exhausted'
                                ? 'red'
                                : !k.enabled
                                  ? 'slate'
                                  : cdRem > 0 || k.last_status === 'rate_limited'
                                    ? 'amber'
                                    : k.last_status === 'ready'
                                      ? 'emerald'
                                      : 'red'
                            }
                          >
                            {k.last_status === 'invalid_key'
                              ? 'Invalid Key'
                              : k.last_status === 'quota_exhausted'
                                ? 'Quota Exhausted'
                                : !k.enabled
                                  ? 'Disabled'
                                  : cdRem > 0
                                    ? `Cooldown ${cdRem}s`
                                    : k.last_status}
                          </StatusBadge>
                          {k.last_error && k.last_status !== 'ready' && (
                            <div className={`text-[9.5px] mt-1 break-words leading-tight ${t.isDark ? 'text-rose-400' : 'text-red-600'}`} title={k.last_error}>
                              {k.last_error}
                            </div>
                          )}
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap space-x-1">
                          {isPaused && (
                            <button type="button" onClick={() => void handleToggleKey({ ...k, enabled: false })} className={`px-2 py-0.5 text-[10px] ${t.secondaryBtn}`}>
                              Re-enable
                            </button>
                          )}
                          <button type="button" onClick={() => void handleToggleKey(k)} className={`px-2 py-0.5 text-[10px] ${t.secondaryBtn}`}>
                            {k.enabled ? 'Disable' : 'Enable'}
                          </button>
                          <button type="button" onClick={() => void handleTestKey(k.id)} disabled={testingKeyId === k.id} className={`px-2 py-0.5 text-[10px] ${getBadgeClass('blue', t.isDark)} rounded-[var(--r-btn)] inline-flex items-center gap-1`}>
                            {testingKeyId === k.id ? <Loader2 size={10} className="animate-spin" /> : <Zap size={10} />}
                            Verify
                          </button>
                          <button type="button" onClick={() => void handleDeleteKey(k.id, k.label)} aria-label={`Delete key ${k.label}`} className={`p-1 ${t.isDark ? 'text-rose-400' : 'text-red-600'} rounded inline-flex`}>
                            <Trash2 size={12} />
                          </button>
                        </td>
                      </tr>
                      {kf && (
                        <tr>
                          <td colSpan={6} className="px-2.5 py-1">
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

        {/* 4. Compact Collapsible Recent Failover & Shift Activity */}
        <AuditDrawer
          title="Recent Failover & Shift Activity"
          countLabel={`${recentShifts.length} events`}
          defaultOpen={false}
          rightMeta="Cross-key & intra-key model shift audit trail"
        >
          {recentShifts.length === 0 ? (
            <div className={`text-[10px] font-mono py-2 ${t.textMuted}`}>
              No recent key/model shift events recorded in this session yet.
            </div>
          ) : (
            <div className="max-h-40 overflow-y-auto overscroll-contain space-y-1 text-[10px] font-mono">
              {recentShifts.map((ev, i) => (
                <div key={i} className={`flex flex-wrap items-center justify-between gap-2 px-2 py-1 rounded border ${t.border}`}>
                  <span className="flex items-center gap-1.5 min-w-0">
                    <Activity size={10} className={ev.event_type === 'invalid' || ev.event_type === 'exhausted' ? 'text-rose-500' : 'text-amber-500'} />
                    <span className={t.textMuted}>{formatColomboTime(ev.ts)}</span>
                    <strong className={t.textPrimary}>{ev.from_key}</strong>
                    <span className={t.textMuted}>({shortModelName(ev.from_model)})</span>
                    <span className={t.isDark ? 'text-amber-400' : 'text-amber-700'}>{ev.reason}</span>
                    {ev.to_key && (
                      <>
                        <span>→</span>
                        <strong className={t.isDark ? 'text-emerald-400' : 'text-emerald-700'}>
                          {ev.to_key}{ev.to_model ? ` (${shortModelName(ev.to_model)})` : ''}
                        </strong>
                      </>
                    )}
                  </span>
                </div>
              ))}
            </div>
          )}
        </AuditDrawer>

        {/* AI Routing & Concurrency Settings (Preserved 100%) */}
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
              <button type="button" onClick={() => void onSaveSettings()} disabled={savingAiCfg} className={`px-3 py-1.5 ${t.secondaryBtn} text-[10px] font-bold uppercase`}>
                {savingAiCfg ? 'Saving…' : 'Save Settings'}
              </button>
            </div>
            {settingsFeedback && (
              <InlineActionFeedback item={settingsFeedback} onDismiss={onDismissSettingsFeedback} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
