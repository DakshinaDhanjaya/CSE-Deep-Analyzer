import { useTheme } from './lib/theme.js';

export type BadgeVariant = 'emerald' | 'amber' | 'rose' | 'red' | 'blue' | 'purple' | 'slate';

export interface ThemeTokens {
  isDark: boolean;
  pageBg: string;
  card: string;
  subCard: string;
  cardHeader: string;
  input: string;
  microLabel: string;
  muted: string;
  heading: string;
  textPrimary: string;
  textSecondary: string;
  textHeading: string;
  textMuted: string;
  primaryBtn: string;
  aiBtn: string;
  secondaryBtn: string;
  tabActive: string;
  tabInactive: string;
  tableHeader: string;
  tableRowHover: string;
  divider: string;
  border: string;
}

export function getThemeTokens(isDark: boolean): ThemeTokens {
  return {
    isDark,
    pageBg: isDark
      ? 'glass-page-bg bg-[#0B0F19] text-slate-100'
      : 'glass-page-bg bg-slate-50 text-slate-900',
    card: isDark
      ? 'glass-surface bg-slate-900/80 border border-slate-700/70 rounded-xl'
      : 'glass-surface bg-white border border-slate-200 rounded-xl shadow-sm',
    subCard: isDark
      ? 'glass-subsurface bg-slate-950/60 border border-slate-800/80 rounded-lg'
      : 'glass-subsurface bg-slate-50 border border-slate-200/80 rounded-lg',
    cardHeader: isDark
      ? 'glass-subsurface bg-slate-950/60 border-b border-slate-800/80'
      : 'glass-subsurface bg-slate-50/90 border-b border-slate-200',
    input: isDark
      ? 'glass-input bg-slate-950/80 border border-slate-700 text-slate-100 placeholder-slate-500 rounded-lg focus:border-blue-500 focus:outline-none'
      : 'glass-input bg-white border border-slate-300 text-slate-900 placeholder-slate-400 rounded-lg focus:border-blue-500 focus:outline-none',
    microLabel: isDark
      ? 'text-[11px] font-semibold uppercase tracking-wider text-slate-400'
      : 'text-[11px] font-semibold uppercase tracking-wider text-slate-500',
    muted: isDark ? 'text-slate-400' : 'text-slate-500',
    heading: isDark ? 'text-slate-100' : 'text-slate-900',
    textPrimary: isDark ? 'text-slate-100' : 'text-slate-900',
    textSecondary: isDark ? 'text-slate-300' : 'text-slate-600',
    textHeading: isDark ? 'text-slate-200' : 'text-slate-800',
    textMuted: isDark ? 'text-slate-400' : 'text-slate-500',
    primaryBtn: 'bg-blue-600 hover:bg-blue-500 text-white font-semibold rounded-lg transition-colors',
    aiBtn: 'bg-purple-600 hover:bg-purple-500 text-white font-semibold rounded-lg transition-colors',
    secondaryBtn: isDark
      ? 'bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-lg transition-colors'
      : 'bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-300 rounded-lg transition-colors',
    tabActive: 'bg-blue-600 text-white font-semibold rounded-lg transition-colors',
    tabInactive: isDark
      ? 'bg-slate-900/80 text-slate-300 border border-slate-700/70 hover:bg-slate-800 rounded-lg transition-colors'
      : 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-100 rounded-lg transition-colors',
    tableHeader: isDark
      ? 'bg-slate-950/80 text-slate-400 border-b border-slate-800/80'
      : 'bg-slate-50 text-slate-500 border-b border-slate-200',
    tableRowHover: isDark ? 'glass-row-hover hover:bg-slate-800/50' : 'glass-row-hover hover:bg-blue-50/50',
    divider: isDark ? 'divide-slate-800/80' : 'divide-slate-200',
    border: isDark ? 'border-slate-800/80' : 'border-slate-200',
  };
}

export function getBadgeClass(variant: BadgeVariant, isDark: boolean): string {
  switch (variant) {
    case 'emerald':
      return isDark
        ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
        : 'bg-emerald-50 text-emerald-700 border-emerald-200';
    case 'amber':
      return isDark
        ? 'bg-amber-500/15 text-amber-400 border-amber-500/30'
        : 'bg-amber-50 text-amber-700 border-amber-200';
    case 'red':
    case 'rose':
      return isDark
        ? 'bg-rose-500/15 text-rose-400 border-rose-500/30'
        : 'bg-rose-50 text-rose-700 border-rose-200';
    case 'blue':
      return isDark
        ? 'bg-blue-500/15 text-blue-400 border-blue-500/30'
        : 'bg-blue-50 text-blue-700 border-blue-200';
    case 'purple':
      return isDark
        ? 'bg-purple-500/15 text-purple-300 border-purple-500/30'
        : 'bg-purple-50 text-purple-700 border-purple-200';
    case 'slate':
    default:
      return isDark
        ? 'bg-slate-800 text-slate-300 border-slate-700'
        : 'bg-slate-100 text-slate-700 border-slate-200';
  }
}

export function useThemeTokens(): ThemeTokens {
  const [theme] = useTheme();
  return getThemeTokens(theme === 'dark');
}
