
import {
  ArrowLeft,
  BookOpen,
  Eye,
  EyeOff,
  Files,
  FileSearch,
  Fingerprint,
  Languages,
  MessagesSquare,
  ShieldCheck,
} from 'lucide-react';

import {
  useEffect,
  useId,
  useRef,
  useState,
} from 'react';

import type { ReactNode } from 'react';
import { Link } from 'react-router';

import { ThemeMenu } from '../../shared/theme/theme-menu';
import { Button, Field } from '../../shared/ui/primitives';


// ==========================================
// AUTHENTICATION FEATURES
// ==========================================

const authFeatures = [
  {
    title: 'Intelligent document analysis',
    description: 'Discover useful information inside your PDFs.',
    Icon: FileSearch,
  },
  {
    title: 'Multilingual document processing',
    description: 'English, Hindi and Marathi OCR support.',
    Icon: Languages,
  },
  {
    title: 'Private AI conversations',
    description: 'Ask questions using locally hosted AI.',
    Icon: MessagesSquare,
  },
  {
    title: 'Source-backed answers',
    description: 'Explore the original evidence behind responses.',
    Icon: BookOpen,
  },
];


// ==========================================
// SHARED AUTHENTICATION LAYOUT
// ==========================================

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
    heading.current?.focus({
      preventScroll: true,
    });
  }, [title]);

  return (
    <main className="auth-page">

      {/* Brand and product information */}

      <aside
        className="auth-aside"
        aria-label="About DocuFlow AI"
      >
        <Link
          to="/"
          className="auth-brand"
          aria-label="DocuFlow AI home"
        >
          <span className="brand-icon">
            <Files
              size={21}
              aria-hidden="true"
            />
          </span>

          <span>DocuFlow AI</span>
        </Link>

        <div className="auth-aside-body">

          <div
            className="auth-mark"
            aria-hidden="true"
          >
            <Fingerprint
              size={48}
              strokeWidth={1.25}
            />
          </div>

          <p className="auth-aside-eyebrow">
            YOUR PRIVATE AI WORKSPACE
          </p>

          <p className="auth-aside-title">
            Your documents.
            <br />
            Understood.
          </p>

          <p className="auth-aside-description">
            Unlock useful insights from your documents
            while keeping your information within your
            local DocuFlow environment.
          </p>

          <div className="auth-feature-list">

            {authFeatures.map(
              ({ title, description, Icon }) => (
                <div
                  className="auth-feature"
                  key={title}
                >
                  <div className="auth-feature-icon">
                    <Icon
                      size={20}
                      aria-hidden="true"
                    />
                  </div>

                  <div className="auth-feature-content">
                    <strong>{title}</strong>
                    <p>{description}</p>
                  </div>
                </div>
              ),
            )}

          </div>
        </div>

        <p className="auth-aside-footer">
          <ShieldCheck
            size={18}
            aria-hidden="true"
          />

          Local-first document intelligence
        </p>

      </aside>

      {/* Authentication form */}

      <div className="auth-main">

        <div className="auth-toolbar">

          <Link
            to="/"
            className="text-link auth-back-link"
          >
            <ArrowLeft
              size={16}
              aria-hidden="true"
            />
            Back to home
          </Link>

          <ThemeMenu />

        </div>

        <section
          className="auth-card"
          aria-labelledby="auth-title"
        >

          <div className="auth-form-heading">

            <div
              className="auth-form-brand"
              aria-hidden="true"
            >
              <Files size={25} />
            </div>

            <h1
              id="auth-title"
              ref={heading}
              tabIndex={-1}
            >
              {title}
            </h1>

            <p className="auth-intro">
              {description}
            </p>

          </div>

          {children}

          {footer && (
            <div className="auth-footer">
              {footer}
            </div>
          )}

        </section>

      </div>

    </main>
  );
}


// ==========================================
// PASSWORD FIELD
// ==========================================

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
        autoComplete={
          isNew ? 'new-password' : 'current-password'
        }
        hint={hint}
      />

      <Button
        type="button"
        variant="ghost"
        className="icon-button"
        aria-controls={inputId}
        aria-label={
          `${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`
        }
        onClick={() => setVisible(!visible)}
      >
        <Icon
          size={18}
          aria-hidden="true"
        />
      </Button>

    </div>
  );
}


// ==========================================
// COOLDOWN FORMATTING
// ==========================================

function formatCooldown(seconds: number): string {
  const remaining = Math.max(
    0,
    Math.ceil(seconds),
  );

  const hours = Math.floor(remaining / 3600);

  const minutes = Math.floor(
    (remaining % 3600) / 60,
  );

  const secs = remaining % 60;

  const parts: string[] = [];

  if (hours > 0) {
    parts.push(
      `${hours} ${hours === 1 ? 'hour' : 'hours'}`,
    );
  }

  if (minutes > 0) {
    parts.push(
      `${minutes} ${minutes === 1 ? 'minute' : 'minutes'}`,
    );
  }

  if (secs > 0 || parts.length === 0) {
    parts.push(
      `${secs} ${secs === 1 ? 'second' : 'seconds'}`,
    );
  }

  return parts.join(' ');
}


// ==========================================
// AUTHENTICATION FEEDBACK
// ==========================================

export function AuthFeedback({
  error,
  wait,
}: {
  error: string;
  wait: number;
}) {
  return (
    <>
      {error && (
        <p
          role="alert"
          className="auth-error"
        >
          {error}
        </p>
      )}

      {wait > 0 && (
        <p className="auth-note auth-cooldown">
          Please try again in {formatCooldown(wait)}.
        </p>
      )}
    </>
  );
}


// ==========================================
// OTP VERIFICATION FIELD
// ==========================================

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
