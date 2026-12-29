import React from 'react';
import { Info } from 'lucide-react';
import type { MacroReferencePayload, PillarRef } from '../lib/macroReference.ts';
import type { MacroReferenceTarget } from './MacroReferenceModal.tsx';

interface Props {
  payload: MacroReferencePayload;
  onInspect: (target: MacroReferenceTarget) => void;
  compact?: boolean;
  mutedPalette?: boolean;
}

export const Top10MacroPillars: React.FC<Props> = ({
  payload,
  onInspect,
  compact = false,
  mutedPalette = false,
}) => {
  const populated = payload.categories.filter((c) => c.status === 'ok').length;
  const covPct = payload.coverage != null ? Math.round(payload.coverage * 100) : 0;
  const ccpi = payload.pillars.inflation?.indicators?.find((i) => i.key === 'ccpi_yoy_pct');
  const imfCpi = payload.pillars.inflation?.indicators?.find((i) => i.key === 'imf_cpi_yoy_pct');

  const scoreTone = (p: PillarRef) => {
    if (p.status !== 'ok' || p.score == null) return 'text-[var(--text-muted)]';
    if (p.score > 0.05) return 'text-emerald-700 dark:text-emerald-400';
    if (p.score < -0.05) return 'text-rose-700 dark:text-rose-400';
    return 'text-[var(--text-secondary)]';
  };

  return (
    <div className="space-y-2 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
        <div className="flex flex-wrap items-center gap-1.5 text-[var(--text-secondary)]">
          <span className="font-sans font-semibold uppercase tracking-wider text-[var(--text-primary)]">
            Top-10 SL Macro ({payload.macro_regime_version})
          </span>
          <span className="text-[var(--text-muted)]">·</span>
          <strong className={payload.overall_score != null && payload.overall_score < 0 ? 'text-rose-700 dark:text-rose-400' : 'text-[var(--text-primary)]'}>
            {payload.overall_score != null ? `${payload.overall_score >= 0 ? '+' : ''}${payload.overall_score.toFixed(1)}` : '—'}
          </strong>
          <span className="text-[var(--text-muted)]">· {populated}/10 live · Cov {covPct}%</span>
          {payload.legacy_snapshot_score != null &&
            Math.abs(payload.legacy_snapshot_score - (payload.overall_score ?? 0)) > 0.2 && (
              <span
                className="text-[var(--text-muted)]"
                title="Synced macro_regime_snapshots.overall_macro_score holds the legacy 6-factor score; Top-10 score is computed deterministically from synced macro_official_indicators."
              >
                · Legacy 6F: {payload.legacy_snapshot_score >= 0 ? '+' : ''}{payload.legacy_snapshot_score.toFixed(1)}
              </span>
            )}
        </div>
        {ccpi?.value != null && imfCpi?.value != null && (
          <span className="text-[9px] text-[var(--text-muted)]">
            CCPI {ccpi.value.toFixed(2)}% ({ccpi.as_of_date?.slice(0, 10) || '—'}) vs IMF {imfCpi.value.toFixed(1)}% ({imfCpi.as_of_date || '—'})
          </span>
        )}
      </div>

      <div className={`grid gap-1.5 ${compact ? 'grid-cols-2 sm:grid-cols-5' : 'grid-cols-2 sm:grid-cols-2 xl:grid-cols-5'}`}>
        {payload.categories.map((p) => {
          const freshPct = p.freshness_mult != null ? Math.round(p.freshness_mult * 100) : 0;
          const staleWarn = p.age_days != null && p.freshness_mult != null && p.freshness_mult < 0.7;
          return (
            <button
              key={p.key}
              type="button"
              onClick={() => onInspect({ kind: 'pillar', key: p.key })}
              className={`text-left rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] px-2 py-1.5 min-w-0 transition-colors ${
                mutedPalette ? 'hover:border-[var(--border-strong)]' : ''
              }`}
              title={`${p.label} (${Math.round(p.weight * 100)}% wt) · ${p.note} — click Why? for sources & formula`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="text-[9px] uppercase tracking-wide text-[var(--text-muted)] truncate">
                  {p.label}
                </span>
                <span className="inline-flex items-center gap-0.5 text-[9px] font-mono text-[var(--text-muted)] shrink-0">
                  {Math.round(p.weight * 100)}%
                  <Info size={9} />
                </span>
              </div>
              <div className={`text-[11px] font-mono font-semibold mt-0.5 truncate ${scoreTone(p)}`}>
                {p.status === 'ok' && p.score != null ? `${p.score >= 0 ? '+' : ''}${p.score.toFixed(2)}` : 'Missing'}
              </div>
              <div className={`text-[9px] font-mono truncate ${staleWarn ? 'text-amber-600 dark:text-amber-400' : 'text-[var(--text-muted)]'}`}>
                {p.status === 'ok'
                  ? `${p.age_days != null ? `${p.age_days}d` : '—'} · ${freshPct}% fresh`
                  : 'No synced data'}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};
