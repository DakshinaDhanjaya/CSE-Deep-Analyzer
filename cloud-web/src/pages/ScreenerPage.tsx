import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ChevronDown,
  ChevronRight,
  Download,
  ExternalLink,
  GitCompare,
  PieChart,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import type { ScreenerItem } from '../types.ts';
import { fetchScreenerData } from '../lib/data.ts';
import {
  actionBadgeClass,
  downloadCsv,
  fmtCompactLkr,
  fmtNum,
  fmtSigned,
  getEmaAlignmentLabel,
  isFinancialSector,
  qualRiskBadgeClass,
  ratingBadgeClass,
  safetyBadgeClass,
  techBadgeClass,
} from '../lib/format.ts';

type ViewMode = 'fundamental' | 'technical' | 'trade' | 'all';
type SortKey =
  | 'composite'
  | 'mos_pct'
  | 'rs_rating'
  | 'rs_vs_aspi_63d_pct'
  | 'rvol_20d'
  | 'accum_ratio_10d'
  | 'net_rr_ratio'
  | 'net_upside_pct'
  | 'pe'
  | 'pb'
  | 'roe'
  | 'div_yield'
  | 'debt_to_equity'
  | 'price'
  | 'rsi_14';

function getSortValue(it: ScreenerItem, key: SortKey): number | null {
  if (key === 'rsi_14') return it.tech?.rsi_14 ?? null;
  const v = it[key];
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

export default function ScreenerPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<ViewMode>((searchParams.get('view') as ViewMode) || 'fundamental');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [expandedSym, setExpandedSym] = useState<string | null>(null);

  const [q, setQ] = useState('');
  const [rating, setRating] = useState(searchParams.get('rating') || 'All');
  const [actionStatus, setActionStatus] = useState(searchParams.get('action') || 'All');
  const [safety, setSafety] = useState('All');
  const [stage, setStage] = useState(searchParams.get('stage') || 'All');
  const [techSig, setTechSig] = useState('All');
  const [smartMoney, setSmartMoney] = useState(searchParams.get('smart') || 'All');
  const [macroStance, setMacroStance] = useState('All');
  const [confidence, setConfidence] = useState('All');
  const [sector, setSector] = useState(searchParams.get('sector') || 'All');
  const [shareClass, setShareClass] = useState('All');
  const [qualRisk, setQualRisk] = useState('All');
  const [maxPe, setMaxPe] = useState('');
  const [minRoe, setMinRoe] = useState('');
  const [minRs, setMinRs] = useState(searchParams.get('minRs') || '');
  const [minMos, setMinMos] = useState('');
  const [minRr, setMinRr] = useState('');
  const [spSl20Only, setSpSl20Only] = useState(false);
  const [gcOnly, setGcOnly] = useState(searchParams.get('gc') === '1');
  const [rsiOsOnly, setRsiOsOnly] = useState(searchParams.get('rsiOs') === '1');
  const [rsiObOnly, setRsiObOnly] = useState(false);
  const [volSpikeOnly, setVolSpikeOnly] = useState(searchParams.get('volSpike') === '1');
  const [vcpOnly, setVcpOnly] = useState(false);
  const [sortBy, setSortBy] = useState<SortKey>('composite');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [compareTray, setCompareTray] = useState<string[]>([]);

  useEffect(() => {
    void fetchScreenerData().then((d) => {
      setItems(d);
      setLoading(false);
    });
  }, []);

  const sectors = useMemo(() => Array.from(new Set(items.map((i) => i.sector))).sort(), [items]);

  const resetFilters = () => {
    setQ('');
    setRating('All');
    setActionStatus('All');
    setSafety('All');
    setStage('All');
    setTechSig('All');
    setSmartMoney('All');
    setMacroStance('All');
    setConfidence('All');
    setSector('All');
    setShareClass('All');
    setQualRisk('All');
    setMaxPe('');
    setMinRoe('');
    setMinRs('');
    setMinMos('');
    setMinRr('');
    setSpSl20Only(false);
    setGcOnly(false);
    setRsiOsOnly(false);
    setRsiObOnly(false);
    setVolSpikeOnly(false);
    setVcpOnly(false);
    setSortBy('composite');
    setSortDir('desc');
  };

  const applyPreset = (preset: string) => {
    resetFilters();
    switch (preset) {
      case 'top':
        setSortBy('composite');
        break;
      case 'value':
        setMinMos('10');
        setSortBy('mos_pct');
        break;
      case 'safe':
        setSafety('Safe');
        break;
      case 'rs':
        setView('technical');
        setMinRs('70');
        setSortBy('rs_rating');
        break;
      case 'gc':
        setView('technical');
        setGcOnly(true);
        setSortBy('rs_rating');
        break;
      case 'rsi_os':
        setView('technical');
        setRsiOsOnly(true);
        setSortBy('rsi_14');
        setSortDir('asc');
        break;
      case 'vol':
        setView('technical');
        setVolSpikeOnly(true);
        setSortBy('rvol_20d');
        break;
      case 'accum':
        setView('technical');
        setSmartMoney('Accumulation');
        setSortBy('accum_ratio_10d');
        break;
      case 'stage2':
        setView('technical');
        setStage('Stage 2 (Uptrend)');
        setSortBy('rs_rating');
        break;
      case 'vcp':
        setView('technical');
        setVcpOnly(true);
        setSortBy('rs_rating');
        break;
      case 'low_debt':
        setSafety('Safe');
        setSortBy('debt_to_equity');
        setSortDir('asc');
        break;
      case 'high_roe':
        setMinRoe('15');
        setSortBy('roe');
        break;
      case 'div':
        setSortBy('div_yield');
        break;
      case 'banks':
        setSector('Banks');
        break;
      case 'sl20':
        setSpSl20Only(true);
        break;
      case 'avoid':
        setActionStatus('AVOID / EXIT');
        break;
    }
  };

  const filtered = useMemo(() => {
    const query = q.trim().toLowerCase();
    const peLim = maxPe ? Number(maxPe) : null;
    const roeMin = minRoe ? Number(minRoe) : null;
    const rsMin = minRs ? Number(minRs) : null;
    const mosMin = minMos ? Number(minMos) : null;
    const rrMin = minRr ? Number(minRr) : null;

    return items
      .filter((it) => {
        if (query && !it.symbol.toLowerCase().includes(query) && !it.name.toLowerCase().includes(query)) return false;
        if (rating !== 'All' && it.rating !== rating) return false;
        if (actionStatus !== 'All' && it.action_status !== actionStatus) return false;
        if (safety !== 'All' && it.safety_tier !== safety) return false;
        if (stage !== 'All' && it.market_stage !== stage) return false;
        if (techSig !== 'All' && it.tech_signal !== techSig) return false;
        if (smartMoney !== 'All' && it.smart_money_signal !== smartMoney) return false;
        if (macroStance !== 'All' && it.macro_stance !== macroStance) return false;
        if (confidence !== 'All' && it.confidence !== confidence) return false;
        if (sector !== 'All' && it.sector !== sector) return false;
        if (shareClass === 'N' && !it.symbol.endsWith('.N0000')) return false;
        if (shareClass === 'X' && !it.symbol.endsWith('.X0000')) return false;
        if (qualRisk !== 'All' && (it.qual?.overall_risk_level || 'none') !== qualRisk) return false;
        if (spSl20Only && !it.is_sp_sl20) return false;
        if (peLim !== null && Number.isFinite(peLim) && (it.pe === null || it.pe <= 0 || it.pe > peLim)) return false;
        if (roeMin !== null && Number.isFinite(roeMin) && (it.roe === null || it.roe < roeMin)) return false;
        if (rsMin !== null && Number.isFinite(rsMin) && (it.rs_rating === null || it.rs_rating < rsMin)) return false;
        if (mosMin !== null && Number.isFinite(mosMin) && (it.mos_pct === null || it.mos_pct < mosMin)) return false;
        if (rrMin !== null && Number.isFinite(rrMin) && (it.net_rr_ratio === null || it.net_rr_ratio < rrMin)) return false;
        if (gcOnly && !it.tech?.signal_golden_cross && !it.tech?.signal_golden_cross_entry) return false;
        if (rsiOsOnly && !it.tech?.signal_rsi_oversold && !(it.tech?.rsi_14 != null && it.tech.rsi_14 < 35)) return false;
        if (rsiObOnly && !it.tech?.signal_rsi_overbought) return false;
        if (volSpikeOnly && !it.tech?.signal_volume_spike) return false;
        if (vcpOnly && !(it.vcp_tightness != null && it.vcp_tightness > 0 && it.vcp_tightness <= 0.7)) return false;
        return true;
      })
      .sort((a, b) => {
        const av = getSortValue(a, sortBy);
        const bv = getSortValue(b, sortBy);
        if (av === null && bv === null) return 0;
        if (av === null) return 1;
        if (bv === null) return -1;
        return sortDir === 'desc' ? bv - av : av - bv;
      });
  }, [
    items, q, rating, actionStatus, safety, stage, techSig, smartMoney, macroStance, confidence,
    sector, shareClass, qualRisk, spSl20Only, maxPe, minRoe, minRs, minMos, minRr,
    gcOnly, rsiOsOnly, rsiObOnly, volSpikeOnly, vcpOnly, sortBy, sortDir,
  ]);

  const kpis = useMemo(() => {
    const actionable = items.filter((i) => i.action_status === 'BUY NOW (Aligned)' || i.action_status === 'ACCUMULATE (Value Dip)').length;
    const safeCnt = items.filter((i) => i.safety_tier === 'Safe').length;
    const gcVol = items.filter((i) => i.tech?.signal_golden_cross || i.tech?.signal_volume_spike).length;
    const comps = items.map((i) => i.composite).filter((v): v is number => v !== null);
    const mos = items.map((i) => i.mos_pct).filter((v): v is number => v !== null);
    return {
      actionable,
      safeCnt,
      gcVol,
      avgComp: comps.length ? comps.reduce((a, b) => a + b, 0) / comps.length : null,
      avgMos: mos.length ? mos.reduce((a, b) => a + b, 0) / mos.length : null,
    };
  }, [items]);

  const toggleCompare = (sym: string) => {
    setCompareTray((prev) => {
      if (prev.includes(sym)) return prev.filter((x) => x !== sym);
      if (prev.length >= 4) return prev;
      return [...prev, sym];
    });
  };

  const handleExport = () => {
    const rows = filtered.map((it) => ({
      symbol: it.symbol,
      name: it.name,
      sector: it.sector,
      sp_sl20: it.is_sp_sl20,
      rating: it.rating,
      base_rating: it.base_rating,
      composite: it.composite,
      base_composite: it.base_composite,
      confidence: it.confidence,
      safety_tier: it.safety_tier,
      price: it.price,
      fair_value: it.fair_value,
      mos_pct: it.mos_pct,
      base_mos_pct: it.base_mos_pct,
      macro_impact_score: it.macro_impact_score,
      macro_stance: it.macro_stance,
      pe: it.pe,
      pb: it.pb,
      roe: it.roe,
      debt_to_equity: it.debt_to_equity,
      div_yield: it.div_yield,
      tech_signal: it.tech_signal,
      rs_rating: it.rs_rating,
      rs_vs_aspi_63d_pct: it.rs_vs_aspi_63d_pct,
      rvol_20d: it.rvol_20d,
      accum_ratio_10d: it.accum_ratio_10d,
      smart_money_signal: it.smart_money_signal,
      market_stage: it.market_stage,
      pct_from_52w_high: it.pct_from_52w_high,
      vcp_tightness: it.vcp_tightness,
      rsi_14: it.tech?.rsi_14 ?? null,
      macd_hist: it.tech?.macd_hist ?? null,
      golden_cross: it.tech?.signal_golden_cross ?? false,
      vol_spike: it.tech?.signal_volume_spike ?? false,
      action_status: it.action_status,
      entry_zone_low: it.entry_zone_low,
      entry_zone_high: it.entry_zone_high,
      stop_loss: it.stop_loss,
      target_price: it.target_price,
      net_rr_ratio: it.net_rr_ratio,
      net_upside_pct: it.net_upside_pct,
      net_risk_pct: it.net_risk_pct,
      qual_risk: it.qual?.overall_risk_level ?? null,
    }));
    downloadCsv('cse-screener-full.csv', rows);
  };

  if (loading) {
    return <div className="glass-card rounded-2xl p-8 text-center text-sm text-slate-400">Loading full institutional screener...</div>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Screener &amp; Recommendations</h1>
          <p className="text-xs text-slate-400">
            {filtered.length} of {items.length} CSE equities · click any row for full 4-pillar, technical, playbook &amp; qualitative drawer
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-slate-900/70 border border-white/10 p-0.5 text-[11px]">
            {([
              ['fundamental', 'Fundamental'],
              ['technical', 'Tech & Radar'],
              ['trade', 'Trade Setup'],
              ['all', 'All'],
            ] as [ViewMode, string][]).map(([m, lbl]) => (
              <button
                key={m}
                type="button"
                onClick={() => setView(m)}
                className={`px-2.5 py-1 rounded-lg font-semibold transition-colors ${
                  view === m ? 'bg-sky-500/25 text-sky-200 border border-sky-400/30' : 'text-slate-400 hover:text-white'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={handleExport}
            className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs font-semibold flex items-center gap-1.5"
          >
            <Download size={13} /> CSV
          </button>
        </div>
      </div>

      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono">
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">Covered</div><div className="text-lg font-bold text-white">{items.length}</div></div>
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">Actionable</div><div className="text-lg font-bold text-emerald-400">{kpis.actionable}</div></div>
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">Safe Tier</div><div className="text-lg font-bold text-sky-300">{kpis.safeCnt}</div></div>
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">GC / Vol Spike</div><div className="text-lg font-bold text-amber-300">{kpis.gcVol}</div></div>
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">Avg Score</div><div className="text-lg font-bold text-white">{fmtNum(kpis.avgComp, 1)}</div></div>
        <div className="glass-card rounded-xl p-3"><div className="text-[10px] text-slate-400 uppercase">Avg MoS%</div><div className="text-lg font-bold text-white">{fmtSigned(kpis.avgMos, 1, '%')}</div></div>
      </div>

      {/* Multi-Preset Chips */}
      <div className="flex flex-wrap gap-1.5">
        {[
          ['top', 'Top Ranked'],
          ['value', 'Strong Value (MoS≥10%)'],
          ['safe', 'Safe Tier'],
          ['rs', 'RS Leaders (≥70)'],
          ['gc', 'Golden Cross'],
          ['rsi_os', 'RSI Oversold (<35)'],
          ['vol', 'Volume Spike'],
          ['accum', 'Smart Money Accum'],
          ['stage2', 'Stage 2 Uptrend'],
          ['vcp', 'VCP Tight'],
          ['low_debt', 'Low Debt'],
          ['high_roe', 'High ROE (15%+)'],
          ['div', 'Dividend Focus'],
          ['banks', 'Banks'],
          ['sl20', 'S&P SL20'],
          ['avoid', 'Flagged / Avoid'],
        ].map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => applyPreset(k)}
            className="px-2.5 py-1 rounded-full text-[10px] font-semibold bg-white/5 hover:bg-sky-500/20 border border-white/10 text-slate-200 whitespace-nowrap"
          >
            {lbl}
          </button>
        ))}
      </div>

      {/* Filter Bar */}
      <div className="glass-card rounded-2xl p-3.5 space-y-2.5 text-xs">
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ticker / company..." className="glass-input px-2.5 py-1.5 col-span-2" />
          <select value={rating} onChange={(e) => setRating(e.target.value)} className="glass-input px-2 py-1.5">
            {['All', 'Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data'].map((r) => (
              <option key={r} value={r}>{r === 'All' ? 'All Ratings' : r}</option>
            ))}
          </select>
          <select value={actionStatus} onChange={(e) => setActionStatus(e.target.value)} className="glass-input px-2 py-1.5">
            {['All', 'BUY NOW (Aligned)', 'ACCUMULATE (Value Dip)', 'WAIT FOR BREAKOUT', 'WATCHLIST', 'AVOID / EXIT'].map((a) => (
              <option key={a} value={a}>{a === 'All' ? 'All Actions' : a}</option>
            ))}
          </select>
          <select value={safety} onChange={(e) => setSafety(e.target.value)} className="glass-input px-2 py-1.5">
            {['All', 'Safe', 'Moderate', 'Caution', 'High Risk'].map((s) => (
              <option key={s} value={s}>{s === 'All' ? 'All Safety' : s}</option>
            ))}
          </select>
          <select value={sector} onChange={(e) => setSector(e.target.value)} className="glass-input px-2 py-1.5">
            <option value="All">All Sectors</option>
            {sectors.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)} className="glass-input px-2 py-1.5">
            <option value="composite">Sort: Score</option>
            <option value="mos_pct">Sort: MoS%</option>
            <option value="rs_rating">Sort: RS Rating</option>
            <option value="rs_vs_aspi_63d_pct">Sort: RS vs ASPI 63d</option>
            <option value="rvol_20d">Sort: RVOL 20d</option>
            <option value="accum_ratio_10d">Sort: Accum Ratio</option>
            <option value="net_rr_ratio">Sort: Net R:R</option>
            <option value="net_upside_pct">Sort: Net Upside</option>
            <option value="pe">Sort: P/E</option>
            <option value="pb">Sort: P/B</option>
            <option value="roe">Sort: ROE%</option>
            <option value="div_yield">Sort: Div Yield</option>
            <option value="debt_to_equity">Sort: D/E</option>
            <option value="rsi_14">Sort: RSI-14</option>
            <option value="price">Sort: Price</option>
          </select>
          <div className="flex gap-1.5">
            <button type="button" onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))} className="px-2.5 py-1.5 rounded-lg bg-white/10 font-mono">
              {sortDir === 'desc' ? '↓' : '↑'}
            </button>
            <button type="button" onClick={() => setShowAdvanced((v) => !v)} className={`flex-1 px-2 py-1.5 rounded-lg border text-[11px] font-semibold flex items-center justify-center gap-1 ${showAdvanced ? 'bg-sky-500/20 border-sky-400/40 text-sky-200' : 'bg-white/5 border-white/10 text-slate-300'}`}>
              <SlidersHorizontal size={11} /> More
            </button>
            <button type="button" onClick={resetFilters} title="Reset filters" className="px-2 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-slate-300">
              <RotateCcw size={12} />
            </button>
          </div>
        </div>

        {showAdvanced && (
          <div className="pt-2.5 border-t border-white/10 space-y-2.5">
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
              <select value={stage} onChange={(e) => setStage(e.target.value)} className="glass-input px-2 py-1.5">
                {['All', 'Stage 1 (Basing)', 'Stage 2 (Uptrend)', 'Stage 3 (Topping)', 'Stage 4 (Downtrend)'].map((x) => (
                  <option key={x} value={x}>{x === 'All' ? 'All Stages' : x}</option>
                ))}
              </select>
              <select value={techSig} onChange={(e) => setTechSig(e.target.value)} className="glass-input px-2 py-1.5">
                {['All', 'Strong Bullish', 'Bullish', 'Neutral', 'Bearish', 'Strong Bearish'].map((x) => (
                  <option key={x} value={x}>{x === 'All' ? 'All Tech Sigs' : x}</option>
                ))}
              </select>
              <select value={smartMoney} onChange={(e) => setSmartMoney(e.target.value)} className="glass-input px-2 py-1.5">
                {['All', 'Accumulation', 'Neutral', 'Distribution'].map((x) => (
                  <option key={x} value={x}>{x === 'All' ? 'All Smart $' : x}</option>
                ))}
              </select>
              <select value={macroStance} onChange={(e) => setMacroStance(e.target.value)} className="glass-input px-2 py-1.5">
                {['All', 'Tailwind', 'Neutral', 'Headwind'].map((x) => (
                  <option key={x} value={x}>{x === 'All' ? 'All Macro' : x}</option>
                ))}
              </select>
              <select value={confidence} onChange={(e) => setConfidence(e.target.value)} className="glass-input px-2 py-1.5">
                {['All', 'High', 'Medium', 'Low'].map((x) => (
                  <option key={x} value={x}>{x === 'All' ? 'All Confidence' : x}</option>
                ))}
              </select>
              <select value={shareClass} onChange={(e) => setShareClass(e.target.value)} className="glass-input px-2 py-1.5">
                <option value="All">All Classes</option>
                <option value="N">Voting (.N0000)</option>
                <option value="X">Non-Voting (.X0000)</option>
              </select>
              <select value={qualRisk} onChange={(e) => setQualRisk(e.target.value)} className="glass-input px-2 py-1.5">
                <option value="All">All Qual Risk</option>
                <option value="clean">Clean</option>
                <option value="watch">Watch</option>
              </select>
              <input type="number" value={maxPe} onChange={(e) => setMaxPe(e.target.value)} placeholder="Max P/E" className="glass-input px-2 py-1.5" />
              <input type="number" value={minRoe} onChange={(e) => setMinRoe(e.target.value)} placeholder="Min ROE%" className="glass-input px-2 py-1.5" />
              <input type="number" value={minRs} onChange={(e) => setMinRs(e.target.value)} placeholder="Min RS (0-99)" className="glass-input px-2 py-1.5" />
              <input type="number" value={minMos} onChange={(e) => setMinMos(e.target.value)} placeholder="Min MoS%" className="glass-input px-2 py-1.5" />
              <input type="number" value={minRr} onChange={(e) => setMinRr(e.target.value)} placeholder="Min Net R:R" className="glass-input px-2 py-1.5" />
            </div>
            <div className="flex flex-wrap gap-3 text-[11px] text-slate-300">
              {[
                ['SL20', spSl20Only, setSpSl20Only],
                ['Golden Cross', gcOnly, setGcOnly],
                ['RSI Oversold', rsiOsOnly, setRsiOsOnly],
                ['RSI Overbought', rsiObOnly, setRsiObOnly],
                ['Vol Spike', volSpikeOnly, setVolSpikeOnly],
                ['VCP Tight', vcpOnly, setVcpOnly],
              ].map(([lbl, checked, setter]) => (
                <label key={lbl as string} className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input type="checkbox" checked={checked as boolean} onChange={(e) => (setter as (v: boolean) => void)(e.target.checked)} className="accent-sky-500" />
                  {lbl as string}
                </label>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Desktop Rich Table + Expandable Row Drawer */}
      <div className="hidden md:block glass-card rounded-2xl overflow-x-auto">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-slate-400 border-b border-white/10 text-left uppercase font-mono text-[10px]">
              <th className="p-2.5">Company</th>
              <th className="p-2.5">Score / Rating</th>
              {(view === 'fundamental' || view === 'all') && (
                <>
                  <th className="p-2.5 text-right">FV / MoS%</th>
                  <th className="p-2.5 text-right">P/E · P/B</th>
                  <th className="p-2.5 text-right">ROE · D/E · Div%</th>
                  <th className="p-2.5">Safety / Macro</th>
                </>
              )}
              {(view === 'technical' || view === 'all') && (
                <>
                  <th className="p-2.5">Tech / Stage</th>
                  <th className="p-2.5 text-right">RS / 63D</th>
                  <th className="p-2.5 text-right">RVOL / Accum</th>
                  <th className="p-2.5 text-right">RSI / EMA</th>
                  <th className="p-2.5">Signals</th>
                </>
              )}
              {(view === 'trade' || view === 'all') && (
                <>
                  <th className="p-2.5">Action Status</th>
                  <th className="p-2.5 text-right">Entry Zone</th>
                  <th className="p-2.5 text-right">SL / Target</th>
                  <th className="p-2.5 text-right">R:R / Upside</th>
                </>
              )}
              <th className="p-2.5 text-right">Cmp</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((it) => {
              const fin = isFinancialSector(it.sector);
              const isOpen = expandedSym === it.symbol;
              const emaLabel = getEmaAlignmentLabel(it.price, it.tech?.ema_9, it.tech?.ema_21, it.tech?.ema_50, it.tech?.ema_200);
              const scoreDelta = it.composite != null && it.base_composite != null ? it.composite - it.base_composite : null;
              const inTray = compareTray.includes(it.symbol);
              return (
                <React.Fragment key={it.symbol}>
                  <tr
                    onClick={() => setExpandedSym(isOpen ? null : it.symbol)}
                    className={`border-b border-white/5 hover:bg-white/5 cursor-pointer ${isOpen ? 'bg-sky-500/10' : ''}`}
                  >
                    <td className="p-2.5">
                      <div className="flex items-center gap-1.5">
                        {isOpen ? <ChevronDown size={13} className="text-sky-400 shrink-0" /> : <ChevronRight size={13} className="text-slate-500 shrink-0" />}
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <Link to={`/company/${encodeURIComponent(it.symbol)}`} onClick={(e) => e.stopPropagation()} className="font-mono font-bold text-sky-300 hover:underline">
                              {it.symbol}
                            </Link>
                            {it.is_sp_sl20 && <span className="text-[8px] px-1 rounded bg-amber-500/20 text-amber-300">SL20</span>}
                            {it.qual && (
                              <span className={`w-2 h-2 rounded-full ${it.qual.overall_risk_level === 'clean' ? 'bg-emerald-400' : 'bg-amber-400'}`} title={`Qual Scan: ${it.qual.overall_risk_level}`} />
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400 truncate max-w-[175px]">{it.name}</div>
                          <div className="text-[9px] text-slate-500 font-mono">Rs {fmtNum(it.price)} · {it.sector}</div>
                        </div>
                      </div>
                    </td>

                    <td className="p-2.5">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-bold text-sm text-white">{fmtNum(it.composite, 1)}</span>
                        {scoreDelta != null && Math.abs(scoreDelta) >= 0.1 && (
                          <span className={`text-[9px] font-mono ${scoreDelta > 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {fmtSigned(scoreDelta, 1)}
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-1 mt-0.5">
                        <span
                          title={it.base_rating && it.base_rating !== it.rating ? `Base rating: ${it.base_rating}` : it.rating_note || undefined}
                          className={`px-1.5 py-0.5 rounded-full border text-[9px] font-semibold ${ratingBadgeClass(it.rating)}`}
                        >
                          {it.rating}
                        </span>
                        <span className="text-[9px] text-slate-400 font-mono">{it.confidence}</span>
                      </div>
                      <div className="flex gap-0.5 mt-1 w-24">
                        {['valuation', 'quality', 'growth', 'momentum'].map((pk) => {
                          const s = it.pillars_json?.[pk]?.score ?? 0;
                          return (
                            <div key={pk} title={`${pk}: ${fmtNum(s, 1)}`} className="flex-1 h-1 rounded-full bg-slate-800 overflow-hidden">
                              <div className={`h-full ${s >= 65 ? 'bg-emerald-400' : s >= 45 ? 'bg-amber-400' : 'bg-rose-400'}`} style={{ width: `${Math.min(100, Math.max(0, s))}%` }} />
                            </div>
                          );
                        })}
                      </div>
                    </td>

                    {(view === 'fundamental' || view === 'all') && (
                      <>
                        <td className="p-2.5 text-right font-mono">
                          <div className="text-white">{fmtNum(it.fair_value, 1)}</div>
                          <div className={`text-[10px] ${(it.mos_pct ?? 0) >= 10 ? 'text-emerald-400' : (it.mos_pct ?? 0) < 0 ? 'text-rose-400' : 'text-slate-300'}`}>
                            {fmtSigned(it.mos_pct, 1, '%')}
                          </div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div title={it.pe_reason || undefined}>{fmtNum(it.pe, 1)}</div>
                          <div title={it.pb_reason || undefined} className="text-slate-400 text-[10px]">{fmtNum(it.pb, 2)}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <span title={it.roe_reason || undefined} className="text-slate-100">{fmtNum(it.roe, 1)}%</span>
                          <div className="text-[10px] text-slate-400">
                            <span title={it.de_reason || undefined}>{fin ? 'N/A' : fmtNum(it.debt_to_equity, 2)}</span> · <span title={it.div_yield_reason || undefined}>{fmtNum(it.div_yield, 1)}%</span>
                          </div>
                        </td>
                        <td className="p-2.5">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${safetyBadgeClass(it.safety_tier)}`}>
                            {it.safety_tier || '—'}
                          </span>
                          <div className={`text-[9px] font-mono mt-0.5 ${it.macro_stance === 'Headwind' ? 'text-rose-300' : it.macro_stance === 'Tailwind' ? 'text-emerald-300' : 'text-slate-400'}`}>
                            {it.macro_stance || '—'} {it.macro_impact_score != null ? `(${fmtSigned(it.macro_impact_score, 1)})` : ''}
                          </div>
                        </td>
                      </>
                    )}

                    {(view === 'technical' || view === 'all') && (
                      <>
                        <td className="p-2.5">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${techBadgeClass(it.tech_signal)}`}>
                            {it.tech_signal || '—'}
                          </span>
                          <div className="text-[9px] text-slate-400 mt-0.5">{it.market_stage || '—'}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div className={`font-bold ${(it.rs_rating ?? 0) >= 70 ? 'text-emerald-400' : 'text-white'}`}>
                            {it.rs_rating != null ? `${it.rs_rating}/99` : '—'}
                          </div>
                          <div className="text-[10px] text-slate-400">{fmtSigned(it.rs_vs_aspi_63d_pct, 1, '%')}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div>{it.rvol_20d != null ? `${it.rvol_20d.toFixed(2)}x` : '—'}</div>
                          <div className="text-[10px] text-slate-400">{it.accum_ratio_10d != null ? `${it.accum_ratio_10d.toFixed(2)}x` : '—'}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div className={it.tech?.rsi_14 != null && it.tech.rsi_14 < 35 ? 'text-emerald-400' : it.tech?.rsi_14 != null && it.tech.rsi_14 > 70 ? 'text-rose-400' : ''}>
                            {fmtNum(it.tech?.rsi_14, 1)}
                          </div>
                          <div className="text-[9px] text-slate-400">{emaLabel}</div>
                        </td>
                        <td className="p-2.5">
                          <div className="flex flex-wrap gap-1 max-w-[130px]">
                            {it.smart_money_signal && it.smart_money_signal !== 'Neutral' && (
                              <span className={`px-1 rounded text-[8px] font-bold ${it.smart_money_signal === 'Accumulation' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'}`}>
                                {it.smart_money_signal === 'Accumulation' ? 'ACCUM' : 'DIST'}
                              </span>
                            )}
                            {it.tech?.signal_golden_cross && <span className="px-1 rounded text-[8px] font-bold bg-amber-500/20 text-amber-300">GC</span>}
                            {it.tech?.signal_rsi_oversold && <span className="px-1 rounded text-[8px] font-bold bg-emerald-500/20 text-emerald-300">OS</span>}
                            {it.tech?.signal_rsi_overbought && <span className="px-1 rounded text-[8px] font-bold bg-rose-500/20 text-rose-300">OB</span>}
                            {it.tech?.signal_volume_spike && <span className="px-1 rounded text-[8px] font-bold bg-sky-500/20 text-sky-300">VOL</span>}
                          </div>
                        </td>
                      </>
                    )}

                    {(view === 'trade' || view === 'all') && (
                      <>
                        <td className="p-2.5">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold whitespace-nowrap ${actionBadgeClass(it.action_status)}`}>
                            {it.action_status || '—'}
                          </span>
                        </td>
                        <td className="p-2.5 text-right font-mono text-slate-200 whitespace-nowrap">
                          {it.entry_zone_low != null && it.entry_zone_high != null ? `${it.entry_zone_low.toFixed(1)}–${it.entry_zone_high.toFixed(1)}` : '—'}
                        </td>
                        <td className="p-2.5 text-right font-mono whitespace-nowrap">
                          <span className="text-rose-400">{fmtNum(it.stop_loss, 1)}</span> / <span className="text-emerald-400">{fmtNum(it.target_price, 1)}</span>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div className="text-white font-bold">{it.net_rr_ratio != null ? `${it.net_rr_ratio.toFixed(2)}x` : '—'}</div>
                          <div className="text-[10px] text-emerald-400">{fmtSigned(it.net_upside_pct, 1, '%')}</div>
                        </td>
                      </>
                    )}

                    <td className="p-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        onClick={() => toggleCompare(it.symbol)}
                        className={`px-1.5 py-1 rounded-lg border text-[10px] inline-flex items-center gap-0.5 ${
                          inTray ? 'bg-sky-500/25 border-sky-400 text-sky-200' : 'bg-white/5 border-white/10 text-slate-300 hover:bg-white/10'
                        }`}
                      >
                        {inTray ? <X size={10} /> : <Plus size={10} />}
                      </button>
                    </td>
                  </tr>

                  {isOpen && (
                    <tr className="bg-slate-950/60 border-b border-sky-500/20">
                      <td colSpan={20} className="p-4">
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 text-xs">
                          <div className="glass-sub rounded-xl p-3 space-y-2">
                            <div className="font-bold text-white uppercase text-[10px] tracking-wider">Score Drivers, Flags &amp; Playbooks</div>
                            {it.rating_note && <div className="text-[11px] text-amber-200 bg-amber-500/10 rounded p-2">{it.rating_note}</div>}
                            {it.playbooks.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {it.playbooks.map((pb) => (
                                  <span key={pb} className="px-2 py-0.5 rounded-full bg-sky-500/20 border border-sky-400/30 text-sky-200 text-[10px] font-semibold">{pb}</span>
                                ))}
                              </div>
                            )}
                            {it.flags_json.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {it.flags_json.map((fl) => (
                                  <span key={fl} className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-rose-200 text-[9px]">{fl}</span>
                                ))}
                              </div>
                            )}
                            <div className="space-y-1 text-[11px]">
                              {(it.drivers_json?.positive_drivers || []).slice(0, 3).map((d, i) => (
                                <div key={`p-${i}`} className="text-emerald-300">+ {d.label}: <span className="text-slate-300">{d.detail}</span></div>
                              ))}
                              {(it.drivers_json?.negative_drivers || []).slice(0, 3).map((d, i) => (
                                <div key={`n-${i}`} className="text-rose-300">- {d.label}: <span className="text-slate-300">{d.detail}</span></div>
                              ))}
                            </div>
                            {it.macro_drivers && <div className="text-[10px] text-slate-400 pt-1 border-t border-white/10">Macro: {it.macro_drivers}</div>}
                          </div>

                          <div className="glass-sub rounded-xl p-3 space-y-2 font-mono text-[11px]">
                            <div className="font-sans font-bold text-white uppercase text-[10px] tracking-wider">Technical &amp; Trade Snapshot</div>
                            {it.action_reason && <div className="font-sans text-slate-300">{it.action_reason}</div>}
                            <div className="grid grid-cols-2 gap-x-3 gap-y-1">
                              <div><span className="text-slate-400">EMA 9/21:</span> {fmtNum(it.tech?.ema_9, 1)} / {fmtNum(it.tech?.ema_21, 1)}</div>
                              <div><span className="text-slate-400">EMA 50/200:</span> {fmtNum(it.tech?.ema_50, 1)} / {fmtNum(it.tech?.ema_200, 1)}</div>
                              <div><span className="text-slate-400">RSI / ATR:</span> {fmtNum(it.tech?.rsi_14, 1)} / {fmtNum(it.tech?.atr_14, 2)}</div>
                              <div><span className="text-slate-400">MACD Hist:</span> {fmtNum(it.tech?.macd_hist, 2)}</div>
                              <div><span className="text-slate-400">BB L/U:</span> {fmtNum(it.tech?.bb_lower, 1)} / {fmtNum(it.tech?.bb_upper, 1)}</div>
                              <div><span className="text-slate-400">52W Dist / VCP:</span> {fmtNum(it.pct_from_52w_high, 1)}% / {fmtNum(it.vcp_tightness, 2)}</div>
                              <div><span className="text-slate-400">Upside / Risk:</span> <span className="text-emerald-400">{fmtSigned(it.net_upside_pct, 1, '%')}</span> / <span className="text-rose-400">{fmtNum(it.net_risk_pct, 1)}%</span></div>
                              <div><span className="text-slate-400">Avg TOV:</span> {fmtCompactLkr(it.avg_daily_turnover)}</div>
                            </div>
                          </div>

                          <div className="glass-sub rounded-xl p-3 space-y-2 flex flex-col justify-between">
                            <div className="space-y-1.5">
                              <div className="font-bold text-white uppercase text-[10px] tracking-wider">Qualitative Scan &amp; Actions</div>
                              {it.qual ? (
                                <>
                                  <span className={`px-2 py-0.5 rounded-full border text-[10px] uppercase font-semibold ${qualRiskBadgeClass(it.qual.overall_risk_level)}`}>
                                    {it.qual.overall_risk_level}
                                  </span>
                                  <p className="text-[11px] text-slate-300 leading-relaxed line-clamp-4">{it.qual.summary_short}</p>
                                </>
                              ) : (
                                <p className="text-[11px] text-slate-400">No qualitative report scan synced yet.</p>
                              )}
                            </div>
                            <div className="flex flex-wrap gap-2 pt-2 border-t border-white/10">
                              <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="px-2.5 py-1 rounded-lg bg-sky-500 text-slate-950 font-bold text-[11px] inline-flex items-center gap-1">
                                <ExternalLink size={11} /> Full Report
                              </Link>
                              <button type="button" onClick={() => toggleCompare(it.symbol)} className="px-2.5 py-1 rounded-lg bg-white/10 text-white text-[11px] inline-flex items-center gap-1">
                                <GitCompare size={11} /> Compare
                              </button>
                              <Link to={`/optimizer?symbols=${encodeURIComponent(it.symbol)}`} className="px-2.5 py-1 rounded-lg bg-white/10 text-white text-[11px] inline-flex items-center gap-1">
                                <PieChart size={11} /> Optimizer
                              </Link>
                            </div>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Mobile Cards */}
      <div className="md:hidden space-y-2.5">
        {filtered.slice(0, 60).map((it) => (
          <div key={it.symbol} className="glass-card rounded-xl p-3 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="min-w-0">
                <div className="font-mono font-bold text-sm text-sky-300">{it.symbol}</div>
                <div className="text-[11px] text-slate-300 truncate">{it.name}</div>
              </Link>
              <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold shrink-0 ${ratingBadgeClass(it.rating)}`}>{it.rating}</span>
            </div>
            <div className="grid grid-cols-4 gap-2 text-[11px] font-mono">
              <div><div className="text-slate-400 text-[9px]">Score</div>{fmtNum(it.composite, 1)}</div>
              <div><div className="text-slate-400 text-[9px]">MoS%</div>{fmtSigned(it.mos_pct, 1, '%')}</div>
              <div><div className="text-slate-400 text-[9px]">RS</div>{it.rs_rating ?? '—'}</div>
              <div><div className="text-slate-400 text-[9px]">RSI</div>{fmtNum(it.tech?.rsi_14, 0)}</div>
            </div>
            {it.action_status && (
              <span className={`inline-block px-2 py-0.5 rounded border text-[9px] font-semibold ${actionBadgeClass(it.action_status)}`}>
                {it.action_status}
              </span>
            )}
          </div>
        ))}
      </div>

      {compareTray.length > 0 && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 glass-card rounded-2xl px-4 py-2.5 flex items-center gap-3 shadow-2xl border-sky-400/40">
          <div className="flex flex-wrap gap-1.5">
            {compareTray.map((s) => (
              <span key={s} className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-200 text-xs font-mono flex items-center gap-1">
                {s}
                <button type="button" onClick={() => toggleCompare(s)}><X size={11} /></button>
              </span>
            ))}
          </div>
          <button
            type="button"
            disabled={compareTray.length < 2}
            onClick={() => navigate(`/compare?s=${encodeURIComponent(compareTray.join(','))}`)}
            className="px-3 py-1.5 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs flex items-center gap-1 disabled:opacity-40 whitespace-nowrap"
          >
            <GitCompare size={13} /> Compare ({compareTray.length}/4)
          </button>
        </div>
      )}
    </div>
  );
}
