import { useEffect, useState } from 'react';
import { BookOpen, ShieldCheck } from 'lucide-react';
import type { CalibrationRow } from '../types.ts';
import { fetchCalibration } from '../lib/data.ts';

const GLOSSARY = [
  ['Revenue / ආදායම', 'Total sales or turnover before expenses. For Banks/Finance, Net Interest Income (NII) is used instead.'],
  ['EBIT / මෙහෙයුම් ලාභය', 'Earnings Before Interest and Taxes — measures core operating profitability.'],
  ['EPS / කොටසකට ඉපැයීම', 'Earnings Per Share — net profit attributable to ordinary shareholders divided by shares issued.'],
  ['P/E Ratio / මිල-ඉපැයීම් අනුපාතය', 'Share Price divided by trailing 12-month EPS. Lower generally means cheaper valuation relative to earnings.'],
  ['P/B Ratio / මිල-පොත් වටිනාකම', 'Share Price divided by Book Value per Share (equity per share).'],
  ['ROE / කොටස් හිමියන්ගේ ප්‍රාග්ධන ප්‍රතිලාභය', 'Return on Equity — net profit as a percentage of shareholders’ equity.'],
  ['FCF / නිදහස් මුදල් ප්‍රවාහය', 'Free Cash Flow = Operating Cash Flow minus Capital Expenditure (CapEx).'],
  ['Net Debt / ශුද්ධ ණය', 'Total Debt minus Cash & Cash Equivalents. N/A for Banks where deposits are operating liabilities.'],
  ['Voting (.N0000) vs Non-Voting (.X0000)', 'Dual-class CSE ordinary shares sharing the same underlying earnings; .X0000 shares lack voting rights and typically trade at a discount.'],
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
          <p className="text-xs text-slate-400">How CSE Deep Analyzer scores companies and verifies financial filings</p>
        </div>
        <button
          type="button"
          onClick={() => setLang((l) => (l === 'en' ? 'both' : 'en'))}
          className="px-3 py-1.5 rounded-lg bg-white/10 text-xs font-semibold"
        >
          {lang === 'both' ? 'English + සිංහල' : 'English Only'}
        </button>
      </div>

      <section className="glass-card rounded-2xl p-4 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-bold text-white">Rating Thresholds &amp; Strong Buy Institutional Gate</h2>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 font-mono text-center">
          <div className="glass-sub rounded-xl p-2.5"><div className="text-emerald-400 font-bold">Strong Buy</div><div>≥ {cal?.cutoffs_json?.strong_buy ?? 70.5}</div></div>
          <div className="glass-sub rounded-xl p-2.5"><div className="text-emerald-300 font-bold">Buy</div><div>≥ {cal?.cutoffs_json?.buy ?? 60}</div></div>
          <div className="glass-sub rounded-xl p-2.5"><div className="text-amber-300 font-bold">Hold</div><div>≥ {cal?.cutoffs_json?.hold ?? 40}</div></div>
          <div className="glass-sub rounded-xl p-2.5"><div className="text-rose-300 font-bold">Sell</div><div>≥ {cal?.cutoffs_json?.sell ?? 25}</div></div>
          <div className="glass-sub rounded-xl p-2.5"><div className="text-rose-500 font-bold">Strong Sell</div><div>&lt; {cal?.cutoffs_json?.sell ?? 25}</div></div>
        </div>
        <p>
          <strong>Strong Buy Gate:</strong> A stock scoring ≥ 70.5 is capped at <strong>Buy</strong> unless it has DB-verified filings, High/Medium confidence, <code>Safe</code> balance-sheet tier, Valuation score ≥ 62, and Margin of Safety ≥ 10%.
        </p>
        <p>
          <strong>Hard Risk Caps:</strong> Negative Equity / Going Concern flags cap composite score at <strong>35.0</strong>; Altman Distress Zone / Paper-Profit Trap / Interest Coverage &lt; 1.0x cap at <strong>49.0</strong>; High Risk safety tier caps at <strong>54.0</strong>.
        </p>
      </section>

      <section className="glass-card rounded-2xl p-4 space-y-2 text-xs text-slate-300">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <ShieldCheck size={15} className="text-emerald-400" /> 5-Gate Verification Pipeline (Local PC)
        </h2>
        <p>Every filing published to this cloud viewer passed deterministic accounting validation on the local PC before sync:</p>
        <ul className="list-disc pl-5 space-y-1">
          <li><strong>Verbatim Grounding:</strong> Extracted values must appear verbatim in the official CSE PDF text/image.</li>
          <li><strong>Group-First Basis:</strong> Consolidated Group statements take precedence over Company-only statements.</li>
          <li><strong>Unit Scale Anchoring:</strong> Prevents <code>Rs. &apos;000</code> vs <code>Rs. Mn</code> vs raw LKR scale mismatches using market-cap/EPS anchors.</li>
          <li><strong>Accounting Math Identities:</strong> Verifies <code>Assets = Equity + Liabilities</code> and component/quarterly consistency.</li>
          <li><strong>Transparent Derivation Flags:</strong> Derived balance-sheet components and YTD-subtracted quarters are flagged explicitly on Company Detail pages.</li>
        </ul>
      </section>

      <section className="glass-card rounded-2xl p-4 space-y-3">
        <h2 className="text-sm font-bold text-white">Financial Glossary</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
          {GLOSSARY.map(([term, desc]) => {
            const label = lang === 'en' ? term.split(' / ')[0] : term;
            return (
              <div key={term} className="glass-sub rounded-xl p-3 space-y-1">
                <div className="font-bold text-sky-300">{label}</div>
                <div className="text-slate-300">{desc}</div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
