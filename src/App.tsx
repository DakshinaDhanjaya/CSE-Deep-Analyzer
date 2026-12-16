import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Award,
  BookOpen,
  Briefcase,
  Building2,
  ChevronLeft,
  Cpu,
  Database,
  Download,
  Layers,
  LayoutDashboard,
  Moon,
  Sun,
  Tags,
} from 'lucide-react';
import BacktestPage from './components/BacktestPage.js';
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

type ExplorerTab = 'overview' | 'signal' | 'technical' | 'financials' | 'ingest' | 'valuation';

interface NavEntry {
  tab: NavTab;
  symbol?: string;
  explorerTab?: ExplorerTab;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('dashboard');
  const [explorerTarget, setExplorerTarget] = useState<{
    symbol?: string;
    tab?: ExplorerTab;
  }>({});
  const [navHistory, setNavHistory] = useState<NavEntry[]>([]);
  const [theme, toggleTheme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);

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
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [goBack]);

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

  return (
    <div className={`h-screen overflow-hidden font-sans flex flex-col ${t.pageBg}`}>
      <nav
        className={`border-b backdrop-blur px-4 py-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 shrink-0 ${
          isDark
            ? 'bg-[#0B0F19]/95 border-slate-800/80 text-slate-100'
            : 'bg-white/95 border-slate-200 text-slate-900 shadow-sm'
        }`}
      >
        <div className="order-1 flex items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={goBack}
            disabled={!prevEntry}
            aria-label={prevTooltip}
            title={prevTooltip}
            className={cn(
              'inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-medium backdrop-blur-xl backdrop-saturate-150 transition-all duration-200 ease-out active:scale-[0.96]',
              isDark
                ? 'bg-white/[0.07] hover:bg-white/[0.13] active:bg-white/[0.09] border border-white/15 hover:border-white/25 text-slate-100 shadow-[inset_0_1px_0_0_rgba(255,255,255,0.32),0_8px_20px_-6px_rgba(0,0,0,0.55)]'
                : 'bg-slate-900/[0.05] hover:bg-slate-900/[0.10] active:bg-slate-900/[0.08] border border-slate-900/15 hover:border-slate-900/25 text-slate-800 shadow-[inset_0_1px_0_0_rgba(255,255,255,0.8),0_6px_16px_-6px_rgba(15,23,42,0.18)]',
              !prevEntry && 'opacity-40 pointer-events-none'
            )}
          >
            <ChevronLeft size={14} className="-ml-0.5" />
            <span>Back</span>
          </button>
          <div className="p-1.5 rounded-lg bg-blue-600 text-white">
            <LayoutDashboard size={16} />
          </div>
          <h1 className="text-sm font-bold tracking-tight uppercase whitespace-nowrap">
            CSE Deep Analyzer
          </h1>
        </div>

        <button
          type="button"
          onClick={toggleTheme}
          aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          className={`order-2 2xl:order-3 ml-auto shrink-0 p-1.5 rounded-lg border transition-colors ${
            isDark
              ? 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
              : 'bg-slate-100 border-slate-200 text-slate-700 hover:bg-slate-200'
          }`}
        >
          {isDark ? <Sun size={15} /> : <Moon size={15} />}
        </button>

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

      <main className={`flex-1 overflow-y-auto min-w-0 app-scroll ${t.pageBg}`}>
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
    </div>
  );
}
