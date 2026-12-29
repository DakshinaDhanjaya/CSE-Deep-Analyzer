import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Activity,
  Award,
  BookOpen,
  Briefcase,
  Building2,
  Check,
  ChevronLeft,
  Cloud,
  Cpu,
  Database,
  Download,
  Droplets,
  Layers,
  LayoutDashboard,
  Monitor,
  Moon,
  Palette,
  RefreshCw,
  Search,
  Sun,
  Tags,
} from 'lucide-react';
import BacktestPage from './components/BacktestPage.js';
import CloudSyncModal, { type SyncStatusResponse } from './components/CloudSyncModal.js';
import CommandPalette from './components/CommandPalette.js';
import FloatingScrollButtons from './components/FloatingScrollButtons.js';
import { TagExplainerProvider } from './components/TagExplainer.js';
import CompanyExplorer from './components/CompanyExplorer.js';
import Dashboard from './components/Dashboard.js';
import DataCoveragePage from './components/DataCoveragePage.js';
import MethodologyPage from './components/MethodologyPage.js';
import LabelReviewPage from './components/LabelReviewPage.js';
import PortfolioPage from './components/PortfolioPage.js';
import PortfolioOptimizerPage from './components/PortfolioOptimizerPage.js';
import RecommendationsPage from './components/RecommendationsPage.js';
import ReportDownloaderPage from './components/ReportDownloaderPage.js';
import SystemPage from './components/SystemPage.js';
import { CompactPipelineBanner } from './components/ActiveJobsBar.js';
import { useOpsJobs } from './lib/useOpsJobs.js';
import { getThemeTokens } from './theme.js';
import { useAppearance, type ColorMode } from './lib/appearance.js';
import { cn } from './lib/utils.js';

type NavTab =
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

type ExplorerTab = 'overview' | 'signal' | 'technical' | 'financials' | 'ratios' | 'ingest' | 'valuation';

interface NavEntry {
  tab: NavTab;
  symbol?: string;
  explorerTab?: ExplorerTab;
}

const NAV_STATE_KEY = 'cse_nav_state';
const NAV_HISTORY_KEY = 'cse_nav_history';
const VALID_TABS = new Set<NavTab>([
  'dashboard',
  'explorer',
  'recommendations',
  'coverage',
  'downloader',
  'label_review',
  'portfolio',
  'optimizer',
  'backtest',
  'system',
  'methodology',
]);
const VALID_EXPLORER_TABS = new Set<ExplorerTab>([
  'overview',
  'signal',
  'technical',
  'financials',
  'ratios',
  'ingest',
  'valuation',
]);

function readInitialNavState(): NavEntry {
  try {
    const params = new URLSearchParams(window.location.search);
    const urlTab = params.get('tab') as NavTab | null;
    const urlSym = params.get('symbol')?.trim().toUpperCase() || undefined;
    const urlSub = params.get('sub') as ExplorerTab | null;
    if (urlTab && VALID_TABS.has(urlTab)) {
      return {
        tab: urlTab,
        symbol: urlSym,
        explorerTab: urlSub && VALID_EXPLORER_TABS.has(urlSub) ? urlSub : 'overview',
      };
    }
    const raw = window.sessionStorage.getItem(NAV_STATE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<NavEntry>;
      if (parsed.tab && VALID_TABS.has(parsed.tab)) {
        return {
          tab: parsed.tab,
          symbol: parsed.symbol?.trim().toUpperCase() || undefined,
          explorerTab:
            parsed.explorerTab && VALID_EXPLORER_TABS.has(parsed.explorerTab)
              ? parsed.explorerTab
              : 'overview',
        };
      }
    }
  } catch {
    return { tab: 'dashboard' };
  }
  return { tab: 'dashboard' };
}

function readInitialNavHistory(): NavEntry[] {
  try {
    const raw = window.sessionStorage.getItem(NAV_HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item): item is NavEntry => Boolean(item && VALID_TABS.has(item.tab)))
      .slice(-50);
  } catch {
    return [];
  }
}

export default function App() {
  const [initialNav] = useState<NavEntry>(() => readInitialNavState());
  const [activeTab, setActiveTab] = useState<NavTab>(initialNav.tab);
  const [explorerTarget, setExplorerTarget] = useState<{
    symbol?: string;
    tab?: ExplorerTab;
  }>({
    symbol: initialNav.symbol,
    tab: initialNav.explorerTab,
  });
  const [downloaderSymbols, setDownloaderSymbols] = useState<string[] | undefined>(undefined);
  const globalOps = useOpsJobs();
  const [navHistory, setNavHistory] = useState<NavEntry[]>(() => readInitialNavHistory());
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null);
  const [quickSyncing, setQuickSyncing] = useState(false);
  const [syncToast, setSyncToast] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const [appearancePos, setAppearancePos] = useState<{ top: number; right: number }>({
    top: 52,
    right: 16,
  });

  const mainScrollRef = useRef<HTMLElement>(null);
  const headerRef = useRef<HTMLElement>(null);
  const appearanceRef = useRef<HTMLDivElement>(null);
  const appearancePopoverRef = useRef<HTMLDivElement>(null);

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
  const isDark = resolvedColorMode === 'dark';
  const t = getThemeTokens(isDark);

  const fetchSyncStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/sync/status');
      if (res.ok) {
        setSyncStatus((await res.json()) as SyncStatusResponse);
      }
    } catch {
      // ignore when backend is offline
    }
  }, []);

  const handleHeaderQuickSync = useCallback(async () => {
    if (quickSyncing) return;
    const perTable = (syncStatus?.per_table || {}) as Record<string, { pending: number; failed: number }>;
    const pendingTables = Object.entries(perTable)
      .filter(([, counts]) => counts.pending > 0 || counts.failed > 0)
      .map(([tbl]) => tbl);
    if (pendingTables.length === 0) return;

    setQuickSyncing(true);
    setSyncToast(null);
    try {
      const res = await fetch('/api/sync/push', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope: 'all_pending',
          tickers: [],
          tables: pendingTables,
          verified_only: true,
          conflict_mode: 'upsert',
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setSyncToast(`Sync error: ${data.error || `HTTP ${res.status}`}`);
      } else {
        setSyncToast(`Synced: ${data.synced ?? 0}, Failed: ${data.failed ?? 0}`);
        await fetchSyncStatus();
      }
    } catch {
      setSyncToast('Quick sync failed (network error)');
    } finally {
      setQuickSyncing(false);
      window.setTimeout(() => setSyncToast(null), 5000);
    }
  }, [fetchSyncStatus, quickSyncing, syncStatus]);

  useEffect(() => {
    void fetchSyncStatus();
    const timer = window.setInterval(() => void fetchSyncStatus(), 30_000);
    const onDirty = () => void fetchSyncStatus();
    const onOpenCloudSync = () => setSyncModalOpen(true);
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      const isEditable =
        tag === 'input' ||
        tag === 'textarea' ||
        tag === 'select' ||
        (document.activeElement as HTMLElement | null)?.isContentEditable;

      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 's') {
        if (isEditable) return;
        e.preventDefault();
        setSyncModalOpen(true);
        return;
      }

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setAppearanceOpen(false);
        setPaletteOpen((prev) => !prev);
        return;
      }

      if (e.key === '/' && !isEditable && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        setAppearanceOpen(false);
        setPaletteOpen(true);
      }
    };
    window.addEventListener('cse:sync-dirty', onDirty);
    window.addEventListener('cse-open-cloud-sync', onOpenCloudSync);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('cse:sync-dirty', onDirty);
      window.removeEventListener('cse-open-cloud-sync', onOpenCloudSync);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [fetchSyncStatus]);

  // Zero-rerender scroll listener on inner <main> to toggle `.header-scrolled`
  useEffect(() => {
    const el = mainScrollRef.current;
    if (!el) return;
    let rafId = 0;
    const updateScrolled = () => {
      rafId = 0;
      const scrolled = el.scrollTop > 8;
      headerRef.current?.classList.toggle('header-scrolled', scrolled);
    };
    const onScroll = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(updateScrolled);
    };
    updateScrolled();
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      el.removeEventListener('scroll', onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  // Position and dismiss portal Appearance popover
  const updateAppearancePos = useCallback(() => {
    const rect = appearanceRef.current?.getBoundingClientRect();
    if (!rect) return;
    setAppearancePos({
      top: Math.round(rect.bottom + 8),
      right: Math.max(12, Math.round(window.innerWidth - rect.right)),
    });
  }, []);

  useEffect(() => {
    if (!appearanceOpen) return;
    updateAppearancePos();
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        appearanceRef.current?.contains(target) ||
        appearancePopoverRef.current?.contains(target)
      ) {
        return;
      }
      setAppearanceOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAppearanceOpen(false);
    };
    window.addEventListener('mousedown', onMouseDown);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', updateAppearancePos);
    return () => {
      window.removeEventListener('mousedown', onMouseDown);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', updateAppearancePos);
    };
  }, [appearanceOpen, updateAppearancePos]);

  useEffect(() => {
    try {
      const state: NavEntry = {
        tab: activeTab,
        symbol: explorerTarget.symbol,
        explorerTab: explorerTarget.tab,
      };
      window.sessionStorage.setItem(NAV_STATE_KEY, JSON.stringify(state));
      const url = new URL(window.location.href);
      url.searchParams.set('tab', activeTab);
      if (activeTab === 'explorer' && explorerTarget.symbol) {
        url.searchParams.set('symbol', explorerTarget.symbol);
        url.searchParams.set('sub', explorerTarget.tab ?? 'overview');
      } else {
        url.searchParams.delete('symbol');
        url.searchParams.delete('sub');
      }
      window.history.replaceState(null, '', url.toString());
    } catch {
      return;
    }
  }, [activeTab, explorerTarget.symbol, explorerTarget.tab]);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(NAV_HISTORY_KEY, JSON.stringify(navHistory));
    } catch {
      return;
    }
  }, [navHistory]);

  const handleRefresh = useCallback(() => {
    setIsRefreshing(true);
    window.setTimeout(() => {
      window.location.reload();
    }, 120);
  }, []);

  const navigateTo = useCallback(
    (next: NavEntry) => {
      if (
        next.tab === activeTab &&
        (next.symbol ?? undefined) === (explorerTarget.symbol ?? undefined) &&
        (next.explorerTab ?? undefined) === (explorerTarget.tab ?? undefined)
      ) {
        return;
      }
      setNavHistory((prev) => [
        ...prev.slice(-49),
        {
          tab: activeTab,
          symbol: explorerTarget.symbol,
          explorerTab: explorerTarget.tab,
        },
      ]);
      if (next.tab === 'explorer') {
        setExplorerTarget({ symbol: next.symbol, tab: next.explorerTab ?? 'overview' });
      }
      setActiveTab(next.tab);
    },
    [activeTab, explorerTarget.symbol, explorerTarget.tab],
  );

  const openExplorer = useCallback(
    (symbol?: string, tab: ExplorerTab = 'overview') => {
      navigateTo({ tab: 'explorer', symbol, explorerTab: tab });
    },
    [navigateTo],
  );

  const goBack = useCallback(() => {
    setNavHistory((prev) => {
      if (prev.length === 0) return prev;
      const target = prev[prev.length - 1];
      setActiveTab(target.tab);
      setExplorerTarget({
        symbol: target.symbol,
        tab: target.explorerTab,
      });
      return prev.slice(0, -1);
    });
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key === 'ArrowLeft') {
        e.preventDefault();
        goBack();
      } else if (e.altKey && e.key.toLowerCase() === 'r') {
        e.preventDefault();
        handleRefresh();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [goBack, handleRefresh]);

  const navItems: Array<{ id: NavTab; label: string; icon: typeof LayoutDashboard }> = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'explorer', label: 'Explorer', icon: Building2 },
    { id: 'recommendations', label: 'Recommendations', icon: Award },
    { id: 'coverage', label: 'Data Coverage', icon: Database },
    { id: 'downloader', label: 'Downloader', icon: Download },
    { id: 'label_review', label: 'Fix Rows', icon: Tags },
    { id: 'portfolio', label: 'Portfolio', icon: Briefcase },
    { id: 'optimizer', label: 'Optimizer', icon: Layers },
    { id: 'backtest', label: 'Backtest', icon: Activity },
    { id: 'system', label: 'System', icon: Cpu },
    { id: 'methodology', label: 'Methodology', icon: BookOpen },
  ];

  const prevEntry = navHistory.length > 0 ? navHistory[navHistory.length - 1] : null;
  const prevTabLabel = prevEntry
    ? navItems.find((n) => n.id === prevEntry.tab)?.label ?? prevEntry.tab
    : null;
  const prevTooltip = prevEntry
    ? `Back to ${prevTabLabel}${prevEntry.symbol ? ` (${prevEntry.symbol})` : ''} · Alt+Left`
    : 'No previous page';

  const toolbarBtnBase =
    'inline-flex items-center justify-center h-8 rounded-[var(--radius-control)] border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-inset)] transition-colors shrink-0';

  const hasCustomAppearance = uiTheme !== 'pro' || liquidGlass;

  const colorModeOptions: Array<{
    value: ColorMode;
    label: string;
    icon: typeof Monitor;
  }> = [
    { value: 'system', label: 'System', icon: Monitor },
    { value: 'light', label: 'Light', icon: Sun },
    { value: 'dark', label: 'Dark', icon: Moon },
  ];

  return (
    <TagExplainerProvider onOpenMethodology={() => navigateTo({ tab: 'methodology' })}>
    <div className="h-screen overflow-hidden font-sans flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <nav
        ref={headerRef}
        className="glass-header px-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-0 shrink-0 z-30"
      >
        <div className="order-1 h-12 flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={goBack}
            disabled={!prevEntry}
            aria-label={prevTooltip}
            title={prevTooltip}
            className={cn(
              toolbarBtnBase,
              'px-2.5 gap-1 text-xs font-medium',
              !prevEntry && 'opacity-40 cursor-not-allowed hover:bg-[var(--bg-surface)] hover:text-[var(--text-secondary)]',
            )}
          >
            <ChevronLeft size={14} strokeWidth={1.8} className="-ml-0.5" />
            <span>Back</span>
          </button>
          <button
            type="button"
            onClick={handleRefresh}
            aria-label="Refresh current view (Alt+R)"
            title="Refresh current view (Alt+R)"
            className={cn(toolbarBtnBase, 'group w-8')}
          >
            <RefreshCw
              size={13}
              strokeWidth={1.75}
              className={cn(
                'transition-transform duration-300',
                isRefreshing ? 'animate-spin' : 'group-hover:rotate-45',
              )}
            />
          </button>
          <img
            src="/logo.svg"
            alt="CSE Deep Analyzer"
            width={28}
            height={28}
            className="w-7 h-7 rounded-md object-contain ml-0.5 shrink-0"
          />
          <h1 className="text-[13px] font-semibold tracking-tight whitespace-nowrap text-[var(--text-primary)]">
            CSE Deep Analyzer
          </h1>
        </div>

        <div className="order-2 2xl:order-3 h-12 ml-auto shrink-0 flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setAppearanceOpen(false);
              setPaletteOpen(true);
            }}
            title="Search tickers, tabs, or commands (Ctrl+K or /)"
            className={cn(toolbarBtnBase, 'px-2.5 gap-2 text-xs font-medium')}
          >
            <Search size={13} strokeWidth={1.75} />
            <span className="hidden sm:inline text-[var(--text-muted)]">Search...</span>
            <kbd className="hidden md:inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono rounded-[var(--radius-chip)] border border-[var(--border-default)] bg-[var(--bg-inset)] text-[var(--text-muted)]">
              Ctrl K
            </kbd>
          </button>

          {syncStatus && syncStatus.total_pending > 0 && (
            <button
              type="button"
              onClick={handleHeaderQuickSync}
              disabled={quickSyncing || !syncStatus.configured}
              title="1-click sync all pending verified rows to Supabase"
              className="inline-flex items-center gap-1.5 h-8 px-2.5 btn-primary text-[11px] font-semibold disabled:opacity-50 shrink-0"
            >
              <RefreshCw size={11} className={quickSyncing ? 'animate-spin' : ''} />
              <span className="whitespace-nowrap">{quickSyncing ? 'Syncing...' : 'Quick Sync'}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setSyncModalOpen(true)}
            title="Open Cloud Sync (Ctrl+Shift+S)"
            className={cn(
              'inline-flex items-center gap-1.5 h-8 px-2.5 rounded-[var(--radius-control)] text-[11px] font-medium border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:bg-[var(--bg-inset)] hover:text-[var(--text-primary)] transition-colors shrink-0',
            )}
          >
            <span
              className={cn(
                'w-1.5 h-1.5 rounded-full shrink-0',
                syncStatus && syncStatus.total_failed > 0
                  ? 'bg-rose-500 animate-pulse'
                  : syncStatus && syncStatus.total_pending > 0
                    ? 'bg-amber-500 animate-pulse'
                    : 'bg-emerald-500',
              )}
            />
            <Cloud size={12} strokeWidth={1.75} />
            <span className="whitespace-nowrap tabular-nums">
              {syncStatus && syncStatus.total_failed > 0
                ? `Sync Failed (${syncStatus.total_failed})`
                : syncStatus && syncStatus.total_pending > 0
                  ? `Unsynced (${syncStatus.total_pending})`
                  : 'Cloud Synced'}
            </span>
          </button>

          <div ref={appearanceRef} className="relative shrink-0">
            <button
              type="button"
              onClick={() => {
                if (!appearanceOpen) updateAppearancePos();
                setAppearanceOpen((prev) => !prev);
              }}
              aria-expanded={appearanceOpen}
              aria-label="Appearance settings"
              title="Appearance: Theme style, color mode & Liquid Glass"
              className={cn(
                toolbarBtnBase,
                'w-8 relative',
                appearanceOpen && 'bg-[var(--bg-inset)] text-[var(--text-primary)] border-[var(--border-strong)]',
              )}
            >
              <Palette size={14} strokeWidth={1.7} />
              {hasCustomAppearance && (
                <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />
              )}
            </button>
          </div>

          <button
            type="button"
            onClick={toggleColorMode}
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
            className={cn(toolbarBtnBase, 'w-8')}
          >
            {isDark ? <Sun size={14} strokeWidth={1.7} /> : <Moon size={14} strokeWidth={1.7} />}
          </button>
        </div>

        <div className="order-3 2xl:order-2 w-full 2xl:w-auto 2xl:flex-1 flex flex-wrap 2xl:flex-nowrap items-center 2xl:justify-center gap-0.5 min-w-0">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() =>
                  navigateTo({
                    tab: item.id,
                    symbol: item.id === 'explorer' ? explorerTarget.symbol : undefined,
                    explorerTab: item.id === 'explorer' ? explorerTarget.tab : undefined,
                  })
                }
                className={cn(
                  'relative h-10 2xl:h-12 flex items-center gap-1.5 px-2.5 text-[12px] font-medium transition-colors shrink-0 whitespace-nowrap',
                  isActive
                    ? 'text-[var(--text-primary)]'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]',
                )}
              >
                <Icon
                  size={13}
                  strokeWidth={1.7}
                  className={cn(isActive ? 'text-[var(--accent)]' : 'opacity-75')}
                />
                <span>{item.label}</span>
                <span
                  aria-hidden="true"
                  className={cn(
                    'pointer-events-none absolute inset-x-2 bottom-0 h-[2px] rounded-t-full transition-opacity duration-150',
                    isActive ? 'bg-[var(--accent)] opacity-100' : 'opacity-0',
                  )}
                />
              </button>
            );
          })}
        </div>
      </nav>

      {appearanceOpen &&
        createPortal(
          <div
            ref={appearancePopoverRef}
            style={{ top: appearancePos.top, right: appearancePos.right }}
            className="glass-popover fixed z-50 w-[290px] p-3.5 space-y-3.5"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Theme Style
                </span>
                <span className="text-[10px] font-mono text-[var(--text-muted)]">
                  {uiTheme === 'pro' ? 'Studio' : 'Classic'}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setUiTheme('pro')}
                  className={cn(
                    'text-left p-2.5 rounded-[var(--radius-tile)] border transition-colors',
                    uiTheme === 'pro'
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border-default)] bg-[var(--bg-surface)] hover:bg-[var(--bg-inset)]',
                  )}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <div className="flex items-center gap-1">
                      <span className="w-2.5 h-2.5 rounded-full bg-[#007AFF] dark:bg-[#0A84FF]" />
                      <span className="w-2.5 h-2.5 rounded-full bg-[#F2F2F7] dark:bg-[#14161B] border border-black/15 dark:border-white/15" />
                    </div>
                    {uiTheme === 'pro' && <Check size={12} className="text-[var(--accent)]" />}
                  </div>
                  <div className="text-xs font-semibold text-[var(--text-primary)]">Studio</div>
                  <div className="text-[10px] text-[var(--text-muted)]">Squircle · Default</div>
                </button>
                <button
                  type="button"
                  onClick={() => setUiTheme('classic')}
                  className={cn(
                    'text-left p-2.5 rounded-[var(--radius-tile)] border transition-colors',
                    uiTheme === 'classic'
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border-default)] bg-[var(--bg-surface)] hover:bg-[var(--bg-inset)]',
                  )}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <div className="flex items-center gap-1">
                      <span className="w-2.5 h-2.5 rounded-full bg-[#2563EB] dark:bg-[#3B82F6]" />
                      <span className="w-2.5 h-2.5 rounded-full bg-[#F8FAFC] dark:bg-[#0F172A] border border-black/15 dark:border-white/15" />
                    </div>
                    {uiTheme === 'classic' && <Check size={12} className="text-[var(--accent)]" />}
                  </div>
                  <div className="text-xs font-semibold text-[var(--text-primary)]">Classic</div>
                  <div className="text-[10px] text-[var(--text-muted)]">Original palette</div>
                </button>
              </div>
            </div>

            <div className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Color Mode
              </span>
              <div className="segmented-track grid grid-cols-3 gap-0.5">
                {colorModeOptions.map((opt) => {
                  const Icon = opt.icon;
                  const active = colorMode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setColorMode(opt.value)}
                      className={cn(
                        'flex items-center justify-center gap-1 py-1.5 px-2 text-[11px] font-medium transition-colors',
                        active
                          ? 'segmented-thumb-active text-[var(--text-primary)]'
                          : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]',
                      )}
                    >
                      <Icon size={12} />
                      <span>{opt.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="pt-1 border-t border-[var(--border-subtle)] flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <Droplets
                  size={14}
                  className={cn(liquidGlass ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]')}
                />
                <div className="min-w-0">
                  <div className="text-xs font-medium text-[var(--text-primary)]">Liquid Glass</div>
                  <div className="text-[10px] text-[var(--text-muted)]">Opt-in translucent surfaces</div>
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={liquidGlass}
                aria-label="Toggle Liquid Glass"
                onClick={toggleLiquidGlass}
                className={cn(
                  'relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors',
                  liquidGlass
                    ? 'bg-[var(--accent)] border-transparent'
                    : 'bg-[var(--bg-inset)] border-[var(--border-default)]',
                )}
              >
                <span
                  className={cn(
                    'pointer-events-none inline-block h-3.5 w-3.5 rounded-full bg-white shadow transition-transform',
                    liquidGlass ? 'translate-x-[18px]' : 'translate-x-[3px]',
                  )}
                />
              </button>
            </div>
          </div>,
          document.body,
        )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigateTab={(tab) => navigateTo({ tab })}
        onSelectSymbol={(sym) => openExplorer(sym, 'overview')}
      />

      <CloudSyncModal
        open={syncModalOpen}
        onClose={() => setSyncModalOpen(false)}
        status={syncStatus}
        onStatusRefresh={fetchSyncStatus}
      />

      {syncToast && (
        <div className="fixed bottom-4 right-4 z-50 px-3.5 py-2 rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-primary)] text-xs font-semibold shadow-xl">
          {syncToast}
        </div>
      )}

      <main ref={mainScrollRef} className="flex-1 overflow-y-auto min-w-0 app-scroll bg-[var(--bg-canvas)]">
        <div className="max-w-[1600px] w-full mx-auto px-4 sm:px-6 py-4 space-y-5 min-h-full flex flex-col">
          <div className="flex-1 space-y-5 min-w-0">
            {activeTab !== 'coverage' && activeTab !== 'downloader' && activeTab !== 'system' && (
              <CompactPipelineBanner
                pipelineJobs={globalOps.pipelineJobs}
                onOpenHub={(hub) => navigateTo({ tab: hub })}
              />
            )}
            {activeTab === 'dashboard' && (
              <Dashboard
                onExplore={(sym) => openExplorer(sym, 'overview')}
                onOpenOptimizer={() => navigateTo({ tab: 'optimizer' })}
              />
            )}
            {activeTab === 'explorer' && (
              <CompanyExplorer
                initialSymbol={explorerTarget.symbol}
                initialTab={explorerTarget.tab}
                onOpenMethodology={() => navigateTo({ tab: 'methodology' })}
                onSymbolChange={(sym, tab) => openExplorer(sym, tab)}
                onSubTabChange={(tab) =>
                  setExplorerTarget((prev) => ({ ...prev, tab }))
                }
              />
            )}
            {activeTab === 'recommendations' && (
              <RecommendationsPage
                onSelectSymbol={(sym, tab) => openExplorer(sym, tab || 'signal')}
                onOpenOptimizer={() => navigateTo({ tab: 'optimizer' })}
              />
            )}
            {activeTab === 'coverage' && (
              <DataCoveragePage
                onOpenExplorer={(sym) => openExplorer(sym, 'financials')}
                onOpenDownloader={(syms) => {
                  setDownloaderSymbols(syms && syms.length > 0 ? [...syms] : undefined);
                  navigateTo({ tab: 'downloader' });
                }}
                onNavigateHub={(hub) => navigateTo({ tab: hub })}
              />
            )}
            {activeTab === 'downloader' && (
              <ReportDownloaderPage
                initialSymbols={downloaderSymbols}
                onOpenCoverage={() => navigateTo({ tab: 'coverage' })}
                onNavigateHub={(hub) => navigateTo({ tab: hub })}
              />
            )}
            {activeTab === 'label_review' && <LabelReviewPage />}
            {activeTab === 'portfolio' && (
              <PortfolioPage onSelectSymbol={(sym) => openExplorer(sym, 'signal')} />
            )}
            {activeTab === 'optimizer' && (
              <PortfolioOptimizerPage onSelectSymbol={(sym) => openExplorer(sym, 'signal')} />
            )}
            {activeTab === 'backtest' && <BacktestPage />}
            {activeTab === 'system' && <SystemPage />}
            {activeTab === 'methodology' && <MethodologyPage />}
          </div>

          <footer
            className={`${t.card} px-4 py-2.5 flex flex-col md:flex-row items-center justify-between gap-2 text-[10px] shrink-0`}
          >
            <span className={`font-mono uppercase font-bold ${t.heading}`}>
              CSE Deep Analyzer • Local Python &amp; SQLite Edition
            </span>
            <span className={`text-center md:text-right ${t.muted}`}>
              Rule-based educational research tool for personal use only, not licensed investment advice. Data is delayed and from unofficial sources; verify with official CSE and company filings.
            </span>
          </footer>
        </div>
      </main>

      <FloatingScrollButtons scrollContainerRef={mainScrollRef} />
    </div>
    </TagExplainerProvider>
  );
}
