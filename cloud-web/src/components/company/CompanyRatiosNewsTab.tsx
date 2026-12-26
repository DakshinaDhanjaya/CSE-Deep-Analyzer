import { useMemo, useState } from 'react';
import { Newspaper, Scale, Search } from 'lucide-react';
import { formatCompactLkrSmart } from '../../lib/metricGlossary.ts';
import { fmtNum, fmtSigned, parseQualitativeItems, qualRiskBadgeClass } from '../../lib/format.ts';
import { extractQuantInsights, fmtDecPct, fmtMult, fmtPct, fmtScore } from '../../lib/quantInsights.ts';
import type { AnnouncementRow, ComputedRatio, MergedFundamental, QualitativeScan, ScoreRow } from '../../types.ts';
import { SectionCard } from '../ui/MetricHelp.tsx';

interface CompanyRatiosNewsTabProps {
  symbol: string;
  finSector: boolean;
  score: ScoreRow | null;
  ratio: ComputedRatio | null;
  merged: MergedFundamental | null;
  scans: QualitativeScan[];
  announcements: AnnouncementRow[];
}

export default function CompanyRatiosNewsTab({
  symbol,
  finSector,
  score,
  ratio,
  merged,
  scans,
  announcements,
}: CompanyRatiosNewsTabProps) {
  const [catFilter, setCatFilter] = useState('ALL');
  const [search, setSearch] = useState('');

  const q = extractQuantInsights(score as any);
  const metrics = ((score?.drivers_json?.metrics || {}) as Record<string, any>);
  const numM = (k: string): number | null => {
    const v = metrics[k];
    if (v == null || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };

  const categories = useMemo(() => {
    const s = new Set<string>();
    announcements.forEach((a) => {
      if (a.category) s.add(a.category);
    });
    return ['ALL', ...Array.from(s).sort()];
  }, [announcements]);

  const filteredNews = useMemo(() => {
    const ql = search.trim().toLowerCase();
    return announcements.filter((a) => {
      if (catFilter !== 'ALL' && a.category !== catFilter) return false;
      if (ql && !`${a.title} ${a.category} ${a.published_at}`.toLowerCase().includes(ql)) return false;
      return true;
    });
  }, [announcements, catFilter, search]);

  const ratioGroups: Array<{ title: string; rows: Array<[string, string]> }> = [
    {
      title: 'Valuation',
      rows: [
        ['P/E (TTM)', (numM('pe') ?? ratio?.pe_ttm ?? merged?.price_earnings_ttm) != null ? `${fmtNum(numM('pe') ?? ratio?.pe_ttm ?? merged?.price_earnings_ttm, 1)}x` : 'Not reported'],
        ['P/B Ratio', (numM('pb') ?? ratio?.pb ?? merged?.price_book_fq) != null ? `${fmtNum(numM('pb') ?? ratio?.pb ?? merged?.price_book_fq, 2)}x` : 'Not reported'],
        ['Parent P/B', numM('parent_pb') != null ? fmtMult(numM('parent_pb'), 2) : '—'],
        ['Bank Justified P/B', q.bankJustifiedPb != null ? fmtMult(q.bankJustifiedPb, 2) : '—'],
        ['EV / EBIT', numM('ev_ebit') != null ? fmtMult(numM('ev_ebit'), 1) : finSector ? 'Bank N/A' : '—'],
        ['FCF Yield', numM('fcf_yield') != null ? fmtPct(numM('fcf_yield'), 1) : finSector ? 'Bank N/A' : '—'],
        ['Earnings Yield vs T-Bill', q.eySpreadVsTbill != null ? fmtDecPct(q.eySpreadVsTbill, 1, true) : '—'],
      ],
    },
    {
      title: 'Profitability & Returns',
      rows: [
        ['ROE', (numM('roe') ?? ratio?.roe ?? merged?.return_on_equity) != null ? `${fmtNum(numM('roe') ?? ratio?.roe ?? merged?.return_on_equity, 1)}%` : 'Not reported'],
        ['5Y Median ROE', q.roe5yMedian != null ? fmtPct(q.roe5yMedian, 1) : '—'],
        ['ROA', merged?.return_on_assets != null ? `${fmtNum(merged.return_on_assets, 1)}%` : 'Not reported'],
        ['ROIC', numM('roic') != null ? fmtPct(numM('roic'), 1) : finSector ? 'Bank N/A' : '—'],
        ['ROCE', numM('roce') != null ? fmtPct(numM('roce'), 1) : finSector ? 'Bank N/A' : '—'],
        ['Net Margin', finSector ? 'Bank N/A' : (numM('net_margin') ?? ratio?.net_margin) != null ? `${fmtNum(numM('net_margin') ?? ratio?.net_margin, 1)}%` : 'Not reported'],
      ],
    },
    {
      title: 'Financial Health',
      rows: [
        ['Debt / Equity', finSector ? 'Bank N/A' : (numM('debt_equity') ?? ratio?.debt_to_equity ?? merged?.debt_to_equity) != null ? fmtNum(numM('debt_equity') ?? ratio?.debt_to_equity ?? merged?.debt_to_equity, 2) : 'Not reported'],
        ['Interest Coverage', finSector ? 'Bank N/A' : numM('interest_coverage') != null ? fmtMult(numM('interest_coverage'), 1) : '—'],
        ["Altman Z''", finSector ? 'Bank N/A' : numM('altman_z2') != null ? fmtNum(numM('altman_z2'), 2) : '—'],
        ['Piotroski F-Score', numM('piotroski_f') != null ? `${fmtScore(numM('piotroski_f'), 0)} / 9` : '—'],
        ['5Y Cash Conversion', q.ccr5yCum != null ? fmtMult(q.ccr5yCum, 2) : '—'],
        ['Beneish M-Score', q.beneishM5 != null ? q.beneishM5.toFixed(2) : '—'],
      ],
    },
    {
      title: 'Growth, Dividends & Market Profile',
      rows: [
        ['EPS (TTM)', merged?.earnings_per_share_basic_ttm != null ? `Rs. ${fmtNum(merged.earnings_per_share_basic_ttm, 2)}` : 'Not reported'],
        ['Dividend Yield', (numM('dividend_yield') ?? ratio?.div_yield ?? merged?.dividends_yield) != null ? `${fmtNum(numM('dividend_yield') ?? ratio?.div_yield ?? merged?.dividends_yield, 2)}%` : '0.00%'],
        ['5Y Revenue CAGR', q.revCagr5y != null ? fmtDecPct(q.revCagr5y, 1, true) : '—'],
        ['5Y EPS CAGR', q.epsCagr5y != null ? fmtDecPct(q.epsCagr5y, 1, true) : '—'],
        ['Quarterly Profit YoY', q.qNpYoyPct != null ? fmtSigned(q.qNpYoyPct, 1, '%') : '—'],
        ['Beta (vs ASPI)', (ratio?.beta ?? merged?.beta) != null ? fmtNum(ratio?.beta ?? merged?.beta, 2) : 'Not reported'],
        ['52W High / Low', `${fmtNum(ratio?.week_52_high ?? merged?.week_52_high)} / ${fmtNum(ratio?.week_52_low ?? merged?.week_52_low)}`],
      ],
    },
  ];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <SectionCard
        className="lg:col-span-7"
        icon={<Scale size={14} className="text-sky-500" />}
        title="Key Financial Ratios"
        subtitle={`Authoritative snapshot for ${symbol}`}
        bodyClassName="p-4 grid grid-cols-1 md:grid-cols-2 gap-3.5"
      >
        {ratioGroups.map((grp) => (
          <div key={grp.title} className="glass-sub p-3 space-y-1.5">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)] pb-1 border-b border-[var(--border-subtle)]">
              {grp.title}
            </div>
            {grp.rows.map(([lbl, val]) => (
              <div key={lbl} className="flex justify-between items-center gap-2 py-1 border-b border-[var(--border-subtle)]/50 last:border-b-0 text-xs">
                <span className="text-[var(--text-secondary)]">{lbl}</span>
                <span className={`font-mono tabular-nums font-semibold ${val === 'Not reported' || val === 'Bank N/A' || val === '—' ? 'text-[var(--text-muted)] font-normal' : 'text-[var(--text-primary)]'}`}>
                  {val}
                </span>
              </div>
            ))}
          </div>
        ))}
      </SectionCard>

      <SectionCard
        className="lg:col-span-5"
        icon={<Newspaper size={14} className="text-emerald-500" />}
        title="Qualitative Review & Announcements"
        actions={<span className="text-[10px] font-mono text-[var(--text-muted)]">{filteredNews.length}/{announcements.length} announcements</span>}
        bodyClassName="p-4 space-y-3"
      >
        {scans.length > 0 && (() => {
          const sc = scans[0];
          const redFlags = parseQualitativeItems(sc.red_flags_json);
          const catalysts = parseQualitativeItems(sc.catalysts_json);
          const oo = formatCompactLkrSmart(sc.total_one_off_net_lkr);
          return (
            <div className="glass-sub p-3 text-xs space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)]">Business Risk Review</span>
                <span className={`px-2 py-0.5 rounded border text-[9px] uppercase font-semibold ${qualRiskBadgeClass(sc.overall_risk_level)}`}>
                  {sc.overall_risk_level}
                </span>
              </div>
              <p className="text-[11px] leading-relaxed text-[var(--text-secondary)] whitespace-pre-wrap">
                {sc.summary_short || 'Review completed for the latest filing.'}
              </p>
              {sc.total_one_off_net_lkr != null && (
                <div title={oo.exact} className="text-[10px] font-mono text-amber-700 dark:text-amber-300">
                  Net One-Off Impact: {oo.short}
                </div>
              )}
              {catalysts.length > 0 && (
                <div className="pl-2.5 border-l-2 border-emerald-500/70 space-y-1 text-[10px]">
                  <div className="font-bold uppercase text-emerald-700 dark:text-emerald-400">Catalysts ({catalysts.length})</div>
                  {catalysts.map((it, i) => <div key={i} className="text-[var(--text-secondary)]">+ {it.summary}</div>)}
                </div>
              )}
              {redFlags.length > 0 && (
                <div className="pl-2.5 border-l-2 border-rose-500/70 space-y-1 text-[10px]">
                  <div className="font-bold uppercase text-rose-700 dark:text-rose-400">Key Risks ({redFlags.length})</div>
                  {redFlags.map((it, i) => <div key={i} className="text-[var(--text-secondary)]">! {it.summary}</div>)}
                </div>
              )}
            </div>
          );
        })()}

        <div className="space-y-2.5 pt-2 border-t border-[var(--border-subtle)]">
          <div className="flex flex-wrap gap-1.5">
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCatFilter(cat)}
                className={`px-2 py-0.5 rounded-lg text-[10px] font-semibold border transition-colors ${
                  catFilter === cat ? 'accent-soft-btn' : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)]'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search announcements..."
              className="w-full glass-input pl-8 pr-3 py-1.5 text-xs"
            />
          </div>
          <div className="space-y-2 max-h-[540px] overflow-auto pr-1">
            {filteredNews.map((a) => (
              <div key={a.id} className="glass-sub p-2.5 text-xs space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
                  <span className="px-1.5 py-0.2 rounded border border-[var(--border-subtle)] text-[var(--text-muted)]">
                    {a.published_at?.slice(0, 10) || 'Undated'}
                  </span>
                  <span className="px-1.5 py-0.2 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[9px] font-sans uppercase text-[var(--text-secondary)]">
                    {a.category}
                  </span>
                </div>
                <div className="leading-snug text-[var(--text-primary)]">{a.title}</div>
              </div>
            ))}
            {filteredNews.length === 0 && (
              <div className="text-xs text-[var(--text-muted)] py-5 text-center">
                {announcements.length === 0 ? 'No recent announcements.' : 'No announcements match your search.'}
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
