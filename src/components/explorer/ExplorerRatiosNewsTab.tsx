import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Search } from 'lucide-react';
import { useThemeTokens } from '../../theme.js';
import type { RatiosNewsResponse } from '../../types.js';
import { StatusBadge } from '../ui/PagePrimitives.js';

interface ExplorerRatiosNewsTabProps {
  selectedSymbol: string;
  isFinSector: boolean;
  ratiosNews: RatiosNewsResponse | null;
  ratiosNewsLoading: boolean;
}

function fmtNum(val: any, digits = 2): string {
  const n = Number(val);
  if (val == null || val === '' || !Number.isFinite(n)) return '—';
  return n.toFixed(digits);
}

function fmtCompactLkr(val: any): string {
  const n = Number(val);
  if (val == null || !Number.isFinite(n)) return '—';
  const abs = Math.abs(n);
  if (abs >= 1e9) return `Rs. ${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `Rs. ${(n / 1e6).toFixed(1)}M`;
  return `Rs. ${n.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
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
  const [catFilter, setCatFilter] = useState<string>('ALL');
  const [newsSearch, setNewsSearch] = useState('');
  const [rawOpen, setRawOpen] = useState(false);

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
    if (l.includes('high')) return t.isDark ? 'bg-rose-500/15 border-rose-500/35 text-rose-300' : 'bg-rose-50 border-rose-300 text-rose-800';
    if (l.includes('watch') || l.includes('medium')) return t.isDark ? 'bg-amber-500/15 border-amber-500/35 text-amber-300' : 'bg-amber-50 border-amber-300 text-amber-800';
    return t.isDark ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300' : 'bg-emerald-50 border-emerald-300 text-emerald-800';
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

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className={`${t.card} p-4 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className={`text-sm font-bold ${t.textHeading}`}>
              CSE vs TradingView Ratio Audit Matrix
            </h2>
            <p className={`text-[10px] font-mono ${t.textMuted}`}>
              {merged?.tv_ticker ? `TV: ${merged.tv_ticker}${merged.tv_name ? ` (${merged.tv_name})` : ''}` : 'No merged TV snapshot matched'}
              {merged?.fetched_at ? ` · Fetched ${String(merged.fetched_at).slice(0, 16)}` : ''}
            </p>
          </div>
          {ratio?.computed_at && (
            <StatusBadge variant="slate" className="text-[9px]">
              DB: {String(ratio.computed_at).slice(0, 10)}
            </StatusBadge>
          )}
        </div>

        {ratiosNewsLoading ? (
          <div className={`py-8 text-center text-xs font-mono ${t.textMuted}`}>Loading ratios...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className={`border-b ${t.divider} ${t.textMuted} text-right`}>
                  <th className="py-1.5 pr-2 text-left font-sans">Metric</th>
                  <th className="py-1.5 px-2">CSE DB</th>
                  <th className="py-1.5 px-2">TradingView</th>
                  <th className="py-1.5 pl-2">Diff %</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const d = row.naFinancial || row.isMoney ? null : diffPct(row.cse, row.tv);
                  const absD = d != null ? Math.abs(d) : 0;
                  const fmtVal = (v: any) => {
                    if (row.naFinancial) return 'N/A — Fin';
                    if (row.isMoney) return fmtCompactLkr(v);
                    if (row.digits === 0) {
                      const n = Number(v);
                      return v == null || !Number.isFinite(n) ? '—' : n.toLocaleString('en-US', { maximumFractionDigits: 0 });
                    }
                    const s = fmtNum(v, row.digits ?? 2);
                    return s === '—' ? s : `${s}${row.suffix || ''}`;
                  };
                  return (
                    <tr key={row.label} className={`border-b ${t.divider} last:border-b-0`}>
                      <td className={`py-1.5 pr-2 text-left font-sans ${t.textSecondary}`}>
                        <div>{row.label}</div>
                        {row.reason && (
                          <div className="text-[9px] text-amber-400/90">{String(row.reason)}</div>
                        )}
                      </td>
                      <td className={`py-1.5 px-2 text-right tabular-nums ${t.textPrimary}`}>{fmtVal(row.cse)}</td>
                      <td className={`py-1.5 px-2 text-right tabular-nums ${t.textPrimary}`}>{fmtVal(row.tv)}</td>
                      <td className="py-1.5 pl-2 text-right tabular-nums whitespace-nowrap">
                        {d == null ? (
                          <span className={t.textMuted}>—</span>
                        ) : (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${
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
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {(ratio || merged) && (
          <div className={`border ${t.divider} rounded-xl overflow-hidden`}>
            <button
              type="button"
              onClick={() => setRawOpen((v) => !v)}
              className={`w-full px-3 py-2 ${t.cardHeader} flex items-center justify-between text-[10px] font-bold uppercase tracking-wider ${t.textHeading}`}
            >
              <span className="flex items-center gap-1.5">
                {rawOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                All Raw Ratio &amp; Merged Fields
              </span>
              <span className={`font-mono font-normal ${t.textMuted}`}>
                {Object.keys(ratio || {}).length + Object.keys(merged || {}).length} fields
              </span>
            </button>
            {rawOpen && (
              <div className="p-3 space-y-2 max-h-[300px] overflow-auto text-[10px] font-mono">
                {ratio && (
                  <div>
                    <div className={`font-sans font-bold uppercase ${t.textMuted} mb-1`}>computed_ratios</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
                      {Object.entries(ratio).map(([k, v]) => (
                        <div key={`r-${k}`} className={`${t.subCard} px-2 py-1 break-all`}>
                          <span className={t.textMuted}>{k}: </span>
                          <span className={t.textPrimary}>{v == null ? 'null' : String(v)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                {merged && (
                  <div>
                    <div className={`font-sans font-bold uppercase ${t.textMuted} mb-1`}>merged_fundamentals</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
                      {Object.entries(merged).map(([k, v]) => (
                        <div key={`m-${k}`} className={`${t.subCard} px-2 py-1 break-all`}>
                          <span className={t.textMuted}>{k}: </span>
                          <span className={t.textPrimary}>{v == null ? 'null' : String(v)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      <div className={`${t.card} p-4 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={`text-sm font-bold ${t.textHeading}`}>
            Qualitative Scans &amp; Announcements
          </h2>
          <span className={`text-[10px] font-mono ${t.textMuted}`}>
            {scans.length} scans · {filteredNews.length}/{newsItems.length} announcements
          </span>
        </div>

        {ratiosNewsLoading ? (
          <div className={`py-8 text-center text-xs ${t.textMuted}`}>Loading qualitative scans &amp; news...</div>
        ) : (
          <div className="space-y-3">
            {scans.map((sc) => (
              <div key={sc.id} className={`${t.subCard} p-3 text-xs space-y-1.5`}>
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
                    {sc.provider_model && (
                      <span className={t.textMuted}>{sc.provider_model}</span>
                    )}
                  </div>
                  <span className={t.textMuted}>{(sc.scanned_at || '').slice(0, 16)}</span>
                </div>
                <p className={`${t.textSecondary} leading-relaxed whitespace-pre-wrap`}>
                  {sc.summary_short || 'Scan completed.'}
                </p>
                {sc.total_one_off_net_lkr != null && (
                  <div className="text-[10px] font-mono text-amber-400">
                    Net one-off items: {fmtCompactLkr(sc.total_one_off_net_lkr)}
                  </div>
                )}
                {Array.isArray(sc.one_off_items_json) && sc.one_off_items_json.length > 0 && (
                  <div className="space-y-1 text-[10px]">
                    <div className="font-bold uppercase text-amber-400">One-Off Items ({sc.one_off_items_json.length})</div>
                    {sc.one_off_items_json.map((x: any, idx: number) => (
                      <div key={idx} className={t.textSecondary}>• {formatQualItem(x)}</div>
                    ))}
                  </div>
                )}
                {Array.isArray(sc.red_flags_json) && sc.red_flags_json.length > 0 && (
                  <div className="space-y-1 text-[10px]">
                    <div className="font-bold uppercase text-rose-400">Red Flags ({sc.red_flags_json.length})</div>
                    {sc.red_flags_json.map((x: any, idx: number) => (
                      <div key={idx} className={t.isDark ? 'text-rose-300' : 'text-rose-700'}>• {formatQualItem(x)}</div>
                    ))}
                  </div>
                )}
                {Array.isArray(sc.catalysts_json) && sc.catalysts_json.length > 0 && (
                  <div className="space-y-1 text-[10px]">
                    <div className="font-bold uppercase text-emerald-400">Catalysts ({sc.catalysts_json.length})</div>
                    {sc.catalysts_json.map((x: any, idx: number) => (
                      <div key={idx} className={t.isDark ? 'text-emerald-300' : 'text-emerald-700'}>• {formatQualItem(x)}</div>
                    ))}
                  </div>
                )}
              </div>
            ))}

            <div className="space-y-2 pt-1">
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
                  className={`w-full pl-8 pr-3 py-1.5 text-xs ${t.subCard} ${t.textPrimary} placeholder:opacity-60`}
                />
              </div>

              <div className="space-y-2 max-h-[520px] overflow-auto pr-1">
                {filteredNews.map((a) => (
                  <div key={a.id} className={`${t.subCard} p-2.5 text-xs`}>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono mb-0.5">
                      <span className={t.textMuted}>{(a.published_at || '').slice(0, 10)}</span>
                      <StatusBadge variant="slate" className="text-[9px]">{a.category}</StatusBadge>
                    </div>
                    <div className={t.textPrimary}>{a.title}</div>
                  </div>
                ))}
                {scans.length === 0 && filteredNews.length === 0 && (
                  <div className={`text-xs ${t.textMuted} py-4 text-center`}>
                    No qualitative scans or announcements match for {selectedSymbol}.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
