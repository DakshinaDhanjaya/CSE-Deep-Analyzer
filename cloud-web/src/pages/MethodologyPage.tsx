import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Compass,
  Info,
  Layers,
  PieChart,
  Search,
  ShieldAlert,
  ShieldCheck,
  Target,
  TrendingUp,
  X,
} from 'lucide-react';
import type { CalibrationRow, SyncMetadata } from '../types.ts';
import { fetchCalibration, fetchSyncMetadata } from '../lib/data.ts';
import {
  ACTION_STATUS_DOCS,
  GLOSSARY_CATEGORIES,
  GLOSSARY_ITEMS,
  PLAYBOOK_DOCS,
  TOP10_PILLAR_DOCS,
  type GlossaryCategory,
} from '../lib/methodologyContent.ts';
import { CSE_BREAKEVEN_HURDLE, CSE_ROUND_TRIP_FEE_PCT } from '../lib/tradeLevels.ts';

const SECTION_LINKS = [
  { id: 'quick-guide', label: 'Quick Guide' },
  { id: 'scoring', label: 'Scoring & Safety' },
  { id: 'signals', label: 'Signals & Playbooks' },
  { id: 'trade-levels', label: 'SL / T / Ref' },
  { id: 'macro', label: 'SL Macro (Top-10)' },
  { id: 'optimizer', label: 'Optimizer' },
  { id: 'glossary', label: 'Glossary' },
  { id: 'disclaimer', label: 'Disclaimer' },
];

const QUICK_FAQS = [
  {
    q: 'Why can a Buy-rated stock still say WAIT?',
    a: 'Ratings evaluate business quality and valuation, while Action Status evaluates timing. A strong Buy stock shows WAIT FOR BREAKOUT when it sits in a Stage 4 downtrend, has Net R:R below 1.80×, faces Distribution flow, or is thinly traded.',
  },
  {
    q: 'What does the muted Ref badge mean on SL, T, and Net R:R?',
    a: 'When a stock is blocked by a safety or trend gate (such as Stage 4), the platform suppresses the actionable trade signal. The muted Ref badge surfaces the exact underlying formula-derived Stop Loss, Target, and fee-adjusted Net R:R read-only so you can inspect the math without weakening any gate.',
  },
  {
    q: 'Why are there two macro scores (Top-10 vs Legacy 6-Factor)?',
    a: 'The active equity and sector framework is top10_v2_calibrated (10 weighted official pillars). The Legacy 6-Factor score is an older snapshot summary retained for backward compatibility and is clearly labeled whenever both appear.',
  },
  {
    q: 'Why can a weaker Rupee (FX) show a positive Tailwind for exporters?',
    a: 'Export-earning sectors such as Software & Services, Apparel, and Hotels carry negative USD/LKR betas. Multiplying a negative FX-pressure score by a negative sector beta produces a positive tailwind.',
  },
  {
    q: 'Why do monthly CCPI and annual IMF CPI show different percentages?',
    a: 'CCPI is the latest monthly headline year-on-year inflation reading from CBSL/DCS, whereas IMF CPI is a projected full-year annual average. Each reading is labeled with its exact release period so monthly and annual series are never silently mixed.',
  },
];

export default function MethodologyPage() {
  const [cal, setCal] = useState<CalibrationRow | null>(null);
  const [syncMeta, setSyncMeta] = useState<SyncMetadata | null>(null);
  const [lang, setLang] = useState<'en' | 'both'>('both');
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState<'All' | GlossaryCategory>('All');

  useEffect(() => {
    void fetchCalibration().then(setCal);
    void fetchSyncMetadata().then(setSyncMeta);
  }, []);

  const filteredGlossary = useMemo(() => {
    const q = search.trim().toLowerCase();
    return GLOSSARY_ITEMS.filter((item) => {
      if (category !== 'All' && item.category !== category) return false;
      if (!q) return true;
      return (
        item.term.toLowerCase().includes(q) ||
        (item.si?.toLowerCase().includes(q) ?? false) ||
        item.category.toLowerCase().includes(q) ||
        item.definition.toLowerCase().includes(q) ||
        (item.formula?.toLowerCase().includes(q) ?? false) ||
        (item.guidance?.toLowerCase().includes(q) ?? false)
      );
    });
  }, [search, category]);

  const sbCut = cal?.cutoffs_json?.strong_buy ?? 70.5;
  const buyCut = cal?.cutoffs_json?.buy ?? 60;
  const holdCut = cal?.cutoffs_json?.hold ?? 40;
  const sellCut = cal?.cutoffs_json?.sell ?? 25;

  const jumpTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="space-y-4 min-w-0 max-w-full">
      {/* Header */}
      <header className="glass-card p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1 min-w-0">
            <h1 className="text-lg sm:text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <BookOpen size={19} className="text-[var(--accent-text)] shrink-0" />
              <span>Methodology, Glossary &amp; Disclaimer</span>
            </h1>
            <p className="text-xs text-[var(--text-secondary)] max-w-3xl leading-relaxed">
              Plain-English guide to how CSE Deep Analyzer calculates scores, safety gates, Sri Lanka macro impacts, trade levels, and portfolio plans. This site is a{' '}
              <strong className="text-[var(--text-primary)]">read-only analytical snapshot</strong> synced from official Colombo Stock Exchange filings and macroeconomic releases — it is{' '}
              <strong className="text-[var(--text-primary)]">not live intraday brokerage pricing</strong> and <strong className="text-[var(--text-primary)]">not personal financial advice</strong>.
            </p>
            <div className="flex flex-wrap items-center gap-2 pt-1 text-[10px] font-mono text-[var(--text-muted)]">
              <span className="px-2 py-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)]">
                Framework: top10_v2_calibrated
              </span>
              <span className="px-2 py-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)]">
                {syncMeta?.latest_price_date ? `Latest synced prices: ${syncMeta.latest_price_date}` : 'Synced read-only snapshot'}
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setLang((l) => (l === 'en' ? 'both' : 'en'))}
            className="px-3 py-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-xs font-semibold text-[var(--text-primary)] shrink-0"
          >
            {lang === 'both' ? 'English + සිංහල' : 'English Only'}
          </button>
        </div>

        {/* Scrollable Jump-Navigation Strip (zero overflow on mobile) */}
        <nav
          aria-label="Methodology sections"
          className="flex items-center gap-1.5 overflow-x-auto pb-1 -mx-1 px-1"
        >
          {SECTION_LINKS.map((link) => (
            <button
              key={link.id}
              type="button"
              onClick={() => jumpTo(link.id)}
              className="px-2.5 py-1 rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[11px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] whitespace-nowrap shrink-0 transition-colors"
            >
              {link.label}
            </button>
          ))}
        </nav>
      </header>

      {/* Quick Guide */}
      <section id="quick-guide" className="glass-card p-4 sm:p-5 space-y-3 scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <Compass size={16} className="text-[var(--accent-text)] shrink-0" />
          How to Read Any Result (Quick Guide)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {QUICK_FAQS.map((faq) => (
            <div key={faq.q} className="glass-sub p-3 space-y-1.5">
              <h3 className="text-xs font-bold text-[var(--text-primary)] leading-snug">{faq.q}</h3>
              <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">{faq.a}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Section 1: Scoring, Valuation & Safety */}
      <section id="scoring" className="glass-card p-4 sm:p-5 space-y-4 text-xs text-[var(--text-secondary)] leading-relaxed scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <ShieldCheck size={16} className="text-emerald-600 dark:text-emerald-400 shrink-0" />
          1. Scoring, Valuation &amp; Safety Engine
        </h2>

        {/* 4-Pillar Composite */}
        <div className="space-y-2">
          <h3 className="text-xs font-bold text-[var(--text-primary)]">Composite Pillars &amp; Default Weights</h3>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-center font-mono">
            <div className="glass-sub p-2.5">
              <div className="text-[10px] font-sans uppercase text-[var(--text-muted)]">Valuation (V)</div>
              <div className="text-base font-bold text-[var(--text-primary)]">30</div>
            </div>
            <div className="glass-sub p-2.5">
              <div className="text-[10px] font-sans uppercase text-[var(--text-muted)]">Quality (Q)</div>
              <div className="text-base font-bold text-[var(--text-primary)]">25</div>
            </div>
            <div className="glass-sub p-2.5">
              <div className="text-[10px] font-sans uppercase text-[var(--text-muted)]">Growth (G)</div>
              <div className="text-base font-bold text-[var(--text-primary)]">20</div>
            </div>
            <div className="glass-sub p-2.5">
              <div className="text-[10px] font-sans uppercase text-[var(--text-muted)]">Momentum (M)</div>
              <div className="text-base font-bold text-[var(--text-primary)]">15</div>
            </div>
            <div className="glass-sub p-2.5 col-span-2 sm:col-span-1">
              <div className="text-[10px] font-sans uppercase text-[var(--text-muted)]">Liquidity</div>
              <div className="text-xs font-bold text-amber-700 dark:text-amber-300 mt-1">Penalty Only</div>
            </div>
          </div>
          <p className="text-[11px]">
            The 4 composite pillars (V/Q/G/M) are automatically normalized across available pillars. Each pillar requires at least <strong>2 usable metrics</strong>; low-coverage pillars shrink toward neutral (full coverage reached at <strong>80%</strong>). Liquidity acts strictly as a risk deduction rather than adding bonus points, and missing a core pillar applies a small <strong>2.5-point</strong> completeness deduction. The optional SL Macro overlay adjusts the Base Composite by at most <strong>±6.0 points</strong>.
          </p>
        </div>

        {/* Rating Tiers */}
        <div className="space-y-2">
          <h3 className="text-xs font-bold text-[var(--text-primary)]">Rating Tiers</h3>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 font-mono text-center">
            <div className="glass-sub p-2.5"><div className="text-emerald-700 dark:text-emerald-400 font-bold">Strong Buy</div><div className="text-[var(--text-primary)]">≥ {sbCut}</div></div>
            <div className="glass-sub p-2.5"><div className="text-emerald-600 dark:text-emerald-300 font-bold">Buy</div><div className="text-[var(--text-primary)]">≥ {buyCut}</div></div>
            <div className="glass-sub p-2.5"><div className="text-amber-700 dark:text-amber-300 font-bold">Hold</div><div className="text-[var(--text-primary)]">≥ {holdCut}</div></div>
            <div className="glass-sub p-2.5"><div className="text-rose-600 dark:text-rose-300 font-bold">Sell</div><div className="text-[var(--text-primary)]">≥ {sellCut}</div></div>
            <div className="glass-sub p-2.5 col-span-2 sm:col-span-1"><div className="text-rose-700 dark:text-rose-500 font-bold">Strong Sell</div><div className="text-[var(--text-primary)]">&lt; {sellCut}</div></div>
          </div>
          <p className="text-[11px]">
            <strong>Strong Buy Gate:</strong> A stock scoring above {sbCut} is capped at <strong>Buy</strong> if it fails safety checks, lacks valuation/MoS strength, suffers a severe quarterly earnings drop (YoY ≤ −30%), shows weak 5Y cash conversion (&lt; 0.60×), faces a strong macro headwind/high downside risk, or trades in a <strong>Stage 4 downtrend</strong>.
          </p>
        </div>

        {/* Valuation, Safety & Dual Class */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px]">
          <div className="glass-sub p-3 space-y-1.5">
            <h3 className="text-xs font-bold text-[var(--text-primary)]">Valuation (FV &amp; MoS %)</h3>
            <p>
              <strong>Intrinsic Fair Value (FV)</strong> blends applicable models by sector. Banks, Diversified Financials, and Insurance use <strong>Bank Justified P/B</strong> and DDM instead of Graham Number / NCAVPS.
            </p>
            <p>
              <strong>Margin of Safety (MoS %)</strong> = <code>(FV − Price) ÷ FV × 100</code>. Values ≥ +15% indicate undervalued; −15% to +15% fair; ≤ −15% overvalued.
            </p>
            <p>
              <strong>Dual-Class Shares:</strong> CSE non-voting <code>.X0000</code> shares share the same underlying earnings as voting <code>.N0000</code> shares and apply a <strong>0.85×</strong> valuation adjustment.
            </p>
          </div>
          <div className="glass-sub p-3 space-y-1.5">
            <h3 className="text-xs font-bold text-[var(--text-primary)]">Safety Tiers, Trap Shields &amp; Hard Caps</h3>
            <ul className="list-disc pl-4 space-y-1">
              <li><strong>Cap 35.0 &amp; Sell cap:</strong> Negative Equity or Going Concern / Audit Flag.</li>
              <li><strong>Cap 49.0 &amp; Hold cap:</strong> Altman Z&apos;&apos; Distress (&lt; 1.10), Paper-Profit Trap (fair-value gains &gt; 50% of PBT), or Interest Coverage &lt; 1.0×.</li>
              <li><strong>Cap 54.0:</strong> High Risk safety tier (also suppresses targets &amp; blocks Optimizer).</li>
              <li><strong>Filing &amp; Quality Shields:</strong> Weak Piotroski (≤ 2/9) caps at Hold; Severely Stale (&gt;18m) caps Buy/Strong Buy at Hold; Beneish M-Score (&gt; −1.78), Value Trap, and Illiquid flags trigger Optimizer exclusion.</li>
            </ul>
          </div>
        </div>
      </section>

      {/* Section 2: Signals, Playbooks & Action Radar */}
      <section id="signals" className="glass-card p-4 sm:p-5 space-y-4 text-xs text-[var(--text-secondary)] leading-relaxed scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <TrendingUp size={16} className="text-[var(--accent-text)] shrink-0" />
          2. Signals, Playbooks &amp; Action Radar
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-[11px]">
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Market Stage (1–4)</div>
            <p><strong>Stage 1:</strong> Basing · <strong>Stage 2:</strong> Advancing Uptrend · <strong>Stage 3:</strong> Topping · <strong>Stage 4:</strong> Declining Downtrend.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Relative Strength (RS 1–99)</div>
            <p>Percentile rank of recent price performance versus Colombo’s ASPI index. <strong>≥ 70</strong> indicates a market leader; <strong>&lt; 30</strong> a laggard.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Smart Money Flow (10D)</div>
            <p>Compares up-day vs down-day volume over 10 sessions: <strong>Accum</strong> (≥ 1.25×), <strong>Neutral</strong>, or <strong>Dist</strong> (≤ 0.65× with selling pressure).</p>
          </div>
        </div>

        <div className="space-y-2">
          <h3 className="text-xs font-bold text-[var(--text-primary)]">Action Status Gates</h3>
          <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)]">
            <table className="w-full text-[11px] min-w-[600px]">
              <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] text-[10px] uppercase tracking-wider">
                <tr>
                  <th className="text-left px-3 py-2">Status</th>
                  <th className="text-left px-3 py-2">Meaning</th>
                  <th className="text-left px-3 py-2">Live Qualification Rules</th>
                </tr>
              </thead>
              <tbody>
                {ACTION_STATUS_DOCS.map((row) => (
                  <tr key={row.status} className="border-t border-[var(--border-subtle)] align-top">
                    <td className="px-3 py-2 font-semibold whitespace-nowrap">
                      <span
                        className={
                          row.tone === 'emerald'
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : row.tone === 'amber'
                              ? 'text-amber-700 dark:text-amber-300'
                              : row.tone === 'rose'
                                ? 'text-rose-700 dark:text-rose-400'
                                : 'text-[var(--text-primary)]'
                        }
                      >
                        {row.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-[var(--text-primary)]">{row.summary}</td>
                    <td className="px-3 py-2 text-[var(--text-secondary)]">{row.criteria}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="space-y-2">
          <h3 className="text-xs font-bold text-[var(--text-primary)]">Screener Playbooks &amp; Radar Filters</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px]">
            {PLAYBOOK_DOCS.map((pb) => (
              <div key={pb.name} className="glass-sub p-3 space-y-1">
                <div className="font-bold text-[var(--text-primary)]">{pb.name}</div>
                <p>{pb.criteria}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Section 3: Trade Levels & Ref */}
      <section id="trade-levels" className="glass-card p-4 sm:p-5 space-y-3 text-xs text-[var(--text-secondary)] leading-relaxed scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <Target size={16} className="text-amber-600 dark:text-amber-400 shrink-0" />
          3. Stop Loss (SL), Target (T) &amp; Net R:R — Actionable vs. Ref
        </h2>
        <p className="text-[11px]">
          <strong>Net R:R</strong> measures expected upside from current price to Target versus downside to Stop Loss, deducting realistic Colombo Stock Exchange round-trip transaction fees of{' '}
          <strong>{CSE_ROUND_TRIP_FEE_PCT.toFixed(2)}%</strong> (~1.12% buy + ~1.12% sell, requiring a <strong>{CSE_BREAKEVEN_HURDLE.toFixed(3)}×</strong> breakeven hurdle). When deriving reference targets for gated setups, Target uses <code>min(Fair Value, 2 × Price)</code> if <code>Fair Value &gt; {CSE_BREAKEVEN_HURDLE.toFixed(3)} × Price</code>. Showing <strong>Ref</strong> numbers keeps the underlying math transparent without overriding any backend safety or action gate.
        </p>
        <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)]">
          <table className="w-full text-[11px] min-w-[600px]">
            <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] text-[10px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-3 py-2">Display State</th>
                <th className="text-left px-3 py-2">What You See</th>
                <th className="text-left px-3 py-2">When It Appears</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-emerald-700 dark:text-emerald-400 whitespace-nowrap">Actionable Setup</td>
                <td className="px-3 py-2 font-mono text-[var(--text-primary)]">2.35x · SL / T</td>
                <td className="px-3 py-2">All trend and safety gates passed; Net R:R is positive and actionable.</td>
              </tr>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-amber-700 dark:text-amber-300 whitespace-nowrap">Gated Reference (Ref)</td>
                <td className="px-3 py-2 font-mono text-[var(--text-primary)]">Ref + reason (e.g. Stage 4)</td>
                <td className="px-3 py-2">Action gate blocks the trade setup, but formula-derived SL, Target, and fee-adjusted Net R:R remain visible read-only for audit transparency.</td>
              </tr>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-[var(--text-primary)] whitespace-nowrap">Partial Levels</td>
                <td className="px-3 py-2 font-mono text-[var(--text-primary)]">SL X · T —</td>
                <td className="px-3 py-2">A technical Stop Loss is available, but Fair Value does not clear the 1.023× fee hurdle (or is missing), so no Target or R:R is computed.</td>
              </tr>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-rose-700 dark:text-rose-400 whitespace-nowrap">Uncomputable / Blocked</td>
                <td className="px-3 py-2 font-mono text-[var(--text-primary)]">No Data · No FV · FV &lt; Px · Sell · High Risk · Value Trap · Stale &gt;18m</td>
                <td className="px-3 py-2">Explicit reason replaces vague blanks so you always know whether data is missing or a risk gate fired.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* Section 4: SL Macro & Political Regime */}
      <section id="macro" className="glass-card p-4 sm:p-5 space-y-4 text-xs text-[var(--text-secondary)] leading-relaxed scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <Layers size={16} className="text-[var(--accent-text)] shrink-0" />
          4. Sri Lanka Macro &amp; Political Regime (top10_v2_calibrated)
        </h2>

        {/* Two-score transparency */}
        <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)]">
          <table className="w-full text-[11px] min-w-[540px]">
            <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] text-[10px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-3 py-2">Score Label</th>
                <th className="text-left px-3 py-2">How It Is Computed</th>
                <th className="text-left px-3 py-2">Where Used</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-[var(--text-primary)] whitespace-nowrap">Top-10 Calibrated (Live)</td>
                <td className="px-3 py-2">Weighted average of the 10 verified macro pillars below, adjusted by freshness decay and confidence (−100 to +100).</td>
                <td className="px-3 py-2">Primary macro score, pillar cards, sector sensitivity, and Reference &amp; Audit modal.</td>
              </tr>
              <tr className="border-t border-[var(--border-subtle)] align-top">
                <td className="px-3 py-2 font-semibold text-[var(--text-muted)] whitespace-nowrap">Legacy 6-Factor Score</td>
                <td className="px-3 py-2">Earlier 6-category snapshot summary kept for backward compatibility inside synced snapshots.</td>
                <td className="px-3 py-2">Shown solely as a labeled historical reference alongside the Top-10 score when they differ.</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* All 10 pillars */}
        <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)]">
          <table className="w-full text-[11px] min-w-[660px]">
            <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] text-[10px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-3 py-2">Pillar</th>
                <th className="text-right px-2 py-2">Weight</th>
                <th className="text-right px-2 py-2">Grace</th>
                <th className="text-left px-3 py-2">What It Measures</th>
                <th className="text-left px-3 py-2">Official Source(s)</th>
              </tr>
            </thead>
            <tbody>
              {TOP10_PILLAR_DOCS.map((p) => (
                <tr key={p.key} className="border-t border-[var(--border-subtle)] align-top">
                  <td className="px-3 py-2 font-semibold text-[var(--text-primary)] whitespace-nowrap">{p.name}</td>
                  <td className="px-2 py-2 text-right font-mono text-[var(--text-primary)]">{p.weightPct}%</td>
                  <td className="px-2 py-2 text-right font-mono text-[var(--text-muted)]">{p.graceDays}d</td>
                  <td className="px-3 py-2">{p.measures}</td>
                  <td className="px-3 py-2 text-[var(--text-muted)]">{p.sources}</td>
                </tr>
              ))}
              <tr className="border-t border-[var(--border-subtle)] bg-[var(--bg-inset)] font-mono font-bold text-[var(--text-primary)]">
                <td className="px-3 py-1.5 font-sans">Total Weight</td>
                <td className="px-2 py-1.5 text-right">{TOP10_PILLAR_DOCS.reduce((s, p) => s + p.weightPct, 0)}%</td>
                <td colSpan={3} className="px-3 py-1.5 font-sans font-normal text-[var(--text-muted)]">
                  Missing pillars are skipped (never replaced with fake numbers or invented confidence).
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* Data Honesty & Sector Formula */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px]">
          <div className="glass-sub p-3 space-y-1.5">
            <h3 className="text-xs font-bold text-[var(--text-primary)]">Data Honesty, Freshness &amp; VolMult</h3>
            <ul className="list-disc pl-4 space-y-1">
              <li><strong>Release Date vs. Fetch Date:</strong> Monthly CBSL series use their true release date (guarded at <code>≤90d</code>), so older prints display honest age and decay smoothly after their grace window.</li>
              <li><strong>Coverage %:</strong> Freshness-weighted share of Top-10 pillars populated with verified live/cached indicators.</li>
              <li><strong>Monthly CCPI vs. IMF CPI:</strong> Displayed separately with their exact period labels.</li>
              <li><strong>VolMult ([0.85×–1.40×]):</strong> Broad tail-risk multiplier scaling volatility assumptions during stressed conditions without double-counting sector tilts.</li>
            </ul>
          </div>
          <div className="glass-sub p-3 space-y-1.5">
            <h3 className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
              <Info size={13} className="text-[var(--accent-text)]" /> Sector Sensitivity &amp; Audit Modal
            </h3>
            <p className="font-mono text-[10px] break-words text-[var(--text-primary)]">
              Raw Ratio = sum(beta × score × weight × freshness × confidence) ÷ sum(|beta| × weight × freshness × confidence)
            </p>
            <p className="font-mono text-[10px] break-words">
              Impact Score = clamp((0.85 × Raw Ratio + ai_tilt) × 100 + event_delta, −100, +100)
            </p>
            <p>
              <strong>Delta (×10 num.)</strong> scales each pillar’s weighted numerator term by 10 for readability; <code>sum(Delta ÷ 10) / denominator = Raw Ratio</code>.
            </p>
            <p className="text-[var(--text-muted)]">
              <em>Illustrative Example:</em> Suppose FX (USD/LKR) pressure scores <strong>−0.40</strong> and an export sector carries a <strong>−0.55</strong> FX beta. Multiplying <code>(−0.40) × (−0.55) = +0.22</code> yields a positive tailwind contribution. When no specific news headline matches, the modal states: <em>&ldquo;Driven by deterministic macro sensitivity formula (no specific news article matched)&rdquo;</em>.
            </p>
          </div>
        </div>
      </section>

      {/* Section 5: Portfolio Optimizer & Risk Metrics */}
      <section id="optimizer" className="glass-card p-4 sm:p-5 space-y-3 text-xs text-[var(--text-secondary)] leading-relaxed scroll-mt-20">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <PieChart size={16} className="text-[var(--accent-text)] shrink-0" />
          5. Portfolio Optimizer &amp; Risk Metrics
        </h2>
        <p className="text-[11px]">
          The Cloud Web Optimizer runs deterministically in your browser using synced verified stock data, whole-share sizing, and configurable sector/stock caps. Metrics displayed on the Optimizer page include:
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-[11px]">
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Institutional Trap Shield</div>
            <p>Excludes Beneish flags, Value Traps, Stale &gt;18m filings, Illiquid stocks, 252D MDD ≥ 75%, High Risk tier, Sell ratings, and Stage 3/4 downtrends when enabled.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Diversification &amp; HHI</div>
            <p><code>sum(sector_wt%²)</code>. <strong>Excellent:</strong> ≤ 1,800 (≥ 5 sectors) · <strong>Good:</strong> ≤ 2,500 (≥ 4) · <strong>Moderate:</strong> ≤ 3,500 · <strong>Concentrated:</strong> &gt; 3,500.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Safety &amp; Quality Badges</div>
            <p>Shows Safe / Moderate / Caution counts, Crisis Survivor (score ≥ 80), and Dividend Aristocrat tags across selected sector slots.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Expected Return, Vol &amp; Sharpe</div>
            <p>Blends weighted equity return assumptions with your fixed-income/risk-free allocation. Sharpe measures excess return per unit of diversified portfolio volatility. Saved scenarios record Projected XIRR.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Projected Wealth Range</div>
            <p>Deterministic Bear / Base / Bull compounding paths incorporating your starting capital, optional monthly SIP, and chosen horizon.</p>
          </div>
          <div className="glass-sub p-3 space-y-1">
            <div className="font-bold text-[var(--text-primary)]">Whole-Share Sizing &amp; Fees</div>
            <p>Rounds shares down to whole units after buy-side CSE fees (<strong>1.12%</strong> default when enabled) and reports remaining uninvested cash.</p>
          </div>
        </div>
      </section>

      {/* Section 6: Searchable Interactive Glossary */}
      <section id="glossary" className="glass-card p-4 sm:p-5 space-y-3 scroll-mt-20">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-[var(--text-primary)]">6. Searchable Investor Glossary</h2>
          <span className="text-[11px] font-mono text-[var(--text-muted)]">
            Showing {filteredGlossary.length} of {GLOSSARY_ITEMS.length} terms
          </span>
        </div>

        {/* Search Input */}
        <div className="relative">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)] pointer-events-none" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search any metric, badge, ratio, or term (e.g., Ref, Stage 4, CCPI, HHI, .N0000)…"
            aria-label="Search glossary terms"
            className="w-full glass-input pl-9 pr-9 py-2 text-xs"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch('')}
              aria-label="Clear glossary search"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            >
              <X size={14} />
            </button>
          )}
        </div>

        {/* Category Pills */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 -mx-1 px-1">
          {GLOSSARY_CATEGORIES.map((cat) => {
            const active = category === cat;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                className={`px-2.5 py-1 rounded-[var(--radius-chip)] border text-[11px] font-medium whitespace-nowrap shrink-0 transition-colors ${
                  active
                    ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {cat}
              </button>
            );
          })}
        </div>

        {filteredGlossary.length === 0 ? (
          <div className="glass-sub p-6 text-center space-y-2">
            <p className="text-xs text-[var(--text-secondary)]">No glossary terms match &ldquo;{search}&rdquo;.</p>
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setCategory('All');
              }}
              className="px-3 py-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-xs font-semibold text-[var(--text-primary)]"
            >
              Clear search
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
            {filteredGlossary.map((item) => (
              <div key={item.id} className="glass-sub p-3 space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-bold text-[var(--text-primary)] leading-snug">
                    {item.term}
                    {lang === 'both' && item.si && (
                      <span className="font-normal text-[var(--text-muted)]"> · {item.si}</span>
                    )}
                  </div>
                  <span className="px-1.5 py-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[9px] font-mono text-[var(--text-muted)] whitespace-nowrap shrink-0">
                    {item.category}
                  </span>
                </div>
                <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">{item.definition}</p>
                {item.formula && (
                  <div className="text-[10px] font-mono text-[var(--text-primary)] bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded px-2 py-1 break-words">
                    {item.formula}
                  </div>
                )}
                {item.guidance && (
                  <p className="text-[10px] text-[var(--text-muted)] leading-snug">{item.guidance}</p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Section 7: Comprehensive Disclaimer */}
      <section
        id="disclaimer"
        className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 sm:p-5 space-y-3 text-xs text-[var(--text-primary)] scroll-mt-20"
      >
        <div className="flex items-start gap-2.5">
          <ShieldAlert size={18} className="text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h2 className="text-sm font-bold text-amber-900 dark:text-amber-200">
              7. Disclaimer, Data Limitations &amp; Research Governance
            </h2>
            <p className="text-[11px] text-amber-900/90 dark:text-amber-100/85">
              Please read carefully before relying on any metric, score, chart, or scenario displayed on this platform.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px] leading-relaxed">
          <div className="rounded-lg border border-amber-500/25 bg-[var(--bg-surface)]/80 p-3 space-y-1">
            <h3 className="font-bold flex items-center gap-1.5">
              <AlertTriangle size={12} className="text-amber-600 dark:text-amber-400" />
              1. Not Financial or Investment Advice
            </h3>
            <p className="text-[var(--text-secondary)]">
              All content is provided strictly for educational, informational, and quantitative research purposes. Nothing on this site constitutes personalized investment, legal, tax, or brokerage advice, nor a recommendation or solicitation to buy, sell, or hold any security. This service is not issued by a Securities and Exchange Commission (SEC) of Sri Lanka–licensed investment advisor or stockbroker.
            </p>
          </div>

          <div className="rounded-lg border border-amber-500/25 bg-[var(--bg-surface)]/80 p-3 space-y-1">
            <h3 className="font-bold">2. Model &amp; Reference-Only Limitations</h3>
            <p className="text-[var(--text-secondary)]">
              Automated ratings, scores, <code>Ref</code> trade levels, sector macro impacts, keyword-based evidence matches, and portfolio projections are deterministic or statistical approximations. Historical data, backtests, and wealth projections do not guarantee future returns or prevent losses.
            </p>
          </div>

          <div className="rounded-lg border border-amber-500/25 bg-[var(--bg-surface)]/80 p-3 space-y-1">
            <h3 className="font-bold">3. Data Sources, Latency &amp; Accuracy</h3>
            <p className="text-[var(--text-secondary)]">
              This Cloud Web app serves a periodically synced read-only snapshot — not live intraday order-book pricing. Upstream CSE annual/interim filings, CBSL/IMF/World Bank releases, FX/commodity quotes, PDF parsing, restated financials, or corporate actions may introduce lag, omissions, or discrepancies. Always cross-verify key numbers against official CSE announcements, audited annual reports, and official CBSL publications.
            </p>
          </div>

          <div className="rounded-lg border border-amber-500/25 bg-[var(--bg-surface)]/80 p-3 space-y-1">
            <h3 className="font-bold">4. Risk, No Warranty &amp; User Responsibility</h3>
            <p className="text-[var(--text-secondary)]">
              This platform is provided &ldquo;as is&rdquo; without warranties of completeness, accuracy, timeliness, or fitness for any purpose. Investing in Colombo Stock Exchange equities involves market, liquidity, interest-rate, currency, and capital-loss risk. You remain solely responsible for your decisions and should consult a licensed Sri Lankan stockbroker or qualified financial advisor.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-amber-500/25 text-[10px] font-mono text-amber-900/80 dark:text-amber-200/80">
          <span>Active Macro Framework: top10_v2_calibrated · Weights &amp; rules match synced deployment</span>
          <span>
            {syncMeta?.latest_price_date
              ? `Synced price snapshot: ${syncMeta.latest_price_date}`
              : 'Synced read-only snapshot'}
          </span>
        </div>
      </section>
    </div>
  );
}
