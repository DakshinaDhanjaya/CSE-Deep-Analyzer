/**
 * TradingView symbol resolution & study presets for CSE tickers.
 * Mirrors local desktop app logic in src/components/TradingViewTechnicalChart.tsx.
 */

export type TvStudyPreset = 'core' | 'trend' | 'momentum' | 'volatility' | 'clean';

export function resolveTradingViewSymbol(symbol: string, tvTicker?: string | null): string {
  const explicit = (tvTicker || '').trim().toUpperCase();
  if (explicit) return explicit;
  const clean = (symbol || '').trim().toUpperCase();
  if (!clean) return '';
  if (clean.includes(':')) return clean;
  return `CSELK:${clean}`;
}

export function getTradingViewExternalUrl(symbol: string, tvTicker?: string | null): string {
  const tvSym = resolveTradingViewSymbol(symbol, tvTicker);
  return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;
}

export function buildTvStudies(preset: TvStudyPreset): {
  studies: string[];
  overrides: Record<string, unknown>;
} {
  switch (preset) {
    case 'trend':
      return {
        studies: [
          'MASimple@tv-basicstudies',
          'MAExp@tv-basicstudies',
          'ADX@tv-basicstudies',
          'Volume@tv-basicstudies',
        ],
        overrides: {
          'moving average exponential.length': 21,
          'moving average.length': 50,
        },
      };
    case 'momentum':
      return {
        studies: ['RSI@tv-basicstudies', 'MACD@tv-basicstudies', 'Stochastic@tv-basicstudies'],
        overrides: {},
      };
    case 'volatility':
      return {
        studies: ['BB@tv-basicstudies', 'ATR@tv-basicstudies', 'MAExp@tv-basicstudies'],
        overrides: {},
      };
    case 'clean':
      return {
        studies: [],
        overrides: {},
      };
    case 'core':
    default:
      return {
        studies: [
          'MAExp@tv-basicstudies',
          'BB@tv-basicstudies',
          'RSI@tv-basicstudies',
          'MACD@tv-basicstudies',
        ],
        overrides: {
          'moving average exponential.length': 21,
        },
      };
  }
}
