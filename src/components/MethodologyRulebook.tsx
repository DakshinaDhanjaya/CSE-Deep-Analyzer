import { useMemo, useState } from 'react';
import { BookMarked, Calculator, CheckCircle2, Globe, Search, ShieldAlert, X } from 'lucide-react';
import {
  METHODOLOGY_RULEBOOK,
  RULEBOOK_CATEGORIES,
  type RuleCategory,
  type RuleLanguage,
  type RuleTone,
} from '../data/methodologyRulebook.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';

const CATEGORY_META: Record<
  RuleCategory,
  { enTag: string; siTag: string; tone: RuleTone }
> = {
  scoring: {
    enTag: 'Score Calculation',
    siTag: 'ලකුණු ගණනය',
    tone: 'blue',
  },
  caps: {
    enTag: 'Hold | Cap Gate',
    siTag: 'Hold | Cap සීමාව',
    tone: 'amber',
  },
  checklist: {
    enTag: 'Pre-Buy Checklist',
    siTag: 'මිලදී ගැනීමේ පිරික්සුම',
    tone: 'emerald',
  },
};

export default function MethodologyRulebook() {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [lang, setLang] = useState<RuleLanguage>('en');
  const [category, setCategory] = useState<'all' | RuleCategory>('all');
  const [query, setQuery] = useState('');

  const categoryCounts = useMemo(() => {
    const counts: Record<'all' | RuleCategory, number> = {
      all: METHODOLOGY_RULEBOOK.length,
      scoring: 0,
      caps: 0,
      checklist: 0,
    };
    for (const item of METHODOLOGY_RULEBOOK) {
      counts[item.category] += 1;
    }
    return counts;
  }, []);

  const filteredRules = useMemo(() => {
    const q = query.trim().toLowerCase();
    return METHODOLOGY_RULEBOOK.filter((rule) => {
      if (category !== 'all' && rule.category !== category) return false;
      if (!q) return true;
      const haystack = [
        rule.letter,
        rule.badge,
        ...rule.tickers,
        rule.en.title,
        rule.en.summary,
        ...rule.en.details,
        rule.en.example,
        rule.si.title,
        rule.si.summary,
        ...rule.si.details,
        rule.si.example,
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [category, query]);

  const cardSurface = isDark
    ? 'bg-[#0b1120] border-slate-800 hover:border-slate-700'
    : 'bg-white border-slate-200 hover:border-slate-300';

  const pillSurface = isDark
    ? 'bg-[#0f172a] border-slate-800 text-slate-300'
    : 'bg-slate-100 border-slate-200 text-slate-700';

  return (
    <section className={`${t.card} p-4 md:p-5 space-y-4`} aria-label="A-Z System Rulebook">
      <div className={`flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b pb-3 ${t.border}`}>
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <BookMarked size={16} className="text-emerald-400 shrink-0" />
            <h2 className={`text-sm font-bold uppercase tracking-wider ${t.heading}`}>
              {lang === 'en'
                ? 'A–Z System Rulebook & Pre-Buy Playbook'
                : 'A–Z පද්ධති නීති පොත සහ මිලදී ගැනීමට පෙර පිරික්සුම'}
            </h2>
            <span className={`px-2 py-0.5 rounded border font-mono text-[10px] ${getBadgeClass('emerald', isDark)}`}>
              26 Rules
            </span>
          </div>
          <p className={`text-xs ${t.muted}`}>
            {lang === 'en'
              ? 'Complete institutional reference for Composite Score calculation (A–K), Hold | Cap overrides (L–R), and pre-trade execution discipline (S–Z).'
              : 'Composite Score ගණනය (A–K), Hold | Cap සීමා (L–R) සහ මිලදී ගැනීමට පෙර පරීක්ෂා කළ යුතු කරුණු (S–Z) සම්පූර්ණ මාර්ගෝපදේශය.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className={`inline-flex items-center rounded-lg border p-0.5 ${
              isDark ? 'bg-[#0b1120] border-slate-800' : 'bg-slate-100 border-slate-200'
            }`}
            role="group"
            aria-label="Rulebook Language Toggle"
          >
            <span className={`px-2 flex items-center gap-1 text-[10px] font-mono uppercase ${t.muted}`}>
              <Globe size={11} />
            </span>
            <button
              type="button"
              onClick={() => setLang('en')}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                lang === 'en'
                  ? 'bg-emerald-500 text-slate-950'
                  : `${t.muted} hover:text-white`
              }`}
            >
              English
            </button>
            <button
              type="button"
              onClick={() => setLang('si')}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                lang === 'si'
                  ? 'bg-emerald-500 text-slate-950'
                  : `${t.muted} hover:text-white`
              }`}
            >
              සිංහල
            </button>
          </div>
        </div>
      </div>

      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {RULEBOOK_CATEGORIES.map((tab) => {
            const active = category === tab.id;
            const icon =
              tab.id === 'scoring' ? (
                <Calculator size={12} />
              ) : tab.id === 'caps' ? (
                <ShieldAlert size={12} />
              ) : tab.id === 'checklist' ? (
                <CheckCircle2 size={12} />
              ) : null;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setCategory(tab.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] font-medium transition-colors ${
                  active
                    ? isDark
                      ? 'bg-blue-600/20 border-blue-500/60 text-blue-300'
                      : 'bg-blue-50 border-blue-400 text-blue-700'
                    : isDark
                      ? 'bg-[#0b1120] border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700'
                      : 'bg-white border-slate-200 text-slate-600 hover:text-slate-900'
                }`}
              >
                {icon}
                <span>{lang === 'en' ? tab.enLabel : tab.siLabel}</span>
                <span className="font-mono text-[10px] opacity-75">({categoryCounts[tab.id]})</span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full md:w-72">
          <Search size={13} className={`absolute left-2.5 top-1/2 -translate-y-1/2 ${t.muted}`} />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={
              lang === 'en'
                ? 'Search A–Z, Graham, MOS, LKAS 7, 2.24%...'
                : 'සොයන්න: A–Z, Graham, MOS, LKAS 7...'
            }
            className={`w-full pl-8 pr-7 py-1.5 text-xs ${t.input}`}
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="Clear rulebook search"
              className={`absolute right-2 top-1/2 -translate-y-1/2 ${t.muted} hover:text-slate-200`}
            >
              <X size={13} />
            </button>
          )}
        </div>
      </div>

      {filteredRules.length === 0 ? (
        <div className={`rounded-lg border p-6 text-center text-xs font-mono ${cardSurface} ${t.muted}`}>
          {lang === 'en'
            ? `No A–Z rules matched "${query}".`
            : `"${query}" සඳහා ගැළපෙන නීති හමු නොවීය.`}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {filteredRules.map((rule) => {
            const loc = rule[lang];
            const catMeta = CATEGORY_META[rule.category];
            return (
              <article
                key={rule.letter}
                className={`rounded-xl border p-3.5 flex flex-col justify-between gap-2.5 transition-colors ${cardSurface}`}
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`w-7 h-7 rounded-lg border font-mono text-xs font-bold flex items-center justify-center shrink-0 ${getBadgeClass(
                          catMeta.tone,
                          isDark,
                        )}`}
                      >
                        {rule.letter}
                      </span>
                      <div className="min-w-0">
                        <div className={`text-[10px] font-mono uppercase tracking-wider ${t.muted}`}>
                          {lang === 'en' ? catMeta.enTag : catMeta.siTag}
                        </div>
                        <h3 className={`text-xs font-bold leading-snug ${t.heading}`}>{loc.title}</h3>
                      </div>
                    </div>
                    <span
                      className={`px-1.5 py-0.5 rounded border font-mono text-[10px] shrink-0 ${getBadgeClass(
                        rule.badgeTone,
                        isDark,
                      )}`}
                    >
                      {rule.badge}
                    </span>
                  </div>

                  <p className={`text-[11px] leading-relaxed ${isDark ? 'text-slate-300' : 'text-slate-700'}`}>
                    {loc.summary}
                  </p>

                  <ul className={`space-y-1 text-[11px] leading-relaxed ${t.muted}`}>
                    {loc.details.map((line, idx) => (
                      <li key={idx} className="flex items-start gap-1.5">
                        <span className="text-emerald-400 font-mono mt-0.5">›</span>
                        <span>{line}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className={`pt-2 border-t space-y-1.5 ${t.border}`}>
                  <div className={`text-[10px] font-mono leading-snug ${isDark ? 'text-slate-400' : 'text-slate-600'}`}>
                    {loc.example}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {rule.tickers.map((ticker) => (
                      <span
                        key={ticker}
                        className={`px-1.5 py-0.5 rounded border font-mono text-[10px] ${pillSurface}`}
                      >
                        {ticker}
                      </span>
                    ))}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
