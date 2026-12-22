import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Award,
  BookOpen,
  Briefcase,
  Building2,
  ChevronLeft,
  Cloud,
  Cpu,
  Database,
  Download,
  Layers,
  LayoutDashboard,
  Moon,
  RefreshCw,
  Sparkles,
  Sun,
  Tags,
} from 'lucide-react';
import BacktestPage from './components/BacktestPage.js';
import CloudSyncModal, { type SyncStatusResponse } from './components/CloudSyncModal.js';
import FloatingScrollButtons from './components/FloatingScrollButtons.js';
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
import { getThemeTokens } from './theme.js';
import { useTheme } from './lib/theme.js';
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
const LIQUID_GLASS_KEY = 'cse_liquid_glass';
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
  const [navHistory, setNavHistory] = useState<NavEntry[]>(() => readInitialNavHistory());
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null);
  const [quickSyncing, setQuickSyncing] = useState(false);
  const [syncToast, setSyncToast] = useState<string | null>(null);
  const mainScrollRef = useRef<HTMLElement>(null);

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
    const onKeyDown = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || !e.shiftKey || e.key.toLowerCase() !== 's') return;
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      e.preventDefault();
      setSyncModalOpen(true);
    };
    window.addEventListener('cse:sync-dirty', onDirty);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('cse:sync-dirty', onDirty);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [fetchSyncStatus]);
  const [isGlassTheme, setIsGlassTheme] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(LIQUID_GLASS_KEY) !== 'false';
    } catch {
      return true;
    }
  });
  const [theme, toggleTheme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);

  useEffect(() => {
    document.documentElement.classList.toggle('liquid-glass', isGlassTheme);
    try {
      window.localStorage.setItem(LIQUID_GLASS_KEY, String(isGlassTheme));
    } catch {
      return;
    }
  }, [isGlassTheme]);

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
    [activeTab, explorerTarget.symbol, explorerTarget.tab]
  );

  const openExplorer = (symbol?: string, tab: ExplorerTab = 'overview') => {
    navigateTo({ tab: 'explorer', symbol, explorerTab: tab });
  };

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

  const toolbarBtnClass = isGlassTheme
    ? isDark
      ? 'bg-white/[0.08] hover:bg-white/[0.14] active:bg-white/[0.09] backdrop-blur-2xl backdrop-saturate-[185%] border border-white/20 hover:border-white/30 text-slate-100 shadow-[inset_0_1px_0_0_rgba(255,255,255,0.35),0_8px_24px_-6px_rgba(0,0,0,0.55)]'
      : 'bg-white/75 hover:bg-white/90 active:bg-white/80 backdrop-blur-2xl backdrop-saturate-[185%] border border-white/80 hover:border-slate-300 text-slate-800 shadow-[inset_0_1px_0_0_rgba(255,255,255,0.9),0_8px_20px_-6px_rgba(15,23,42,0.16)]'
    : isDark
      ? 'bg-slate-800/90 hover:bg-slate-700 active:bg-slate-800 border border-slate-700 text-slate-200'
      : 'bg-white hover:bg-slate-100 active:bg-slate-50 border border-slate-300 text-slate-700';

  return (
    <div className={`h-screen overflow-hidden font-sans flex flex-col ${t.pageBg}`}>
      <nav
        className={`glass-header border-b backdrop-blur px-4 py-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 shrink-0 ${
          isDark
            ? 'bg-[#0B0F19]/95 border-slate-800/80 text-slate-100'
            : 'bg-white/95 border-slate-200 text-slate-900 shadow-sm'
        }`}
      >
        <div className="order-1 flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={goBack}
            disabled={!prevEntry}
            aria-label={prevTooltip}
            title={prevTooltip}
            className={cn(
              'relative inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-medium transition-all duration-200 ease-out active:scale-[0.96]',
              toolbarBtnClass,
              !prevEntry && 'opacity-40 pointer-events-none'
            )}
          >
            {isGlassTheme && (
              <span className="pointer-events-none absolute inset-x-2.5 top-0 h-px bg-gradient-to-r from-transparent via-white/45 to-transparent rounded-full" />
            )}
            <ChevronLeft size={14} className="-ml-0.5" />
            <span>Back</span>
          </button>
          <button
            type="button"
            onClick={handleRefresh}
            aria-label="Refresh current view (Alt+R)"
            title="Refresh current view (Alt+R)"
            className={cn(
              'group relative inline-flex items-center justify-center rounded-full p-2 transition-all duration-200 ease-out active:scale-[0.95]',
              toolbarBtnClass
            )}
          >
            {isGlassTheme && (
              <span className="pointer-events-none absolute inset-x-2 top-0 h-px bg-gradient-to-r from-transparent via-white/45 to-transparent rounded-full" />
            )}
            <RefreshCw
              size={13}
              className={cn(
                'transition-transform duration-300',
                isRefreshing ? 'animate-spin' : 'group-hover:rotate-45'
              )}
            />
          </button>
          <div className="p-1.5 rounded-lg bg-blue-600 text-white ml-0.5">
            <LayoutDashboard size={16} />
          </div>
          <h1 className="text-sm font-bold tracking-tight uppercase whitespace-nowrap">
            CSE Deep Analyzer
          </h1>
        </div>

        <div className="order-2 2xl:order-3 ml-auto shrink-0 flex items-center gap-2">
          {syncStatus && syncStatus.total_pending > 0 && (
            <button
              type="button"
              onClick={handleHeaderQuickSync}
              disabled={quickSyncing || !syncStatus.configured}
              title="1-click sync all pending verified rows to Supabase"
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-[11px] font-bold bg-amber-500 hover:bg-amber-400 text-slate-950 transition-colors disabled:opacity-50"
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
              'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-[11px] font-semibold border transition-all duration-200',
              syncStatus && syncStatus.total_failed > 0
                ? 'bg-rose-500/15 border-rose-500/40 text-rose-400 hover:bg-rose-500/25'
                : syncStatus && syncStatus.total_pending > 0
                  ? 'bg-amber-500/15 border-amber-500/40 text-amber-400 hover:bg-amber-500/25'
                  : isDark
                    ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300 hover:bg-emerald-500/25'
                    : 'bg-emerald-50 border-emerald-300 text-emerald-700 hover:bg-emerald-100'
            )}
          >
            <span
              className={cn(
                'w-1.5 h-1.5 rounded-full',
                syncStatus && syncStatus.total_failed > 0
                  ? 'bg-rose-400 animate-pulse'
                  : syncStatus && syncStatus.total_pending > 0
                    ? 'bg-amber-400 animate-pulse'
                    : 'bg-emerald-400'
              )}
            />
            <Cloud size={12} />
            <span className="whitespace-nowrap">
              {syncStatus && syncStatus.total_failed > 0
                ? `Sync Failed (${syncStatus.total_failed})`
                : syncStatus && syncStatus.total_pending > 0
                  ? `Unsynced (${syncStatus.total_pending})`
                  : 'Cloud Synced'}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setIsGlassTheme((prev) => !prev)}
            aria-pressed={isGlassTheme}
            title={isGlassTheme ? 'Disable Apple Liquid Glass UI' : 'Enable Apple Liquid Glass UI'}
            className={cn(
              'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-[11px] font-semibold transition-all duration-200',
              isGlassTheme
                ? isDark
                  ? 'bg-sky-500/20 border border-sky-400/40 text-sky-200 shadow-[inset_0_1px_0_0_rgba(255,255,255,0.28)] hover:bg-sky-500/30'
                  : 'bg-sky-500/15 border border-sky-500/35 text-sky-700 hover:bg-sky-500/25'
                : isDark
                  ? 'bg-slate-800 border border-slate-700 text-slate-400 hover:bg-slate-700 hover:text-slate-200'
                  : 'bg-slate-100 border border-slate-200 text-slate-600 hover:bg-slate-200'
            )}
          >
            <Sparkles size={13} className={isGlassTheme ? 'text-sky-400' : ''} />
            <span>{isGlassTheme ? 'Glass: On' : 'Glass'}</span>
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            className={`p-1.5 rounded-lg border transition-colors ${
              isDark
                ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                : 'bg-slate-100 border-slate-200 text-slate-700 hover:bg-slate-200'
            }`}
          >
            {isDark ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </div>

        <div className="order-3 2xl:order-2 w-full 2xl:w-auto 2xl:flex-1 flex flex-wrap 2xl:flex-nowrap items-center 2xl:justify-center gap-1 min-w-0 text-xs font-semibold uppercase tracking-wide">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                onClick={() => navigateTo({ tab: item.id, symbol: item.id === 'explorer' ? explorerTarget.symbol : undefined, explorerTab: item.id === 'explorer' ? explorerTarget.tab : undefined })}
                className={cn(
                  'flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg transition-colors shrink-0 whitespace-nowrap',
                  activeTab === item.id
                    ? 'bg-blue-600 text-white shadow-sm'
                    : isDark
                      ? 'text-slate-300 hover:bg-slate-800 hover:text-white'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                )}
              >
                <Icon size={13} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      <CloudSyncModal
        open={syncModalOpen}
        onClose={() => setSyncModalOpen(false)}
        status={syncStatus}
        onStatusRefresh={fetchSyncStatus}
      />

      {syncToast && (
        <div className="fixed bottom-4 right-4 z-50 px-3.5 py-2 rounded-lg border border-slate-700 bg-slate-900/95 text-slate-100 text-xs font-semibold shadow-xl">
          {syncToast}
        </div>
      )}

      <main ref={mainScrollRef} className={`flex-1 overflow-y-auto min-w-0 app-scroll ${t.pageBg}`}>
        <div className="max-w-[1600px] w-full mx-auto px-4 sm:px-6 py-4 space-y-5 min-h-full flex flex-col">
          <div className="flex-1 space-y-5 min-w-0">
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
              <RecommendationsPage onSelectSymbol={(sym, tab) => openExplorer(sym, tab || 'signal')} />
            )}
            {activeTab === 'coverage' && (
              <DataCoveragePage onOpenExplorer={(sym) => openExplorer(sym, 'financials')} />
            )}
            {activeTab === 'downloader' && <ReportDownloaderPage />}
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
  );
}
