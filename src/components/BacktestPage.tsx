import React, { useMemo, useState } from 'react';
import { Activity, AlertCircle, Calendar, Play, RotateCcw } from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { BacktestExecutionMode, BacktestResult } from '../types.js';
import { getChartTheme, useTheme } from '../lib/theme.js';
import { getBadgeClass, getThemeTokens } from '../theme.js';
import CompanySearchInput from './CompanySearchInput.js';
import { MetricLabel } from './ui/MetricHelp.js';
import { PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';

type StrategyId = 'sma_crossover' | 'rsi' | 'macd' | 'momentum_threshold';

function fmtLkr(val: number | null | undefined, digits = 0): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `Rs. ${val.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function fmtSignedPct(val: number | null | undefined, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}%`;
}

function fmtNum(val: number | null | undefined, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return val.toFixed(digits);
}

interface SignalDotProps {
  cx?: number;
  cy?: number;
  payload?: { signal_event?: 'entry' | 'exit' | null; date?: string };
}

function StrategySignalDot({ cx, cy, payload }: SignalDotProps) {
  if (cx == null || cy == null || !payload?.signal_event) return null;
  if (payload.signal_event === 'entry') {
    const pts = `${cx},${cy - 7} ${cx - 5},${cy + 3} ${cx + 5},${cy + 3}`;
    return (
      <g>
        <polygon points={pts} fill="#10B981" stroke="#064E3B" strokeWidth={0.8} />
      </g>
    );
  }
  const pts = `${cx},${cy + 7} ${cx - 5},${cy - 3} ${cx + 5},${cy - 3}`;
  return (
    <g>
      <polygon points={pts} fill="#F43F5E" stroke="#881337" strokeWidth={0.8} />
    </g>
  );
}

export default function BacktestPage() {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);
  const chart = getChartTheme(theme);

  const [symbol, setSymbol] = useState('JKH.N0000');
  const [strategy, setStrategy] = useState<StrategyId>('sma_crossover');
  const [executionMode, setExecutionMode] = useState<BacktestExecutionMode>('next_open');
  const [initialCapital, setInitialCapital] = useState(100000);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const [shortWindow, setShortWindow] = useState(20);
  const [longWindow, setLongWindow] = useState(50);
  const [rsiLow, setRsiLow] = useState(35);
  const [rsiHigh, setRsiHigh] = useState(70);
  const [macdFast, setMacdFast] = useState(12);
  const [macdSlow, setMacdSlow] = useState(26);
  const [macdSignal, setMacdSignal] = useState(9);
  const [momentumThreshold, setMomentumThreshold] = useState(60);
  const [txCostPct, setTxCostPct] = useState(1.12);

  const [result, setResult] = useState<BacktestResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const roundTripPct = useMemo(() => {
    const c = Math.max(0, Math.min(0.2499, txCostPct / 100));
    return (1 - (1 - c) / (1 + c)) * 100;
  }, [txCostPct]);

  const validationError = useMemo(() => {
    if (!symbol.trim()) return 'Select or enter a valid CSE symbol.';
    if (!Number.isFinite(initialCapital) || initialCapital <= 0) {
      return 'Initial capital must be greater than Rs. 0.';
    }
    if (!Number.isFinite(txCostPct) || txCostPct < 0 || txCostPct >= 25) {
      return 'Transaction cost per side must be between 0% and 24.99%.';
    }
    if (strategy === 'sma_crossover') {
      if (shortWindow < 2 || longWindow < 5) return 'SMA windows must satisfy Short ≥ 2 and Long ≥ 5.';
      if (shortWindow >= longWindow) return 'Short SMA window must be strictly less than Long SMA window.';
    }
    if (strategy === 'rsi') {
      if (rsiLow < 1 || rsiHigh > 99) return 'RSI bounds must stay between 1 and 99.';
      if (rsiLow >= rsiHigh) return 'RSI Entry Min must be strictly less than RSI Exit Max.';
    }
    if (strategy === 'macd') {
      if (macdFast < 2 || macdSlow < 3 || macdSignal < 1) {
        return 'MACD parameters must satisfy Fast ≥ 2, Slow ≥ 3, and Signal ≥ 1.';
      }
      if (macdFast >= macdSlow) return 'MACD Fast must be strictly less than MACD Slow.';
    }
    if (startDate && endDate && startDate >= endDate) {
      return 'Start Date must be earlier than End Date.';
    }
    return null;
  }, [
    symbol,
    initialCapital,
    txCostPct,
    strategy,
    shortWindow,
    longWindow,
    rsiLow,
    rsiHigh,
    macdFast,
    macdSlow,
    macdSignal,
    startDate,
    endDate,
  ]);

  const resetDefaults = () => {
    setSymbol('JKH.N0000');
    setStrategy('sma_crossover');
    setExecutionMode('next_open');
    setInitialCapital(100000);
    setStartDate('');
    setEndDate('');
    setShortWindow(20);
    setLongWindow(50);
    setRsiLow(35);
    setRsiHigh(70);
    setMacdFast(12);
    setMacdSlow(26);
    setMacdSignal(9);
    setMomentumThreshold(60);
    setTxCostPct(1.12);
    setError(null);
  };

  const runBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (validationError) {
      setError(validationError);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {
        symbol: symbol.trim().toUpperCase(),
        strategy,
        execution_mode: executionMode,
        initial_capital: Number(initialCapital),
        transaction_cost_pct: Number(txCostPct) / 100,
      };
      if (startDate) payload.start_date = startDate;
      if (endDate) payload.end_date = endDate;
      if (strategy === 'sma_crossover') {
        payload.short_window = Number(shortWindow);
        payload.long_window = Number(longWindow);
      } else if (strategy === 'rsi') {
        payload.rsi_low = Number(rsiLow);
        payload.rsi_high = Number(rsiHigh);
      } else if (strategy === 'macd') {
        payload.macd_fast = Number(macdFast);
        payload.macd_slow = Number(macdSlow);
        payload.macd_signal = Number(macdSignal);
      } else if (strategy === 'momentum_threshold') {
        payload.momentum_threshold = Number(momentumThreshold);
      }

      const res = await fetch('/api/backtest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        const msg =
          data.error ||
          (Array.isArray(data.detail)
            ? data.detail.map((d: any) => d?.msg || '').filter(Boolean).join('; ')
            : data.detail) ||
          'Backtest failed';
        throw new Error(msg);
      }
      setResult(data);
    } catch (err: any) {
      setError(err.message || 'Failed to run backtest');
    } finally {
      setLoading(false);
    }
  };

  const tradeMarkerCounts = useMemo(() => {
    if (!result) return { entries: 0, exits: 0 };
    let entries = 0;
    let exits = 0;
    for (const p of result.equity_curve) {
      if (p.signal_event === 'entry') entries += 1;
      else if (p.signal_event === 'exit') exits += 1;
    }
    return { entries, exits };
  }, [result]);

  return (
    <PageShell>
      <PageHeader
        icon={<Activity size={18} className="text-blue-500" />}
        title="Technical Momentum Backtester"
        subtitle="Zero look-ahead next-bar simulation with fee-inclusive Sharpe, common-date ASPI alignment, and round-trip trade audit"
        actions={
          <button
            type="button"
            onClick={resetDefaults}
            className={`px-3 py-1.5 text-[11px] uppercase tracking-wider flex items-center gap-1.5 ${t.secondaryBtn}`}
          >
            <RotateCcw size={12} /> Reset
          </button>
        }
      />

      <div className={`border rounded-[var(--r-card)] px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('blue', isDark)}`}>
        <AlertCircle size={14} className="shrink-0" />
        <span>
          Signals evaluate strictly on prior close (t−1) and execute on bar t ({executionMode === 'next_open' ? 'Next Bar Open, close fallback if missing' : 'Next Bar Close'}).
          Daily returns include every entry &amp; exit fee. Historical fundamentals are excluded because point-in-time filing dates are unavailable.
        </span>
      </div>

      <form onSubmit={runBacktest} className={`${t.card} p-4 space-y-3`}>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
          <div className="lg:col-span-2">
            <label className={`block mb-1 ${t.microLabel}`}>Symbol (Search ticker or name)</label>
            <CompanySearchInput
              mode="select"
              required
              uppercase
              placeholder="JKH.N0000 or John Keells"
              value={symbol}
              onChange={setSymbol}
              onSelect={(sym) => setSymbol(sym)}
              inputClassName={`py-1.5 ${t.input}`}
            />
          </div>

          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Strategy</label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as StrategyId)}
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            >
              <option value="sma_crossover">SMA Crossover</option>
              <option value="rsi">RSI Band</option>
              <option value="macd">MACD Crossover</option>
              <option value="momentum_threshold">Momentum Threshold</option>
            </select>
          </div>

          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Execution Mode</label>
            <select
              value={executionMode}
              onChange={(e) => setExecutionMode(e.target.value as BacktestExecutionMode)}
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            >
              <option value="next_open">Next Bar Open</option>
              <option value="next_close">Next Bar Close</option>
            </select>
          </div>

          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Initial Capital (LKR)</label>
            <input
              type="number"
              min={1000}
              step={1000}
              value={initialCapital}
              onChange={(e) => setInitialCapital(Number(e.target.value))}
              className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
            />
          </div>

          <div>
            <label className={`block mb-1 ${t.microLabel}`}>
              Tx Cost % (per side · ~{roundTripPct.toFixed(2)}% RT)
            </label>
            <input
              type="number"
              step="0.01"
              min={0}
              max={24.99}
              value={txCostPct}
              onChange={(e) => setTxCostPct(Number(e.target.value))}
              className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Start Date (optional)</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            />
          </div>

          <div>
            <label className={`block mb-1 ${t.microLabel}`}>End Date (optional)</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            />
          </div>

          {strategy === 'sma_crossover' && (
            <>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>Short SMA</label>
                <input
                  type="number"
                  min={2}
                  max={100}
                  value={shortWindow}
                  onChange={(e) => setShortWindow(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>Long SMA</label>
                <input
                  type="number"
                  min={5}
                  max={300}
                  value={longWindow}
                  onChange={(e) => setLongWindow(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div className="hidden lg:block" />
            </>
          )}

          {strategy === 'rsi' && (
            <>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>RSI Entry Min</label>
                <input
                  type="number"
                  min={1}
                  max={98}
                  value={rsiLow}
                  onChange={(e) => setRsiLow(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>RSI Exit Max</label>
                <input
                  type="number"
                  min={2}
                  max={99}
                  value={rsiHigh}
                  onChange={(e) => setRsiHigh(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div className="hidden lg:block" />
            </>
          )}

          {strategy === 'macd' && (
            <>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>MACD Fast</label>
                <input
                  type="number"
                  min={2}
                  max={100}
                  value={macdFast}
                  onChange={(e) => setMacdFast(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>MACD Slow</label>
                <input
                  type="number"
                  min={3}
                  max={200}
                  value={macdSlow}
                  onChange={(e) => setMacdSlow(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>MACD Signal</label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={macdSignal}
                  onChange={(e) => setMacdSignal(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
            </>
          )}

          {strategy === 'momentum_threshold' && (
            <>
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>Score Threshold</label>
                <input
                  type="number"
                  min={10}
                  max={95}
                  value={momentumThreshold}
                  onChange={(e) => setMomentumThreshold(Number(e.target.value))}
                  className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
                />
              </div>
              <div className="hidden lg:block lg:col-span-2" />
            </>
          )}

          <button
            type="submit"
            disabled={loading || Boolean(validationError)}
            className={`px-4 py-2 text-[11px] uppercase tracking-wider disabled:opacity-50 flex items-center justify-center gap-1.5 ${t.primaryBtn}`}
          >
            <Play size={13} />
            {loading ? 'Running...' : 'Run Backtest'}
          </button>
        </div>

        {validationError && (
          <div className={`text-[11px] font-mono ${isDark ? 'text-amber-300' : 'text-amber-700'}`}>
            {validationError}
          </div>
        )}
      </form>

      {error && (
        <div className={`border rounded-[var(--r-card)] p-3 text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          {/* Aligned Window & Execution Metadata Pill Bar */}
          <div className={`${t.card} px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`inline-flex items-center gap-1.5 ${t.heading} font-semibold`}>
                <Calendar size={13} className="text-blue-500" />
                {result.aligned_start_date || result.start_date} → {result.aligned_end_date || result.end_date}
              </span>
              <StatusBadge variant="blue">{result.trading_days || result.equity_curve.length} trading days</StatusBadge>
              <StatusBadge variant="slate">Fill: {result.execution_mode_used}</StatusBadge>
              <StatusBadge variant="slate">
                Fee: {(result.transaction_cost_pct * 100).toFixed(2)}%/side ({result.round_trip_cost_pct.toFixed(2)}% RT)
              </StatusBadge>
              {result.aspi_forward_filled_days > 0 && (
                <StatusBadge variant="amber">
                  ASPI fwd-filled: {result.aspi_forward_filled_days}d
                </StatusBadge>
              )}
              {result.open_fallback_count > 0 && (
                <StatusBadge variant="amber">
                  Open→Close fallback: {result.open_fallback_count}
                </StatusBadge>
              )}
            </div>
            <div className={`flex flex-wrap items-center gap-3 text-[10px] ${t.muted}`}>
              <span>▲ {tradeMarkerCounts.entries} entries</span>
              <span>▼ {tradeMarkerCounts.exits} exits</span>
              {result.open_position && <StatusBadge variant="amber">Open Position at End</StatusBadge>}
            </div>
          </div>

          {/* 3-Way Performance Scorecard */}
          <div className={`${t.card} overflow-hidden`}>
            <div className={`${t.cardHeader} px-4 py-2.5 flex flex-wrap items-center justify-between gap-2`}>
              <h3 className={`text-xs font-bold uppercase ${t.heading}`}>
                3-Way Performance Scorecard — {result.symbol}
              </h3>
              <span className={`text-[10px] font-mono ${t.muted}`}>
                Initial Capital: {fmtLkr(result.initial_capital)}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono tabular-nums">
                <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                  <tr>
                    <th className="px-4 py-2 text-left">Metric</th>
                    <th className="px-4 py-2 text-right text-blue-500">Strategy ({result.strategy})</th>
                    <th className="px-4 py-2 text-right text-emerald-500">Buy &amp; Hold ({result.symbol})</th>
                    <th className="px-4 py-2 text-right text-amber-500">ASPI Benchmark</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>Final Equity</td>
                    <td className={`px-4 py-2 text-right font-bold ${t.heading}`}>{fmtLkr(result.final_strategy_equity)}</td>
                    <td className="px-4 py-2 text-right">{fmtLkr(result.final_buy_hold_equity)}</td>
                    <td className="px-4 py-2 text-right">{result.final_aspi_equity != null ? fmtLkr(result.final_aspi_equity) : 'N/A'}</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>Total Return %</td>
                    <td className={`px-4 py-2 text-right font-bold ${result.total_return >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {fmtSignedPct(result.total_return)}
                    </td>
                    <td className={`px-4 py-2 text-right ${result.buy_hold_total_return_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {fmtSignedPct(result.buy_hold_total_return_pct)}
                    </td>
                    <td className={`px-4 py-2 text-right ${result.aspi_total_return_pct == null ? t.muted : result.aspi_total_return_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {result.aspi_total_return_pct != null ? fmtSignedPct(result.aspi_total_return_pct) : 'N/A'}
                    </td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>
                      <MetricLabel
                        label="CAGR %"
                        term="cagr"
                        customHelp="Compound Annual Growth Rate over the exact aligned trading window. Annualized returns on short windows (<1y) can swing sharply."
                      />
                    </td>
                    <td className={`px-4 py-2 text-right font-semibold ${result.cagr >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {fmtSignedPct(result.cagr)}
                    </td>
                    <td className="px-4 py-2 text-right">{fmtSignedPct(result.buy_hold_cagr_pct)}</td>
                    <td className="px-4 py-2 text-right">{result.aspi_cagr_pct != null ? fmtSignedPct(result.aspi_cagr_pct) : 'N/A'}</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>
                      <MetricLabel
                        label="Max Drawdown %"
                        term="max drawdown"
                        customHelp="Largest peak-to-trough decline across the equity curve (lower magnitude is safer)."
                      />
                    </td>
                    <td className="px-4 py-2 text-right text-rose-500 font-semibold">-{result.max_drawdown.toFixed(2)}%</td>
                    <td className="px-4 py-2 text-right text-rose-500">-{result.buy_hold_max_drawdown_pct.toFixed(2)}%</td>
                    <td className="px-4 py-2 text-right">{result.aspi_max_drawdown_pct != null ? `-${result.aspi_max_drawdown_pct.toFixed(2)}%` : 'N/A'}</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>
                      <MetricLabel
                        label="Sharpe Ratio"
                        term="sharpe ratio"
                        customHelp="Risk-adjusted excess return over the configured risk-free rate, computed strictly from fee-inclusive daily equity returns (annualized √252)."
                      />
                    </td>
                    <td className="px-4 py-2 text-right font-bold text-blue-500">{fmtNum(result.sharpe)}</td>
                    <td className="px-4 py-2 text-right">{fmtNum(result.buy_hold_sharpe_ratio)}</td>
                    <td className="px-4 py-2 text-right">{result.aspi_sharpe_ratio != null ? fmtNum(result.aspi_sharpe_ratio) : 'N/A'}</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>
                      <MetricLabel
                        label="Alpha vs ASPI"
                        term="alpha"
                        customHelp="Excess Total Return (and CAGR) of the strategy over the ASPI benchmark across the identical common date range."
                      />
                    </td>
                    <td className={`px-4 py-2 text-right font-bold ${result.alpha_pct == null ? t.muted : result.alpha_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {result.alpha_pct != null ? `${fmtSignedPct(result.alpha_pct)} (CAGR ${fmtSignedPct(result.cagr_alpha_pct)})` : 'N/A'}
                    </td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>—</td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>0.00% (base)</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>
                      <MetricLabel
                        label="Closed Trades / Win Rate %"
                        term="win rate"
                        customHelp="Percentage of strictly closed round-trip trades with positive net P&L after fees. Open positions at window end are excluded from Win Rate."
                      />
                    </td>
                    <td className={`px-4 py-2 text-right font-semibold ${t.heading}`}>
                      {result.closed_trades} closed ({result.winning_trades} W) · {result.win_rate != null ? `${result.win_rate.toFixed(1)}%` : 'N/A'}
                    </td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>1 hold</td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>Index</td>
                  </tr>
                  <tr className={t.tableRowHover}>
                    <td className={`px-4 py-2 ${t.muted}`}>Total Fees Paid (LKR)</td>
                    <td className={`px-4 py-2 text-right font-semibold ${isDark ? 'text-amber-300' : 'text-amber-700'}`}>
                      {fmtLkr(result.total_fees_lkr, 2)}
                    </td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>Rs. 0 (gross ref)</td>
                    <td className={`px-4 py-2 text-right ${t.muted}`}>Rs. 0 (index)</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          {/* Equity Curve Chart */}
          <div className={`${t.card} overflow-hidden`}>
            <div className={`${t.cardHeader} px-4 py-3 flex flex-wrap justify-between items-center gap-2`}>
              <h3 className={`text-xs font-bold uppercase ${t.heading}`}>
                Equity Curve ({result.aligned_start_date || result.start_date} to {result.aligned_end_date || result.end_date})
              </h3>
              <div className={`text-[10px] font-mono ${t.muted}`}>
                ▲ Green triangle = Entry · ▼ Red triangle = Exit
              </div>
            </div>
            <div className="h-[360px] p-4">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={result.equity_curve}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={chart.grid} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                    minTickGap={30}
                  />
                  <YAxis
                    domain={['auto', 'auto']}
                    tickFormatter={(v) => `Rs.${Math.round(Number(v) / 1000)}k`}
                    tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                    width={72}
                  />
                  <Tooltip
                    formatter={(value: any, name: string) => [fmtLkr(Number(value), 2), name]}
                    contentStyle={{
                      backgroundColor: chart.tooltipBg,
                      color: chart.tooltipText,
                      borderRadius: '8px',
                      border: `1px solid ${chart.tooltipBorder}`,
                      fontSize: '11px',
                      fontFamily: 'monospace',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '11px', fontFamily: 'monospace', color: chart.axis }} />
                  <Line
                    type="monotone"
                    dataKey="strategy_equity"
                    name="Strategy (net fees)"
                    stroke={chart.linePrimary}
                    strokeWidth={2}
                    dot={<StrategySignalDot />}
                    activeDot={{ r: 4 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="buy_hold_equity"
                    name="Buy & Hold (gross)"
                    stroke="#10B981"
                    strokeWidth={1.5}
                    dot={false}
                  />
                  {result.aspi_total_return_pct != null && (
                    <Line
                      type="monotone"
                      dataKey="aspi_equity"
                      name="ASPI Benchmark"
                      stroke={chart.lineSecondary}
                      strokeWidth={1.5}
                      strokeDasharray="4 4"
                      dot={false}
                    />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Trade Execution Log */}
          <div className={`${t.card} overflow-hidden`}>
            <div className={`${t.cardHeader} px-4 py-2.5 flex flex-wrap justify-between items-center gap-2`}>
              <h3 className={`text-xs font-bold uppercase ${t.heading}`}>
                Trade Execution Log ({result.trade_log.length})
              </h3>
              <span className={`text-[10px] font-mono ${t.muted}`}>
                {result.closed_trades} closed · {result.open_position ? 1 : 0} open · {result.num_trades} order legs
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono tabular-nums">
                <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                  <tr>
                    <th className="px-3 py-2 text-right">#</th>
                    <th className="px-3 py-2 text-left">Entry Date</th>
                    <th className="px-3 py-2 text-right">Entry Px</th>
                    <th className="px-3 py-2 text-left">Exit Date</th>
                    <th className="px-3 py-2 text-right">Exit Px</th>
                    <th className="px-3 py-2 text-right">Days</th>
                    <th className="px-3 py-2 text-right">Net Ret %</th>
                    <th className="px-3 py-2 text-right">Fees (LKR)</th>
                    <th className="px-3 py-2 text-right">Net P&amp;L (LKR)</th>
                    <th className="px-3 py-2 text-center">Status</th>
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  {result.trade_log.length === 0 ? (
                    <tr>
                      <td colSpan={10} className={`px-4 py-6 text-center ${t.muted}`}>
                        No trades triggered under the current parameters and date window.
                      </td>
                    </tr>
                  ) : (
                    result.trade_log.map((tr) => (
                      <tr key={tr.trade_no} className={t.tableRowHover}>
                        <td className={`px-3 py-2 text-right ${t.muted}`}>{tr.trade_no}</td>
                        <td className="px-3 py-2 text-left">{tr.entry_date}</td>
                        <td className="px-3 py-2 text-right">{tr.entry_price.toFixed(2)}</td>
                        <td className="px-3 py-2 text-left">{tr.exit_date ?? '—'}</td>
                        <td className="px-3 py-2 text-right">{tr.exit_price != null ? tr.exit_price.toFixed(2) : '—'}</td>
                        <td className="px-3 py-2 text-right">{tr.holding_days}</td>
                        <td
                          className={`px-3 py-2 text-right font-semibold ${
                            tr.net_return_pct == null
                              ? t.muted
                              : tr.net_return_pct >= 0
                                ? 'text-emerald-500'
                                : 'text-rose-500'
                          }`}
                        >
                          {fmtSignedPct(tr.net_return_pct)}
                        </td>
                        <td className="px-3 py-2 text-right">{tr.fees_lkr.toFixed(2)}</td>
                        <td
                          className={`px-3 py-2 text-right font-semibold ${
                            tr.pnl_lkr == null
                              ? t.muted
                              : tr.pnl_lkr >= 0
                                ? 'text-emerald-500'
                                : 'text-rose-500'
                          }`}
                        >
                          {tr.pnl_lkr != null ? `${tr.pnl_lkr >= 0 ? '+' : ''}${tr.pnl_lkr.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'}
                        </td>
                        <td className="px-3 py-2 text-center">
                          <StatusBadge variant={tr.status === 'closed' ? 'emerald' : 'amber'}>
                            {tr.status}
                          </StatusBadge>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className={`text-[11px] font-mono ${t.muted} px-1`}>
            Note: {result.note}
          </div>
        </div>
      )}
    </PageShell>
  );
}
