import { useSyncExternalStore } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';
import { sessionStore } from './session';
import { Button, Skeleton } from '../../shared/ui/primitives';

export function RequireSession() {
  const session = useSyncExternalStore(sessionStore.subscribe, sessionStore.getSnapshot);
  const location = useLocation();
  if (session.status === 'checking')
    return (
      <div className="page">
        <Skeleton label="Checking session" />
      </div>
    );
  if (session.status === 'unavailable') {
    return (
      <div role="status" className="page">
        <p>The session could not be checked.</p>
        <Button onClick={() => void sessionStore.refresh()}>Try again</Button>
      </div>
    );
  }
  if (session.status === 'anonymous')
    return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />;
  return <Outlet key={session.status === 'authenticated' ? session.session.userId : undefined} />;
}
