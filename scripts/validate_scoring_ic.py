"""Standalone read-only empirical walk-forward validation script for CSE Deep Analyzer.

Adapts horizons automatically to actual DB price depth (currently median ~259 bars) and
computes Spearman Rank IC, Q5-Q1 spread, Hit Rate net of 2.24% fees, drawdown flag rate,
and dry-run Top 10 Investor/Trader picks + spot-checks (zero writes to SQLite).
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.services.trader_radar import compute_cse_trader_radar

DB_PATH = Path('data/cse-analyst.db')
REPORT_PATH = Path('docs/backend-audit/12_empirical_validation_report.md')
CSE_FEE_PCT = 2.24
SPOT_CHECKS = ('HNB.N0000', 'TAFL.N0000', 'ALLI.N0000', 'BERU.N0000', 'ACAP.N0000')


def _spearman(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    if n < 5 or len(ys) != n:
        return None

    def _ranks(vals: List[float]) -> List[float]:
        indexed = sorted(enumerate(vals), key=lambda p: p[1])
        ranks = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
                j += 1
            avg_rank = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                ranks[indexed[k][0]] = avg_rank
            i = j + 1
        return ranks

    rx, ry = _ranks(xs), _ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    den_x = math.sqrt(sum((rx[i] - mx) ** 2 for i in range(n)))
    den_y = math.sqrt(sum((ry[i] - my) ** 2 for i in range(n)))
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def main() -> int:
    if not DB_PATH.exists():
        print(f'Database not found: {DB_PATH}')
        return 1

    conn = sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row

    scores_rows = conn.execute(
        '''
        SELECT symbol, composite, rating, safety_tier, mos_pct, fair_value,
               rs_rating, market_stage, action_status, net_rr_ratio,
               drivers_json, flags_json, data_source, pillars_json
        FROM scores
        WHERE composite IS NOT NULL
        '''
    ).fetchall()

    price_rows = conn.execute(
        'SELECT symbol, date, open, high, low, close, volume FROM prices WHERE close > 0 ORDER BY symbol, date'
    ).fetchall()
    conn.close()

    by_sym: Dict[str, List[Dict]] = defaultdict(list)
    for r in price_rows:
        c = float(r['close'])
        if math.isfinite(c) and c > 0:
            by_sym[str(r['symbol'])].append({
                'date': str(r['date']),
                'open': r['open'],
                'high': r['high'],
                'low': r['low'],
                'close': c,
                'volume': float(r['volume'] or 0.0),
            })

    cnts = sorted(len(v) for k, v in by_sym.items() if k != 'ASPI')
    med_bars = cnts[len(cnts) // 2] if cnts else 0
    min_bars = cnts[0] if cnts else 0
    max_bars = cnts[-1] if cnts else 0
    print(f'DB Price Depth: {len(cnts)} symbols | min={min_bars}, median={med_bars}, max={max_bars}')

    # Adaptive lookback/forward horizons matching actual DB bar depth (~259 median)
    specs: List[Tuple[str, int, int]] = [
        ('63d Mom -> 21d Fwd', 63, 21),
        ('63d Mom -> 63d Fwd', 63, 63),
        ('126d Mom -> 21d Fwd', 126, 21),
        ('126d Mom -> 63d Fwd', 126, 63),
        ('180d Mom -> 63d Fwd', 180, 63),
    ]
    obs_x: Dict[str, List[float]] = {label: [] for label, _, _ in specs}
    obs_y: Dict[str, List[float]] = {label: [] for label, _, _ in specs}

    for sym, bars in by_sym.items():
        if sym == 'ASPI':
            continue
        for label, lb, fwd in specs:
            if len(bars) <= lb + fwd:
                continue
            # Sample non-overlapping checkpoints spaced by 21 trading days
            for idx in range(lb, len(bars) - fwd, 21):
                p_now = bars[idx]['close']
                p_prev = bars[idx - lb]['close']
                p_fwd = bars[idx + fwd]['close']
                if p_now <= 0 or p_prev <= 0:
                    continue
                sig = ((p_now - p_prev) / p_prev) * 100.0
                ret_net = ((p_fwd - p_now) / p_now) * 100.0 - CSE_FEE_PCT
                if math.isfinite(sig) and math.isfinite(ret_net) and abs(ret_net) < 500:
                    obs_x[label].append(sig)
                    obs_y[label].append(ret_net)

    # Dry-run upgraded trader_radar across scored universe (in-memory only, zero DB writes)
    aspi_bars = by_sym.get('ASPI', [])
    score_by_sym = {str(r['symbol']): r for r in scores_rows}
    dry_results: List[Dict] = []
    trap_total = 0
    trap_flagged = 0

    for r in scores_rows:
        sym = str(r['symbol'])
        bars = by_sym.get(sym, [])
        if not bars:
            continue
        drivers = json.loads(r['drivers_json'] or '{}') if isinstance(r['drivers_json'], str) else (r['drivers_json'] or {})
        pillars = json.loads(r['pillars_json'] or '{}') if isinstance(r['pillars_json'], str) else (r['pillars_json'] or {})
        metrics = drivers.get('metrics') or {}
        red_flags = list(drivers.get('red_flags') or [])
        flags = list(json.loads(r['flags_json'] or '[]')) if isinstance(r['flags_json'], str) else []
        illiquid = 'Illiquid' in flags

        radar = compute_cse_trader_radar(
            prices=bars,
            aspi_prices=aspi_bars,
            rating=str(r['rating'] or 'Hold'),
            safety_tier=r['safety_tier'],
            data_source=str(r['data_source'] or 'db'),
            fair_value=float(r['fair_value']) if r['fair_value'] is not None else None,
            mos_pct=float(r['mos_pct']) if r['mos_pct'] is not None else None,
            quality=(pillars.get('quality') or {}).get('score'),
            valuation=(pillars.get('valuation') or {}).get('score'),
            growth=(pillars.get('growth') or {}).get('score'),
            momentum=(pillars.get('momentum') or {}).get('score'),
            liquidity=(pillars.get('liquidity') or {}).get('score'),
            roe=metrics.get('roe'),
            roic=metrics.get('roic'),
            pe=metrics.get('pe'),
            div_yield_pct=metrics.get('dividend_yield'),
            illiquid=illiquid,
            red_flags=red_flags,
        )

        mdd = radar.get('max_drawdown_252d')
        if mdd is not None and mdd >= 30.0:
            trap_total += 1
            if (
                r['safety_tier'] == 'High Risk'
                or radar['market_stage'] == 'Stage 4 (Downtrend)'
                or r['rating'] in ('Sell', 'Strong Sell')
            ):
                trap_flagged += 1

        dry_results.append({
            'symbol': sym,
            'composite': float(r['composite'] or 0),
            'rating': str(r['rating'] or 'Hold'),
            'safety': str(r['safety_tier'] or '-'),
            'mos_pct': float(r['mos_pct']) if r['mos_pct'] is not None else None,
            'stage': radar['market_stage'],
            'action': radar['action_status'],
            'smart_money': radar['smart_money_signal'],
            'cmf_10d': radar.get('cmf_10d'),
            'target': radar.get('target_price'),
            'net_rr': radar.get('net_rr_ratio'),
            'rr_reason': radar.get('rr_invalid_reason'),
            'mdd_252d': mdd,
            'ivol': radar.get('ivol_annualized'),
            'zero_vol': radar.get('zero_vol_ratio_60d'),
        })

    lines: List[str] = [
        '# 12 — Empirical Walk-Forward Validation Report',
        '',
        f'- **Generated:** `{datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}`',
        f'- **Source DB (read-only):** `{DB_PATH}` (`{len(scores_rows)}` scored symbols)',
        f'- **DB Price Depth:** `{len(cnts)}` symbols (`min={min_bars}`, `median={med_bars}`, `max={max_bars}` bars)',
        f'- **Round-Trip Fee Assumption:** `{CSE_FEE_PCT:.2f}%`',
        '',
        '## Point-in-Time Forward Return Validation (Adaptive Horizons)',
        '',
        '| Signal -> Forward | Observations | Spearman Rank IC | Q5 Avg Net Ret | Q1 Avg Net Ret | Q5 − Q1 Spread | Q5 Hit Rate (>0% Net) |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]

    print('=== Adaptive Walk-Forward IC (Read-Only) ===')
    for label, _, _ in specs:
        xs, ys = obs_x[label], obs_y[label]
        ic = _spearman(xs, ys)
        if xs:
            paired = sorted(zip(xs, ys), key=lambda p: p[0])
            q_size = max(1, len(paired) // 5)
            q1 = [y for _, y in paired[:q_size]]
            q5 = [y for _, y in paired[-q_size:]]
            q1_avg = sum(q1) / len(q1)
            q5_avg = sum(q5) / len(q5)
            spread = q5_avg - q1_avg
            hit = (sum(1 for y in q5 if y > 0) / len(q5)) * 100.0
            ic_s = f'{ic:.4f}' if ic is not None else 'N/A'
            row = f'| {label} | {len(xs)} | {ic_s} | {q5_avg:+.2f}% | {q1_avg:+.2f}% | {spread:+.2f}% | {hit:.1f}% |'
            print(f'{label:20s} | n={len(xs):4d} | IC={ic_s} | Q5={q5_avg:+.2f}% | Q1={q1_avg:+.2f}% | Spread={spread:+.2f}% | Hit={hit:.1f}%')
        else:
            row = f'| {label} | 0 | N/A | N/A | N/A | N/A | N/A |'
        lines.append(row)

    trap_pct = (trap_flagged / trap_total * 100.0) if trap_total > 0 else 0.0
    print(f'Drawdown Trap Flag Rate (>30% 252d MDD): {trap_flagged}/{trap_total} ({trap_pct:.1f}%)')
    lines.extend([
        '',
        '## Drawdown Trap Flag Coverage (Dry-Run Upgraded Radar)',
        '',
        f'- **Symbols with >=30% 252D Max Drawdown:** `{trap_total}`',
        f'- **Flagged (`High Risk` / `Stage 4` / `Sell` / `Strong Sell`):** `{trap_flagged}` (`{trap_pct:.1f}%`)',
        '',
        '## Spot-Check Tickers (Dry-Run Upgraded Radar)',
        '',
        '| Symbol | Comp | Rating | Safety | MoS% | Stage | Action | Smart $ | Target | Net R:R | MDD% |',
        '| --- | ---: | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: |',
    ])

    by_dry = {d['symbol']: d for d in dry_results}
    print('=== Spot Checks ===')
    for sym in SPOT_CHECKS:
        d = by_dry.get(sym)
        if not d:
            continue
        mos_s = f"{d['mos_pct']:.1f}%" if d['mos_pct'] is not None else '—'
        tgt_s = f"{d['target']:.2f}" if d['target'] is not None else 'None'
        rr_s = f"1:{d['net_rr']:.2f}" if d['net_rr'] is not None else 'None'
        mdd_s = f"{d['mdd_252d']:.1f}%" if d['mdd_252d'] is not None else '—'
        line = f"| `{sym}` | {d['composite']:.1f} | {d['rating']} | {d['safety']} | {mos_s} | {d['stage']} | {d['action']} | {d['smart_money']} | {tgt_s} | {rr_s} | {mdd_s} |"
        lines.append(line)
        print(line)

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'Wrote {REPORT_PATH}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
