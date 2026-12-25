# 12 — Empirical Walk-Forward Validation Report

- **Generated:** `2026-12-25T14:18:21.810100Z`
- **Source DB (read-only):** `data\cse-analyst.db` (`293` scored symbols)
- **DB Price Depth:** `304` symbols (`min=7`, `median=259`, `max=262` bars)
- **Round-Trip Fee Assumption:** `2.24%`

## Point-in-Time Forward Return Validation (Adaptive Horizons)

| Signal -> Forward | Observations | Spearman Rank IC | Q5 Avg Net Ret | Q1 Avg Net Ret | Q5 − Q1 Spread | Q5 Hit Rate (>0% Net) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 63d Mom -> 21d Fwd | 2524 | -0.0240 | -3.73% | -1.86% | -1.87% | 29.6% |
| 63d Mom -> 63d Fwd | 1934 | 0.0794 | -8.03% | -9.49% | +1.46% | 24.1% |
| 126d Mom -> 21d Fwd | 1642 | -0.1133 | -5.71% | -1.58% | -4.13% | 16.8% |
| 126d Mom -> 63d Fwd | 1059 | 0.0005 | -10.10% | -9.53% | -0.57% | 17.1% |
| 180d Mom -> 63d Fwd | 251 | -0.0197 | -9.79% | -8.69% | -1.10% | 16.0% |

## Drawdown Trap Flag Coverage (Dry-Run Upgraded Radar)

- **Symbols with >=30% 252D Max Drawdown:** `189`
- **Flagged (`High Risk` / `Stage 4` / `Sell` / `Strong Sell`):** `115` (`60.8%`)

## Spot-Check Tickers (Dry-Run Upgraded Radar)

| Symbol | Comp | Rating | Safety | MoS% | Stage | Action | Smart $ | Target | Net R:R | MDD% |
| --- | ---: | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: |
| `HNB.N0000` | 73.2 | Strong Buy | Safe | 27.6% | Stage 1 (Basing) | ACCUMULATE (Value Dip) | Distribution | 544.85 | 1:4.34 | 19.6% |
| `TAFL.N0000` | 72.8 | Buy | Safe | 68.4% | Stage 1 (Basing) | ACCUMULATE (Value Dip) | Neutral | 1257.50 | 1:11.86 | 30.6% |
| `ALLI.N0000` | 79.3 | Buy | Moderate | 42.4% | Stage 1 (Basing) | WAIT FOR BREAKOUT | Neutral | 505.69 | 1:8.66 | 26.9% |
| `BERU.N0000` | 43.5 | Hold | High Risk | -58.5% | Stage 4 (Downtrend) | AVOID / EXIT | Neutral | None | None | 48.7% |
| `ACAP.N0000` | 34.2 | Sell | High Risk | 62.9% | Stage 1 (Basing) | AVOID / EXIT | Neutral | None | None | 12.0% |
