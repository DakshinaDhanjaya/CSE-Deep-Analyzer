import React, { useEffect, useState } from 'react';
import { BookOpen, CheckCircle, Cloud, ExternalLink, RefreshCw, Save, ShieldCheck } from 'lucide-react';
import type { AppSettings, CalibrationRecord, Rating } from '../types.js';
import DisclaimerBanner from './DisclaimerBanner.js';
import MethodologyRulebook from './MethodologyRulebook.js';
import { getBadgeClass, useThemeTokens } from '../theme.js';
import { PageHeader, PageShell, StatusBadge } from './ui/PagePrimitives.js';

interface RecomputeProgress {
  running: boolean;
  processed: number;
  total: number;
  failed: number;
  updated_at: string | null;
}

export default function MethodologyPage() {
  const t = useThemeTokens();
  const isDark = t.isDark;
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [calibration, setCalibration] = useState<CalibrationRecord | null>(null);
  const [needsUnitCount, setNeedsUnitCount] = useState<number>(0);
  const [recomputeProgress, setRecomputeProgress] = useState<RecomputeProgress | null>(null);
  const [recomputingAll, setRecomputingAll] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMeta = async () => {
    try {
      const res = await fetch('/api/signals/debug');
      if (!res.ok) return;
      const d = await res.json();
      setCalibration({
        active_basis: d.active_basis,
        cutoffs: d.cutoffs,
        distribution: d.distribution,
        computed_at: d.computed_at ?? null,
      });
      setNeedsUnitCount(d.needs_unit_confirmation_count ?? 0);
      if (d.recompute_status) setRecomputeProgress(d.recompute_status);
    } catch {
      return;
    }
  };

  useEffect(() => {
    fetch('/api/settings')
      .then((r) => r.json())
      .then((d) => setSettings(d))
      .catch((e) => setError(e.message));
    loadMeta();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const res = await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to save settings');
      setSettings(data);
      setSavedMsg('Settings saved and all company scores recomputed.');
      await loadMeta();
    } catch (err: any) {
      setError(err.message || 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  const handleRecomputeAll = async () => {
    setRecomputingAll(true);
    setError(null);
    setSavedMsg(null);
    const poll = setInterval(async () => {
      try {
        const res = await fetch('/api/screener/recompute-status');
        if (res.ok) {
          setRecomputeProgress(await res.json());
        }
      } catch {
        return;
      }
    }, 600);

    try {
      const res = await fetch('/api/screener/recompute-all', { method: 'POST' });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Failed to recompute universe');
      if (data.status) setRecomputeProgress(data.status);
      setSavedMsg(`Recomputed ${data.count} companies (${data.failed} errors).`);
      await loadMeta();
    } catch (err: any) {
      setError(err.message || 'Failed to recompute');
    } finally {
      clearInterval(poll);
      setRecomputingAll(false);
    }
  };

  const ratingOrder: Rating[] = [
    'Strong Buy',
    'Buy',
    'Hold',
    'Sell',
    'Strong Sell',
    'Insufficient data',
  ];

  const codeCls = `px-1.5 py-0.5 rounded font-mono text-[10px] ${
    isDark ? 'bg-slate-800 text-slate-200' : 'bg-slate-100 text-slate-800'
  }`;

  return (
    <PageShell>
      <PageHeader
        icon={<BookOpen size={18} className="text-blue-500" />}
        title="Methodology & Model Settings"
        subtitle="Transparent pillar formulas, coverage shrinkage, hybrid calibration, and editable parameters"
        actions={
          <>
            {needsUnitCount > 0 && (
              <StatusBadge variant="amber">{needsUnitCount} Reports Need Unit Confirmation</StatusBadge>
            )}
            <button
              type="button"
              onClick={handleRecomputeAll}
              disabled={recomputingAll}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-[11px] uppercase tracking-wider disabled:opacity-50 ${t.primaryBtn}`}
            >
              <RefreshCw size={13} className={recomputingAll ? 'animate-spin' : ''} />
              {recomputingAll
                ? `Recomputing ${recomputeProgress?.processed ?? 0}/${recomputeProgress?.total ?? '...'}`
                : 'Recompute All'}
            </button>
          </>
        }
      />

      <DisclaimerBanner />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 space-y-4">
          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              Pillar Roles, Liquidity Risk Modifier &amp; Rating Eligibility
            </h3>
            <div className={`space-y-2 font-mono text-[11px] ${t.muted}`}>
              <div>
                <strong className={t.heading}>1. Valuation [Fundamental] (Default Weight 30%):</strong> P/E &amp; P/B vs sector median (or
                market median when sector N &lt; 5, or fixed bands), P/E vs own history, Graham
                Number margin of safety, earnings yield spread vs 364-day T-bill, dividend yield.
              </div>
              <div>
                <strong className={t.heading}>2. Quality [Fundamental] (Default Weight 25%):</strong> ROE, net margin, CFO accrual quality,
                Debt/Equity, interest coverage, consecutive annual Piotroski F-Score (&gt;=6
                criteria), and non-manufacturer Altman Z&apos;&apos;. Financial sectors use ROA,
                Equity/Assets, and Cost-to-Income.
              </div>
              <div>
                <strong className={t.heading}>3. Growth [Fundamental] (Default Weight 20%):</strong> Consecutive annual Revenue &amp; EPS YoY
                growth, 3-year CAGR, and quarterly YoY profit trend.
              </div>
              <div>
                <strong className={t.heading}>4. Momentum &amp; Technical [Market] (Default Weight 15%):</strong> Price vs SMA50 &amp;
                SMA200, RSI(14), MACD histogram, 52W range, 20D/60D volume trend, 60D relative
                strength vs ASPI.
              </div>
              <div>
                <strong className={t.heading}>5. Liquidity &amp; Risk [Risk Modifier, Weight 10%]:</strong> 90D average daily turnover,
                active session %, annualized volatility, and 1Y max drawdown. Never adds positive
                score; weak liquidity applies a penalty of up to 15 points and illiquid stocks cap
                at Buy.
              </div>
              <div>
                <strong className={t.heading}>Rating Eligibility &amp; Buy Gates:</strong> Issuing Strong Buy / Buy requires BOTH Valuation and Quality scored, at least 3 scored composite pillars, and Data Confidence not Low. Strong Buy requires verified DB reports, composite &ge; 70.5, Safe tier, MOS &ge; 10%, Quality &ge; 65, and Momentum &ge; 42. Technical-only stocks show no rating with a separate Momentum label.
              </div>
              <div>
                <strong className={t.heading}>Anchor &amp; Shrinkage Gate:</strong> Each pillar requires a minimum metric
                count (editable, default 2) AND a core anchor metric. Low-coverage pillars shrink
                toward neutral 50 via coverageWeight = min(1, coverage / fullCoverageThreshold).
              </div>
            </div>
          </div>

          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              Verified Report Ratings vs. TV Est. Fallback Ratings
            </h3>
            <div className={`space-y-2 leading-relaxed ${t.muted}`}>
              <div>
                <strong className={t.heading}>Official Verified Ratings:</strong> Official Buy / Hold / Sell ratings are
                issued only when a company has verified SQLite report data passing the rating
                eligibility gate. Symbols awaiting PDF extraction or stuck in{' '}
                <code className={codeCls}>needs_review</code> display{' '}
                <code className={codeCls}>Insufficient data</code> so
                incomplete filings never masquerade as verified ratings.
              </div>
              <div>
                <strong className={t.heading}>TV Est. Fallback Preview:</strong> When official ratings are{' '}
                <code className={codeCls}>Insufficient data</code>, the
                screener computes a non-destructive preview (<code className={codeCls}>tv_val</code>,{' '}
                <code className={codeCls}>tv_qual</code>,{' '}
                <code className={codeCls}>tv_grw</code>,{' '}
                <code className={codeCls}>tv_score</code>, and{' '}
                <code className={codeCls}>tv_rating</code>) from
                TradingView TTM/FQ multiples, technical trend signals, and the existing liquidity
                penalty.
              </div>
              <div>
                <strong className={t.heading}>TV Est. Cutoffs &amp; Separation:</strong>{' '}
                <code className={codeCls}>tv_val</code> scores P/E,
                earnings yield proxy (100 / P/E), P/B, and dividend yield;{' '}
                <code className={codeCls}>tv_qual</code> scores ROE, ROA
                (sector-aware bank vs. non-bank caps), and leverage;{' '}
                <code className={codeCls}>tv_grw</code> blends ROE and
                trend momentum. A <code className={codeCls}>TV Est.</code>{' '}
                rating applies a <code className={codeCls}>-5.0</code> uncertainty haircut and is strictly capped at <code className={codeCls}>Buy</code> (never <code className={codeCls}>Strong Buy</code>) when both <code className={codeCls}>tv_val</code>{' '}
                and <code className={codeCls}>tv_qual</code> exist, without altering verified-report history.
              </div>
            </div>
          </div>

          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              CSE Smart Money Radar, Legend Playbooks &amp; Net R:R Trade Plan
            </h3>
            <div className={`space-y-2 leading-relaxed ${t.muted}`}>
              <div>
                <strong className={t.heading}>Smart Money &amp; Relative Strength:</strong> Ranks all CSE equities cross-sectionally (<code className={codeCls}>RS 1-99</code>) using weighted 63D/21D excess return vs. ASPI, detects 10-day institutional accumulation vs. distribution (capped at <code className={codeCls}>10.0x</code>), and classifies Weinstein Market Stages (<code className={codeCls}>Stage 1-4</code>) plus VCP contraction.
              </div>
              <div>
                <strong className={t.heading}>Entry Timing Classification:</strong> Separates <code className={codeCls}>BUY NOW (Aligned)</code> (Buy/Strong Buy + <code className={codeCls}>RS &ge; 50</code> + Stage 2/Bullish + <code className={codeCls}>Net R:R &ge; 1.8</code>) from <code className={codeCls}>ACCUMULATE (Value Dip)</code> (Safe + MOS &ge; 20% in basing/dip) and <code className={codeCls}>WAIT FOR BREAKOUT</code>.
              </div>
              <div>
                <strong className={t.heading}>4 Legend Playbooks &amp; 2.24% Fee-Adjusted Net R:R:</strong> Screens for <code className={codeCls}>Buffett Moat</code>, <code className={codeCls}>Minervini Leader</code>, <code className={codeCls}>Lynch GARP</code>, and <code className={codeCls}>Dividend Fortress</code>, and computes ATR/20D-swing stop-losses and target prices deducting <code className={codeCls}>2.24%</code> CSE round-trip transaction fees.
              </div>
            </div>
          </div>

          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              Institutional Factors &amp; Risk Gates (Conviction &amp; Risk Flags)
            </h3>
            <div className={`space-y-2 leading-relaxed ${t.muted}`}>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                <div className={`${t.subCard} p-3`}>
                  <div className={`font-bold mb-1 ${t.heading}`}>Magic Value &amp; Capital Efficiency</div>
                  <div>
                    Blends valuation multiples (P/E, P/B, earnings yield proxy) with sector-aware
                    capital returns (ROE / ROA / ROCE) for banks vs. operating companies.
                  </div>
                </div>
                <div className={`${t.subCard} p-3`}>
                  <div className={`font-bold mb-1 ${t.heading}`}>Solvency &amp; Trend Alignment</div>
                  <div>
                    Evaluates balance-sheet leverage and Altman-style distress checks alongside
                    momentum, Golden Cross, EMA 9/21, MACD histogram, and RSI positioning.
                  </div>
                </div>
              </div>
              <div>
                <strong className={t.heading}>Automated Risk Gates:</strong> Three institutional risk flags guard against
                value traps: <code className={codeCls}>Low Solvency</code> (distress
                zone or excessive non-financial debt-to-equity),{' '}
                <code className={codeCls}>Accounting Caution</code> (weak
                cash conversion or low Piotroski F-Score), and{' '}
                <code className={codeCls}>Negative Profitability</code>{' '}
                (negative ROE or ROA). Any active risk flag sets{' '}
                <code className={codeCls}>Conviction</code> to{' '}
                <code className={codeCls}>Caution</code> and caps{' '}
                <code className={codeCls}>TV Est.</code> ratings at{' '}
                <code className={codeCls}>Hold</code>.
              </div>
            </div>
          </div>

          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              Data Freshness &amp; Cross-Source Reconciliation
            </h3>
            <div className={`space-y-2 leading-relaxed ${t.muted}`}>
              <div>
                <strong className={t.heading}>Why Sources Can Differ:</strong> <code className={codeCls}>DB Price</code>{' '}
                and verified ratios are derived from CSE announcements, company PDFs, and CSE
                trade/chart endpoints stored in SQLite, whereas TradingView ratios reflect
                TradingView&apos;s TTM / fiscal-quarter snapshot and close price.
              </div>
              <div>
                <strong className={t.heading}>Verification &amp; Diff %:</strong> The Recommendations screener compares{' '}
                <code className={codeCls}>DB Price</code> against
                TradingView close (<code className={codeCls}>Diff %</code>,
                flagging &gt;2% gaps) and surfaces sync timestamps plus report/signal counts via
                the reconciliation bar (<code className={codeCls}>/api/pipelines/reconciliation</code>)
                so stale or mismatched feeds are immediately visible.
              </div>
            </div>
          </div>

          <div className={`${t.card} p-4 space-y-3 text-xs`}>
            <h3 className={`text-xs font-bold uppercase border-b pb-2 ${t.border} ${t.heading}`}>
              Hybrid Rating Calibration &amp; Hard Overrides
            </h3>
            {calibration && (
              <div className={`${t.subCard} p-3 font-mono text-[11px] space-y-2`}>
                <div className="flex flex-wrap justify-between gap-2">
                  <span>
                    ACTIVE BASIS:{' '}
                    <strong className="uppercase text-blue-500">{calibration.active_basis}</strong>
                  </span>
                  <span className={t.muted}>
                    CUTOFFS: Strong Buy &gt;= {calibration.cutoffs.strong_buy} | Buy &gt;={' '}
                    {calibration.cutoffs.buy} | Hold &gt;= {calibration.cutoffs.hold} | Sell &gt;={' '}
                    {calibration.cutoffs.sell}
                  </span>
                </div>
                <div className={`grid grid-cols-3 sm:grid-cols-6 gap-2 pt-2 border-t ${t.border}`}>
                  {ratingOrder.map((r) => (
                    <div key={r} className={`${t.card} p-2 text-center`}>
                      <div className={`text-[9px] uppercase ${t.muted}`}>{r}</div>
                      <div className={`font-bold tabular-nums ${t.heading}`}>
                        {calibration.distribution?.[r] ?? 0}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className={`space-y-2 font-mono text-[11px] ${t.muted}`}>
              <div>
                <strong className={t.heading}>Calibration Rule:</strong> Fixed bands (70.5/60/40/25) are used by default (with Strong Buy requiring institutional Safe/MOS/Quality/Momentum gates and verified DB reports). If
                any single rating holds &gt;60% of rated stocks or Buy+Sell holds &lt;10%, calibration
                switches to percentile cutoffs (&gt;90th / 70-90 / 30-70 / 10-30 / &lt;10th) with
                absolute guardrails (Strong Buy &gt;=60, Buy &gt;=50, Strong Sell &lt;=45, Sell &lt;=55).
              </div>
              <div>
                <strong className={t.heading}>Hard Overrides (Applied Last):</strong> Negative equity, Altman Z&apos;&apos;
                &lt; 1.1, Piotroski &lt;= 2, or going-concern/audit flag caps at Hold. Illiquid
                stocks cap at Buy.
              </div>
            </div>
          </div>
        </div>

        <div className={`${t.card} overflow-hidden self-start`}>
          <div className={`${t.cardHeader} px-4 py-3`}>
            <h3 className={`text-xs font-bold uppercase ${t.heading}`}>Editable Parameters</h3>
          </div>
          {settings ? (
            <form onSubmit={handleSave} className="p-4 space-y-3 text-xs font-mono">
              <div>
                <label className={`block mb-1 ${t.microLabel}`}>
                  364-Day T-Bill Risk-Free Rate (%)
                </label>
                <input
                  type="number"
                  step="0.1"
                  value={Number((settings.risk_free_rate * 100).toFixed(2))}
                  onChange={(e) =>
                    setSettings({ ...settings, risk_free_rate: Number(e.target.value) / 100 })
                  }
                  className={`w-full px-2.5 py-1.5 ${t.input}`}
                />
              </div>

              <div>
                <label className={`block mb-1 ${t.microLabel}`}>Market Risk Premium (%)</label>
                <input
                  type="number"
                  step="0.1"
                  value={Number((settings.market_risk_premium * 100).toFixed(2))}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      market_risk_premium: Number(e.target.value) / 100,
                    })
                  }
                  className={`w-full px-2.5 py-1.5 ${t.input}`}
                />
              </div>

              <div>
                <label className={`block mb-1 ${t.microLabel}`}>Default Tx Cost (%)</label>
                <input
                  type="number"
                  step="0.01"
                  value={Number((settings.transaction_cost_pct * 100).toFixed(2))}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      transaction_cost_pct: Number(e.target.value) / 100,
                    })
                  }
                  className={`w-full px-2.5 py-1.5 ${t.input}`}
                />
              </div>

              <div className={`grid grid-cols-2 gap-2 pt-2 border-t ${t.border}`}>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Min Pillar Metrics</label>
                  <input
                    type="number"
                    min={1}
                    max={5}
                    value={settings.min_pillar_metrics ?? 2}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        min_pillar_metrics: Math.max(1, Math.min(5, Number(e.target.value) || 2)),
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
                <div>
                  <label className={`block mb-1 ${t.microLabel}`}>Full Coverage (%)</label>
                  <input
                    type="number"
                    min={20}
                    max={100}
                    step={5}
                    value={Math.round((settings.shrinkage_full_coverage ?? 0.8) * 100)}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        shrinkage_full_coverage: Number(e.target.value) / 100,
                      })
                    }
                    className={`w-full px-2.5 py-1.5 ${t.input}`}
                  />
                </div>
              </div>

              <div className={`pt-2 border-t ${t.border}`}>
                <div className={`${t.microLabel} mb-2`}>
                  Composite Pillar Weights (Liquidity is Penalty-Only)
                </div>
                {(['valuation', 'quality', 'growth', 'momentum'] as const).map((key) => (
                  <div key={key} className="flex justify-between items-center mb-1.5">
                    <span className={`uppercase text-[11px] ${t.heading}`}>{key}</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={settings.pillar_weights[key]}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          pillar_weights: {
                            ...settings.pillar_weights,
                            [key]: Number(e.target.value),
                            liquidity: 0,
                          },
                        })
                      }
                      className={`w-20 text-right px-2 py-1 ${t.input}`}
                    />
                  </div>
                ))}
              </div>

              {error && (
                <div className={`border rounded-lg p-2 text-[11px] ${getBadgeClass('rose', isDark)}`}>{error}</div>
              )}
              {savedMsg && (
                <div className={`border rounded-lg p-2 text-[11px] flex items-center gap-1.5 ${getBadgeClass('emerald', isDark)}`}>
                  <CheckCircle size={12} /> {savedMsg}
                </div>
              )}

              <button
                type="submit"
                disabled={saving}
                className={`w-full py-2 text-[11px] uppercase tracking-wider flex items-center justify-center gap-1.5 disabled:opacity-50 ${t.primaryBtn}`}
              >
                <Save size={13} />
                {saving ? 'Saving & Recomputing...' : 'Save & Recompute All'}
              </button>
            </form>
          ) : (
            <div className={`p-4 text-xs font-mono ${t.muted}`}>Loading settings...</div>
          )}
        </div>
      </div>

      {/* Cloud Web & Sync Architecture */}
      <section className={`glass-surface rounded-xl border p-4 space-y-3 ${isDark ? 'border-slate-700/70' : 'border-slate-200'}`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cloud size={18} className="text-sky-500" />
            <div>
              <h2 className={`text-sm font-bold tracking-wide uppercase ${t.textPrimary}`}>
                Cloud Web &amp; Sync Architecture
              </h2>
              <p className={`text-[11px] ${t.muted}`}>
                How the local Python/SQLite pipeline connects to the hosted <code className="font-mono">cloud-web</code> companion app.
              </p>
            </div>
          </div>
          <a
            href="https://cse-deep-analyzer.vercel.app"
            target="_blank"
            rel="noopener noreferrer"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
              isDark
                ? 'border-sky-500/40 bg-sky-500/10 text-sky-300 hover:bg-sky-500/20'
                : 'border-sky-300 bg-sky-50 text-sky-700 hover:bg-sky-100'
            }`}
          >
            Open Cloud Web <ExternalLink size={12} />
          </a>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div className="glass-subsurface rounded-lg p-3 space-y-1">
            <div className={`text-[10px] font-bold uppercase tracking-wider ${isDark ? 'text-sky-300' : 'text-sky-700'}`}>
              Role Split
            </div>
            <p className={`leading-relaxed ${t.muted}`}>
              The <strong>local desktop app</strong> (Python, FastAPI, SQLite) handles PDF ingestion, SLFRS validation, quality auditing, and score/ratio recomputation.
              The hosted <strong>cloud-web</strong> app (Vercel + Supabase) serves the read-only Screener, Sectors, Compare, Optimizer, and Overview UI.
            </p>
          </div>

          <div className="glass-subsurface rounded-lg p-3 space-y-1">
            <div className={`text-[10px] font-bold uppercase tracking-wider flex items-center gap-1 ${isDark ? 'text-emerald-300' : 'text-emerald-700'}`}>
              <ShieldCheck size={12} /> Verified-Only Sync Gate
            </div>
            <p className={`leading-relaxed ${t.muted}`}>
              <code className="font-mono">Quick Sync</code> pushes strictly verified records (<code className="font-mono">verified_only=True</code>), requiring{' '}
              <code className="font-mono">status = &apos;valid&apos;</code> and <code className="font-mono">extraction_status = &apos;auto_verified&apos;</code>.
              Any <code className="font-mono">needs_review</code> or unverified filings are excluded from cloud uploads.
            </p>
          </div>

          <div className="glass-subsurface rounded-lg p-3 space-y-1">
            <div className={`text-[10px] font-bold uppercase tracking-wider ${isDark ? 'text-amber-300' : 'text-amber-700'}`}>
              Data Parity &amp; Caveats
            </div>
            <p className={`leading-relaxed ${t.muted}`}>
              Live cloud figures may briefly lag local recomputations until the next <code className="font-mono">Quick Sync</code>.
              TradingView cross-checks can differ due to reporting lag, fair-value / one-off SLFRS items, or post-split share counts (handled locally via split-safe{' '}
              <code className="font-mono">pe_ttm</code>).
            </p>
          </div>

          <div className="glass-subsurface rounded-lg p-3 space-y-1">
            <div className={`text-[10px] font-bold uppercase tracking-wider ${isDark ? 'text-slate-300' : 'text-slate-700'}`}>
              Hosted URL &amp; Theme Support
            </div>
            <p className={`leading-relaxed ${t.muted}`}>
              Live URL:{' '}
              <a
                href="https://cse-deep-analyzer.vercel.app"
                target="_blank"
                rel="noopener noreferrer"
                className={`underline ${isDark ? 'text-sky-300' : 'text-sky-700'}`}
              >
                https://cse-deep-analyzer.vercel.app
              </a>
              <br />
              Planned custom domain: <code className="font-mono">cse.dakshinadhananjaya.me</code> (once DNS/SSL is active). Supports both <strong>Light</strong> and <strong>Dark</strong> themes with Liquid Glass toggle.
            </p>
          </div>
        </div>
      </section>

      <MethodologyRulebook />
    </PageShell>
  );
}
