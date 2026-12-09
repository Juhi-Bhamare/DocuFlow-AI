import { Laptop, RefreshCw } from 'lucide-react';
import { Button, Card } from '../../shared/ui/primitives';
import { Modal } from '../../shared/ui/overlays';
import { useNotification } from '../../shared/ui/notifications';
import { AuthFeedback, PasswordField } from '../auth/auth-layout';
import { secondsLeft, useAuthAction, useClock } from '../auth/use-auth-action';
import { field, passwordIssue } from '../auth/validation';
import { settingsApi } from './settings-api';
import type { ActiveSession } from './settings-api';
import { useEndSession, useSettingsResource } from './settings-hooks';
import { SettingsLoading } from './settings-ui';

const dates = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

export function SecuritySettings() {
  return (
    <div className="settings-panels">
      <PasswordChange />
      <Sessions />
    </div>
  );
}

function PasswordChange() {
  const action = useAuthAction();
  const wait = secondsLeft(action.limitedUntil, useClock());
  const endSession = useEndSession();
  return (
    <Card aria-labelledby="password-heading">
      <h2 id="password-heading">Change password</h2>
      <p>Changing your password signs you out of every active session.</p>
      <form
        className="settings-form"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const password = field(data, 'new_password');
          void action.run(async () => {
            const problem = passwordIssue(password, field(data, 'confirmation'));
            if (problem) throw new Error(problem);
            endSession(await settingsApi.changePassword(field(data, 'password'), password));
          }, 'Could not change the password. Check your current password and choose a different new password.');
        }}
      >
        <PasswordField label="Current password" />
        <PasswordField
          label="New password"
          name="new_password"
          isNew
          hint="Use 15 to 128 characters."
        />
        <PasswordField label="Confirm new password" name="confirmation" isNew />
        <AuthFeedback error={action.error} wait={wait} />
        <Button type="submit" variant="primary" busy={action.busy} disabled={wait > 0}>
          Change password
        </Button>
      </form>
    </Card>
  );
}

function Sessions() {
  const resource = useSettingsResource(settingsApi.sessions);
  const notify = useNotification();
  const endSession = useEndSession();

  async function revoke(selected?: ActiveSession) {
    const message = selected
      ? await settingsApi.revoke(selected.session_id)
      : await settingsApi.revokeOthers();
    if (selected?.is_current) {
      endSession(message);
      return;
    }
    notify(message);
    resource.reload();
  }

  return (
    <Card aria-labelledby="sessions-heading">
      <div className="settings-section-heading">
        <div>
          <h2 id="sessions-heading">Active sessions</h2>
          <p>Review and revoke sessions signed in to your account.</p>
        </div>
        <Button variant="ghost" aria-label="Refresh sessions" onClick={resource.reload}>
          <RefreshCw size={17} aria-hidden="true" />
        </Button>
      </div>
      {!resource.data ? (
        <SettingsLoading error={resource.error} retry={resource.reload} label="Sessions" />
      ) : (
        <>
          {!resource.data.length && <p>No active sessions were returned.</p>}
          <ul className="settings-session-list">
            {resource.data.map((item) => (
              <li key={item.session_id}>
                <Laptop size={22} aria-hidden="true" />
                <div>
                  <strong>{item.is_current ? 'Current session' : 'Signed-in session'}</strong>
                  <p>
                    Started{' '}
                    <time dateTime={item.created_at}>
                      {dates.format(new Date(item.created_at))}
                    </time>
                  </p>
                  <p>
                    Expires{' '}
                    <time dateTime={item.expires_at}>
                      {dates.format(new Date(item.expires_at))}
                    </time>
                    {item.remember_me ? ' · Remembered' : ''}
                  </p>
                </div>
                <SessionConfirmation
                  label={item.is_current ? 'Sign out here' : 'Revoke session'}
                  description={
                    item.is_current
                      ? 'This signs out the browser you’re using.'
                      : 'This ends the selected session. The device must sign in again.'
                  }
                  onConfirm={() => revoke(item)}
                />
              </li>
            ))}
          </ul>
          <SessionConfirmation
            label="Sign out of all other sessions"
            disabled={!resource.data.some((item) => !item.is_current)}
            description="All other active sessions will be revoked. This browser will stay signed in."
            onConfirm={() => revoke()}
          />
        </>
      )}
    </Card>
  );
}

function SessionConfirmation({
  label,
  description,
  onConfirm,
  disabled,
}: {
  label: string;
  description: string;
  onConfirm: () => Promise<void>;
  disabled?: boolean;
}) {
  const action = useAuthAction();
  const wait = secondsLeft(action.limitedUntil, useClock());
  return (
    <Modal
      title={label}
      description={description}
      trigger={
        <Button disabled={disabled} onClick={action.clearError}>
          {label}
        </Button>
      }
    >
      <div className="settings-form">
        <AuthFeedback error={action.error} wait={wait} />
        <Button busy={action.busy} disabled={wait > 0} onClick={() => void action.run(onConfirm)}>
          Confirm sign out
        </Button>
      </div>
    </Modal>
  );
}
