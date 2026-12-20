import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeftRight, Bookmark, GitCompare, ShieldCheck } from 'lucide-react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { AnnouncementRow, Company, ComputedRatio, PriceDaily, QualitativeScan, ReportRow, ScoreRow, TechnicalSignalLatest } from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchCompanyBundle, fetchCompanies } from '../lib/data.ts';
import { fmtCompactLkr, fmtMonth, fmtNum, fmtUnitValue, getShareClass, getSiblingSymbol, isFinancialSector, ratingBadgeClass, verificationBadgeInfo } from '../lib/format.ts';
import { supabase } from '../lib/supabase.ts';

type DetailTab = 'overview' | 'financials' | 'price' | 'ratios';

export default function CompanyDetailPage() {
  const { symbol = '' } = useParams();
  const decodedSym = decodeURIComponent(symbol).toUpperCase();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [tab, setTab] = useState<DetailTab>('overview');
  const [unit, setUnit] = useState<'Mn' | 'K'>('Mn');
  const [basis, setBasis] = useState<'Group' | 'Company'>('Group');
  const [periodFilter, setPeriodFilter] = useState<'Annual' | 'Quarterly'>('Annual');
  const [loading, setLoading] = useState(true);
  const [allCompanies, setAllCompanies] = useState<Company[]>([]);
  const [company, setCompany] = useState<Company | null>(null);
  const [score, setScore] = useState<ScoreRow | null>(null);
  const [ratio, setRatio] = useState<ComputedRatio | null>(null);
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [prices, setPrices] = useState<PriceDaily[]>([]);
  const [signal, setSignal] = useState<TechnicalSignalLatest | null>(null);
  const [scans, setScans] = useState<QualitativeScan[]>([]);
  const [announcements, setAnnouncements] = useState<AnnouncementRow[]>([]);
  const [watchNotice, setWatchNotice] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setWatchNotice(null);
    Promise.all([fetchCompanyBundle(decodedSym), fetchCompanies()]).then(([b, list]) => {
      setCompany(b.company);
      setScore(b.score);
      setRatio(b.ratio);
      setReports(b.reports);
      setPrices(b.prices);
      setSignal(b.signal);
      setScans(b.scans);
      setAnnouncements(b.announcements);
      setAllCompanies(list);
      const hasGroup = b.reports.some((r) => r.level === 'Group');
      if (!hasGroup && b.reports.some((r) => r.level === 'Company')) setBasis('Company');
      else setBasis('Group');
      setLoading(false);
    });
  }, [decodedSym]);

  const siblingSym = useMemo(() => {
    const cand = getSiblingSymbol(decodedSym);
    return cand && allCompanies.some((c) => c.symbol === cand) ? cand : null;
  }, [decodedSym, allCompanies]);

  const peerSymbols = useMemo(() => {
    if (!company) return [];
    return allCompanies
      .filter((c) => c.sector === company.sector && c.symbol !== company.symbol)
      .slice(0, 2)
      .map((c) => c.symbol);
  }, [allCompanies, company]);

  const filteredReports = useMemo(() => {
    return reports
      .filter((r) => r.level === basis)
      .filter((r) => (periodFilter === 'Annual' ? r.period === 'Annual' : r.period !== 'Annual'))
      .sort((a, b) => b.fiscal_year - a.fiscal_year || b.period.localeCompare(a.period));
  }, [reports, basis, periodFilter]);

  const latestReport = reports[0] || null;
  const finSector = isFinancialSector(company?.sector);

  const handleAddWatchlist = async () => {
    if (!user || !supabase) {
      setWatchNotice('Sign in with Google to save to your synced watchlist.');
      return;
    }
    await supabase.from('user_watchlist').upsert({
      user_id: user.id,
      symbol: decodedSym,
      last_seen_rating: score?.rating || null,
    });
    setWatchNotice(`Saved ${decodedSym} to your watchlist.`);
  };

  if (loading) return <div className="glass-card rounded-2xl p-8 text-center text-sm text-slate-400">Loading {decodedSym}...</div>;

  if (!company) {
    return (
      <div className="glass-card rounded-2xl p-8 text-center space-y-3">
        <div className="text-lg font-bold text-white">Company {decodedSym} not found</div>
        <Link to="/recommendations" className="text-xs text-sky-400 hover:underline">Back to Screener</Link>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <section className="glass-card rounded-2xl p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-lg font-bold text-sky-300">{company.symbol}</span>
              <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] font-semibold text-slate-200">
                {getShareClass(company.symbol)}
              </span>
              {company.is_sp_sl20 && (
                <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-[10px] font-semibold">S&amp;P SL20</span>
              )}
              {siblingSym && (
                <button
                  type="button"
                  onClick={() => navigate(`/company/${encodeURIComponent(siblingSym)}`)}
                  className="px-2 py-0.5 rounded-full bg-sky-500/15 hover:bg-sky-500/25 border border-sky-400/30 text-sky-200 text-[10px] font-mono inline-flex items-center gap-1"
                >
                  <ArrowLeftRight size={10} /> Switch to {siblingSym}
                </button>
              )}
            </div>
            <h1 className="text-xl sm:text-2xl font-bold text-white">{company.name}</h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span>{company.sector}</span>
              <span>·</span>
              <span>FY End: {fmtMonth(company.fiscal_year_end_month)}</span>
              {latestReport && (() => {
                const vb = verificationBadgeInfo(latestReport.verification_method);
                return (
                  <span className={`px-2 py-0.5 rounded-full border text-[10px] inline-flex items-center gap-1 ${vb.cls}`}>
                    <ShieldCheck size={11} /> {vb.label}
                  </span>
                );
              })()}
              {latestReport?.has_derived_component && (
                <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-200 text-[10px]">
                  Derived BS component
                </span>
              )}
              {latestReport?.has_ytd_adjustment && (
                <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-cyan-200 text-[10px]">
                  YTD-adjusted Qtr
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <div className="text-right">
              <div className="text-[11px] text-slate-400">Latest Price ({ratio?.latest_price_date || '—'})</div>
              <div className="text-2xl font-mono font-bold text-white">Rs {fmtNum(ratio?.latest_price)}</div>
            </div>
            <div className="text-right">
              <div className="text-[11px] text-slate-400">Composite Score</div>
              <div className="flex items-center justify-end gap-2">
                <span className="text-2xl font-mono font-bold text-white">{fmtNum(score?.composite, 1)}</span>
                <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${ratingBadgeClass(score?.rating)}`}>
                  {score?.rating || 'Insufficient data'}
                </span>
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-2 pt-2 border-t border-white/10">
          <button
            type="button"
            onClick={() => void handleAddWatchlist()}
            className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs font-semibold flex items-center gap-1.5"
          >
            <Bookmark size={13} /> Add to Watchlist
          </button>
          <Link
            to={`/compare?s=${encodeURIComponent([company.symbol, ...peerSymbols].join(','))}`}
            className="px-3 py-1.5 rounded-xl bg-sky-500/20 hover:bg-sky-500/30 border border-sky-400/30 text-sky-200 text-xs font-semibold flex items-center gap-1.5"
          >
            <GitCompare size={13} /> Compare with Sector Peers
          </Link>
          {watchNotice && <span className="text-xs text-emerald-300 self-center">{watchNotice}</span>}
        </div>
      </section>

      <div className="flex flex-wrap gap-1.5">
        {([
          ['overview', 'Overview & Score'],
          ['financials', 'Financial Statements'],
          ['price', 'Price & Signals'],
          ['ratios', 'Ratios & Qualitative'],
        ] as [DetailTab, string][]).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors ${
              tab === k
                ? 'bg-blue-500/25 border-sky-400/40 text-sky-200'
                : 'glass-sub text-slate-300 hover:bg-white/10'
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 glass-card rounded-2xl p-4 space-y-4">
            <h2 className="text-sm font-bold text-white">4-Pillar Score Breakdown</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {['valuation', 'quality', 'growth', 'momentum'].map((pk) => {
                const p = score?.pillars_json?.[pk];
                return (
                  <div key={pk} className="glass-sub rounded-xl p-3">
                    <div className="text-[11px] uppercase text-slate-400 font-mono">{pk}</div>
                    <div className="text-xl font-mono font-bold text-white mt-1">{fmtNum(p?.score, 1)}</div>
                    <div className="text-[10px] text-slate-400">Weight: {p?.effective_weight ?? 0}%</div>
                  </div>
                );
              })}
            </div>
            {score?.rating_note && (
              <div className="text-xs text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-xl p-3">
                {score.rating_note}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="glass-sub rounded-xl p-3 space-y-1.5">
                <div className="font-semibold text-emerald-300">Positive Drivers</div>
                {(score?.drivers_json?.positive_drivers || []).length === 0 ? (
                  <div className="text-slate-400">None recorded</div>
                ) : (
                  (score?.drivers_json?.positive_drivers || []).map((d, i) => (
                    <div key={i} className="text-slate-200">• {d.label}: <span className="text-emerald-300">{d.detail}</span></div>
                  ))
                )}
              </div>
              <div className="glass-sub rounded-xl p-3 space-y-1.5">
                <div className="font-semibold text-rose-300">Risks / Negative Drivers</div>
                {(score?.drivers_json?.negative_drivers || []).length === 0 ? (
                  <div className="text-slate-400">None recorded</div>
                ) : (
                  (score?.drivers_json?.negative_drivers || []).map((d, i) => (
                    <div key={i} className="text-slate-200">• {d.label}: <span className="text-rose-300">{d.detail}</span></div>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="glass-card rounded-2xl p-4 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-white">Valuation &amp; Macro Context</h2>
            <div className="space-y-2 font-mono">
              <div className="flex justify-between"><span className="text-slate-400">Fair Value</span><span>Rs {fmtNum(score?.fair_value)}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Margin of Safety</span><span>{fmtNum(score?.mos_pct, 1)}%</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Safety Tier</span><span>{score?.safety_tier || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Confidence</span><span>{score?.confidence || '—'}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Market Cap</span><span>{fmtCompactLkr(ratio?.market_cap ?? company.market_cap)}</span></div>
              <div className="flex justify-between"><span className="text-slate-400">Macro Stance</span><span>{score?.macro_stance || '—'}</span></div>
            </div>
            {score?.macro_drivers && <div className="text-[11px] text-slate-300 pt-2 border-t border-white/10">{score.macro_drivers}</div>}
          </div>
        </div>
      )}

      {tab === 'financials' && (
        <div className="glass-card rounded-2xl p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1.5">
              {(['Annual', 'Quarterly'] as const).map((pf) => (
                <button
                  key={pf}
                  type="button"
                  onClick={() => setPeriodFilter(pf)}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold ${periodFilter === pf ? 'bg-sky-500/25 text-sky-200 border border-sky-400/30' : 'bg-white/5 text-slate-300'}`}
                >
                  {pf}
                </button>
              ))}
              {(['Group', 'Company'] as const).map((b) => (
                <button
                  key={b}
                  type="button"
                  onClick={() => setBasis(b)}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold ${basis === b ? 'bg-indigo-500/25 text-indigo-200 border border-indigo-400/30' : 'bg-white/5 text-slate-300'}`}
                >
                  {b}
                </button>
              ))}
            </div>
            <div className="flex gap-1 text-xs">
              <button type="button" onClick={() => setUnit('Mn')} className={`px-2.5 py-1 rounded-lg ${unit === 'Mn' ? 'bg-white/20 text-white' : 'bg-white/5 text-slate-400'}`}>Rs Mn</button>
              <button type="button" onClick={() => setUnit('K')} className={`px-2.5 py-1 rounded-lg ${unit === 'K' ? 'bg-white/20 text-white' : 'bg-white/5 text-slate-400'}`}>Rs &apos;000</button>
            </div>
          </div>

          {filteredReports.length === 0 ? (
            <div className="text-sm text-slate-400 py-8 text-center">
              No {basis} {periodFilter.toLowerCase()} reports available for {company.symbol}.
              {siblingSym && (
                <div className="mt-2">
                  <Link to={`/company/${encodeURIComponent(siblingSym)}`} className="text-sky-400 hover:underline">
                    Check sibling share class {siblingSym} →
                  </Link>
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...filteredReports].reverse().slice(-8).map((r) => ({
                    lbl: r.period === 'Annual' ? `FY${r.fiscal_year}` : `${r.fiscal_year} ${r.period}`,
                    rev: (finSector ? r.net_interest_income ?? r.revenue : r.revenue) ? Number(((finSector ? r.net_interest_income ?? r.revenue : r.revenue)! / 1e6).toFixed(1)) : 0,
                    np: r.net_profit ? Number((r.net_profit / 1e6).toFixed(1)) : 0,
                  }))}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="lbl" stroke="#94a3b8" fontSize={10} />
                    <YAxis stroke="#94a3b8" fontSize={10} />
                    <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} />
                    <Bar dataKey="rev" name={finSector ? 'NII / Rev (Mn)' : 'Revenue (Mn)'} fill="#38bdf8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="np" name="Net Profit (Mn)" fill="#10b981" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs font-mono">
                  <thead>
                    <tr className="text-slate-400 border-b border-white/10 text-right">
                      <th className="py-2 pr-3 text-left">Period</th>
                      <th className="py-2 pr-3">{finSector ? 'NII / Rev' : 'Revenue'}</th>
                      <th className="py-2 pr-3">Net Profit</th>
                      <th className="py-2 pr-3">EPS</th>
                      <th className="py-2 pr-3">Assets</th>
                      <th className="py-2 pr-3">Equity</th>
                      <th className="py-2 pr-3">OCF</th>
                      <th className="py-2 text-left">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredReports.map((r) => (
                      <tr key={r.id} className="border-b border-white/5 hover:bg-white/5 text-right">
                        <td className="py-2 pr-3 text-left text-white">{r.fiscal_year} {r.period}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(finSector ? r.net_interest_income ?? r.revenue : r.revenue, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.net_profit, unit)}</td>
                        <td className="py-2 pr-3">{fmtNum(r.eps)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.total_assets, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.total_equity, unit)}</td>
                        <td className="py-2 pr-3">{fmtUnitValue(r.operating_cash_flow, unit)}</td>
                        <td className="py-2 text-left">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] ${verificationBadgeInfo(r.verification_method).cls}`}>
                            {r.verification_method}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {tab === 'price' && (
        <div className="space-y-4">
          <div className="glass-card rounded-2xl p-4 space-y-3">
            <div className="text-sm font-bold text-white">Closing Price History (Close Line)</div>
            {prices.length === 0 ? (
              <div className="text-xs text-slate-400 py-8 text-center">No price history synced for {company.symbol}.</div>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={prices}>
                    <defs>
                      <linearGradient id="pxGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#38bdf8" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} minTickGap={30} />
                    <YAxis stroke="#94a3b8" fontSize={10} domain={['auto', 'auto']} />
                    <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} />
                    <Area type="monotone" dataKey="close" name="Close (LKR)" stroke="#38bdf8" fill="url(#pxGrad)" strokeWidth={2} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
          {signal && (
            <div className="glass-card rounded-2xl p-4 grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs font-mono">
              <div className="glass-sub rounded-xl p-2.5"><div className="text-slate-400 text-[10px]">RSI (14)</div>{fmtNum(signal.rsi_14, 1)}</div>
              <div className="glass-sub rounded-xl p-2.5"><div className="text-slate-400 text-[10px]">EMA 50</div>{fmtNum(signal.ema_50)}</div>
              <div className="glass-sub rounded-xl p-2.5"><div className="text-slate-400 text-[10px]">EMA 200</div>{fmtNum(signal.ema_200)}</div>
              <div className="glass-sub rounded-xl p-2.5"><div className="text-slate-400 text-[10px]">MACD</div>{fmtNum(signal.macd, 2)}</div>
              <div className="glass-sub rounded-xl p-2.5"><div className="text-slate-400 text-[10px]">Golden Cross</div>{signal.signal_golden_cross ? 'Yes' : 'No'}</div>
            </div>
          )}
        </div>
      )}

      {tab === 'ratios' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="glass-card rounded-2xl p-4 space-y-2 text-xs font-mono">
            <h2 className="text-sm font-sans font-bold text-white mb-2">Key Ratios ({ratio?.report_period || 'Latest'})</h2>
            {[
              ['P/E (TTM)', fmtNum(ratio?.pe_ttm, 1)],
              ['P/B', fmtNum(ratio?.pb, 2)],
              ['ROE %', fmtNum(ratio?.roe, 1)],
              ['Net Margin %', finSector ? 'N/A — Financial' : fmtNum(ratio?.net_margin, 1)],
              ['Debt / Equity', finSector ? 'N/A — Financial' : fmtNum(ratio?.debt_to_equity, 2)],
              ['Dividend Yield %', fmtNum(ratio?.div_yield, 1)],
              ['Beta', fmtNum(ratio?.beta, 2)],
              ['52W High / Low', `${fmtNum(ratio?.week_52_high)} / ${fmtNum(ratio?.week_52_low)}`],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between py-1.5 border-b border-white/5">
                <span className="text-slate-400">{k}</span>
                <span className="text-white">{v}</span>
              </div>
            ))}
          </div>
          <div className="glass-card rounded-2xl p-4 space-y-3">
            <h2 className="text-sm font-bold text-white">Qualitative Scans &amp; Announcements</h2>
            {scans.length > 0 && scans.slice(0, 2).map((sc) => (
              <div key={sc.id} className="glass-sub rounded-xl p-3 text-xs space-y-1">
                <div className="flex justify-between text-[10px] font-mono text-slate-400">
                  <span>Risk: <strong className="text-white uppercase">{sc.overall_risk_level}</strong></span>
                  <span>{sc.scanned_at.slice(0, 10)}</span>
                </div>
                <p className="text-slate-200">{sc.summary_short || 'Scan completed.'}</p>
              </div>
            ))}
            {announcements.slice(0, 5).map((a) => (
              <div key={a.id} className="glass-sub rounded-xl p-2.5 text-xs">
                <div className="text-[10px] font-mono text-slate-400">{a.published_at?.slice(0, 10)} · {a.category}</div>
                <div className="text-slate-200">{a.title}</div>
              </div>
            ))}
            {scans.length === 0 && announcements.length === 0 && (
              <div className="text-xs text-slate-400">No qualitative scans or announcements synced for {company.symbol}.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
