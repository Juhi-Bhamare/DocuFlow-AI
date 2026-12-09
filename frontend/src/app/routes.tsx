import { FileQuestion, LockKeyhole, ShieldCheck } from 'lucide-react';
import { useEffect } from 'react';
import { BrowserRouter, Link, Route, Routes } from 'react-router';
import { Overview } from '../features/overview/overview';
import { Showcase } from '../features/showcase/showcase';
import { RequireSession } from '../features/auth/require-session';
import { sessionStore } from '../features/auth/session';
import { Card, State } from '../shared/ui/primitives';
import { Shell } from './shell';

function InfoPage({ kind }: { kind: 'sign-in' | 'workspace' | 'missing' }) {
  const title =
    kind === 'sign-in'
      ? 'Sign-in required'
      : kind === 'workspace'
        ? 'Session access'
        : 'Page not found';
  const Icon = kind === 'sign-in' ? LockKeyhole : kind === 'workspace' ? ShieldCheck : FileQuestion;
  const detail =
    kind === 'sign-in'
      ? 'This browser does not have an active session. The sign-in screen is planned for the authentication batch.'
      : kind === 'workspace'
        ? 'Your session was verified. Document workspace features will appear here in a later batch.'
        : 'This address does not match a page in DocuFlow AI.';
  return (
    <div className="page">
      <div className="page-heading">
        <h1>{title}</h1>
      </div>
      <Card className="info-card">
        <State
          icon={<Icon size={24} />}
          title={kind === 'workspace' ? 'Session verified' : title}
          action={
            <Link to="/" className="button button--secondary">
              Back to overview
            </Link>
          }
        >
          {detail}
        </State>
      </Card>
    </div>
  );
}

export function AppRoutes() {
  useEffect(() => {
    void sessionStore.refresh();
  }, []);
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="components" element={<Showcase />} />
          <Route path="sign-in" element={<InfoPage kind="sign-in" />} />
          <Route element={<RequireSession />}>
            <Route path="workspace" element={<InfoPage kind="workspace" />} />
          </Route>
          <Route path="*" element={<InfoPage kind="missing" />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
