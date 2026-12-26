import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown, ChevronRight, HelpCircle, Search } from 'lucide-react';
import { lookupGlossary } from '../../lib/metricGlossary.js';
import { useThemeTokens } from '../../theme.js';

interface InfoHintProps {
  term: string;
  customText?: string;
  size?: number;
  className?: string;
}

export function InfoHint({ term, customText, size = 11, className = '' }: InfoHintProps) {
  const t = useThemeTokens();
  const entry = lookupGlossary(term);
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number; placeAbove: boolean }>({
    top: 0,
    left: 0,
    placeAbove: false,
  });

  const text = customText || (entry ? `${entry.summary}${entry.guidance ? ` ${entry.guidance}` : ''}` : '');
  const titleText = entry?.term || term;

  useEffect(() => {
    if (!open) return;
    const update = () => {
      const el = btnRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const tipW = 268;
      const left = Math.max(12, Math.min(vw - tipW - 12, r.left + r.width / 2 - tipW / 2));
      const placeAbove = r.bottom + 120 > vh && r.top > 120;
      const top = placeAbove ? r.top - 8 : r.bottom + 8;
      setCoords({ top, left, placeAbove });
    };
    update();
    window.addEventListener('scroll', update, true);
    window.addEventListener('resize', update);
    return () => {
      window.removeEventListener('scroll', update, true);
      window.removeEventListener('resize', update);
    };
  }, [open]);

  if (!text) return null;

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        aria-label={`Explain ${titleText}`}
        title={text}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        className={`inline-flex items-center justify-center rounded-full opacity-55 hover:opacity-100 focus:opacity-100 transition-opacity align-middle shrink-0 ${className}`}
      >
        <HelpCircle size={size} />
      </button>
      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            role="tooltip"
            style={{
              position: 'fixed',
              top: coords.top,
              left: coords.left,
              width: 268,
              transform: coords.placeAbove ? 'translateY(-100%)' : 'none',
              zIndex: 90,
              pointerEvents: 'none',
            }}
            className={`rounded-[var(--r-card)] border px-3 py-2 text-[11px] leading-snug shadow-xl ${
              t.isDark
                ? 'bg-[#1a1d24] border-white/15 text-slate-100'
                : 'bg-white border-slate-300 text-slate-800'
            }`}
          >
            <div className={`font-bold text-[10px] uppercase tracking-wider mb-0.5 ${t.isDark ? 'text-blue-400' : 'text-blue-700'}`}>
              {titleText}
            </div>
            <div className={t.isDark ? 'text-slate-200' : 'text-slate-700'}>
              {customText || entry?.summary}
            </div>
            {!customText && entry?.guidance && (
              <div className={`mt-1 text-[10px] font-mono ${t.isDark ? 'text-slate-400' : 'text-slate-500'}`}>
                {entry.guidance}
              </div>
            )}
          </div>,
          document.body
        )}
    </>
  );
}

export function MetricLabel({
  label,
  term,
  customHelp,
  className = '',
}: {
  label: ReactNode;
  term: string;
  customHelp?: string;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-1 ${className}`}>
      <span>{label}</span>
      <InfoHint term={term} customText={customHelp} />
    </span>
  );
}

export function SectionCard({
  id,
  icon,
  title,
  subtitle,
  badge,
  actions,
  children,
  className = '',
  bodyClassName = 'p-4',
}: {
  id?: string;
  icon?: ReactNode;
  title: ReactNode;
  subtitle?: ReactNode;
  badge?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  const t = useThemeTokens();
  return (
    <section id={id} className={`${t.card} overflow-hidden ${className}`}>
      <div className={`px-4 py-3 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2`}>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {icon}
            <h3 className={`text-xs font-bold uppercase tracking-wider ${t.textHeading}`}>
              {title}
            </h3>
            {badge}
          </div>
          {subtitle && (
            <p className={`text-[10px] font-mono mt-0.5 ${t.textMuted}`}>{subtitle}</p>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-1.5 shrink-0">{actions}</div>}
      </div>
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

export function AuditDrawer({
  id,
  title,
  countLabel,
  defaultOpen = false,
  searchable = false,
  searchValue = '',
  onSearchChange,
  searchPlaceholder = 'Filter fields...',
  rightMeta,
  children,
  className = '',
}: {
  id?: string;
  title: ReactNode;
  countLabel?: ReactNode;
  defaultOpen?: boolean;
  searchable?: boolean;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
  searchPlaceholder?: string;
  rightMeta?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const t = useThemeTokens();
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div id={id} className={`border ${t.divider} rounded-[var(--r-card)] overflow-hidden ${className}`}>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        className={`w-full px-3.5 py-2.5 ${t.cardHeader} flex flex-wrap items-center justify-between gap-2 text-left text-[11px] font-bold uppercase tracking-wider ${t.textHeading} hover:opacity-95 transition-opacity`}
      >
        <span className="inline-flex items-center gap-1.5">
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          <span>{title}</span>
          {countLabel != null && (
            <span className={`px-1.5 py-0.5 rounded-[var(--r-badge)] text-[9px] font-mono font-semibold border ${t.isDark ? 'border-white/15 bg-white/5 text-slate-300' : 'border-slate-300 bg-slate-100 text-slate-600'}`}>
              {countLabel}
            </span>
          )}
        </span>
        {rightMeta && <span className={`text-[10px] font-mono font-normal ${t.textMuted}`}>{rightMeta}</span>}
      </button>
      {open && (
        <div
          className="p-3.5 space-y-3"
          onClick={(e) => e.stopPropagation()}
        >
          {searchable && onSearchChange && (
            <div className="relative max-w-xs">
              <Search size={12} className={`absolute left-2.5 top-1/2 -translate-y-1/2 ${t.textMuted}`} />
              <input
                type="text"
                value={searchValue}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder={searchPlaceholder}
                className={`w-full pl-7 pr-2.5 py-1 text-[11px] font-mono ${t.subCard} ${t.textPrimary} placeholder:opacity-60 border ${t.divider}`}
              />
            </div>
          )}
          {children}
        </div>
      )}
    </div>
  );
}
