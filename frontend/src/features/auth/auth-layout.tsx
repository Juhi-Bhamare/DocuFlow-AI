import { Eye, EyeOff, Files, Fingerprint, ShieldCheck } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { ThemeMenu } from '../../shared/theme/theme-menu';
import { Button, Field } from '../../shared/ui/primitives';

export function AuthLayout({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [title]);
  return (
    <main className="auth-page">
      <aside className="auth-aside" aria-label="About DocuFlow AI">
        <Link to="/" className="auth-brand">
          <span className="brand-icon">
            <Files size={21} aria-hidden="true" />
          </span>{' '}
          DocuFlow AI
        </Link>
        <div className="auth-aside-body">
          <div className="auth-mark" aria-hidden="true">
            <Fingerprint size={48} strokeWidth={1.25} />
          </div>
          <p className="auth-aside-title">Private by design.</p>
          <p>Keep your documents and conversations in your local workspace.</p>
        </div>
        <p className="auth-aside-footer">
          <ShieldCheck size={18} aria-hidden="true" /> Local-first document intelligence
        </p>
      </aside>
      <div className="auth-main">
        <div className="auth-toolbar">
          <Link to="/" className="text-link">
            DocuFlow AI
          </Link>
          <ThemeMenu />
        </div>
        <section className="auth-card" aria-labelledby="auth-title">
          <h1 id="auth-title" ref={heading} tabIndex={-1}>
            {title}
          </h1>
          <p className="auth-intro">{description}</p>
          {children}
          {footer && <div className="auth-footer">{footer}</div>}
        </section>
      </div>
    </main>
  );
}

export function PasswordField({
  label = 'Password',
  name = 'password',
  isNew = false,
  hint,
}: {
  label?: string;
  name?: string;
  isNew?: boolean;
  hint?: string;
}) {
  const [visible, setVisible] = useState(false);
  const inputId = useId();
  const Icon = visible ? EyeOff : Eye;
  return (
    <div className="auth-password">
      <Field
        id={inputId}
        label={label}
        name={name}
        type={visible ? 'text' : 'password'}
        required
        autoComplete={isNew ? 'new-password' : 'current-password'}
        hint={hint}
      />
      <Button
        variant="ghost"
        className="icon-button"
        aria-controls={inputId}
        aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
        onClick={() => setVisible(!visible)}
      >
        <Icon size={18} aria-hidden="true" />
      </Button>
    </div>
  );
}

export function AuthFeedback({ error, wait }: { error: string; wait: number }) {
  return (
    <>
      {error && (
        <p role="alert" className="auth-error">
          {error}
        </p>
      )}
      {wait > 0 && <p className="auth-note">Try again in {wait}s.</p>}
    </>
  );
}

export function CodeField() {
  return (
    <Field
      label="Verification code"
      name="code"
      inputMode="numeric"
      autoComplete="one-time-code"
      required
      maxLength={6}
      pattern="[0-9]{6}"
      placeholder="000000"
    />
  );
}
