import { useState } from 'react';
import { Link } from 'react-router';
import { Button, Field } from '../../shared/ui/primitives';
import { authApi } from './auth-api';
import type { Challenge, Channel } from './auth-api';
import { AuthFeedback, AuthLayout, CodeField, PasswordField } from './auth-layout';
import { secondsLeft, useAuthAction, useClock } from './use-auth-action';
import { field, passwordIssue, verificationCode } from './validation';

type Step = 'identity' | Channel | 'password' | 'complete';
const steps = ['Details', 'Email', 'Mobile', 'Password'];

export function Registration() {
  const [step, setStep] = useState<Step>('identity');
  const [registration, setRegistration] = useState<{ token: string; expiresAt: number }>();
  const [identity, setIdentity] = useState({ email: '', phone: '' });
  const [challenge, setChallenge] = useState<Challenge>();
  const [cooldown, setCooldown] = useState(0);
  const [attempts, setAttempts] = useState<number>();
  const action = useAuthAction();
  const now = useClock();
  const limited = secondsLeft(action.limitedUntil, now);
  const expired = !!registration && now >= registration.expiresAt;
  const activeStep = ['identity', 'email', 'sms', 'password'].indexOf(step);

  function restart() {
    action.clearError();
    setRegistration(undefined);
    setChallenge(undefined);
    setIdentity({ email: '', phone: '' });
    setAttempts(undefined);
    setCooldown(0);
    setStep('identity');
  }

  if (step === 'complete')
    return (
      <AuthLayout title="Account created" description="Your email and mobile number are verified.">
        <Link className="button button--primary auth-link-button" to="/sign-in">
          Continue to sign in
        </Link>
      </AuthLayout>
    );

  const title =
    step === 'identity'
      ? 'Create an account'
      : step === 'email'
        ? 'Verify your email'
        : step === 'sms'
          ? 'Verify your mobile number'
          : 'Set your password';
  const description =
    step === 'identity'
      ? 'Enter your details to start verification.'
      : step === 'email'
        ? `Verify ${identity.email} with a six-digit code.`
        : step === 'sms'
          ? `Verify ${identity.phone} with a six-digit SMS code.`
          : 'Choose a password for your workspace.';

  return (
    <AuthLayout
      title={title}
      description={description}
      footer={
        <>
          Already registered? <Link to="/sign-in">Sign in</Link>
        </>
      }
    >
      <ol className="auth-steps" aria-label="Registration progress">
        {steps.map((label, index) => (
          <li
            key={label}
            aria-current={index === activeStep ? 'step' : undefined}
            data-completed={index < activeStep}
          >
            {label}
          </li>
        ))}
      </ol>
      {expired ? (
        <div className="auth-form">
          <p role="alert" className="auth-error">
            This registration has expired.
          </p>
          <Button onClick={restart}>Start again</Button>
        </div>
      ) : step === 'identity' ? (
        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const email = field(data, 'email').trim();
            const phone = field(data, 'phone').trim();
            void action.run(async () => {
              const result = await authApi.register({
                full_name: field(data, 'fullName').trim(),
                email,
                phone_number: phone,
              });
              setRegistration(result);
              setIdentity({ email, phone });
              setStep('email');
            });
          }}
        >
          <Field label="Full name" name="fullName" autoComplete="name" required maxLength={512} />
          <Field label="Email address" name="email" type="email" autoComplete="email" required />
          <Field
            label="Mobile number"
            name="phone"
            type="tel"
            autoComplete="tel"
            required
            maxLength={64}
            hint="Include your country code, such as +91."
          />
          <AuthFeedback error={action.error} wait={limited} />
          <Button variant="primary" type="submit" busy={action.busy} disabled={limited > 0}>
            Continue
          </Button>
        </form>
      ) : step === 'password' && registration ? (
        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const password = field(data, 'password');
            void action.run(async () => {
              const issue = passwordIssue(password, field(data, 'confirm'));
              if (issue) throw new Error(issue);
              await authApi.completeRegistration(registration.token, password);
              setRegistration(undefined);
              setIdentity({ email: '', phone: '' });
              setStep('complete');
            });
          }}
        >
          <PasswordField isNew hint="Use 15 to 128 characters." />
          <PasswordField isNew label="Confirm password" name="confirm" />
          <AuthFeedback error={action.error} wait={limited} />
          <Button variant="primary" type="submit" busy={action.busy} disabled={limited > 0}>
            Create account
          </Button>
        </form>
      ) : (
        registration &&
        (step === 'email' || step === 'sms') && (
          <form
            className="auth-form"
            key={challenge?.id ?? step}
            onSubmit={(event) => {
              event.preventDefault();
              if (!challenge || now >= challenge.expiresAt || attempts === 0) return;
              const data = new FormData(event.currentTarget);
              void action.run(async () => {
                const result = await authApi.verifyRegistrationCode(
                  registration.token,
                  step,
                  challenge.id,
                  verificationCode(data),
                );
                if (!result.verified) {
                  setAttempts(result.remaining);
                  throw new Error(
                    result.remaining
                      ? `That code did not match. Attempts left: ${result.remaining}.`
                      : 'No attempts left. Request a new code.',
                  );
                }
                setChallenge(undefined);
                setAttempts(undefined);
                setCooldown(0);
                setStep(step === 'email' ? 'sms' : 'password');
              });
            }}
          >
            {challenge && (
              <>
                <CodeField />
                <p className="auth-note">
                  {now >= challenge.expiresAt
                    ? 'Code expired. Request a new one.'
                    : `Code expires in ${secondsLeft(challenge.expiresAt, now)}s.`}
                </p>
                <Button
                  variant="primary"
                  type="submit"
                  busy={action.busy}
                  disabled={limited > 0 || now >= challenge.expiresAt || attempts === 0}
                >
                  Verify code
                </Button>
              </>
            )}
            <Button
              type="button"
              variant={challenge ? 'secondary' : 'primary'}
              disabled={Math.max(limited, secondsLeft(cooldown, now)) > 0 || action.busy}
              onClick={() => {
                void action.run(async () => {
                  setChallenge(await authApi.sendRegistrationCode(registration.token, step));
                  setAttempts(undefined);
                  setCooldown(Date.now() + 60000);
                });
              }}
            >
              {challenge
                ? secondsLeft(cooldown, now)
                  ? `Resend in ${secondsLeft(cooldown, now)}s`
                  : 'Resend code'
                : 'Send code'}
            </Button>
            <AuthFeedback error={action.error} wait={limited} />
            <Button variant="ghost" disabled={action.busy} onClick={restart}>
              Start again
            </Button>
          </form>
        )
      )}
    </AuthLayout>
  );
}
