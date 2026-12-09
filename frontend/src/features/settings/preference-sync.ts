import { useEffect, useSyncExternalStore } from 'react';
import { ApiError } from '../../shared/api/client';
import { setAccountTheme } from '../../shared/theme/preference';
import { sessionStore } from '../auth/session';
import { settingsApi } from './settings-api';
import type { Preferences } from './settings-api';

type PreferenceState = {
  owner: string | null;
  data?: Preferences;
  error?: string;
  saving?: boolean;
};
let state: PreferenceState = { owner: null };
let request: AbortController | undefined;
let generation = 0;
const listeners = new Set<() => void>();

function publish(next: PreferenceState) {
  state = next;
  listeners.forEach((listener) => listener());
}

function currentOwner() {
  const session = sessionStore.getSnapshot();
  return session.status === 'authenticated' ? session.session.userId : null;
}

export function syncPreferences() {
  const owner = currentOwner();
  if (state.owner === owner && state.saving) return;
  const version = ++generation;
  request?.abort();
  if (state.owner !== owner) {
    setAccountTheme(null);
    publish({ owner });
  }
  if (!owner) return;
  const controller = new AbortController();
  request = controller;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
  void settingsApi.preferences(signal).then(
    (data) => {
      if (version !== generation || currentOwner() !== owner) return;
      setAccountTheme(data.theme);
      publish({ owner, data });
    },
    () => {
      if (version === generation && currentOwner() === owner) {
        publish({ ...state, error: 'Could not load account preferences.' });
      }
    },
  );
}

export async function savePreferences(preferences: Preferences) {
  const owner = currentOwner();
  if (!owner || state.owner !== owner || !state.data || state.saving) {
    throw new ApiError(
      'Preferences are unavailable. Reload them and try again.',
      0,
      'preferences_unavailable',
    );
  }
  const version = ++generation;
  request?.abort();
  publish({ ...state, saving: true });
  try {
    const data = await settingsApi.savePreferences(preferences);
    if (version === generation && currentOwner() === owner) {
      setAccountTheme(data.theme);
      publish({ owner, data });
    }
  } finally {
    if (version === generation && state.saving) publish({ owner, data: state.data });
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useAccountPreferences() {
  return useSyncExternalStore(subscribe, () => state);
}

export function usePreferenceSync() {
  useEffect(() => {
    syncPreferences();
    return sessionStore.subscribe(syncPreferences);
  }, []);
}
