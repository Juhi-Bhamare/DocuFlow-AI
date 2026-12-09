import { useEffect, useState } from 'react';
import { ApiError } from '../../shared/api/client';

type Resource<T> = { data: T; error?: never } | { data?: never; error: string };

export function useDocumentResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [snap, setSnap] = useState<{ load: typeof load; attempt: number; result: Resource<T> }>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    void load(abort.signal).then(
      (data) => {
        if (!abort.signal.aborted) setSnap({ load, attempt, result: { data } });
      },
      (error: unknown) => {
        if (!abort.signal.aborted)
          setSnap({ load, attempt, result: { error: documentError(error) } });
      },
    );
    return () => abort.abort();
  }, [load, attempt]);
  const result = snap?.load === load && snap.attempt === attempt ? snap.result : undefined;
  return {
    data: result?.data,
    error: result?.error,
    reload: () => setAttempt((value) => value + 1),
  };
}

export function documentError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 404) return 'This document is unavailable or you no longer have access.';
    if (error.status === 429) return 'Too many requests. Wait before trying again.';
    return error.message;
  }
  return 'The action could not be completed. Refresh to check the current state.';
}
