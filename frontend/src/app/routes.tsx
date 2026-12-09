import { FileQuestion } from 'lucide-react';
import { useEffect, useSyncExternalStore } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router';
import { Overview } from '../features/overview/overview';
import { Showcase } from '../features/showcase/showcase';
import { RequireSession } from '../features/auth/require-session';
import { SignIn } from '../features/auth/sign-in';
import { Registration } from '../features/auth/registration';
import { Recovery } from '../features/auth/recovery';
import { sessionStore } from '../features/auth/session';
import { Card, State } from '../shared/ui/primitives';
import { Shell } from './shell';
import { Dashboard, DocumentLibrary } from '../features/documents/document-pages';
import {
  ConversationsEntry,
  DocumentDetailRoute,
  DocumentWorkspace,
} from '../features/documents/document-detail';

function MissingPage() {
  const title = 'Page not found';
  return (
    <div className="page">
      <div className="page-heading">
        <h1>{title}</h1>
      </div>
      <Card className="info-card">
        <State
          icon={<FileQuestion size={24} />}
          title={title}
          action={
            <Link to="/" className="button button--secondary">
              Back to overview
            </Link>
          }
        >
          This address does not match a page in DocuFlow AI.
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
          <Route
            index
            element={
              snapshot.status === 'authenticated' ? (
                <Navigate to="/workspace" replace />
              ) : (
                <Overview />
              )
            }
          />
          <Route path="components" element={<Showcase />} />
          <Route element={<RequireSession />}>
            <Route path="workspace" element={<Dashboard />} />
            <Route path="documents" element={<DocumentLibrary />} />
            <Route path="documents/:id" element={<DocumentDetailRoute />} />
            <Route path="documents/:id/workspace" element={<DocumentWorkspace />} />
            <Route path="conversations" element={<ConversationsEntry />} />
          </Route>
          <Route path="*" element={<MissingPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
