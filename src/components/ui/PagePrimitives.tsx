import type { ReactNode } from 'react';
import { getBadgeClass, useThemeTokens, type BadgeVariant } from '../../theme.js';

export function PageShell({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  const t = useThemeTokens();
  return (
    <div className={`max-w-[1840px] w-full mx-auto px-4 py-5 space-y-4 ${t.pageBg} ${className}`}>
      {children}
    </div>
  );
}

export function PageHeader({
  icon,
  title,
  subtitle,
  actions,
}: {
  icon?: ReactNode;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  const t = useThemeTokens();
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 className={`text-lg sm:text-xl font-bold uppercase tracking-wide flex items-center gap-2 ${t.heading}`}>
          {icon}
          <span>{title}</span>
        </h2>
        {subtitle && <p className={`text-xs font-mono mt-0.5 ${t.muted}`}>{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  subtext,
  tone = 'default',
  className = '',
}: {
  key?: string | number;
  label: string;
  value: ReactNode;
  subtext?: ReactNode;
  tone?: 'default' | 'emerald' | 'amber' | 'rose' | 'blue' | 'purple';
  className?: string;
}) {
  const t = useThemeTokens();
  const valueToneCls =
    tone === 'emerald'
      ? t.isDark
        ? 'text-emerald-400'
        : 'text-emerald-700'
      : tone === 'amber'
        ? t.isDark
          ? 'text-amber-400'
          : 'text-amber-700'
        : tone === 'rose'
          ? t.isDark
            ? 'text-rose-400'
            : 'text-rose-700'
          : tone === 'blue'
            ? t.isDark
              ? 'text-blue-400'
              : 'text-blue-600'
            : tone === 'purple'
              ? t.isDark
                ? 'text-purple-300'
                : 'text-purple-700'
              : t.heading;

  return (
    <div className={`${t.card} p-3.5 sm:p-4 ${className}`}>
      <div className={t.microLabel}>{label}</div>
      <div className={`text-xl sm:text-2xl font-bold font-mono tabular-nums mt-1 ${valueToneCls}`}>{value}</div>
      {subtext && <div className={`text-xs font-mono mt-1 ${t.muted}`}>{subtext}</div>}
    </div>
  );
}

export function StatusBadge({
  variant = 'slate',
  semanticClass,
  children,
  title,
  className = '',
}: {
  key?: string | number;
  variant?: BadgeVariant;
  semanticClass?: string;
  children: ReactNode;
  title?: string;
  className?: string;
}) {
  const t = useThemeTokens();
  const label = typeof children === 'string' ? children.trim() : '';
  const autoTag =
    semanticClass ??
    (label === 'Strong Buy'
      ? 'tag-strong-buy'
      : label === 'Strong Sell' || label === 'Avoid'
        ? 'tag-strong-sell'
        : label === 'Buy'
          ? 'tag-buy'
          : label === 'Hold'
            ? 'tag-hold'
            : label === 'Sell'
              ? 'tag-sell'
              : label === 'Safe' || label === 'Low Risk' || label === 'CLEAN'
                ? 'tag-safe'
                : label === 'High Risk' || label === 'Distressed' || label === 'RED FLAG'
                  ? 'tag-risk-high'
                  : label === 'Moderate' || label === 'Mod' || label === 'Caution'
                    ? 'tag-mod'
                    : getBadgeClass(variant, t.isDark));

  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] uppercase tracking-wide ${autoTag} ${className}`}
    >
      {children}
    </span>
  );
}

export function getRatingBadgeVariant(rating?: string | null): BadgeVariant {
  if (!rating) return 'slate';
  if (rating === 'Strong Buy' || rating === 'Buy') return 'emerald';
  if (rating === 'Hold') return 'amber';
  if (rating === 'Sell' || rating === 'Avoid' || rating === 'Strong Sell') return 'rose';
  return 'slate';
}

export function getSafetyBadgeVariant(safety?: string | null): BadgeVariant {
  if (safety === 'Safe') return 'emerald';
  if (safety === 'Moderate') return 'blue';
  if (safety === 'Caution') return 'amber';
  if (safety === 'High Risk') return 'rose';
  return 'slate';
}

export function getMacroBadgeVariant(stance?: string | null): BadgeVariant {
  if (!stance) return 'slate';
  if (stance.includes('Tailwind')) return 'emerald';
  if (stance.includes('Headwind')) return 'rose';
  return 'amber';
}

export function getTechBadgeVariant(signal?: string | null): BadgeVariant {
  if (!signal) return 'slate';
  const low = signal.toLowerCase();
  if (low.includes('bull') || low === 'positive') return 'emerald';
  if (low.includes('bear') || low === 'negative') return 'rose';
  return 'amber';
}
