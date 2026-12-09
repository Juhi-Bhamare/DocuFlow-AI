import { useSyncExternalStore } from 'react';

export type Theme = 'system' | 'light' | 'dark';
const key = 'docuflow-theme';
const media = window.matchMedia('(prefers-color-scheme: dark)');
const listeners = new Set<() => void>();

function readTheme(): Theme {
  try {
    const value = window.localStorage.getItem(key);
    if (value === 'light' || value === 'dark') return value;
  } catch {
    // Storage can be disabled. Theme selection still works for this page.
  }
  return 'system';
}

let current = readTheme();

function applyTheme() {
  document.documentElement.dataset.theme =
    current === 'system' ? (media.matches ? 'dark' : 'light') : current;
}

applyTheme();
media.addEventListener('change', applyTheme);
window.addEventListener('storage', (event) => {
  if (event.key === key || event.key === null) {
    current = readTheme();
    applyTheme();
    listeners.forEach((listener) => listener());
  }
});

export function setTheme(next: Theme) {
  current = next;
  try {
    window.localStorage.setItem(key, next);
  } catch {
    // The in-memory preference is already updated.
  }
  applyTheme();
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useTheme() {
  return useSyncExternalStore(subscribe, () => current);
}
