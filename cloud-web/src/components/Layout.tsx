import React, { useCallback, useEffect, useRef, useState } from 'react';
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
  MoreHorizontal,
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
import CommandPalette from './CommandPalette.tsx';
import FloatingScrollButtons from './FloatingScrollButtons.tsx';

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: Activity },
  { to: '/recommendations', label: 'Screener', icon: SlidersHorizontal },
  { to: '/sectors', label: 'Sectors', icon: Layers },
  { to: '/compare', label: 'Compare', icon: GitCompare },
  { to: '/optimizer', label: 'Optimizer', icon: PieChart },
  { to: '/portfolio', label: 'Portfolio', icon: Briefcase },
];

const MOBILE_DOCK_ITEMS = [
  { to: '/', label: 'Overview', icon: Activity },
  { to: '/recommendations', label: 'Screener', icon: SlidersHorizontal },
  { to: '/sectors', label: 'Sectors', icon: Layers },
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
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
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

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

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
        setPaletteOpen(true);
        return;
      }
      if (e.key === '/' && !inEditable && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (e.key === 'Escape') {
        setMenuOpen(false);
        setMobileOpen(false);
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
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const syncedDate = syncMeta?.synced_at ? fmtColomboDate(syncMeta.synced_at) : '—';
  const priceDate = syncMeta?.latest_price_date || '—';

  return (
    <div className="min-h-screen max-w-full overflow-x-clip flex flex-col">
      <header className={`sticky top-0 z-40 max-w-full overflow-x-clip glass-header ${scrolled ? 'header-scrolled' : ''}`}>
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
            <span className="w-6 h-6 rounded-[7px] bg-[var(--accent)] flex items-center justify-center text-white">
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
                      ? 'border-[var(--accent)] text-[var(--text-primary)]'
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
                    ? 'border-[var(--accent)] text-[var(--text-primary)]'
                    : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`
              }
            >
              Methodology &amp; Glossary
            </NavLink>
          </nav>

          {/* Spotlight Search Trigger */}
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="flex-1 min-w-0 max-w-[220px] xl:max-w-[260px] ml-auto glass-input px-2.5 py-1.5 text-xs flex items-center justify-between gap-2 text-[var(--text-muted)] hover:text-[var(--text-secondary)] cursor-pointer"
            aria-label="Open Spotlight Search (Ctrl+K)"
          >
            <span className="inline-flex items-center gap-1.5 min-w-0 truncate">
              <Search size={13} className="shrink-0" />
              <span className="truncate">Search ticker...</span>
            </span>
            <kbd className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded-[5px] text-[9px] font-mono-num text-[var(--text-muted)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] shrink-0">
              Ctrl K
            </kbd>
          </button>

          <button
            type="button"
            onClick={() => setIsGlass((prev) => !prev)}
            aria-pressed={isGlass}
            aria-label={isGlass ? 'Disable Liquid Glass' : 'Enable Liquid Glass'}
            title={`Liquid Glass: ${isGlass ? 'On' : 'Off'}`}
            className={`hidden sm:inline-flex p-1.5 rounded-[var(--radius-control)] border transition-colors shrink-0 ${
              isGlass
                ? 'border-[var(--accent)]/60 bg-[var(--accent)]/12 text-[var(--accent-text)] ring-1 ring-[var(--accent)]/25'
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
            className="p-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors shrink-0"
          >
            {isDark ? <Sun size={14} /> : <Moon size={14} />}
          </button>

          <div ref={menuRef} className="hidden sm:block relative shrink-0">
            {user ? (
              <div>
                <button
                  type="button"
                  onClick={() => setMenuOpen((v) => !v)}
                  className="flex items-center gap-1.5 px-2 py-1 rounded-[var(--radius-control)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-xs"
                >
                  {profile?.avatar_url ? (
                    <img src={profile.avatar_url} alt="" className="w-5 h-5 rounded-full object-cover" />
                  ) : (
                    <span className="w-5 h-5 rounded-full bg-[var(--accent)]/18 text-[var(--accent-text)] flex items-center justify-center font-semibold text-[10px]">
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
                    <Link to="/portfolio" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Portfolio &amp; Watchlist
                    </Link>
                    <Link to="/optimizer" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Saved Scenarios
                    </Link>
                    <Link to="/compare" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)]">
                      Compare History
                    </Link>
                    <button
                      type="button"
                      onClick={() => setIsGlass((prev) => !prev)}
                      className="w-full text-left px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] flex items-center justify-between"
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
                      className="w-full text-left px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-rose-500/15 text-rose-600 dark:text-rose-400 flex items-center gap-1.5"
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
                className="px-2.5 py-1 rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-medium whitespace-nowrap transition-colors disabled:opacity-50"
              >
                Sign in
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="hidden md:inline-flex lg:hidden p-1.5 rounded-[var(--radius-control)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)]"
            aria-label="Toggle menu"
          >
            {mobileOpen ? <X size={17} /> : <Menu size={17} />}
          </button>
        </div>

        {/* Tablet & Mobile "More" Drawer */}
        {mobileOpen && (
          <div className="lg:hidden border-t border-[var(--border-subtle)] glass-popover px-3 py-2.5 space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2 px-3 py-2 rounded-[var(--radius-control)] text-sm ${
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
              className="flex items-center gap-2 px-3 py-2 rounded-[var(--radius-control)] text-sm text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            >
              <BookOpen size={15} /> Methodology &amp; Glossary
            </NavLink>
            <button
              type="button"
              onClick={() => setIsGlass((prev) => !prev)}
              className="w-full flex items-center justify-between px-3 py-2 rounded-[var(--radius-control)] text-sm text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            >
              <span className="inline-flex items-center gap-2">
                <Droplets size={15} /> Liquid Glass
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
                  className="w-full px-3 py-2 rounded-[var(--radius-control)] bg-rose-500/10 text-rose-600 dark:text-rose-400 text-sm text-left"
                >
                  Sign Out ({profile?.email || user.email})
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!isSupabaseConfigured}
                  onClick={() => void signInWithGoogle()}
                  className="w-full px-3 py-2 rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)] font-medium text-sm disabled:opacity-50"
                >
                  Continue with Google
                </button>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-3 sm:px-4 py-3 pb-24 md:pb-6 space-y-3 min-w-0">
        {!isSupabaseConfigured && (
          <div className="rounded-[var(--radius-control)] border border-amber-500/35 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-800 dark:text-amber-300">
            Configure VITE_SUPABASE_URL &amp; VITE_SUPABASE_ANON_KEY to load live data.
          </div>
        )}
        {children}
      </main>

      <footer className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] mt-6 pb-20 md:pb-0">
        <div className="max-w-[1440px] mx-auto px-3 sm:px-4 py-3 space-y-2">
          <div className="rounded-[var(--radius-control)] border border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300 px-3 py-1.5 text-[11px] flex items-start gap-2">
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

      {/* iOS Native Floating Bottom Tab Bar (< md) */}
      <nav
        aria-label="Mobile Navigation"
        className="fixed bottom-3 inset-x-3 z-40 md:hidden mobile-dock px-1.5 py-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))]"
      >
        <div className="grid grid-cols-5 gap-0.5">
          {MOBILE_DOCK_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-0.5 py-1.5 rounded-[14px] text-[10px] font-medium transition-colors ${
                  isActive
                    ? 'text-[var(--accent-text)] bg-[var(--accent)]/12'
                    : 'text-[var(--text-secondary)]'
                }`
              }
            >
              <Icon size={17} />
              <span className="truncate max-w-full">{label}</span>
            </NavLink>
          ))}
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className={`flex flex-col items-center justify-center gap-0.5 py-1.5 rounded-[14px] text-[10px] font-medium transition-colors ${
              mobileOpen ? 'text-[var(--accent-text)] bg-[var(--accent)]/12' : 'text-[var(--text-secondary)]'
            }`}
          >
            <MoreHorizontal size={17} />
            <span>More</span>
          </button>
        </div>
      </nav>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        companies={companies}
        isDark={isDark}
        isGlass={isGlass}
        onToggleTheme={() => setIsDark((prev) => !prev)}
        onToggleGlass={() => setIsGlass((prev) => !prev)}
      />

      <FloatingScrollButtons />
    </div>
  );
}
