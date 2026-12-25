# 12 — Empirical Walk-Forward Validation Report

- **Generated:** `2026-12-25T12:45:17.267805Z`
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
- **Flagged (`High Risk` / `Stage 4` / `Sell` / `Strong Sell`):** `117` (`61.9%`)

## Spot-Check Tickers (Dry-Run Upgraded Radar)

| Symbol | Comp | Rating | Safety | MoS% | Stage | Action | Smart $ | Target | Net R:R | MDD% |
| --- | ---: | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: |
| `HNB.N0000` | 70.5 | Strong Buy | Safe | 16.0% | Stage 1 (Basing) | WAIT FOR BREAKOUT | Distribution | 470.16 | 1:2.05 | 19.6% |
| `TAFL.N0000` | 74.7 | Buy | Safe | 68.4% | Stage 1 (Basing) | ACCUMULATE (Value Dip) | Distribution | 1257.50 | 1:11.86 | 30.6% |
| `ALLI.N0000` | 76.2 | Buy | Moderate | 74.4% | Stage 1 (Basing) | WAIT FOR BREAKOUT | Distribution | 582.50 | 1:11.86 | 26.9% |
| `BERU.N0000` | 41.2 | Hold | High Risk | -58.5% | Stage 4 (Downtrend) | AVOID / EXIT | Distribution | None | None | 48.7% |
| `ACAP.N0000` | 34.2 | Sell | High Risk | 62.9% | Stage 1 (Basing) | AVOID / EXIT | Neutral | 14.00 | 1:5.67 | 12.0% |
