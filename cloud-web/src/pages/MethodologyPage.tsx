import { useEffect, useState } from 'react';
import { BookOpen, ShieldCheck } from 'lucide-react';
import type { CalibrationRow } from '../types.ts';
import { fetchCalibration } from '../lib/data.ts';

const GLOSSARY = [
  ['Revenue / ආදායම', 'Total sales or turnover before expenses. For Banks and Finance companies, Net Interest Income (NII) is used.'],
  ['EBIT / මෙහෙයුම් ලාභය', 'Earnings Before Interest and Taxes — measures core operating profitability.'],
  ['EPS / කොටසකට ඉපැයීම', 'Earnings Per Share — net profit attributable to ordinary shareholders divided by shares issued.'],
  ['P/E Ratio / මිල-ඉපැයීම් අනුපාතය', 'Share Price divided by trailing 12-month EPS. Lower generally indicates cheaper valuation relative to earnings.'],
  ['P/B Ratio / මිල-පොත් වටිනාකම', 'Share Price divided by Book Value per Share (shareholders’ equity per share).'],
  ['ROE / කොටස් හිමියන්ගේ ප්‍රාග්ධන ප්‍රතිලාභය', 'Return on Equity — net profit as a percentage of shareholders’ equity.'],
  ['Bank Justified P/B', 'Gordon-style valuation anchor for Banks, Finance & Insurance: (Normalized ROE − g) / (Cost of Equity − g).'],
  ['FCF / නිදහස් මුදල් ප්‍රවාහය', 'Free Cash Flow = Operating Cash Flow minus Capital Expenditure (CapEx).'],
  ['Net R:R (Fee-Adjusted)', 'Reward-to-risk ratio from entry to target versus stop-loss after accounting for ~2.24% CSE round-trip fees (1.023× breakeven hurdle).'],
  ['1Y Macro-Conditioned Range', 'Scenario-based 1-year Bear / Base / Bull price band reflecting Sri Lanka macro conditions and downside asymmetry — distinct from long-term Intrinsic Fair Value.'],
  ['Voting (.N0000) vs Non-Voting (.X0000)', 'Dual-class CSE ordinary shares sharing the same underlying earnings; .X0000 shares lack voting rights and apply a 0.85× valuation adjustment.'],
];

export default function MethodologyPage() {
  const [cal, setCal] = useState<CalibrationRow | null>(null);
  const [lang, setLang] = useState<'en' | 'both'>('both');

  useEffect(() => {
    void fetchCalibration().then(setCal);
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <BookOpen size={18} className="text-sky-400" /> Methodology, Glossary &amp; Disclaimer
          </h1>
          <p className="text-xs text-slate-400">How CSE Deep Analyzer evaluates companies, macro conditions, and risk-adjusted setups</p>
        </div>
        <button
          type="button"
          onClick={() => setLang((l) => (l === 'en' ? 'both' : 'en'))}
          className="px-3 py-1.5 rounded-lg bg-white/10 text-xs font-semibold"
        >
          {lang === 'both' ? 'English + සිංහල' : 'English Only'}
        </button>
      </div>

      <section className="glass-card p-4 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-bold text-white">Rating Thresholds &amp; Institutional Quality Gates</h2>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 font-mono text-center">
          <div className="glass-sub p-2.5"><div className="text-emerald-400 font-bold">Strong Buy</div><div>≥ {cal?.cutoffs_json?.strong_buy ?? 70.5}</div></div>
          <div className="glass-sub p-2.5"><div className="text-emerald-300 font-bold">Buy</div><div>≥ {cal?.cutoffs_json?.buy ?? 60}</div></div>
          <div className="glass-sub p-2.5"><div className="text-amber-300 font-bold">Hold</div><div>≥ {cal?.cutoffs_json?.hold ?? 40}</div></div>
          <div className="glass-sub p-2.5"><div className="text-rose-300 font-bold">Sell</div><div>≥ {cal?.cutoffs_json?.sell ?? 25}</div></div>
          <div className="glass-sub p-2.5"><div className="text-rose-500 font-bold">Strong Sell</div><div>&lt; {cal?.cutoffs_json?.sell ?? 25}</div></div>
        </div>
        <p>
          <strong>Strong Buy Gate:</strong> A stock scoring above the Strong Buy threshold is capped at <strong>Buy</strong> unless it passes balance-sheet safety (<code>Safe</code> tier), Valuation strength, Margin of Safety, filing freshness, and avoids a <strong>Stage 4 downtrend</strong>.
        </p>
        <p>
          <strong>Unified Sri Lanka Macro Model:</strong> All equities integrate a Top-10 Sri Lanka macroeconomic and policy overlay (bounded composite adjustment ±6 pts) producing a <strong>1Y Macro-Conditioned Range (Bear / Base / Bull)</strong> alongside long-term Intrinsic Fair Value. Toggle <em>Apply SL Macro</em> in the Screener to compare pure fundamental scores against macro-adjusted scores.
        </p>
        <p>
          <strong>Valuation &amp; Execution Rules:</strong> Financials emphasize <strong>Bank Justified P/B</strong> and DDM rather than Graham/NCAVPS. Non-voting <code>.X0000</code> shares reflect a <strong>0.85×</strong> adjustment relative to voting <code>.N0000</code> shares. Trade <strong>Net R:R</strong> deducts realistic ~2.24% CSE round-trip transaction fees (<code>1.023×</code> hurdle) and is suppressed on Sell, High Risk, Value Trap, or overvalued stocks.
        </p>
        <p>
          <strong>Action Gate vs. Reference Display:</strong> Actionable trade signals remain strictly gated (e.g. <code>Stage 4</code>, <code>Sell</code>, <code>High Risk</code>, <code>Value Trap</code>, <code>FV &lt; Px</code>). When a stock is gated, the UI still surfaces additive read-only <strong>Ref</strong> Stop Loss, Target (<code>min(FV, 2×Price)</code> if <code>FV &gt; 1.023×Price</code>), and fee-adjusted <strong>Net R:R</strong> (or partial <code>SL X · T —</code>) so investors can audit the exact underlying math without weakening any gate.
        </p>
        <p>
          <strong>SL Macro &amp; Political Regime (<code>top10_v2_calibrated</code>):</strong> Weighted across 10 pillars — CBSL Rates &amp; Curve (18%), Inflation/CCPI (14%), FX USD/LKR (13%), FX Reserves &amp; Cover (10%), Fiscal &amp; Tax (10%), IMF &amp; Debt (9%), GDP &amp; Credit (8%), Remittances &amp; Tourism (7%), Commodities &amp; Freight (6%), and Political &amp; Regulatory (5%). Sourced from CBSL, IMF DataMapper, World Bank, ICE Brent, and SLTDA, with strict <code>≤90d</code> release-date integrity (monthly CBSL <code>CCPI</code> is displayed separately from IMF projected annual CPI). Sector scores use <code>sector_ratio = sum(beta × score × weight × freshness × confidence) / sum(|beta| × weight × freshness × confidence)</code>; clicking any pillar or <code>ⓘ</code> opens the read-only <em>Reference &amp; Audit Only</em> modal showing <code>Delta (×10 num.)</code> contributions.
        </p>
        <p>
          <strong>Local Workbench vs. Cloud PWA:</strong> Live data fetching, report extraction, scoring recomputes, and macro refresh run exclusively on the local desktop workbench. This Cloud Web app is a <strong>read-only investor PWA</strong> presenting synced Supabase snapshots and deterministic client-side audit helpers.
        </p>
        <p>
          <strong>Hard Risk Caps:</strong> Negative Equity or Going Concern flags cap composite score at <strong>35.0</strong>; Altman Distress Zone, Paper-Profit Trap, or Interest Coverage &lt; 1.0× cap at <strong>49.0</strong>; High Risk safety tier caps at <strong>54.0</strong>.
        </p>
      </section>

      <section className="glass-card p-4 space-y-2 text-xs text-slate-300">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <ShieldCheck size={15} className="text-emerald-400" /> Financial Data Quality &amp; Research Standards
        </h2>
        <p>Every published company profile is grounded in official Colombo Stock Exchange filings and validated for accounting consistency:</p>
        <ul className="list-disc pl-5 space-y-1">
          <li><strong>Consolidated Group Priority:</strong> Group financial statements take precedence over standalone Company statements where reported.</li>
          <li><strong>Scale &amp; Period Alignment:</strong> Monetary units and reporting periods are standardized across annual and quarterly histories.</li>
          <li><strong>Accounting Consistency Checks:</strong> Balance-sheet identities (<code>Assets = Equity + Liabilities</code>) and cash-flow integrity checks protect ratio quality.</li>
          <li><strong>Research Disclaimer:</strong> Content is provided strictly for personal educational research and does not constitute investment advice.</li>
        </ul>
      </section>

      <section className="glass-card p-4 space-y-3">
        <h2 className="text-sm font-bold text-white">Investor Glossary</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
          {GLOSSARY.map(([term, desc]) => {
            const label = lang === 'en' ? term.split(' / ')[0] : term;
            return (
              <div key={term} className="glass-sub p-3 space-y-1">
                <div className="font-bold text-sky-300">{label}</div>
                <div className="text-slate-300 leading-relaxed">{desc}</div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
