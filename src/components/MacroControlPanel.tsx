import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Globe, Plus, RefreshCw, ToggleLeft, ToggleRight, Trash2 } from 'lucide-react';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { useOpsJobs } from '../lib/useOpsJobs.js';
import { JobStatusPill } from './ActiveJobsBar.js';
import { MetricLabel, SectionCard } from './ui/MetricHelp.js';
import { StatusBadge } from './ui/PagePrimitives.js';
import { MacroReferenceModal, type MacroReferenceTarget } from './MacroReferenceModal.js';

interface Top10Category {
  key: string;
  label: string;
  weight: number;
  score: number | null;
  confidence: number;
  age_days: number | null;
  freshness_mult: number;
  effective_weight: number;
  status: string;
  note?: string;
  evidence?: string;
}

interface MacroEventItem {
  id: string;
  title: string;
  category: string;
  effective_from: string;
  expires_at: string;
  sectors: string[];
  symbols: string[];
  score_delta: number;
  confidence: number;
  source_url: string;
  verified: boolean;
  is_active: boolean;
  notes: string;
  status: 'active' | 'expired' | 'upcoming' | 'inactive';
}

const SL_PRESETS = [
  {
    label: 'IMF EFF Review',
    title: 'IMF EFF Review Approval',
    category: 'imf_debt',
    score_delta: 4.0,
    sectors: ['Banks', 'Diversified Financials'],
    notes: 'Tranche unlocked; supports reserves and sovereign sentiment.',
  },
  {
    label: 'CBSL Surprise Rate Cut',
    title: 'CBSL Policy Rate Cut',
    category: 'rates_curve',
    score_delta: 3.5,
    sectors: ['Banks', 'Capital Goods', 'Real Estate Management & Development'],
    notes: 'Lower funding costs relieve leveraged corporates and credit growth.',
  },
  {
    label: 'Budget Tax Change',
    title: 'Corporate / VAT Tax Increase',
    category: 'fiscal_tax',
    score_delta: -3.5,
    sectors: ['Retailing', 'Food, Beverage & Tobacco', 'Telecommunication Services'],
    notes: 'Higher indirect/corporate taxes pressure consumer demand & margins.',
  },
  {
    label: 'Fuel / Freight Shock',
    title: 'Brent Crude / Freight Spike',
    category: 'commodities_freight',
    score_delta: -4.0,
    sectors: ['Transportation', 'Energy', 'Utilities', 'Food, Beverage & Tobacco'],
    notes: 'Net fuel-import cost pressure raises inflation and FX outflows.',
  },
];

const QUICK_SECTORS = [
  'Banks',
  'Diversified Financials',
  'Food, Beverage & Tobacco',
  'Capital Goods',
  'Consumer Services',
  'Retailing',
  'Energy',
  'Utilities',
  'Materials',
  'Telecommunication Services',
  'Transportation',
  'Real Estate Management & Development',
];

import { todaySlIso } from '../lib/timeFormat.js';

function todayIso(offsetDays = 0): string {
  return todaySlIso(offsetDays);
}

export default function MacroControlPanel() {
  const t = useThemeTokens();
  const isDark = t.isDark;

  const [macro, setMacro] = useState<any>(null);
  const [events, setEvents] = useState<MacroEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [eventBusyId, setEventBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAddForm, setShowAddForm] = useState(false);
  const [macroRefTarget, setMacroRefTarget] = useState<MacroReferenceTarget | null>(null);

  const [title, setTitle] = useState('');
  const [category, setCategory] = useState('political_stability');
  const [scoreDelta, setScoreDelta] = useState(0);
  const [effectiveFrom, setEffectiveFrom] = useState(todayIso(0));
  const [expiresAt, setExpiresAt] = useState(todayIso(45));
  const [selectedSectors, setSelectedSectors] = useState<string[]>([]);
  const [notes, setNotes] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');

  const loadMacro = useCallback(async () => {
    try {
      const mRes = await fetch('/api/macro-regime/current');
      if (mRes.ok) setMacro(await mRes.json());
    } catch {
      setError('Failed to load macro regime snapshot.');
    }
  }, []);

  const loadEvents = useCallback(async () => {
    try {
      const eRes = await fetch('/api/macro-regime/events');
      if (eRes.ok) {
        const ej = await eRes.json();
        setEvents(Array.isArray(ej.items) ? ej.items : []);
      }
    } catch {
      setError('Failed to load macro event overlays.');
    }
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    await Promise.all([loadMacro(), loadEvents()]);
    setLoading(false);
  }, [loadMacro, loadEvents]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const ops = useOpsJobs({
    onJobCompleted: (job) => {
      if (job.job_key === 'macro_refresh' || job.job_key === 'macro_refresh_force') {
        setNotice(job.message || 'Macro regime updated (cached indicators preserved).');
        void loadMacro();
      }
    },
    onJobFailed: (job) => {
      if (job.job_key === 'macro_refresh' || job.job_key === 'macro_refresh_force') {
        setError(job.error || job.message || 'Macro refresh failed.');
      }
    },
  });

  const handleRefreshMacro = async (force: boolean) => {
    setError(null);
    setNotice(null);
    const key = force ? 'macro_refresh_force' : 'macro_refresh';
    const res = await ops.triggerJob(key, `/api/macro-regime/refresh?force=${force ? 'true' : 'false'}&background=true`);
    if (!res.ok) {
      setError(res.error || 'Macro refresh failed');
    } else if (res.alreadyRunning) {
      setNotice('Macro refresh is already running in the background.');
    } else {
      setNotice(force ? 'Started non-blocking Safe Force Re-Fetch in background.' : 'Started non-blocking Official Macro check in background.');
    }
  };

  const applyPreset = (p: (typeof SL_PRESETS)[number]) => {
    setTitle(p.title);
    setCategory(p.category);
    setScoreDelta(p.score_delta);
    setSelectedSectors(p.sectors);
    setNotes(p.notes);
    setEffectiveFrom(todayIso(0));
    setExpiresAt(todayIso(45));
    setShowAddForm(true);
  };

  const toggleSector = (sec: string) => {
    setSelectedSectors((prev) =>
      prev.includes(sec) ? prev.filter((s) => s !== sec) : [...prev, sec]
    );
  };

  const handleAddEvent = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!title.trim()) {
      setError('Event title is required.');
      return;
    }
    if (effectiveFrom > expiresAt) {
      setError('Effective From date must be on or before Expires At.');
      return;
    }
    setEventBusyId('add_event');
    try {
      const res = await fetch('/api/macro-regime/events', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: title.trim(),
          category,
          effective_from: effectiveFrom,
          expires_at: expiresAt,
          sectors: selectedSectors,
          score_delta: Number(scoreDelta),
          confidence: 0.85,
          source_url: sourceUrl.trim(),
          notes: notes.trim(),
          is_active: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail || 'Failed to save macro event');
      setTitle('');
      setNotes('');
      setSourceUrl('');
      setSelectedSectors([]);
      setScoreDelta(0);
      setShowAddForm(false);
      setNotice(`Saved macro event overlay: ${data.event?.title || title}`);
      await Promise.all([loadEvents(), loadMacro()]);
    } catch (err: any) {
      setError(err.message || 'Failed to save macro event');
    } finally {
      setEventBusyId(null);
    }
  };

  const handleToggleEvent = async (ev: MacroEventItem) => {
    setEventBusyId(ev.id);
    setError(null);
    try {
      const res = await fetch(`/api/macro-regime/events/${encodeURIComponent(ev.id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !ev.is_active }),
      });
      if (!res.ok) throw new Error('Failed to toggle event');
      await Promise.all([loadEvents(), loadMacro()]);
    } catch (err: any) {
      setError(err.message || 'Failed to toggle event');
    } finally {
      setEventBusyId(null);
    }
  };

  const handleDeleteEvent = async (ev: MacroEventItem) => {
    setEventBusyId(ev.id);
    setError(null);
    try {
      const res = await fetch(`/api/macro-regime/events/${encodeURIComponent(ev.id)}`, {
        method: 'DELETE',
      });
      if (!res.ok) throw new Error('Failed to delete event');
      setNotice(`Removed macro event: ${ev.title}`);
      await Promise.all([loadEvents(), loadMacro()]);
    } catch (err: any) {
      setError(err.message || 'Failed to delete event');
    } finally {
      setEventBusyId(null);
    }
  };

  const top10 = macro?.top10_macro;
  const cats: Top10Category[] = Array.isArray(top10?.categories) ? top10.categories : [];
  const covPct = top10?.coverage != null ? Math.round(Number(top10.coverage) * 100) : null;
  const effMacroScore =
    top10?.overall_score != null
      ? Number(top10.overall_score)
      : macro?.overall_macro_score != null
        ? Number(macro.overall_macro_score)
        : null;
  const legacyScoreDiff =
    top10?.overall_score != null &&
    macro?.overall_macro_score != null &&
    Math.abs(Number(top10.overall_score) - Number(macro.overall_macro_score)) >= 0.5
      ? Number(macro.overall_macro_score)
      : null;
  const missingCount = cats.filter((c) => c.status === 'missing').length;
  const activeCount = events.filter((e) => e.status === 'active').length;
  const checkJob = ops.jobsByKey['macro_refresh'];
  const forceJob = ops.jobsByKey['macro_refresh_force'];

  return (
    <div className="space-y-4">
      <SectionCard
        icon={<Globe size={14} className="text-blue-500" />}
        title={
          <MetricLabel
            label="Top-10 SL Macro Coverage Breakdown"
            term="cov %"
            customHelp="Weighted freshness-adjusted coverage of the 10 Sri Lanka macro pillars. Runs asynchronously in the background; cached values are never wiped on network failures."
          />
        }
        subtitle={`${macro ? `${macro.regime_label}${effMacroScore != null ? ` (${effMacroScore >= 0 ? '+' : ''}${effMacroScore.toFixed(1)}/100)` : ''}${legacyScoreDiff != null ? ` [Legacy 6-factor: ${legacyScoreDiff >= 0 ? '+' : ''}${legacyScoreDiff.toFixed(1)}]` : ''} · ` : ''}${covPct != null ? `Effective Coverage: ${covPct}%${missingCount > 0 ? ` (${missingCount} missing)` : ''}` : 'Loading coverage...'}${top10?.event_overlay_pts ? ` · Active Global Events: ${top10.event_overlay_pts >= 0 ? '+' : ''}${top10.event_overlay_pts}` : ''}`}
        badge={
          covPct != null ? (
            <StatusBadge variant={covPct >= 80 ? 'emerald' : covPct >= 60 ? 'amber' : 'rose'}>
              {covPct}% Coverage
            </StatusBadge>
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <JobStatusPill job={checkJob?.running ? checkJob : forceJob?.running ? forceJob : checkJob || forceJob} />
            <button
              type="button"
              disabled={ops.isJobBusy('macro_refresh')}
              onClick={() => void handleRefreshMacro(false)}
              className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1.5 disabled:opacity-50 ${t.secondaryBtn}`}
              title="Fetch CBSL, IMF, World Bank, FX, Brent crude, and SLTDA indicators using cached fallback"
            >
              <RefreshCw size={12} className={ops.isJobBusy('macro_refresh') ? 'animate-spin' : ''} />
              {ops.isJobBusy('macro_refresh') ? 'Checking...' : 'Check Official Macro'}
            </button>
            <button
              type="button"
              disabled={ops.isJobBusy('macro_refresh_force')}
              onClick={() => void handleRefreshMacro(true)}
              className={`px-3 py-1.5 text-[11px] uppercase disabled:opacity-50 ${t.primaryBtn}`}
              title="Non-destructive background force re-fetch — keeps last valid cached values if any feed times out"
            >
              {ops.isJobBusy('macro_refresh_force') ? 'Re-Fetching...' : 'Safe Force Re-Fetch'}
            </button>
          </div>
        }
      >
        <div className="space-y-3">
          {error && (
            <div className={`border rounded-[var(--r-card)] px-3 py-2 text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
              {error}
            </div>
          )}
          {notice && (
            <div className={`border rounded-[var(--r-card)] px-3 py-2 text-xs font-mono ${getBadgeClass('emerald', isDark)}`}>
              {notice}
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono tabular-nums">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                <tr>
                  <th className="px-3 py-2 text-left">Category</th>
                  <th className="px-3 py-2 text-right">Wt %</th>
                  <th className="px-3 py-2 text-right">Score</th>
                  <th className="px-3 py-2 text-left">Current Value / Evidence</th>
                  <th className="px-3 py-2 text-right">Age (d)</th>
                  <th className="px-3 py-2 text-right">Fresh ×</th>
                  <th className="px-3 py-2 text-center">Status</th>
                </tr>
              </thead>
              <tbody className={`divide-y ${t.divider}`}>
                {loading ? (
                  <tr>
                    <td colSpan={7} className={`px-3 py-4 text-center ${t.muted}`}>Loading Top-10 categories...</td>
                  </tr>
                ) : cats.length === 0 ? (
                  <tr>
                    <td colSpan={7} className={`px-3 py-4 text-center ${t.muted}`}>No macro snapshot available yet.</td>
                  </tr>
                ) : (
                  cats.map((c) => (
                    <tr
                      key={c.key}
                      onClick={() => setMacroRefTarget({ kind: 'pillar', key: c.key })}
                      title="Click to inspect formula, official sources, and matched news/evidence"
                      className={`${t.tableRowHover} cursor-pointer`}
                    >
                      <td className={`px-3 py-2 font-semibold ${t.heading}`}>{c.label}</td>
                      <td className="px-3 py-2 text-right">{(c.weight * 100).toFixed(0)}%</td>
                      <td
                        className={`px-3 py-2 text-right font-semibold ${
                          c.score == null
                            ? t.muted
                            : c.score > 0
                              ? 'text-emerald-500'
                              : c.score < 0
                                ? 'text-rose-500'
                                : ''
                        }`}
                      >
                        {c.score != null ? `${c.score > 0 ? '+' : ''}${c.score.toFixed(2)}` : '—'}
                      </td>
                      <td className={`px-3 py-2 text-[11px] max-w-[300px] truncate ${t.muted}`} title={c.evidence || c.note || ''}>
                        {c.evidence || c.note || 'Missing'}
                      </td>
                      <td className="px-3 py-2 text-right">{c.age_days != null ? c.age_days : '—'}</td>
                      <td className="px-3 py-2 text-right">{c.status === 'ok' ? c.freshness_mult.toFixed(2) : '0.00'}</td>
                      <td className="px-3 py-2 text-center">
                        <StatusBadge variant={c.status === 'ok' ? 'emerald' : 'amber'}>
                          {c.status === 'ok' ? 'Live' : 'Missing'}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title={`Macro Event Overlays (${activeCount} Active / ${events.length} Total)`}
        subtitle="Time-boxed Sri Lanka macro shocks (IMF reviews, CBSL surprise decisions, tax hikes, freight/fuel spikes) feeding directly into Top-10 scoring."
        actions={
          <button
            type="button"
            onClick={() => setShowAddForm((v) => !v)}
            className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1.5 ${showAddForm ? t.secondaryBtn : t.primaryBtn}`}
          >
            <Plus size={12} /> {showAddForm ? 'Close Form' : 'Add Macro Event'}
          </button>
        }
      >
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
            <span className={`font-bold uppercase tracking-wider mr-1 ${t.muted}`}>Quick Presets:</span>
            {SL_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => applyPreset(p)}
                className={`px-2 py-1 text-[10px] font-semibold ${t.secondaryBtn}`}
              >
                {p.label}
              </button>
            ))}
          </div>

          {showAddForm && (
            <form onSubmit={handleAddEvent} className={`${t.subCard} p-3.5 space-y-3`}>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 items-end">
                <div className="lg:col-span-2">
                  <label className={`block mb-1 ${t.microLabel}`}>Event Title</label>
                  <input
                    type="text"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g. IMF 4th Review Staff-Level Agreement"
                    className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
                  >
                    <option value="political_stability">Political / Regulatory</option>
                    <option value="imf_debt">IMF &amp; Debt</option>
                    <option value="rates_curve">CBSL Rates</option>
                    <option value="fiscal_tax">Fiscal &amp; Tax</option>
                    <option value="commodities_freight">Fuel &amp; Freight</option>
                    <option value="fx_usd_lkr">FX / Reserves</option>
                    <option value="remittances_tourism">Tourism / Remit</option>
                  </select>
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Impact (−10..+10)</label>
                  <input
                    type="number"
                    step="0.5"
                    min={-10}
                    max={10}
                    value={scoreDelta}
                    onChange={(e) => setScoreDelta(Number(e.target.value))}
                    className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                  />
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <div>
                    <label className={`block mb-1 ${t.microLabel}`}>From</label>
                    <input
                      type="date"
                      required
                      value={effectiveFrom}
                      onChange={(e) => setEffectiveFrom(e.target.value)}
                      className={`w-full px-1.5 py-1.5 text-[11px] font-mono ${t.input}`}
                    />
                  </div>
                  <div>
                    <label className={`block mb-1 ${t.microLabel}`}>Expires</label>
                    <input
                      type="date"
                      required
                      value={expiresAt}
                      onChange={(e) => setExpiresAt(e.target.value)}
                      className={`w-full px-1.5 py-1.5 text-[11px] font-mono ${t.input}`}
                    />
                  </div>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className={t.microLabel}>Affected Sectors (leave empty for market-wide global event)</div>
                <div className="flex flex-wrap gap-1.5">
                  {QUICK_SECTORS.map((sec) => {
                    const active = selectedSectors.includes(sec);
                    return (
                      <button
                        key={sec}
                        type="button"
                        onClick={() => toggleSector(sec)}
                        className={`px-2 py-0.5 text-[10px] font-semibold ${active ? t.primaryBtn : t.secondaryBtn}`}
                      >
                        {sec}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 items-end">
                <div className="md:col-span-2">
                  <label className={`block mb-1 ${t.microLabel}`}>Investor Summary / Notes</label>
                  <input
                    type="text"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Concise rationale and expected transmission..."
                    className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
                  />
                </div>
                <div className="flex gap-2">
                  <input
                    type="url"
                    value={sourceUrl}
                    onChange={(e) => setSourceUrl(e.target.value)}
                    placeholder="Source URL (optional)"
                    className={`flex-1 px-2.5 py-1.5 text-xs font-mono ${t.input}`}
                  />
                  <button
                    type="submit"
                    disabled={eventBusyId === 'add_event'}
                    className={`px-3 py-1.5 text-[11px] uppercase shrink-0 disabled:opacity-50 ${t.primaryBtn}`}
                  >
                    {eventBusyId === 'add_event' ? 'Saving...' : 'Save Event'}
                  </button>
                </div>
              </div>
            </form>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                <tr>
                  <th className="px-3 py-2 text-left">Title</th>
                  <th className="px-3 py-2 text-left">Category</th>
                  <th className="px-3 py-2 text-right">Impact</th>
                  <th className="px-3 py-2 text-left">Sectors</th>
                  <th className="px-3 py-2 text-left">Active Window</th>
                  <th className="px-3 py-2 text-center">Status</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className={`divide-y ${t.divider}`}>
                {events.length === 0 ? (
                  <tr>
                    <td colSpan={7} className={`px-3 py-5 text-center ${t.muted}`}>
                      No macro event overlays recorded yet. Use a preset or Add Macro Event above.
                    </td>
                  </tr>
                ) : (
                  events.map((ev) => (
                    <tr key={ev.id} className={t.tableRowHover}>
                      <td className="px-3 py-2">
                        <div className={`font-semibold ${t.heading}`}>{ev.title}</div>
                        {ev.notes && <div className={`text-[10px] truncate max-w-[260px] ${t.muted}`}>{ev.notes}</div>}
                      </td>
                      <td className={`px-3 py-2 text-[10px] uppercase ${t.muted}`}>{ev.category.replace(/_/g, ' ')}</td>
                      <td className={`px-3 py-2 text-right font-bold tabular-nums ${ev.score_delta > 0 ? 'text-emerald-500' : ev.score_delta < 0 ? 'text-rose-500' : t.muted}`}>
                        {ev.score_delta > 0 ? '+' : ''}{ev.score_delta.toFixed(1)}
                      </td>
                      <td className={`px-3 py-2 text-[10px] max-w-[200px] truncate ${t.muted}`}>
                        {ev.sectors.length > 0 ? ev.sectors.join(', ') : 'Market-wide'}
                      </td>
                      <td className="px-3 py-2 text-[10px] tabular-nums whitespace-nowrap">
                        {ev.effective_from} → {ev.expires_at}
                      </td>
                      <td className="px-3 py-2 text-center">
                        <StatusBadge
                          variant={
                            ev.status === 'active'
                              ? 'emerald'
                              : ev.status === 'upcoming'
                                ? 'blue'
                                : ev.status === 'expired'
                                  ? 'amber'
                                  : 'slate'
                          }
                        >
                          {ev.status}
                        </StatusBadge>
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        <button
                          type="button"
                          disabled={eventBusyId === ev.id}
                          onClick={() => void handleToggleEvent(ev)}
                          className={`p-1 mr-1 ${t.muted} hover:text-blue-500`}
                          title={ev.is_active ? 'Deactivate event' : 'Activate event'}
                        >
                          {ev.is_active ? <ToggleRight size={16} className="text-emerald-500" /> : <ToggleLeft size={16} />}
                        </button>
                        <button
                          type="button"
                          disabled={eventBusyId === ev.id}
                          onClick={() => void handleDeleteEvent(ev)}
                          className={`p-1 ${t.muted} hover:text-rose-500`}
                          title="Delete event"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </SectionCard>
      <MacroReferenceModal target={macroRefTarget} onClose={() => setMacroRefTarget(null)} isDark={t.isDark} />
    </div>
  );
}
