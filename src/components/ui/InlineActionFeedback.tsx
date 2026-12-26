import { useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, X } from 'lucide-react';
import { useThemeTokens } from '../../theme.js';

export type ActionFeedbackState = 'idle' | 'running' | 'success' | 'no_change' | 'error';

export interface InlineFeedbackItem {
  state: ActionFeedbackState;
  action?: string;
  stage?: string;
  summary?: string;
  beforeStatus?: string | null;
  afterStatus?: string | null;
  fieldsUpdated?: number;
  detail?: string | null;
  elapsedSec?: number;
  updatedAt?: number;
}

function formatAgo(ts?: number): string {
  if (!ts) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 15) return 'just now';
  if (diffSec < 60) return `${diffSec}s ago`;
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  return `${Math.floor(mins / 60)}h ago`;
}

export function InlineTransitionPill({
  before,
  after,
}: {
  before: string;
  after: string;
}) {
  const t = useThemeTokens();
  if (!before || !after || before === after) return null;
  return (
    <span
      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[var(--r-badge)] text-[9px] font-mono font-bold whitespace-nowrap border ${
        t.isDark
          ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
          : 'bg-emerald-50 border-emerald-300 text-emerald-800'
      }`}
    >
      <span className="opacity-75">{before}</span>
      <span>→</span>
      <span>{after}</span>
    </span>
  );
}

export function InlineActionFeedback({
  item,
  onDismiss,
  variant = 'row',
  className = '',
}: {
  item?: InlineFeedbackItem | null;
  onDismiss?: () => void;
  variant?: 'row' | 'card';
  className?: string;
}) {
  const t = useThemeTokens();
  const [showDetail, setShowDetail] = useState(false);

  if (!item || item.state === 'idle') return null;

  const isRow = variant === 'row';
  const baseBox = isRow
    ? 'px-2 py-1 text-[10px] leading-snug rounded-[var(--r-badge)] border font-mono'
    : 'px-2.5 py-1.5 text-[10.5px] leading-snug rounded-[var(--r-btn)] border font-mono';

  if (item.state === 'running') {
    return (
      <div
        role="status"
        aria-live="polite"
        className={`${baseBox} flex items-center gap-1.5 ${
          t.isDark
            ? 'bg-blue-500/10 border-blue-500/35 text-blue-300'
            : 'bg-blue-50 border-blue-200 text-blue-800'
        } ${className}`}
      >
        <Loader2 size={11} className="animate-spin shrink-0" />
        <span className="font-bold whitespace-nowrap">{item.action || 'Working…'}</span>
        {item.stage && <span className="opacity-85 truncate">{item.stage}</span>}
        {typeof item.elapsedSec === 'number' && item.elapsedSec > 0 && (
          <span className="ml-auto tabular-nums opacity-75 shrink-0">{item.elapsedSec.toFixed(0)}s</span>
        )}
      </div>
    );
  }

  const toneCls =
    item.state === 'success'
      ? t.isDark
        ? 'bg-emerald-500/12 border-emerald-500/40 text-emerald-300'
        : 'bg-emerald-50 border-emerald-300 text-emerald-800'
      : item.state === 'no_change'
        ? t.isDark
          ? 'bg-slate-500/12 border-slate-500/35 text-slate-300'
          : 'bg-slate-100 border-slate-300 text-slate-700'
        : t.isDark
          ? 'bg-rose-500/12 border-rose-500/40 text-rose-300'
          : 'bg-rose-50 border-rose-300 text-rose-800';

  const hasTransition =
    Boolean(item.beforeStatus && item.afterStatus && item.beforeStatus !== item.afterStatus);
  const ago = formatAgo(item.updatedAt);

  return (
    <div role="status" aria-live="polite" className={`${baseBox} space-y-1 ${toneCls} ${className}`}>
      <div className="flex items-start gap-1.5 min-w-0">
        {item.state === 'success' ? (
          <CheckCircle2 size={11} className="shrink-0 mt-0.5" />
        ) : item.state === 'error' ? (
          <AlertCircle size={11} className="shrink-0 mt-0.5" />
        ) : (
          <span className="shrink-0 leading-none mt-0.5 font-bold">•</span>
        )}
        <div className="flex-1 min-w-0 flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
          <span className="break-words">{item.summary || (item.state === 'success' ? 'Completed' : item.state === 'no_change' ? 'No changes needed' : 'Action failed')}</span>
          {hasTransition && item.beforeStatus && item.afterStatus && (
            <InlineTransitionPill before={item.beforeStatus} after={item.afterStatus} />
          )}
          {item.detail && item.detail !== item.summary && (
            <button
              type="button"
              onClick={() => setShowDetail((v) => !v)}
              className="underline opacity-80 hover:opacity-100 text-[9px] shrink-0"
            >
              {showDetail ? 'Hide detail' : 'Details'}
            </button>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0 ml-1">
          {ago && <span className="text-[9px] opacity-65 whitespace-nowrap">{ago}</span>}
          {onDismiss && (
            <button
              type="button"
              aria-label="Dismiss feedback"
              onClick={onDismiss}
              className="opacity-65 hover:opacity-100 p-0.5 rounded"
            >
              <X size={10} />
            </button>
          )}
        </div>
      </div>
      {showDetail && item.detail && (
        <div className="text-[9.5px] opacity-85 break-words whitespace-pre-wrap border-t border-current/15 pt-1">
          {item.detail}
        </div>
      )}
    </div>
  );
}
