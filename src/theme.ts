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
    pageBg: 'glass-page-bg bg-[var(--bg-canvas)] text-[var(--text-primary)]',
    card: 'glass-surface text-[var(--text-primary)]',
    subCard: 'glass-subsurface text-[var(--text-primary)]',
    cardHeader: 'glass-subsurface border-b border-[var(--border-subtle)]',
    input: 'glass-input text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none',
    microLabel: 'text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]',
    muted: 'text-[var(--text-muted)]',
    heading: 'text-[var(--text-primary)]',
    textPrimary: 'text-[var(--text-primary)]',
    textSecondary: 'text-[var(--text-secondary)]',
    textHeading: 'text-[var(--text-primary)]',
    textMuted: 'text-[var(--text-muted)]',
    primaryBtn: 'btn-primary font-semibold',
    aiBtn: 'btn-primary font-semibold',
    secondaryBtn: 'btn-secondary font-medium',
    tabActive: 'btn-primary font-semibold',
    tabInactive: 'btn-secondary font-medium',
    tableHeader:
      'bg-[var(--bg-inset)] text-[var(--text-muted)] border-b border-[var(--border-subtle)]',
    tableRowHover: 'glass-row-hover hover:bg-[var(--bg-inset)]',
    divider: 'divide-[var(--border-subtle)]',
    border: 'border-[var(--border-subtle)]',
  };
}

export function getBadgeClass(variant: BadgeVariant, _isDark: boolean): string {
  switch (variant) {
    case 'emerald':
      return 'tag-buy';
    case 'amber':
      return 'tag-hold';
    case 'red':
    case 'rose':
      return 'tag-sell';
    case 'blue':
      return 'tag-tech-bull';
    case 'purple':
      return 'tag-playbook';
    case 'slate':
    default:
      return 'tag-neutral';
  }
}

export function useThemeTokens(): ThemeTokens {
  const [theme] = useTheme();
  return getThemeTokens(theme === 'dark');
}
