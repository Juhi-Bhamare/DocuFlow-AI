import { CircleCheck, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { NotificationContext } from './notifications';
import { Button } from './primitives';

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const dismiss = useCallback(() => {
    clearTimeout(timer.current);
    setMessage('');
  }, []);
  const notify = useCallback(
    (next: string) => {
      clearTimeout(timer.current);
      setMessage(next);
      timer.current = setTimeout(dismiss, 6000);
    },
    [dismiss],
  );
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <NotificationContext.Provider value={notify}>
      {children}
      <div className="notifications">
        <div role="status">
          {message && (
            <div className="toast">
              <CircleCheck size={18} aria-hidden="true" />
              {message}
            </div>
          )}
        </div>
        {message && (
          <Button
            variant="ghost"
            className="icon-button toast-close"
            onClick={dismiss}
            aria-label="Dismiss notification"
          >
            <X size={16} aria-hidden="true" />
          </Button>
        )}
      </div>
    </NotificationContext.Provider>
  );
}
