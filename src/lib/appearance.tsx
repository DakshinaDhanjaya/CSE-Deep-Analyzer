import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

export type UiTheme = 'pro' | 'classic';
export type ColorMode = 'system' | 'light' | 'dark';
export type ResolvedColorMode = 'light' | 'dark';

export const UI_THEME_KEY = 'cse-ui-theme';
export const COLOR_MODE_KEY = 'cse-color-mode';
export const LEGACY_THEME_KEY = 'cse-theme';
export const LIQUID_GLASS_KEY = 'cse_liquid_glass';

interface AppearanceContextValue {
  uiTheme: UiTheme;
  setUiTheme: (theme: UiTheme) => void;
  colorMode: ColorMode;
  setColorMode: (mode: ColorMode) => void;
  resolvedColorMode: ResolvedColorMode;
  toggleColorMode: () => void;
  liquidGlass: boolean;
  setLiquidGlass: (enabled: boolean) => void;
  toggleLiquidGlass: () => void;
}

const AppearanceContext = createContext<AppearanceContextValue | null>(null);

function readInitialUiTheme(): UiTheme {
  try {
    return window.localStorage.getItem(UI_THEME_KEY) === 'classic' ? 'classic' : 'pro';
  } catch {
    return 'pro';
  }
}

function readInitialColorMode(): ColorMode {
  try {
    const saved = window.localStorage.getItem(COLOR_MODE_KEY);
    if (saved === 'system' || saved === 'light' || saved === 'dark') return saved;
    const legacy = window.localStorage.getItem(LEGACY_THEME_KEY);
    if (legacy === 'light' || legacy === 'dark') return legacy;
  } catch {
    // ignore storage errors
  }
  return 'system';
}

function readInitialLiquidGlass(): boolean {
  try {
    return window.localStorage.getItem(LIQUID_GLASS_KEY) === 'true';
  } catch {
    return false;
  }
}

function readOsPrefersDark(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return true;
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function getThemeColorMeta(uiTheme: UiTheme, resolved: ResolvedColorMode): string {
  if (uiTheme === 'classic') return resolved === 'dark' ? '#0B0F19' : '#F8FAFC';
  return resolved === 'dark' ? '#06070A' : '#F2F2F7';
}

export function AppearanceProvider({ children }: { children: React.ReactNode }) {
  const [uiTheme, setUiThemeState] = useState<UiTheme>(readInitialUiTheme);
  const [colorMode, setColorModeState] = useState<ColorMode>(readInitialColorMode);
  const [liquidGlass, setLiquidGlassState] = useState<boolean>(readInitialLiquidGlass);
  const [osDark, setOsDark] = useState<boolean>(readOsPrefersDark);

  const resolvedColorMode: ResolvedColorMode =
    colorMode === 'dark' ? 'dark' : colorMode === 'light' ? 'light' : osDark ? 'dark' : 'light';

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = (e: MediaQueryListEvent) => setOsDark(e.matches);
    setOsDark(mql.matches);
    mql.addEventListener('change', onChange);
    return () => mql.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    const isDark = resolvedColorMode === 'dark';
    root.dataset.uiTheme = uiTheme;
    root.classList.toggle('dark', isDark);
    root.style.colorScheme = resolvedColorMode;
    root.classList.toggle('liquid-glass', liquidGlass);
    root.setAttribute('data-glass', liquidGlass ? 'on' : 'off');

    const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', getThemeColorMeta(uiTheme, resolvedColorMode));
    }

    // Keep legacy `cse-theme-change` listeners (charts, theme hooks) in sync
    window.dispatchEvent(new CustomEvent<ResolvedColorMode>('cse-theme-change', { detail: resolvedColorMode }));
  }, [uiTheme, resolvedColorMode, liquidGlass]);

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === UI_THEME_KEY) {
        setUiThemeState(e.newValue === 'classic' ? 'classic' : 'pro');
      } else if (e.key === COLOR_MODE_KEY) {
        const next = e.newValue;
        setColorModeState(next === 'light' || next === 'dark' || next === 'system' ? next : 'system');
      } else if (e.key === LIQUID_GLASS_KEY) {
        setLiquidGlassState(e.newValue === 'true');
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  const setUiTheme = useCallback((theme: UiTheme) => {
    setUiThemeState(theme);
    try {
      window.localStorage.setItem(UI_THEME_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, []);

  const setColorMode = useCallback((mode: ColorMode) => {
    setColorModeState(mode);
    try {
      window.localStorage.setItem(COLOR_MODE_KEY, mode);
      if (mode === 'light' || mode === 'dark') {
        window.localStorage.setItem(LEGACY_THEME_KEY, mode);
      } else {
        window.localStorage.removeItem(LEGACY_THEME_KEY);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  const toggleColorMode = useCallback(() => {
    setColorMode(resolvedColorMode === 'dark' ? 'light' : 'dark');
  }, [resolvedColorMode, setColorMode]);

  const setLiquidGlass = useCallback((enabled: boolean) => {
    setLiquidGlassState(enabled);
    try {
      window.localStorage.setItem(LIQUID_GLASS_KEY, String(enabled));
    } catch {
      // ignore storage errors
    }
  }, []);

  const toggleLiquidGlass = useCallback(() => {
    setLiquidGlassState((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(LIQUID_GLASS_KEY, String(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const value = useMemo<AppearanceContextValue>(
    () => ({
      uiTheme,
      setUiTheme,
      colorMode,
      setColorMode,
      resolvedColorMode,
      toggleColorMode,
      liquidGlass,
      setLiquidGlass,
      toggleLiquidGlass,
    }),
    [
      uiTheme,
      setUiTheme,
      colorMode,
      setColorMode,
      resolvedColorMode,
      toggleColorMode,
      liquidGlass,
      setLiquidGlass,
      toggleLiquidGlass,
    ],
  );

  return <AppearanceContext.Provider value={value}>{children}</AppearanceContext.Provider>;
}

export function useAppearance(): AppearanceContextValue {
  const ctx = useContext(AppearanceContext);
  if (!ctx) throw new Error('useAppearance must be used inside AppearanceProvider');
  return ctx;
}
