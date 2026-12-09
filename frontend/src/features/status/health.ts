import { apiJson, isRecord } from '../../shared/api/client';

export function checkBackend(signal: AbortSignal) {
  return apiJson(
    '/api/v1/health/ready',
    (value) => {
      if (!isRecord(value) || value.status !== 'ready' || value.database !== 'available') {
        throw new TypeError('Unexpected readiness response.');
      }
      return { status: value.status, database: value.database };
    },
    { signal },
  );
}

export function checkLiveness(signal: AbortSignal) {
  return apiJson(
    '/api/v1/health/live',
    (value) => {
      if (!isRecord(value) || value.status !== 'alive') {
        throw new TypeError('Unexpected liveness response.');
      }
    },
    { signal },
  );
}
