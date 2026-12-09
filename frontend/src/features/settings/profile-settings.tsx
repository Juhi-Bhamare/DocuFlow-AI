import { BadgeCheck, Mail, Smartphone } from 'lucide-react';
import { useState } from 'react';
import { Button, Card, Field } from '../../shared/ui/primitives';
import { useNotification } from '../../shared/ui/notifications';
import { AuthFeedback, CodeField, PasswordField } from '../auth/auth-layout';
import { secondsLeft, useAuthAction, useClock } from '../auth/use-auth-action';
import { field, verificationCode } from '../auth/validation';
import { settingsApi } from './settings-api';
import type { ContactKind, Profile } from './settings-api';
import { useEndSession, useSettingsResource } from './settings-hooks';
import { SettingsLoading } from './settings-ui';

export function ProfileSettings() {
  const server = useSettingsResource(settingsApi.profile);
  const [updated, setUpdated] = useState<Profile>();
  const profile = updated ?? server.data;
  const [contact, setContact] = useState<ContactKind>();
  const action = useAuthAction();
  const notify = useNotification();
  const wait = secondsLeft(action.limitedUntil, useClock());

  if (!profile)
    return <SettingsLoading error={server.error} retry={server.reload} label="Profile" />;

  return (
    <div className="settings-panels">
      <Card aria-labelledby="display-name-heading">
        <h2 id="display-name-heading">Display name</h2>
        <p>This name appears on your workspace dashboard.</p>
        <form
          className="settings-form"
          onSubmit={(event) => {
            event.preventDefault();
            const name = field(new FormData(event.currentTarget), 'full_name').trim();
            void action.run(async () => {
              if (!name) throw new Error('Enter a display name.');
              setUpdated(await settingsApi.rename(name));
              notify('Display name saved.');
            }, 'Enter a valid display name of up to 120 characters.');
          }}
        >
          <Field
            key={profile.full_name}
            label="Display name"
            name="full_name"
            required
            defaultValue={profile.full_name}
            maxLength={120}
            autoComplete="name"
          />
          <AuthFeedback error={action.error} wait={wait} />
          <Button variant="primary" type="submit" busy={action.busy} disabled={wait > 0}>
            Save display name
          </Button>
        </form>
      </Card>
      <Card aria-labelledby="contact-heading">
        <h2 id="contact-heading">Contact information</h2>
        <p>Use a verified email address and mobile number to keep access to your account.</p>
        <dl className="settings-contact-list">
          <div>
            <Mail size={19} aria-hidden="true" />
            <div>
              <dt>Email address</dt>
              <dd>{profile.email}</dd>
              <Verification verified={profile.email_verified} />
            </div>
            <Button onClick={() => setContact(contact === 'email' ? undefined : 'email')}>
              Change email
            </Button>
          </div>
          <div>
            <Smartphone size={19} aria-hidden="true" />
            <div>
              <dt>Mobile number</dt>
              <dd>{profile.phone_number ?? 'No number on file'}</dd>
              <Verification verified={profile.phone_verified} />
            </div>
            <Button onClick={() => setContact(contact === 'phone' ? undefined : 'phone')}>
              Change mobile
            </Button>
          </div>
        </dl>
        {contact && (
          <ContactChange key={contact} kind={contact} onCancel={() => setContact(undefined)} />
        )}
      </Card>
    </div>
  );
}

function Verification({ verified }: { verified: boolean }) {
  return (
    <span className={`badge ${verified ? 'badge--ok' : 'badge--warning'} settings-verification`}>
      {verified && <BadgeCheck size={13} aria-hidden="true" />}
      {verified ? 'Verified' : 'Unverified'}
    </span>
  );
}

function ContactChange({ kind, onCancel }: { kind: ContactKind; onCancel: () => void }) {
  const [challenge, setChallenge] = useState<{
    id: string;
    expiresAt: number;
    destination: string;
    resendAt: number;
  }>();
  const action = useAuthAction();
  const now = useClock();
  const endSession = useEndSession();
  const label = kind === 'email' ? 'email address' : 'mobile number';
  const wait = secondsLeft(action.limitedUntil, now);
  const resend = challenge ? secondsLeft(challenge.resendAt, now) : 0;
  const expiresIn = challenge ? secondsLeft(challenge.expiresAt, now) : 0;

  return (
    <div className="settings-subsection">
      <h3>Change {label}</h3>
      <p>
        Confirm your password and verify the new contact. You’ll be signed out of all sessions after
        verification.
      </p>
      <form
        className="settings-form"
        key={challenge?.id ?? kind}
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const data = new FormData(form);
          const submitter = (event.nativeEvent as SubmitEvent).submitter;
          const resent = submitter instanceof HTMLButtonElement && submitter.value === 'resend';
          const destination = challenge?.destination ?? field(data, 'destination').trim();
          const contact = { kind, destination, current_password: field(data, 'password') };
          if (!challenge || resent) {
            if (resent && resend > 0) return;
            void action.run(async () => {
              if (!contact.current_password) throw new Error('Enter your current password.');
              if (kind === 'phone' && !destination.startsWith('+'))
                throw new Error('Include the international country code.');
              const issued = await settingsApi.requestContact(contact);
              setChallenge({ ...issued, destination, resendAt: Date.now() + 60000 });
            }, `Could not send a code. Check your password and new ${label}.`);
          } else if (expiresIn > 0) {
            void action.run(async () => {
              const message = await settingsApi.verifyContact(
                contact,
                challenge.id,
                verificationCode(data),
              );
              endSession(message);
            }, 'Verification failed. Check the code and password or request a new code.');
          }
        }}
      >
        {challenge ? (
          <>
            <p>
              Code sent to {challenge.destination}.{' '}
              {expiresIn ? `Expires in ${expiresIn}s.` : 'The code has expired.'}
            </p>
            <CodeField />
          </>
        ) : (
          <Field
            label={kind === 'email' ? 'New email address' : 'New mobile number'}
            name="destination"
            type={kind === 'email' ? 'email' : 'tel'}
            autoComplete={kind === 'email' ? 'email' : 'tel'}
            hint={
              kind === 'phone' ? 'Include the international country code, such as +91.' : undefined
            }
            required
          />
        )}
        <PasswordField label="Current password" />
        <AuthFeedback error={action.error} wait={wait} />
        <div className="settings-actions">
          <Button
            variant="primary"
            type="submit"
            busy={action.busy}
            disabled={wait > 0 || (!!challenge && !expiresIn)}
          >
            {challenge ? 'Verify new contact' : 'Send verification code'}
          </Button>
          {challenge && (
            <Button
              type="submit"
              value="resend"
              formNoValidate
              disabled={action.busy || wait > 0 || resend > 0}
            >
              {resend ? `Resend in ${resend}s` : 'Resend code'}
            </Button>
          )}
          <Button disabled={action.busy} onClick={onCancel}>
            Cancel contact change
          </Button>
        </div>
      </form>
    </div>
  );
}
