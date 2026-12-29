import React, { useEffect } from 'react';
import { ExternalLink, Info, X } from 'lucide-react';
import { type MacroReferencePayload, safeHttpUrl } from '../lib/macroReference.ts';

export type MacroReferenceTarget =
  | { kind: 'pillar'; key: string }
  | { kind: 'sector'; sector: string };

interface Props {
  target: MacroReferenceTarget | null;
  payload: MacroReferencePayload | null;
  onClose: () => void;
}

export const MacroReferenceModal: React.FC<Props> = ({ target, payload, onClose }) => {
  useEffect(() => {
    if (!target) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [target, onClose]);

  if (!target) return null;

  const pillar = target.kind === 'pillar' ? payload?.pillars?.[target.key] : null;
  const sector = target.kind === 'sector' ? payload?.sectors?.[target.sector] : null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Macro Reference and Calculation Audit"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-xl border border-slate-700 bg-[#0B0F19] text-slate-100 shadow-2xl p-4 sm:p-5 space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
          <div className="space-y-1 min-w-0">
            <span className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider bg-amber-500/15 text-amber-300 border border-amber-500/30">
              <Info size={11} />
              Reference &amp; Audit Only — Not a Recommendation
            </span>
            <h2 className="text-base font-bold truncate">
              {target.kind === 'pillar' ? pillar?.label || target.key : sector?.sector || target.sector}
            </h2>
            {payload && (
              <p className="text-[11px] font-mono text-slate-400">
                {payload.macro_regime_version} · Snapshot {payload.as_of_date || '—'} · Top-10{' '}
                {payload.overall_score != null
                  ? `${payload.overall_score >= 0 ? '+' : ''}${payload.overall_score.toFixed(1)}`
                  : '—'}
                {payload.legacy_snapshot_score != null &&
                  Math.abs(payload.legacy_snapshot_score - (payload.overall_score ?? 0)) > 0.2 && (
                    <span> (legacy 6-factor: {payload.legacy_snapshot_score >= 0 ? '+' : ''}{payload.legacy_snapshot_score.toFixed(1)})</span>
                  )}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close reference modal"
            className="p-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300 shrink-0"
          >
            <X size={16} />
          </button>
        </div>

        {!payload && (
          <p className="text-xs font-mono text-slate-400">
            No synced official macro indicators available yet.
          </p>
        )}

        {payload && target.kind === 'pillar' && pillar && (
          <div className="space-y-4 text-xs">
            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono">
              <div>
                <div className="text-[10px] text-slate-400">Score</div>
                <div className={`text-sm font-bold ${(pillar.score ?? 0) > 0 ? 'text-emerald-400' : (pillar.score ?? 0) < 0 ? 'text-rose-400' : 'text-slate-200'}`}>
                  {pillar.score != null ? `${pillar.score >= 0 ? '+' : ''}${pillar.score.toFixed(3)}` : 'Missing'}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Weight</div>
                <div className="text-sm font-bold">{(pillar.weight * 100).toFixed(0)}%</div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Net Contrib</div>
                <div className="text-sm font-bold">
                  {pillar.weighted_contribution_pts >= 0 ? '+' : ''}
                  {pillar.weighted_contribution_pts.toFixed(2)} pts
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Age / Fresh</div>
                <div className="text-sm font-bold">
                  {pillar.age_days != null ? `${pillar.age_days}d` : '—'} ·{' '}
                  {pillar.freshness_mult != null ? `${Math.round(pillar.freshness_mult * 100)}%` : '0%'}
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 space-y-1 font-mono text-[11px]">
              <div className="font-sans font-semibold text-xs text-slate-100">Exact Formula</div>
              <div className="break-words">{pillar.formula}</div>
              {pillar.note && <div className="text-slate-400">Readout: {pillar.note}</div>}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Official Sources &amp; Dates</h3>
              {pillar.indicators.length === 0 ? (
                <p className="text-slate-400">No synced official indicator rows for this pillar.</p>
              ) : (
                <div className="space-y-1.5">
                  {pillar.indicators.map((ind) => {
                    const href = safeHttpUrl(ind.source_url);
                    return (
                      <div key={ind.key} className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 flex flex-wrap items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold break-words">
                            {ind.label}:{' '}
                            <span className="font-mono">
                              {ind.value != null ? `${ind.value} ${ind.unit}`.trim() : ind.text_value || '—'}
                            </span>
                          </div>
                          <div className="text-[10px] font-mono text-slate-400">
                            {ind.source_org || 'Official Source'} ({ind.source_tier || '—'}) · as of {ind.as_of_date || '—'}
                          </div>
                        </div>
                        {href && (
                          <a
                            href={href}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[10px] font-mono text-blue-400 hover:underline shrink-0"
                          >
                            Source <ExternalLink size={11} />
                          </a>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Matched Evidence Logic</h3>
              {pillar.news_evidence.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 text-[11px] text-slate-400">
                  {pillar.evidence_note || 'Driven by deterministic macro sensitivity formula (no specific news article matched)'}
                </p>
              ) : (
                <div className="space-y-1.5">
                  {pillar.news_evidence.map((ev, i) => {
                    const href = safeHttpUrl(ev.url);
                    return (
                      <div key={i} className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 space-y-1">
                        <div className="font-semibold">{ev.headline}</div>
                        <div className="text-[10px] font-mono text-slate-400">
                          {ev.source} · {ev.published_date || '—'} · Rule: <span className="text-emerald-400">{ev.rule}</span>
                        </div>
                        {href && (
                          <a
                            href={href}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[10px] font-mono text-blue-400 hover:underline"
                          >
                            Open evidence link <ExternalLink size={11} />
                          </a>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}

        {payload && target.kind === 'sector' && sector && (
          <div className="space-y-4 text-xs">
            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono">
              <div>
                <div className="text-[10px] text-slate-400">Macro Impact</div>
                <div className={`text-sm font-bold ${(sector.macro_impact_score ?? 0) >= 12 ? 'text-emerald-400' : (sector.macro_impact_score ?? 0) <= -12 ? 'text-rose-400' : 'text-amber-300'}`}>
                  {sector.macro_impact_score != null ? `${sector.macro_impact_score >= 0 ? '+' : ''}${sector.macro_impact_score.toFixed(1)}` : '—'}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Stance</div>
                <div className="text-sm font-bold">{sector.macro_stance || '—'}</div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Exp Ret Adj</div>
                <div className="text-sm font-bold">
                  {sector.expected_return_adj_pct != null ? `${sector.expected_return_adj_pct >= 0 ? '+' : ''}${sector.expected_return_adj_pct.toFixed(2)}%` : '—'}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400">Raw Ratio</div>
                <div className="text-sm font-bold">
                  {sector.raw_ratio >= 0 ? '+' : ''}
                  {sector.raw_ratio.toFixed(4)}
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 font-mono text-[10px] space-y-1">
              <div className="font-sans font-semibold text-xs text-slate-100">Exact Sector Sensitivity Formula</div>
              <div className="break-words">{sector.formula}</div>
              <div className="text-slate-400">
                Negative pillar score × negative sector beta = positive tailwind (e.g., USD-earners benefit when USD/LKR weakens).
              </div>
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Per-Pillar Contributions</h3>
              <div className="overflow-x-auto rounded-lg border border-slate-800">
                <table className="w-full text-[11px] font-mono">
                  <thead className="bg-slate-900 text-slate-400">
                    <tr>
                      <th className="text-left px-2.5 py-1.5">Pillar</th>
                      <th className="text-right px-2 py-1.5">Score</th>
                      <th className="text-right px-2 py-1.5">Beta</th>
                      <th className="text-right px-2 py-1.5">Wt</th>
                      <th
                        className="text-right px-2.5 py-1.5 whitespace-nowrap"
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
                        <td className="px-2 py-1.5 text-right">{c.pillar_score >= 0 ? '+' : ''}{c.pillar_score.toFixed(2)}</td>
                        <td className="px-2 py-1.5 text-right">{c.beta >= 0 ? '+' : ''}{c.beta.toFixed(2)}</td>
                        <td className="px-2 py-1.5 text-right">{(c.weight * 100).toFixed(0)}%</td>
                        <td className={`px-2.5 py-1.5 text-right font-bold ${c.direction === 'positive' ? 'text-emerald-400' : c.direction === 'negative' ? 'text-rose-400' : 'text-slate-400'}`}>
                          {c.display_pts >= 0 ? '+' : ''}{c.display_pts.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {sector.denominator > 0 && (
                <div className="text-[10px] font-mono text-slate-400">
                  sum(Delta ÷ 10) / denominator = {sector.numerator_sum.toFixed(5)} / {sector.denominator.toFixed(5)} ={' '}
                  <strong className="text-slate-200">
                    {sector.raw_ratio >= 0 ? '+' : ''}
                    {sector.raw_ratio.toFixed(4)}
                  </strong>{' '}
                  (Raw Ratio)
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Sector Event Overlays</h3>
              {sector.event_overlays.length === 0 ? (
                <p className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 text-[11px] text-slate-400">
                  {sector.news_note || 'Driven by deterministic macro sensitivity formula (no specific news article matched)'}
                </p>
              ) : (
                sector.event_overlays.map((ev, i) => (
                  <div key={ev.id || i} className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 space-y-1">
                    <div className="font-semibold">{ev.title}</div>
                    <div className="text-[10px] font-mono text-slate-400">
                      {ev.category} · delta {ev.score_delta ?? 0} · {ev.effective_from || '—'} → {ev.expires_at || '—'}
                    </div>
                    {ev.notes && <div className="text-[11px]">{ev.notes}</div>}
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
