import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Award,
  BookOpen,
  Briefcase,
  Building2,
  CornerDownLeft,
  Cpu,
  Database,
  Download,
  Droplets,
  Layers,
  LayoutDashboard,
  Monitor,
  Moon,
  Palette,
  Search,
  Sun,
  Tags,
} from 'lucide-react';
import { useAppearance } from '../lib/appearance.js';

export type LocalNavTab =
  | 'dashboard'
  | 'explorer'
  | 'recommendations'
  | 'coverage'
  | 'downloader'
  | 'label_review'
  | 'portfolio'
  | 'optimizer'
  | 'backtest'
  | 'system'
  | 'methodology';

interface CompanyLite {
  symbol: string;
  name: string;
  sector?: string | null;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onNavigateTab: (tab: LocalNavTab) => void;
  onSelectSymbol: (symbol: string) => void;
}

interface PaletteItem {
  id: string;
  label: string;
  sublabel?: string;
  badge?: string;
  group: 'Companies' | 'Navigation' | 'Appearance';
  icon: React.ComponentType<{ size?: number; className?: string }>;
  onSelect: () => void;
}

export default function CommandPalette({
  open,
  onClose,
  onNavigateTab,
  onSelectSymbol,
}: CommandPaletteProps) {
  const { uiTheme, setUiTheme, colorMode, setColorMode, liquidGlass, toggleLiquidGlass } = useAppearance();
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const [companies, setCompanies] = useState<CompanyLite[]>([]);
  const fetchedRef = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActiveIndex(0);
    window.setTimeout(() => inputRef.current?.focus(), 0);
    if (!fetchedRef.current) {
      fetchedRef.current = true;
      void fetch('/api/companies')
        .then((r) => (r.ok ? r.json() : []))
        .then((data) => {
          const list = Array.isArray(data) ? data : data?.companies || data?.items || [];
          setCompanies(
            list
              .filter((c: any) => c && c.symbol)
              .map((c: any) => ({ symbol: String(c.symbol), name: String(c.name || ''), sector: c.sector || '' })),
          );
        })
        .catch(() => {
          fetchedRef.current = false;
        });
    }
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const q = query.trim().toLowerCase();

    const navCommands: PaletteItem[] = [
      { id: 'nav-dashboard', label: 'Dashboard', sublabel: 'Market overview & KPIs', group: 'Navigation', icon: LayoutDashboard, onSelect: () => onNavigateTab('dashboard') },
      { id: 'nav-explorer', label: 'Explorer', sublabel: 'Company financials, ratios & charts', group: 'Navigation', icon: Building2, onSelect: () => onNavigateTab('explorer') },
      { id: 'nav-recommendations', label: 'Recommendations', sublabel: 'Ranked screener & playbooks', group: 'Navigation', icon: Award, onSelect: () => onNavigateTab('recommendations') },
      { id: 'nav-coverage', label: 'Data Coverage', sublabel: 'AI recovery, keys & quality audit', group: 'Navigation', icon: Database, onSelect: () => onNavigateTab('coverage') },
      { id: 'nav-downloader', label: 'Downloader', sublabel: 'PDF library & batch ingestion', group: 'Navigation', icon: Download, onSelect: () => onNavigateTab('downloader') },
      { id: 'nav-fix', label: 'Fix Rows', sublabel: 'Guided label review queue', group: 'Navigation', icon: Tags, onSelect: () => onNavigateTab('label_review') },
      { id: 'nav-portfolio', label: 'Portfolio', sublabel: 'Holdings & watchlist', group: 'Navigation', icon: Briefcase, onSelect: () => onNavigateTab('portfolio') },
      { id: 'nav-optimizer', label: 'Optimizer', sublabel: 'Portfolio optimization & macro tilts', group: 'Navigation', icon: Layers, onSelect: () => onNavigateTab('optimizer') },
      { id: 'nav-backtest', label: 'Backtest', sublabel: 'Historical strategy testing', group: 'Navigation', icon: Activity, onSelect: () => onNavigateTab('backtest') },
      { id: 'nav-system', label: 'System', sublabel: 'Sync, logs & runtime diagnostics', group: 'Navigation', icon: Cpu, onSelect: () => onNavigateTab('system') },
      { id: 'nav-methodology', label: 'Methodology', sublabel: 'Scoring logic & sync architecture', group: 'Navigation', icon: BookOpen, onSelect: () => onNavigateTab('methodology') },
    ];

    const appearanceCommands: PaletteItem[] = [
      { id: 'theme-pro', label: 'Theme: Studio', sublabel: 'Squircle & institutional hierarchy', badge: uiTheme === 'pro' ? 'Active' : undefined, group: 'Appearance', icon: Palette, onSelect: () => setUiTheme('pro') },
      { id: 'theme-classic', label: 'Theme: Classic', sublabel: 'Original local CSE palette', badge: uiTheme === 'classic' ? 'Active' : undefined, group: 'Appearance', icon: Palette, onSelect: () => setUiTheme('classic') },
      { id: 'mode-system', label: 'Color Mode: System (Auto)', sublabel: 'Follow OS light/dark setting', badge: colorMode === 'system' ? 'Active' : undefined, group: 'Appearance', icon: Monitor, onSelect: () => setColorMode('system') },
      { id: 'mode-light', label: 'Color Mode: Light', sublabel: 'Switch to light appearance', badge: colorMode === 'light' ? 'Active' : undefined, group: 'Appearance', icon: Sun, onSelect: () => setColorMode('light') },
      { id: 'mode-dark', label: 'Color Mode: Dark', sublabel: 'Switch to dark appearance', badge: colorMode === 'dark' ? 'Active' : undefined, group: 'Appearance', icon: Moon, onSelect: () => setColorMode('dark') },
      { id: 'pref-glass', label: 'Toggle Liquid Glass', sublabel: liquidGlass ? 'Currently On — disable frosted surfaces' : 'Currently Off — enable frosted surfaces', badge: liquidGlass ? 'On' : 'Off', group: 'Appearance', icon: Droplets, onSelect: toggleLiquidGlass },
    ];

    const matchedCompanies = companies
      .map((c) => {
        if (!q) return { c, rank: 0 };
        const s = c.symbol.toLowerCase();
        const n = c.name.toLowerCase();
        let rank = 99;
        if (s.startsWith(q)) rank = 0;
        else if (s.includes(q)) rank = 1;
        else if (n.split(/\s+/).some((w) => w.startsWith(q))) rank = 2;
        else if (n.includes(q)) rank = 3;
        return { c, rank };
      })
      .filter((x) => x.rank < 99)
      .sort((a, b) => a.rank - b.rank || a.c.symbol.localeCompare(b.c.symbol))
      .slice(0, q ? 8 : 5)
      .map(
        ({ c }): PaletteItem => ({
          id: `sym-${c.symbol}`,
          label: c.symbol,
          sublabel: c.name,
          badge: c.sector || undefined,
          group: 'Companies',
          icon: Search,
          onSelect: () => onSelectSymbol(c.symbol),
        }),
      );

    const matchedNav = q
      ? navCommands.filter((it) => it.label.toLowerCase().includes(q) || (it.sublabel || '').toLowerCase().includes(q))
      : navCommands;

    const matchedPref = q
      ? appearanceCommands.filter((it) => it.label.toLowerCase().includes(q) || (it.sublabel || '').toLowerCase().includes(q))
      : appearanceCommands;

    return [...matchedCompanies, ...matchedNav, ...matchedPref];
  }, [companies, query, uiTheme, colorMode, liquidGlass, onNavigateTab, onSelectSymbol, setUiTheme, setColorMode, toggleLiquidGlass]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (items.length ? (prev + 1) % items.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (items.length ? (prev - 1 + items.length) % items.length : 0));
    } else if (e.key === 'Enter' && items[activeIndex]) {
      e.preventDefault();
      items[activeIndex].onSelect();
      onClose();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
    }
  };

  let lastGroup = '';

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-3 bg-black/35 dark:bg-black/55 backdrop-blur-sm"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label="Spotlight Search"
    >
      <div className="w-full max-w-xl glass-popover overflow-hidden flex flex-col max-h-[72vh]">
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-[var(--border-subtle)]">
          <Search size={16} className="text-[var(--text-muted)] shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Search CSE tickers, pages, or appearance commands..."
            className="flex-1 bg-transparent outline-none text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] min-w-0"
          />
          <kbd className="px-1.5 py-0.5 rounded-[var(--radius-chip)] text-[10px] font-mono-num text-[var(--text-muted)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] shrink-0">
            Esc
          </kbd>
        </div>

        <div className="overflow-y-auto py-1.5">
          {items.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-[var(--text-muted)]">
              No matching tickers or commands.
            </div>
          ) : (
            items.map((item, idx) => {
              const Icon = item.icon;
              const showHeader = item.group !== lastGroup;
              lastGroup = item.group;
              const active = idx === activeIndex;
              return (
                <React.Fragment key={item.id}>
                  {showHeader && (
                    <div className="px-4 pt-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      {item.group}
                    </div>
                  )}
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => {
                      item.onSelect();
                      onClose();
                    }}
                    className={`w-full px-4 py-2 text-left flex items-center justify-between gap-3 transition-colors ${
                      active ? 'bg-[var(--accent)]/12 text-[var(--text-primary)]' : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <Icon size={14} className={active ? 'text-[var(--accent-text)] shrink-0' : 'text-[var(--text-muted)] shrink-0'} />
                      <div className="min-w-0">
                        <div className={`text-xs truncate ${item.group === 'Companies' ? 'font-mono-num font-semibold text-[var(--text-primary)]' : 'font-medium text-[var(--text-primary)]'}`}>
                          {item.label}
                        </div>
                        {item.sublabel && (
                          <div className="text-[11px] text-[var(--text-muted)] truncate">{item.sublabel}</div>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {item.badge && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-muted)] max-w-[140px] truncate">
                          {item.badge}
                        </span>
                      )}
                      {active && <CornerDownLeft size={12} className="text-[var(--accent-text)]" />}
                    </div>
                  </button>
                </React.Fragment>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
