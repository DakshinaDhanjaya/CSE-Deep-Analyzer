import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Briefcase,
  Check,
  ChevronLeft,
  GitCompare,
  Layers,
  LogOut,
  Menu,
  Monitor,
  Moon,
  MoreHorizontal,
  Palette,
  PieChart,
  Search,
  Shield,
  SlidersHorizontal,
  Sun,
  X,
} from 'lucide-react';
import type { Company, SyncMetadata } from '../types.ts';
import { useAppearance, type ColorMode } from '../lib/appearance.tsx';
import { useAuth } from '../lib/auth.tsx';
import { fetchCompanies, fetchSyncMetadata } from '../lib/data.ts';
import { fmtColomboDate } from '../lib/format.ts';
import { isSupabaseConfigured } from '../lib/supabase.ts';
import CommandPalette from './CommandPalette.tsx';
import FloatingScrollButtons from './FloatingScrollButtons.tsx';
import OwnerAccessDrawer from './OwnerAccessDrawer.tsx';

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

const COLOR_MODE_OPTIONS: Array<{ id: ColorMode; label: string; icon: React.ComponentType<{ size?: number }> }> = [
  { id: 'system', label: 'System', icon: Monitor },
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
];

export default function Layout({ children }: { children: React.ReactNode }) {
  const { user, profile, isOwner, signInWithGoogle, signOut } = useAuth();
  const {
    uiTheme,
    setUiTheme,
    colorMode,
    setColorMode,
    resolvedColorMode,
    toggleColorMode,
    liquidGlass,
    toggleLiquidGlass,
  } = useAppearance();
  const navigate = useNavigate();
  const location = useLocation();
  const [syncMeta, setSyncMeta] = useState<SyncMetadata | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [accessOpen, setAccessOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const headerRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuPopoverRef = useRef<HTMLDivElement>(null);
  const appearanceRef = useRef<HTMLDivElement>(null);
  const appearancePopoverRef = useRef<HTMLDivElement>(null);
  const [appearancePos, setAppearancePos] = useState<{ top: number; right: number } | null>(null);
  const [menuPos, setMenuPos] = useState<{ top: number; right: number } | null>(null);

  const toggleAppearance = () => {
    setMenuOpen(false);
    setAppearanceOpen((prev) => {
      const next = !prev;
      if (next && appearanceRef.current) {
        const rect = appearanceRef.current.getBoundingClientRect();
        setAppearancePos({
          top: rect.bottom + 8,
          right: Math.max(12, window.innerWidth - rect.right),
        });
      }
      return next;
    });
  };

  const toggleMenu = () => {
    setAppearanceOpen(false);
    setMenuOpen((prev) => {
      const next = !prev;
      if (next && menuRef.current) {
        const rect = menuRef.current.getBoundingClientRect();
        setMenuPos({
          top: rect.bottom + 8,
          right: Math.max(12, window.innerWidth - rect.right),
        });
      }
      return next;
    });
  };

  const isDark = resolvedColorMode === 'dark';
  const hasCustomAppearance = uiTheme !== 'pro' || liquidGlass;

  const isHome = location.pathname === '/';
  const isDetailRoute = /^\/company\//.test(location.pathname);

  // Sync dockMode attribute on <html> for detail vs. standard routes
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.dockMode = isDetailRoute ? 'hidden' : 'active';
    root.dataset.dockHidden = 'false';
  }, [isDetailRoute, location.pathname]);

  // Reset dock visible when More drawer or CommandPalette opens
  useEffect(() => {
    if (mobileOpen || paletteOpen) {
      document.documentElement.dataset.dockHidden = 'false';
    }
  }, [mobileOpen, paletteOpen]);

  // Zero-rerender scroll listener: header hairline + directional auto-hide mobile dock
  useEffect(() => {
    let rafId = 0;
    let lastY = window.scrollY;
    let downAccum = 0;
    let upAccum = 0;

    const syncScroll = () => {
      rafId = 0;
      const y = window.scrollY;
      headerRef.current?.classList.toggle('header-scrolled', y > 8);

      const root = document.documentElement;
      if (isDetailRoute || root.dataset.dockMode === 'hidden') {
        root.dataset.dockHidden = 'false';
        lastY = y;
        return;
      }

      const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
      // Ignore iOS/Android rubber-band overscroll
      if (y < 0 || (maxScroll > 0 && y > maxScroll)) {
        lastY = Math.max(0, Math.min(y, Math.max(0, maxScroll)));
        return;
      }

      // Top & bottom edge locks: always show dock
      if (y < 48 || maxScroll <= 0 || y >= maxScroll - 64) {
        root.dataset.dockHidden = 'false';
        downAccum = 0;
        upAccum = 0;
        lastY = y;
        return;
      }

      const delta = y - lastY;
      if (delta > 0) {
        downAccum += delta;
        upAccum = 0;
        if (downAccum >= 32) {
          root.dataset.dockHidden = 'true';
        }
      } else if (delta < 0) {
        upAccum += -delta;
        downAccum = 0;
        if (upAccum >= 16) {
          root.dataset.dockHidden = 'false';
        }
      }
      lastY = y;
    };

    const onScroll = () => {
      if (!rafId) rafId = window.requestAnimationFrame(syncScroll);
    };
    syncScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, [isDetailRoute]);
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
        setAppearanceOpen(false);
        setMenuOpen(false);
        setPaletteOpen(true);
        return;
      }
      if (e.key === '/' && !inEditable && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        setAppearanceOpen(false);
        setMenuOpen(false);
        setPaletteOpen(true);
        return;
      }
      if (e.key === 'Escape') {
        setMenuOpen(false);
        setAppearanceOpen(false);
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
    if (!appearanceOpen && !menuOpen) return;
    const onDoc = (e: MouseEvent) => {
      const node = e.target as Node;
      if (
        menuRef.current &&
        !menuRef.current.contains(node) &&
        !(menuPopoverRef.current && menuPopoverRef.current.contains(node))
      ) {
        setMenuOpen(false);
      }
      if (
        appearanceRef.current &&
        !appearanceRef.current.contains(node) &&
        !(appearancePopoverRef.current && appearancePopoverRef.current.contains(node))
      ) {
        setAppearanceOpen(false);
      }
    };
    const onScrollOrResize = () => {
      setAppearanceOpen(false);
      setMenuOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    window.addEventListener('scroll', onScrollOrResize, { passive: true });
    window.addEventListener('resize', onScrollOrResize);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      window.removeEventListener('scroll', onScrollOrResize);
      window.removeEventListener('resize', onScrollOrResize);
    };
  }, [appearanceOpen, menuOpen]);

  const syncedDate = syncMeta?.synced_at ? fmtColomboDate(syncMeta.synced_at) : '—';
  const priceDate = syncMeta?.latest_price_date || '—';
  const colorModeLabel =
    colorMode === 'system'
      ? `System (${isDark ? 'Dark' : 'Light'})`
      : isDark
        ? 'Dark'
        : 'Light';

  return (
    <div className="min-h-screen max-w-full overflow-x-clip flex flex-col">
      <header ref={headerRef} className="sticky top-0 z-40 max-w-full overflow-x-clip glass-header">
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
            <img
              src="/logo.svg"
              alt="CSE Deep Analyzer"
              width={24}
              height={24}
              className="w-6 h-6 rounded-md object-contain shrink-0"
            />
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
              title="Methodology & Glossary"
              className={({ isActive }) =>
                `hidden xl:inline-flex shrink-0 h-full items-center px-2.5 text-xs font-medium whitespace-nowrap border-b-2 transition-colors ${
                  isActive
                    ? 'border-[var(--accent)] text-[var(--text-primary)]'
                    : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`
              }
            >
              Methodology
            </NavLink>
          </nav>

          {/* Spotlight Search Trigger */}
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="h-8 flex-1 min-w-0 sm:min-w-[152px] xl:min-w-[184px] sm:shrink-0 max-w-[220px] xl:max-w-[260px] ml-auto glass-input px-2.5 text-xs inline-flex items-center justify-between gap-2 text-[var(--text-muted)] hover:text-[var(--text-secondary)] cursor-pointer"
            aria-label="Open Spotlight Search (Ctrl+K)"
          >
            <span className="inline-flex items-center gap-1.5 min-w-0 truncate">
              <Search size={13} className="shrink-0" />
              <span className="truncate">Search ticker...</span>
            </span>
            <kbd className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded-[var(--radius-chip)] text-[9px] font-mono-num text-[var(--text-muted)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] shrink-0">
              Ctrl K
            </kbd>
          </button>

          {/* Owner-only Invite & Access Manager Trigger (invisible to all non-owners) */}
          {isOwner && (
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                setAppearanceOpen(false);
                setAccessOpen(true);
              }}
              aria-label="Open Access & Invites Manager"
              title="Access & Invites (Owner Only)"
              className="h-8 px-2 inline-flex items-center gap-1 rounded-[var(--radius-control)] border border-blue-500/35 bg-blue-500/10 text-blue-600 dark:text-blue-300 hover:bg-blue-500/20 text-[11px] font-medium whitespace-nowrap shrink-0 transition-colors"
            >
              <Shield size={13} className="shrink-0" />
              <span className="hidden sm:inline">Invites</span>
            </button>
          )}

          {/* Appearance Popover Button (guest + signed-in, fixed width) */}
          <div ref={appearanceRef} className="hidden sm:block relative shrink-0">
            <button
              type="button"
              onClick={toggleAppearance}
              aria-expanded={appearanceOpen}
              aria-haspopup="menu"
              aria-label="Appearance settings"
              title={`Appearance: ${uiTheme === 'pro' ? 'Studio' : 'Classic'}${liquidGlass ? ' · Glass On' : ''}`}
              className={`relative w-8 h-8 inline-flex items-center justify-center rounded-[var(--radius-control)] border transition-colors ${
                appearanceOpen
                  ? 'border-[var(--accent)] bg-[var(--accent)]/12 text-[var(--accent-text)]'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]'
              }`}
            >
              <Palette className="w-4 h-4" strokeWidth={1.6} />
              {hasCustomAppearance && (
                <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />
              )}
            </button>

            {appearanceOpen &&
              appearancePos &&
              createPortal(
                <div
                  ref={appearancePopoverRef}
                  style={{ position: 'fixed', top: appearancePos.top, right: appearancePos.right }}
                  className="w-72 glass-popover p-3 z-50 space-y-3 text-xs"
                >
                  {/* Section 1: Theme Style */}
                  <div className="space-y-1.5">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      Theme Style
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => setUiTheme('pro')}
                        className={`p-2 rounded-[var(--radius-tile)] border text-left transition-colors space-y-1.5 ${
                          uiTheme === 'pro'
                            ? 'border-[var(--accent)] bg-[var(--accent)]/8'
                            : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)]'
                        }`}
                      >
                        <div className="h-4 rounded-[var(--radius-chip)] overflow-hidden flex border border-black/10 dark:border-white/10">
                          <span className="flex-1 bg-[#F2F2F7] dark:bg-[#06070A]" />
                          <span className="flex-1 bg-[#FFFFFF] dark:bg-[#14161B]" />
                          <span className="w-3 bg-[#007AFF] dark:bg-[#0A84FF]" />
                        </div>
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-semibold text-[11px] text-[var(--text-primary)]">Studio</span>
                          {uiTheme === 'pro' && <Check size={12} className="text-[var(--accent-text)] shrink-0" />}
                        </div>
                        <div className="text-[9.5px] leading-tight text-[var(--text-muted)]">Squircle &amp; clean hierarchy</div>
                      </button>

                      <button
                        type="button"
                        onClick={() => setUiTheme('classic')}
                        className={`p-2 rounded-[var(--radius-tile)] border text-left transition-colors space-y-1.5 ${
                          uiTheme === 'classic'
                            ? 'border-[var(--accent)] bg-[var(--accent)]/8'
                            : 'border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)]'
                        }`}
                      >
                        <div className="h-4 rounded-[var(--radius-chip)] overflow-hidden flex border border-black/10 dark:border-white/10">
                          <span className="flex-1 bg-[#f8fafc] dark:bg-[#0b0f19]" />
                          <span className="flex-1 bg-[#ffffff] dark:bg-[#0f172a]" />
                          <span className="w-3 bg-[#2563eb] dark:bg-[#3b82f6]" />
                        </div>
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-semibold text-[11px] text-[var(--text-primary)]">Classic</span>
                          {uiTheme === 'classic' && <Check size={12} className="text-[var(--accent-text)] shrink-0" />}
                        </div>
                        <div className="text-[9.5px] leading-tight text-[var(--text-muted)]">Original CSE palette</div>
                      </button>
                    </div>
                  </div>

                  {/* Section 2: Color Mode */}
                  <div className="space-y-1.5">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      Color Mode
                    </div>
                    <div className="segmented-track w-full grid grid-cols-3 text-[11px]">
                      {COLOR_MODE_OPTIONS.map(({ id, label, icon: Icon }) => (
                        <button
                          key={id}
                          type="button"
                          onClick={() => setColorMode(id)}
                          className={`py-1.5 px-2 segmented-thumb inline-flex items-center justify-center gap-1 ${
                            colorMode === id
                              ? 'segmented-thumb-active'
                              : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          <Icon size={12} />
                          <span>{label}</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Section 3: Liquid Glass */}
                  <div className="pt-2 border-t border-[var(--border-subtle)] flex items-center justify-between gap-3">
                    <div>
                      <div className="font-medium text-[var(--text-primary)]">Liquid Glass</div>
                      <div className="text-[10px] text-[var(--text-muted)]">Translucent frosted surfaces</div>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={liquidGlass}
                      onClick={toggleLiquidGlass}
                      className={`relative w-9 h-5 rounded-full transition-colors shrink-0 ${
                        liquidGlass ? 'bg-[var(--accent)]' : 'bg-slate-300 dark:bg-slate-700'
                      }`}
                    >
                      <span
                        className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform ${
                          liquidGlass ? 'translate-x-4' : 'translate-x-0'
                        }`}
                      />
                    </button>
                  </div>
                </div>,
                document.body,
              )}
          </div>

          <button
            type="button"
            onClick={toggleColorMode}
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title={`Theme: ${colorModeLabel} — click to switch`}
            className="w-8 h-8 inline-flex items-center justify-center rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors shrink-0"
          >
            {isDark ? <Sun size={14} /> : <Moon size={14} />}
          </button>

          <div ref={menuRef} className="hidden sm:block relative shrink-0">
            {user ? (
              <div>
                <button
                  type="button"
                  onClick={toggleMenu}
                  className="h-8 inline-flex items-center gap-1.5 px-2 rounded-[var(--radius-control)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-xs"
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
                {menuOpen &&
                  menuPos &&
                  createPortal(
                    <div
                      ref={menuPopoverRef}
                      style={{ position: 'fixed', top: menuPos.top, right: menuPos.right }}
                      className="w-56 glass-popover p-1.5 z-50 text-xs space-y-0.5"
                    >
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
                      {isOwner && (
                        <button
                          type="button"
                          onClick={() => {
                            setMenuOpen(false);
                            setAccessOpen(true);
                          }}
                          className="w-full text-left px-2 py-1.5 rounded-[var(--radius-chip)] hover:bg-blue-500/15 text-blue-600 dark:text-blue-300 flex items-center gap-1.5"
                        >
                          <Shield size={12} /> Access &amp; Invites
                        </button>
                      )}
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
                    </div>,
                    document.body,
                  )}
              </div>
            ) : (
              <button
                type="button"
                disabled={!isSupabaseConfigured}
                onClick={() => void signInWithGoogle()}
                className="h-8 inline-flex items-center px-2.5 rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-medium whitespace-nowrap transition-colors disabled:opacity-50"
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
          <div className="lg:hidden relative z-50 border-t border-[var(--border-subtle)] glass-popover px-3 py-3 space-y-2">
            <div className="space-y-0.5">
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
              {isOwner && (
                <button
                  type="button"
                  onClick={() => {
                    setMobileOpen(false);
                    setAccessOpen(true);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded-[var(--radius-control)] text-sm text-blue-600 dark:text-blue-300 bg-blue-500/10 hover:bg-blue-500/20"
                >
                  <Shield size={15} /> Access &amp; Invites
                </button>
              )}
            </div>

            {/* Mobile Appearance Controls */}
            <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2.5 px-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[var(--text-secondary)]">Theme Style</span>
                <div className="segmented-track text-xs">
                  <button
                    type="button"
                    onClick={() => setUiTheme('pro')}
                    className={`px-2.5 py-1 segmented-thumb ${uiTheme === 'pro' ? 'segmented-thumb-active' : 'text-[var(--text-secondary)]'}`}
                  >
                    Studio
                  </button>
                  <button
                    type="button"
                    onClick={() => setUiTheme('classic')}
                    className={`px-2.5 py-1 segmented-thumb ${uiTheme === 'classic' ? 'segmented-thumb-active' : 'text-[var(--text-secondary)]'}`}
                  >
                    Classic
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[var(--text-secondary)]">Color Mode</span>
                <div className="segmented-track text-xs">
                  {COLOR_MODE_OPTIONS.map(({ id, label }) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setColorMode(id)}
                      className={`px-2 py-1 segmented-thumb ${colorMode === id ? 'segmented-thumb-active' : 'text-[var(--text-secondary)]'}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[var(--text-secondary)]">Liquid Glass</span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={liquidGlass}
                  onClick={toggleLiquidGlass}
                  className={`relative w-9 h-5 rounded-full transition-colors shrink-0 ${
                    liquidGlass ? 'bg-[var(--accent)]' : 'bg-slate-300 dark:bg-slate-700'
                  }`}
                >
                  <span
                    className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform ${
                      liquidGlass ? 'translate-x-4' : 'translate-x-0'
                    }`}
                  />
                </button>
              </div>
            </div>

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

      <main className={`flex-1 max-w-[1440px] w-full mx-auto px-3 sm:px-4 py-3 space-y-3 min-w-0 ${isDetailRoute ? 'pb-8 md:pb-6' : 'pb-24 md:pb-6'}`}>
        {!isSupabaseConfigured && (
          <div className="rounded-[var(--radius-control)] border border-amber-500/35 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-800 dark:text-amber-300">
            Configure VITE_SUPABASE_URL &amp; VITE_SUPABASE_ANON_KEY to load live data.
          </div>
        )}
        {children}
      </main>

      <footer className={`border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] mt-6 ${isDetailRoute ? 'pb-4 md:pb-0' : 'pb-20 md:pb-0'}`}>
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

      {/* iOS Native Floating Bottom Tab Bar (< md, hidden on /company/:symbol detail routes) */}
      {!isDetailRoute && (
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
                  `flex flex-col items-center justify-center gap-0.5 py-1.5 px-0.5 min-w-0 rounded-[14px] text-[10px] leading-tight font-medium transition-colors ${
                    isActive
                      ? 'text-[var(--accent-text)] bg-[var(--accent)]/12'
                      : 'text-[var(--text-secondary)]'
                  }`
                }
              >
                <Icon size={17} />
                <span className="truncate max-w-full leading-tight">{label}</span>
              </NavLink>
            ))}
            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className={`flex flex-col items-center justify-center gap-0.5 py-1.5 px-0.5 min-w-0 rounded-[14px] text-[10px] leading-tight font-medium transition-colors ${
                mobileOpen ? 'text-[var(--accent-text)] bg-[var(--accent)]/12' : 'text-[var(--text-secondary)]'
              }`}
            >
              <MoreHorizontal size={17} />
              <span className="truncate max-w-full leading-tight">More</span>
            </button>
          </div>
        </nav>
      )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        companies={companies}
      />

      {isOwner && (
        <OwnerAccessDrawer
          open={accessOpen}
          onClose={() => setAccessOpen(false)}
        />
      )}

      <FloatingScrollButtons />
    </div>
  );
}
