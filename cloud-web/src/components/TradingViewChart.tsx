import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertCircle, ExternalLink, Maximize2, Minimize2 } from 'lucide-react';
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { PriceDaily } from '../types.ts';
import { buildTvStudies, getTradingViewExternalUrl, resolveTradingViewSymbol, type TvStudyPreset } from '../lib/tradingView.ts';
import { fmtNum } from '../lib/format.ts';

declare global {
  interface Window {
    TradingView?: {
      widget: new (cfg: Record<string, unknown>) => unknown;
    };
  }
}

type ChartMode = 'tv_chart' | 'tv_gauge' | 'db_chart';
type TvInterval = 'D' | 'W' | 'M' | '60';

interface TradingViewChartProps {
  symbol: string;
  tvTicker?: string | null;
  prices: PriceDaily[];
  entryLow?: number | null;
  entryHigh?: number | null;
  stopLoss?: number | null;
  targetPrice?: number | null;
  fairValue?: number | null;
}

export default function TradingViewChart({
  symbol,
  tvTicker,
  prices,
  entryLow,
  entryHigh,
  stopLoss,
  targetPrice,
  fairValue,
}: TradingViewChartProps) {
  const rawId = useId();
  const containerId = `tv_chart_${rawId.replace(/[^a-zA-Z0-9_]/g, '_')}`;
  const chartRef = useRef<HTMLDivElement>(null);
  const gaugeRef = useRef<HTMLDivElement>(null);

  const [mode, setMode] = useState<ChartMode>('tv_chart');
  const [interval, setInterval] = useState<TvInterval>('D');
  const [preset, setPreset] = useState<TvStudyPreset>('core');
  const [expanded, setExpanded] = useState(false);
  const [widgetState, setWidgetState] = useState<'loading' | 'ready' | 'fallback'>('loading');
  const [isDark, setIsDark] = useState<boolean>(() =>
    typeof document !== 'undefined' ? document.documentElement.classList.contains('dark') : true,
  );

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const root = document.documentElement;
    const sync = () => setIsDark(root.classList.contains('dark'));
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ['class'] });
    return () => observer.disconnect();
  }, []);

  const tvSymbol = useMemo(() => resolveTradingViewSymbol(symbol, tvTicker), [symbol, tvTicker]);
  const externalUrl = useMemo(() => getTradingViewExternalUrl(symbol, tvTicker), [symbol, tvTicker]);
  const studiesPayload = useMemo(() => buildTvStudies(preset), [preset]);
  const isMobileViewport = typeof window !== 'undefined' ? window.innerWidth < 640 : false;

  // Mount TradingView Advanced Chart widget
  useEffect(() => {
    if (mode !== 'tv_chart' || !tvSymbol) return;
    let cancelled = false;
    setWidgetState('loading');

    const mount = () => {
      if (cancelled || !chartRef.current || !window.TradingView?.widget) return false;
      chartRef.current.innerHTML = '';
      try {
        new window.TradingView.widget({
          autosize: true,
          symbol: tvSymbol,
          interval,
          timezone: 'Asia/Colombo',
          theme: isDark ? 'dark' : 'light',
          style: '1',
          locale: 'en',
          backgroundColor: isDark ? '#0b0f19' : '#ffffff',
          gridColor: isDark ? 'rgba(148, 163, 184, 0.08)' : 'rgba(15, 23, 42, 0.08)',
          enable_publishing: false,
          allow_symbol_change: true,
          hide_side_toolbar: isMobileViewport,
          container_id: containerId,
          studies: studiesPayload.studies,
          ...(Object.keys(studiesPayload.overrides).length > 0
            ? { studies_overrides: studiesPayload.overrides }
            : {}),
        });
        setWidgetState('ready');
        return true;
      } catch {
        setWidgetState('fallback');
        return false;
      }
    };

    if (window.TradingView?.widget) {
      mount();
      return () => {
        cancelled = true;
        if (chartRef.current) chartRef.current.innerHTML = '';
      };
    }

    const existing = document.querySelector<HTMLScriptElement>('script[data-tv-widget="true"]');
    const timeoutId = window.setTimeout(() => {
      if (!cancelled && !window.TradingView?.widget) setWidgetState('fallback');
    }, 6500);

    const onLoad = () => {
      window.clearTimeout(timeoutId);
      if (!mount() && !cancelled) setWidgetState('fallback');
    };
    const onError = () => {
      window.clearTimeout(timeoutId);
      if (!cancelled) setWidgetState('fallback');
    };

    if (existing) {
      existing.addEventListener('load', onLoad);
      existing.addEventListener('error', onError);
      return () => {
        cancelled = true;
        window.clearTimeout(timeoutId);
        existing.removeEventListener('load', onLoad);
        existing.removeEventListener('error', onError);
        if (chartRef.current) chartRef.current.innerHTML = '';
      };
    }

    const script = document.createElement('script');
    script.src = 'https://s3.tradingview.com/tv.js';
    script.async = true;
    script.dataset.tvWidget = 'true';
    script.addEventListener('load', onLoad);
    script.addEventListener('error', onError);
    document.head.appendChild(script);

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
      script.removeEventListener('load', onLoad);
      script.removeEventListener('error', onError);
      if (chartRef.current) chartRef.current.innerHTML = '';
    };
  }, [containerId, interval, isDark, mode, studiesPayload, tvSymbol]);

  // Mount TradingView Technical Analysis Gauge embed
  useEffect(() => {
    if (mode !== 'tv_gauge' || !tvSymbol || !gaugeRef.current) return;
    const host = gaugeRef.current;
    host.innerHTML = '';
    const wrapper = document.createElement('div');
    wrapper.className = 'tradingview-widget-container';
    wrapper.style.width = '100%';
    wrapper.style.height = '100%';
    const inner = document.createElement('div');
    inner.className = 'tradingview-widget-container__widget';
    wrapper.appendChild(inner);
    const script = document.createElement('script');
    script.src = 'https://s3.tradingview.com/external-embedding/embed-widget-technical-analysis.js';
    script.async = true;
    script.type = 'text/javascript';
    script.text = JSON.stringify({
      interval: interval === '60' ? '1h' : interval === 'W' ? '1W' : interval === 'M' ? '1M' : '1D',
      width: '100%',
      isTransparent: true,
      height: 430,
      symbol: tvSymbol,
      showIntervalTabs: true,
      displayMode: 'single',
      locale: 'en',
      colorTheme: isDark ? 'dark' : 'light',
    });
    wrapper.appendChild(script);
    host.appendChild(wrapper);
    return () => {
      host.innerHTML = '';
    };
  }, [interval, isDark, mode, tvSymbol]);

  return (
    <section className="glass-card p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-white">TradingView Chart &amp; Technicals</h2>
          <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] font-mono text-sky-300">{tvSymbol}</span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="segmented-track text-[11px]">
            {([
              ['tv_chart', 'TV Chart'],
              ['tv_gauge', 'TA Gauge'],
              ['db_chart', 'DB Overlay'],
            ] as [ChartMode, string][]).map(([m, lbl]) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`px-2.5 py-1 segmented-thumb ${
                  mode === m ? 'segmented-thumb-active' : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <a
            href={externalUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="px-2.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-[11px] font-semibold text-slate-200 inline-flex items-center gap-1"
          >
            Open on TradingView <ExternalLink size={11} />
          </a>
          {mode === 'tv_chart' && (
            <button
              type="button"
              onClick={() => setExpanded((e) => !e)}
              className="p-1.5 rounded-xl bg-white/10 hover:bg-white/15 text-slate-200"
              title={expanded ? 'Collapse chart' : 'Expand chart'}
            >
              {expanded ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
            </button>
          )}
        </div>
      </div>

      {mode !== 'db_chart' && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Timeframe:</span>
            <div className="segmented-track">
              {(['60', 'D', 'W', 'M'] as TvInterval[]).map((iv) => (
                <button
                  key={iv}
                  type="button"
                  onClick={() => setInterval(iv)}
                  className={`px-2 py-0.5 font-mono-num segmented-thumb ${
                    interval === iv ? 'segmented-thumb-active' : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {iv === '60' ? '1H' : iv}
                </button>
              ))}
            </div>
          </div>
          {mode === 'tv_chart' && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-slate-400 mr-1">Studies:</span>
              {([
                ['core', 'Core (EMA/BB/RSI/MACD)'],
                ['trend', 'Trend'],
                ['momentum', 'Momentum'],
                ['volatility', 'Volatility'],
                ['clean', 'Clean'],
              ] as [TvStudyPreset, string][]).map(([p, lbl]) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setPreset(p)}
                  className={`px-2 py-0.5 rounded-lg ${preset === p ? 'bg-indigo-500/25 text-indigo-200 border border-indigo-400/30' : 'bg-white/5 text-slate-400 hover:text-white'}`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {mode === 'tv_chart' && (
        <div
          className={`relative rounded-[var(--radius-tile)] overflow-hidden border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0b0f19] w-full ${
            expanded ? 'h-[660px]' : 'h-[400px] sm:h-[520px]'
          }`}
        >
          <div id={containerId} ref={chartRef} className="tradingview-widget-container w-full h-full" />
          {widgetState === 'loading' && (
            <div className="absolute inset-0 flex items-center justify-center bg-white/90 dark:bg-[#0b0f19]/90 text-xs font-mono text-slate-600 dark:text-slate-300">
              Loading TradingView chart for {tvSymbol}...
            </div>
          )}
          {widgetState === 'fallback' && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-6 text-center bg-white/95 dark:bg-[#0b0f19]/95">
              <AlertCircle size={20} className="text-amber-500 dark:text-amber-400" />
              <div className="text-sm font-semibold text-slate-900 dark:text-white">TradingView embed unavailable for {tvSymbol}</div>
              <p className="text-xs text-slate-600 dark:text-slate-400 max-w-md">
                The external TradingView widget script or symbol feed could not be loaded (network or ad-blocker). Switch to the synced DB Overlay Chart or open directly on TradingView.
              </p>
              <div className="flex flex-wrap gap-2 mt-1">
                <button type="button" onClick={() => setMode('db_chart')} className="px-3 py-1.5 rounded-lg bg-sky-500 text-white text-xs font-bold">
                  View DB Overlay Chart
                </button>
                <a href={externalUrl} target="_blank" rel="noopener noreferrer" className="px-3 py-1.5 rounded-lg bg-slate-100 text-slate-800 dark:bg-white/10 dark:text-white text-xs font-semibold">
                  Open on TradingView ↗
                </a>
              </div>
            </div>
          )}
        </div>
      )}

      {mode === 'tv_gauge' && (
        <div className="rounded-[var(--radius-tile)] overflow-hidden border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0b0f19] min-h-[430px] p-2">
          <div ref={gaugeRef} className="w-full h-[430px]" />
        </div>
      )}

      {mode === 'db_chart' && (
        <div className="space-y-2">
          {prices.length === 0 ? (
            <div className="text-xs text-slate-400 py-10 text-center">No synced daily price history available for {symbol}.</div>
          ) : (
            <div className="h-[420px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={prices}>
                  <defs>
                    <linearGradient id="tvDbGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#38bdf8" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} minTickGap={30} />
                  <YAxis yAxisId="px" stroke="#94a3b8" fontSize={10} domain={['auto', 'auto']} />
                  <YAxis yAxisId="tov" orientation="right" stroke="#64748b" fontSize={9} hide />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.15)', fontSize: 12 }} />
                  <Bar yAxisId="tov" dataKey="turnover" name="Turnover (LKR)" fill="rgba(56,189,248,0.18)" />
                  <Area yAxisId="px" type="monotone" dataKey="close" name="Close (LKR)" stroke="#38bdf8" fill="url(#tvDbGrad)" strokeWidth={2} />
                  {stopLoss != null && <ReferenceLine yAxisId="px" y={stopLoss} stroke="#f43f5e" strokeDasharray="4 4" label={{ value: `SL ${fmtNum(stopLoss, 1)}`, fill: '#fb7185', fontSize: 10, position: 'insideTopRight' }} />}
                  {targetPrice != null && <ReferenceLine yAxisId="px" y={targetPrice} stroke="#10b981" strokeDasharray="4 4" label={{ value: `TGT ${fmtNum(targetPrice, 1)}`, fill: '#34d399', fontSize: 10, position: 'insideTopRight' }} />}
                  {fairValue != null && <ReferenceLine yAxisId="px" y={fairValue} stroke="#a78bfa" strokeDasharray="2 3" label={{ value: `FV ${fmtNum(fairValue, 1)}`, fill: '#c4b5fd', fontSize: 10, position: 'insideBottomRight' }} />}
                  {entryLow != null && <ReferenceLine yAxisId="px" y={entryLow} stroke="#38bdf8" strokeDasharray="3 3" />}
                  {entryHigh != null && <ReferenceLine yAxisId="px" y={entryHigh} stroke="#38bdf8" strokeDasharray="3 3" />}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="flex flex-wrap gap-3 text-[10px] font-mono text-slate-400">
            {entryLow != null && entryHigh != null && <span className="text-sky-300">Entry: {fmtNum(entryLow, 1)}–{fmtNum(entryHigh, 1)}</span>}
            {stopLoss != null && <span className="text-rose-400">Stop: {fmtNum(stopLoss, 1)}</span>}
            {targetPrice != null && <span className="text-emerald-400">Target: {fmtNum(targetPrice, 1)}</span>}
            {fairValue != null && <span className="text-purple-300">Fair Value: {fmtNum(fairValue, 1)}</span>}
          </div>
        </div>
      )}
    </section>
  );
}
