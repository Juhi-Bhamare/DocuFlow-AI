import { Button, Card } from '../../shared/ui/primitives';
import { ThemeMenu } from '../../shared/theme/theme-menu';
import { useNotification } from '../../shared/ui/notifications';
import { AuthFeedback } from '../auth/auth-layout';
import { secondsLeft, useAuthAction, useClock } from '../auth/use-auth-action';
import { field } from '../auth/validation';
import { decodePreferences, answerLanguages } from './settings-api';
import { savePreferences, syncPreferences, useAccountPreferences } from './preference-sync';
import { SettingsLoading } from './settings-ui';

export function AccountThemeMenu() {
  const preferences = useAccountPreferences();
  const notify = useNotification();
  return (
    <ThemeMenu
      disabled={!preferences.data || preferences.saving}
      onChange={(theme) => {
        if (!preferences.data) return;
        void savePreferences({ ...preferences.data, theme }).catch(() =>
          notify('Could not save your theme. Try again in Settings.'),
        );
      }}
    />
  );
}

export function PreferenceSettings() {
  const preferences = useAccountPreferences();
  const action = useAuthAction();
  const notify = useNotification();
  const wait = secondsLeft(action.limitedUntil, useClock());
  if (!preferences.data) {
    return (
      <SettingsLoading error={!!preferences.error} label="Preferences" retry={syncPreferences} />
    );
  }

  return (
    <Card aria-labelledby="preferences-heading">
      <h2 id="preferences-heading">Appearance and answer language</h2>
      <p>These preferences follow your account across sessions.</p>
      <form
        className="settings-form"
        key={`${preferences.data.theme}:${preferences.data.answer_language}`}
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void action.run(async () => {
            await savePreferences(
              decodePreferences({
                theme: field(data, 'theme'),
                answer_language: field(data, 'answer_language'),
              }),
            );
            notify('Preferences saved.');
          });
        }}
      >
        <label className="settings-select">
          Theme
          <select name="theme" defaultValue={preferences.data.theme}>
            <option value="system">System</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        </label>
        <label className="settings-select">
          AI answer language
          <select
            name="answer_language"
            defaultValue={preferences.data.answer_language}
            aria-describedby="answer-language-help"
          >
            {Object.entries(answerLanguages).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <p id="answer-language-help">
          This controls the language requested for AI answers. The interface is displayed in
          English.
        </p>
        {preferences.error && (
          <p role="alert">
            {preferences.error} <Button onClick={syncPreferences}>Reload preferences</Button>
          </p>
        )}
        <AuthFeedback error={action.error} wait={wait} />
        <Button
          type="submit"
          variant="primary"
          busy={action.busy}
          disabled={wait > 0 || preferences.saving}
        >
          Save preferences
        </Button>
      </form>
    </Card>
  );
}
