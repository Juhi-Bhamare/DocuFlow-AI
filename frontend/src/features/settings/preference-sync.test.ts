import { expect, it, vi } from 'vitest';
import { sessionStore } from '../auth/session';
import type { SessionSnapshot } from '../auth/session';
import { setAccountTheme } from '../../shared/theme/preference';
import { settingsApi } from './settings-api';
import type { Preferences } from './settings-api';
import { savePreferences, syncPreferences } from './preference-sync';

vi.mock('../../shared/theme/preference', () => ({ setAccountTheme: vi.fn() }));

it('applies only the current account preferences and clears them on sign-out', async () => {
  let account = 'first';
  const session = vi.spyOn(sessionStore, 'getSnapshot').mockImplementation((): SessionSnapshot =>
    account
      ? {
          status: 'authenticated',
          session: {
            userId: account,
            expiresAt: '',
            accessExpiresAt: '',
            rememberMe: false,
          },
        }
      : { status: 'anonymous' },
  );
  let finishOld!: (preferences: Preferences) => void;
  const load = vi
    .spyOn(settingsApi, 'preferences')
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finishOld = resolve;
      }),
    )
    .mockResolvedValueOnce({ theme: 'light', answer_language: 'hi' });
  const save = vi
    .spyOn(settingsApi, 'savePreferences')
    .mockResolvedValue({ theme: 'dark', answer_language: 'mr' });
  try {
    syncPreferences();
    account = 'second';
    syncPreferences();
    await vi.waitFor(() => expect(setAccountTheme).toHaveBeenLastCalledWith('light'));
    finishOld({ theme: 'dark', answer_language: 'auto' });
    await Promise.resolve();
    expect(setAccountTheme).toHaveBeenLastCalledWith('light');
    await savePreferences({ theme: 'dark', answer_language: 'mr' });
    expect(setAccountTheme).toHaveBeenLastCalledWith('dark');
    account = '';
    syncPreferences();
    expect(setAccountTheme).toHaveBeenLastCalledWith(null);
  } finally {
    session.mockRestore();
    load.mockRestore();
    save.mockRestore();
  }
});
