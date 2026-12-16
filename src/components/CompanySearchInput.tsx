import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';
import { useThemeTokens } from '../theme.js';
import { cn } from '../lib/utils.js';

export interface CompanyDirectoryItem {
  symbol: string;
  name: string;
  sector: string;
}

let _cachedCompanies: CompanyDirectoryItem[] | null = null;
let _inflightCompanies: Promise<CompanyDirectoryItem[]> | null = null;

export async function getCachedCompanies(): Promise<CompanyDirectoryItem[]> {
  if (_cachedCompanies) return _cachedCompanies;
  if (_inflightCompanies) return _inflightCompanies;
  _inflightCompanies = fetch('/api/companies')
    .then(async (res) => {
      if (!res.ok) return [];
      const data = await res.json();
      const list: CompanyDirectoryItem[] = Array.isArray(data)
        ? data
            .filter((item) => item && typeof item.symbol === 'string')
            .map((item) => ({
              symbol: String(item.symbol).toUpperCase(),
              name: String(item.name || item.symbol),
              sector: String(item.sector || 'Unknown'),
            }))
        : [];
      _cachedCompanies = list;
      return list;
    })
    .catch(() => [])
    .finally(() => {
      _inflightCompanies = null;
    });
  return _inflightCompanies;
}

function rankCompanies(items: CompanyDirectoryItem[], rawQuery: string, limit = 10): CompanyDirectoryItem[] {
  const q = rawQuery.trim().toLowerCase();
  if (!q) return [];

  const scored: Array<{ item: CompanyDirectoryItem; rank: number }> = [];
  for (const item of items) {
    const sym = item.symbol.toLowerCase();
    const stem = sym.replace(/\.(n|x)0000$/, '');
    const name = item.name.toLowerCase();
    let rank: number | null = null;

    if (sym.startsWith(q) || stem.startsWith(q)) {
      rank = 0;
    } else if (sym.includes(q)) {
      rank = 1;
    } else {
      const words = name.split(/[\s\-&/().]+/);
      if (words.some((w) => w.startsWith(q))) {
        rank = 2;
      } else if (name.includes(q)) {
        rank = 3;
      }
    }

    if (rank !== null) {
      scored.push({ item, rank });
    }
  }

  scored.sort((a, b) => {
    if (a.rank !== b.rank) return a.rank - b.rank;
    const aN = a.item.symbol.endsWith('.N0000') ? 0 : 1;
    const bN = b.item.symbol.endsWith('.N0000') ? 0 : 1;
    if (aN !== bN) return aN - bN;
    return a.item.symbol.localeCompare(b.item.symbol);
  });

  return scored.slice(0, limit).map((s) => s.item);
}

export interface CompanySearchInputProps {
  mode: 'select' | 'filter';
  value: string;
  onChange: (value: string) => void;
  onSelect?: (symbol: string, company?: CompanyDirectoryItem) => void;
  onSubmit?: (value: string) => void;
  companies?: CompanyDirectoryItem[];
  placeholder?: string;
  className?: string;
  inputClassName?: string;
  dropdownClassName?: string;
  required?: boolean;
  showIcon?: boolean;
  uppercase?: boolean;
  ariaLabel?: string;
}

export default function CompanySearchInput({
  mode,
  value,
  onChange,
  onSelect,
  onSubmit,
  companies: propCompanies,
  placeholder = 'Search symbol or company...',
  className,
  inputClassName,
  dropdownClassName,
  required = false,
  showIcon = true,
  uppercase = false,
  ariaLabel,
}: CompanySearchInputProps) {
  const t = useThemeTokens();
  const [directory, setDirectory] = useState<CompanyDirectoryItem[]>(propCompanies ?? _cachedCompanies ?? []);
  const [open, setOpen] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (propCompanies && propCompanies.length > 0) {
      setDirectory(propCompanies);
      return;
    }
    let mounted = true;
    getCachedCompanies().then((list) => {
      if (mounted && list.length > 0) setDirectory(list);
    });
    return () => {
      mounted = false;
    };
  }, [propCompanies]);

  useEffect(() => {
    const onDocMouseDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocMouseDown);
    return () => document.removeEventListener('mousedown', onDocMouseDown);
  }, []);

  const matches = useMemo(() => rankCompanies(directory, value, 10), [directory, value]);

  useEffect(() => {
    setHighlightIdx(0);
  }, [value]);

  const exactSelected = useMemo(() => {
    const clean = value.trim().toUpperCase();
    return Boolean(clean && directory.some((c) => c.symbol === clean));
  }, [directory, value]);

  const showDropdown = open && value.trim().length > 0 && matches.length > 0 && !(mode === 'select' && exactSelected && matches.length === 1 && matches[0].symbol === value.trim().toUpperCase());

  const handleChoose = (item: CompanyDirectoryItem) => {
    onChange(item.symbol);
    setOpen(false);
    onSelect?.(item.symbol, item);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      if (showDropdown) {
        e.preventDefault();
        setHighlightIdx((i) => (i + 1) % matches.length);
      }
    } else if (e.key === 'ArrowUp') {
      if (showDropdown) {
        e.preventDefault();
        setHighlightIdx((i) => (i - 1 + matches.length) % matches.length);
      }
    } else if (e.key === 'Escape') {
      setOpen(false);
    } else if (e.key === 'Enter') {
      if (showDropdown && matches[highlightIdx]) {
        e.preventDefault();
        handleChoose(matches[highlightIdx]);
      } else if (onSubmit) {
        onSubmit(value);
        setOpen(false);
      } else if (mode === 'select' && onSelect && value.trim()) {
        onSelect(value.trim().toUpperCase());
        setOpen(false);
      }
    }
  };

  return (
    <div ref={rootRef} className={cn('relative', className)}>
      <div className="relative flex items-center w-full">
        {showIcon && (
          <Search
            size={14}
            className={cn('pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2', t.textMuted)}
          />
        )}
        <input
          type="text"
          required={required}
          value={value}
          aria-label={ariaLabel || placeholder}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            const next = uppercase ? e.target.value.toUpperCase() : e.target.value;
            onChange(next);
            setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className={cn(
            'w-full font-mono text-xs outline-none',
            showIcon ? 'pl-8' : 'pl-2.5',
            value ? 'pr-7' : 'pr-2.5',
            inputClassName
          )}
        />
        {value && (
          <button
            type="button"
            tabIndex={-1}
            aria-label="Clear search"
            onClick={() => {
              onChange('');
              setOpen(false);
            }}
            className={cn(
              'absolute right-2 top-1/2 -translate-y-1/2 p-0.5 rounded transition-colors',
              t.textMuted,
              t.isDark ? 'hover:text-slate-200' : 'hover:text-slate-800'
            )}
          >
            <X size={12} />
          </button>
        )}
      </div>

      {showDropdown && (
        <div
          className={cn(
            'absolute left-0 top-full z-50 mt-1.5 w-full min-w-[280px] max-h-72 overflow-y-auto rounded-xl border shadow-2xl divide-y',
            t.isDark
              ? 'bg-[#0f172a]/95 backdrop-blur-xl border-white/15 divide-slate-800/80'
              : 'bg-white/95 backdrop-blur-xl border-slate-200 divide-slate-100',
            dropdownClassName
          )}
        >
          {matches.map((item, idx) => {
            const active = idx === highlightIdx;
            return (
              <button
                key={item.symbol}
                type="button"
                onMouseEnter={() => setHighlightIdx(idx)}
                onMouseDown={(e) => {
                  e.preventDefault();
                  handleChoose(item);
                }}
                className={cn(
                  'w-full text-left px-3 py-2 transition-colors flex items-center justify-between gap-2',
                  active
                    ? t.isDark
                      ? 'bg-blue-500/20'
                      : 'bg-blue-50'
                    : t.isDark
                      ? 'hover:bg-slate-800/70'
                      : 'hover:bg-slate-50'
                )}
              >
                <div className="min-w-0 flex items-center gap-2">
                  <span
                    className={cn(
                      'font-mono font-bold text-xs shrink-0',
                      t.isDark ? 'text-blue-400' : 'text-blue-600'
                    )}
                  >
                    {item.symbol}
                  </span>
                  <span
                    className={cn(
                      'text-[11px] uppercase truncate',
                      t.isDark ? 'text-slate-200' : 'text-slate-700'
                    )}
                  >
                    {item.name}
                  </span>
                </div>
                <span
                  className={cn(
                    'text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border shrink-0',
                    t.isDark
                      ? 'bg-slate-900/80 border-slate-700/80 text-slate-400'
                      : 'bg-slate-100 border-slate-200 text-slate-600'
                  )}
                >
                  {item.sector}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
