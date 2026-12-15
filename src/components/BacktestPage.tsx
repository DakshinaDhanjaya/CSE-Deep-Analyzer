import React, { useState } from 'react';
import { Activity, AlertCircle, Play } from 'lucide-react';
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
import type { BacktestResult } from '../types.js';
import { getChartTheme, useTheme } from '../lib/theme.js';
import { getBadgeClass, getThemeTokens } from '../theme.js';
import { KpiCard, PageHeader, PageShell } from './ui/PagePrimitives.js';

export default function BacktestPage() {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);
  const chart = getChartTheme(theme);
  const [symbol, setSymbol] = useState('JKH.N0000');
  const [strategy, setStrategy] = useState<'sma_crossover' | 'rsi' | 'macd' | 'momentum_threshold'>(
    'sma_crossover'
  );
  const [shortWindow, setShortWindow] = useState(20);
  const [longWindow, setLongWindow] = useState(50);
  const [rsiLow, setRsiLow] = useState(35);
  const [rsiHigh, setRsiHigh] = useState(70);
  const [momentumThreshold, setMomentumThreshold] = useState(60);
  const [txCostPct, setTxCostPct] = useState(1.12);

  const [result, setResult] = useState<BacktestResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/backtest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol,
          strategy,
          short_window: shortWindow,
          long_window: longWindow,
          rsi_low: rsiLow,
          rsi_high: rsiHigh,
          momentum_threshold: momentumThreshold,
          transaction_cost_pct: txCostPct / 100,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Backtest failed');
      setResult(data);
    } catch (err: any) {
      setError(err.message || 'Failed to run backtest');
    } finally {
      setLoading(false);
    }
  };

  return (
    <PageShell>
      <PageHeader
        icon={<Activity size={18} className="text-blue-500" />}
        title="Technical Momentum Backtester"
        subtitle="Zero look-ahead simulation on stored daily OHLCV prices with transaction costs"
      />

      <div className={`border rounded-xl px-3.5 py-2.5 text-xs font-mono flex items-center gap-2 ${getBadgeClass('blue', isDark)}`}>
        <AlertCircle size={14} className="shrink-0" />
        <span>
          Scope Note: Only technical/momentum rules (SMA crossover, RSI, MACD, momentum threshold)
          are backtested. Historical fundamentals are excluded because point-in-time filing dates
          are unavailable.
        </span>
      </div>

      <form
        onSubmit={runBacktest}
        className={`${t.card} p-4 grid grid-cols-1 md:grid-cols-6 gap-3 items-end`}
      >
        <div>
          <label className={`block mb-1 ${t.microLabel}`}>Symbol</label>
          <input
            type="text"
            required
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
          />
        </div>

        <div>
          <label className={`block mb-1 ${t.microLabel}`}>Strategy</label>
          <select
            value={strategy}
            onChange={(e) => setStrategy(e.target.value as any)}
            className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
          >
            <option value="sma_crossover">SMA Crossover</option>
            <option value="rsi">RSI Band</option>
            <option value="macd">MACD Histogram</option>
            <option value="momentum_threshold">Momentum Threshold</option>
          </select>
        </div>

        {strategy === 'sma_crossover' && (
          <>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Short SMA</label>
              <input
                type="number"
                value={shortWindow}
                onChange={(e) => setShortWindow(Number(e.target.value))}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Long SMA</label>
              <input
                type="number"
                value={longWindow}
                onChange={(e) => setLongWindow(Number(e.target.value))}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
          </>
        )}

        {strategy === 'rsi' && (
          <>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>RSI Entry Min</label>
              <input
                type="number"
                value={rsiLow}
                onChange={(e) => setRsiLow(Number(e.target.value))}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>RSI Exit Max</label>
              <input
                type="number"
                value={rsiHigh}
                onChange={(e) => setRsiHigh(Number(e.target.value))}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
          </>
        )}

        {strategy === 'momentum_threshold' && (
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Score Threshold</label>
            <input
              type="number"
              value={momentumThreshold}
              onChange={(e) => setMomentumThreshold(Number(e.target.value))}
              className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
            />
          </div>
        )}

        <div>
          <label className={`block mb-1 ${t.microLabel}`}>Tx Cost (%)</label>
          <input
            type="number"
            step="0.01"
            value={txCostPct}
            onChange={(e) => setTxCostPct(Number(e.target.value))}
            className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className={`px-4 py-2 text-[11px] uppercase tracking-wider disabled:opacity-50 flex items-center justify-center gap-1.5 ${t.primaryBtn}`}
        >
          <Play size={13} />
          {loading ? 'Running...' : 'Run Backtest'}
        </button>
      </form>

      {error && (
        <div className={`border rounded-xl p-3 text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-3">
            <KpiCard
              label="Total Return"
              value={`${result.total_return}%`}
              tone={result.total_return >= 0 ? 'emerald' : 'rose'}
            />
            <KpiCard
              label="CAGR"
              value={`${result.cagr}%`}
              tone={result.cagr >= 0 ? 'emerald' : 'rose'}
            />
            <KpiCard label="Max Drawdown" value={`-${result.max_drawdown}%`} tone="rose" />
            <KpiCard label="Sharpe" value={`${result.sharpe}`} tone="blue" />
            <KpiCard label="Win Rate" value={`${result.win_rate}%`} />
            <KpiCard label="Trades" value={`${result.num_trades}`} />
            <KpiCard label="Buy & Hold" value={`${result.buy_hold_return}%`} />
            <KpiCard
              label="ASPI Return"
              value={result.aspi_return !== null ? `${result.aspi_return}%` : 'N/A'}
            />
          </div>

          <div className={`${t.card} overflow-hidden`}>
            <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
              <h3 className={`text-xs font-bold uppercase ${t.heading}`}>
                Equity Curve ({result.start_date} to {result.end_date})
              </h3>
            </div>
            <div className="h-[340px] p-4">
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
                    tick={{ fontSize: 10, fill: chart.axis, fontFamily: 'monospace' }}
                    width={60}
                  />
                  <Tooltip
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
                    name="Strategy"
                    stroke={chart.linePrimary}
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="buy_hold_equity"
                    name="Buy & Hold"
                    stroke="#10B981"
                    strokeWidth={1.5}
                    dot={false}
                  />
                  {result.aspi_return !== null && (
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
        </div>
      )}
    </PageShell>
  );
}
