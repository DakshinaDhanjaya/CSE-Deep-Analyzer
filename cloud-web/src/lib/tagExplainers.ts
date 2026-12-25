export interface TagExplainerEntry {
  key: string;
  title: string;
  tierClass: string;
  meaning: string;
  howToRead: string;
  watchOut: string;
}

const RAW_EXPLAINERS: TagExplainerEntry[] = [
  // Ratings
  {
    key: 'strong buy',
    title: 'Strong Buy',
    tierClass: 'tag-strong-buy',
    meaning: 'Highest-conviction rating where business quality, valuation, and safety score strongly together.',
    howToRead: 'Top candidate for deeper research or core portfolio allocation when timing aligns.',
    watchOut: 'High score does not remove market risk—always check the latest filing date and liquidity.',
  },
  {
    key: 'buy',
    title: 'Buy',
    tierClass: 'tag-buy',
    meaning: 'Positive overall fundamentals and reasonable valuation relative to peers.',
    howToRead: 'Constructive long-term setup, especially when paired with Safe tier and Stage 2.',
    watchOut: 'Wait for a calm entry if the stock is extended or facing a short-term pullback.',
  },
  {
    key: 'hold',
    title: 'Hold',
    tierClass: 'tag-hold',
    meaning: 'Mixed signals—fairly priced or balanced between strengths and risks.',
    howToRead: 'Existing holders can monitor; new buyers usually wait for better value or momentum.',
    watchOut: 'Recheck after the next quarterly report to see if margins or earnings improve.',
  },
  {
    key: 'sell',
    title: 'Sell',
    tierClass: 'tag-sell',
    meaning: 'Weakening fundamentals, stretched valuation, or deteriorating trend.',
    howToRead: 'Signals elevated downside risk compared to higher-ranked alternatives.',
    watchOut: 'A turnaround can take quarters; avoid averaging down without fresh evidence.',
  },
  {
    key: 'strong sell',
    title: 'Strong Sell',
    tierClass: 'tag-strong-sell',
    meaning: 'Lowest-conviction tier combining poor fundamentals, weak trend, or major risk flags.',
    howToRead: 'Strong warning to avoid new entries and review any existing exposure immediately.',
    watchOut: 'Sharp short-term bounces can still happen in illiquid stocks—do not mistake bounces for recovery.',
  },

  // Action Signals
  {
    key: 'buy now',
    title: 'BUY NOW (Aligned)',
    tierClass: 'tag-action-buy-now',
    meaning: 'Both fundamentals and chart timing are aligned in a constructive uptrend.',
    howToRead: 'Higher-probability setup where value and momentum agree.',
    watchOut: 'Size positions by liquidity and stop-loss discipline; breakouts can still fail.',
  },
  {
    key: 'accumulate',
    title: 'ACCUMULATE',
    tierClass: 'tag-action-accumulate',
    meaning: 'Stronger business trading on a dip or near potential value support.',
    howToRead: 'Consider scaling in gradually rather than chasing a single price.',
    watchOut: 'Confirm the dip is temporary and not caused by deteriorating earnings.',
  },
  {
    key: 'wait',
    title: 'WAIT (Breakout)',
    tierClass: 'tag-action-wait',
    meaning: 'Interesting stock, but price has not yet confirmed a clean breakout.',
    howToRead: 'Keep on your watchlist and wait for volume-backed strength.',
    watchOut: 'Entering too early can tie up capital in sideways chop.',
  },
  {
    key: 'watch',
    title: 'WATCH',
    tierClass: 'tag-action-wait',
    meaning: 'Neutral timing—no urgent buy or sell trigger right now.',
    howToRead: 'Monitor periodically for a rating, volume, or stage change.',
    watchOut: 'Do not force a trade when no clear edge is present.',
  },
  {
    key: 'momentum',
    title: 'TRADER MOMENTUM',
    tierClass: 'tag-action-momentum',
    meaning: 'Price and volume momentum are strong, even if long-term value is tighter.',
    howToRead: 'Suited for active trend followers with clear exit levels.',
    watchOut: 'Momentum reverses quickly in thin CSE order books.',
  },
  {
    key: 'trim',
    title: 'TRIM',
    tierClass: 'tag-action-avoid',
    meaning: 'Risk-reward is getting less favorable after a run-up or weakening signal.',
    howToRead: 'Consider taking partial profits or reducing position size.',
    watchOut: 'Strong trends can overshoot, so trim incrementally rather than emotionally.',
  },
  {
    key: 'avoid',
    title: 'AVOID / EXIT',
    tierClass: 'tag-action-avoid',
    meaning: 'Either fundamentals, risk flags, or trend structure are unfavorable.',
    howToRead: 'Step aside until the chart and financials clearly repair.',
    watchOut: 'Cheap multiples alone can be a value trap when earnings are falling.',
  },
  {
    key: 'exit',
    title: 'EXIT',
    tierClass: 'tag-action-avoid',
    meaning: 'Trend or risk breakdown favors protecting capital.',
    howToRead: 'Prioritize downside protection over hoping for a quick rebound.',
    watchOut: 'Review execution spread on low-volume counters.',
  },

  // Safety / Risk Tiers
  {
    key: 'safe',
    title: 'Safe Tier',
    tierClass: 'tag-safe',
    meaning: 'Healthy balance sheet, manageable debt, and fewer accounting or liquidity red flags.',
    howToRead: 'Lower financial-distress risk compared to leveraged or fragile peers.',
    watchOut: 'Safe balance sheets can still face share-price drops during market selloffs.',
  },
  {
    key: 'low risk',
    title: 'Low Risk',
    tierClass: 'tag-safe',
    meaning: 'Conservative financial profile with stable solvency metrics.',
    howToRead: 'Suitable base for steadier, lower-volatility holdings.',
    watchOut: 'Check valuation so you do not overpay for stability.',
  },
  {
    key: 'mod',
    title: 'Moderate Safety',
    tierClass: 'tag-mod',
    meaning: 'Acceptable financial health with one or more watch items like moderate debt or cyclicality.',
    howToRead: 'Normal risk level—pair with diversification and position limits.',
    watchOut: 'Rising interest rates hit leveraged Moderate stocks faster.',
  },
  {
    key: 'moderate',
    title: 'Moderate Safety',
    tierClass: 'tag-mod',
    meaning: 'Acceptable financial health with one or more watch items like moderate debt or cyclicality.',
    howToRead: 'Normal risk level—pair with diversification and position limits.',
    watchOut: 'Rising interest rates hit leveraged Moderate stocks faster.',
  },
  {
    key: 'caution',
    title: 'Caution',
    tierClass: 'tag-mod',
    meaning: 'Noticeable risks in debt, cash flow, margins, or filing freshness.',
    howToRead: 'Dig into the Balance Sheet and Qualitative Flags before sizing up.',
    watchOut: 'Thin margins leave less buffer if revenue dips.',
  },
  {
    key: 'high risk',
    title: 'High Risk',
    tierClass: 'tag-risk-high',
    meaning: 'Serious balance-sheet stress, high leverage, persistent losses, or major flags.',
    howToRead: 'Treat as speculative only; avoid as a core investment.',
    watchOut: 'Dilution, rights issues, or sharp drawdowns are common in distressed names.',
  },
  {
    key: 'risk',
    title: 'High Risk',
    tierClass: 'tag-risk-high',
    meaning: 'Serious balance-sheet stress, high leverage, persistent losses, or major flags.',
    howToRead: 'Treat as speculative only; avoid as a core investment.',
    watchOut: 'Dilution, rights issues, or sharp drawdowns are common in distressed names.',
  },
  {
    key: 'distressed',
    title: 'Distressed',
    tierClass: 'tag-risk-high',
    meaning: 'Severe financial weakness where solvency or equity erosion is a real concern.',
    howToRead: 'Capital preservation comes first.',
    watchOut: 'Low share price does not mean the stock is cheap.',
  },
  {
    key: 'clean',
    title: 'CLEAN (Qualitative)',
    tierClass: 'tag-safe',
    meaning: 'No major adverse governance, audit, or operational flags found in the scanned report.',
    howToRead: 'Supports higher trust in the headline financial numbers.',
    watchOut: 'Always verify the latest announcement after the report date.',
  },
  {
    key: 'red flag',
    title: 'RED FLAG',
    tierClass: 'tag-risk-high',
    meaning: 'Material concern spotted in filings (e.g., audit qualification, going concern, or major dispute).',
    howToRead: 'Read the quoted evidence inside the company detail page immediately.',
    watchOut: 'Do not rely on automated ratios alone when a red flag is active.',
  },

  // Weinstein Stages
  {
    key: 'stage 1',
    title: 'Stage 1 — Basing',
    tierClass: 'tag-stage-1',
    meaning: 'Sideways consolidation after a prior decline while selling pressure fades.',
    howToRead: 'Early accumulation zone; typically precedes a breakout into Stage 2 or a breakdown.',
    watchOut: 'Stocks can stay flat in Stage 1 for months—patience is key.',
  },
  {
    key: 'stage 2',
    title: 'Stage 2 — Uptrend',
    tierClass: 'tag-stage-2',
    meaning: 'Price is advancing above a rising long-term moving average with improving demand.',
    howToRead: 'The healthiest trend phase for both investors and momentum traders.',
    watchOut: 'Avoid chasing vertical spikes far above the 50-day or 200-day average.',
  },
  {
    key: 'stage 3',
    title: 'Stage 3 — Topping',
    tierClass: 'tag-stage-3',
    meaning: 'Uptrend is losing steam and moving sideways with heavier volatility.',
    howToRead: 'Smart money often distributes shares here—tighten stops or trim winners.',
    watchOut: 'Breakouts from Stage 3 fail more often than fresh Stage 2 bases.',
  },
  {
    key: 'stage 4',
    title: 'Stage 4 — Downtrend',
    tierClass: 'tag-stage-4',
    meaning: 'Price is falling below a declining long-term average.',
    howToRead: 'High risk of continued declines; generally best avoided for new buys.',
    watchOut: 'Oversold rallies inside Stage 4 often fade below overhead resistance.',
  },

  // Confidence & Verification
  {
    key: 'h',
    title: 'High Confidence (H)',
    tierClass: 'tag-conf-h',
    meaning: 'Strong filing completeness, fresh financial data, and reliable price history.',
    howToRead: 'Scores and ratios have the highest data coverage behind them.',
    watchOut: 'High data confidence measures data quality, not guaranteed returns.',
  },
  {
    key: 'm',
    title: 'Medium Confidence (M)',
    tierClass: 'tag-conf-m',
    meaning: 'Most core metrics are present, with minor gaps or older quarters.',
    howToRead: 'Useful for screening, but double-check any missing ratio cells.',
    watchOut: 'Check the latest interim report date before making a final decision.',
  },
  {
    key: 'l',
    title: 'Low Confidence (L)',
    tierClass: 'tag-conf-l',
    meaning: 'Limited filings, missing core ratios, or thin trading history.',
    howToRead: 'Treat automated scores cautiously and verify directly with CSE filings.',
    watchOut: 'A single missing quarter can heavily skew TTM ratios.',
  },
  {
    key: 'ai-verified',
    title: 'AI-Verified (5-Gate)',
    tierClass: 'tag-verified-ai',
    meaning: 'PDF numbers passed automated accounting identities and AI cross-checking.',
    howToRead: 'High extraction reliability for balance sheet and income totals.',
    watchOut: 'Restatements or notes in later filings can still revise historical lines.',
  },
  {
    key: 'derived bs',
    title: 'Derived Balance Sheet',
    tierClass: 'tag-derived',
    meaning: 'One balance sheet total was calculated from the accounting identity (Assets = Liabilities + Equity).',
    howToRead: 'Used only when the PDF omitted or OCR-dropped a single subtotal line.',
    watchOut: 'Verify against the official filing PDF if the ratio looks unusual.',
  },
  {
    key: 'fallback',
    title: 'Fallback Data',
    tierClass: 'tag-derived',
    meaning: 'Primary source was missing, so a secondary validated source filled the gap.',
    howToRead: 'Keeps the table usable without leaving silent blanks.',
    watchOut: 'Cross-check timing differences between primary and fallback dates.',
  },

  // Index & Playbooks
  {
    key: 'sl20',
    title: 'S&P SL20',
    tierClass: 'tag-prestige',
    meaning: 'Member of the Colombo Stock Exchange’s 20 largest and most liquid blue-chip stocks.',
    howToRead: 'Typically offers tighter spreads, deeper volume, and stronger institutional interest.',
    watchOut: 'Blue chips move steadily—always compare valuation against growth.',
  },
  {
    key: 's&p sl20',
    title: 'S&P SL20',
    tierClass: 'tag-prestige',
    meaning: 'Member of the Colombo Stock Exchange’s 20 largest and most liquid blue-chip stocks.',
    howToRead: 'Typically offers tighter spreads, deeper volume, and stronger institutional interest.',
    watchOut: 'Blue chips move steadily—always compare valuation against growth.',
  },
  {
    key: 'buffett',
    title: 'Buffett Moat',
    tierClass: 'tag-playbook',
    meaning: 'Matches quality-compounder traits: high ROE, manageable debt, and durable margins.',
    howToRead: 'Long-term holding style focused on business strength.',
    watchOut: 'Even great businesses disappoint if bought at extreme valuations.',
  },
  {
    key: 'garp',
    title: 'Lynch GARP',
    tierClass: 'tag-playbook',
    meaning: 'Growth At a Reasonable Price—earnings growth paired with a sensible P/E multiple.',
    howToRead: 'Balances upside growth with valuation discipline.',
    watchOut: 'One-off earnings spikes can make trailing P/E look artificially cheap.',
  },
  {
    key: 'minervini',
    title: 'Minervini Leader',
    tierClass: 'tag-playbook',
    meaning: 'Stage 2 market leader with strong relative strength and tight price structure.',
    howToRead: 'Momentum-growth playbook built for trend continuation.',
    watchOut: 'Leaders require tight risk management if the breakout loses volume.',
  },
  {
    key: 'dividend',
    title: 'Dividend Fortress',
    tierClass: 'tag-playbook',
    meaning: 'Attractive dividend yield backed by sustainable profits and lower balance-sheet risk.',
    howToRead: 'Income-oriented screen for steady cash returns.',
    watchOut: 'Always check whether dividends come from recurring earnings, not one-time sales.',
  },
  {
    key: 'div',
    title: 'Dividend Fortress',
    tierClass: 'tag-playbook',
    meaning: 'Attractive dividend yield backed by sustainable profits and lower balance-sheet risk.',
    howToRead: 'Income-oriented screen for steady cash returns.',
    watchOut: 'Always check whether dividends come from recurring earnings, not one-time sales.',
  },
  {
    key: 'turnaround',
    title: 'Turnaround',
    tierClass: 'tag-playbook',
    meaning: 'Previously beaten-down stock showing early signs of earnings or price stabilization.',
    howToRead: 'Higher potential upside paired with higher execution risk.',
    watchOut: 'Wait for two consecutive improving quarters before taking big positions.',
  },

  // Technical & Smart Money
  {
    key: 'gc',
    title: 'Golden Cross (GC)',
    tierClass: 'tag-tech-bull',
    meaning: 'Short-term moving average crossed above the long-term moving average (bullish trend shift).',
    howToRead: 'Often marks the start of sustained upward momentum.',
    watchOut: 'Lags fast moves and can whipsaw in sideways markets.',
  },
  {
    key: 'dc',
    title: 'Death Cross (DC)',
    tierClass: 'tag-tech-bear',
    meaning: 'Short-term moving average crossed below the long-term moving average (bearish shift).',
    howToRead: 'Signals weakening momentum and elevated downside pressure.',
    watchOut: 'Confirm with volume and overall market stage before acting.',
  },
  {
    key: 'bb_break',
    title: 'Bollinger Breakout',
    tierClass: 'tag-tech-bull',
    meaning: 'Price pushed outside its recent volatility band, showing a burst of momentum.',
    howToRead: 'Bullish when accompanied by high relative volume.',
    watchOut: 'Low-volume breakouts often snap back inside the band.',
  },
  {
    key: 'vcp',
    title: 'VCP (Volatility Contraction)',
    tierClass: 'tag-tech-bull',
    meaning: 'Price swings are tightening in a narrow range as selling pressure dries up.',
    howToRead: 'Classic launchpad setup before a directional breakout.',
    watchOut: 'Wait for the actual breakout above resistance on rising volume.',
  },
  {
    key: 'accum',
    title: 'Smart Money Accumulation',
    tierClass: 'tag-tech-bull',
    meaning: 'Up-days are showing stronger volume than down-days, suggesting steady buying.',
    howToRead: 'Institutional or informed buyers may be building positions quietly.',
    watchOut: 'A single block trade in a thin stock can skew volume ratios.',
  },
  {
    key: 'dist',
    title: 'Distribution',
    tierClass: 'tag-tech-bear',
    meaning: 'Down-days are seeing heavier volume than up-days, suggesting active selling.',
    howToRead: 'Supply is outweighing demand near current prices.',
    watchOut: 'Watch support levels closely for potential breakdowns.',
  },
  {
    key: 'rsi os',
    title: 'RSI Oversold',
    tierClass: 'tag-tech-bull',
    meaning: 'RSI dipped below 35, meaning selling pressure has been intense recently.',
    howToRead: 'Potential bounce zone when fundamentals remain healthy.',
    watchOut: 'Oversold stocks can stay oversold in strong Stage 4 downtrends.',
  },
  {
    key: 'os',
    title: 'RSI Oversold',
    tierClass: 'tag-tech-bull',
    meaning: 'RSI dipped below 35, meaning selling pressure has been intense recently.',
    howToRead: 'Potential bounce zone when fundamentals remain healthy.',
    watchOut: 'Oversold stocks can stay oversold in strong Stage 4 downtrends.',
  },
  {
    key: 'rsi ob',
    title: 'RSI Overbought',
    tierClass: 'tag-tech-bear',
    meaning: 'RSI pushed above 70 after rapid recent gains.',
    howToRead: 'Short-term pullback or sideways pause becomes more likely.',
    watchOut: 'Strong uptrends can stay overbought longer than expected.',
  },
  {
    key: 'ob',
    title: 'RSI Overbought',
    tierClass: 'tag-tech-bear',
    meaning: 'RSI pushed above 70 after rapid recent gains.',
    howToRead: 'Short-term pullback or sideways pause becomes more likely.',
    watchOut: 'Strong uptrends can stay overbought longer than expected.',
  },
  {
    key: 'vol spike',
    title: 'Volume Spike',
    tierClass: 'tag-tech-bull',
    meaning: 'Today’s trading volume is unusually high compared to its 20-day average.',
    howToRead: 'Indicates sudden interest, news, or institutional activity.',
    watchOut: 'Check whether the high volume happened on a green or red candle.',
  },
  {
    key: 'rs leaders',
    title: 'RS Leaders',
    tierClass: 'tag-tech-bull',
    meaning: 'Relative Strength >= 70: outperforming most other stocks on the CSE.',
    howToRead: 'Focuses your attention on stocks the market is already rewarding.',
    watchOut: 'Even market leaders pull back sharply during broad market corrections.',
  },
  {
    key: 'tail',
    title: 'Macro Tailwind',
    tierClass: 'tag-safe',
    meaning: 'Current interest-rate and macro regime tends to support this sector.',
    howToRead: 'Adds a helpful economic tailwind behind company-level execution.',
    watchOut: 'Company-specific debt or governance issues can still override macro tailwinds.',
  },
  {
    key: 'head',
    title: 'Macro Headwind',
    tierClass: 'tag-sell',
    meaning: 'Current macro conditions create extra pressure for this sector.',
    howToRead: 'Demands a larger margin of safety before buying.',
    watchOut: 'Top-tier leaders can still outperform even inside headwind sectors.',
  },
  {
    key: 'neut',
    title: 'Macro Neutral',
    tierClass: 'tag-neutral',
    meaning: 'Macro conditions are neither a strong tailwind nor a severe headwind.',
    howToRead: 'Company fundamentals and chart timing drive most of the edge here.',
    watchOut: 'Watch central-bank policy shifts that can flip sector regimes quickly.',
  },
  // Radar, Smart Filter, Status & Data Tags
  {
    key: 'all radar',
    title: 'All Radar',
    tierClass: 'tag-neutral',
    meaning: 'Shows the full CSE universe tracked in the screener without playbook filtering.',
    howToRead: 'Use this baseline view to compare scores, safety tiers, and trends side by side.',
    watchOut: 'Combine with liquidity and safety filters to focus on investable stocks.',
  },
  {
    key: 'top ranked',
    title: 'Top Ranked',
    tierClass: 'tag-strong-buy',
    meaning: 'Filters to the highest composite-scoring equities across quality, value, growth, and momentum.',
    howToRead: 'Great starting shortlist for deeper company research.',
    watchOut: 'Still review filing freshness and technical timing before entering.',
  },
  {
    key: 'strong value',
    title: 'Strong Value (MoS >= 10%)',
    tierClass: 'tag-buy',
    meaning: 'Stocks trading at least 10% below their estimated intrinsic fair value (Margin of Safety).',
    howToRead: 'Focuses on undervalued candidates with built-in valuation cushion.',
    watchOut: 'Verify why a stock is cheap—avoid falling-earnings value traps.',
  },
  {
    key: 'low debt',
    title: 'Low Debt',
    tierClass: 'tag-safe',
    meaning: 'Companies with conservative leverage and minimal interest-bearing borrowings.',
    howToRead: 'More resilient when interest rates rise or revenues soften.',
    watchOut: 'Check that missing debt lines are truly zero rather than unextracted.',
  },
  {
    key: 'high roe',
    title: 'High ROE (15%+)',
    tierClass: 'tag-conf-h',
    meaning: 'Return on Equity of 15% or higher, signaling efficient profit generation per rupee of equity.',
    howToRead: 'Often reflects durable competitive advantage or strong capital allocation.',
    watchOut: 'Very high debt can artificially inflate ROE—check Debt/Equity alongside it.',
  },
  {
    key: 'dividend focus',
    title: 'Dividend Focus',
    tierClass: 'tag-playbook',
    meaning: 'Filters for stocks with meaningful dividend yield relative to share price.',
    howToRead: 'Useful for income-focused portfolios seeking steady cash payouts.',
    watchOut: 'Confirm dividends are funded by recurring profits, not one-off asset sales.',
  },
  {
    key: 'banks',
    title: 'Banks',
    tierClass: 'tag-neutral',
    meaning: 'Filters strictly to licensed commercial and specialized banking counters.',
    howToRead: 'Banks are evaluated with sector-specific metrics (NII, ROE, P/B, impairment) rather than D/E.',
    watchOut: 'Interest-rate cycles and credit quality drive bank earnings sharply.',
  },
  {
    key: 'ranks',
    title: 'Ranks',
    tierClass: 'tag-neutral',
    meaning: 'Relative standing of stocks sorted by composite score, rating, or selected factor.',
    howToRead: 'Higher rank means stronger combined profile within the current filter.',
    watchOut: 'Small score gaps between adjacent ranks are rarely meaningful alone.',
  },
  {
    key: 'flagged / avoid',
    title: 'Flagged / Avoid',
    tierClass: 'tag-risk-high',
    meaning: 'Highlights stocks carrying elevated risk flags, weak ratings, or unfavorable trend structure.',
    howToRead: 'Use as a quick screen to inspect risks or trim weak holdings.',
    watchOut: 'Check the exact flag reason before deciding—some flags are temporary.',
  },
  {
    key: 'unusable report excluded',
    title: 'Unusable Report Excluded',
    tierClass: 'tag-derived',
    meaning: 'One or more PDF filings failed accounting/unit/period checks and were excluded from ratios.',
    howToRead: 'Prevents corrupted numbers from distorting P/E, ROE, or composite scores.',
    watchOut: 'Scores may rely on older verified reports until the flagged PDF is reviewed.',
  },
  {
    key: 'vmp',
    title: 'VMP',
    tierClass: 'tag-tech-bull',
    meaning: 'Volume / Momentum / Price alignment indicator highlighting active participation.',
    howToRead: 'Supports trend quality when volume confirms price movement.',
    watchOut: 'Treat cautiously on thin CSE counters where single block trades spike volume.',
  },
  {
    key: 'macro',
    title: 'Macro (CBSL Rates / Inflation)',
    tierClass: 'tag-neutral',
    meaning: 'Sector sensitivity to Sri Lanka macroeconomic regime (interest rates, inflation, FX).',
    howToRead: 'Shows whether the economic backdrop is a Tailwind, Neutral, or Headwind.',
    watchOut: 'Macro regimes shift gradually; strong stock fundamentals still matter most.',
  },
  {
    key: 'strong bullish',
    title: 'Strong Bullish',
    tierClass: 'tag-strong-buy',
    meaning: 'Multiple technical indicators align firmly upward across trend and momentum.',
    howToRead: 'Confirms strong upward price structure.',
    watchOut: 'Extended rallies can pull back sharply—avoid chasing vertical spikes.',
  },
  {
    key: 'bullish',
    title: 'Bullish',
    tierClass: 'tag-tech-bull',
    meaning: 'Chart trend and momentum indicators lean positive overall.',
    howToRead: 'Supportive technical backdrop for Stage 2 or accumulation setups.',
    watchOut: 'Watch support levels in case momentum cools off.',
  },
  {
    key: 'neutral',
    title: 'Neutral',
    tierClass: 'tag-neutral',
    meaning: 'Signals are balanced with no clear upward or downward edge.',
    howToRead: 'Sideways or transitional phase—wait for a clearer signal.',
    watchOut: 'Avoid overtrading during choppy neutral ranges.',
  },
  {
    key: 'bearish',
    title: 'Bearish',
    tierClass: 'tag-tech-bear',
    meaning: 'Chart trend and momentum indicators lean negative overall.',
    howToRead: 'Selling pressure is currently stronger than buying demand.',
    watchOut: 'Wait for stabilization before starting new positions.',
  },
  {
    key: 'strong bearish',
    title: 'Strong Bearish',
    tierClass: 'tag-strong-sell',
    meaning: 'Multiple technical indicators align firmly downward.',
    howToRead: 'Elevated downside risk—prioritize capital protection.',
    watchOut: 'Short-term bounces in strong downtrends frequently fail.',
  },
  {
    key: 'sl macro',
    title: 'SL Macro: Neutral / Mixed',
    tierClass: 'tag-neutral',
    meaning: 'Overall Sri Lanka macro regime combining CBSL policy rates, inflation, FX, and liquidity.',
    howToRead: 'A Neutral / Mixed reading means macro is neither strongly boosting nor crushing equities.',
    watchOut: 'Re-check macro shifts around CBSL policy meetings or sovereign/FX news.',
  },
  {
    key: 'all stocks',
    title: 'All Stocks',
    tierClass: 'tag-neutral',
    meaning: 'Displays every tracked ordinary equity without preset filtering.',
    howToRead: 'Use as a starting point before applying safety, value, or stage filters.',
    watchOut: 'Includes illiquid and flagged counters—review Confidence and Safety before acting.',
  },
  {
    key: 'safe buys',
    title: 'Safe Buys',
    tierClass: 'tag-safe',
    meaning: 'Preset combining Buy / Strong Buy ratings with Safe or conservative financial risk tiers.',
    howToRead: 'Highlights higher-quality ideas with stronger balance-sheet protection.',
    watchOut: 'Still check valuation margin and chart stage before sizing a position.',
  },
  {
    key: 'undervalued safe',
    title: 'Undervalued Safe',
    tierClass: 'tag-buy',
    meaning: 'Preset targeting Safe-tier companies trading at a discount to estimated intrinsic value.',
    howToRead: 'Blends downside protection with potential upside to fair value.',
    watchOut: 'Discounted stocks can remain cheap longer if catalysts are delayed.',
  },
  {
    key: 'high quality moats',
    title: 'High Quality Moats',
    tierClass: 'tag-playbook',
    meaning: 'Preset surfacing durable businesses with strong ROE, margins, and consistent profitability.',
    howToRead: 'Designed for long-term compounding watchlists.',
    watchOut: 'Quality alone does not protect against overpaying at peak multiples.',
  },
  {
    key: 'banks & finance',
    title: 'Banks & Finance',
    tierClass: 'tag-neutral',
    meaning: 'Filters to banks, diversified financials, and finance/leasing counters.',
    howToRead: 'Financials are scored using banking metrics (ROE, P/B, NIM, impairment) rather than D/E.',
    watchOut: 'Compare banks against sector peers, not manufacturing companies.',
  },
  {
    key: 'red flagged traps',
    title: 'Red Flagged Traps',
    tierClass: 'tag-risk-high',
    meaning: 'Preset isolating companies with serious fundamental, governance, or accounting red flags.',
    howToRead: 'Use strictly to inspect risks and avoid value traps.',
    watchOut: 'Low P/E or P/B ratios inside this bucket often mask structural distress.',
  },
  {
    key: 'net r:r',
    title: 'Net R:R (Risk : Reward)',
    tierClass: 'tag-tech-bull',
    meaning: 'Estimated upside vs downside ratio after deducting ~2.24% CSE round-trip brokerage fees.',
    howToRead: 'Above 1:2.0 suggests favorable trade payoff; below 1:1.2 offers weak edge.',
    watchOut: 'R:R depends on target and stop levels—always verify real chart support/resistance.',
  },
  // Disambiguated Contextual Tags (Tech vs Flow vs Macro)
  {
    key: 'tech: neutral',
    title: 'Tech: Neutral',
    tierClass: 'tag-neutral',
    meaning: 'Moving averages, RSI, and MACD are giving mixed signals with no strong chart trend.',
    howToRead: 'Price is typically moving sideways; wait for a clear breakout or breakdown.',
    watchOut: 'Do not confuse a neutral chart with neutral institutional volume flow.',
  },
  {
    key: 'tech: bullish',
    title: 'Tech: Bullish',
    tierClass: 'tag-tech-bull',
    meaning: 'Technical confluence (trend, RSI, MACD) leans upward.',
    howToRead: 'Supportive chart setup for Stage 2 continuation or pullback entries.',
    watchOut: 'Confirm volume supports the move on the next breakout bar.',
  },
  {
    key: 'tech: bearish',
    title: 'Tech: Bearish',
    tierClass: 'tag-tech-bear',
    meaning: 'Technical confluence (trend, RSI, MACD) leans downward.',
    howToRead: 'Caution warranted until price reclaims key moving averages.',
    watchOut: 'Short-term bounces in bearish trends often fade at resistance.',
  },
  {
    key: 'flow: accum',
    title: 'Flow: Accumulation (10D)',
    tierClass: 'tag-tech-bull',
    meaning: 'Over the past 10 trading days, volume was heavier on green (up) days than red days.',
    howToRead: 'Suggests quiet institutional or informed buying underneath the price.',
    watchOut: 'A single block trade in a thin CSE counter can skew 10-day flow.',
  },
  {
    key: 'flow: dist',
    title: 'Flow: Distribution (10D)',
    tierClass: 'tag-tech-bear',
    meaning: 'Over the past 10 trading days, volume was heavier on red (down) days than green days.',
    howToRead: 'Signals selling pressure may be capping rallies.',
    watchOut: 'Watch support levels closely before averaging down.',
  },
  {
    key: 'flow: neutral',
    title: 'Flow: Neutral (10D)',
    tierClass: 'tag-neutral',
    meaning: 'Up-day and down-day trading volumes were roughly balanced over the past 10 days.',
    howToRead: 'Neither strong institutional accumulation nor heavy distribution is detected.',
    watchOut: 'Wait for a volume expansion to confirm the next directional push.',
  },
  {
    key: 'macro: tail',
    title: 'Macro: Tailwind',
    tierClass: 'tag-safe',
    meaning: 'Current Sri Lanka macro regime (CBSL rates, inflation, FX) tends to favor this sector.',
    howToRead: 'Provides a supportive economic backdrop for company earnings.',
    watchOut: 'Weak company execution can still underperform in a tailwind sector.',
  },
  {
    key: 'macro: head',
    title: 'Macro: Headwind',
    tierClass: 'tag-sell',
    meaning: 'Current Sri Lanka macro regime puts extra pressure on this sector.',
    howToRead: 'Demand a wider margin of safety or stronger balance sheet.',
    watchOut: 'Industry leaders can still outperform even inside headwind sectors.',
  },
  {
    key: 'macro: neut',
    title: 'Macro: Neutral',
    tierClass: 'tag-neutral',
    meaning: 'Sri Lanka macro conditions are neither a strong tailwind nor a clear headwind here.',
    howToRead: 'Company fundamentals and chart timing drive most of the edge.',
    watchOut: 'Monitor CBSL policy shifts that can flip sector regimes.',
  },
];

const EXPLAINER_MAP = new Map<string, TagExplainerEntry>();
for (const entry of RAW_EXPLAINERS) {
  EXPLAINER_MAP.set(entry.key.toLowerCase(), entry);
}

function normalizeTagKey(raw: string): string {
  const s = raw
    .trim()
    .toLowerCase()
    .replace(/\(\s*\d+\s*\)/g, '')
    .replace(/[^\w\s&/+-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (s.includes('strong buy')) return 'strong buy';
  if (s.includes('strong sell')) return 'strong sell';
  if (s === 'buy') return 'buy';
  if (s === 'hold') return 'hold';
  if (s === 'sell') return 'sell';
  if (s.includes('buy now')) return 'buy now';
  if (s.includes('accumulation') || s === 'accum') return 'accum';
  if (s.includes('accumulate')) return 'accumulate';
  if (s.includes('wait')) return 'wait';
  if (s.includes('watchlist') || s.includes('watch')) return 'watch';
  if (s.includes('momentum')) return 'momentum';
  if (s.includes('avoid') || s.includes('exit')) return 'avoid';
  if (s.includes('trim')) return 'trim';
  if (s.includes('stage 1') || s === 'base' || s === 'basing') return 'stage 1';
  if (s.includes('stage 2') || s === 'markup' || s === 'advancing') return 'stage 2';
  if (s.includes('stage 3') || s === 'topping') return 'stage 3';
  if (s.includes('stage 4') || s === 'declining') return 'stage 4';
  if (s.includes('sl20')) return 'sl20';
  if (s.includes('buffett')) return 'buffett';
  if (s.includes('garp')) return 'garp';
  if (s.includes('minervini')) return 'minervini';
  if (s.includes('dividend') || s === 'div') return 'dividend';
  if (s.includes('turnaround')) return 'turnaround';
  if (s.includes('golden cross') || s === 'gc') return 'gc';
  if (s.includes('death cross') || s === 'dc') return 'dc';
  if (s.includes('bb_break') || s.includes('bollinger')) return 'bb_break';
  if (s.includes('vcp')) return 'vcp';
  if (s.includes('smart money accum')) return 'accum';
  if (s.includes('distribution') || s === 'dist') return 'dist';
  if (s.includes('rsi os') || s === 'os' || s.includes('oversold')) return 'rsi os';
  if (s.includes('rsi ob') || s === 'ob' || s.includes('overbought')) return 'rsi ob';
  if (s.includes('vol spike') || s.includes('volume spike')) return 'vol spike';
  if (s.includes('rs leader')) return 'rs leaders';
  if (s.includes('ai-verified')) return 'ai-verified';
  if (s.includes('derived bs')) return 'derived bs';
  if (s.includes('fallback')) return 'fallback';
  if (s.includes('high risk')) return 'high risk';
  if (s.includes('low risk')) return 'low risk';
  if (s.includes('red flag')) return 'red flag';
  if (s.includes('tailwind') || s === 'tail') return 'tail';
  if (s.includes('headwind') || s === 'head') return 'head';
  if (s.includes('all radar')) return 'all radar';
  if (s.includes('top ranked')) return 'top ranked';
  if (s.includes('strong value') || s.includes('mos')) return 'strong value';
  if (s.includes('low debt')) return 'low debt';
  if (s.includes('high roe')) return 'high roe';
  if (s.includes('dividend focus')) return 'dividend focus';
  if (s === 'banks' || s === 'bank') return 'banks';
  if (s === 'ranks' || s === 'rank') return 'ranks';
  if (s.includes('flagged')) return 'flagged / avoid';
  if (s.includes('unusable report')) return 'unusable report excluded';
  if (s === 'vmp') return 'vmp';
  if (s === 'tech: strong bullish') return 'strong bullish';
  if (s === 'tech: strong bearish') return 'strong bearish';
  if (s === 'tech: bullish') return 'tech: bullish';
  if (s === 'tech: bearish') return 'tech: bearish';
  if (s === 'tech: neutral') return 'tech: neutral';
  if (s.startsWith('flow: accum')) return 'flow: accum';
  if (s.startsWith('flow: dist')) return 'flow: dist';
  if (s.startsWith('flow: neut')) return 'flow: neutral';
  if (s === 'macro: tail' || s === 'macro: tailwind') return 'macro: tail';
  if (s === 'macro: head' || s === 'macro: headwind') return 'macro: head';
  if (s === 'macro: neut' || s === 'macro: neutral') return 'macro: neut';
  if (s.includes('sl macro')) return 'sl macro';
  if (s.includes('all stocks')) return 'all stocks';
  if (s.includes('safe buys')) return 'safe buys';
  if (s.includes('undervalued safe')) return 'undervalued safe';
  if (s.includes('high quality moats') || s.includes('moats')) return 'high quality moats';
  if (s.includes('banks & finance') || s.includes('banks and finance')) return 'banks & finance';
  if (s.includes('red flagged')) return 'red flagged traps';
  if (s.includes('net r:r') || s.includes('net rr')) return 'net r:r';
  if (s.includes('macro')) return 'macro';
  if (s.includes('strong bullish')) return 'strong bullish';
  if (s.includes('strong bearish')) return 'strong bearish';
  if (s.includes('bullish')) return 'bullish';
  if (s.includes('bearish')) return 'bearish';
  if (s.includes('neutral') || s === 'neut') return 'neutral';
  return s;
}

const STAGE3_EXPLAINERS: Record<string, TagExplainerEntry> = {
  inv: {
    key: 'inv',
    title: 'Investor Conviction (Inv)',
    tierClass: 'tag-safe',
    meaning: '0–100 long-term fundamental conviction score blending Quality, Valuation, Growth, Safety, MoS, and multi-year durability.',
    howToRead: '75+ signals strong long-term compounder quality; below 50 signals elevated risk or weak value.',
    watchOut: 'High Inv does not guarantee short-term breakout timing — pair with Trd and Stage.',
  },
  trd: {
    key: 'trd',
    title: 'Trader Setup (Trd)',
    tierClass: 'tag-action-momentum',
    meaning: '0–100 tactical entry timing score combining Weinstein Stage, RS vs ASPI, smart-money flow, Net R:R, liquidity, and VCP.',
    howToRead: '75+ means favorable chart structure and liquidity for active entry.',
    watchOut: 'A high Trd score on a weak fundamental stock is purely momentum — honor stop-losses.',
  },
  'crisis survivor': {
    key: 'crisis survivor',
    title: 'SL Crisis Survivor (2020–2023)',
    tierClass: 'tag-safe',
    meaning: 'Scored 80+/100 across Sri Lanka’s 2020–2023 macro crisis for profitability, cash/solvency, and controlled dilution.',
    howToRead: 'Shows proven resilience through severe inflation, FX shock, and high rates.',
    watchOut: 'Past crisis survival does not immunize against new sector-specific shocks.',
  },
  'dividend aristocrat': {
    key: 'dividend aristocrat',
    title: 'Dividend Aristocrat (5Y)',
    tierClass: 'tag-safe',
    meaning: 'Paid dividends in at least 4 of the last 5 years with sustainable payout (≤90%) and ≥1.0x cash/profit coverage.',
    howToRead: 'Signals consistent, cash-backed shareholder returns rather than a one-off payout.',
    watchOut: 'Always verify current-year dividend yield isn’t inflated by a special one-time distribution.',
  },
  'beneish risk': {
    key: 'beneish risk',
    title: 'Beneish M-Score Risk',
    tierClass: 'tag-action-avoid',
    meaning: '5-variable Beneish earnings-quality screen flagged elevated receivables/margin/accrual distortion vs prior year.',
    howToRead: 'Automatically caps rating and blocks Buy/Portfolio inclusion until reviewed.',
    watchOut: 'Cross-check audited notes — rapid legitimate expansion can occasionally trip ratios.',
  },
  'accrual divergence': {
    key: 'accrual divergence',
    title: 'Accrual / Cash Divergence',
    tierClass: 'tag-action-avoid',
    meaning: 'Reported Net Profit exceeded Operating Cash Flow significantly (TATA > 0.10), indicating paper-heavy earnings.',
    howToRead: 'Watch whether cash catches up next quarter before relying on headline P/E.',
    watchOut: 'Contractors and exporters can show temporary working-capital swings around year-end.',
  },
  'value trap': {
    key: 'value trap',
    title: 'Value Trap Risk',
    tierClass: 'tag-action-avoid',
    meaning: 'Stock looks optically cheap (high MoS or low P/E) while revenue, margins, or Stage/RS trend are deteriorating.',
    howToRead: 'Avoid catching falling knives solely because P/E looks low.',
    watchOut: 'Wait for earnings stabilization or a Stage 1→2 base reclaim.',
  },
  'q-deterioration': {
    key: 'q-deterioration',
    title: 'Quarterly Deterioration',
    tierClass: 'tag-action-avoid',
    meaning: 'Latest same-quarter YoY profit fell sharply (≤-30% with revenue dip, or two straight quarters ≤-20%).',
    howToRead: 'Blocks Strong Buy and BUY NOW until earnings stabilize.',
    watchOut: 'Check whether the dip was caused by a one-off base effect or lasting margin erosion.',
  },
  'heavy dilution': {
    key: 'heavy dilution',
    title: 'Heavy Share Dilution (>25% / 5Y)',
    tierClass: 'tag-action-avoid',
    meaning: 'Issued share count grew >25% over 5 years (excluding probable stock splits), diluting existing holders.',
    howToRead: 'Verify whether rights-issue capital actually earned high ROIIC.',
    watchOut: 'Serial equity dilution quietly erodes per-share compounding even when total profit grows.',
  },
  'stale >18m': {
    key: 'stale >18m',
    title: 'Severely Stale Filing (>18m)',
    tierClass: 'tag-action-avoid',
    meaning: 'Effective verified financial filing used for scoring is older than 18 months (or FY older than current year − 2).',
    howToRead: 'Confidence is capped at Low, Safety at Caution, Rating at Hold, and Target/R:R are blocked.',
    watchOut: 'Run Local Python Extract / AI Recovery once newer filings are downloaded.',
  },
  ke: {
    key: 'ke',
    title: 'Cost of Equity (Ke)',
    tierClass: 'tag-neutral',
    meaning: 'Hurdle rate required by equity investors using live CBSL risk-free rate + beta-shrunk Sri Lanka ERP.',
    howToRead: 'Higher Ke lowers justified valuations; stocks must earn ROE above Ke to create value.',
    watchOut: 'Bounded conservatively (13%–30%) to avoid extreme rate-cycle distortion.',
  },
  'just. p/b': {
    key: 'just. p/b',
    title: 'Bank Justified P/B',
    tierClass: 'tag-neutral',
    meaning: 'Gordon-growth justified Price-to-Book multiple computed from normalized 5Y ROE and live Cost of Equity (Ke).',
    howToRead: 'Blended 50/50 into bank, finance, and insurance Fair Value.',
    watchOut: 'Compare against current P/B — trading well below Just. P/B implies margin of safety.',
  },
  '5y cash conv': {
    key: '5y cash conv',
    title: '5Y Cash Conversion (CCR)',
    tierClass: 'tag-neutral',
    meaning: 'Cumulative 5-year Operating Cash Flow divided by cumulative 5-year Net Profit.',
    howToRead: '≥0.85x means profits consistently convert into real cash; <0.60x flags weak cash reality.',
    watchOut: 'Less meaningful for banks/finance companies where deposits/loans flow through OCF.',
  },
};

export function getTagExplainer(rawTag: string): TagExplainerEntry {
  const cleaned = (rawTag || '').trim() || 'Tag';
  const rawLow = cleaned.toLowerCase();
  if (STAGE3_EXPLAINERS[rawLow]) return STAGE3_EXPLAINERS[rawLow];
  const key = normalizeTagKey(cleaned);
  const found = STAGE3_EXPLAINERS[key] || EXPLAINER_MAP.get(key);
  if (found) return found;

  const pretty = cleaned.replace(/_/g, ' ').replace(/\s+/g, ' ');
  return {
    key,
    title: pretty,
    tierClass: 'tag-neutral',
    meaning: `Analytical label "${pretty}" highlighting a screening or company attribute.`,
    howToRead: 'Use it alongside Rating, Safety Tier, and the latest financial report date.',
    watchOut: 'Never base a buy or sell decision on a single tag alone.',
  };
}
