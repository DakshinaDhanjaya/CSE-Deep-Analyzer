import React, { useEffect, useState } from 'react';
import { ExternalLink, Info, X } from 'lucide-react';

export type MacroReferenceTarget =
  | { kind: 'pillar'; key: string }
  | { kind: 'sector'; sector: string };

interface IndicatorRef {
  key: string;
  label: string;
  value: number | null;
  text_value: string | null;
  unit: string;
  as_of_date: string | null;
  source_org: string;
  source_tier: string;
  source_url: string | null;
}

interface NewsEvidenceRef {
  headline: string;
  source: string;
  published_date: string | null;
  url: string | null;
  rule: string;
  score_delta: number | null;
}

interface PillarRef {
  key: string;
  label: string;
  weight: number;
  score: number | null;
  confidence: number | null;
  age_days: number | null;
  freshness_mult: number | null;
  effective_weight: number;
  weighted_contribution_pts: number;
  status: string;
  note: string;
  evidence: string;
  formula: string;
  indicators: IndicatorRef[];
  news_evidence: NewsEvidenceRef[];
  evidence_note: string | null;
  sources: string[];
}

interface SectorContribRef {
  key: string;
  label: string;
  pillar_score: number;
  beta: number;
  weight: number;
  freshness_mult: number;
  confidence: number;
  raw_contribution: number;
  display_pts: number;
  direction: 'positive' | 'negative' | 'neutral';
  note: string;
}

interface SectorRef {
  sector: string;
  macro_impact_score: number | null;
  macro_stance: string | null;
  expected_return_adj_pct: number | null;
  top_drivers: string | null;
  active_event_count: number;
  numerator_sum?: number;
  denominator?: number;
  raw_ratio: number;
  formula: string;
  contributions: SectorContribRef[];
  event_overlays: Array<{
    id?: string;
    title: string;
    category: string;
    score_delta: number | null;
    effective_from?: string;
    expires_at?: string;
    source_url: string | null;
    notes: string;
  }>;
  news_note: string | null;
}

interface MacroReferencePayload {
  disclaimer: string;
  macro_regime_version: string;
  as_of_date: string | null;
  overall_score: number | null;
  coverage: number | null;
  regime_label: string | null;
  pillars: Record<string, PillarRef>;
  sectors: Record<string, SectorRef>;
}

const isSafeUrl = (u: string | null | undefined): u is string =>
  typeof u === 'string' && (u.startsWith('https://') || u.startsWith('http://'));

export const MacroReferenceModal: React.FC<{
  target: MacroReferenceTarget | null;
  onClose: () => void;
  isDark?: boolean;
}> = ({ target, onClose, isDark = true }) => {
  const [payload, setPayload] = useState<MacroReferencePayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!target) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [target, onClose]);

  useEffect(() => {
    if (!target) return;
    let active = true;
    setLoading(true);
    setError(null);
    fetch('/api/macro-regime/reference')
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: MacroReferencePayload) => {
        if (active) setPayload(data);
      })
      .catch((err) => {
        if (active) setError(err?.message || 'Failed to load macro reference payload.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [target]);

  if (!target) return null;

  const pillar = target.kind === 'pillar' ? payload?.pillars?.[target.key] : null;
  const sector = target.kind === 'sector' ? payload?.sectors?.[target.sector] : null;
  const panelCls = isDark
    ? 'bg-[#0B0F19] border-slate-700 text-slate-100'
    : 'bg-white border-slate-300 text-slate-900';
  const subCls = isDark
    ? 'bg-slate-900/70 border-slate-800 text-slate-300'
    : 'bg-slate-50 border-slate-200 text-slate-700';
  const mutedCls = isDark ? 'text-slate-400' : 'text-slate-500';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Macro Reference and Calculation Audit"
      onClick={onClose}
    >
      <div
        className={`w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-xl border shadow-2xl p-5 space-y-4 ${panelCls}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-700/60 pb-3">
          <div className="space-y-1">
            <span className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider bg-amber-500/15 text-amber-400 border border-amber-500/30">
              <Info size={11} />
              Reference &amp; Audit Only — Not a Recommendation
            </span>
            <h2 className="text-base font-bold">
              {target.kind === 'pillar'
                ? pillar?.label || target.key
                : sector?.sector || target.sector}
            </h2>
            {payload && (
              <p className={`text-[11px] font-mono ${mutedCls}`}>
                {payload.macro_regime_version} · Snapshot {payload.as_of_date || '—'} · Overall{' '}
                {payload.overall_score != null
                  ? `${payload.overall_score >= 0 ? '+' : ''}${payload.overall_score}`
                  : '—'}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close reference modal"
            className={`p-1.5 rounded-lg border ${
              isDark
                ? 'border-slate-700 hover:bg-slate-800 text-slate-300'
                : 'border-slate-300 hover:bg-slate-100 text-slate-700'
            }`}
          >
            <X size={16} />
          </button>
        </div>

        {loading && <p className={`text-xs font-mono ${mutedCls}`}>Loading provenance &amp; formula breakdown…</p>}
        {error && <p className="text-xs font-mono text-rose-400">{error}</p>}

        {!loading && !error && target.kind === 'pillar' && pillar && (
          <div className="space-y-4 text-xs">
            <div className={`rounded-lg border p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono ${subCls}`}>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Score</div>
                <div className={`text-sm font-bold ${(pillar.score ?? 0) > 0 ? 'text-emerald-400' : (pillar.score ?? 0) < 0 ? 'text-rose-400' : ''}`}>
                  {pillar.score != null ? `${pillar.score >= 0 ? '+' : ''}${pillar.score.toFixed(3)}` : 'Missing'}
                </div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Weight</div>
                <div className="text-sm font-bold">{(pillar.weight * 100).toFixed(0)}%</div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Net Contrib</div>
                <div className="text-sm font-bold">
                  {pillar.weighted_contribution_pts >= 0 ? '+' : ''}
                  {pillar.weighted_contribution_pts.toFixed(2)} pts
                </div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Age / Fresh</div>
                <div className="text-sm font-bold">
                  {pillar.age_days != null ? `${pillar.age_days}d` : '—'} ·{' '}
                  {pillar.freshness_mult != null ? `${Math.round(pillar.freshness_mult * 100)}%` : '0%'}
                </div>
              </div>
            </div>

            <div className={`rounded-lg border p-3 space-y-1 font-mono text-[11px] ${subCls}`}>
              <div className={`font-sans font-semibold text-xs ${isDark ? 'text-slate-100' : 'text-slate-800'}`}>
                Exact Formula
              </div>
              <div>{pillar.formula}</div>
              {pillar.note && <div className={mutedCls}>Readout: {pillar.note}</div>}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider">Official Sources &amp; Dates</h3>
              {pillar.indicators.length === 0 ? (
                <p className={mutedCls}>No persisted official indicator rows for this pillar.</p>
              ) : (
                <div className="space-y-1.5">
                  {pillar.indicators.map((ind) => (
                    <div key={ind.key} className={`rounded-lg border p-2.5 flex flex-wrap items-center justify-between gap-2 ${subCls}`}>
                      <div>
                        <div className="font-semibold">
                          {ind.label}:{' '}
                          <span className="font-mono">
                            {ind.value != null ? `${ind.value} ${ind.unit}`.trim() : ind.text_value || '—'}
                          </span>
                        </div>
                        <div className={`text-[10px] font-mono ${mutedCls}`}>
                          {ind.source_org || 'Unknown source'} ({ind.source_tier || '—'}) · as of {ind.as_of_date || '—'}
                        </div>
                      </div>
                      {isSafeUrl(ind.source_url) && (
                        <a
                          href={ind.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[10px] font-mono text-blue-400 hover:underline"
                        >
                          Source <ExternalLink size={11} />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider">Matched News / Evidence Logic</h3>
              {pillar.news_evidence.length === 0 ? (
                <p className={`rounded-lg border p-2.5 text-[11px] ${subCls} ${mutedCls}`}>
                  {pillar.evidence_note || 'Driven by deterministic macro sensitivity formula (no specific news article matched)'}
                </p>
              ) : (
                <div className="space-y-1.5">
                  {pillar.news_evidence.map((ev, i) => (
                    <div key={i} className={`rounded-lg border p-2.5 space-y-1 ${subCls}`}>
                      <div className="font-semibold">{ev.headline}</div>
                      <div className={`text-[10px] font-mono ${mutedCls}`}>
                        {ev.source} · {ev.published_date || '—'} · Rule: <span className="text-emerald-400">{ev.rule}</span>
                      </div>
                      {isSafeUrl(ev.url) && (
                        <a
                          href={ev.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[10px] font-mono text-blue-400 hover:underline"
                        >
                          Open evidence link <ExternalLink size={11} />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {!loading && !error && target.kind === 'sector' && sector && (
          <div className="space-y-4 text-xs">
            <div className={`rounded-lg border p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono ${subCls}`}>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Macro Impact</div>
                <div
                  className={`text-sm font-bold ${
                    (sector.macro_impact_score ?? 0) >= 12
                      ? 'text-emerald-400'
                      : (sector.macro_impact_score ?? 0) <= -12
                      ? 'text-rose-400'
                      : 'text-amber-400'
                  }`}
                >
                  {sector.macro_impact_score != null
                    ? `${sector.macro_impact_score >= 0 ? '+' : ''}${sector.macro_impact_score.toFixed(1)}`
                    : '—'}
                </div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Stance</div>
                <div className="text-sm font-bold">{sector.macro_stance || '—'}</div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Exp Ret Adj</div>
                <div className="text-sm font-bold">
                  {sector.expected_return_adj_pct != null
                    ? `${sector.expected_return_adj_pct >= 0 ? '+' : ''}${sector.expected_return_adj_pct.toFixed(2)}%`
                    : '—'}
                </div>
              </div>
              <div>
                <div className={`text-[10px] ${mutedCls}`}>Raw Ratio</div>
                <div className="text-sm font-bold">
                  {sector.raw_ratio >= 0 ? '+' : ''}
                  {sector.raw_ratio.toFixed(4)}
                </div>
              </div>
            </div>

            <div className={`rounded-lg border p-3 font-mono text-[10px] space-y-1 ${subCls}`}>
              <div className={`font-sans font-semibold text-xs ${isDark ? 'text-slate-100' : 'text-slate-800'}`}>
                Exact Sector Sensitivity Formula
              </div>
              <div>{sector.formula}</div>
              <div className={mutedCls}>
                Negative pillar score × negative sector beta = positive tailwind (e.g., USD-earners benefit when USD/LKR weakens).
              </div>
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider">Per-Pillar Contributions</h3>
              <div className="overflow-x-auto rounded-lg border border-slate-800">
                <table className="w-full text-[11px] font-mono">
                  <thead className={isDark ? 'bg-slate-900 text-slate-400' : 'bg-slate-100 text-slate-600'}>
                    <tr>
                      <th className="text-left px-2.5 py-1.5">Pillar</th>
                      <th className="text-right px-2 py-1.5">Score</th>
                      <th className="text-right px-2 py-1.5">Beta</th>
                      <th className="text-right px-2 py-1.5">Wt</th>
                      <th
                        className="text-right px-2.5 py-1.5"
                        title="Numerator contribution (beta × score × weight × freshness × confidence) scaled by ×10 for readability"
                      >
                        Delta (×10 num.)
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {sector.contributions.map((c) => (
                      <tr key={c.key} className="border-t border-slate-800/70">
                        <td className="px-2.5 py-1.5 font-sans">{c.label}</td>
                        <td className="px-2 py-1.5 text-right">
                          {c.pillar_score >= 0 ? '+' : ''}
                          {c.pillar_score.toFixed(2)}
                        </td>
                        <td className="px-2 py-1.5 text-right">
                          {c.beta >= 0 ? '+' : ''}
                          {c.beta.toFixed(2)}
                        </td>
                        <td className="px-2 py-1.5 text-right">{(c.weight * 100).toFixed(0)}%</td>
                        <td
                          className={`px-2.5 py-1.5 text-right font-bold ${
                            c.direction === 'positive'
                              ? 'text-emerald-400'
                              : c.direction === 'negative'
                              ? 'text-rose-400'
                              : mutedCls
                          }`}
                        >
                          {c.display_pts >= 0 ? '+' : ''}
                          {c.display_pts.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {sector.denominator != null && sector.denominator > 0 && (
                <div className={`text-[10px] font-mono ${mutedCls}`}>
                  sum(Delta ÷ 10) / denominator ={' '}
                  {(sector.numerator_sum ?? 0).toFixed(5)} / {sector.denominator.toFixed(5)} ={' '}
                  <strong className={isDark ? 'text-slate-200' : 'text-slate-800'}>
                    {sector.raw_ratio >= 0 ? '+' : ''}
                    {sector.raw_ratio.toFixed(4)}
                  </strong>{' '}
                  (Raw Ratio)
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider">Sector Event Overlays / News</h3>
              {sector.event_overlays.length === 0 ? (
                <p className={`rounded-lg border p-2.5 text-[11px] ${subCls} ${mutedCls}`}>
                  {sector.news_note || 'Driven by deterministic macro sensitivity formula (no specific news article matched)'}
                </p>
              ) : (
                sector.event_overlays.map((ev, i) => (
                  <div key={ev.id || i} className={`rounded-lg border p-2.5 space-y-1 ${subCls}`}>
                    <div className="font-semibold">{ev.title}</div>
                    <div className={`text-[10px] font-mono ${mutedCls}`}>
                      {ev.category} · delta {ev.score_delta ?? 0} · {ev.effective_from || '—'} → {ev.expires_at || '—'}
                    </div>
                    {ev.notes && <div className="text-[11px]">{ev.notes}</div>}
                    {isSafeUrl(ev.source_url) && (
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[10px] font-mono text-blue-400 hover:underline"
                      >
                        Source <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
