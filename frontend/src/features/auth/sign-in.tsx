import { useSyncExternalStore } from 'react';
import { Link, Navigate, useLocation } from 'react-router';
import { Button, Field } from '../../shared/ui/primitives';
import { AuthFeedback, AuthLayout, PasswordField } from './auth-layout';
import { sessionStore } from './session';
import { secondsLeft, useAuthAction, useClock } from './use-auth-action';
import { field, redirectAfterLogin } from './validation';

export function SignIn() {
  const action = useAuthAction();
  const wait = secondsLeft(action.limitedUntil, useClock());
  const session = useSyncExternalStore(sessionStore.subscribe, sessionStore.getSnapshot);
  const { state } = useLocation();
  if (session.status === 'authenticated')
    return <Navigate to={redirectAfterLogin(state)} replace />;

  return (
    <AuthLayout
      title="Sign in"
      description="Access your DocuFlow AI workspace."
      footer={
        <>
          New to DocuFlow AI? <Link to="/register">Create an account</Link>
        </>
      }
    >
      <form
        className="auth-form"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void action.run(
            () =>
              sessionStore.login(
                field(data, 'email').trim(),
                field(data, 'password'),
                data.has('remember'),
              ),
            'Check your email and password and try again.',
          );
        }}
      >
        <Field label="Email address" name="email" type="email" autoComplete="username" required />
        <PasswordField />
        <div className="auth-options">
          <label className="auth-checkbox">
            <input name="remember" type="checkbox" /> Remember me
          </label>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
        <AuthFeedback error={action.error} wait={wait} />
        <Button variant="primary" type="submit" busy={action.busy} disabled={wait > 0}>
          Sign in
        </Button>
      </form>
    </AuthLayout>
  );
}
