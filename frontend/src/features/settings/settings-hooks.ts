import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { useNotification } from '../../shared/ui/notifications';
import { sessionStore } from '../auth/session';

export function useSettingsResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ attempt: number; data?: T; error?: boolean }>();
  useEffect(() => {
    const abort = new AbortController();
    void load(AbortSignal.any([abort.signal, AbortSignal.timeout(15000)])).then(
      (data) => {
        if (!abort.signal.aborted) setResult({ attempt, data });
      },
      () => {
        if (!abort.signal.aborted) setResult({ attempt, error: true });
      },
    );
    return () => abort.abort();
  }, [load, attempt]);
  return {
    data: result?.attempt === attempt ? result.data : undefined,
    error: result?.attempt === attempt ? result.error : undefined,
    reload: () => setAttempt((value) => value + 1),
  };
}

export function useEndSession() {
  const navigate = useNavigate();
  const notify = useNotification();
  return (message: string) => {
    sessionStore.clear();
    notify(message);
    navigate('/sign-in', { replace: true });
  };
}
