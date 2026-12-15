import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertCircle, Maximize2, Minimize2, RotateCcw, Search, SlidersHorizontal, Sparkles } from 'lucide-react';
import { getBadgeClass, useThemeTokens } from '../theme.js';

export interface IndicatorConfig {
  ema: { enabled: boolean; periods: string };
  sma: { enabled: boolean; periods: string };
  adx: { enabled: boolean; length: number };
  ichimoku: { enabled: boolean; conversion: number; base: number; spanB: number };
  supertrend: { enabled: boolean; length: number; multiplier: number };
  rsi: { enabled: boolean; length: number; overbought: number; oversold: number };
  macd: { enabled: boolean; fast: number; slow: number; signal: number };
  stochastic: { enabled: boolean; kLength: number; dLength: number; smooth: number };
  bb: { enabled: boolean; length: number; stdDev: number };
  atr: { enabled: boolean; length: number };
  volumeObv: { enabled: boolean };
  vwap: { enabled: boolean };
}

export const DEFAULT_INDICATOR_CONFIG: IndicatorConfig = {
  ema: { enabled: true, periods: '9, 21, 50, 200' },
  sma: { enabled: true, periods: '50, 200' },
  adx: { enabled: false, length: 14 },
  ichimoku: { enabled: false, conversion: 9, base: 26, spanB: 52 },
  supertrend: { enabled: false, length: 10, multiplier: 3 },
  rsi: { enabled: true, length: 14, overbought: 70, oversold: 30 },
  macd: { enabled: true, fast: 12, slow: 26, signal: 9 },
  stochastic: { enabled: false, kLength: 14, dLength: 3, smooth: 3 },
  bb: { enabled: true, length: 20, stdDev: 2 },
  atr: { enabled: true, length: 14 },
  volumeObv: { enabled: true },
  vwap: { enabled: false },
};

const STORAGE_KEY = 'cse_technical_indicator_config_v1';

type IndicatorCategory = 'All' | 'Trend' | 'Momentum' | 'Volatility' | 'Volume';
type IndicatorKey = keyof IndicatorConfig;

interface IndicatorMeta {
  key: IndicatorKey;
  label: string;
  category: Exclude<IndicatorCategory, 'All'>;
  description: string;
}

const INDICATOR_CATALOG: IndicatorMeta[] = [
  { key: 'ema', label: 'EMA (Exponential MA)', category: 'Trend', description: 'Fast/medium/slow exponential moving averages' },
  { key: 'sma', label: 'SMA (Simple MA)', category: 'Trend', description: 'Classic 50/200-day trend benchmarks' },
  { key: 'adx', label: 'ADX (Trend Strength)', category: 'Trend', description: 'Average Directional Index trend strength' },
  { key: 'ichimoku', label: 'Ichimoku Cloud', category: 'Trend', description: 'Tenkan, Kijun & Senkou Span B cloud' },
  { key: 'supertrend', label: 'SuperTrend', category: 'Trend', description: 'ATR-based trailing trend flip levels' },
  { key: 'rsi', label: 'RSI', category: 'Momentum', description: 'Relative Strength Index overbought/oversold' },
  { key: 'macd', label: 'MACD', category: 'Momentum', description: 'Trend-following momentum convergence/divergence' },
  { key: 'stochastic', label: 'Stochastic Oscillator', category: 'Momentum', description: '%K / %D momentum range oscillator' },
  { key: 'bb', label: 'Bollinger Bands', category: 'Volatility', description: 'Standard deviation price envelope' },
  { key: 'atr', label: 'ATR (Volatility)', category: 'Volatility', description: 'Average True Range stop & risk sizing' },
  { key: 'volumeObv', label: 'Volume & OBV', category: 'Volume', description: 'Bar volume + On-Balance Volume accumulation' },
  { key: 'vwap', label: 'VWAP', category: 'Volume', description: 'Volume-Weighted Average Price anchor' },
];

const STRATEGY_PRESETS: Array<{ id: string; label: string; enabled: IndicatorKey[] }> = [
  { id: 'trend', label: 'Trend & Breakout', enabled: ['ema', 'sma', 'adx', 'supertrend', 'volumeObv'] },
  { id: 'swing', label: 'Swing Momentum', enabled: ['ema', 'rsi', 'macd', 'stochastic', 'bb'] },
  { id: 'volatility', label: 'Volatility & Risk', enabled: ['bb', 'atr', 'ema', 'vwap'] },
  { id: 'volume', label: 'Volume Flow', enabled: ['volumeObv', 'vwap', 'ema', 'rsi'] },
  { id: 'all_pro', label: 'All Pro', enabled: INDICATOR_CATALOG.map((m) => m.key) },
];

export function loadSavedIndicatorConfig(): IndicatorConfig {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_INDICATOR_CONFIG;
    const parsed = JSON.parse(raw);
    return {
      ema: { ...DEFAULT_INDICATOR_CONFIG.ema, ...(parsed?.ema || {}) },
      sma: { ...DEFAULT_INDICATOR_CONFIG.sma, ...(parsed?.sma || {}) },
      adx: { ...DEFAULT_INDICATOR_CONFIG.adx, ...(parsed?.adx || {}) },
      ichimoku: { ...DEFAULT_INDICATOR_CONFIG.ichimoku, ...(parsed?.ichimoku || {}) },
      supertrend: { ...DEFAULT_INDICATOR_CONFIG.supertrend, ...(parsed?.supertrend || {}) },
      rsi: { ...DEFAULT_INDICATOR_CONFIG.rsi, ...(parsed?.rsi || {}) },
      macd: { ...DEFAULT_INDICATOR_CONFIG.macd, ...(parsed?.macd || {}) },
      stochastic: { ...DEFAULT_INDICATOR_CONFIG.stochastic, ...(parsed?.stochastic || {}) },
      bb: { ...DEFAULT_INDICATOR_CONFIG.bb, ...(parsed?.bb || {}) },
      atr: { ...DEFAULT_INDICATOR_CONFIG.atr, ...(parsed?.atr || {}) },
      volumeObv: { ...DEFAULT_INDICATOR_CONFIG.volumeObv, ...(parsed?.volumeObv || {}) },
      vwap: { ...DEFAULT_INDICATOR_CONFIG.vwap, ...(parsed?.vwap || {}) },
    };
  } catch {
    return DEFAULT_INDICATOR_CONFIG;
  }
}

export function saveIndicatorConfig(cfg: IndicatorConfig): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(cfg));
  } catch {
    return;
  }
}

function parsePeriods(raw: string, fallback: number[]): number[] {
  const nums = raw
    .split(',')
    .map((s) => Number(s.trim()))
    .filter((n) => Number.isFinite(n) && n >= 2 && n <= 500);
  return nums.length > 0 ? nums.slice(0, 4) : fallback;
}

function resolveTradingViewSymbol(symbol: string, tvTicker?: string | null): string {
  const explicit = (tvTicker || '').trim().toUpperCase();
  if (explicit) return explicit;
  const clean = symbol.trim().toUpperCase();
  if (!clean) return '';
  if (clean.includes(':')) return clean;
  return `CSELK:${clean}`;
}

declare global {
  interface Window {
    TradingView?: {
      widget: new (options: Record<string, unknown>) => unknown;
    };
  }
}

interface TradingViewTechnicalChartProps {
  symbol: string;
  tvTicker?: string | null;
  config: IndicatorConfig;
  onChangeConfig: (next: IndicatorConfig) => void;
  onResetConfig: () => void;
}

export default function TradingViewTechnicalChart({
  symbol,
  tvTicker,
  config,
  onChangeConfig,
  onResetConfig,
}: TradingViewTechnicalChartProps) {
  const t = useThemeTokens();
  const theme = t.isDark ? 'dark' : 'light';
  const inputCls = `${t.input} text-[11px] px-1.5 py-0.5`;
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const reactId = useId().replace(/:/g, '_');
  const containerId = `tv_chart_${reactId}`;
  const [showCustomizer, setShowCustomizer] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState<IndicatorCategory>('All');
  const [methodSearch, setMethodSearch] = useState('');
  const [isFullDisplay, setIsFullDisplay] = useState(false);
  const [widgetState, setWidgetState] = useState<'loading' | 'ready' | 'fallback'>('loading');

  const tvSymbol = useMemo(() => resolveTradingViewSymbol(symbol, tvTicker), [symbol, tvTicker]);

  const studiesPayload = useMemo(() => {
    const studies: string[] = [];
    const overrides: Record<string, unknown> = {};

    if (config.ema.enabled) {
      const emaPeriods = parsePeriods(config.ema.periods, [9, 21, 50, 200]);
      emaPeriods.forEach(() => studies.push('MAExp@tv-basicstudies'));
      if (emaPeriods[0] != null) overrides['moving average exponential.length'] = emaPeriods[0];
    }
    if (config.sma.enabled) {
      const smaPeriods = parsePeriods(config.sma.periods, [50, 200]);
      smaPeriods.forEach(() => studies.push('MASimple@tv-basicstudies'));
      if (smaPeriods[0] != null) overrides['moving average.length'] = smaPeriods[0];
    }
    if (config.adx.enabled) {
      studies.push('ADX@tv-basicstudies');
      overrides['average directional index.length'] = config.adx.length;
    }
    if (config.ichimoku.enabled) {
      studies.push('IchimokuCloud@tv-basicstudies');
      overrides['ichimoku cloud.conversion line length'] = config.ichimoku.conversion;
      overrides['ichimoku cloud.base line length'] = config.ichimoku.base;
      overrides['ichimoku cloud.lagging span 2 length'] = config.ichimoku.spanB;
    }
    if (config.supertrend.enabled) {
      studies.push('SuperTrend@tv-basicstudies');
      overrides['supertrend.atr length'] = config.supertrend.length;
      overrides['supertrend.factor'] = config.supertrend.multiplier;
    }
    if (config.bb.enabled) {
      studies.push('BB@tv-basicstudies');
      overrides['bollinger bands.length'] = config.bb.length;
      overrides['bollinger bands.stddev'] = config.bb.stdDev;
    }
    if (config.rsi.enabled) {
      studies.push('RSI@tv-basicstudies');
      overrides['relative strength index.length'] = config.rsi.length;
      overrides['relative strength index.upperlimit'] = config.rsi.overbought;
      overrides['relative strength index.lowerlimit'] = config.rsi.oversold;
    }
    if (config.macd.enabled) {
      studies.push('MACD@tv-basicstudies');
      overrides['macd.fast length'] = config.macd.fast;
      overrides['macd.slow length'] = config.macd.slow;
      overrides['macd.signal length'] = config.macd.signal;
    }
    if (config.stochastic.enabled) {
      studies.push('Stochastic@tv-basicstudies');
      overrides['stochastic.%k length'] = config.stochastic.kLength;
      overrides['stochastic.%d length'] = config.stochastic.dLength;
      overrides['stochastic.%k smoothing'] = config.stochastic.smooth;
    }
    if (config.atr.enabled) {
      studies.push('ATR@tv-basicstudies');
      overrides['average true range.length'] = config.atr.length;
    }
    if (config.volumeObv.enabled) {
      studies.push('Volume@tv-basicstudies');
      studies.push('OBV@tv-basicstudies');
    }
    if (config.vwap.enabled) {
      studies.push('VWAP@tv-basicstudies');
    }

    return { studies, overrides };
  }, [config]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isFullDisplay) {
        setIsFullDisplay(false);
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        }
      }
    };
    const handleFullscreenChange = () => {
      if (!document.fullscreenElement && isFullDisplay) {
        setIsFullDisplay(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    document.addEventListener('fullscreenchange', handleFullscreenChange);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.removeEventListener('fullscreenchange', handleFullscreenChange);
    };
  }, [isFullDisplay]);

  const toggleFullDisplay = async () => {
    if (isFullDisplay) {
      setIsFullDisplay(false);
      if (document.fullscreenElement) {
        try {
          await document.exitFullscreen();
        } catch {
          return;
        }
      }
      return;
    }
    setIsFullDisplay(true);
    if (wrapperRef.current?.requestFullscreen) {
      try {
        await wrapperRef.current.requestFullscreen();
      } catch {
        return;
      }
    }
  };

  const applyPreset = (enabledKeys: IndicatorKey[]) => {
    const enabledSet = new Set(enabledKeys);
    onChangeConfig({
      ema: { ...config.ema, enabled: enabledSet.has('ema') },
      sma: { ...config.sma, enabled: enabledSet.has('sma') },
      adx: { ...config.adx, enabled: enabledSet.has('adx') },
      ichimoku: { ...config.ichimoku, enabled: enabledSet.has('ichimoku') },
      supertrend: { ...config.supertrend, enabled: enabledSet.has('supertrend') },
      rsi: { ...config.rsi, enabled: enabledSet.has('rsi') },
      macd: { ...config.macd, enabled: enabledSet.has('macd') },
      stochastic: { ...config.stochastic, enabled: enabledSet.has('stochastic') },
      bb: { ...config.bb, enabled: enabledSet.has('bb') },
      atr: { ...config.atr, enabled: enabledSet.has('atr') },
      volumeObv: { ...config.volumeObv, enabled: enabledSet.has('volumeObv') },
      vwap: { ...config.vwap, enabled: enabledSet.has('vwap') },
    });
  };

  const filteredCatalog = useMemo(() => {
    const q = methodSearch.trim().toLowerCase();
    return INDICATOR_CATALOG.filter((item) => {
      if (categoryFilter !== 'All' && item.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        item.label.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q)
      );
    });
  }, [categoryFilter, methodSearch]);

  useEffect(() => {
    if (!tvSymbol) return;
    let cancelled = false;
    setWidgetState('loading');

    const mountWidget = () => {
      if (cancelled || !containerRef.current || !window.TradingView?.widget) {
        return false;
      }
      containerRef.current.innerHTML = '';
      try {
        new window.TradingView.widget({
          autosize: true,
          symbol: tvSymbol,
          interval: 'D',
          timezone: 'Asia/Colombo',
          theme: theme === 'dark' ? 'dark' : 'light',
          style: '1',
          locale: 'en',
          enable_publishing: false,
          allow_symbol_change: true,
          hide_side_toolbar: false,
          container_id: containerId,
          studies: studiesPayload.studies,
          studies_overrides: studiesPayload.overrides,
        });
        setWidgetState('ready');
        return true;
      } catch {
        setWidgetState('fallback');
        return false;
      }
    };

    if (window.TradingView?.widget) {
      mountWidget();
      return () => {
        cancelled = true;
      };
    }

    const existingScript = document.querySelector<HTMLScriptElement>('script[data-tv-widget="true"]');
    const timeoutId = window.setTimeout(() => {
      if (!cancelled && !window.TradingView?.widget) {
        setWidgetState('fallback');
      }
    }, 6000);

    const handleLoad = () => {
      window.clearTimeout(timeoutId);
      if (!mountWidget() && !cancelled) {
        setWidgetState('fallback');
      }
    };
    const handleError = () => {
      window.clearTimeout(timeoutId);
      if (!cancelled) {
        setWidgetState('fallback');
      }
    };

    if (existingScript) {
      existingScript.addEventListener('load', handleLoad);
      existingScript.addEventListener('error', handleError);
      return () => {
        cancelled = true;
        window.clearTimeout(timeoutId);
        existingScript.removeEventListener('load', handleLoad);
        existingScript.removeEventListener('error', handleError);
      };
    }

    const script = document.createElement('script');
    script.src = 'https://s3.tradingview.com/tv.js';
    script.async = true;
    script.dataset.tvWidget = 'true';
    script.addEventListener('load', handleLoad);
    script.addEventListener('error', handleError);
    document.head.appendChild(script);

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
      script.removeEventListener('load', handleLoad);
      script.removeEventListener('error', handleError);
    };
  }, [containerId, studiesPayload, theme, tvSymbol]);

  const activeMethodsCount = INDICATOR_CATALOG.filter((m) => config[m.key].enabled).length;

  return (
    <div
      ref={wrapperRef}
      className={
        isFullDisplay
          ? `fixed inset-0 z-50 ${t.pageBg} flex flex-col border ${t.isDark ? 'border-slate-700' : 'border-slate-300'} shadow-2xl overflow-auto`
          : `${t.card} overflow-hidden`
      }
    >
      <div className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2 ${t.cardHeader}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`text-[11px] font-bold uppercase ${t.textHeading}`}>TradingView Chart</span>
          <span className={`px-1.5 py-0.5 text-[10px] font-mono font-bold rounded ${getBadgeClass('blue', t.isDark)}`}>
            {tvSymbol || '-'}
          </span>
          <span className={`text-[10px] font-mono ${t.textMuted}`}>
            Methods: {activeMethodsCount}/{INDICATOR_CATALOG.length} ({studiesPayload.studies.length} studies)
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowCustomizer((v) => !v)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-bold uppercase ${
              showCustomizer ? `${t.tabActive} rounded-lg` : t.secondaryBtn
            }`}
          >
            <SlidersHorizontal size={12} />
            Custom Indicator Methods
          </button>
          <button
            type="button"
            onClick={onResetConfig}
            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
          >
            <RotateCcw size={12} />
            Reset Defaults
          </button>
          <button
            type="button"
            onClick={toggleFullDisplay}
            className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-bold uppercase ${
              isFullDisplay ? t.secondaryBtn : t.primaryBtn
            }`}
          >
            {isFullDisplay ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
            {isFullDisplay ? 'Exit Full Display' : 'Full Display'}
          </button>
        </div>
      </div>

      {showCustomizer && (
        <div className={`p-3 ${t.isDark ? 'bg-slate-900/50 border-b border-slate-700/70' : 'bg-slate-50 border-b border-slate-200'} space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`inline-flex items-center gap-1 text-[10px] font-bold uppercase ${t.textMuted} mr-1`}>
                <Sparkles size={11} />
                Presets:
              </span>
              {STRATEGY_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => applyPreset(preset.enabled)}
                  className={`px-2 py-1 text-[10px] font-bold uppercase ${t.secondaryBtn}`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className={`flex border rounded-lg overflow-hidden ${t.isDark ? 'border-slate-700 bg-slate-950' : 'border-slate-300 bg-white'}`}>
                {(['All', 'Trend', 'Momentum', 'Volatility', 'Volume'] as IndicatorCategory[]).map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setCategoryFilter(cat)}
                    className={`px-2 py-1 text-[10px] font-bold uppercase ${
                      categoryFilter === cat ? t.tabActive : t.tabInactive
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
              <div className="relative">
                <Search size={12} className={`absolute left-2 top-2 ${t.textMuted}`} />
                <input
                  type="text"
                  value={methodSearch}
                  onChange={(e) => setMethodSearch(e.target.value)}
                  placeholder="Filter methods..."
                  className={`${t.input} pl-6 pr-2 py-1 text-[11px] w-36`}
                />
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5 text-[11px] font-mono">
            {filteredCatalog.map((meta) => {
              const isEnabled = config[meta.key].enabled;
              return (
                <div
                  key={meta.key}
                  className={`border rounded-lg p-2.5 space-y-2 transition-colors ${
                    isEnabled
                      ? t.isDark
                        ? 'bg-slate-900 border-blue-500/50'
                        : 'bg-white border-blue-300'
                      : t.subCard
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className={`font-bold ${t.textPrimary} text-[10px] uppercase`}>{meta.label}</span>
                        <span className={`px-1 py-0 text-[8px] uppercase rounded ${getBadgeClass('slate', t.isDark)}`}>
                          {meta.category}
                        </span>
                      </div>
                      <p className={`text-[9px] ${t.textMuted} font-sans mt-0.5`}>{meta.description}</p>
                    </div>
                    <input
                      type="checkbox"
                      checked={isEnabled}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        onChangeConfig({
                          ...config,
                          [meta.key]: { ...config[meta.key], enabled: checked },
                        });
                      }}
                      className="mt-0.5 h-3.5 w-3.5 accent-blue-600 cursor-pointer"
                    />
                  </div>

                  {meta.key === 'ema' && (
                    <input
                      type="text"
                      value={config.ema.periods}
                      onChange={(e) =>
                        onChangeConfig({ ...config, ema: { ...config.ema, periods: e.target.value } })
                      }
                      className={`w-full ${t.input} px-2 py-1 text-[11px]`}
                      placeholder="9, 21, 50, 200"
                    />
                  )}

                  {meta.key === 'sma' && (
                    <input
                      type="text"
                      value={config.sma.periods}
                      onChange={(e) =>
                        onChangeConfig({ ...config, sma: { ...config.sma, periods: e.target.value } })
                      }
                      className={`w-full ${t.input} px-2 py-1 text-[11px]`}
                      placeholder="50, 200"
                    />
                  )}

                  {meta.key === 'adx' && (
                    <div className="flex items-center gap-2">
                      <span className={`text-[10px] ${t.textMuted}`}>Length</span>
                      <input
                        type="number"
                        min={2}
                        max={100}
                        value={config.adx.length}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            adx: { ...config.adx, length: Math.max(2, Number(e.target.value) || 14) },
                          })
                        }
                        className={`w-20 ${inputCls}`}
                      />
                    </div>
                  )}

                  {meta.key === 'ichimoku' && (
                    <div className="grid grid-cols-3 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="Conversion"
                        value={config.ichimoku.conversion}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            ichimoku: { ...config.ichimoku, conversion: Math.max(2, Number(e.target.value) || 9) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={2}
                        max={200}
                        title="Base"
                        value={config.ichimoku.base}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            ichimoku: { ...config.ichimoku, base: Math.max(2, Number(e.target.value) || 26) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={2}
                        max={300}
                        title="Span B"
                        value={config.ichimoku.spanB}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            ichimoku: { ...config.ichimoku, spanB: Math.max(2, Number(e.target.value) || 52) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'supertrend' && (
                    <div className="grid grid-cols-2 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="ATR Length"
                        value={config.supertrend.length}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            supertrend: { ...config.supertrend, length: Math.max(2, Number(e.target.value) || 10) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={1}
                        max={10}
                        step={0.5}
                        title="Multiplier"
                        value={config.supertrend.multiplier}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            supertrend: { ...config.supertrend, multiplier: Math.max(1, Number(e.target.value) || 3) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'rsi' && (
                    <div className="grid grid-cols-3 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="Length"
                        value={config.rsi.length}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            rsi: { ...config.rsi, length: Math.max(2, Number(e.target.value) || 14) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={50}
                        max={95}
                        title="Overbought"
                        value={config.rsi.overbought}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            rsi: { ...config.rsi, overbought: Math.min(95, Number(e.target.value) || 70) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={5}
                        max={50}
                        title="Oversold"
                        value={config.rsi.oversold}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            rsi: { ...config.rsi, oversold: Math.max(5, Number(e.target.value) || 30) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'macd' && (
                    <div className="grid grid-cols-3 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="Fast"
                        value={config.macd.fast}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            macd: { ...config.macd, fast: Math.max(2, Number(e.target.value) || 12) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={2}
                        max={200}
                        title="Slow"
                        value={config.macd.slow}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            macd: { ...config.macd, slow: Math.max(2, Number(e.target.value) || 26) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="Signal"
                        value={config.macd.signal}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            macd: { ...config.macd, signal: Math.max(2, Number(e.target.value) || 9) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'stochastic' && (
                    <div className="grid grid-cols-3 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={100}
                        title="%K Length"
                        value={config.stochastic.kLength}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            stochastic: { ...config.stochastic, kLength: Math.max(2, Number(e.target.value) || 14) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={1}
                        max={50}
                        title="%D Length"
                        value={config.stochastic.dLength}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            stochastic: { ...config.stochastic, dLength: Math.max(1, Number(e.target.value) || 3) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={1}
                        max={50}
                        title="Smooth"
                        value={config.stochastic.smooth}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            stochastic: { ...config.stochastic, smooth: Math.max(1, Number(e.target.value) || 3) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'bb' && (
                    <div className="grid grid-cols-2 gap-1">
                      <input
                        type="number"
                        min={2}
                        max={200}
                        title="Length"
                        value={config.bb.length}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            bb: { ...config.bb, length: Math.max(2, Number(e.target.value) || 20) },
                          })
                        }
                        className={inputCls}
                      />
                      <input
                        type="number"
                        min={0.5}
                        max={5}
                        step={0.5}
                        title="StdDev"
                        value={config.bb.stdDev}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            bb: { ...config.bb, stdDev: Math.max(0.5, Number(e.target.value) || 2) },
                          })
                        }
                        className={inputCls}
                      />
                    </div>
                  )}

                  {meta.key === 'atr' && (
                    <div className="flex items-center gap-2">
                      <span className={`text-[10px] ${t.textMuted}`}>Length</span>
                      <input
                        type="number"
                        min={2}
                        max={100}
                        value={config.atr.length}
                        onChange={(e) =>
                          onChangeConfig({
                            ...config,
                            atr: { ...config.atr, length: Math.max(2, Number(e.target.value) || 14) },
                          })
                        }
                        className={`w-20 ${inputCls}`}
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {widgetState === 'fallback' ? (
        <div className={`p-4 ${getBadgeClass('amber', t.isDark)} border-t text-xs flex items-start gap-2`}>
          <AlertCircle size={15} className="shrink-0 mt-0.5" />
          <div>
            <p className="font-bold uppercase text-[11px]">
              TradingView external chart unavailable for {tvSymbol}
            </p>
            <p className="text-[11px] mt-0.5">
              External TradingView widget script or symbol feed could not be loaded in this environment. Local DB technical indicators and 4-dimension confluence metrics remain active below.
            </p>
          </div>
        </div>
      ) : (
        <div className={isFullDisplay ? 'relative w-full flex-1 min-h-[75vh]' : 'relative w-full h-[460px]'}>
          {widgetState === 'loading' && (
            <div className={`absolute inset-0 flex items-center justify-center ${t.isDark ? 'bg-slate-950/70' : 'bg-slate-50/70'} text-[11px] font-mono ${t.textMuted} pointer-events-none`}>
              Loading TradingView chart for {tvSymbol}...
            </div>
          )}
          <div id={containerId} ref={containerRef} className="w-full h-full" />
        </div>
      )}
    </div>
  );
}
