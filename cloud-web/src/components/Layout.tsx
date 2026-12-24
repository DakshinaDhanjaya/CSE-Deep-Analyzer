import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Briefcase,
  ChevronLeft,
  Droplets,
  GitCompare,
  Layers,
  LogOut,
  Menu,
  Moon,
  PieChart,
  Search,
  SlidersHorizontal,
  Sparkles,
  Sun,
  X,
} from 'lucide-react';
import type { Company, SyncMetadata } from '../types.ts';
import { useAuth } from '../lib/auth.tsx';
import { fetchCompanies, fetchSyncMetadata } from '../lib/data.ts';
import { fmtColomboDate } from '../lib/format.ts';
import { isSupabaseConfigured } from '../lib/supabase.ts';
import FloatingScrollButtons from './FloatingScrollButtons.tsx';

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: Activity },
  { to: '/recommendations', label: 'Screener', icon: SlidersHorizontal },
  { to: '/sectors', label: 'Sectors', icon: Layers },
  { to: '/compare', label: 'Compare', icon: GitCompare },
  { to: '/optimizer', label: 'Optimizer', icon: PieChart },
  { to: '/portfolio', label: 'Portfolio', icon: Briefcase },
];

const THEME_KEY = 'cse-theme';
const LIQUID_GLASS_KEY = 'cse_liquid_glass';

export default function Layout({ children }: { children: React.ReactNode }) {
  const { user, profile, signInWithGoogle, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [syncMeta, setSyncMeta] = useState<SyncMetadata | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [searchQ, setSearchQ] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const searchRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const [isDark, setIsDark] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(THEME_KEY) !== 'light';
    } catch {
      return true;
    }
  });
  const [isGlass, setIsGlass] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(LIQUID_GLASS_KEY) === 'true';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', isDark);
    root.style.colorScheme = isDark ? 'dark' : 'light';
    try {
      window.localStorage.setItem(THEME_KEY, isDark ? 'dark' : 'light');
    } catch {
      // ignore storage errors
    }
  }, [isDark]);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('liquid-glass', isGlass);
    root.setAttribute('data-glass', isGlass ? 'on' : 'off');
    try {
      window.localStorage.setItem(LIQUID_GLASS_KEY, String(isGlass));
    } catch {
      // ignore storage errors
    }
  }, [isGlass]);

  const isHome = location.pathname === '/';
  const historyIdx =
    typeof window !== 'undefined' && typeof window.history.state?.idx === 'number'
      ? window.history.state.idx
      : 0;
  const canGoBack = historyIdx > 0 || !isHome;

  const handleGoBack = useCallback(() => {
    if (historyIdx > 0) {
      navigate(-1);
    } else if (!isHome) {
      navigate('/');
    }
  }, [navigate, historyIdx, isHome]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key === 'ArrowLeft') {
        e.preventDefault();
        handleGoBack();
        return;
      }
      const target = e.target as HTMLElement | null;
      const inEditable =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchInputRef.current?.focus();
        setSearchOpen(true);
        return;
      }
      if (e.key === '/' && !inEditable && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        searchInputRef.current?.focus();
        setSearchOpen(true);
        return;
      }
      if (e.key === 'Escape') {
        setSearchOpen(false);
        setMenuOpen(false);
        searchInputRef.current?.blur();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleGoBack]);

  useEffect(() => {
    void fetchSyncMetadata().then(setSyncMeta);
    void fetchCompanies().then(setCompanies);
  }, []);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const matches = useMemo(() => {
    const q = searchQ.trim().toLowerCase();
    if (!q) return [];
    return companies
      .map((c) => {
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
      .slice(0, 8)
      .map((x) => x.c);
  }, [companies, searchQ]);

  const syncedDate = syncMeta?.synced_at ? fmtColomboDate(syncMeta.synced_at) : '—';
  const priceDate = syncMeta?.latest_price_date || '—';

  return (
    <div className="min-h-screen max-w-full overflow-x-clip flex flex-col">
      <header className="sticky top-0 z-40 max-w-full overflow-x-clip glass-header">
        <div className="max-w-[1440px] mx-auto px-3 sm:px-4 h-12 flex items-center gap-2 sm:gap-3 min-w-0">
          <button
            type="button"
            onClick={handleGoBack}
            disabled={!canGoBack}
            aria-disabled={!canGoBack}
            aria-label="Go back (Alt+Left)"
            title={canGoBack ? 'Go back (Alt+Left)' : 'Back'}
            className={`inline-flex items-center justify-center shrink-0 w-8 h-8 sm:w-auto sm:px-2.5 sm:gap-1 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-xs font-medium text-[var(--text-secondary)] transition-colors ${
              canGoBack
                ? 'hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer'
                : 'opacity-35 cursor-default'
            }`}
          >
            <ChevronLeft size={14} className="shrink-0" />
            <span className="hidden sm:inline whitespace-nowrap">Back</span>
          </button>

          <Link to="/" className="flex items-center gap-2 shrink-0 font-semibold tracking-tight text-sm text-[var(--text-primary)]">
            <span className="w-6 h-6 rounded-md bg-[#2962FF] flex items-center justify-center text-white">
              <BarChart3 size={14} />
            </span>
            <span className="hidden sm:inline whitespace-nowrap">CSE Deep Analyzer</span>
            <span className="sm:hidden">CSE</span>
          </Link>

          <nav className="hidden lg:flex items-center h-full ml-1 xl:ml-3 gap-0.5 shrink-0">
            {NAV_ITEMS.map(({ to, label }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `h-full inline-flex items-center px-2.5 text-xs font-medium whitespace-nowrap border-b-2 transition-colors ${
                    isActive
                      ? 'border-[#1D4ED8] dark:border-[#2962FF] text-[var(--text-primary)]'
                      : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
            <NavLink
              to="/methodology"
              className={({ isActive }) =>
                `hidden xl:inline-flex shrink-0 h-full items-center px-2.5 text-xs font-medium whitespace-nowrap border-b-2 transition-colors ${
                  isActive
                    ? 'border-[#1D4ED8] dark:border-[#2962FF] text-[var(--text-primary)]'
                    : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`
              }
            >
              Methodology &amp; Glossary
            </NavLink>
          </nav>

          {/* Command Search */}
          <div ref={searchRef} className="relative flex-1 min-w-0 max-w-[240px] xl:max-w-[280px] ml-auto">
            <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] pointer-events-none" />
            <input
              ref={searchInputRef}
              type="text"
              value={searchQ}
              onFocus={() => setSearchOpen(true)}
              onChange={(e) => {
                setSearchQ(e.target.value);
                setSearchOpen(true);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && matches[0]) {
                  navigate(`/company/${encodeURIComponent(matches[0].symbol)}`);
                  setSearchQ('');
                  setSearchOpen(false);
                } else if (e.key === 'Escape') {
                  setSearchOpen(false);
                }
              }}
              placeholder="Search ticker..."
              className="w-full glass-input pl-7 pr-12 py-1 text-xs"
            />
            <kbd className="hidden sm:inline-flex items-center absolute right-1.5 top-1/2 -translate-y-1/2 px-1.5 py-0.5 rounded text-[9px] font-mono text-[var(--text-muted)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] pointer-events-none">
              Ctrl K
            </kbd>
            {searchOpen && matches.length > 0 && (
              <div className="fixed left-3 right-3 top-[52px] w-auto max-w-none max-h-[55vh] overflow-y-auto overscroll-contain sm:absolute sm:left-auto sm:right-0 sm:top-full sm:mt-1.5 sm:w-80 md:w-96 sm:max-h-96 glass-popover z-50">
                {matches.map((c) => (
                  <button
                    key={c.symbol}
                    type="button"
                    onClick={() => {
                      navigate(`/company/${encodeURIComponent(c.symbol)}`);
                      setSearchQ('');
                      setSearchOpen(false);
                    }}
                    className="w-full px-3 py-2 text-left hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 border-b border-[var(--border-subtle)] last:border-0"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-mono-num font-semibold text-[var(--text-primary)] truncate">{c.symbol}</div>
                      <div className="text-[11px] text-[var(--text-secondary)] truncate">{c.name}</div>
                    </div>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] shrink-0 max-w-[110px] truncate">
                      {c.sector}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => setIsGlass((prev) => !prev)}
            aria-pressed={isGlass}
            aria-label={isGlass ? 'Disable Liquid Glass' : 'Enable Liquid Glass'}
            title={`Liquid Glass: ${isGlass ? 'On' : 'Off'}`}
            className={`hidden sm:inline-flex p-1.5 rounded-md border transition-colors shrink-0 ${
              isGlass
                ? 'border-[#1D4ED8]/60 dark:border-[#2962FF]/70 bg-[#2962FF]/15 text-[var(--accent-text)] ring-1 ring-[#2962FF]/30'
                : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
            }`}
          >
            <Droplets className="w-4 h-4" strokeWidth={1.6} />
          </button>

          <button
            type="button"
            onClick={() => setIsDark((prev) => !prev)}
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            className="p-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors shrink-0"
          >
            {isDark ? <Sun size={14} /> : <Moon size={14} />}
          </button>

          <div ref={menuRef} className="hidden sm:block relative shrink-0">
            {user ? (
              <div>
                <button
                  type="button"
                  onClick={() => setMenuOpen((v) => !v)}
                  className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-xs"
                >
                  {profile?.avatar_url ? (
                    <img src={profile.avatar_url} alt="" className="w-5 h-5 rounded-full object-cover" />
                  ) : (
                    <span className="w-5 h-5 rounded-full bg-[#2962FF]/20 text-[var(--accent-text)] flex items-center justify-center font-semibold text-[10px]">
                      {(profile?.display_name || user.email || 'U')[0].toUpperCase()}
                    </span>
                  )}
                  <span className="max-w-[90px] truncate text-[var(--text-primary)]">
                    {profile?.display_name?.split(' ')[0] || 'Account'}
                  </span>
                </button>
                {menuOpen && (
                  <div className="absolute right-0 mt-1.5 w-56 glass-popover p-1.5 z-50 text-xs space-y-0.5">
                    <div className="px-2 py-1.5 border-b border-[var(--border-subtle)] mb-1">
                      <div className="font-semibold text-[var(--text-primary)] truncate">{profile?.display_name || 'Google User'}</div>
                      <div className="text-[11px] text-[var(--text-muted)] truncate">{profile?.email || user.email}</div>
                    </div>
                    <Link to="/portfolio" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Portfolio &amp; Watchlist
                    </Link>
                    <Link to="/optimizer" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Saved Scenarios
                    </Link>
                    <Link to="/compare" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Compare History
                    </Link>
                    <button
                      type="button"
                      onClick={() => setIsGlass((prev) => !prev)}
                      className="w-full text-left px-2 py-1.5 rounded hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] flex items-center justify-between"
                    >
                      <span className="inline-flex items-center gap-1.5">
                        <Sparkles size={12} /> Liquid Glass
                      </span>
                      <span className="text-[10px] font-mono-num uppercase">{isGlass ? 'On' : 'Off'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        void signOut();
                      }}
                      className="w-full text-left px-2 py-1.5 rounded hover:bg-rose-500/15 text-rose-600 dark:text-rose-400 flex items-center gap-1.5"
                    >
                      <LogOut size={12} /> Sign Out
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <button
                type="button"
                disabled={!isSupabaseConfigured}
                onClick={() => void signInWithGoogle()}
                className="px-2.5 py-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-medium whitespace-nowrap transition-colors disabled:opacity-50"
              >
                Sign in
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="lg:hidden p-1.5 rounded-md hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
            aria-label="Toggle menu"
          >
            {mobileOpen ? <X size={17} /> : <Menu size={17} />}
          </button>
        </div>

        {mobileOpen && (
          <div className="lg:hidden border-t border-[var(--border-subtle)] glass-popover px-3 py-2.5 space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2 px-3 py-2 rounded-md text-sm ${
                    isActive
                      ? 'bg-[var(--bg-hover)] text-[var(--text-primary)] font-medium'
                      : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                  }`
                }
              >
                <Icon size={15} /> {label}
              </NavLink>
            ))}
            <NavLink
              to="/methodology"
              onClick={() => setMobileOpen(false)}
              className="flex items-center gap-2 px-3 py-2 rounded-md text-sm text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            >
              <BookOpen size={15} /> Methodology &amp; Glossary
            </NavLink>
            <button
              type="button"
              onClick={() => setIsGlass((prev) => !prev)}
              className="w-full flex items-center justify-between px-3 py-2 rounded-md text-sm text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            >
              <span className="inline-flex items-center gap-2">
                <Sparkles size={15} /> Liquid Glass
              </span>
              <span className="text-xs font-mono-num uppercase">{isGlass ? 'On' : 'Off'}</span>
            </button>
            <div className="pt-2 border-t border-[var(--border-subtle)]">
              {user ? (
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    void signOut();
                  }}
                  className="w-full px-3 py-2 rounded-md bg-rose-500/10 text-rose-600 dark:text-rose-400 text-sm text-left"
                >
                  Sign Out ({profile?.email || user.email})
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!isSupabaseConfigured}
                  onClick={() => void signInWithGoogle()}
                  className="w-full px-3 py-2 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)] font-medium text-sm disabled:opacity-50"
                >
                  Continue with Google
                </button>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-3 sm:px-4 py-3 space-y-3 min-w-0">
        {!isSupabaseConfigured && (
          <div className="rounded-md border border-amber-500/35 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-800 dark:text-amber-300">
            Configure VITE_SUPABASE_URL &amp; VITE_SUPABASE_ANON_KEY to load live data.
          </div>
        )}
        {children}
      </main>

      <footer className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] mt-6">
        <div className="max-w-[1440px] mx-auto px-3 sm:px-4 py-3 space-y-2">
          <div className="rounded-md border border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300 px-3 py-1.5 text-[11px] flex items-start gap-2">
            <AlertTriangle size={13} className="shrink-0 mt-0.5" />
            <span>
              Educational research tool only — not licensed investment advice. Data is synced periodically from local verified CSE filings and may be delayed.
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
            <span className="font-mono-num">
              CSE Deep Analyzer · Synced {syncedDate} · Prices {priceDate}
            </span>
            <Link to="/methodology" className="hover:text-[var(--text-primary)] flex items-center gap-1">
              <BookOpen size={12} /> Methodology, Glossary &amp; Disclaimer
            </Link>
          </div>
        </div>
      </footer>

      <FloatingScrollButtons />
    </div>
  );
}
