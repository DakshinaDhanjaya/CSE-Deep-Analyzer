import React, { useEffect, useState } from 'react';
import { AlertTriangle, Briefcase, Check, Plus, Trash2 } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type { HoldingItem, PortfolioAlert, WatchlistItem } from '../types.js';
import { getChartTheme, useTheme } from '../lib/theme.js';
import { getBadgeClass, getThemeTokens } from '../theme.js';
import CompanySearchInput from './CompanySearchInput.js';
import {
  getMacroBadgeVariant,
  getRatingBadgeVariant,
  KpiCard,
  PageHeader,
  PageShell,
  StatusBadge,
} from './ui/PagePrimitives.js';

interface PortfolioPageProps {
  onSelectSymbol: (symbol: string) => void;
}

const COLORS = ['#3B82F6', '#10B981', '#F59E0B', '#F43F5E', '#8B5CF6', '#06B6D4'];

export default function PortfolioPage({ onSelectSymbol }: PortfolioPageProps) {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);
  const chart = getChartTheme(theme);
  const [holdings, setHoldings] = useState<HoldingItem[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [alerts, setAlerts] = useState<PortfolioAlert[]>([]);
  const [macroContext, setMacroContext] = useState<{
    regime_label?: string;
    overall_macro_score?: number;
    as_of_date?: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [symbol, setSymbol] = useState('');
  const [quantity, setQuantity] = useState('');
  const [buyPrice, setBuyPrice] = useState('');
  const [buyDate, setBuyDate] = useState(new Date().toISOString().slice(0, 10));
  const [watchSymbol, setWatchSymbol] = useState('');

  const loadPortfolio = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/portfolio');
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to load portfolio');
      setHoldings(data.holdings || []);
      setWatchlist(data.watchlist || []);
      setAlerts(data.alerts || []);
      setMacroContext(data.macro_context || null);
    } catch (err: any) {
      setError(err.message || 'Failed to load portfolio');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPortfolio();
  }, []);

  const handleAddHolding = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await fetch('/api/portfolio/holdings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol,
          quantity: Number(quantity),
          buy_price: Number(buyPrice),
          buy_date: buyDate,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to add holding');
      setSymbol('');
      setQuantity('');
      setBuyPrice('');
      await loadPortfolio();
    } catch (err: any) {
      setError(err.message || 'Failed to add holding');
    }
  };

  const handleDeleteHolding = async (id: string) => {
    await fetch(`/api/portfolio/holdings/${id}`, { method: 'DELETE' });
    await loadPortfolio();
  };

  const handleAckAlert = async (holdingId: string) => {
    await fetch(`/api/portfolio/holdings/${holdingId}/ack`, { method: 'POST' });
    await loadPortfolio();
  };

  const handleAddWatchlist = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!watchSymbol.trim()) return;
    await fetch('/api/portfolio/watchlist', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol: watchSymbol }),
    });
    setWatchSymbol('');
    await loadPortfolio();
  };

  const handleDeleteWatchlist = async (sym: string) => {
    await fetch(`/api/portfolio/watchlist/${encodeURIComponent(sym)}`, { method: 'DELETE' });
    await loadPortfolio();
  };

  const totalCost = holdings.reduce((acc, h) => acc + h.cost_basis, 0);
  const totalValue = holdings.reduce((acc, h) => acc + h.market_value, 0);
  const totalPnl = totalValue - totalCost;
  const totalPnlPct = totalCost > 0 ? (totalPnl / totalCost) * 100 : 0;

  const avgMacro =
    totalValue > 0
      ? holdings.reduce((acc, h) => acc + Number(h.macro_impact_score ?? 0) * h.market_value, 0) / totalValue
      : holdings.length > 0
        ? holdings.reduce((acc, h) => acc + Number(h.macro_impact_score ?? 0), 0) / holdings.length
        : 0;

  const sectorMap = new Map<string, number>();
  for (const h of holdings) {
    sectorMap.set(h.sector, (sectorMap.get(h.sector) || 0) + h.market_value);
  }
  const allocationData = Array.from(sectorMap.entries()).map(([name, value]) => ({
    name,
    value: Number(value.toFixed(2)),
  }));

  return (
    <PageShell>
      <PageHeader
        icon={<Briefcase size={18} className="text-blue-500" />}
        title="Portfolio & Watchlist"
        subtitle="Track positions, P&L, sector allocation, model ratings, and SL macro exposure"
        actions={
          macroContext?.regime_label ? (
            <div className={`${t.subCard} px-3 py-1.5 text-[11px] font-mono flex items-center gap-2`}>
              <span className={t.microLabel}>SL Macro</span>
              <StatusBadge
                variant={
                  (macroContext.overall_macro_score ?? 0) >= 15
                    ? 'emerald'
                    : (macroContext.overall_macro_score ?? 0) <= -15
                      ? 'rose'
                      : 'amber'
                }
              >
                {macroContext.regime_label} ({(macroContext.overall_macro_score ?? 0) >= 0 ? '+' : ''}
                {Number(macroContext.overall_macro_score ?? 0).toFixed(1)})
              </StatusBadge>
            </div>
          ) : undefined
        }
      />

      {alerts.length > 0 && (
        <div className={`border rounded-xl p-3.5 space-y-2 ${getBadgeClass('amber', isDark)}`}>
          <div className="text-xs font-bold uppercase flex items-center gap-2">
            <AlertTriangle size={14} />
            Rating Change Alerts
          </div>
          {alerts.map((a) => (
            <div
              key={a.holding_id}
              className={`${t.subCard} flex items-center justify-between text-xs font-mono px-3 py-2`}
            >
              <span>
                <strong>{a.symbol}</strong> changed from <strong>{a.previous_rating}</strong> to{' '}
                <strong>{a.current_rating}</strong>
              </span>
              <button
                type="button"
                onClick={() => handleAckAlert(a.holding_id)}
                className={`flex items-center gap-1 text-[10px] font-bold uppercase px-2.5 py-1 ${t.secondaryBtn}`}
              >
                <Check size={12} /> Acknowledge
              </button>
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className={`border rounded-xl p-3 text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          label="Market Value"
          value={`Rs. ${totalValue.toLocaleString(undefined, { maximumFractionDigits: 2 })}`}
        />
        <KpiCard
          label="Cost Basis"
          value={`Rs. ${totalCost.toLocaleString(undefined, { maximumFractionDigits: 2 })}`}
        />
        <KpiCard
          label="Unrealized P&L"
          tone={totalPnl >= 0 ? 'emerald' : 'rose'}
          value={`${totalPnl >= 0 ? '+' : ''}Rs. ${totalPnl.toLocaleString(undefined, { maximumFractionDigits: 2 })}`}
        />
        <KpiCard
          label="Return %"
          tone={totalPnlPct >= 0 ? 'emerald' : 'rose'}
          value={`${totalPnlPct >= 0 ? '+' : ''}${totalPnlPct.toFixed(2)}%`}
        />
        <KpiCard
          label="Macro Exposure"
          tone={avgMacro >= 10 ? 'emerald' : avgMacro <= -10 ? 'rose' : 'amber'}
          value={holdings.length > 0 ? `${avgMacro >= 0 ? '+' : ''}${avgMacro.toFixed(1)}` : 'N/A'}
          subtext={holdings.length > 0 ? `${holdings.length} active positions` : 'No active positions'}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className={`lg:col-span-2 ${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
            <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Holdings</h3>
          </div>

          <form
            onSubmit={handleAddHolding}
            className={`p-3.5 border-b ${t.border} grid grid-cols-2 md:grid-cols-5 gap-2.5 items-end`}
          >
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Symbol</label>
              <CompanySearchInput
                mode="select"
                required
                uppercase
                showIcon={false}
                placeholder="JKH.N0000"
                value={symbol}
                onChange={setSymbol}
                onSelect={(sym) => setSymbol(sym)}
                inputClassName={`py-1.5 ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Qty</label>
              <input
                type="number"
                required
                step="any"
                placeholder="100"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Buy Price</label>
              <input
                type="number"
                required
                step="any"
                placeholder="185.00"
                value={buyPrice}
                onChange={(e) => setBuyPrice(e.target.value)}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Buy Date</label>
              <input
                type="date"
                required
                value={buyDate}
                onChange={(e) => setBuyDate(e.target.value)}
                className={`w-full px-2.5 py-1.5 text-xs font-mono ${t.input}`}
              />
            </div>
            <button
              type="submit"
              className={`px-3 py-1.5 text-[11px] uppercase tracking-wider flex items-center justify-center gap-1 ${t.primaryBtn}`}
            >
              <Plus size={13} /> Add
            </button>
          </form>

          <div className="overflow-x-auto flex-1">
            <table className="w-full text-left">
              <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                <tr>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2 text-right">Qty</th>
                  <th className="px-3 py-2 text-right">Buy</th>
                  <th className="px-3 py-2 text-right">Current</th>
                  <th className="px-3 py-2 text-right">P&amp;L</th>
                  <th className="px-3 py-2 text-center">Rating</th>
                  <th className="px-3 py-2 text-center">Macro Impact</th>
                  <th className="px-3 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
                {loading ? (
                  <tr>
                    <td colSpan={8} className={`px-4 py-8 text-center ${t.muted}`}>
                      LOADING...
                    </td>
                  </tr>
                ) : holdings.length === 0 ? (
                  <tr>
                    <td colSpan={8} className={`px-4 py-8 text-center ${t.muted}`}>
                      No holdings added yet.
                    </td>
                  </tr>
                ) : (
                  holdings.map((h) => (
                    <tr key={h.id} className={t.tableRowHover}>
                      <td
                        className="px-3 py-2 font-bold text-blue-500 cursor-pointer"
                        onClick={() => onSelectSymbol(h.symbol)}
                      >
                        {h.symbol}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{h.quantity}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{h.buy_price.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{h.current_price.toFixed(2)}</td>
                      <td
                        className={`px-3 py-2 text-right font-bold tabular-nums ${
                          h.pnl >= 0
                            ? isDark
                              ? 'text-emerald-400'
                              : 'text-emerald-700'
                            : isDark
                              ? 'text-rose-400'
                              : 'text-rose-700'
                        }`}
                      >
                        {h.pnl >= 0 ? '+' : ''}
                        {h.pnl.toFixed(0)} ({h.pnl_pct.toFixed(1)}%)
                      </td>
                      <td className="px-3 py-2 text-center">
                        <StatusBadge variant={getRatingBadgeVariant(h.current_rating)}>
                          {h.current_rating}
                        </StatusBadge>
                      </td>
                      <td className="px-3 py-2 text-center">
                        {h.macro_stance ? (
                          <StatusBadge
                            variant={getMacroBadgeVariant(h.macro_stance)}
                            title={h.macro_drivers || h.sector}
                          >
                            {h.macro_stance}
                            {h.macro_impact_score != null
                              ? ` (${h.macro_impact_score >= 0 ? '+' : ''}${h.macro_impact_score.toFixed(0)})`
                              : ''}
                          </StatusBadge>
                        ) : (
                          <span className={t.muted}>-</span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => handleDeleteHolding(h.id)}
                          className={`p-1 ${t.muted} hover:text-rose-500`}
                          title="Delete holding"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className={`${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3`}>
            <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Sector Allocation</h3>
          </div>
          <div className="flex-1 min-h-[240px] p-3">
            {allocationData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={allocationData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={75}
                    paddingAngle={2}
                    dataKey="value"
                  >
                    {allocationData.map((entry, index) => (
                      <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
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
                </PieChart>
              </ResponsiveContainer>
            ) : (
              <div className={`h-full flex items-center justify-center text-xs font-mono ${t.muted}`}>
                Add holdings to see allocation
              </div>
            )}
          </div>
        </div>
      </div>

      <div className={`${t.card} overflow-hidden`}>
        <div className={`${t.cardHeader} px-4 py-3 flex flex-wrap justify-between items-center gap-2`}>
          <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Watchlist</h3>
          <form onSubmit={handleAddWatchlist} className="flex gap-2">
            <CompanySearchInput
              mode="select"
              uppercase
              showIcon={false}
              placeholder="Add symbol..."
              value={watchSymbol}
              onChange={setWatchSymbol}
              onSelect={(sym) => setWatchSymbol(sym)}
              className="w-44"
              inputClassName={`py-1.5 ${t.input}`}
            />
            <button
              type="submit"
              className={`px-3 py-1.5 text-[11px] uppercase tracking-wider ${t.primaryBtn}`}
            >
              Watch
            </button>
          </form>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
              <tr>
                <th className="px-3 py-2">Symbol</th>
                <th className="px-3 py-2">Sector</th>
                <th className="px-3 py-2 text-right">Price</th>
                <th className="px-3 py-2 text-right">Score</th>
                <th className="px-3 py-2 text-center">Rating</th>
                <th className="px-3 py-2 text-center">Macro Impact</th>
                <th className="px-3 py-2 text-right">Remove</th>
              </tr>
            </thead>
            <tbody className={`text-xs font-mono divide-y ${t.divider}`}>
              {watchlist.length === 0 ? (
                <tr>
                  <td colSpan={7} className={`px-4 py-6 text-center ${t.muted}`}>
                    Watchlist is empty.
                  </td>
                </tr>
              ) : (
                watchlist.map((w) => (
                  <tr key={w.symbol} className={t.tableRowHover}>
                    <td
                      className="px-3 py-2 font-bold text-blue-500 cursor-pointer"
                      onClick={() => onSelectSymbol(w.symbol)}
                    >
                      {w.symbol}
                    </td>
                    <td className={`px-3 py-2 text-[10px] uppercase ${t.muted}`}>{w.sector}</td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {w.current_price !== null ? w.current_price.toFixed(2) : '-'}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {w.composite !== null ? w.composite.toFixed(1) : '-'}
                    </td>
                    <td className="px-3 py-2 text-center">
                      <StatusBadge variant={getRatingBadgeVariant(w.current_rating)}>
                        {w.current_rating}
                      </StatusBadge>
                    </td>
                    <td className="px-3 py-2 text-center">
                      {w.macro_stance ? (
                        <StatusBadge
                          variant={getMacroBadgeVariant(w.macro_stance)}
                          title={w.macro_drivers || w.sector}
                        >
                          {w.macro_stance}
                        </StatusBadge>
                      ) : (
                        <span className={t.muted}>-</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => handleDeleteWatchlist(w.symbol)}
                        className={`p-1 ${t.muted} hover:text-rose-500`}
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </PageShell>
  );
}
