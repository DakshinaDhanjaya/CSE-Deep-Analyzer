import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { formatColomboDate } from '../lib/utils';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  HelpCircle,
  List,
  RefreshCw,
  RotateCcw,
  Search,
  Upload,
  X,
} from 'lucide-react';
import { getHumanFieldInfo } from '../lib/fieldLabels.js';
import type {
  BlockerPreviewRow,
  CanonicalFieldOption,
  LabelPreviewResponse,
  LayoutMemoryTemplate,
  LearnedAliasRecord,
  LearningCardStats,
  PreviewReportResult,
  UnmappedLabelGroup,
} from '../types.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { KpiCard, PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';

type MainTab = 'guided' | 'quick' | 'history' | 'advanced';

interface DraftDecision {
  targetField: string;
  scope: 'company' | 'sector' | 'global';
  scopeValue: string;
}

interface PreviewEntry {
  choiceKey: string;
  data: LabelPreviewResponse;
  warningConfirmed: boolean;
}

interface UndoEntry {
  id: string;
  rawLabel: string;
  statementType: string;
  section: string | null;
  actionLabel: string;
  createdAliasIds: string[];
  company: string;
  resultText: string;
  timestamp: string;
}

interface DeferredItem {
  label: string;
  statement_type: string;
  section: string | null;
  symbols_csv: string | null;
  created_at: string;
  status: string;
}

const INTRO_STORAGE_KEY = 'cse_fix_rows_intro_collapsed';

function plainCheckSummary(rp: PreviewReportResult): string[] {
  const lines: string[] = [];
  const anchor = rp.anchor_checks || {};
  if (anchor.kind === 'eps') {
    const rep = anchor.reported_eps as number | null | undefined;
    const imp = anchor.implied_eps as number | null | undefined;
    const diff = anchor.eps_diff_pct as number | null | undefined;
    if (rep != null && imp != null) {
      lines.push(
        `EPS matches profit divided by shares: ${rep.toFixed(2)} vs ${imp.toFixed(2)}${diff != null ? ` (${diff.toFixed(2)}% difference)` : ''}.`,
      );
    }
  } else if (anchor.kind === 'cash_flow') {
    const open = anchor.opening_cash as number | null | undefined;
    const chg = anchor.net_change as number | null | undefined;
    const close = anchor.closing_cash as number | null | undefined;
    if (open != null && chg != null && close != null) {
      lines.push(`Cash reconciliation: opening + net change = closing (${close.toLocaleString()}).`);
    }
  }
  if (rp.failed_after.length === 0) {
    lines.push('All automated number checks passed.');
  }
  return lines;
}

function plainIssueReason(codes: string[]): string {
  const map: Record<string, string> = {
    alias_not_found: 'another required row in this report still could not be read',
    eps_consistency_mismatch: 'the EPS number does not match profit divided by shares',
    unit_mismatch: 'the unit scale (thousands or millions) needs checking',
    balance_equation_mismatch: 'assets do not equal equity plus liabilities',
    cash_flow_reconciliation_mismatch: 'cash flow totals do not reconcile to closing cash',
    comparative_mismatch: 'prior-year numbers differ from the stored report',
    period_column_ambiguous: 'the statement period column is unclear',
  };
  if (codes.length === 0) return 'another check needs review';
  return codes.map((c) => map[c] || c.replace(/_/g, ' ')).join('; ');
}

export default function LabelReviewPage() {
  const t = useThemeTokens();
  const [mainTab, setMainTab] = useState<MainTab>('guided');
  const [stats, setStats] = useState<LearningCardStats | null>(null);
  const [baselineVerified, setBaselineVerified] = useState<number | null>(null);
  const [hiddenCount, setHiddenCount] = useState<number>(0);
  const [queue, setQueue] = useState<UnmappedLabelGroup[]>([]);
  const [hiddenQueue, setHiddenQueue] = useState<UnmappedLabelGroup[]>([]);
  const [fields, setFields] = useState<CanonicalFieldOption[]>([]);
  const [aliases, setAliases] = useState<LearnedAliasRecord[]>([]);
  const [deferred, setDeferred] = useState<DeferredItem[]>([]);
  const [layouts, setLayouts] = useState<LayoutMemoryTemplate[]>([]);

  const [currentIndex, setCurrentIndex] = useState<number>(0);
  const [listView, setListView] = useState<boolean>(false);
  const [reasonFilter, setReasonFilter] = useState<'all' | 'missing_core_field' | 'ambiguous_match' | 'low_confidence'>('all');
  const [stmtFilter, setStmtFilter] = useState<'all' | 'comprehensive_income' | 'financial_position' | 'cash_flows'>('all');
  const [listSelected, setListSelected] = useState<Record<string, boolean>>({});
  const [pickingOther, setPickingOther] = useState<boolean>(false);
  const [fieldSearch, setFieldSearch] = useState<string>('');
  const [showMoreScope, setShowMoreScope] = useState<boolean>(false);
  const [showHowModal, setShowHowModal] = useState<boolean>(false);
  const [introCollapsed, setIntroCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(INTRO_STORAGE_KEY) === '1';
    } catch {
      return false;
    }
  });

  const [loading, setLoading] = useState<boolean>(false);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, DraftDecision>>({});
  const [previews, setPreviews] = useState<Record<string, PreviewEntry>>({});
  const [previewErrors, setPreviewErrors] = useState<Record<string, string>>({});
  const [quickItems, setQuickItems] = useState<BlockerPreviewRow[] | null>(null);
  const [quickSelected, setQuickSelected] = useState<Record<string, boolean>>({});
  const [undoStack, setUndoStack] = useState<UndoEntry[]>([]);
  const [blockerSummary, setBlockerSummary] = useState<{
    total_auto_verified_reports: number;
    total_needs_review_reports: number;
    blocked_by_unmapped_labels: number;
    blocked_by_accounting_or_units: number;
    blocked_by_scanned_pdf: number;
    pending_unmapped_rows: number;
    pending_blocking_rows: number;
  } | null>(null);
  const [toast, setToast] = useState<{ text: string; undoId?: string; isError?: boolean } | null>(null);

  const toggleIntro = () => {
    const next = !introCollapsed;
    setIntroCollapsed(next);
    try {
      localStorage.setItem(INTRO_STORAGE_KEY, next ? '1' : '0');
    } catch {
      // ignore storage failure
    }
  };

  const groupKey = (g: UnmappedLabelGroup): string =>
    `${g.statement_type}::${g.section || ''}::${g.normalized_label}`;

  const resolveScopeValue = (g: UnmappedLabelGroup, d: DraftDecision): string | null => {
    if (d.scope === 'company') return d.scopeValue || g.symbols[0] || '';
    if (d.scope === 'sector') return g.default_sector_profile;
    return null;
  };

  const makeChoiceKey = (targetField: string, scope: string, scopeValue: string | null): string =>
    `${targetField}::${scope}::${scopeValue || ''}`;

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [qRes, fRes, hRes, lRes, bRes] = await Promise.all([
        fetch('/api/label-review/queue?blocks_only=true&limit=200'),
        fetch('/api/label-review/fields'),
        fetch('/api/label-review/history'),
        fetch('/api/label-review/layout-memory'),
        fetch('/api/label-review/blocker-summary'),
      ]);
      if (bRes.ok) {
        const bJson = await bRes.json();
        setBlockerSummary(bJson);
      }
      if (qRes.ok) {
        const qJson = await qRes.json();
        const items: UnmappedLabelGroup[] = qJson.items || [];
        setQueue(items);
        setHiddenCount(Number(qJson.hidden_count || 0));
        if (qJson.stats) {
          setStats(qJson.stats);
          setBaselineVerified((prev) => (prev === null ? qJson.stats.auto_verified_reports : prev));
        }
        setDrafts((prev) => {
          const next = { ...prev };
          for (const item of items) {
            const k = `${item.statement_type}::${item.section || ''}::${item.normalized_label}`;
            if (!next[k]) {
              const bestHint = item.hints[0];
              next[k] = {
                targetField: bestHint ? bestHint.field_name : '',
                scope: 'company',
                scopeValue: item.symbols[0] || '',
              };
            }
          }
          return next;
        });
        setCurrentIndex((idx) => (items.length === 0 ? 0 : Math.min(idx, items.length - 1)));
      }
      if (fRes.ok) {
        const fJson = await fRes.json();
        setFields(fJson.fields || []);
      }
      if (hRes.ok) {
        const hJson = await hRes.json();
        setAliases(hJson.aliases || []);
        setDeferred(hJson.deferred || []);
      }
      if (lRes.ok) {
        const lJson = await lRes.json();
        setLayouts(lJson.templates || []);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const loadHiddenQueue = useCallback(async () => {
    const res = await fetch('/api/label-review/queue?blocks_only=false&limit=100');
    if (res.ok) {
      const data = await res.json();
      setHiddenQueue((data.items || []).filter((i: UnmappedLabelGroup) => !i.blocks_required_field));
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const currentItem = queue[currentIndex] || null;
  const currentKey = currentItem ? groupKey(currentItem) : '';
  const currentDraft: DraftDecision = currentItem
    ? drafts[currentKey] || {
        targetField: '',
        scope: 'company',
        scopeValue: currentItem.symbols[0] || '',
      }
    : { targetField: '', scope: 'company', scopeValue: '' };

  const currentScopeVal = currentItem ? resolveScopeValue(currentItem, currentDraft) : null;
  const currentChoiceKey = makeChoiceKey(currentDraft.targetField, currentDraft.scope, currentScopeVal);
  const currentPreviewEntry = currentKey ? previews[currentKey] : undefined;
  const hasMatchingPreview = Boolean(
    currentPreviewEntry && currentPreviewEntry.choiceKey === currentChoiceKey,
  );

  const runPreviewFor = useCallback(
    async (g: UnmappedLabelGroup, d: DraftDecision, force = false) => {
      if (!d.targetField || d.targetField === 'ignore' || d.targetField === 'later') return;
      const k = groupKey(g);
      const scope = d.scope;
      const scopeValue = resolveScopeValue(g, d);
      const choiceKey = makeChoiceKey(d.targetField, scope, scopeValue);
      if (!force && (previews[k]?.choiceKey === choiceKey || previewErrors[k])) return;

      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 25000);
      setPreviewLoading(true);
      if (force) {
        setPreviewErrors((prev) => {
          const next = { ...prev };
          delete next[k];
          return next;
        });
      }
      try {
        const res = await fetch('/api/label-review/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: controller.signal,
          body: JSON.stringify({
            raw_label: g.label,
            statement_type: g.statement_type,
            section: g.section,
            target_field: d.targetField,
            scope,
            scope_value: scopeValue,
            report_ids: g.report_ids,
          }),
        });
        if (res.ok) {
          const data: LabelPreviewResponse = await res.json();
          setPreviews((prev) => ({
            ...prev,
            [k]: { choiceKey, data, warningConfirmed: false },
          }));
          setPreviewErrors((prev) => {
            const next = { ...prev };
            delete next[k];
            return next;
          });
        } else {
          const errJson = await res.json().catch(() => ({}));
          setPreviewErrors((prev) => ({
            ...prev,
            [k]: errJson.detail || errJson.error || `Preview failed (HTTP ${res.status})`,
          }));
        }
      } catch (err: any) {
        const msg = err?.name === 'AbortError' ? 'Preview timed out after 25s' : (err?.message || 'Network error while loading preview');
        setPreviewErrors((prev) => ({ ...prev, [k]: msg }));
      } finally {
        window.clearTimeout(timeoutId);
        setPreviewLoading(false);
      }
    },
    [previews, previewErrors],
  );

  useEffect(() => {
    if (mainTab === 'guided' && !listView && currentItem && currentDraft.targetField) {
      void runPreviewFor(currentItem, currentDraft);
    }
  }, [mainTab, listView, currentItem, currentDraft, runPreviewFor]);

  const handleDecision = useCallback(
    async (g: UnmappedLabelGroup, mode: 'confirm' | 'skip' | 'later') => {
      const k = groupKey(g);
      const d = drafts[k] || {
        targetField: '',
        scope: 'company' as const,
        scopeValue: g.symbols[0] || '',
      };
      const targetField = mode === 'skip' ? 'ignore' : mode === 'later' ? 'later' : d.targetField;
      if (!targetField) {
        setToast({ text: 'Please choose what this row represents first.', isError: true });
        return;
      }

      const scope = mode === 'confirm' ? d.scope : 'company';
      const scopeValue = resolveScopeValue(g, { ...d, scope });
      if (mode === 'confirm') {
        const entry = previews[k];
        if (!entry || entry.choiceKey !== makeChoiceKey(targetField, scope, scopeValue)) {
          setToast({ text: 'Wait for the automatic check to finish first.', isError: true });
          return;
        }
        if (entry.data.verdict === 'Unsafe') {
          setToast({ text: 'This choice does not add up. Pick another field or skip.', isError: true });
          return;
        }
        if (entry.data.verdict === 'Warning' && !entry.warningConfirmed) {
          setToast({ text: 'Check the confirmation box before saving.', isError: true });
          return;
        }
      }

      setBusyKey(k);
      try {
        const res = await fetch('/api/label-review/approve', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            decisions: [
              {
                raw_label: g.label,
                statement_type: g.statement_type,
                section: g.section,
                target_field: targetField,
                scope,
                scope_value: scopeValue,
                report_ids: g.report_ids,
              },
            ],
            run_regression_guard: mode === 'confirm',
            reextract_affected: mode === 'confirm',
          }),
        });
        const data = await res.json();
        if (!res.ok || data.auto_revoked) {
          setToast({
            text: data.error || data.detail || 'Could not save because another report check changed.',
            isError: true,
          });
          return;
        }

        const verifiedNow = (data.status_changes || []).filter(
          (c: { old_status: string; new_status: string }) =>
            c.old_status !== 'auto_verified' && c.new_status === 'auto_verified',
        ).length;
        const humanName =
          mode === 'skip'
            ? 'Skipped'
            : mode === 'later'
              ? 'Saved for later'
              : getHumanFieldInfo(targetField).name;
        const resultText =
          verifiedNow > 0
            ? `Saved. ${verifiedNow} report${verifiedNow > 1 ? 's are' : ' is'} now Verified`
            : mode === 'confirm'
              ? `Saved (${humanName})`
              : humanName;

        const undoId = `${Date.now()}-${Math.random()}`;
        const undoItem: UndoEntry = {
          id: undoId,
          rawLabel: g.label,
          statementType: g.statement_type,
          section: g.section,
          actionLabel: humanName,
          createdAliasIds: data.created_alias_ids || [],
          company: g.company_name || g.symbols[0] || '',
          resultText,
          timestamp: new Date().toISOString(),
        };
        setUndoStack((prev) => [undoItem, ...prev].slice(0, 20));
        setToast({ text: resultText, undoId });
        setPickingOther(false);
        setFieldSearch('');
        setShowMoreScope(false);
        await loadAll();
      } finally {
        setBusyKey(null);
      }
    },
    [drafts, loadAll, previews],
  );

  const handleUndo = async (entry?: UndoEntry) => {
    const target = entry || undoStack[0];
    if (!target) return;
    setBusyKey('undo');
    try {
      for (const aid of target.createdAliasIds) {
        await fetch(`/api/label-review/aliases/${aid}/revoke`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ reason: 'user_undo' }),
        });
      }
      await fetch('/api/label-review/reopen', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          raw_label: target.rawLabel,
          statement_type: target.statementType,
          section: target.section,
        }),
      });
      setUndoStack((prev) => prev.filter((u) => u.id !== target.id));
      setToast({ text: `Undid "${target.rawLabel}". Returned to your queue.` });
      await loadAll();
    } finally {
      setBusyKey(null);
    }
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (mainTab !== 'guided' || listView || !currentItem) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      if (e.key === 'ArrowRight') {
        setCurrentIndex((i) => Math.min(queue.length - 1, i + 1));
      } else if (e.key === 'ArrowLeft') {
        setCurrentIndex((i) => Math.max(0, i - 1));
      } else if (e.key.toLowerCase() === 'y') {
        void handleDecision(currentItem, 'confirm');
      } else if (e.key.toLowerCase() === 's') {
        void handleDecision(currentItem, 'skip');
      } else if (e.key.toLowerCase() === 'l') {
        void handleDecision(currentItem, 'later');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [currentItem, handleDecision, listView, mainTab, queue.length]);

  const handleReevaluate = async (reextractPdfs = false) => {
    setBusyKey(reextractPdfs ? 'reeval_pdfs' : 'reeval_db');
    try {
      const res = await fetch('/api/label-review/reevaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reextract_pdfs: reextractPdfs, limit: reextractPdfs ? 100 : null }),
      });
      const data = await res.json();
      if (!res.ok) {
        setToast({ text: data.detail || data.error || 'Re-evaluation failed.', isError: true });
      } else {
        setToast({
          text: `Re-evaluated: ${data.resolved_unmapped_rows} rows auto-matched, ${data.ignored_noise_rows} noise rows cleared${data.reextracted_reports ? `, ${data.upgraded_to_verified}/${data.reextracted_reports} reports verified` : ''}.`,
        });
        if (data.blocker_breakdown) setBlockerSummary(data.blocker_breakdown);
        await loadAll();
      }
    } finally {
      setBusyKey(null);
    }
  };

  const handleBulkApproveList = async () => {
    const chosen = filteredQueue.filter(
      (item) => listSelected[groupKey(item)] && item.hints && item.hints.length > 0,
    );
    if (chosen.length === 0) return;
    setBusyKey('list_bulk_approve');
    try {
      const res = await fetch('/api/label-review/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decisions: chosen.map((item) => ({
            raw_label: item.label,
            statement_type: item.statement_type,
            section: item.section,
            target_field: item.hints[0].field_name,
            scope: 'company',
            scope_value: item.symbols[0] || '',
            report_ids: item.report_ids,
          })),
          run_regression_guard: true,
          reextract_affected: true,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.auto_revoked) {
        setToast({
          text: data.error || data.detail || 'Batch check failed; no changes were saved.',
          isError: true,
        });
      } else {
        setToast({ text: `Bulk-approved ${data.approved_count} item(s).` });
        setListSelected({});
      }
      await loadAll();
    } finally {
      setBusyKey(null);
    }
  };

  const filteredQueue = useMemo(() => {
    return queue.filter((item) => {
      if (reasonFilter !== 'all' && (item.review_reason || 'low_confidence') !== reasonFilter) return false;
      if (stmtFilter !== 'all' && item.statement_type !== stmtFilter) return false;
      return true;
    });
  }, [queue, reasonFilter, stmtFilter]);

  const loadQuickConfirm = async () => {
    setBusyKey('quick_load');
    try {
      const res = await fetch('/api/label-review/preview-blockers', { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        const greenOnly: BlockerPreviewRow[] = (data.items || []).filter(
          (r: BlockerPreviewRow) => r.verdict === 'Safe' && r.suggested_field,
        );
        setQuickItems(greenOnly);
        const sel: Record<string, boolean> = {};
        greenOnly.forEach((r) => {
          sel[`${r.statement_type}::${r.section || ''}::${r.raw_label}`] = true;
        });
        setQuickSelected(sel);
      }
    } finally {
      setBusyKey(null);
    }
  };

  const handleConfirmSelectedQuick = async () => {
    if (!quickItems) return;
    const chosen = quickItems.filter(
      (r) => quickSelected[`${r.statement_type}::${r.section || ''}::${r.raw_label}`],
    );
    if (chosen.length === 0) return;
    setBusyKey('quick_confirm');
    try {
      const res = await fetch('/api/label-review/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decisions: chosen.map((r) => ({
            raw_label: r.raw_label,
            statement_type: r.statement_type,
            section: r.section,
            target_field: r.suggested_field,
            scope: r.scope,
            scope_value: r.scope_value,
            report_ids: r.report_ids,
          })),
          run_regression_guard: true,
          reextract_affected: true,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.auto_revoked) {
        setToast({
          text: data.error || data.detail || 'Batch check failed; no changes were saved.',
          isError: true,
        });
      } else {
        setToast({ text: `Confirmed ${data.approved_count} item(s).` });
        setQuickItems(null);
      }
      await loadAll();
    } finally {
      setBusyKey(null);
    }
  };

  const handleExportAliases = async () => {
    const res = await fetch('/api/label-review/aliases/export');
    if (!res.ok) return;
    const data = await res.json();
    const blob = new Blob([JSON.stringify(data.aliases || [], null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'learned_aliases.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportAliases = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const list = Array.isArray(parsed) ? parsed : parsed.aliases || [];
      const res = await fetch('/api/label-review/aliases/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ aliases: list }),
      });
      const data = await res.json();
      setToast({ text: `Imported ${data.imported ?? 0} alias(es), skipped ${data.skipped ?? 0}.` });
      await loadAll();
    } catch {
      setToast({ text: 'Import failed: invalid JSON file.', isError: true });
    }
    ev.target.value = '';
  };

  const stmtFields = useMemo(() => {
    if (!currentItem) return [];
    const q = fieldSearch.trim().toLowerCase();
    return fields
      .filter((f) => f.statement_type === currentItem.statement_type)
      .filter((f) => {
        if (!q) return true;
        const info = getHumanFieldInfo(f.field_name);
        return (
          info.name.toLowerCase().includes(q) ||
          info.description.toLowerCase().includes(q) ||
          f.field_name.toLowerCase().includes(q)
        );
      });
  }, [currentItem, fieldSearch, fields]);

  const estMinutes = Math.max(1, Math.ceil(queue.length * 0.5));
  const verifiedAfter = stats?.auto_verified_reports ?? 0;
  const verifiedBefore = baselineVerified ?? verifiedAfter;

  const firstReport = currentPreviewEntry?.data.reports[0] || null;
  const verdict = hasMatchingPreview ? currentPreviewEntry?.data.verdict : null;
  const canConfirm =
    Boolean(currentDraft.targetField) &&
    hasMatchingPreview &&
    (verdict === 'Safe' || (verdict === 'Warning' && Boolean(currentPreviewEntry?.warningConfirmed)));

  return (
    <PageShell>
      <PageHeader
        icon={<HelpCircle className="text-blue-500" size={24} />}
        title="Fix Unreadable Rows"
        subtitle="Teach the app how to read rows it could not understand, so more reports become verified."
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowHowModal(true)}
              className={`px-3 py-1.5 text-xs font-medium ${t.secondaryBtn} flex items-center gap-1.5`}
            >
              <HelpCircle className={`w-4 h-4 ${t.isDark ? 'text-blue-400' : 'text-blue-600'}`} />
              How this works
            </button>
            <button
              type="button"
              onClick={toggleIntro}
              className={`px-2.5 py-1.5 text-xs ${t.secondaryBtn} flex items-center gap-1`}
            >
              {introCollapsed ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
              {introCollapsed ? 'Show guide' : 'Hide guide'}
            </button>
          </div>
        }
      />

      <div className={`${t.card} p-5 space-y-4`}>
        {!introCollapsed && (
          <div className={`${getBadgeClass('blue', t.isDark)} rounded-lg p-4 space-y-2 text-sm`}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <span className="font-semibold">1. Look at the highlighted row</span> in the PDF image.
              </div>
              <div>
                <span className="font-semibold">2. Tell the app what it is</span> using plain labels.
              </div>
              <div>
                <span className="font-semibold">3. The app checks the math</span> and only saves if the report passes.
              </div>
            </div>
            <div className={`flex flex-wrap items-center justify-between gap-2 pt-2 border-t ${t.divider} text-xs`}>
              <span>
                <strong>Why this matters:</strong> verified reports feed the Buy, Hold, Sell scores.
              </span>
              <span className="font-medium">
                You have {queue.length} item{queue.length === 1 ? '' : 's'}, about {estMinutes} minute{estMinutes === 1 ? '' : 's'}.
              </span>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className={`${t.subCard} p-3.5`}>
            <div className={`text-xs ${t.textMuted}`}>Items to review</div>
            <div className={`text-2xl font-bold ${t.textPrimary} mt-0.5`}>{queue.length}</div>
            <div className={`text-xs ${t.textMuted} mt-0.5`}>
              {hiddenCount > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setMainTab('advanced');
                    void loadHiddenQueue();
                  }}
                  className={`${t.isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline`}
                >
                  Not needed (hidden): {hiddenCount}
                </button>
              )}
            </div>
          </div>
          <KpiCard
            label="Decisions you made"
            value={(stats?.active_learned_aliases ?? 0) + deferred.length}
            subtext="Every decision can be undone"
            tone="blue"
          />
          <KpiCard
            label="Reports verified"
            value={verifiedBefore === verifiedAfter ? verifiedAfter : `${verifiedBefore} → ${verifiedAfter}`}
            subtext={`${stats?.needs_review_reports ?? 0} reports still need review`}
            tone="emerald"
          />
        </div>
      </div>

      {toast && (
        <div
          className={`rounded-xl border px-4 py-3 text-sm flex flex-wrap items-center justify-between gap-2 ${getBadgeClass(
            toast.isError ? 'red' : 'emerald',
            t.isDark
          )}`}
        >
          <span className="font-medium">{toast.text}</span>
          <div className="flex items-center gap-2">
            {toast.undoId && undoStack.length > 0 && (
              <button
                type="button"
                onClick={() => void handleUndo(undoStack.find((u) => u.id === toast.undoId))}
                disabled={busyKey === 'undo'}
                className={`px-3 py-1 text-xs font-semibold rounded-lg ${t.secondaryBtn} flex items-center gap-1`}
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Undo
              </button>
            )}
            <button type="button" onClick={() => setToast(null)} className={`${t.textMuted} hover:opacity-80`}>
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {blockerSummary && (
        <div className={`${t.card} px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs`}>
          <div className={`flex flex-wrap items-center gap-4 ${t.textSecondary}`}>
            <span>
              <strong className={t.textPrimary}>Verified:</strong> {blockerSummary.total_auto_verified_reports}
            </span>
            <span>
              <strong className={t.textPrimary}>Needs Review:</strong> {blockerSummary.total_needs_review_reports}
            </span>
            <span className={t.isDark ? 'text-amber-400' : 'text-amber-800'}>
              <strong>Unmapped Labels:</strong> {blockerSummary.blocked_by_unmapped_labels}
            </span>
            <span className={t.isDark ? 'text-rose-400' : 'text-red-700'}>
              <strong>Accounting / Units / Period:</strong> {blockerSummary.blocked_by_accounting_or_units}
            </span>
            <span className={t.textMuted}>
              <strong>Scanned / No-Text:</strong> {blockerSummary.blocked_by_scanned_pdf}
            </span>
          </div>
          <button
            type="button"
            disabled={busyKey === 'reeval_db'}
            onClick={() => void handleReevaluate(false)}
            className={`px-3 py-1 rounded-lg ${getBadgeClass('blue', t.isDark)} font-semibold hover:opacity-85 disabled:opacity-50`}
          >
            {busyKey === 'reeval_db' ? 'Re-evaluating...' : 'Re-evaluate Queue'}
          </button>
        </div>
      )}

      <div className={`${t.card} overflow-hidden`}>
        <div className={`border-b ${t.divider} px-4 py-2 flex flex-wrap items-center justify-between gap-2`}>
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                ['guided', `Guided Review (${queue.length})`],
                ['quick', 'Quick confirm'],
                ['history', 'My decisions'],
                ['advanced', 'Advanced'],
              ] as Array<[MainTab, string]>
            ).map(([id, lbl]) => (
              <button
                type="button"
                key={id}
                onClick={() => {
                  setMainTab(id);
                  if (id === 'quick' && !quickItems) void loadQuickConfirm();
                  if (id === 'advanced') void loadHiddenQueue();
                }}
                className={`px-3.5 py-2 text-xs font-bold uppercase tracking-wider rounded-lg transition-colors ${
                  mainTab === id ? t.tabActive : t.tabInactive
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className={`px-2.5 py-1.5 text-xs ${t.secondaryBtn} flex items-center gap-1`}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {mainTab === 'guided' && (
          <div className="p-5 space-y-4">
            {queue.length === 0 ? (
              <div className="text-center py-12 space-y-3">
                <CheckCircle2 className={`w-12 h-12 ${t.isDark ? 'text-emerald-400' : 'text-emerald-600'} mx-auto`} />
                <h2 className={`text-lg font-bold ${t.textPrimary}`}>All done</h2>
                <p className={`text-sm ${t.textSecondary} max-w-md mx-auto`}>
                  You reviewed all important rows. Verified reports: {verifiedBefore} → {verifiedAfter}.
                  {deferred.length > 0 ? ` ${deferred.length} item(s) saved for later in My decisions.` : ''}
                </p>
              </div>
            ) : listView ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className={`text-sm font-semibold ${t.textHeading}`}>
                    {filteredQueue.length} of {queue.length} actionable items
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={reasonFilter}
                      onChange={(e) => setReasonFilter(e.target.value as typeof reasonFilter)}
                      className={`${t.input} px-2 py-1 text-xs`}
                    >
                      <option value="all">All Reasons</option>
                      <option value="missing_core_field">Missing Core Field</option>
                      <option value="ambiguous_match">Ambiguous Match</option>
                      <option value="low_confidence">Low Confidence</option>
                    </select>
                    <select
                      value={stmtFilter}
                      onChange={(e) => setStmtFilter(e.target.value as typeof stmtFilter)}
                      className={`${t.input} px-2 py-1 text-xs`}
                    >
                      <option value="all">All Statements</option>
                      <option value="comprehensive_income">Income Statement</option>
                      <option value="financial_position">Balance Sheet</option>
                      <option value="cash_flows">Cash Flows</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => {
                        const next: Record<string, boolean> = {};
                        filteredQueue.forEach((item) => {
                          if (item.hints && item.hints.length > 0) next[groupKey(item)] = true;
                        });
                        setListSelected(next);
                      }}
                      className={`px-2.5 py-1 text-xs font-medium ${t.secondaryBtn}`}
                    >
                      Select suggested
                    </button>
                    {Object.values(listSelected).some(Boolean) && (
                      <button
                        type="button"
                        disabled={busyKey === 'list_bulk_approve'}
                        onClick={() => void handleBulkApproveList()}
                        className="px-3 py-1 text-xs font-semibold btn-primary disabled:opacity-50"
                      >
                        {busyKey === 'list_bulk_approve'
                          ? 'Approving...'
                          : `Bulk Approve (${Object.values(listSelected).filter(Boolean).length})`}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setListView(false)}
                      className={`px-3 py-1.5 text-xs font-medium ${t.secondaryBtn}`}
                    >
                      Back to one-by-one view
                    </button>
                  </div>
                </div>
                <div className={`divide-y ${t.divider} border ${t.divider} rounded-lg`}>
                  {filteredQueue.map((item) => {
                    const idx = queue.findIndex((q) => groupKey(q) === groupKey(item));
                    const k = groupKey(item);
                    const topHint = item.hints?.[0];
                    const reasonBadge =
                      item.review_reason === 'ambiguous_match'
                        ? 'Ambiguous Match'
                        : item.review_reason === 'missing_core_field'
                          ? 'Missing Core Field'
                          : 'Low Confidence';
                    return (
                      <div
                        key={k}
                        className={`w-full text-left p-3 ${t.tableRowHover} flex flex-wrap items-center justify-between gap-3`}
                      >
                        <div className="flex items-start gap-2.5 min-w-0 flex-1">
                          <input
                            type="checkbox"
                            disabled={!topHint}
                            checked={Boolean(listSelected[k])}
                            onChange={(e) =>
                              setListSelected((prev) => ({ ...prev, [k]: e.target.checked }))
                            }
                            className="mt-1 accent-blue-600"
                          />
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className={`font-semibold text-sm ${t.textPrimary}`}>{item.label}</span>
                              <StatusBadge variant="amber">{reasonBadge}</StatusBadge>
                            </div>
                            <div className={`text-xs ${t.textMuted} mt-0.5`}>
                              {item.company_name || item.symbols.join(', ')} {item.period_label} · {item.statement_type}
                            </div>
                            {topHint && (
                              <div className={`text-xs ${t.isDark ? 'text-blue-400' : 'text-blue-700'} mt-1`}>
                                Suggested: <strong>{getHumanFieldInfo(topHint.field_name).name}</strong> ({topHint.score.toFixed(0)}%)
                              </div>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          {topHint && (
                            <button
                              type="button"
                              onClick={() => void handleDecision(item, 'confirm', topHint.field_name)}
                              className="px-2.5 py-1 text-xs font-semibold btn-primary"
                            >
                              Accept
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => {
                              setCurrentIndex(idx >= 0 ? idx : 0);
                              setListView(false);
                            }}
                            className={`px-2.5 py-1 text-xs font-medium ${t.secondaryBtn} ${t.isDark ? 'text-blue-400' : 'text-blue-700'}`}
                          >
                            Review →
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              currentItem && (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-3 flex-1 min-w-[200px]">
                      <span className={`text-xs font-semibold ${t.textHeading} whitespace-nowrap`}>
                        Item {currentIndex + 1} of {queue.length}
                      </span>
                      <div className={`flex-1 h-2 ${t.isDark ? 'bg-slate-800' : 'bg-slate-200'} rounded-full overflow-hidden max-w-xs`}>
                        <div
                          className="h-full bg-blue-600 transition-all"
                          style={{ width: `${Math.round(((currentIndex + 1) / queue.length) * 100)}%` }}
                        />
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setCurrentIndex((i) => Math.max(0, i - 1))}
                        disabled={currentIndex === 0}
                        className={`px-2.5 py-1.5 text-xs ${t.secondaryBtn} disabled:opacity-40 flex items-center gap-1`}
                      >
                        <ArrowLeft className="w-3.5 h-3.5" /> Previous
                      </button>
                      <button
                        type="button"
                        onClick={() => setCurrentIndex((i) => Math.min(queue.length - 1, i + 1))}
                        disabled={currentIndex >= queue.length - 1}
                        className={`px-2.5 py-1.5 text-xs ${t.secondaryBtn} disabled:opacity-40 flex items-center gap-1`}
                      >
                        Next <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setListView(true)}
                        className={`px-2.5 py-1.5 text-xs ${t.secondaryBtn} flex items-center gap-1`}
                      >
                        <List className="w-3.5 h-3.5" /> List view
                      </button>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className={`text-sm ${t.textSecondary}`}>
                      In the <strong className={t.textPrimary}>{currentItem.company_name || currentItem.symbols[0]}</strong>{' '}
                      <strong className={t.textPrimary}>{currentItem.period_label}</strong> report, what is this row?
                    </div>
                    <div className={`text-xl font-bold ${getBadgeClass('amber', t.isDark)} rounded-lg px-4 py-3`}>
                      {currentItem.label}
                    </div>
                  </div>

                  <div className={`${t.subCard} p-3 space-y-2`}>
                    {previewLoading && !hasMatchingPreview && !(currentKey && previewErrors[currentKey]) ? (
                      <div className={`py-10 text-center text-sm ${t.textMuted}`}>Loading highlighted PDF region...</div>
                    ) : currentKey && previewErrors[currentKey] ? (
                      <div className="py-6 text-center space-y-2">
                        <div className={`text-xs font-medium ${t.isDark ? 'text-rose-400' : 'text-red-700'}`}>{previewErrors[currentKey]}</div>
                        <button
                          type="button"
                          onClick={() => void runPreviewFor(currentItem, currentDraft, true)}
                          className={`px-3 py-1 text-xs font-medium ${t.secondaryBtn}`}
                        >
                          Retry preview
                        </button>
                        <div className={`text-xs ${t.textMuted}`}>
                          Nearby lines in PDF: {currentItem.nearby_context.join(' | ') || 'No context available'}
                        </div>
                      </div>
                    ) : firstReport?.page_image_data_url ? (
                      <img
                        src={firstReport.page_image_data_url}
                        alt={`Highlighted row in ${firstReport.symbol}`}
                        className="w-full max-h-72 object-contain bg-white rounded border border-slate-200"
                      />
                    ) : (
                      <div className={`py-6 text-center text-xs ${t.textMuted}`}>
                        {currentDraft.targetField
                          ? `PDF region preview unavailable. Nearby lines in PDF: ${currentItem.nearby_context.join(' | ') || 'No context available'}`
                          : `Nearby lines in PDF: ${currentItem.nearby_context.join(' | ') || 'No context available'}`}
                      </div>
                    )}
                    {firstReport && (
                      <div className={`text-xs ${t.textSecondary} flex flex-wrap items-center gap-4`}>
                        <span>
                          <strong className={t.textPrimary}>Printed value:</strong> {firstReport.raw_value ?? 'Not found'}
                        </span>
                        <span>
                          <strong className={t.textPrimary}>Unit:</strong>{' '}
                          {getHumanFieldInfo(currentDraft.targetField).unit ||
                            (firstReport.unit_multiplier === 1000 ? "Rs. '000" : 'Rs.')}
                        </span>
                        {firstReport.page_index && <span>Page {firstReport.page_index}</span>}
                      </div>
                    )}
                  </div>

                  <div className={`${t.card} p-4 space-y-3`}>
                    {currentDraft.targetField ? (
                      <div>
                        <div className={`text-sm font-semibold ${t.textPrimary}`}>
                          Our best guess: {getHumanFieldInfo(currentDraft.targetField).name}
                        </div>
                        <div className={`text-xs ${t.textSecondary} mt-0.5`}>
                          {getHumanFieldInfo(currentDraft.targetField).description}
                        </div>
                      </div>
                    ) : (
                      <div className={`text-sm font-semibold ${t.isDark ? 'text-amber-400' : 'text-amber-900'}`}>
                        We could not guess; please choose what this row represents:
                      </div>
                    )}

                    {(pickingOther || !currentDraft.targetField) && (
                      <div className={`space-y-2 ${t.subCard} p-3`}>
                        <div className="relative">
                          <Search className={`w-4 h-4 ${t.textMuted} absolute left-2.5 top-2`} />
                          <input
                            value={fieldSearch}
                            onChange={(e) => setFieldSearch(e.target.value)}
                            placeholder="Search financial row names (e.g. Basic EPS, Cash from operating)..."
                            className={`w-full pl-8 pr-3 py-1.5 text-sm ${t.input}`}
                          />
                        </div>
                        <div className={`max-h-48 overflow-y-auto divide-y ${t.divider} border ${t.divider} rounded-lg ${t.isDark ? 'bg-slate-900' : 'bg-white'}`}>
                          {stmtFields.map((f) => {
                            const info = getHumanFieldInfo(f.field_name);
                            const selected = currentDraft.targetField === f.field_name;
                            return (
                              <button
                                type="button"
                                key={f.field_name}
                                onClick={() => {
                                  setDrafts((prev) => ({
                                    ...prev,
                                    [currentKey]: { ...currentDraft, targetField: f.field_name },
                                  }));
                                  setPickingOther(false);
                                }}
                                className={`w-full text-left px-3 py-2 text-xs ${t.tableRowHover} ${
                                  selected ? (t.isDark ? 'bg-blue-950/50 font-semibold' : 'bg-blue-50 font-semibold') : ''
                                }`}
                              >
                                <div className={t.textPrimary}>{info.name}</div>
                                <div className={t.textMuted}>{info.description}</div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    <div className={`text-xs ${t.textSecondary} space-y-1`}>
                      <div className="flex flex-wrap items-center gap-2">
                        <span>
                          Apply to{' '}
                          <strong className={t.textPrimary}>
                            {currentDraft.scope === 'global'
                              ? 'all companies'
                              : `${currentItem.company_name || currentItem.symbols[0]} only (recommended)`}
                          </strong>
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowMoreScope((s) => !s)}
                          className={`${t.isDark ? 'text-blue-400' : 'text-blue-600'} hover:underline`}
                        >
                          {showMoreScope ? 'Hide options' : 'More options'}
                        </button>
                      </div>
                      {showMoreScope && (
                        <div className={`p-2.5 rounded-lg ${getBadgeClass('amber', t.isDark)} space-y-1.5`}>
                          <label className="flex items-center gap-2 cursor-pointer">
                            <input
                              type="radio"
                              checked={currentDraft.scope === 'company'}
                              onChange={() =>
                                setDrafts((prev) => ({
                                  ...prev,
                                  [currentKey]: { ...currentDraft, scope: 'company' },
                                }))
                              }
                              className="accent-blue-600"
                            />
                            Apply to {currentItem.company_name || currentItem.symbols[0]} only (recommended)
                          </label>
                          <label className="flex items-center gap-2 cursor-pointer">
                            <input
                              type="radio"
                              checked={currentDraft.scope === 'global'}
                              onChange={() =>
                                setDrafts((prev) => ({
                                  ...prev,
                                  [currentKey]: { ...currentDraft, scope: 'global' },
                                }))
                              }
                              className="accent-blue-600"
                            />
                            Apply to all companies (warning: affects every company)
                          </label>
                        </div>
                      )}
                    </div>
                  </div>

                  {currentDraft.targetField && (
                    <div
                      className={`rounded-xl border p-4 space-y-2 ${
                        previewLoading && !hasMatchingPreview
                          ? `${t.subCard} ${t.textSecondary}`
                          : getBadgeClass(
                              verdict === 'Safe' ? 'emerald' : verdict === 'Warning' ? 'amber' : 'red',
                              t.isDark
                            )
                      }`}
                    >
                      {previewLoading && !hasMatchingPreview ? (
                        <div className="text-sm">Checking the numbers automatically...</div>
                      ) : firstReport ? (
                        <>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="font-semibold text-sm">
                              {verdict === 'Safe'
                                ? firstReport.status_after === 'auto_verified'
                                  ? 'If you confirm, this report becomes Verified.'
                                  : 'Looks correct: the numbers add up.'
                                : verdict === 'Warning'
                                  ? `Correct row, but this report still needs another fix: ${plainIssueReason(firstReport.failed_after)}.`
                                  : `This does not add up: ${plainIssueReason(firstReport.failed_after)}. We do not recommend saving it.`}
                            </div>
                            <StatusBadge variant="slate" className="rounded-full px-2.5 py-0.5 text-xs">
                              {firstReport.status_before === 'auto_verified' ? 'Verified' : 'Needs review'} →{' '}
                              {firstReport.status_after === 'auto_verified' ? 'Verified' : 'Needs review'}
                            </StatusBadge>
                          </div>
                          <ul className="text-xs list-disc list-inside space-y-0.5">
                            {plainCheckSummary(firstReport).map((ln, idx) => (
                              <li key={idx}>{ln}</li>
                            ))}
                          </ul>
                          {verdict === 'Warning' && (
                            <label className="flex items-center gap-2 text-xs font-medium pt-1 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={Boolean(currentPreviewEntry?.warningConfirmed)}
                                onChange={(e) =>
                                  setPreviews((prev) => ({
                                    ...prev,
                                    [currentKey]: {
                                      ...prev[currentKey],
                                      warningConfirmed: e.target.checked,
                                    },
                                  }))
                                }
                                className="accent-blue-600"
                              />
                              I understand another fix is still needed and want to save this row.
                            </label>
                          )}
                        </>
                      ) : (
                        <div className={`text-xs ${t.textSecondary}`}>
                          {currentPreviewEntry?.data?.verdict_reason
                            ? `${currentPreviewEntry.data.verdict_reason}. `
                            : 'Select a target field above to run the automatic number check. '}
                          {currentItem.nearby_context.length > 0 && (
                            <span className={t.textMuted}>
                              Context: {currentItem.nearby_context.slice(0, 3).join(' | ')}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                    <button
                      type="button"
                      onClick={() => void handleDecision(currentItem, 'confirm')}
                      disabled={!canConfirm || busyKey === currentKey}
                      className="px-4 py-3 text-sm font-semibold btn-primary disabled:opacity-40 flex items-center justify-between"
                    >
                      <span>Yes, that&apos;s right</span>
                      <kbd className="px-1.5 py-0.5 text-[10px] rounded bg-white/20">Y</kbd>
                    </button>
                    <button
                      type="button"
                      onClick={() => setPickingOther((p) => !p)}
                      className={`px-4 py-3 text-sm font-semibold ${t.secondaryBtn} text-left`}
                    >
                      It&apos;s something else
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision(currentItem, 'skip')}
                      disabled={busyKey === currentKey}
                      className={`px-4 py-3 text-sm font-semibold ${t.secondaryBtn} flex items-center justify-between`}
                    >
                      <span>Skip, not needed</span>
                      <kbd className={`px-1.5 py-0.5 text-[10px] rounded ${t.isDark ? 'bg-slate-900 text-slate-300' : 'bg-slate-200 text-slate-700'}`}>S</kbd>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDecision(currentItem, 'later')}
                      disabled={busyKey === currentKey}
                      className={`px-4 py-3 text-sm font-semibold ${t.secondaryBtn} flex items-center justify-between`}
                    >
                      <span>Ask me later</span>
                      <kbd className={`px-1.5 py-0.5 text-[10px] rounded ${t.isDark ? 'bg-slate-900 text-slate-300' : 'bg-slate-200 text-slate-700'}`}>L</kbd>
                    </button>
                  </div>
                </div>
              )
            )}
          </div>
        )}

        {mainTab === 'quick' && (
          <div className="p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className={`text-base font-bold ${t.textPrimary}`}>Quick confirm (green items only)</h2>
                <p className={`text-xs ${t.textSecondary}`}>
                  Only items that pass all checks are listed here. Uncheck any you want to review individually.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void loadQuickConfirm()}
                  disabled={busyKey === 'quick_load'}
                  className={`px-3 py-1.5 text-xs ${t.secondaryBtn}`}
                >
                  {busyKey === 'quick_load' ? 'Checking...' : 'Re-check green items'}
                </button>
                <button
                  type="button"
                  onClick={() => void handleConfirmSelectedQuick()}
                  disabled={!quickItems || quickItems.length === 0 || busyKey === 'quick_confirm'}
                  className="px-4 py-1.5 text-xs font-semibold btn-primary disabled:opacity-40"
                >
                  Confirm selected
                </button>
              </div>
            </div>

            {!quickItems ? (
              <div className={`py-8 text-center text-sm ${t.textMuted}`}>Checking items...</div>
            ) : quickItems.length === 0 ? (
              <div className={`py-8 text-center text-sm ${t.textMuted}`}>
                No green items ready for quick confirmation right now. Use Guided Review for the remaining items.
              </div>
            ) : (
              <div className={`divide-y ${t.divider} border ${t.divider} rounded-lg`}>
                {quickItems.map((r) => {
                  const rk = `${r.statement_type}::${r.section || ''}::${r.raw_label}`;
                  const human = getHumanFieldInfo(r.suggested_field).name;
                  return (
                    <label key={rk} className={`p-3 flex items-center justify-between gap-3 ${t.tableRowHover} cursor-pointer`}>
                      <div className="flex items-center gap-3">
                        <input
                          type="checkbox"
                          checked={Boolean(quickSelected[rk])}
                          onChange={(e) => setQuickSelected((prev) => ({ ...prev, [rk]: e.target.checked }))}
                          className="accent-blue-600"
                        />
                        <div>
                          <div className={`text-sm font-medium ${t.textPrimary}`}>
                            {r.symbols.join(', ')}: {human} —{' '}
                            {r.status_after === 'auto_verified' ? 'report becomes Verified' : 'checks pass'}
                          </div>
                          <div className={`text-xs ${t.textMuted}`}>Row: &quot;{r.raw_label}&quot;</div>
                        </div>
                      </div>
                      <StatusBadge variant="emerald">Verified</StatusBadge>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {mainTab === 'history' && (
          <div className="p-5 space-y-3 overflow-x-auto">
            <h2 className={`text-base font-bold ${t.textPrimary}`}>My decisions</h2>
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className={`${t.tableHeader} text-left`}>
                  <th className="py-2 px-3">Date</th>
                  <th className="py-2 px-3">Company</th>
                  <th className="py-2 px-3">Row label</th>
                  <th className="py-2 px-3">Your choice</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Action</th>
                </tr>
              </thead>
              <tbody className={`divide-y ${t.divider}`}>
                {aliases.map((a) => (
                  <tr key={a.id} className={t.tableRowHover}>
                    <td className={`py-2 px-3 ${t.textMuted}`}>{formatColomboDate(a.created_at)}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>{a.scope_value || 'All companies'}</td>
                    <td className={`py-2 px-3 font-medium ${t.textPrimary}`}>{a.raw_label}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>{getHumanFieldInfo(a.target_field).name}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>{a.status === 'active' ? 'Saved' : 'Undone'}</td>
                    <td className="py-2 px-3">
                      {a.status === 'active' && (
                        <button
                          type="button"
                          onClick={async () => {
                            await fetch(`/api/label-review/aliases/${a.id}/revoke`, {
                              method: 'POST',
                              headers: { 'Content-Type': 'application/json' },
                              body: JSON.stringify({ reason: 'user_revoked' }),
                            });
                            await loadAll();
                          }}
                          className={`px-2 py-1 text-xs ${t.secondaryBtn}`}
                        >
                          Undo
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {deferred.map((d, idx) => (
                  <tr key={`def-${idx}`} className={t.tableRowHover}>
                    <td className={`py-2 px-3 ${t.textMuted}`}>{formatColomboDate(d.created_at)}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>{d.symbols_csv || '-'}</td>
                    <td className={`py-2 px-3 font-medium ${t.textPrimary}`}>{d.label}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>{d.status === 'later' ? 'Ask me later' : 'Skipped'}</td>
                    <td className={`py-2 px-3 ${t.textSecondary}`}>Deferred</td>
                    <td className="py-2 px-3">
                      <button
                        type="button"
                        onClick={async () => {
                          await fetch('/api/label-review/reopen', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                              raw_label: d.label,
                              statement_type: d.statement_type,
                              section: d.section,
                            }),
                          });
                          await loadAll();
                        }}
                        className={`px-2 py-1 text-xs ${t.secondaryBtn}`}
                      >
                        Re-open
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {mainTab === 'advanced' && (
          <div className="p-5 space-y-6 text-xs">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <KpiCard label="Pending groups" value={stats?.pending_groups ?? 0} />
              <KpiCard
                label="Active learned aliases"
                value={stats?.active_learned_aliases ?? 0}
                subtext={`C:${stats?.learned_by_scope.company ?? 0} S:${stats?.learned_by_scope.sector ?? 0} G:${stats?.learned_by_scope.global ?? 0}`}
                tone="blue"
              />
              <KpiCard label="Revoked aliases" value={stats?.revoked_aliases ?? 0} />
              <KpiCard
                label="Layout templates"
                value={stats?.layout_memory_templates ?? 0}
                subtext={`${stats?.layout_memory_reuses ?? 0} reuses`}
                tone="purple"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleExportAliases}
                className={`px-2.5 py-1.5 ${t.secondaryBtn} flex items-center gap-1`}
              >
                <Download className="w-3.5 h-3.5" /> Export JSON
              </button>
              <label className={`px-2.5 py-1.5 ${t.secondaryBtn} flex items-center gap-1 cursor-pointer`}>
                <Upload className="w-3.5 h-3.5" /> Import JSON
                <input type="file" accept="application/json" className="hidden" onChange={handleImportAliases} />
              </label>
            </div>

            <div>
              <h3 className={`font-semibold ${t.textPrimary} mb-2`}>
                Hidden non-blocking labels ({hiddenQueue.length})
              </h3>
              <div className={`max-h-48 overflow-y-auto border ${t.divider} rounded-lg divide-y ${t.divider}`}>
                {hiddenQueue.map((h) => (
                  <div key={groupKey(h)} className="px-3 py-1.5 flex items-center justify-between">
                    <span className={t.textPrimary}>{h.label}</span>
                    <span className={`font-mono ${t.textMuted}`}>
                      {h.statement_type} / {h.section || 'none'} ({h.symbols.join(', ')})
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className={`font-semibold ${t.textPrimary} mb-2`}>Layout memory templates ({layouts.length})</h3>
              <div className={`max-h-48 overflow-y-auto border ${t.divider} rounded-lg divide-y ${t.divider}`}>
                {layouts.map((tmpl) => (
                  <div key={tmpl.id} className="px-3 py-1.5 flex items-center justify-between">
                    <span className={`font-semibold ${t.textPrimary}`}>{tmpl.symbol}</span>
                    <span className={`font-mono ${t.textSecondary}`}>{tmpl.statement_type}</span>
                    <span className={t.textSecondary}>{tmpl.mappings.length} fields</span>
                    <span className={t.textMuted}>{tmpl.reuse_count} reuses</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>

      {showHowModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className={`${t.card} max-w-lg w-full p-5 space-y-4 shadow-2xl`}>
            <div className="flex items-center justify-between">
              <h2 className={`text-base font-bold ${t.textPrimary}`}>How fixing unreadable rows works</h2>
              <button type="button" onClick={() => setShowHowModal(false)} className={`${t.textMuted} hover:opacity-80`}>
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className={`text-sm ${t.textSecondary}`}>
              Sometimes a company uses a slightly different row name in its PDF, such as{' '}
              <strong className={t.textPrimary}>&quot;Basic/diluted earnings per share (Rs.)&quot;</strong> instead of{' '}
              <strong className={t.textPrimary}>&quot;Basic EPS&quot;</strong>.
            </p>
            <div className={`${getBadgeClass('emerald', t.isDark)} rounded-lg p-3 text-xs space-y-1`}>
              <div className="font-semibold">Example: EPS row</div>
              <div>1. Highlighted row in PDF shows &quot;Basic/diluted earnings per share (Rs.) ... 1.00&quot;.</div>
              <div>2. You confirm it means <strong>Basic EPS</strong>.</div>
              <div>3. The app checks: profit attributable to owners / shares = 0.99 (matches 1.00 within 5%).</div>
              <div>4. Result: <strong>Needs review → Verified</strong>.</div>
            </div>
            <div className="text-right">
              <button
                type="button"
                onClick={() => setShowHowModal(false)}
                className={`px-4 py-1.5 text-xs font-semibold ${t.primaryBtn}`}
              >
                Got it
              </button>
            </div>
          </div>
        </div>
      )}
    </PageShell>
  );
}
