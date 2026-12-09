import { FileQuestion } from 'lucide-react';
import { lazy, Suspense, useEffect, useSyncExternalStore } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router';
import { Overview } from '../features/overview/overview';
import { Showcase } from '../features/showcase/showcase';
import { RequireSession } from '../features/auth/require-session';
import { SignIn } from '../features/auth/sign-in';
import { Registration } from '../features/auth/registration';
import { Recovery } from '../features/auth/recovery';
import { sessionStore } from '../features/auth/session';
import { Card, Skeleton, State } from '../shared/ui/primitives';
import { Shell } from './shell';
import { SettingsLayout } from '../features/settings/settings-layout';
import { ProfileSettings } from '../features/settings/profile-settings';
import { SecuritySettings } from '../features/settings/security-settings';
import { PreferenceSettings } from '../features/settings/preference-settings';
import { AccountSettings } from '../features/settings/account-settings';
import { usePreferenceSync } from '../features/settings/preference-sync';
import { Dashboard, DocumentLibrary } from '../features/documents/document-pages';
import { ConversationsEntry, DocumentDetailRoute } from '../features/documents/document-detail';
const DocumentWorkspace = lazy(async () => ({
  default: (await import('../features/conversations/workspace')).DocumentWorkspace,
}));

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
  usePreferenceSync();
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
            <Route path="settings" element={<SettingsLayout />}>
              <Route index element={<ProfileSettings />} />
              <Route path="security" element={<SecuritySettings />} />
              <Route path="preferences" element={<PreferenceSettings />} />
              <Route path="account" element={<AccountSettings />} />
            </Route>
            <Route path="workspace" element={<Dashboard />} />
            <Route path="documents" element={<DocumentLibrary />} />
            <Route path="documents/:id" element={<DocumentDetailRoute />} />
            <Route
              path="documents/:id/workspace"
              element={
                <Suspense
                  fallback={
                    <div className="page">
                      <Skeleton label="Loading the document workspace" />
                    </div>
                  }
                >
                  <DocumentWorkspace />
                </Suspense>
              }
            />
            <Route path="conversations" element={<ConversationsEntry />} />
          </Route>
          <Route path="*" element={<MissingPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
