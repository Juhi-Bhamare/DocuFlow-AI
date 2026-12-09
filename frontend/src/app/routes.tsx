import { FileQuestion, ShieldCheck } from 'lucide-react';
import { useEffect, useSyncExternalStore } from 'react';
import { BrowserRouter, Link, Route, Routes } from 'react-router';
import { Overview } from '../features/overview/overview';
import { Showcase } from '../features/showcase/showcase';
import { RequireSession } from '../features/auth/require-session';
import { SignIn } from '../features/auth/sign-in';
import { Registration } from '../features/auth/registration';
import { Recovery } from '../features/auth/recovery';
import { sessionStore } from '../features/auth/session';
import { Card, State } from '../shared/ui/primitives';
import { Shell } from './shell';

function InfoPage({ kind }: { kind: 'workspace' | 'missing' }) {
  const title = kind === 'workspace' ? 'Session access' : 'Page not found';
  const Icon = kind === 'workspace' ? ShieldCheck : FileQuestion;
  const detail =
    kind === 'workspace'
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
  const snapshot = useSyncExternalStore(sessionStore.subscribe, sessionStore.getSnapshot);
  useEffect(() => {
    void sessionStore.refresh();
  }, []);
  useEffect(() => {
    if (snapshot.status !== 'authenticated') return;
    const access = Date.parse(snapshot.session.accessExpiresAt);
    const expiry = Date.parse(snapshot.session.expiresAt);
    const due = access < expiry ? access - 5000 : expiry;
    const timer = window.setTimeout(
      () => {
        if (Date.now() >= expiry) sessionStore.clear();
        else void sessionStore.refresh();
      },
      Math.max(1000, due - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [snapshot]);
  return (
    <BrowserRouter>
      <Routes>
        <Route path="sign-in" element={<SignIn />} />
        <Route path="register" element={<Registration />} />
        <Route path="forgot-password" element={<Recovery />} />
        <Route element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="components" element={<Showcase />} />
          <Route element={<RequireSession />}>
            <Route path="workspace" element={<InfoPage kind="workspace" />} />
          </Route>
          <Route path="*" element={<InfoPage kind="missing" />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
