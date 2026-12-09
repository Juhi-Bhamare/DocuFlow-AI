import { Database, Radio, RefreshCw, Server } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Button, Card, Skeleton } from '../../shared/ui/primitives';
import { Tooltip } from '../../shared/ui/overlays';
import { checkBackend, checkLiveness } from './health';

type Health = 'checking' | 'ready' | 'degraded' | 'offline';

export function BackendStatus() {
  const [state, setState] = useState<{ attempt: number; status: Health }>({
    attempt: 0,
    status: 'checking',
  });

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]);
    void Promise.allSettled([checkBackend(signal), checkLiveness(signal)]).then(
      ([readiness, liveness]) => {
        if (controller.signal.aborted) return;
        const status =
          readiness.status === 'fulfilled'
            ? 'ready'
            : liveness.status === 'fulfilled'
              ? 'degraded'
              : 'offline';
        setState({ attempt: state.attempt, status });
      },
    );
    return () => controller.abort();
  }, [state.attempt]);

  const ready = state.status === 'ready';
  const offline = state.status === 'offline';
  return (
    <Card className="status-card" aria-labelledby="backend-heading">
      <div className="card-top">
        <div className="tile-icon">
          <Radio size={20} aria-hidden="true" />
        </div>
        <Tooltip label="Check backend connection">
          <Button
            variant="ghost"
            className="icon-button"
            aria-label="Check backend connection"
            onClick={() => setState({ attempt: state.attempt + 1, status: 'checking' })}
          >
            <RefreshCw size={17} aria-hidden="true" />
          </Button>
        </Tooltip>
      </div>
      <h2 id="backend-heading">Local status</h2>
      <p>Connection to your local services.</p>
      {state.status === 'checking' ? (
        <Skeleton label="Checking backend connection" />
      ) : (
        <div className="service-list" role="status">
          <div>
            <Server size={16} aria-hidden="true" />
            <span>Backend API</span>
            <span className={`badge ${offline ? 'badge--warning' : 'badge--ok'}`}>
              {offline ? 'Unavailable' : 'Connected'}
            </span>
          </div>
          <div>
            <Database size={16} aria-hidden="true" />
            <span>Database</span>
            <span className={`badge ${ready ? 'badge--ok' : 'badge--warning'}`}>
              {ready ? 'Ready' : 'Unverified'}
            </span>
          </div>
        </div>
      )}
      {offline && (
        <p className="status-help">Start the FastAPI server and PostgreSQL, then check again.</p>
      )}
      {state.status === 'degraded' && (
        <p className="status-help">Check PostgreSQL connectivity, then try again.</p>
      )}
    </Card>
  );
}
