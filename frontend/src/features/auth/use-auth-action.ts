import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../shared/api/client';

export function retryDelay(value: string | null, now = Date.now()) {
  if (!value) return 60;
  if (/^\d+$/.test(value)) return Math.max(1, Number(value));
  const date = Date.parse(value);
  return Number.isFinite(date) ? Math.max(1, Math.ceil((date - now) / 1000)) : 60;
}

export function useClock() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}

export function secondsLeft(until: number, now: number) {
  return Math.max(0, Math.ceil((until - now) / 1000));
}

export function useAuthAction() {
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [limitedUntil, setLimitedUntil] = useState(0);

  async function run(action: () => Promise<void>, apiMessage?: string) {
    if (lock.current || Date.now() < limitedUntil) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (problem) {
      if (problem instanceof ApiError) {
        if (problem.status === 429) {
          setLimitedUntil(Date.now() + retryDelay(problem.retryAfter) * 1000);
          setError('Too many attempts. Please wait and try again.');
        } else {
          setError(
            problem.status >= 500 || problem.status === 0
              ? 'The service is temporarily unavailable. Please try again.'
              : (apiMessage ?? problem.message),
          );
        }
      } else {
        setError(
          problem instanceof Error && problem.name !== 'TimeoutError'
            ? problem.message
            : 'The request timed out. Please try again.',
        );
      }
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return { run, busy, error, limitedUntil, clearError: () => setError('') };
}
