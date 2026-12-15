import { AlertTriangle } from 'lucide-react';
import { getBadgeClass, useThemeTokens } from '../theme.js';

export function ratingBadgeClass(rating: string): string {
  switch (rating) {
    case 'Strong Buy':
      return 'bg-emerald-600 text-white border-emerald-700';
    case 'Buy':
      return 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-400 dark:border-emerald-500/30';
    case 'Hold':
      return 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/15 dark:text-amber-400 dark:border-amber-500/30';
    case 'Sell':
      return 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-400 dark:border-rose-500/30';
    case 'Strong Sell':
      return 'bg-rose-600 text-white border-rose-700';
    default:
      return 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700';
  }
}

export default function DisclaimerBanner() {
  const t = useThemeTokens();
  return (
    <div className={`border rounded-xl px-3.5 py-2.5 text-[11px] font-mono flex items-start gap-2 ${getBadgeClass('amber', t.isDark)}`}>
      <AlertTriangle size={14} className="shrink-0 mt-0.5" />
      <span>
        EDUCATIONAL RESEARCH ONLY: This rule-based quantitative output is for personal use and is
        not licensed investment advice. Market data is delayed and sourced from unofficial endpoints;
        always verify figures against official CSE announcements and company filings.
      </span>
    </div>
  );
}
