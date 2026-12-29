import React, { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Download,
  ExternalLink,
  GitCompare,
  Info,
  PieChart,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import type { MacroEventOverlay, MacroOfficialIndicator, MacroRegimeSnapshot, ScreenerItem } from '../types.ts';
import { MacroReferenceModal, type MacroReferenceTarget } from '../components/MacroReferenceModal.tsx';
import { DualConvictionBadges, QuantInsightsStrip } from '../components/QuantInsights.tsx';
import { MetricLabel } from '../components/ui/MetricHelp.tsx';
import { formatExactLkr } from '../lib/metricGlossary.ts';
import { buildMacroReferencePayload } from '../lib/macroReference.ts';
import { extractQuantInsights, extractScoreDrivers } from '../lib/quantInsights.ts';
import { computeNetRrBlockReason as computeSharedNetRrBlockReason, computeReferenceTradeLevels } from '../lib/tradeLevels.ts';
import { TagInfoButton } from '../components/TagExplainer.tsx';
import { fetchActiveMacroEvents, fetchLatestMacroRegime, fetchMacroOfficialIndicators, fetchScreenerData } from '../lib/data.ts';
import {
  actionBadgeClass,
  downloadCsv,
  fmtCompactLkr,
  fmtNum,
  fmtSigned,
  getEmaAlignmentLabel,
  isFinancialSector,
  parseQualitativeItems,
  qualRiskBadgeClass,
  ratingBadgeClass,
  safetyBadgeClass,
  stageBadgeClass,
  techBadgeClass,
} from '../lib/format.ts';

function computeNetRrBlockReason(it: ScreenerItem): string {
  const backendReason = (it as any).net_rr_block_reason;
  if (typeof backendReason === 'string' && backendReason.trim()) return backendReason.trim();
  return computeSharedNetRrBlockReason(it, it.price) || 'No Stop/Target';
}

function computeCloudOptExclusion(it: ScreenerItem): string | null {
  const backendReason = (it as any).optimizer_exclusion_reason;
  if (typeof backendReason === 'string' && backendReason.trim()) return backendReason.trim();
  if (it.rating !== 'Strong Buy' && it.rating !== 'Buy') return null;
  if ((it.market_stage || '').startsWith('Stage 4')) return 'Stage 4 (Downtrend)';
  if (it.safety_tier === 'High Risk') return 'High Risk safety tier';
  if (it.illiquid) return 'Illiquid order book';
  const flags = Array.isArray(it.flags_json) ? it.flags_json : [];
  if (flags.some((f) => String(f).includes('Severely stale'))) return 'Severely stale filing (>18m)';
  const q = extractQuantInsights(it as any);
  if (q.beneishFlag) return 'Beneish earnings flag';
  if (q.valueTrapFlag) return 'Value Trap Risk';
  return null;
}

const SECTOR_MODEL_LABELS: Record<string, string> = {
  bank: 'CSE Bank (CBSL)',
  finance_lfc: 'CSE Finance / Leasing',
  insurance: 'CSE Insurance (IRCSL)',
  bank_finance: 'CSE Bank / Finance',
  telecom_utilities: 'CSE Telecom / Utilities',
  real_estate_hotels: 'CSE Real Estate / Hotels',
  plantations_fb: 'CSE Plantations / F&B',
  capital_goods_general: 'CSE Diversified / Industrial',
};

type ViewMode = 'overview' | 'fundamentals' | 'trader';
type PlaybookFilter =
  | 'ALL'
  | 'BUY_NOW'
  | 'Buffett Moat'
  | 'Minervini Leader'
  | 'Lynch GARP'
  | 'Dividend Fortress'
  | 'SMART_ACCUM';
type SortKey =
  | 'actionable'
  | 'investor_conviction'
  | 'trader_setup'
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

const RATING_RANK: Record<string, number> = {
  'Strong Buy': 5,
  Buy: 4,
  Hold: 3,
  Sell: 2,
  'Strong Sell': 1,
  'Insufficient data': 0,
};

function getSortValue(it: ScreenerItem, key: SortKey): number | null {
  if (key === 'actionable') {
    const rank = RATING_RANK[it.rating] ?? 0;
    const inv = extractQuantInsights(it as any).investorConviction;
    const comp = typeof it.composite === 'number' && Number.isFinite(it.composite) ? it.composite : -1;
    return rank * 100000 + (inv ?? comp) * 100 + comp;
  }
  if (key === 'investor_conviction') {
    return extractQuantInsights(it as any).investorConviction;
  }
  if (key === 'trader_setup') {
    return extractQuantInsights(it as any).traderSetup;
  }
  if (key === 'rsi_14') return it.tech?.rsi_14 ?? null;
  const v = it[key];
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

function formatTimingShort(st?: string | null): { label: string; cls: string } {
  if (!st) return { label: '-', cls: 'tag-neutral' };
  if (st === 'BUY NOW (Aligned)') return { label: 'BUY NOW', cls: 'tag-action-buy-now' };
  if (st === 'ACCUMULATE (Value Dip)') return { label: 'ACCUMULATE', cls: 'tag-action-accumulate' };
  if (st === 'WAIT FOR BREAKOUT') return { label: 'WAIT', cls: 'tag-action-wait' };
  if (st === 'TRADER MOMENTUM') return { label: 'MOMENTUM', cls: 'tag-action-momentum' };
  if (st === 'AVOID / EXIT') return { label: 'AVOID', cls: 'tag-action-avoid' };
  return { label: 'WATCH', cls: 'tag-action-wait' };
}

function formatSafetyShort(grade?: string | null): string {
  if (grade === 'Safe') return 'Safe';
  if (grade === 'Moderate') return 'Mod';
  if (grade === 'Caution') return 'Caution';
  if (grade === 'High Risk') return 'Risk';
  return '-';
}

function formatPlaybookShort(pb: string): string {
  if (pb === 'Buffett Moat') return 'Buffett';
  if (pb === 'Minervini Leader') return 'Minervini';
  if (pb === 'Lynch GARP') return 'GARP';
  if (pb === 'Dividend Fortress') return 'Div';
  return pb;
}

function formatMacroShort(stance?: string | null): { label: string; cls: string } {
  if (!stance) return { label: 'Neut', cls: 'tag-neutral' };
  if (stance.includes('Tailwind')) return { label: 'Tail', cls: 'tag-safe' };
  if (stance.includes('Headwind')) return { label: 'Head', cls: 'tag-sell' };
  return { label: 'Neut', cls: 'tag-neutral' };
}

function techTagCls(tag: string): string {
  if (tag === 'GC' || tag === 'OS' || tag === 'BB_BREAK' || tag === 'VCP' || tag === 'Accum') return 'tag-tech-bull';
  if (tag === 'OB' || tag === 'DC' || tag === 'Dist') return 'tag-tech-bear';
  return 'tag-hold';
}

export default function ScreenerPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [items, setItems] = useState<ScreenerItem[]>([]);
  const [activeMacroEvents, setActiveMacroEvents] = useState<MacroEventOverlay[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<ViewMode>(() => {
    const raw = searchParams.get('view');
    if (raw === 'fundamentals' || raw === 'fundamental') return 'fundamentals';
    if (raw === 'trader' || raw === 'technical' || raw === 'trade') return 'trader';
    return 'overview';
  });
  const [activePlaybook, setActivePlaybook] = useState<PlaybookFilter>('ALL');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [expandedSym, setExpandedSym] = useState<string | null>(null);
  const [applySlMacro, setApplySlMacro] = useState<boolean>(true);
  const [showAllSectors, setShowAllSectors] = useState<boolean>(false);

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
  const [sortBy, setSortBy] = useState<SortKey>('actionable');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [compareTray, setCompareTray] = useState<string[]>([]);
  const [macroSnap, setMacroSnap] = useState<MacroRegimeSnapshot | null>(null);
  const [macroIndicators, setMacroIndicators] = useState<MacroOfficialIndicator[]>([]);
  const [refTarget, setRefTarget] = useState<MacroReferenceTarget | null>(null);

  useEffect(() => {
    void Promise.all([
      fetchScreenerData(),
      fetchActiveMacroEvents(),
      fetchLatestMacroRegime(),
      fetchMacroOfficialIndicators(),
    ]).then(([d, evs, m, ind]) => {
      setItems(d);
      setActiveMacroEvents(evs);
      setMacroSnap(m);
      setMacroIndicators(ind);
      setLoading(false);
    });
  }, []);

  const macroRef = useMemo(
    () => (macroIndicators.length > 0 || macroSnap ? buildMacroReferencePayload(macroIndicators, macroSnap, activeMacroEvents) : null),
    [macroIndicators, macroSnap, activeMacroEvents],
  );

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
    setActivePlaybook('ALL');
    setSortBy('actionable');
    setSortDir('desc');
  };

  const applyPreset = (preset: string) => {
    resetFilters();
    switch (preset) {
      case 'top':
        setSortBy('actionable');
        break;
      case 'value':
        setMinMos('10');
        setSortBy('mos_pct');
        break;
      case 'safe':
        setSafety('Safe');
        break;
      case 'rs':
        setView('trader');
        setMinRs('70');
        setSortBy('rs_rating');
        break;
      case 'gc':
        setView('trader');
        setGcOnly(true);
        setSortBy('rs_rating');
        break;
      case 'rsi_os':
        setView('trader');
        setRsiOsOnly(true);
        setSortBy('rsi_14');
        setSortDir('asc');
        break;
      case 'vol':
        setView('trader');
        setVolSpikeOnly(true);
        setSortBy('rvol_20d');
        break;
      case 'accum':
        setView('trader');
        setSmartMoney('Accumulation');
        setSortBy('accum_ratio_10d');
        break;
      case 'stage2':
        setView('trader');
        setStage('Stage 2 (Uptrend)');
        setSortBy('rs_rating');
        break;
      case 'vcp':
        setView('trader');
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

  const effItem = (it: ScreenerItem) => {
    if (applySlMacro) return it;
    const baseComp = it.base_composite ?? it.composite;
    const baseRating = it.base_rating || it.rating;
    const baseMos = it.base_mos_pct ?? it.mos_pct;
    return {
      ...it,
      composite: baseComp,
      rating: baseRating,
      mos_pct: baseMos,
      rating_note:
        it.rating_note && it.rating_note.toLowerCase().includes('macro')
          ? null
          : it.rating_note,
    };
  };

  const viewItems = useMemo(() => items.map(effItem), [items, applySlMacro]);

  const sectorMacroSummary = useMemo(() => {
    const bySec = new Map<string, ScreenerItem[]>();
    for (const it of items) {
      if (!it.sector) continue;
      const arr = bySec.get(it.sector) || [];
      arr.push(it);
      bySec.set(it.sector, arr);
    }
    const allSectors = Array.from(bySec.entries())
      .map(([sec, list]) => {
        const macroVals = list
          .map((x) => x.macro_impact_score)
          .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
        const macroScore =
          macroVals.length > 0
            ? macroVals.reduce((a, b) => a + b, 0) / macroVals.length
            : null;
        const stance: 'Tailwind' | 'Neutral' | 'Headwind' =
          macroScore == null
            ? 'Neutral'
            : macroScore >= 12
              ? 'Tailwind'
              : macroScore <= -12
                ? 'Headwind'
                : 'Neutral';
        const comps = list
          .map((x) => x.composite)
          .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
        const avgComp = comps.length > 0 ? comps.reduce((a, b) => a + b, 0) / comps.length : null;
        const mosList = list
          .map((x) => x.mos_pct)
          .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
          .sort((a, b) => a - b);
        const medMos =
          mosList.length > 0
            ? mosList.length % 2 === 1
              ? mosList[(mosList.length - 1) / 2]
              : (mosList[mosList.length / 2 - 1] + mosList[mosList.length / 2]) / 2
            : null;
        const buyCnt = list.filter((x) => x.rating === 'Strong Buy' || x.rating === 'Buy').length;
        return {
          sector: sec,
          count: list.length,
          buyCnt,
          avgComp,
          medMos,
          macroScore,
          stance,
        };
      })
      .sort((a, b) => (b.macroScore ?? -999) - (a.macroScore ?? -999));

    const scoredSectors = allSectors.filter((s) => s.macroScore != null);
    const topRes = scoredSectors.slice(0, 3);
    const botHead = scoredSectors.slice(-3).reverse();
    return { allSectors, topRes, botHead };
  }, [items]);

  const filtered = useMemo(() => {
    const query = q.trim().toLowerCase();
    const peLim = maxPe ? Number(maxPe) : null;
    const roeMin = minRoe ? Number(minRoe) : null;
    const rsMin = minRs ? Number(minRs) : null;
    const mosMin = minMos ? Number(minMos) : null;
    const rrMin = minRr ? Number(minRr) : null;

    return viewItems
      .filter((it) => {
        if (query && !it.symbol.toLowerCase().includes(query) && !it.name.toLowerCase().includes(query) && !it.sector.toLowerCase().includes(query)) return false;
        if (activePlaybook === 'BUY_NOW' && it.action_status !== 'BUY NOW (Aligned)') return false;
        if (activePlaybook === 'SMART_ACCUM' && it.smart_money_signal !== 'Accumulation') return false;
        if (
          activePlaybook !== 'ALL' &&
          activePlaybook !== 'BUY_NOW' &&
          activePlaybook !== 'SMART_ACCUM' &&
          !it.playbooks.includes(activePlaybook)
        ) {
          return false;
        }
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
    viewItems, q, activePlaybook, rating, actionStatus, safety, stage, techSig, smartMoney, macroStance, confidence,
    sector, shareClass, qualRisk, spSl20Only, maxPe, minRoe, minRs, minMos, minRr,
    gcOnly, rsiOsOnly, rsiObOnly, volSpikeOnly, vcpOnly, sortBy, sortDir,
  ]);

  const kpis = useMemo(() => {
    const actionable = viewItems.filter((i) => i.action_status === 'BUY NOW (Aligned)' || i.action_status === 'ACCUMULATE (Value Dip)').length;
    const safeCnt = viewItems.filter((i) => i.safety_tier === 'Safe').length;
    const gcVol = viewItems.filter((i) => i.tech?.signal_golden_cross || i.tech?.signal_volume_spike).length;
    const comps = viewItems.map((i) => i.composite).filter((v): v is number => v !== null);
    const mos = viewItems.map((i) => i.mos_pct).filter((v): v is number => v !== null);
    return {
      actionable,
      safeCnt,
      gcVol,
      avgComp: comps.length ? comps.reduce((a, b) => a + b, 0) / comps.length : null,
      avgMos: mos.length ? mos.reduce((a, b) => a + b, 0) / mos.length : null,
    };
  }, [viewItems]);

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
    return <div className="glass-card p-8 text-center text-sm text-slate-400">Loading full institutional screener...</div>;
  }

  return (
    <div className="space-y-4" style={{ overflowAnchor: 'none' }}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Screener &amp; Recommendations</h1>
          <p className="text-xs text-slate-400">
            {filtered.length} of {items.length} CSE equities · click any row for full 4-pillar, technical, playbook &amp; qualitative drawer
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="segmented-track text-[11px]">
            {([
              ['actionable', 'Actionable First'],
              ['composite', 'Score Only'],
            ] as [SortKey, string][]).map(([m, lbl]) => (
              <button
                key={m}
                type="button"
                onClick={() => {
                  setSortBy(m);
                  setSortDir('desc');
                }}
                className={`px-2.5 py-1 segmented-thumb whitespace-nowrap ${
                  sortBy === m
                    ? 'segmented-thumb-active'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <div className="segmented-track text-[11px]">
            {([
              ['overview', 'Overview'],
              ['fundamentals', 'Fundamentals'],
              ['trader', 'Trader'],
            ] as [ViewMode, string][]).map(([m, lbl]) => (
              <button
                key={m}
                type="button"
                onClick={() => setView(m)}
                className={`px-2.5 py-1 segmented-thumb ${
                  view === m
                    ? 'segmented-thumb-active'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => setApplySlMacro((v) => !v)}
            className={`px-3 py-1.5 rounded-xl border text-xs font-semibold whitespace-nowrap transition-colors ${
              applySlMacro
                ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-700 dark:text-emerald-300'
                : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)]'
            }`}
            title="Toggle Sri Lanka macro overlay on ratings, composite scores, filters, sorting, and CSV export"
          >
            SL Macro: {applySlMacro ? 'ON' : 'OFF (Base)'}
          </button>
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
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs font-mono tabular-nums">
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">Covered</div>
          <div className="text-lg leading-tight font-bold text-[var(--text-primary)] truncate">{items.length}</div>
        </div>
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">Actionable</div>
          <div className="text-lg leading-tight font-bold text-emerald-700 dark:text-emerald-400 truncate">{kpis.actionable}</div>
        </div>
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">Safe Tier</div>
          <div className="text-lg leading-tight font-bold text-sky-700 dark:text-sky-300 truncate">{kpis.safeCnt}</div>
        </div>
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">GC / Vol Spike</div>
          <div className="text-lg leading-tight font-bold text-amber-700 dark:text-amber-300 truncate">{kpis.gcVol}</div>
        </div>
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">Avg Score</div>
          <div className="text-lg leading-tight font-bold text-[var(--text-primary)] truncate">{fmtNum(kpis.avgComp, 1)}</div>
        </div>
        <div className="glass-card p-3 overflow-hidden min-h-[68px] flex flex-col justify-center">
          <div className="text-[10px] text-[var(--text-muted)] uppercase truncate">Avg MoS%</div>
          <div className="text-lg leading-tight font-bold text-[var(--text-primary)] truncate">{fmtSigned(kpis.avgMos, 1, '%')}</div>
        </div>
      </div>

      {/* Active SL Macro Events Strip (Investor-Friendly, Read-Only) */}
      {activeMacroEvents.length > 0 && (
        <div className="glass-card px-3.5 py-2 flex flex-wrap items-center gap-2 text-[11px]">
          <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)] shrink-0">
            Active SL Macro Events:
          </span>
          {activeMacroEvents.slice(0, 4).map((ev) => (
            <span
              key={ev.id}
              title={[ev.sectors.length > 0 ? `Sectors: ${ev.sectors.join(', ')}` : 'Market-wide', ev.notes].filter(Boolean).join(' — ')}
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[10px] font-medium ${
                ev.score_delta >= 0
                  ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
              }`}
            >
              <span>{ev.title}</span>
              <span className="opacity-80">{ev.score_delta >= 0 ? 'Tailwind' : 'Headwind'}</span>
            </span>
          ))}
        </div>
      )}

      {/* Sector Macro Alignment Strip (Investor-Friendly, 20-Sector Parity) */}
      {sectorMacroSummary.allSectors.length > 0 && (
        <div className="space-y-2">
          <div className="glass-card px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-bold uppercase tracking-wider text-[var(--text-muted)]">
                <MetricLabel label="Sector Macro Alignment:" term="1y macro range" />
              </span>
              {sectorMacroSummary.topRes.map((s) => (
                <button
                  key={`res-${s.sector}`}
                  type="button"
                  onClick={() => setSector(sector === s.sector ? 'All' : s.sector)}
                  className={`px-1.5 py-0.5 rounded border text-[10px] font-medium hover:opacity-85 ${
                    s.stance === 'Tailwind'
                      ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                      : s.stance === 'Headwind'
                        ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                        : 'border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300'
                  }`}
                  title={`${s.sector}: ${s.stance} (click to filter)`}
                >
                  {s.sector} {s.macroScore != null ? fmtSigned(s.macroScore, 1) : '—'}
                </button>
              ))}
              {sectorMacroSummary.botHead.map((s) => (
                <button
                  key={`hd-${s.sector}`}
                  type="button"
                  onClick={() => setSector(sector === s.sector ? 'All' : s.sector)}
                  className={`px-1.5 py-0.5 rounded border text-[10px] font-medium hover:opacity-85 ${
                    s.stance === 'Headwind'
                      ? 'border-rose-500/35 bg-rose-500/15 text-rose-700 dark:text-rose-300'
                      : s.stance === 'Tailwind'
                        ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                        : 'border-amber-500/35 bg-amber-500/15 text-amber-800 dark:text-amber-300'
                  }`}
                  title={`${s.sector}: ${s.stance} (click to filter)`}
                >
                  {s.sector} {s.macroScore != null ? fmtSigned(s.macroScore, 1) : '—'}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {!applySlMacro && (
                <span className="text-[10px] font-mono text-amber-700 dark:text-amber-300">
                  Showing pure base fundamentals (SL Macro OFF)
                </span>
              )}
              <button
                type="button"
                onClick={() => setShowAllSectors((v) => !v)}
                className="px-2 py-0.5 rounded-[var(--radius-chip)] border border-[var(--border-subtle)] bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[10px] font-sans font-semibold transition-colors whitespace-nowrap"
              >
                {showAllSectors
                  ? `Hide ${sectorMacroSummary.allSectors.length} Sectors ▴`
                  : `All ${sectorMacroSummary.allSectors.length} Sectors ▾`}
              </button>
            </div>
          </div>

          {showAllSectors && (
            <div className="glass-card p-3.5 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                <span className="font-bold uppercase tracking-wider text-[var(--text-primary)]">
                  <MetricLabel
                    label={`All ${sectorMacroSummary.allSectors.length} CSE Sectors — Macro & Valuation Breakdown`}
                    term="1y macro range"
                  />
                </span>
                <span className="font-mono text-[var(--text-muted)]">
                  ≥ +12 Tailwind · −12 to +12 Neutral · ≤ −12 Headwind · Click any sector to filter
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5 gap-2 text-[11px]">
                {sectorMacroSummary.allSectors.map((s) => (
                  <button
                    key={s.sector}
                    type="button"
                    onClick={() => setSector(sector === s.sector ? 'All' : s.sector)}
                    className={`text-left glass-sub p-2.5 space-y-1.5 border transition-colors ${
                      sector === s.sector
                        ? 'border-[var(--accent)] ring-1 ring-[var(--accent)]/40'
                        : 'border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <span className="font-semibold leading-tight truncate text-[var(--text-primary)]" title={s.sector}>
                        {s.sector}
                      </span>
                      <div className="flex items-center gap-1 shrink-0">
                        <span
                          className={`px-1.5 py-0.5 rounded border font-mono tabular-nums text-[9px] font-semibold ${
                            s.stance === 'Tailwind'
                              ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-700 dark:text-emerald-300'
                              : s.stance === 'Headwind'
                                ? 'bg-rose-500/15 border-rose-500/35 text-rose-700 dark:text-rose-300'
                                : 'bg-amber-500/15 border-amber-500/35 text-amber-800 dark:text-amber-300'
                          }`}
                        >
                          {s.macroScore != null ? fmtSigned(s.macroScore, 1) : '—'} · {s.stance}
                        </span>
                        <span
                          role="button"
                          tabIndex={0}
                          onClick={(e) => {
                            e.stopPropagation();
                            setRefTarget({ kind: 'sector', sector: s.sector });
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault();
                              e.stopPropagation();
                              setRefTarget({ kind: 'sector', sector: s.sector });
                            }
                          }}
                          title={`Why ${s.sector} macro score? Open formula & pillar audit`}
                          aria-label={`Inspect ${s.sector} macro calculation`}
                          className="p-0.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                        >
                          <Info size={10} />
                        </span>
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-x-2 gap-y-0.5 text-[10px] font-mono tabular-nums text-[var(--text-muted)]">
                      <span>Stocks: <strong className="text-[var(--text-primary)]">{s.count}</strong></span>
                      <span>Buy/SB: <strong className="text-[var(--text-primary)]">{s.buyCnt}</strong></span>
                      <span>Avg Sc: <strong className="text-[var(--text-primary)]">{fmtNum(s.avgComp, 1)}</strong></span>
                      <span>Med MoS: <strong className="text-[var(--text-primary)]">{s.medMos != null ? fmtSigned(s.medMos, 1, '%') : '—'}</strong></span>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Playbooks & Radar Tab Bar (matches local main app) */}
      <div className="glass-card flex flex-wrap items-center gap-1.5 px-3 py-2">
        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mr-1">
          Playbooks &amp; Radar:
        </span>
        {(
          [
            { id: 'ALL', label: 'All Radar' },
            { id: 'BUY_NOW', label: 'BUY NOW (Aligned)' },
            { id: 'Buffett Moat', label: 'Buffett Moat' },
            { id: 'Minervini Leader', label: 'Minervini Leaders' },
            { id: 'Lynch GARP', label: 'Lynch GARP' },
            { id: 'Dividend Fortress', label: 'Dividend Fortress' },
            { id: 'SMART_ACCUM', label: 'Smart Money Accum' },
          ] as Array<{ id: PlaybookFilter; label: string }>
        ).map((pb) => {
          const cnt =
            pb.id === 'ALL'
              ? items.length
              : pb.id === 'BUY_NOW'
                ? items.filter((r) => r.action_status === 'BUY NOW (Aligned)').length
                : pb.id === 'SMART_ACCUM'
                  ? items.filter((r) => r.smart_money_signal === 'Accumulation').length
                  : items.filter((r) => r.playbooks.includes(pb.id)).length;
          return (
            <div
              key={pb.id}
              className={`inline-flex items-center gap-0.5 rounded-[var(--radius-chip)] border pr-1 transition-colors ${
                activePlaybook === pb.id
                  ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
                  : 'bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] border-[var(--border-subtle)]'
              }`}
            >
              <button
                type="button"
                onClick={() => setActivePlaybook(pb.id)}
                className="pl-2.5 pr-1 py-1 text-[10px] font-semibold tracking-wide whitespace-nowrap"
              >
                {pb.label} <span className="opacity-75 font-mono">({cnt})</span>
              </button>
              <TagInfoButton
                tag={pb.label}
                title={`What does ${pb.label} mean?`}
                className={activePlaybook === pb.id ? 'text-white/80 hover:text-white hover:bg-white/15' : ''}
              />
            </div>
          );
        })}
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
          <div key={k} className="inline-flex items-center gap-0.5 rounded-full bg-white/5 hover:bg-sky-500/20 border border-white/10 pr-1">
            <button
              type="button"
              onClick={() => applyPreset(k)}
              className="pl-2.5 pr-1 py-1 text-[10px] font-semibold text-slate-200 whitespace-nowrap"
            >
              {lbl}
            </button>
            <TagInfoButton tag={lbl} title={`What does ${lbl} mean?`} />
          </div>
        ))}
      </div>

      {/* Filter Bar */}
      <div className="glass-card p-3.5 space-y-2.5 text-xs">
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ticker / company..." className="glass-input px-2.5 py-1.5 col-span-2" />
          <div className="flex items-center gap-1 min-w-0">
            <select value={rating} onChange={(e) => setRating(e.target.value)} className="glass-input px-2 py-1.5 w-full min-w-0">
              {['All', 'Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data'].map((r) => (
                <option key={r} value={r}>{r === 'All' ? 'All Ratings' : r}</option>
              ))}
            </select>
            {rating !== 'All' && rating !== 'Insufficient data' && <TagInfoButton tag={rating} />}
          </div>
          <div className="flex items-center gap-1 min-w-0">
            <select value={actionStatus} onChange={(e) => setActionStatus(e.target.value)} className="glass-input px-2 py-1.5 w-full min-w-0">
              {['All', 'BUY NOW (Aligned)', 'ACCUMULATE (Value Dip)', 'WAIT FOR BREAKOUT', 'TRADER MOMENTUM', 'WATCHLIST', 'AVOID / EXIT'].map((a) => (
                <option key={a} value={a}>{a === 'All' ? 'All Actions' : a}</option>
              ))}
            </select>
            {actionStatus !== 'All' && <TagInfoButton tag={actionStatus} />}
          </div>
          <div className="flex items-center gap-1 min-w-0">
            <select value={safety} onChange={(e) => setSafety(e.target.value)} className="glass-input px-2 py-1.5 w-full min-w-0">
              {['All', 'Safe', 'Moderate', 'Caution', 'High Risk'].map((s) => (
                <option key={s} value={s}>{s === 'All' ? 'All Safety' : s}</option>
              ))}
            </select>
            {safety !== 'All' && <TagInfoButton tag={safety} />}
          </div>
          <select value={sector} onChange={(e) => setSector(e.target.value)} className="glass-input px-2 py-1.5">
            <option value="All">All Sectors</option>
            {sectors.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)} className="glass-input px-2 py-1.5">
            <option value="actionable">Sort: Actionable First</option>
            <option value="investor_conviction">Sort: Investor Conviction</option>
            <option value="trader_setup">Sort: Trader Setup</option>
            <option value="composite">Sort: Score Only</option>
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
              <div className="flex items-center gap-1 min-w-0">
                <select value={stage} onChange={(e) => setStage(e.target.value)} className="glass-input px-2 py-1.5 w-full min-w-0">
                  {['All', 'Stage 1 (Basing)', 'Stage 2 (Uptrend)', 'Stage 3 (Topping)', 'Stage 4 (Downtrend)'].map((x) => (
                    <option key={x} value={x}>{x === 'All' ? 'All Stages' : x}</option>
                  ))}
                </select>
                {stage !== 'All' && <TagInfoButton tag={stage} />}
              </div>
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
      <div className="hidden md:block glass-card overflow-hidden">
        <div className="overflow-x-auto" style={{ overflowAnchor: 'none' }}>
        <table className="w-full min-w-[1080px] lg:min-w-0 table-fixed text-[11px] tabular-nums" style={{ overflowAnchor: 'none' }}>
          <colgroup>
            {(view === 'overview'
              ? ['17%', '10%', '11%', '10%', '14%', '13%', '7%', '5%', '9%', '4%']
              : view === 'fundamentals'
                ? ['18%', '8%', '11%', '11%', '10%', '8%', '10%', '8%', '12%', '4%']
                : ['17%', '8%', '11%', '11%', '9%', '12%', '10%', '11%', '7%', '4%']
            ).map((w, idx) => (
              <col key={idx} style={{ width: w }} />
            ))}
          </colgroup>
          <thead>
            {view === 'overview' && (
              <tr className="text-slate-400 border-b border-white/10 text-left uppercase font-mono text-[10px]">
                <th className="p-2.5">Company</th>
                <th className="p-2.5 text-right">Price &amp; Value</th>
                <th className="p-2.5">Rating &amp; Safety</th>
                <th className="p-2.5">Timing &amp; Stage</th>
                <th className="p-2.5" title="Composite 0-100 Score & 5-Pillar Breakdown (V / Q / G / M / L)">Score &amp; 5 Pillars</th>
                <th className="p-2.5" title="Technical Confluence, RS Rating vs ASPI & 10D Smart Money">Smart $ &amp; Tech</th>
                <th className="p-2.5 text-right" title="Net Risk:Reward after 2.24% CSE round-trip fees">Net R:R</th>
                <th className="p-2.5 text-center" title="Sri Lanka Macro & Political Regime Impact">Macro</th>
                <th className="p-2.5 text-right">Ratios</th>
                <th className="p-2.5 text-right">Cmp</th>
              </tr>
            )}
            {view === 'fundamentals' && (
              <tr className="text-slate-400 border-b border-white/10 text-left uppercase font-mono text-[10px]">
                <th className="p-2.5">Company</th>
                <th className="p-2.5 text-right">Price</th>
                <th className="p-2.5 text-right">Fair Val &amp; MoS</th>
                <th className="p-2.5">Rating &amp; Safety</th>
                <th className="p-2.5 text-right">P/E &amp; P/B</th>
                <th className="p-2.5 text-right">Div Yield</th>
                <th className="p-2.5 text-right">ROIC / ROE</th>
                <th className="p-2.5 text-right">EV/EBIT</th>
                <th className="p-2.5 text-right">FCF Yield &amp; Liq</th>
                <th className="p-2.5 text-right">Cmp</th>
              </tr>
            )}
            {view === 'trader' && (
              <tr className="text-slate-400 border-b border-white/10 text-left uppercase font-mono text-[10px]">
                <th className="p-2.5">Company</th>
                <th className="p-2.5 text-right">Price</th>
                <th className="p-2.5">Timing &amp; Stage</th>
                <th className="p-2.5">Playbooks</th>
                <th className="p-2.5 text-right">RS vs ASPI</th>
                <th className="p-2.5">Smart $ (10D/RVOL)</th>
                <th className="p-2.5 text-right">52W High &amp; VCP</th>
                <th className="p-2.5 text-right">Stop &amp; Target</th>
                <th className="p-2.5 text-right">Net R:R</th>
                <th className="p-2.5 text-right">Cmp</th>
              </tr>
            )}
          </thead>
          <tbody>
            {filtered.map((it) => {
              const fin = isFinancialSector(it.sector);
              const isOpen = expandedSym === it.symbol;
              const emaLabel = getEmaAlignmentLabel(it.price, it.tech?.ema_9, it.tech?.ema_21, it.tech?.ema_50, it.tech?.ema_200);
              const inTray = compareTray.includes(it.symbol);
              const confChar = it.confidence === 'High' ? 'H' : it.confidence === 'Medium' ? 'M' : 'L';
              const confCls = it.confidence === 'High' ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' : it.confidence === 'Medium' ? 'bg-sky-500/20 text-sky-300 border-sky-500/30' : 'bg-slate-500/20 text-slate-300 border-slate-500/30';
              const isGenuineCap = Boolean(it.rating_note) && (it.rating_note!.startsWith('Capped at') || it.rating_note!.startsWith('Rating capped')) && (it.composite ?? 0) >= 60 && it.rating === 'Hold';
              const timing = formatTimingShort(it.action_status);
              const stageShort = it.market_stage ? it.market_stage.split(' ').slice(0, 2).join(' ') : null;
              const macro = formatMacroShort(it.macro_stance);
              const pillarItems = [
                { k: 'V', v: it.pillars_json?.valuation?.score },
                { k: 'Q', v: it.pillars_json?.quality?.score },
                { k: 'G', v: it.pillars_json?.growth?.score },
                { k: 'M', v: it.pillars_json?.momentum?.score },
                { k: 'L', v: it.pillars_json?.liquidity?.score },
              ];
              return (
                <React.Fragment key={it.symbol}>
                  <tr
                    onClick={() => setExpandedSym(isOpen ? null : it.symbol)}
                    className={`border-b hover:bg-[var(--bg-inset)] cursor-pointer transition-colors ${isOpen ? 'border-[var(--border-strong)]' : 'border-white/5'}`}
                  >
                    <td className="p-2.5">
                      <div className="flex items-center gap-1.5">
                        {isOpen ? <ChevronDown size={13} className="text-sky-400 shrink-0" /> : <ChevronRight size={13} className="text-slate-500 shrink-0" />}
                        <div className="min-w-0">
                          <div className="flex items-center gap-1">
                            <Link to={`/company/${encodeURIComponent(it.symbol)}`} onClick={(e) => e.stopPropagation()} className="font-mono font-bold text-sky-300 hover:underline">
                              {it.symbol}
                            </Link>
                            <span className={`text-[8px] px-1 rounded border font-bold ${confCls}`} title={`Data Confidence: ${it.confidence}`}>{confChar}</span>
                            {it.is_sp_sl20 && <span className="text-[8px] px-1 rounded bg-amber-500/20 text-amber-300">SL20</span>}
                            {it.qual && (
                              <span className={`w-2 h-2 rounded-full ${it.qual.overall_risk_level === 'clean' ? 'bg-emerald-400' : 'bg-amber-400'}`} title={`Business Risk Review: ${it.qual.overall_risk_level}`} />
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400 truncate max-w-[175px]" title={`${it.name} · ${it.sector}`}>{it.name}</div>
                          <div className="text-[9px] text-slate-500 truncate max-w-[175px]">{it.sector}</div>
                        </div>
                      </div>
                    </td>

                    {view === 'overview' && (
                      <>
                        <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                          <div className="font-bold text-[var(--text-primary)]">{fmtNum(it.price, 2)}</div>
                          <div className="text-[10px] mt-0.5">
                            <span className="text-[var(--text-muted)]">{it.fair_value != null ? `FV ${it.fair_value.toFixed(1)}` : 'FV -'}</span>
                            {it.mos_pct != null && (
                              <span className={`ml-1 font-bold ${it.mos_pct >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-700 dark:text-rose-400'}`}>
                                {fmtSigned(it.mos_pct, 1, '%')}
                              </span>
                            )}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 min-w-0" title={it.rating_note || undefined}>
                          <div className="flex flex-wrap items-center gap-1 min-w-0">
                            <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold whitespace-nowrap ${ratingBadgeClass(it.rating)}`}>
                              {it.rating}
                            </span>
                            {isGenuineCap && (
                              <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-mod cursor-pointer whitespace-nowrap" title={it.rating_note || undefined}>Cap</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-1 min-w-0">
                            {it.safety_tier ? (
                              <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold whitespace-nowrap ${safetyBadgeClass(it.safety_tier)}`}>
                                {formatSafetyShort(it.safety_tier)}
                              </span>
                            ) : <span className="text-[9px] text-[var(--text-muted)]">-</span>}
                            {it.illiquid && (
                              <span data-tag-explain="High Risk" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-risk-high cursor-pointer whitespace-nowrap" title="Illiquid order book">Illiquid</span>
                            )}
                            {(() => {
                              const q = extractQuantInsights(it as any);
                              return (
                                <>
                                  {q.beneishFlag && (
                                    <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-risk-high cursor-pointer whitespace-nowrap" title="Beneish M-Score earnings manipulation risk">Beneish</span>
                                  )}
                                  {q.valueTrapFlag && (
                                    <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-risk-high cursor-pointer whitespace-nowrap" title="Value Trap risk">Value Trap</span>
                                  )}
                                  {q.severelyStale && (
                                    <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-mod cursor-pointer whitespace-nowrap" title="Effective financial statements >18 months old">Stale &gt;18m</span>
                                  )}
                                  {q.quarterlyDeterioration && (
                                    <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-mod cursor-pointer whitespace-nowrap" title="Latest quarterly profit YoY <= -30%">Q-Drop</span>
                                  )}
                                  {q.ccr5yCum != null && q.ccr5yCum < 0.6 && (
                                    <span data-tag-explain="Caution" className="px-1 py-0.5 rounded border text-[8px] font-bold tag-mod cursor-pointer whitespace-nowrap" title={`Weak 5Y Cash Conversion (${q.ccr5yCum.toFixed(2)}x)`}>Weak CCR</span>
                                  )}
                                </>
                              );
                            })()}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 min-w-0" title={it.action_reason || undefined}>
                          <div className="flex flex-wrap items-center gap-1 min-w-0">
                            <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold whitespace-nowrap ${timing.cls}`}>
                              {timing.label}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-1 min-w-0">
                            {stageShort && (
                              <span
                                data-tag-explain={it.market_stage || stageShort}
                                className="px-1 py-0.5 rounded text-[8px] font-semibold cursor-pointer tag-neutral whitespace-nowrap"
                                title={it.market_stage || undefined}
                              >
                                {stageShort}
                              </span>
                            )}
                            {it.playbooks.length > 0 && (
                              <span
                                data-tag-explain={it.playbooks[0]}
                                className="px-1 py-0.5 rounded text-[8px] font-semibold cursor-pointer tag-playbook whitespace-nowrap"
                                title={it.playbooks.join(', ')}
                              >
                                {formatPlaybookShort(it.playbooks[0])}{it.playbooks.length > 1 ? ` +${it.playbooks.length - 1}` : ''}
                              </span>
                            )}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 font-mono min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-bold text-xs w-8 shrink-0 ${(it.composite ?? 0) >= 65 ? 'text-emerald-700 dark:text-emerald-400' : (it.composite ?? 0) >= 45 ? 'text-[var(--text-primary)]' : 'text-rose-700 dark:text-rose-400'}`}>
                              {fmtNum(it.composite, 1)}
                            </span>
                            <div className="w-20 h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden shrink-0">
                              <div
                                className={`h-full rounded-full ${(it.composite ?? 0) >= 65 ? 'bg-emerald-500' : (it.composite ?? 0) >= 45 ? 'bg-sky-500' : 'bg-rose-500'}`}
                                style={{ width: `${Math.min(100, Math.max(0, it.composite ?? 0))}%` }}
                              />
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-1 text-[9px]">
                            {pillarItems.map((p) => (
                              <span
                                key={p.k}
                                className={
                                  p.v == null ? 'text-[var(--text-muted)]' : p.v >= 70 ? 'text-emerald-700 dark:text-emerald-400' : p.v < 45 ? 'text-rose-700 dark:text-rose-400' : 'text-[var(--text-secondary)]'
                                }
                              >
                                {p.k}{p.v != null ? Math.round(p.v) : '-'}
                              </span>
                            ))}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 min-w-0">
                          <div className="flex flex-wrap items-center gap-1 min-w-0">
                            {it.tech_signal ? (
                              <span
                                data-tag-explain={`Tech: ${it.tech_signal}`}
                                title={`Technical confluence signal: ${it.tech_signal}`}
                                className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold cursor-pointer whitespace-nowrap ${techBadgeClass(it.tech_signal)}`}
                              >
                                {it.tech_signal === 'Strong Bullish'
                                  ? 'Tech: Bull+'
                                  : it.tech_signal === 'Strong Bearish'
                                    ? 'Tech: Bear+'
                                    : `Tech: ${it.tech_signal}`}
                              </span>
                            ) : <span className="text-[9px] text-[var(--text-muted)]">-</span>}
                            {it.rs_rating != null && (
                              <span
                                data-tag-explain="RS Leaders"
                                title={`Relative Strength rating vs ASPI: ${it.rs_rating}/99`}
                                className={`px-1 py-0.5 rounded border text-[8px] font-bold cursor-pointer whitespace-nowrap ${it.rs_rating >= 80 ? 'tag-tech-bull' : it.rs_rating >= 50 ? 'tag-action-accumulate' : 'tag-neutral'}`}
                              >
                                RS {it.rs_rating}
                              </span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-1 min-w-0">
                            <span
                              data-tag-explain={it.smart_money_signal === 'Accumulation' ? 'Flow: Accum' : it.smart_money_signal === 'Distribution' ? 'Flow: Dist' : 'Flow: Neutral'}
                              title={`10-day smart-money volume flow: ${it.smart_money_signal || 'Neutral'}`}
                              className={`text-[9px] font-semibold cursor-pointer px-1 py-0 rounded whitespace-nowrap ${it.smart_money_signal === 'Accumulation' ? 'tag-tech-bull' : it.smart_money_signal === 'Distribution' ? 'tag-tech-bear' : 'tag-neutral'}`}
                            >
                              {it.smart_money_signal === 'Accumulation' ? 'Flow: Accum' : it.smart_money_signal === 'Distribution' ? 'Flow: Dist' : 'Flow: Neutral'}
                            </span>
                            {it.tech_tags.slice(0, 3).map((tag) => (
                              <span key={tag} className={`px-1 py-0 text-[8px] font-bold uppercase border rounded whitespace-nowrap ${techTagCls(tag)}`}>{tag}</span>
                            ))}
                          </div>
                        </td>

                        <td className="p-2.5 text-right font-mono">
                          {(() => {
                            const ref = computeReferenceTradeLevels(it, it.price);
                            const blockReason = ref.setup_gate_reason || computeNetRrBlockReason(it);
                            if (ref.is_actionable_setup && it.net_rr_ratio != null) {
                              return (
                                <>
                                  <div className={`font-bold ${it.net_rr_ratio >= 2.0 ? 'text-emerald-400' : it.net_rr_ratio >= 1.2 ? 'text-amber-400' : 'text-rose-400'}`}>
                                    {it.net_rr_ratio.toFixed(2)}x
                                  </div>
                                  <div className="text-[9px] text-slate-400 mt-0.5">
                                    {it.stop_loss != null && it.target_price != null ? `SL ${Math.round(it.stop_loss)} · T ${Math.round(it.target_price)}` : '-'}
                                  </div>
                                </>
                              );
                            }
                            if (ref.ref_net_rr_ratio != null) {
                              return (
                                <>
                                  <div className="inline-flex items-center justify-end gap-1 flex-wrap">
                                    <span className="font-bold text-slate-300">{ref.ref_net_rr_ratio.toFixed(2)}x</span>
                                    <span className="px-1 py-0 rounded border border-amber-500/30 bg-amber-500/10 text-amber-300 text-[8px] font-sans font-semibold">Ref</span>
                                    <span className="px-1 py-0 rounded border text-[8px] font-sans font-normal tag-neutral whitespace-nowrap" title={`Action gate: ${blockReason}`}>
                                      {blockReason}
                                    </span>
                                  </div>
                                  <div className="text-[9px] text-slate-400 mt-0.5">
                                    {`SL ${ref.ref_stop_loss != null ? Math.round(ref.ref_stop_loss) : '—'} · T ${ref.ref_target_price != null ? Math.round(ref.ref_target_price) : '—'}`}
                                  </div>
                                </>
                              );
                            }
                            return (
                              <>
                                <div className="font-bold text-slate-500">
                                  <span
                                    className="px-1 py-0.5 rounded border text-[8px] font-sans font-normal tag-neutral whitespace-nowrap"
                                    title={`Trade Net R:R unavailable: ${blockReason}`}
                                  >
                                    {blockReason}
                                  </span>
                                </div>
                                <div className="text-[9px] text-slate-400 mt-0.5">
                                  {ref.ref_stop_loss != null || ref.ref_target_price != null
                                    ? `SL ${ref.ref_stop_loss != null ? Math.round(ref.ref_stop_loss) : '—'} · T ${ref.ref_target_price != null ? Math.round(ref.ref_target_price) : '—'}`
                                    : '-'}
                                </div>
                              </>
                            );
                          })()}
                        </td>

                        <td className="p-2.5 text-center" title={it.macro_drivers || undefined}>
                          <div className="inline-flex items-center gap-0.5">
                            <span
                              data-tag-explain={`Macro: ${macro.label}`}
                              title={it.macro_drivers ? `SL Macro regime: ${it.macro_drivers}` : `SL Macro stance: ${it.macro_stance || 'Neutral'}`}
                              className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold cursor-pointer whitespace-nowrap ${macro.cls}`}
                            >
                              {macro.label}
                            </span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setRefTarget({ kind: 'sector', sector: it.sector });
                              }}
                              title={`Why ${it.sector} macro score?`}
                              aria-label={`Inspect ${it.sector} macro formula`}
                              className="p-0.5 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-700/50"
                            >
                              <Info size={10} />
                            </button>
                          </div>
                          <div className="text-[9px] text-slate-400 font-mono mt-0.5">
                            {it.macro_impact_score != null ? fmtSigned(it.macro_impact_score, 0) : '-'}
                          </div>
                        </td>

                        <td className="p-2.5 text-right font-mono">
                          <div className="text-slate-100">
                            <span title={it.pe_reason || undefined}>{it.pe != null ? `${it.pe.toFixed(1)}x` : '-'}</span>
                            <span className="text-slate-500 mx-0.5">/</span>
                            <span title={it.pb_reason || undefined}>{it.pb != null ? `${it.pb.toFixed(1)}x` : '-'}</span>
                          </div>
                          <div className="text-[9px] text-slate-400 mt-0.5" title={it.div_yield_reason || undefined}>
                            {it.div_yield != null ? `Div ${it.div_yield.toFixed(1)}%` : 'Div -'}
                          </div>
                        </td>
                      </>
                    )}

                    {view === 'fundamentals' && (
                      <>
                        <td className="p-2.5 text-right font-mono font-bold text-white">{fmtNum(it.price, 2)}</td>
                        <td className="p-2.5 text-right font-mono">
                          <div className="font-bold text-white">{fmtNum(it.fair_value, 2)}</div>
                          <div className={`text-[10px] font-bold ${(it.mos_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{fmtSigned(it.mos_pct, 1, '%')}</div>
                        </td>
                        <td className="p-2.5">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${ratingBadgeClass(it.rating)}`}>{it.rating}</span>
                          <div className="mt-1">
                            <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${safetyBadgeClass(it.safety_tier)}`}>{formatSafetyShort(it.safety_tier)}</span>
                          </div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div title={it.pe_reason || undefined}>{it.pe != null ? `PE ${it.pe.toFixed(2)}x` : 'PE -'}</div>
                          <div title={it.pb_reason || undefined} className="text-[10px] text-slate-400">{it.pb != null ? `PB ${it.pb.toFixed(2)}x` : 'PB -'}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono font-semibold" title={it.div_yield_reason || undefined}>{it.div_yield != null ? `${it.div_yield.toFixed(2)}%` : '-'}</td>
                        <td className="p-2.5 text-right font-mono">
                          <div>{it.roic != null ? `${it.roic.toFixed(1)}%` : '-'}</div>
                          <div className="text-[10px] text-slate-400">{it.roe != null ? `ROE ${it.roe.toFixed(1)}%` : 'ROE -'}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">{it.ev_ebit != null ? `${it.ev_ebit.toFixed(2)}x` : '-'}</td>
                        <td className="p-2.5 text-right font-mono">
                          <div>{it.fcf_yield != null ? `${it.fcf_yield.toFixed(1)}%` : '-'}</div>
                          <div className="mt-0.5">
                            {it.illiquid ? <span className="px-1 py-0.5 rounded border text-[8px] font-bold bg-rose-500/20 text-rose-300 border-rose-500/30">Illiquid</span> : <span className="text-[9px] text-slate-400">Liquid OK</span>}
                          </div>
                        </td>
                      </>
                    )}

                    {view === 'trader' && (
                      <>
                        <td className="p-2.5 text-right font-mono font-bold text-white">{fmtNum(it.price, 2)}</td>
                        <td className="p-2.5">
                          <span className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${timing.cls}`}>{timing.label}</span>
                          <div className="text-[9px] text-slate-400 mt-0.5">{it.market_stage || '-'}</div>
                        </td>
                        <td className="p-2.5">
                          <div className="flex flex-wrap gap-1">
                            {it.playbooks.length > 0 ? it.playbooks.slice(0, 2).map((pb) => (
                              <span key={pb} className="px-1.5 py-0.5 rounded bg-sky-500/15 border border-sky-400/30 text-sky-300 text-[9px] font-semibold">{formatPlaybookShort(pb)}</span>
                            )) : <span className="text-[9px] text-slate-500">-</span>}
                            {it.playbooks.length > 2 && <span className="text-[9px] text-slate-400">+{it.playbooks.length - 2}</span>}
                          </div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          {it.rs_rating != null ? <span data-tag-explain="RS Leaders" className={`px-1.5 py-0.5 rounded border text-[9px] font-bold cursor-pointer ${it.rs_rating >= 80 ? 'tag-tech-bull' : 'tag-action-accumulate'}`}>RS {it.rs_rating}</span> : '-'}
                          <div className="text-[9px] text-slate-400 mt-0.5">{fmtSigned(it.rs_vs_aspi_63d_pct, 1, '%')}</div>
                        </td>
                        <td className="p-2.5 font-mono">
                          <span
                            data-tag-explain={it.smart_money_signal === 'Accumulation' ? 'Flow: Accum' : it.smart_money_signal === 'Distribution' ? 'Flow: Dist' : 'Flow: Neutral'}
                            title={`10-day smart-money volume flow: ${it.smart_money_signal || 'Neutral'}`}
                            className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold cursor-pointer whitespace-nowrap ${it.smart_money_signal === 'Accumulation' ? 'tag-tech-bull' : it.smart_money_signal === 'Distribution' ? 'tag-tech-bear' : 'tag-neutral'}`}
                          >
                            {`Flow: ${it.smart_money_signal || 'Neutral'}`}
                          </span>
                          <div className="text-[9px] text-slate-400 mt-0.5">{it.accum_ratio_10d != null ? `${it.accum_ratio_10d.toFixed(2)}x` : '-'} · RVOL {it.rvol_20d != null ? `${it.rvol_20d.toFixed(1)}x` : '-'}</div>
                        </td>
                        <td className="p-2.5 text-right font-mono">
                          <div>{it.pct_from_52w_high != null ? `${it.pct_from_52w_high.toFixed(1)}%` : '-'}</div>
                          <div className="text-[9px] text-slate-400">VCP {it.vcp_tightness != null ? it.vcp_tightness.toFixed(2) : '-'} · RSI {fmtNum(it.tech?.rsi_14, 0)}</div>
                        </td>
                        {(() => {
                          const ref = computeReferenceTradeLevels(it, it.price);
                          const blockReason = ref.setup_gate_reason || computeNetRrBlockReason(it);
                          return (
                            <>
                              <td className="p-2.5 text-right font-mono whitespace-nowrap">
                                <div className="text-rose-400 font-semibold">{ref.ref_stop_loss != null ? `SL ${ref.ref_stop_loss.toFixed(2)}` : 'SL -'}</div>
                                <div className="text-emerald-400 text-[10px] font-semibold">{ref.ref_target_price != null ? `T ${ref.ref_target_price.toFixed(2)}` : 'T -'}</div>
                              </td>
                              <td className="p-2.5 text-right font-mono">
                                <div className="font-bold text-white">
                                  {ref.is_actionable_setup && it.net_rr_ratio != null ? (
                                    `${it.net_rr_ratio.toFixed(2)}x`
                                  ) : ref.ref_net_rr_ratio != null ? (
                                    <span className="inline-flex items-center justify-end gap-1 flex-wrap">
                                      <span className="text-slate-300">{ref.ref_net_rr_ratio.toFixed(2)}x</span>
                                      <span className="px-1 py-0 rounded border border-amber-500/30 bg-amber-500/10 text-amber-300 text-[8px] font-sans font-semibold">Ref</span>
                                      <span className="px-1 py-0 rounded border text-[8px] font-sans font-normal tag-neutral whitespace-nowrap">{blockReason}</span>
                                    </span>
                                  ) : (
                                    <span
                                      className="px-1 py-0.5 rounded border text-[8px] font-sans font-normal tag-neutral whitespace-nowrap"
                                      title={`Trade Net R:R unavailable: ${blockReason}`}
                                    >
                                      {blockReason}
                                    </span>
                                  )}
                                </div>
                                <div className="text-[9px] text-slate-400">{emaLabel}</div>
                              </td>
                            </>
                          );
                        })()}
                      </>
                    )}

                    <td className="p-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        aria-pressed={inTray}
                        title={
                          inTray
                            ? `Remove ${it.symbol} from compare`
                            : compareTray.length >= 4
                            ? 'Compare tray full (max 4 stocks)'
                            : `Add ${it.symbol} to compare`
                        }
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          toggleCompare(it.symbol);
                        }}
                        className={`px-1.5 py-1 rounded-lg border text-[10px] font-mono font-semibold inline-flex items-center gap-0.5 transition-colors whitespace-nowrap ${
                          inTray
                            ? 'bg-sky-500/20 border-sky-500/60 text-sky-700 dark:text-sky-200'
                            : 'bg-slate-500/10 border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-slate-500/20'
                        }`}
                      >
                        {inTray ? <Check size={10} /> : <Plus size={10} />}
                        <span>CMP</span>
                      </button>
                    </td>
                  </tr>

                  {isOpen && (
                    <tr className="bg-[var(--bg-inset)] border-t border-b border-[var(--border-subtle)]" style={{ overflowAnchor: 'none' }}>
                      <td colSpan={10} className="px-4 py-3 space-y-2.5">
                        {/* 1. Compact Top Summary Header */}
                        <div className="flex flex-wrap items-start justify-between gap-2.5">
                          <div className="space-y-1 min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5 text-xs">
                              <span className="font-bold text-[var(--text-primary)]">{it.name} ({it.symbol})</span>
                              <span data-tag-explain={SECTOR_MODEL_LABELS[it.drivers_json?.sector_model || ''] || 'CSE Equity'} className="px-1.5 py-0.5 text-[9px] font-semibold uppercase cursor-pointer tag-tech-bull whitespace-nowrap">
                                {SECTOR_MODEL_LABELS[it.drivers_json?.sector_model || ''] || 'CSE Equity'}
                              </span>
                              <span className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase whitespace-nowrap ${ratingBadgeClass(it.rating)}`}>
                                {it.rating}
                              </span>
                              {it.safety_tier && (
                                <span data-tag-explain={it.safety_tier} className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase cursor-pointer whitespace-nowrap ${safetyBadgeClass(it.safety_tier)}`}>
                                  Safety: {it.safety_tier}
                                </span>
                              )}
                              {it.report_period_used && (
                                <span className="px-1.5 py-0.5 text-[9px] font-medium uppercase tag-neutral whitespace-nowrap">
                                  {it.report_period_used}
                                </span>
                              )}
                            </div>
                            {it.drivers_json?.sector_benchmark_note && (
                              <div className="text-[11px] text-[var(--text-muted)]">{it.drivers_json.sector_benchmark_note}</div>
                            )}
                            {(it.drivers_json?.cross_check_warning || it.drivers_json?.stale_filing_warning) && (
                              <div className="flex flex-wrap gap-1.5 text-[10px]">
                                {it.drivers_json?.cross_check_warning && (
                                  <span data-tag-explain="Caution" className="px-1.5 py-0.5 text-[9px] font-medium tag-mod cursor-pointer">
                                    {it.drivers_json.cross_check_warning}
                                  </span>
                                )}
                                {it.drivers_json?.stale_filing_warning && (
                                  <span data-tag-explain="Caution" className="px-1.5 py-0.5 text-[9px] font-medium tag-mod cursor-pointer">
                                    {it.drivers_json.stale_filing_warning}
                                  </span>
                                )}
                              </div>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                            <Link to={`/company/${encodeURIComponent(it.symbol)}?tab=technical`} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--radius-control)] border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[10px] font-semibold uppercase whitespace-nowrap">
                              Tech Chart <ExternalLink size={10} />
                            </Link>
                            <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="inline-flex items-center gap-1 px-2.5 py-1 btn-primary text-[10px] font-semibold uppercase whitespace-nowrap">
                              Full Report <ExternalLink size={10} />
                            </Link>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.preventDefault();
                                e.stopPropagation();
                                toggleCompare(it.symbol);
                              }}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--radius-control)] border text-[10px] font-semibold uppercase whitespace-nowrap ${
                                inTray
                                  ? 'border-sky-500/60 bg-sky-500/20 text-sky-700 dark:text-sky-200'
                                  : 'border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                              }`}
                            >
                              {inTray ? <Check size={10} /> : <GitCompare size={10} />}
                              {inTray ? 'In Compare' : 'Compare'}
                            </button>
                            <Link to={`/optimizer?symbols=${encodeURIComponent(it.symbol)}`} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--radius-control)] border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[10px] font-semibold uppercase whitespace-nowrap">
                              <PieChart size={10} /> Optimizer
                            </Link>
                          </div>
                        </div>

                        {/* 2. Base 3-Column Grid (Zero Truncation, Clean Investor Styling) */}
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5 text-xs items-stretch">
                          <div className="glass-sub p-3.5 space-y-2.5 min-w-0">
                            <div className="font-bold text-[var(--text-primary)] uppercase text-[10px] tracking-wider pb-1.5 border-b border-[var(--border-subtle)]">Score Drivers, Flags &amp; Playbooks</div>
                            {it.rating_note && <div className="text-[11px] leading-relaxed text-amber-800 dark:text-amber-200 bg-amber-500/10 border-l-2 border-amber-500 rounded-[var(--radius-chip)] px-2.5 py-2">{it.rating_note}</div>}
                            {(() => {
                              const optEx = computeCloudOptExclusion(it);
                              if (!optEx) return null;
                              return (
                                <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[9px] font-semibold tag-mod w-fit">
                                  <MetricLabel label={`Optimizer Excluded: ${optEx}`} term="optimizer gate" customHelp={optEx} />
                                </div>
                              );
                            })()}
                            {it.playbooks.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {it.playbooks.map((pb) => (
                                  <span key={pb} data-tag-explain={pb} className="px-2 py-0.5 text-[10px] font-semibold cursor-pointer tag-playbook">{pb}</span>
                                ))}
                              </div>
                            )}
                            {it.flags_json.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {it.flags_json.map((fl) => (
                                  <span key={fl} data-tag-explain={fl} className="px-1.5 py-0.5 text-[9px] font-medium cursor-pointer tag-sell">{fl}</span>
                                ))}
                              </div>
                            )}
                            <div className="space-y-2 text-[11px] leading-relaxed">
                              {(() => {
                                const drv = extractScoreDrivers(it as any);
                                if (drv.positive.length === 0 && drv.negative.length === 0) {
                                  return <div className="text-[var(--text-muted)]">No score drivers recorded.</div>;
                                }
                                return (
                                  <>
                                    {drv.positive.length > 0 && (
                                      <div className="space-y-1 pl-2.5 border-l-2 border-emerald-500/70">
                                        <div className="text-[9px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">Positive ({drv.positive.length})</div>
                                        {drv.positive.map((d, i) => (
                                          <div key={`p-${i}`} className="text-emerald-700 dark:text-emerald-300">+ {d.label}{d.detail ? <>: <span className="text-[var(--text-secondary)]">{d.detail}</span></> : null}</div>
                                        ))}
                                      </div>
                                    )}
                                    {drv.negative.length > 0 && (
                                      <div className="space-y-1 pl-2.5 border-l-2 border-rose-500/70">
                                        <div className="text-[9px] font-bold uppercase tracking-wider text-rose-700 dark:text-rose-400">Negative ({drv.negative.length})</div>
                                        {drv.negative.map((d, i) => (
                                          <div key={`n-${i}`} className="text-rose-700 dark:text-rose-300">− {d.label}{d.detail ? <>: <span className="text-[var(--text-secondary)]">{d.detail}</span></> : null}</div>
                                        ))}
                                      </div>
                                    )}
                                  </>
                                );
                              })()}
                            </div>
                          </div>

                          <div className="glass-sub p-3.5 space-y-2.5 font-mono text-[11px] tabular-nums min-w-0">
                            <div className="font-sans font-bold text-[var(--text-primary)] uppercase text-[10px] tracking-wider pb-1.5 border-b border-[var(--border-subtle)]">Technical &amp; Trade Snapshot</div>
                            {it.action_reason && <div className="font-sans leading-relaxed text-[var(--text-secondary)]">{it.action_reason}</div>}
                            <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[var(--text-primary)]">
                              <div><span className="text-[var(--text-muted)]">EMA 9/21:</span> {fmtNum(it.tech?.ema_9, 1)} / {fmtNum(it.tech?.ema_21, 1)}</div>
                              <div><span className="text-[var(--text-muted)]">EMA 50/200:</span> {fmtNum(it.tech?.ema_50, 1)} / {fmtNum(it.tech?.ema_200, 1)}</div>
                              <div><span className="text-[var(--text-muted)]">RSI / ATR:</span> {fmtNum(it.tech?.rsi_14, 1)} / {fmtNum(it.tech?.atr_14, 2)}</div>
                              <div><span className="text-[var(--text-muted)]">MACD Hist:</span> {fmtNum(it.tech?.macd_hist, 2)}</div>
                              <div><span className="text-[var(--text-muted)]">BB L/U:</span> {fmtNum(it.tech?.bb_lower, 1)} / {fmtNum(it.tech?.bb_upper, 1)}</div>
                              <div><MetricLabel label="52W / VCP:" term="vcp" className="text-[var(--text-muted)]" /> {fmtNum(it.pct_from_52w_high, 1)}% / {fmtNum(it.vcp_tightness, 2)}</div>
                              <div><span className="text-[var(--text-muted)]">Upside / Risk:</span> <span className="text-emerald-700 dark:text-emerald-400">{fmtSigned(it.net_upside_pct, 1, '%')}</span> / <span className="text-rose-700 dark:text-rose-400">{fmtNum(it.net_risk_pct, 1)}%</span></div>
                              <div title={formatExactLkr(it.avg_daily_turnover)}><MetricLabel label="Avg TOV:" term="avg tov" className="text-[var(--text-muted)]" /> {fmtCompactLkr(it.avg_daily_turnover)}</div>
                              <div><MetricLabel label="Cash Conv:" term="ccr" className="text-[var(--text-muted)]" /> {it.cash_conversion != null ? `${it.cash_conversion.toFixed(2)}x` : '—'}</div>
                              {!fin && (
                                <>
                                  <div><span className="text-[var(--text-muted)]">ROIC / ROCE:</span> {fmtNum(it.roic, 1)}% / {fmtNum(it.roce, 1)}%</div>
                                  <div><span className="text-[var(--text-muted)]">EV/EBIT(DA):</span> {fmtNum(it.ev_ebit, 1)}x / {fmtNum(it.ev_ebitda, 1)}x</div>
                                  <div><span className="text-[var(--text-muted)]">FCF / IntCov:</span> {fmtNum(it.fcf_yield, 1)}% / {fmtNum(it.interest_coverage, 1)}x</div>
                                  <div><MetricLabel label="Z'' / F:" term="altman z''" className="text-[var(--text-muted)]" /> {fmtNum(it.altman_z2, 2)} / {it.piotroski_f != null ? `${it.piotroski_f}/9` : '—'}</div>
                                </>
                              )}
                            </div>
                          </div>

                          <div className="glass-sub p-3.5 space-y-2.5 min-w-0">
                            <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--border-subtle)]">
                              <span className="font-bold text-[var(--text-primary)] uppercase text-[10px] tracking-wider">Qualitative Business Review</span>
                              {it.qual && (
                                <span data-tag-explain={it.qual.overall_risk_level} className={`inline-flex px-2 py-0.5 text-[9px] uppercase font-semibold cursor-pointer ${qualRiskBadgeClass(it.qual.overall_risk_level)}`}>
                                  {it.qual.overall_risk_level}
                                </span>
                              )}
                            </div>
                            {it.qual ? (() => {
                              const rfs = parseQualitativeItems(it.qual.red_flags_json);
                              const cats = parseQualitativeItems(it.qual.catalysts_json);
                              const oos = parseQualitativeItems(it.qual.one_off_items_json);
                              return (
                                <div className="space-y-2 text-[11px] leading-relaxed">
                                  <p className="text-[var(--text-secondary)] whitespace-pre-wrap">{it.qual.summary_short || 'Review completed.'}</p>
                                  {it.qual.total_one_off_net_lkr != null && (
                                    <div className="text-[10px] font-mono text-amber-700 dark:text-amber-300" title={formatExactLkr(it.qual.total_one_off_net_lkr)}>
                                      Net One-Off Impact: {fmtCompactLkr(it.qual.total_one_off_net_lkr)}
                                    </div>
                                  )}
                                  {cats.length > 0 && (
                                    <div className="pl-2.5 border-l-2 border-emerald-500/70 space-y-0.5 text-[10px]">
                                      <div className="font-bold uppercase text-emerald-700 dark:text-emerald-400">Catalysts ({cats.length})</div>
                                      {cats.map((c, i) => <div key={i} className="text-[var(--text-secondary)]">+ {c.summary}</div>)}
                                    </div>
                                  )}
                                  {rfs.length > 0 && (
                                    <div className="pl-2.5 border-l-2 border-rose-500/70 space-y-0.5 text-[10px]">
                                      <div className="font-bold uppercase text-rose-700 dark:text-rose-400">Key Risks ({rfs.length})</div>
                                      {rfs.map((rf, i) => <div key={i} className="text-[var(--text-secondary)]">! {rf.summary}</div>)}
                                    </div>
                                  )}
                                  {oos.length > 0 && (
                                    <div className="pl-2.5 border-l-2 border-amber-500/70 space-y-0.5 text-[10px]">
                                      <div className="font-bold uppercase text-amber-700 dark:text-amber-400">One-Off Items ({oos.length})</div>
                                      {oos.map((oo, i) => <div key={i} className="text-[var(--text-secondary)]">• {oo.summary}</div>)}
                                    </div>
                                  )}
                                </div>
                              );
                            })() : (
                              <p className="text-[11px] text-[var(--text-muted)]">No qualitative business review available yet.</p>
                            )}
                          </div>
                        </div>

                        {/* 3. Appended Cloud Data Strip */}
                        <div className="glass-sub p-2.5 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-primary)]">
                                CSE Trader Execution Card
                              </span>
                              {it.action_status && (
                                <span data-tag-explain={it.action_status} className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase cursor-pointer whitespace-nowrap ${timing.cls}`}>
                                  {it.action_status}
                                </span>
                              )}
                              {it.market_stage && (
                                <span data-tag-explain={it.market_stage} className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase cursor-pointer whitespace-nowrap ${stageBadgeClass(it.market_stage)}`}>
                                  {it.market_stage}
                                </span>
                              )}
                              <DualConvictionBadges row={it as any} />
                            </div>
                          </div>
                          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-[11px] font-mono tabular-nums">
                            <div>
                              <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">Entry Zone</div>
                              <div className="font-bold text-[var(--text-primary)]">
                                {it.entry_zone_low != null && it.entry_zone_high != null
                                  ? `${it.entry_zone_low.toFixed(2)} - ${it.entry_zone_high.toFixed(2)}`
                                  : '—'}
                              </div>
                            </div>
                            {(() => {
                              const ref = computeReferenceTradeLevels(it, it.price);
                              const blockReason = ref.setup_gate_reason || computeNetRrBlockReason(it);
                              return (
                                <>
                                  <div>
                                    <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">Stop-Loss</div>
                                    <div className="font-bold text-rose-700 dark:text-rose-400">
                                      {ref.ref_stop_loss != null ? `Rs. ${ref.ref_stop_loss.toFixed(2)}` : '—'}
                                    </div>
                                  </div>
                                  <div>
                                    <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">Target Price</div>
                                    <div className="font-bold text-emerald-700 dark:text-emerald-400">
                                      {ref.ref_target_price != null ? `Rs. ${ref.ref_target_price.toFixed(2)}` : '—'}
                                    </div>
                                  </div>
                                  <div>
                                    <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]"><MetricLabel label="Net R:R" term="net r:r" /></div>
                                    <div className="font-bold text-[var(--text-primary)]">
                                      {ref.is_actionable_setup && it.net_rr_ratio != null ? (
                                        `${it.net_rr_ratio.toFixed(2)}x`
                                      ) : ref.ref_net_rr_ratio != null ? (
                                        <span className="inline-flex items-center gap-1 flex-wrap">
                                          <span className="text-[var(--text-secondary)]">{ref.ref_net_rr_ratio.toFixed(2)}x</span>
                                          <span className="px-1 py-0 rounded border border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-300 text-[8px] font-sans font-semibold">Ref</span>
                                          <span className="inline-flex px-1 py-0 rounded border text-[8px] font-sans font-normal tag-neutral">
                                            <MetricLabel label={blockReason} term={blockReason} />
                                          </span>
                                        </span>
                                      ) : (
                                        <span className="inline-flex px-1.5 py-0.5 rounded border text-[9px] font-sans font-normal tag-neutral">
                                          <MetricLabel label={blockReason} term={blockReason} />
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                </>
                              );
                            })()}
                            <div>
                              <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">RS vs ASPI</div>
                              <div className="font-bold text-[var(--text-primary)]">
                                {it.rs_rating != null ? `RS ${it.rs_rating}` : '—'}
                                {it.rs_vs_aspi_63d_pct != null
                                  ? ` (${it.rs_vs_aspi_63d_pct >= 0 ? '+' : ''}${it.rs_vs_aspi_63d_pct.toFixed(1)}%)`
                                  : ''}
                              </div>
                            </div>
                            <div>
                              <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">10D Accum</div>
                              <div className="font-bold text-[var(--text-primary)]">
                                {it.accum_ratio_10d != null ? `${it.accum_ratio_10d.toFixed(2)}x` : '—'}
                              </div>
                            </div>
                            <div>
                              <div className="text-[9px] font-sans font-semibold uppercase tracking-wider text-[var(--text-muted)]">52W High Prox</div>
                              <div className="font-bold text-[var(--text-primary)]">
                                {it.pct_from_52w_high != null ? `${it.pct_from_52w_high.toFixed(1)}%` : '—'}
                              </div>
                            </div>
                          </div>
                          <QuantInsightsStrip row={it as any} />
                          {(it.macro_price_bear != null || it.macro_price_base != null || it.macro_price_bull != null || it.macro_risk_level) && (
                            <div className="mt-2 pt-2 border-t border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono tabular-nums">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-sans font-bold uppercase tracking-wider text-[var(--text-muted)]">
                                  1Y Macro-Conditioned Range <span className="font-normal normal-case opacity-75">(≠ Intrinsic FV)</span>
                                </span>
                                <span className="text-rose-700 dark:text-rose-400 font-semibold">Bear {it.macro_price_bear != null ? `Rs. ${it.macro_price_bear.toFixed(2)}` : '—'}</span>
                                <span className="text-[var(--text-primary)] font-bold">Base {it.macro_price_base != null ? `Rs. ${it.macro_price_base.toFixed(2)}` : '—'}</span>
                                <span className="text-emerald-700 dark:text-emerald-400 font-semibold">Bull {it.macro_price_bull != null ? `Rs. ${it.macro_price_bull.toFixed(2)}` : '—'}</span>
                              </div>
                              <div className="flex flex-wrap items-center gap-2">
                                {it.macro_downside_risk_pct != null && (
                                  <span className="text-[var(--text-muted)]">95% Risk: <strong className="text-rose-700 dark:text-rose-400">-{it.macro_downside_risk_pct.toFixed(1)}%</strong></span>
                                )}
                                {it.macro_risk_reward_ratio != null && (
                                  <span className="text-[var(--text-muted)]">Macro R:R: <strong className="text-[var(--text-primary)]">{it.macro_risk_reward_ratio.toFixed(2)}x</strong></span>
                                )}
                                {it.base_composite != null && it.composite != null && (
                                  <span className="text-[var(--text-muted)]">
                                    Base→Final: <strong className="text-[var(--text-primary)]">{it.base_composite.toFixed(1)}→{it.composite.toFixed(1)}</strong>
                                    {it.macro_adjustment_pts != null ? ` (${fmtSigned(it.macro_adjustment_pts, 1)})` : ''}
                                  </span>
                                )}
                                {it.base_rating && it.base_rating !== it.rating && (
                                  <span className="px-1.5 py-0.5 rounded border border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-200 text-[9px] font-sans font-semibold">
                                    {it.base_rating} → {it.rating}
                                  </span>
                                )}
                                {it.macro_risk_level && (
                                  <span className={`px-1.5 py-0.5 rounded border text-[9px] font-sans font-semibold ${
                                    it.macro_risk_level === 'Low'
                                      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                      : it.macro_risk_level === 'Moderate'
                                        ? 'border-sky-500/35 bg-sky-500/10 text-sky-700 dark:text-sky-300'
                                        : it.macro_risk_level === 'Elevated'
                                          ? 'border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300'
                                          : 'border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300'
                                  }`}>
                                    Risk: {it.macro_risk_level}
                                  </span>
                                )}
                              </div>
                            </div>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-3 pt-1.5 border-t border-[var(--border-subtle)]">
                          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[10px] font-bold uppercase text-emerald-700 dark:text-emerald-400">Green Flags:</span>
                              {(it.drivers_json?.green_flags ?? []).length > 0 ? (
                                (it.drivers_json?.green_flags ?? []).map((gf) => (
                                  <span key={gf} data-tag-explain={gf} className="px-1.5 py-0.5 text-[9px] font-medium cursor-pointer tag-safe">+ {gf}</span>
                                ))
                              ) : (
                                <span className="text-[10px] text-[var(--text-muted)]">None</span>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[10px] font-bold uppercase text-rose-700 dark:text-rose-400">Red Flags:</span>
                              {(it.drivers_json?.red_flags ?? []).length > 0 ? (
                                (it.drivers_json?.red_flags ?? []).map((rf) => (
                                  <span key={rf} data-tag-explain={rf} className="px-1.5 py-0.5 text-[9px] font-medium cursor-pointer tag-sell">! {rf}</span>
                                ))
                              ) : (
                                <span className="text-[10px] text-[var(--text-muted)]">None</span>
                              )}
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] font-mono tabular-nums">
                            <span><span className="font-sans text-[var(--text-muted)] mr-1">Parent P/B:</span><strong className="text-[var(--text-primary)]">{(it.parent_pb ?? it.pb) != null ? `${(it.parent_pb ?? it.pb)!.toFixed(2)}x` : '—'}</strong></span>
                            <span><span className="font-sans text-[var(--text-muted)] mr-1">ROE:</span><strong className="text-[var(--text-primary)]">{it.roe != null ? `${it.roe.toFixed(1)}%` : '—'}</strong></span>
                            <span><span className="font-sans text-[var(--text-muted)] mr-1">Div %:</span><strong className="text-[var(--text-primary)]">{it.div_yield != null ? `${it.div_yield.toFixed(2)}%` : '—'}</strong></span>
                            <span><span className="font-sans text-[var(--text-muted)] mr-1">Cash Conv:</span><strong className="text-[var(--text-primary)]">{it.cash_conversion != null ? `${it.cash_conversion.toFixed(2)}x` : '—'}</strong></span>
                            <span className="inline-flex items-center gap-1">
                              <span className="font-sans text-[var(--text-muted)]">Risk Review:</span>
                              {it.qual ? (
                                <span data-tag-explain={it.qual.overall_risk_level} className={`inline-flex px-1.5 py-0 text-[9px] font-sans font-semibold uppercase cursor-pointer ${qualRiskBadgeClass(it.qual.overall_risk_level)}`}>
                                  {it.qual.overall_risk_level}
                                </span>
                              ) : (
                                <strong className="text-[var(--text-muted)]">—</strong>
                              )}
                            </span>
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
      </div>

      {/* Mobile Cards */}
      <div className="md:hidden space-y-2.5">
        {filtered.slice(0, 60).map((it) => (
          <div key={it.symbol} className="glass-card cv-auto p-3 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <Link to={`/company/${encodeURIComponent(it.symbol)}`} className="min-w-0">
                <div className="font-mono font-bold text-sm text-sky-300">{it.symbol}</div>
                <div className="text-[11px] text-slate-300 truncate">{it.name}</div>
              </Link>
              <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold shrink-0 ${ratingBadgeClass(it.rating)}`}>{it.rating}</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono">
              <div><div className="text-slate-400 text-[9px]">Score</div>{fmtNum(it.composite, 1)}</div>
              <div><div className="text-slate-400 text-[9px]">MoS%</div>{fmtSigned(it.mos_pct, 1, '%')}</div>
              <div><div className="text-slate-400 text-[9px]">RS</div>{it.rs_rating ?? '—'}</div>
              <div><div className="text-slate-400 text-[9px]">RSI</div>{fmtNum(it.tech?.rsi_14, 0)}</div>
            </div>
            <div className="flex items-center justify-between gap-2">
              {it.action_status ? (
                <span className={`inline-block px-2 py-0.5 rounded border text-[9px] font-semibold ${actionBadgeClass(it.action_status)}`}>
                  {it.action_status}
                </span>
              ) : <span />}
              <button
                type="button"
                aria-pressed={compareTray.includes(it.symbol)}
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  toggleCompare(it.symbol);
                }}
                className={`px-2 py-0.5 rounded-lg border text-[10px] font-mono font-semibold inline-flex items-center gap-1 whitespace-nowrap ${
                  compareTray.includes(it.symbol)
                    ? 'bg-sky-500/20 border-sky-500/60 text-sky-700 dark:text-sky-200'
                    : 'bg-slate-500/10 border-[var(--border-subtle)] text-[var(--text-secondary)]'
                }`}
              >
                {compareTray.includes(it.symbol) ? <Check size={10} /> : <Plus size={10} />}
                CMP
              </button>
            </div>
          </div>
        ))}
      </div>

      {compareTray.length > 0 &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            role="region"
            aria-label="Stock comparison bar"
            className="compare-tray-wrap fixed bottom-20 md:bottom-5 left-1/2 -translate-x-1/2 z-50 max-w-[calc(100vw-1.5rem)] rounded-[var(--radius-panel)] bg-[var(--bg-surface)] px-4 py-2.5 flex flex-wrap items-center justify-center gap-2.5 shadow-2xl border border-sky-500/45"
          >
            <div className="flex flex-wrap items-center gap-1.5">
              {compareTray.map((s) => (
                <span
                  key={s}
                  className="px-2 py-0.5 rounded-full border border-sky-500/35 bg-sky-500/15 text-sky-800 dark:text-sky-200 text-xs font-mono font-semibold inline-flex items-center gap-1"
                >
                  {s}
                  <button
                    type="button"
                    aria-label={`Remove ${s} from compare`}
                    onClick={() => toggleCompare(s)}
                    className="hover:text-rose-500"
                  >
                    <X size={11} />
                  </button>
                </span>
              ))}
              {compareTray.length === 1 && (
                <span className="text-[10px] font-sans text-[var(--text-muted)] px-1">Select 1 more</span>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setCompareTray([])}
                className="px-2.5 py-1.5 rounded-[var(--radius-control)] border border-[var(--border-subtle)] text-[11px] font-semibold text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-slate-500/10 whitespace-nowrap"
              >
                Clear
              </button>
              <button
                type="button"
                disabled={compareTray.length < 2}
                onClick={() => navigate(`/compare?symbols=${encodeURIComponent(compareTray.join(','))}`)}
                className="px-3 py-1.5 btn-primary font-semibold text-xs flex items-center gap-1 disabled:opacity-40 whitespace-nowrap"
              >
                <GitCompare size={13} /> Compare ({compareTray.length}) →
              </button>
            </div>
          </div>,
          document.body,
        )}

      <MacroReferenceModal target={refTarget} payload={macroRef} onClose={() => setRefTarget(null)} />
    </div>
  );
}
