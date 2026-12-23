import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { fmtColomboDate } from '../lib/format';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Briefcase,
  ChevronLeft,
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
import { isSupabaseConfigured } from '../lib/supabase.ts';
import FloatingScrollButtons from './FloatingScrollButtons.tsx';

const NAV_ITEMS = [
  { to: '/', label: 'Home', icon: Activity },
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

  const [isDark, setIsDark] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(THEME_KEY) !== 'light';
    } catch {
      return true;
    }
  });
  const [isGlass, setIsGlass] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(LIQUID_GLASS_KEY) !== 'false';
    } catch {
      return true;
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

  const handleGoBack = useCallback(() => {
    if (window.history.length > 1) {
      navigate(-1);
    } else if (location.pathname !== '/') {
      navigate('/');
    }
  }, [navigate, location.pathname]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key === 'ArrowLeft') {
        e.preventDefault();
        handleGoBack();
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
        <div className="max-w-7xl mx-auto px-3 sm:px-5 h-14 flex items-center gap-2 sm:gap-3 min-w-0">
          <button
            type="button"
            onClick={handleGoBack}
            aria-label="Go back (Alt+Left)"
            title="Go back (Alt+Left)"
            className={`relative inline-flex items-center gap-0.5 rounded-full px-2.5 sm:px-3 py-1.5 text-xs font-medium shrink-0 border transition-all duration-200 active:scale-[0.96] ${
              isGlass
                ? isDark
                  ? 'bg-white/[0.08] hover:bg-white/[0.14] border-white/15 text-slate-100 backdrop-blur-xl'
                  : 'bg-white/75 hover:bg-white/95 border-slate-300/80 text-slate-800 backdrop-blur-xl'
                : isDark
                  ? 'bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-100'
                  : 'bg-slate-100 hover:bg-slate-200 border-slate-300 text-slate-800'
            }`}
          >
            <ChevronLeft size={14} className="-ml-0.5" />
            <span className="hidden sm:inline">Back</span>
          </button>

          <Link to="/" className="flex items-center gap-2 shrink-0 font-bold tracking-tight text-sm sm:text-base text-white">
            <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-blue-500 to-cyan-400 flex items-center justify-center shadow-lg">
              <BarChart3 size={15} className="text-slate-950" />
            </span>
            <span className="hidden sm:inline">CSE Deep Analyzer</span>
            <span className="sm:hidden">CSE</span>
          </Link>

          <nav className="hidden lg:flex items-center gap-0.5 xl:gap-1 ml-1 xl:ml-2 shrink-0">
            {NAV_ITEMS.map(({ to, label }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `px-2 xl:px-2.5 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
                    isActive
                      ? 'bg-blue-100 text-blue-800 border border-blue-300 dark:bg-blue-500/20 dark:text-sky-300 dark:border-sky-400/30'
                      : 'text-slate-700 hover:text-slate-900 hover:bg-slate-200/70 dark:text-slate-300 dark:hover:text-white dark:hover:bg-white/5 border border-transparent'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
            <NavLink
              to="/methodology"
              className={({ isActive }) =>
                `hidden xl:inline-flex shrink-0 px-2 xl:px-2.5 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors items-center gap-1 ${
                  isActive
                    ? 'bg-blue-100 text-blue-800 border border-blue-300 dark:bg-blue-500/20 dark:text-sky-300 dark:border-sky-400/30'
                    : 'text-slate-700 hover:text-slate-900 hover:bg-slate-200/70 dark:text-slate-300 dark:hover:text-white dark:hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <BookOpen size={13} className="shrink-0" />
              <span>Methodology &amp; Glossary</span>
            </NavLink>
          </nav>

          <div ref={searchRef} className="relative flex-1 min-w-0 max-w-[220px] xl:max-w-xs ml-auto">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" />
            <input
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
              placeholder="Search ticker or name..."
              className="w-full glass-input pl-8 pr-3 py-1.5 text-xs"
            />
            {searchOpen && matches.length > 0 && (
              <div className="fixed left-3 right-3 top-[58px] w-auto max-w-none max-h-[55vh] overflow-y-auto overscroll-contain sm:absolute sm:left-auto sm:right-0 sm:top-full sm:mt-1.5 sm:w-80 md:w-96 sm:max-h-96 glass-popover rounded-xl z-50">
                {matches.map((c) => (
                  <button
                    key={c.symbol}
                    type="button"
                    onClick={() => {
                      navigate(`/company/${encodeURIComponent(c.symbol)}`);
                      setSearchQ('');
                      setSearchOpen(false);
                    }}
                    className="w-full px-3 py-2.5 sm:py-2 text-left hover:bg-slate-100 dark:hover:bg-white/10 flex items-center justify-between gap-2 border-b border-slate-200/70 dark:border-white/5 last:border-0"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-mono font-bold text-slate-900 dark:text-white truncate">{c.symbol}</div>
                      <div className="text-[11px] text-slate-600 dark:text-slate-300 truncate">{c.name}</div>
                    </div>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300 shrink-0 max-w-[110px] truncate">
                      {c.sector}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setIsGlass((prev) => !prev)}
              aria-pressed={isGlass}
              title={isGlass ? 'Disable Apple Liquid Glass UI' : 'Enable Apple Liquid Glass UI'}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-[11px] font-semibold border transition-all duration-200 whitespace-nowrap ${
                isGlass
                  ? isDark
                    ? 'bg-sky-500/20 border-sky-400/40 text-sky-200 hover:bg-sky-500/30'
                    : 'bg-sky-500/15 border-sky-500/35 text-sky-700 hover:bg-sky-500/25'
                  : isDark
                    ? 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
                    : 'bg-slate-100 border-slate-300 text-slate-700 hover:bg-slate-200'
              }`}
            >
              <Sparkles size={13} className={isGlass ? (isDark ? 'text-sky-400' : 'text-sky-600') : ''} />
              <span className="hidden sm:inline">{isGlass ? 'Glass: On' : 'Glass'}</span>
            </button>

            <button
              type="button"
              onClick={() => setIsDark((prev) => !prev)}
              aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
              title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
              className={`p-1.5 rounded-lg border transition-colors ${
                isDark
                  ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                  : 'bg-slate-100 border-slate-300 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {isDark ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>

          <div className="hidden sm:block relative shrink-0">
            {user ? (
              <div>
                <button
                  type="button"
                  onClick={() => setMenuOpen((v) => !v)}
                  className="flex items-center gap-2 px-2 py-1 rounded-full bg-white/5 hover:bg-white/10 border border-white/10 text-xs"
                >
                  {profile?.avatar_url ? (
                    <img src={profile.avatar_url} alt="" className="w-6 h-6 rounded-full object-cover" />
                  ) : (
                    <span className="w-6 h-6 rounded-full bg-sky-500/30 text-sky-200 flex items-center justify-center font-bold text-[10px]">
                      {(profile?.display_name || user.email || 'U')[0].toUpperCase()}
                    </span>
                  )}
                  <span className="max-w-[110px] truncate text-slate-200">
                    {profile?.display_name?.split(' ')[0] || 'Account'}
                  </span>
                </button>
                {menuOpen && (
                  <div className="absolute right-0 mt-2 w-56 glass-popover rounded-xl p-2 z-50 text-xs space-y-1">
                    <div className="px-2 py-1.5 border-b border-white/10">
                      <div className="font-semibold text-white truncate">{profile?.display_name || 'Google User'}</div>
                      <div className="text-[11px] text-slate-400 truncate">{profile?.email || user.email}</div>
                    </div>
                    <Link to="/portfolio" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-lg hover:bg-white/10 text-slate-200">
                      Portfolio &amp; Watchlist
                    </Link>
                    <Link to="/optimizer" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-lg hover:bg-white/10 text-slate-200">
                      Saved Scenarios
                    </Link>
                    <Link to="/compare" onClick={() => setMenuOpen(false)} className="block px-2 py-1.5 rounded-lg hover:bg-white/10 text-slate-200">
                      Compare History
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        void signOut();
                      }}
                      className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-rose-500/20 text-rose-300 flex items-center gap-1.5"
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
                className="px-3 py-1.5 rounded-full bg-white text-slate-900 hover:bg-slate-100 text-xs font-semibold whitespace-nowrap transition-colors disabled:opacity-50"
              >
                Continue with Google
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="lg:hidden p-1.5 rounded-lg hover:bg-white/10 text-slate-200"
            aria-label="Toggle menu"
          >
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>

        <div className="border-t border-slate-200/80 bg-slate-100/70 dark:border-white/5 dark:bg-slate-950/35">
          <div className="max-w-7xl mx-auto px-3 sm:px-5 py-1 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-600 dark:text-slate-400">
            <span>
              Synced: <strong className="text-slate-900 dark:text-slate-200">{syncedDate}</strong> · Prices as of:{' '}
              <strong className="text-slate-900 dark:text-slate-200">{priceDate}</strong>
            </span>
            {!isSupabaseConfigured && (
              <span className="text-amber-300">Configure VITE_SUPABASE_URL &amp; VITE_SUPABASE_ANON_KEY to load live data</span>
            )}
          </div>
        </div>

        {mobileOpen && (
          <div className="lg:hidden border-t border-slate-200 dark:border-white/10 glass-popover px-3 py-3 space-y-1">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2 px-3 py-2 rounded-lg text-sm ${
                    isActive ? 'bg-blue-500/20 text-sky-300' : 'text-slate-200 hover:bg-white/5'
                  }`
                }
              >
                <Icon size={15} /> {label}
              </NavLink>
            ))}
            <NavLink
              to="/methodology"
              onClick={() => setMobileOpen(false)}
              className="flex items-center gap-2 px-3 py-2 rounded-lg text-sm text-slate-200 hover:bg-white/5"
            >
              <BookOpen size={15} /> Methodology &amp; Glossary
            </NavLink>
            <div className="pt-2 border-t border-white/10">
              {user ? (
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    void signOut();
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-rose-500/15 text-rose-300 text-sm text-left"
                >
                  Sign Out ({profile?.email || user.email})
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!isSupabaseConfigured}
                  onClick={() => void signInWithGoogle()}
                  className="w-full px-3 py-2 rounded-lg bg-white text-slate-900 font-semibold text-sm disabled:opacity-50"
                >
                  Continue with Google
                </button>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-3 sm:px-5 py-5 space-y-5">
        {children}
      </main>

      <footer className="border-t border-slate-200 bg-white/80 dark:border-white/10 dark:bg-slate-950/50 mt-8">
        <div className="max-w-7xl mx-auto px-3 sm:px-5 py-4 space-y-3">
          <div className="rounded-xl border border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200 px-3 py-2 text-[11px] flex items-start gap-2">
            <AlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span>
              Educational research tool only — not licensed investment advice. Data is synced periodically from local verified CSE filings and may be delayed.
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <span>CSE Deep Analyzer Cloud Viewer</span>
            <Link to="/methodology" className="hover:text-sky-300 flex items-center gap-1">
              <BookOpen size={13} /> Methodology, Glossary &amp; Disclaimer
            </Link>
          </div>
        </div>
      </footer>

      <FloatingScrollButtons />
    </div>
  );
}
