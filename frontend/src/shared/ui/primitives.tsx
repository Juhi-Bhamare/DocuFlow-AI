import { LoaderCircle } from 'lucide-react';
import { useId } from 'react';
import type { ComponentProps, ReactNode } from 'react';

type ButtonProps = ComponentProps<'button'> & {
  variant?: 'primary' | 'secondary' | 'ghost';
  busy?: boolean;
};

export function Button({
  variant = 'secondary',
  busy = false,
  disabled,
  children,
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      {...props}
      type={type}
      className={`button button--${variant} ${className}`}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
    >
      {busy && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

export function Field({
  label,
  hint,
  error,
  id,
  ...props
}: ComponentProps<'input'> & {
  label: string;
  hint?: string;
  error?: string;
}) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const descriptionId = hint || error ? `${inputId}-description` : undefined;
  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <input
        {...props}
        id={inputId}
        aria-describedby={descriptionId}
        aria-invalid={error ? true : undefined}
      />
      {descriptionId && (
        <small id={descriptionId} className={error ? 'text-danger' : ''}>
          {error || hint}
        </small>
      )}
    </div>
  );
}

export function Card({ className = '', ...props }: ComponentProps<'section'>) {
  return <section {...props} className={`card ${className}`} />;
}

export function Skeleton({ label }: { label: string }) {
  return (
    <div role="status" className="skeleton-group">
      <span className="sr-only">{label}</span>
      <div aria-hidden="true" className="skeleton-line" />
      <div aria-hidden="true" className="skeleton-line" />
      <div aria-hidden="true" className="skeleton-line" />
    </div>
  );
}

export function State({
  icon,
  title,
  children,
  action,
  tone = 'neutral',
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  action?: ReactNode;
  tone?: 'neutral' | 'error';
}) {
  return (
    <div className={`state state--${tone}`}>
      <div className="state-icon" aria-hidden="true">
        {icon}
      </div>
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  );
}
