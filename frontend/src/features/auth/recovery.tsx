import { useState } from 'react';
import { Link } from 'react-router';
import { Button, Field } from '../../shared/ui/primitives';
import { authApi } from './auth-api';
import { AuthFeedback, AuthLayout, CodeField, PasswordField } from './auth-layout';
import { sessionStore } from './session';
import { secondsLeft, useAuthAction, useClock } from './use-auth-action';
import { field, passwordIssue, verificationCode } from './validation';

export function Recovery() {
  const [stage, setStage] = useState<'request' | 'verify' | 'reset' | 'done'>('request');
  const [email, setEmail] = useState('');
  const [credential, setCredential] = useState<{ token: string; expiresAt: number }>();
  const [cooldown, setCooldown] = useState(0);
  const action = useAuthAction();
  const now = useClock();
  const limited = secondsLeft(action.limitedUntil, now);
  const resend = secondsLeft(cooldown, now);
  const title = {
    request: 'Forgot password?',
    verify: 'Enter your recovery code',
    reset: 'Reset your password',
    done: 'Password updated',
  }[stage];
  const description = {
    request: 'Enter the email address you use to sign in.',
    verify:
      'If an eligible account exists, a password recovery code will be sent. Use the most recent code.',
    reset: 'Choose a new password for your DocuFlow AI account.',
    done: 'Sign in with your new password. Previous sessions have been revoked.',
  }[stage];

  function request(address: string) {
    void action.run(async () => {
      await authApi.requestRecovery(address);
      setEmail(address);
      setCooldown(Date.now() + 60000);
      setStage('verify');
    }, 'Could not request a code. Check your email address and try again.');
  }

  return (
    <AuthLayout
      title={title}
      description={description}
      footer={<Link to="/sign-in">Back to sign in</Link>}
    >
      {stage === 'request' && (
        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault();
            request(field(new FormData(event.currentTarget), 'email').trim());
          }}
        >
          <Field label="Email address" name="email" type="email" autoComplete="email" required />
          <AuthFeedback error={action.error} wait={limited} />
          <Button variant="primary" type="submit" busy={action.busy} disabled={limited > 0}>
            Send recovery code
          </Button>
        </form>
      )}
      {stage === 'verify' && (
        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            void action.run(async () => {
              setCredential(await authApi.verifyRecovery(email, verificationCode(data)));
              setEmail('');
              setStage('reset');
            }, 'That code is invalid or expired. Check the code or request a new one.');
          }}
        >
          <CodeField />
          <AuthFeedback error={action.error} wait={limited} />
          <Button variant="primary" type="submit" busy={action.busy} disabled={limited > 0}>
            Verify recovery code
          </Button>
          <Button
            disabled={!!Math.max(resend, limited) || action.busy}
            onClick={() => request(email)}
          >
            {resend ? `Resend in ${resend}s` : 'Resend recovery code'}
          </Button>
          <Button
            variant="ghost"
            disabled={action.busy}
            onClick={() => {
              setEmail('');
              action.clearError();
              setStage('request');
            }}
          >
            Use a different email
          </Button>
        </form>
      )}
      {stage === 'reset' && credential && (
        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (Date.now() >= credential.expiresAt) return;
            const data = new FormData(event.currentTarget);
            const password = field(data, 'password');
            void action.run(async () => {
              const issue = passwordIssue(password, field(data, 'confirm'));
              if (issue) throw new Error(issue);
              await authApi.resetPassword(credential.token, password);
              sessionStore.clear();
              setCredential(undefined);
              setStage('done');
            }, 'Could not reset the password. Check the password or request a new recovery code.');
          }}
        >
          {now < credential.expiresAt ? (
            <>
              <p className="auth-note">
                Reset expires in {secondsLeft(credential.expiresAt, now)}s.
              </p>
              <PasswordField label="New password" isNew hint="Use 15 to 128 characters." />
              <PasswordField label="Confirm password" name="confirm" isNew />
              <AuthFeedback error={action.error} wait={limited} />
              <Button variant="primary" type="submit" busy={action.busy} disabled={limited > 0}>
                Reset password
              </Button>
            </>
          ) : (
            <>
              <p role="alert" className="auth-error">
                This reset has expired.
              </p>
              <Button
                onClick={() => {
                  setCredential(undefined);
                  action.clearError();
                  setStage('request');
                }}
              >
                Request another code
              </Button>
            </>
          )}
        </form>
      )}
    </AuthLayout>
  );
}
