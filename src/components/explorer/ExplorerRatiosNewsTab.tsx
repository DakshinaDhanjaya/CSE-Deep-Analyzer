import { useMemo, useState } from 'react';
import { Newspaper, Scale, Search } from 'lucide-react';
import { formatExactLkr } from '../../lib/metricGlossary.js';
import { useThemeTokens } from '../../theme.js';
import type { RatiosNewsResponse } from '../../types.js';
import { AuditDrawer, SectionCard } from '../ui/MetricHelp.js';
import { StatusBadge } from '../ui/PagePrimitives.js';

interface ExplorerRatiosNewsTabProps {
  selectedSymbol: string;
  isFinSector: boolean;
  ratiosNews: RatiosNewsResponse | null;
  ratiosNewsLoading: boolean;
}

function fmtNum(val: any, digits = 2): string {
  const n = Number(val);
  if (val == null || val === '' || !Number.isFinite(n)) return 'Not reported';
  return n.toFixed(digits);
}

function fmtCompactLkr(val: any): { short: string; exact?: string } {
  const n = Number(val);
  if (val == null || !Number.isFinite(n)) return { short: 'Not reported' };
  const exact = formatExactLkr(n);
  const abs = Math.abs(n);
  if (abs >= 1e9) return { short: `Rs. ${(n / 1e9).toFixed(2)}B`, exact };
  if (abs >= 1e6) return { short: `Rs. ${(n / 1e6).toFixed(1)}M`, exact };
  return { short: `Rs. ${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`, exact };
}

function diffPct(a: any, b: any): number | null {
  const na = Number(a);
  const nb = Number(b);
  if (a == null || b == null || !Number.isFinite(na) || !Number.isFinite(nb) || nb === 0) return null;
  return ((na - nb) / Math.abs(nb)) * 100;
}

function formatQualItem(x: any): string {
  if (typeof x === 'string') return x;
  if (!x || typeof x !== 'object') return String(x);
  const head = x.summary || x.description || x.label || x.category || '';
  const sev = x.severity ? `[${String(x.severity).toUpperCase()}] ` : '';
  const amt = x.amount_lkr != null ? ` (Rs. ${Number(x.amount_lkr).toLocaleString()})` : '';
  const pg = x.page != null ? ` · p.${x.page}` : '';
  const quote = x.quote ? ` — "${x.quote}"` : '';
  return `${sev}${head || JSON.stringify(x)}${amt}${pg}${quote}`;
}

export default function ExplorerRatiosNewsTab({
  selectedSymbol,
  isFinSector,
  ratiosNews,
  ratiosNewsLoading,
}: ExplorerRatiosNewsTabProps) {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [catFilter, setCatFilter] = useState<string>('ALL');
  const [newsSearch, setNewsSearch] = useState('');
  const [rawSearch, setRawSearch] = useState('');

  const ratio = ratiosNews?.ratio || null;
  const merged = ratiosNews?.merged || null;
  const scans = ratiosNews?.scans || [];
  const newsItems = ratiosNews?.announcements || [];

  const categories = useMemo(() => {
    const set = new Set<string>();
    newsItems.forEach((a) => {
      if (a.category) set.add(a.category);
    });
    return ['ALL', ...Array.from(set).sort()];
  }, [newsItems]);

  const filteredNews = useMemo(() => {
    const q = newsSearch.trim().toLowerCase();
    return newsItems.filter((a) => {
      if (catFilter !== 'ALL' && a.category !== catFilter) return false;
      if (q && !`${a.title} ${a.category} ${a.published_at}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [newsItems, catFilter, newsSearch]);

  const riskBadgeCls = (lvl: string) => {
    const l = (lvl || '').toLowerCase();
    if (l.includes('high')) return isDark ? 'bg-rose-500/15 border-rose-500/35 text-rose-300' : 'bg-rose-50 border-rose-300 text-rose-800';
    if (l.includes('watch') || l.includes('medium')) return isDark ? 'bg-amber-500/15 border-amber-500/35 text-amber-300' : 'bg-amber-50 border-amber-300 text-amber-800';
    return isDark ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300' : 'bg-emerald-50 border-emerald-300 text-emerald-800';
  };

  const rows: Array<{
    label: string;
    cse: any;
    tv: any;
    digits?: number;
    suffix?: string;
    isMoney?: boolean;
    naFinancial?: boolean;
    reason?: any;
  }> = [
    { label: 'Close Price', cse: merged?.cse_close ?? ratio?.price, tv: merged?.tv_close, digits: 2 },
    { label: 'P/E (TTM)', cse: ratio?.pe_ttm, tv: merged?.price_earnings_ttm, digits: 2, reason: ratio?.pe_reason },
    { label: 'P/B Ratio', cse: ratio?.pb, tv: merged?.price_book_fq, digits: 2, reason: ratio?.pb_reason },
    { label: 'ROE %', cse: ratio?.roe, tv: merged?.return_on_equity, digits: 1, suffix: '%', reason: ratio?.roe_reason },
    { label: 'ROA %', cse: ratio?.roa, tv: merged?.return_on_assets, digits: 1, suffix: '%' },
    { label: 'EPS (TTM)', cse: ratio?.eps_ttm, tv: merged?.earnings_per_share_basic_ttm, digits: 2 },
    { label: 'Net Margin %', cse: ratio?.net_margin, tv: null, digits: 1, suffix: '%', naFinancial: isFinSector, reason: ratio?.net_margin_reason },
    { label: 'Debt / Equity', cse: ratio?.debt_to_equity, tv: merged?.debt_to_equity, digits: 2, naFinancial: isFinSector, reason: ratio?.de_reason },
    { label: 'Dividend Yield %', cse: ratio?.div_yield, tv: merged?.dividends_yield, digits: 2, suffix: '%', reason: ratio?.div_yield_reason },
    { label: 'Beta', cse: ratio?.beta, tv: merged?.beta, digits: 2 },
    { label: '52W High', cse: ratio?.week_52_high, tv: merged?.week_52_high, digits: 2 },
    { label: '52W Low', cse: ratio?.week_52_low, tv: merged?.week_52_low, digits: 2 },
    { label: 'Market Cap', cse: merged?.market_cap, tv: null, isMoney: true },
    { label: 'Shares Issued', cse: merged?.quantity_issued, tv: null, digits: 0 },
  ];

  const stats = useMemo(() => {
    let matched = 0;
    let minor = 0;
    let major = 0;
    let missing = 0;
    rows.forEach((row) => {
      if (row.naFinancial) return;
      const d = row.isMoney ? null : diffPct(row.cse, row.tv);
      if (row.cse == null && row.tv == null) {
        missing += 1;
      } else if (d != null) {
        const ad = Math.abs(d);
        if (ad > 5) major += 1;
        else if (ad > 2) minor += 1;
        else matched += 1;
      } else if (row.cse == null || row.tv == null) {
        missing += 1;
      }
    });
    return { matched, minor, major, missing };
  }, [ratio, merged, isFinSector]);

  const rawRatioEntries = useMemo(() => {
    const q = rawSearch.trim().toLowerCase();
    return Object.entries(ratio || {}).filter(([k]) => !q || k.toLowerCase().includes(q));
  }, [ratio, rawSearch]);

  const rawMergedEntries = useMemo(() => {
    const q = rawSearch.trim().toLowerCase();
    return Object.entries(merged || {}).filter(([k]) => !q || k.toLowerCase().includes(q));
  }, [merged, rawSearch]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <SectionCard
        className="lg:col-span-7"
        icon={<Scale size={14} className={isDark ? 'text-blue-400' : 'text-blue-600'} />}
        title="CSE vs TradingView Ratio Audit Matrix"
        subtitle={`${merged?.tv_ticker ? `TV: ${merged.tv_ticker}${merged.tv_name ? ` (${merged.tv_name})` : ''}` : 'No merged TV snapshot matched'}${merged?.fetched_at ? ` · Fetched ${String(merged.fetched_at).slice(0, 16)}` : ''}`}
        actions={ratio?.computed_at ? <StatusBadge variant="slate" className="text-[9px]">DB: {String(ratio.computed_at).slice(0, 10)}</StatusBadge> : undefined}
        bodyClassName="p-4 space-y-3"
      >
        {!ratiosNewsLoading && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono tabular-nums">
            <div className={`${t.subCard} px-2.5 py-1.5 flex items-center justify-between`}>
              <span className={t.textMuted}>Matched</span>
              <strong className={isDark ? 'text-emerald-400' : 'text-emerald-700'}>{stats.matched}</strong>
            </div>
            <div className={`${t.subCard} px-2.5 py-1.5 flex items-center justify-between`}>
              <span className={t.textMuted}>Minor (&gt;2%)</span>
              <strong className={isDark ? 'text-amber-400' : 'text-amber-700'}>{stats.minor}</strong>
            </div>
            <div className={`${t.subCard} px-2.5 py-1.5 flex items-center justify-between`}>
              <span className={t.textMuted}>Major (&gt;5%)</span>
              <strong className={isDark ? 'text-rose-400' : 'text-rose-700'}>{stats.major}</strong>
            </div>
            <div className={`${t.subCard} px-2.5 py-1.5 flex items-center justify-between`}>
              <span className={t.textMuted}>Missing 1+ Side</span>
              <strong className={t.textPrimary}>{stats.missing}</strong>
            </div>
          </div>
        )}

        {ratiosNewsLoading ? (
          <div className={`py-8 text-center text-xs font-mono ${t.textMuted}`}>Loading ratios...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className={`border-b ${t.divider} ${t.textMuted} text-right`}>
                  <th className="py-2 pr-2 text-left font-sans">Metric</th>
                  <th className="py-2 px-2">CSE Extracted</th>
                  <th className="py-2 px-2">TradingView</th>
                  <th className="py-2 px-2">Diff %</th>
                  <th className="py-2 pl-2 text-center font-sans">Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const d = row.naFinancial || row.isMoney ? null : diffPct(row.cse, row.tv);
                  const absD = d != null ? Math.abs(d) : 0;
                  const fmtVal = (v: any) => {
                    if (row.naFinancial) return { text: 'Bank N/A' };
                    if (row.isMoney) {
                      const m = fmtCompactLkr(v);
                      return { text: m.short, title: m.exact };
                    }
                    if (row.digits === 0) {
                      const n = Number(v);
                      return v == null || !Number.isFinite(n)
                        ? { text: 'Not reported' }
                        : { text: n.toLocaleString('en-US', { maximumFractionDigits: 0 }) };
                    }
                    const s = fmtNum(v, row.digits ?? 2);
                    return s === 'Not reported' ? { text: s } : { text: `${s}${row.suffix || ''}` };
                  };
                  const cseF = fmtVal(row.cse);
                  const tvF = fmtVal(row.tv);
                  const status = row.naFinancial
                    ? { label: 'Sector N/A', cls: t.textMuted }
                    : d != null
                      ? absD > 5
                        ? { label: 'Major Diff', cls: isDark ? 'text-rose-400' : 'text-rose-700' }
                        : absD > 2
                          ? { label: 'Minor Diff', cls: isDark ? 'text-amber-400' : 'text-amber-700' }
                          : { label: 'Matched', cls: isDark ? 'text-emerald-400' : 'text-emerald-700' }
                      : row.cse != null || row.tv != null
                        ? { label: 'Single Side', cls: t.textMuted }
                        : { label: 'Missing', cls: t.textMuted };

                  return (
                    <tr
                      key={row.label}
                      className={`border-b ${t.divider} last:border-b-0 ${t.tableRowHover} ${
                        d != null && absD > 5
                          ? isDark ? 'bg-rose-500/[0.05]' : 'bg-rose-50/70'
                          : d != null && absD > 2
                            ? isDark ? 'bg-amber-500/[0.05]' : 'bg-amber-50/70'
                            : ''
                      }`}
                    >
                      <td className={`py-2 pr-2 text-left font-sans ${t.textSecondary}`}>
                        <div className="font-medium">{row.label}</div>
                        {row.reason && (
                          <div className={`text-[9px] ${isDark ? 'text-amber-400/90' : 'text-amber-800'}`}>{String(row.reason)}</div>
                        )}
                      </td>
                      <td title={cseF.title} className={`py-2 px-2 text-right tabular-nums whitespace-nowrap ${cseF.text === 'Not reported' || cseF.text === 'Bank N/A' ? t.textMuted : t.textPrimary}`}>
                        {cseF.text}
                      </td>
                      <td title={tvF.title} className={`py-2 px-2 text-right tabular-nums whitespace-nowrap ${tvF.text === 'Not reported' || tvF.text === 'Bank N/A' ? t.textMuted : t.textPrimary}`}>
                        {tvF.text}
                      </td>
                      <td className="py-2 px-2 text-right tabular-nums whitespace-nowrap">
                        {d == null ? (
                          <span className={t.textMuted}>—</span>
                        ) : (
                          <span
                            className={`px-1.5 py-0.5 rounded-[var(--r-badge)] border text-[9px] font-semibold ${
                              absD > 5
                                ? 'border-rose-500/35 bg-rose-500/15 text-rose-400'
                                : absD > 2
                                  ? 'border-amber-500/35 bg-amber-500/15 text-amber-400'
                                  : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                            }`}
                          >
                            {d >= 0 ? '+' : ''}{d.toFixed(1)}%
                          </span>
                        )}
                      </td>
                      <td className={`py-2 pl-2 text-center font-sans text-[10px] font-semibold whitespace-nowrap ${status.cls}`}>
                        {status.label}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {(ratio || merged) && (
          <AuditDrawer
            title="All Raw Ratio & Merged Fields"
            countLabel={`${Object.keys(ratio || {}).length + Object.keys(merged || {}).length} fields`}
            searchable
            searchValue={rawSearch}
            onSearchChange={setRawSearch}
            searchPlaceholder="Filter field names..."
          >
            <div className="space-y-3 max-h-[320px] overflow-auto text-[10px] font-mono">
              {rawRatioEntries.length > 0 && (
                <div>
                  <div className={`font-sans font-bold uppercase ${t.textMuted} mb-1`}>computed_ratios ({rawRatioEntries.length})</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {rawRatioEntries.map(([k, v]) => (
                      <div key={`r-${k}`} className={`${t.subCard} px-2.5 py-1.5 break-all`}>
                        <span className={t.textMuted}>{k}: </span>
                        <span className={v == null ? `${t.textMuted} italic` : t.textPrimary}>{v == null ? 'null' : String(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {rawMergedEntries.length > 0 && (
                <div>
                  <div className={`font-sans font-bold uppercase ${t.textMuted} mb-1`}>merged_fundamentals ({rawMergedEntries.length})</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {rawMergedEntries.map(([k, v]) => (
                      <div key={`m-${k}`} className={`${t.subCard} px-2.5 py-1.5 break-all`}>
                        <span className={t.textMuted}>{k}: </span>
                        <span className={v == null ? `${t.textMuted} italic` : t.textPrimary}>{v == null ? 'null' : String(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </AuditDrawer>
        )}
      </SectionCard>

      <SectionCard
        className="lg:col-span-5"
        icon={<Newspaper size={14} className={isDark ? 'text-emerald-400' : 'text-emerald-600'} />}
        title="Qualitative Scans & Announcements"
        actions={
          <span className={`text-[10px] font-mono ${t.textMuted}`}>
            {scans.length} scans · {filteredNews.length}/{newsItems.length} news
          </span>
        }
        bodyClassName="p-4 space-y-3"
      >
        {ratiosNewsLoading ? (
          <div className={`py-8 text-center text-xs ${t.textMuted}`}>Loading qualitative scans &amp; news...</div>
        ) : (
          <div className="space-y-3.5">
            {scans.length > 0 ? scans.map((sc) => {
              const ooFmt = sc.total_one_off_net_lkr != null ? fmtCompactLkr(sc.total_one_off_net_lkr) : null;
              return (
                <div key={sc.id} className={`${t.subCard} p-3 text-xs space-y-2`}>
                  <div className="flex flex-wrap justify-between items-center gap-2 text-[10px] font-mono">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`px-2 py-0.5 rounded-full border uppercase font-semibold ${riskBadgeCls(sc.overall_risk_level)}`}>
                        {sc.overall_risk_level}
                      </span>
                      {sc.status && (
                        <StatusBadge variant={sc.status === 'completed' ? 'emerald' : 'amber'} className="text-[9px]">
                          {sc.status}
                        </StatusBadge>
                      )}
                      {sc.provider_model && <span className={t.textMuted}>{sc.provider_model}</span>}
                    </div>
                    <span className={t.textMuted}>{(sc.scanned_at || '').slice(0, 16)}</span>
                  </div>
                  <p className={`${t.textSecondary} leading-relaxed whitespace-pre-wrap`}>
                    {sc.summary_short || 'Scan completed.'}
                  </p>
                  {ooFmt && (
                    <div title={ooFmt.exact} className="text-[10px] font-mono text-amber-400">
                      Net one-off items: {ooFmt.short}
                    </div>
                  )}
                  {Array.isArray(sc.one_off_items_json) && sc.one_off_items_json.length > 0 && (
                    <div className="pl-2.5 border-l-2 border-amber-500/70 space-y-1 text-[10px] leading-relaxed">
                      <div className="font-bold uppercase text-amber-400">One-Off Items ({sc.one_off_items_json.length})</div>
                      {sc.one_off_items_json.map((x: any, idx: number) => (
                        <div key={idx} className={t.textSecondary}>• {formatQualItem(x)}</div>
                      ))}
                    </div>
                  )}
                  {Array.isArray(sc.red_flags_json) && sc.red_flags_json.length > 0 && (
                    <div className="pl-2.5 border-l-2 border-rose-500/70 space-y-1 text-[10px] leading-relaxed">
                      <div className="font-bold uppercase text-rose-400">Red Flags ({sc.red_flags_json.length})</div>
                      {sc.red_flags_json.map((x: any, idx: number) => (
                        <div key={idx} className={isDark ? 'text-rose-300' : 'text-rose-700'}>• {formatQualItem(x)}</div>
                      ))}
                    </div>
                  )}
                  {Array.isArray(sc.catalysts_json) && sc.catalysts_json.length > 0 && (
                    <div className="pl-2.5 border-l-2 border-emerald-500/70 space-y-1 text-[10px] leading-relaxed">
                      <div className="font-bold uppercase text-emerald-400">Catalysts ({sc.catalysts_json.length})</div>
                      {sc.catalysts_json.map((x: any, idx: number) => (
                        <div key={idx} className={isDark ? 'text-emerald-300' : 'text-emerald-700'}>• {formatQualItem(x)}</div>
                      ))}
                    </div>
                  )}
                </div>
              );
            }) : (
              <div className={`${t.subCard} p-3 text-xs ${t.textMuted}`}>
                No qualitative report scan synced for {selectedSymbol} yet.
              </div>
            )}

            <div className="space-y-2.5 pt-2 border-t border-[var(--border-subtle)]">
              <div className="flex flex-wrap items-center gap-1.5">
                {categories.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setCatFilter(cat)}
                    className={`px-2 py-0.5 rounded-[var(--r-btn)] text-[10px] font-semibold border transition-colors ${
                      catFilter === cat ? 'accent-soft-btn' : t.secondaryBtn
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
              <div className="relative">
                <Search size={13} className={`absolute left-2.5 top-1/2 -translate-y-1/2 ${t.textMuted}`} />
                <input
                  type="text"
                  value={newsSearch}
                  onChange={(e) => setNewsSearch(e.target.value)}
                  placeholder="Search announcements..."
                  className={`w-full pl-8 pr-3 py-1.5 text-xs ${t.subCard} border ${t.divider} ${t.textPrimary} placeholder:opacity-60`}
                />
              </div>

              <div className="space-y-2 max-h-[540px] overflow-auto pr-1">
                {filteredNews.map((a) => (
                  <div key={a.id} className={`${t.subCard} p-2.5 text-xs space-y-1`}>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
                      <span className={`px-1.5 py-0.2 rounded-[var(--r-badge)] border ${t.divider} ${t.textMuted}`}>
                        {(a.published_at || '').slice(0, 10) || 'Undated'}
                      </span>
                      <StatusBadge variant="slate" className="text-[9px]">{a.category}</StatusBadge>
                    </div>
                    <div className={`leading-snug ${t.textPrimary}`}>{a.title}</div>
                  </div>
                ))}
                {filteredNews.length === 0 && (
                  <div className={`text-xs ${t.textMuted} py-5 text-center`}>
                    {newsItems.length === 0 ? 'No announcements synced for this symbol.' : 'No announcements match your filter.'}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
