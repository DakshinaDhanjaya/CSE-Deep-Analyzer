import { useEffect, useState } from 'react';

export type ThemeMode = 'light' | 'dark';

const STORAGE_KEY = 'cse-theme';

export function getInitialTheme(): ThemeMode {
  if (typeof document !== 'undefined' && document.documentElement.classList.contains('dark')) {
    return 'dark';
  }
  return 'light';
}

export function applyTheme(mode: ThemeMode): void {
  const root = document.documentElement;
  if (mode === 'dark') {
    root.classList.add('dark');
  } else {
    root.classList.remove('dark');
  }
  root.style.colorScheme = mode;
  try {
    localStorage.setItem(STORAGE_KEY, mode);
  } catch {
  }
  window.dispatchEvent(new CustomEvent<ThemeMode>('cse-theme-change', { detail: mode }));
}

export function useTheme(): [ThemeMode, () => void] {
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);

  useEffect(() => {
    const onThemeChange = (e: Event) => {
      const detail = (e as CustomEvent<ThemeMode>).detail;
      if (detail === 'light' || detail === 'dark') {
        setTheme(detail);
      }
    };
    window.addEventListener('cse-theme-change', onThemeChange);
    return () => window.removeEventListener('cse-theme-change', onThemeChange);
  }, []);

  const toggle = () => {
    const next: ThemeMode = theme === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    try {
      localStorage.setItem('cse-color-mode', next);
    } catch {
      // ignore
    }
    setTheme(next);
  };

  return [theme, toggle];
}

export function getChartTheme(mode: ThemeMode) {
  const dark = mode === 'dark';
  return {
    grid: dark ? '#2D3748' : '#E5E7EB',
    axis: dark ? '#94A3B8' : '#6B7280',
    tooltipBg: dark ? '#18202A' : '#FFFFFF',
    tooltipBorder: dark ? '#334155' : '#E5E7EB',
    tooltipText: dark ? '#F1F5F9' : '#1F2937',
    linePrimary: dark ? '#CBD5E1' : '#1E293B',
    lineSecondary: dark ? '#94A3B8' : '#9CA3AF',
    radarFill: dark ? '#94A3B8' : '#334155',
    radarGrid: dark ? '#334155' : '#E5E7EB',
  };
}
