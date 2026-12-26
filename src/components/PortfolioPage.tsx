import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertTriangle, Briefcase, Check, GitCompare, Plus, Trash2, X } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type {
  HoldingItem,
  PortfolioAlert,
  PortfolioSummary,
  PortfolioTransactionItem,
  WatchlistItem,
} from '../types.js';
import { getChartTheme, useTheme } from '../lib/theme.js';
import { getBadgeClass, getThemeTokens } from '../theme.js';
import CompanySearchInput from './CompanySearchInput.js';
import { MetricLabel } from './ui/MetricHelp.js';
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
const CSE_FEE_RATE = 0.0112;

function fmtLkr(val: number | null | undefined, digits = 0): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `Rs. ${val.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function fmtSignedLkr(val: number | null | undefined, digits = 0): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val >= 0 ? '+' : ''}Rs. ${val.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function safetyVariant(tier?: string | null): 'emerald' | 'blue' | 'amber' | 'rose' | 'slate' {
  if (tier === 'Safe') return 'emerald';
  if (tier === 'Moderate') return 'blue';
  if (tier === 'Caution') return 'amber';
  if (tier === 'High Risk') return 'rose';
  return 'slate';
}

function shortStage(stage?: string | null): string {
  if (!stage) return '—';
  const m = stage.match(/Stage\s*\d/i);
  return m ? m[0].replace(/\s+/, ' ') : stage.slice(0, 12);
}

export default function PortfolioPage({ onSelectSymbol }: PortfolioPageProps) {
  const [theme] = useTheme();
  const isDark = theme === 'dark';
  const t = getThemeTokens(isDark);
  const chart = getChartTheme(theme);

  const [holdings, setHoldings] = useState<HoldingItem[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [transactions, setTransactions] = useState<PortfolioTransactionItem[]>([]);
  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [concentrationWarnings, setConcentrationWarnings] = useState<string[]>([]);
  const [alerts, setAlerts] = useState<PortfolioAlert[]>([]);
  const [macroContext, setMacroContext] = useState<{
    regime_label?: string;
    overall_macro_score?: number;
    as_of_date?: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);

  const [symbol, setSymbol] = useState('');
  const [quantity, setQuantity] = useState('');
  const [buyPrice, setBuyPrice] = useState('');
  const [buyDate, setBuyDate] = useState(new Date().toISOString().slice(0, 10));
  const [watchSymbol, setWatchSymbol] = useState('');

  const [txSym, setTxSym] = useState('');
  const [txType, setTxType] = useState<'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT'>('BUY');
  const [txQty, setTxQty] = useState('');
  const [txPrice, setTxPrice] = useState('');
  const [txFee, setTxFee] = useState('0');
  const [txDate, setTxDate] = useState(new Date().toISOString().slice(0, 10));
  const [txNotes, setTxNotes] = useState('');

  const loadPortfolio = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/portfolio');
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to load portfolio');
      setHoldings(data.holdings || []);
      setWatchlist(data.watchlist || []);
      setTransactions(data.transactions || []);
      setSummary(data.summary || null);
      setConcentrationWarnings(data.concentration_warnings || []);
      setAlerts(data.alerts || []);
      setMacroContext(data.macro_context || null);
    } catch (err: any) {
      setError(err.message || 'Failed to load portfolio');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadPortfolio();
  }, []);

  const handleAddHolding = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const qtyNum = Number(quantity);
    const bpNum = Number(buyPrice);
    if (!symbol.trim() || !Number.isFinite(qtyNum) || qtyNum <= 0 || !Number.isFinite(bpNum) || bpNum < 0) {
      setError('Enter a valid ticker, positive quantity, and non-negative buy price.');
      return;
    }
    try {
      const res = await fetch('/api/portfolio/holdings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol,
          quantity: qtyNum,
          buy_price: bpNum,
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

  const handleAddWatchlist = async (e: FormEvent) => {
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

  const handleAddTx = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!txSym.trim() || !txDate) {
      setError('Transaction ticker and date are required.');
      return;
    }
    try {
      const res = await fetch('/api/portfolio/transactions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol: txSym.trim().toUpperCase(),
          tx_type: txType,
          tx_date: txDate,
          quantity: txQty ? Number(txQty) : null,
          price: txPrice ? Number(txPrice) : null,
          fee_lkr: Number(txFee) || 0,
          notes: txNotes.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to record transaction');
      setTxSym('');
      setTxQty('');
      setTxPrice('');
      setTxFee('0');
      setTxNotes('');
      await loadPortfolio();
    } catch (err: any) {
      setError(err.message || 'Failed to record transaction');
    }
  };

  const handleDeleteTx = async (id: string) => {
    await fetch(`/api/portfolio/transactions/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await loadPortfolio();
  };

  const totalCost = summary?.total_gross_cost_lkr ?? holdings.reduce((acc, h) => acc + h.cost_basis, 0);
  const totalValue = summary?.total_market_value_lkr ?? holdings.reduce((acc, h) => acc + h.market_value, 0);
  const grossPnl = summary?.gross_unrealized_pnl_lkr ?? totalValue - totalCost;
  const grossPnlPct = summary?.gross_unrealized_pnl_pct ?? (totalCost > 0 ? (grossPnl / totalCost) * 100 : 0);
  const netCost = summary?.total_net_cost_lkr ?? totalCost * (1 + CSE_FEE_RATE);
  const netExit = summary?.total_net_exit_value_lkr ?? totalValue * (1 - CSE_FEE_RATE);
  const netPnl = summary?.net_unrealized_pnl_lkr ?? netExit - netCost;
  const netPnlPct = summary?.net_unrealized_pnl_pct ?? (netCost > 0 ? (netPnl / netCost) * 100 : 0);
  const realizedPnl = summary?.realized_pnl_lkr ?? 0;
  const totalDivs = summary?.total_dividends_lkr ?? 0;
  const totalFeesPaid = summary?.total_fees_paid_lkr ?? 0;
  const avgMacro =
    summary?.weighted_macro_impact ??
    (totalValue > 0
      ? holdings.reduce((acc, h) => acc + Number(h.macro_impact_score ?? 0) * h.market_value, 0) / totalValue
      : 0);

  const sectorMap = new Map<string, number>();
  for (const h of holdings) {
    sectorMap.set(h.sector, (sectorMap.get(h.sector) || 0) + h.market_value);
  }
  const allocationData = Array.from(sectorMap.entries()).map(([name, value]) => ({
    name,
    value: Number(value.toFixed(2)),
  }));

  const uniqueHeld = useMemo(() => {
    const map = new Map<string, HoldingItem>();
    for (const h of holdings) {
      if (!map.has(h.symbol)) map.set(h.symbol, h);
    }
    return Array.from(map.values()).slice(0, 4);
  }, [holdings]);

  return (
    <PageShell>
      <PageHeader
        icon={<Briefcase size={18} className="text-blue-500" />}
        title="Portfolio & Watchlist"
        subtitle="CSE fee-adjusted P&L (1.12%/side), risk & valuation metrics, ledger rollups, concentration checks, and SL macro exposure"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {uniqueHeld.length >= 2 && (
              <button
                type="button"
                onClick={() => setCompareOpen(true)}
                className={`px-3 py-1.5 text-[11px] uppercase flex items-center gap-1.5 ${t.secondaryBtn}`}
              >
                <GitCompare size={13} /> Compare Held ({uniqueHeld.length})
              </button>
            )}
            {macroContext?.regime_label && (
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
            )}
          </div>
        }
      />

      {alerts.length > 0 && (
        <div className={`border rounded-[var(--r-card)] p-3.5 space-y-2 ${getBadgeClass('amber', isDark)}`}>
          <div className="text-xs font-bold uppercase flex items-center gap-2">
            <AlertTriangle size={14} />
            Rating Change Alerts ({alerts.length})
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
                onClick={() => void handleAckAlert(a.holding_id)}
                className={`flex items-center gap-1 text-[10px] font-bold uppercase px-2.5 py-1 ${t.secondaryBtn}`}
              >
                <Check size={12} /> Acknowledge
              </button>
            </div>
          ))}
        </div>
      )}

      {concentrationWarnings.length > 0 && (
        <div className={`border rounded-[var(--r-card)] p-3 space-y-1 text-xs font-mono ${getBadgeClass('amber', isDark)}`}>
          {concentrationWarnings.map((w, idx) => (
            <div key={idx} className="flex items-center gap-2">
              <AlertTriangle size={13} className="shrink-0" />
              <span>{w}</span>
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className={`border rounded-[var(--r-card)] p-3 text-xs font-mono ${getBadgeClass('rose', isDark)}`}>
          {error}
        </div>
      )}

      {/* Executive KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <KpiCard
          label="Market Value"
          value={fmtLkr(totalValue, 0)}
          subtext={`Cost ${fmtLkr(totalCost, 0)} · Exit ${fmtLkr(netExit, 0)}`}
        />
        <KpiCard
          label="Net Unrealized P&L"
          tone={netPnl >= 0 ? 'emerald' : 'rose'}
          value={`${fmtSignedLkr(netPnl, 0)} (${netPnlPct >= 0 ? '+' : ''}${netPnlPct.toFixed(1)}%)`}
          subtext={`Gross: ${fmtSignedLkr(grossPnl, 0)} (${grossPnlPct >= 0 ? '+' : ''}${grossPnlPct.toFixed(1)}%) · 1.12%/side`}
        />
        <KpiCard
          label="Realized + Dividends"
          tone={realizedPnl + totalDivs >= 0 ? 'emerald' : 'rose'}
          value={fmtSignedLkr(realizedPnl + totalDivs, 0)}
          subtext={`Realized ${fmtSignedLkr(realizedPnl, 0)} · Div ${fmtLkr(totalDivs, 0)} · Fees ${fmtLkr(totalFeesPaid, 0)}`}
        />
        <KpiCard
          label="Wt. Score / P/E / Div"
          value={
            holdings.length > 0
              ? `${summary?.weighted_composite_score != null ? summary.weighted_composite_score.toFixed(1) : '—'} / ${summary?.weighted_pe != null ? summary.weighted_pe.toFixed(1) : '—'}`
              : '—'
          }
          subtext={`Div Yield: ${summary?.weighted_div_yield_pct != null ? `${summary.weighted_div_yield_pct.toFixed(1)}%` : '—'} · MoS: ${summary?.weighted_mos_pct != null ? `${summary.weighted_mos_pct.toFixed(1)}%` : '—'}`}
        />
        <KpiCard
          label="SL Macro Exposure"
          tone={avgMacro >= 12 ? 'emerald' : avgMacro <= -12 ? 'rose' : 'amber'}
          value={holdings.length > 0 ? `${avgMacro >= 0 ? '+' : ''}${avgMacro.toFixed(1)}` : 'N/A'}
          subtext={holdings.length > 0 ? `${holdings.length} active positions` : 'No active positions'}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className={`lg:col-span-2 ${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3 flex justify-between items-center`}>
            <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Holdings (Risk, Valuation &amp; Net P&amp;L)</h3>
            <span className={`text-[10px] font-mono ${t.muted}`}>Fees: 1.12% buy + 1.12% sell</span>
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
                min="0.0001"
                step="any"
                placeholder="100"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
              />
            </div>
            <div>
              <label className={`block mb-1 ${t.microLabel}`}>Buy Price</label>
              <input
                type="number"
                required
                min="0"
                step="any"
                placeholder="185.00"
                value={buyPrice}
                onChange={(e) => setBuyPrice(e.target.value)}
                className={`w-full px-2.5 py-1.5 text-xs font-mono tabular-nums ${t.input}`}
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
                  <th className="px-2.5 py-2">Symbol</th>
                  <th className="px-2.5 py-2 text-right">Qty / Avg / Cur</th>
                  <th className="px-2.5 py-2 text-right">
                    <MetricLabel label="BE Px" term="breakeven" customHelp="Minimum sell price to break even after 1.12% buy and 1.12% sell CSE fees (~1.0227× buy price)." />
                  </th>
                  <th className="px-2.5 py-2 text-right">Net P&amp;L (Fee Adj)</th>
                  <th className="px-2.5 py-2 text-right">
                    <MetricLabel label="FV / MoS" term="mos %" />
                  </th>
                  <th className="px-2.5 py-2 text-right">
                    <MetricLabel label="Net R:R" term="net r:r" />
                  </th>
                  <th className="px-2.5 py-2 text-center">Rating / Safety / Stage</th>
                  <th className="px-2.5 py-2 text-right">
                    <MetricLabel label="Tgt / 95% Risk" term="95% risk" />
                  </th>
                  <th className="px-2.5 py-2 text-center">SL Macro</th>
                  <th className="px-2.5 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className={`text-xs font-mono tabular-nums divide-y ${t.divider}`}>
                {loading ? (
                  <tr>
                    <td colSpan={10} className={`px-4 py-8 text-center ${t.muted}`}>LOADING...</td>
                  </tr>
                ) : holdings.length === 0 ? (
                  <tr>
                    <td colSpan={10} className={`px-4 py-8 text-center ${t.muted}`}>No holdings added yet.</td>
                  </tr>
                ) : (
                  holdings.map((h) => {
                    const rowNetPnl = h.net_pnl ?? h.pnl;
                    const rowNetPct = h.net_pnl_pct ?? h.pnl_pct;
                    const be = h.breakeven_price ?? h.buy_price * ((1 + CSE_FEE_RATE) / (1 - CSE_FEE_RATE));
                    return (
                      <tr key={h.id} className={t.tableRowHover}>
                        <td className="px-2.5 py-2 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => onSelectSymbol(h.symbol)}
                            className="font-bold text-blue-500 hover:underline text-left"
                          >
                            {h.symbol}
                          </button>
                          <div className={`text-[9px] truncate max-w-[115px] ${t.muted}`}>{h.sector}</div>
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap">
                          <div>{h.quantity.toLocaleString()}</div>
                          <div className={`text-[10px] ${t.muted}`}>
                            {h.buy_price.toFixed(2)} → <strong className={t.heading}>{h.current_price.toFixed(2)}</strong>
                          </div>
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap">{be.toFixed(2)}</td>
                        <td
                          className="px-2.5 py-2 text-right whitespace-nowrap"
                          title={`Gross P&L: ${fmtSignedLkr(h.gross_pnl ?? h.pnl, 2)} (${(h.gross_pnl_pct ?? h.pnl_pct).toFixed(2)}%) | Est. RT Fees: ${fmtLkr(h.est_round_trip_fees, 2)}`}
                        >
                          <div className={`font-bold ${rowNetPnl >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                            {fmtSignedLkr(rowNetPnl, 0)} ({rowNetPct >= 0 ? '+' : ''}{rowNetPct.toFixed(1)}%)
                          </div>
                          <div className={`text-[9px] ${t.muted}`}>Gross {fmtSignedLkr(h.gross_pnl ?? h.pnl, 0)}</div>
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap">
                          <div>{h.fair_value != null ? h.fair_value.toFixed(2) : '—'}</div>
                          <div className={`text-[10px] ${h.mos_pct != null && h.mos_pct >= 15 ? 'text-emerald-500' : h.mos_pct != null && h.mos_pct <= -15 ? 'text-rose-500' : t.muted}`}>
                            {h.mos_pct != null ? `${h.mos_pct > 0 ? '+' : ''}${h.mos_pct.toFixed(1)}%` : '—'}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap">
                          {h.net_rr_ratio != null ? (
                            <span className="font-semibold text-emerald-500">{h.net_rr_ratio.toFixed(2)}×</span>
                          ) : (
                            <span className={`text-[10px] ${t.muted}`} title={h.net_rr_block_reason || ''}>
                              {h.net_rr_block_reason || '—'}
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-2 text-center">
                          <div className="flex flex-wrap items-center justify-center gap-1">
                            <StatusBadge variant={getRatingBadgeVariant(h.current_rating)}>{h.current_rating}</StatusBadge>
                            {h.safety_tier && <StatusBadge variant={safetyVariant(h.safety_tier)}>{h.safety_tier}</StatusBadge>}
                            {h.market_stage && <StatusBadge variant="slate">{shortStage(h.market_stage)}</StatusBadge>}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 text-right whitespace-nowrap">
                          <div>{h.target_price != null ? h.target_price.toFixed(2) : '—'}</div>
                          <div className="text-[10px] text-rose-500">
                            {h.macro_downside_risk_pct != null ? `-${Math.abs(h.macro_downside_risk_pct).toFixed(1)}%` : '—'}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 text-center whitespace-nowrap">
                          {h.macro_stance ? (
                            <StatusBadge variant={getMacroBadgeVariant(h.macro_stance)} title={h.macro_drivers || h.sector}>
                              {h.macro_stance}
                              {h.macro_impact_score != null ? ` (${h.macro_impact_score >= 0 ? '+' : ''}${h.macro_impact_score.toFixed(0)})` : ''}
                            </StatusBadge>
                          ) : (
                            <span className={t.muted}>—</span>
                          )}
                        </td>
                        <td className="px-2.5 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => void handleDeleteHolding(h.id)}
                            className={`p-1 ${t.muted} hover:text-rose-500`}
                            title="Delete holding"
                          >
                            <Trash2 size={14} />
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Sector Allocation Donut */}
        <div className={`${t.card} overflow-hidden flex flex-col`}>
          <div className={`${t.cardHeader} px-4 py-3`}>
            <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Sector Allocation</h3>
          </div>
          <div className="flex-1 min-h-[240px] p-3">
            {allocationData.length > 0 ? (
              <div className="space-y-2 h-full flex flex-col">
                <div className="h-[200px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={allocationData} cx="50%" cy="50%" innerRadius={48} outerRadius={76} paddingAngle={2} dataKey="value">
                        {allocationData.map((entry, index) => (
                          <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(v: any) => fmtLkr(Number(v), 0)}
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
                </div>
                <div className="flex flex-wrap gap-1.5 px-1 text-[10px] font-mono">
                  {allocationData.map((a, idx) => (
                    <span key={a.name} className="inline-flex items-center gap-1">
                      <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: COLORS[idx % COLORS.length] }} />
                      <span className={t.muted}>{a.name}</span>
                      <strong>{totalValue > 0 ? `${((a.value / totalValue) * 100).toFixed(1)}%` : ''}</strong>
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <div className={`h-full flex items-center justify-center text-xs font-mono ${t.muted}`}>
                Add holdings to see allocation
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Watchlist */}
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
            <button type="submit" className={`px-3 py-1.5 text-[11px] uppercase tracking-wider ${t.primaryBtn}`}>
              Watch
            </button>
          </form>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
              <tr>
                <th className="px-3 py-2">Symbol</th>
                <th className="px-3 py-2 text-right">Price</th>
                <th className="px-3 py-2 text-right">FV / MoS%</th>
                <th className="px-3 py-2 text-right">Net R:R</th>
                <th className="px-3 py-2 text-right">Score</th>
                <th className="px-3 py-2 text-center">Rating / Safety / Stage</th>
                <th className="px-3 py-2 text-center">SL Macro</th>
                <th className="px-3 py-2 text-right">Remove</th>
              </tr>
            </thead>
            <tbody className={`text-xs font-mono tabular-nums divide-y ${t.divider}`}>
              {watchlist.length === 0 ? (
                <tr>
                  <td colSpan={8} className={`px-4 py-6 text-center ${t.muted}`}>Watchlist is empty.</td>
                </tr>
              ) : (
                watchlist.map((w) => (
                  <tr key={w.symbol} className={t.tableRowHover}>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <button type="button" onClick={() => onSelectSymbol(w.symbol)} className="font-bold text-blue-500 hover:underline text-left">
                        {w.symbol}
                      </button>
                      <div className={`text-[9px] uppercase ${t.muted}`}>{w.sector}</div>
                    </td>
                    <td className="px-3 py-2 text-right">{w.current_price != null ? w.current_price.toFixed(2) : '—'}</td>
                    <td className="px-3 py-2 text-right">
                      {w.fair_value != null ? w.fair_value.toFixed(2) : '—'}
                      {w.mos_pct != null && <span className={`ml-1 text-[10px] ${w.mos_pct >= 15 ? 'text-emerald-500' : t.muted}`}>({w.mos_pct > 0 ? '+' : ''}{w.mos_pct.toFixed(0)}%)</span>}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {w.net_rr_ratio != null ? <span className="text-emerald-500 font-semibold">{w.net_rr_ratio.toFixed(2)}×</span> : <span className={`text-[10px] ${t.muted}`}>{w.net_rr_block_reason || '—'}</span>}
                    </td>
                    <td className="px-3 py-2 text-right">{w.composite != null ? w.composite.toFixed(1) : '—'}</td>
                    <td className="px-3 py-2 text-center">
                      <div className="flex flex-wrap items-center justify-center gap-1">
                        <StatusBadge variant={getRatingBadgeVariant(w.current_rating)}>{w.current_rating}</StatusBadge>
                        {w.safety_tier && <StatusBadge variant={safetyVariant(w.safety_tier)}>{w.safety_tier}</StatusBadge>}
                        {w.market_stage && <StatusBadge variant="slate">{shortStage(w.market_stage)}</StatusBadge>}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-center">
                      {w.macro_stance ? (
                        <StatusBadge variant={getMacroBadgeVariant(w.macro_stance)} title={w.macro_drivers || w.sector}>
                          {w.macro_stance}
                        </StatusBadge>
                      ) : (
                        <span className={t.muted}>—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" onClick={() => void handleDeleteWatchlist(w.symbol)} className={`p-1 ${t.muted} hover:text-rose-500`} title="Remove from watchlist">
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

      {/* Transaction Ledger */}
      <div className={`${t.card} overflow-hidden`}>
        <div className={`${t.cardHeader} px-4 py-3 flex flex-wrap justify-between items-center gap-2`}>
          <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Transaction Ledger (Realized P&amp;L, Dividends &amp; Fees)</h3>
          <span className={`text-[10px] font-mono ${t.muted}`}>
            Realized: {fmtSignedLkr(realizedPnl, 0)} · Div: {fmtLkr(totalDivs, 0)} · Fees Paid: {fmtLkr(totalFeesPaid, 0)}
          </span>
        </div>
        <form onSubmit={handleAddTx} className={`p-3.5 border-b ${t.border} grid grid-cols-2 md:grid-cols-7 gap-2 items-end`}>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Symbol</label>
            <CompanySearchInput mode="select" uppercase showIcon={false} placeholder="HNB.N0000" value={txSym} onChange={setTxSym} onSelect={setTxSym} inputClassName={`py-1.5 ${t.input}`} />
          </div>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Type</label>
            <select value={txType} onChange={(e) => setTxType(e.target.value as any)} className={`w-full px-2 py-1.5 text-xs font-mono ${t.input}`}>
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
              <option value="DIVIDEND">DIVIDEND</option>
              <option value="SPLIT">SPLIT</option>
            </select>
          </div>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Qty / Ratio</label>
            <input type="number" step="any" value={txQty} onChange={(e) => setTxQty(e.target.value)} placeholder="100" className={`w-full px-2 py-1.5 text-xs font-mono ${t.input}`} />
          </div>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Price / Amt</label>
            <input type="number" step="any" value={txPrice} onChange={(e) => setTxPrice(e.target.value)} placeholder="200.00" className={`w-full px-2 py-1.5 text-xs font-mono ${t.input}`} />
          </div>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Fee (LKR)</label>
            <input type="number" step="any" min="0" value={txFee} onChange={(e) => setTxFee(e.target.value)} className={`w-full px-2 py-1.5 text-xs font-mono ${t.input}`} />
          </div>
          <div>
            <label className={`block mb-1 ${t.microLabel}`}>Date</label>
            <input type="date" required value={txDate} onChange={(e) => setTxDate(e.target.value)} className={`w-full px-2 py-1.5 text-xs font-mono ${t.input}`} />
          </div>
          <button type="submit" className={`px-3 py-1.5 text-[11px] uppercase ${t.primaryBtn}`}>Record</button>
        </form>
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono tabular-nums">
            <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
              <tr>
                <th className="px-3 py-2 text-left">Date</th>
                <th className="px-3 py-2 text-left">Symbol</th>
                <th className="px-3 py-2 text-center">Type</th>
                <th className="px-3 py-2 text-right">Qty</th>
                <th className="px-3 py-2 text-right">Price</th>
                <th className="px-3 py-2 text-right">Fee (LKR)</th>
                <th className="px-3 py-2 text-right">Delete</th>
              </tr>
            </thead>
            <tbody className={`divide-y ${t.divider}`}>
              {transactions.length === 0 ? (
                <tr>
                  <td colSpan={7} className={`px-4 py-5 text-center ${t.muted}`}>No transactions logged yet.</td>
                </tr>
              ) : (
                transactions.map((tx) => (
                  <tr key={tx.id} className={t.tableRowHover}>
                    <td className="px-3 py-2">{tx.tx_date}</td>
                    <td className="px-3 py-2 font-bold text-blue-500">{tx.symbol}</td>
                    <td className="px-3 py-2 text-center"><StatusBadge variant={tx.tx_type === 'BUY' ? 'emerald' : tx.tx_type === 'SELL' ? 'rose' : 'blue'}>{tx.tx_type}</StatusBadge></td>
                    <td className="px-3 py-2 text-right">{tx.quantity ?? '—'}</td>
                    <td className="px-3 py-2 text-right">{tx.price != null ? tx.price.toFixed(2) : '—'}</td>
                    <td className="px-3 py-2 text-right">{tx.fee_lkr.toFixed(2)}</td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" onClick={() => void handleDeleteTx(tx.id)} className={`p-1 ${t.muted} hover:text-rose-500`} title="Delete transaction">
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Compare Held Stocks Modal (No Backdrop Blur) */}
      {compareOpen && uniqueHeld.length >= 2 && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55">
          <div className={`${t.card} w-full max-w-4xl max-h-[85vh] overflow-auto p-4 space-y-3`}>
            <div className="flex items-center justify-between border-b pb-2 border-[var(--border-subtle)]">
              <h3 className={`text-sm font-bold uppercase ${t.heading}`}>Compare Held Stocks ({uniqueHeld.length})</h3>
              <button type="button" onClick={() => setCompareOpen(false)} className={`p-1 ${t.secondaryBtn}`} aria-label="Close compare modal">
                <X size={14} />
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono tabular-nums">
                <thead className={`${t.tableHeader} text-[10px] uppercase font-bold`}>
                  <tr>
                    <th className="px-3 py-2 text-left">Metric</th>
                    {uniqueHeld.map((h) => (
                      <th key={h.symbol} className="px-3 py-2 text-right text-blue-500">{h.symbol}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className={`divide-y ${t.divider}`}>
                  <tr><td className="px-3 py-2">Rating</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.current_rating}</td>)}</tr>
                  <tr><td className="px-3 py-2">Score</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.composite != null ? h.composite.toFixed(1) : '—'}</td>)}</tr>
                  <tr><td className="px-3 py-2">Current / FV</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.current_price.toFixed(2)} / {h.fair_value != null ? h.fair_value.toFixed(2) : '—'}</td>)}</tr>
                  <tr><td className="px-3 py-2">MoS %</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.mos_pct != null ? `${h.mos_pct > 0 ? '+' : ''}${h.mos_pct.toFixed(1)}%` : '—'}</td>)}</tr>
                  <tr><td className="px-3 py-2">Net R:R</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.net_rr_ratio != null ? `${h.net_rr_ratio.toFixed(2)}×` : (h.net_rr_block_reason || '—')}</td>)}</tr>
                  <tr><td className="px-3 py-2">Safety / Stage</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.safety_tier || '—'} · {shortStage(h.market_stage)}</td>)}</tr>
                  <tr><td className="px-3 py-2">SL Macro</td>{uniqueHeld.map((h) => <td key={h.symbol} className="px-3 py-2 text-right">{h.macro_stance || '—'} ({h.macro_impact_score != null ? h.macro_impact_score.toFixed(0) : '—'})</td>)}</tr>
                  <tr><td className="px-3 py-2">Net P&amp;L %</td>{uniqueHeld.map((h) => <td key={h.symbol} className={`px-3 py-2 text-right font-bold ${(h.net_pnl_pct ?? h.pnl_pct) >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>{(h.net_pnl_pct ?? h.pnl_pct).toFixed(1)}%</td>)}</tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </PageShell>
  );
}
