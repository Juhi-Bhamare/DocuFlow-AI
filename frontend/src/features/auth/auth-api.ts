import { apiJson, isRecord } from '../../shared/api/client';

export type Channel = 'email' | 'sms';
type Credential = { token: string; expiresAt: number };
export type Challenge = { id: string; expiresAt: number };

function deadline(value: unknown) {
  if (typeof value !== 'string' || !Number.isFinite(Date.parse(value)))
    throw new TypeError('Invalid expiry.');
  return Date.parse(value);
}

function credential(value: unknown, key: 'registration_token' | 'reset_token'): Credential {
  if (!isRecord(value) || typeof value[key] !== 'string' || !/^[a-f0-9]{64}$/.test(value[key])) {
    throw new TypeError('Invalid credential.');
  }
  return { token: value[key], expiresAt: deadline(value.expires_at) };
}

function post<T>(path: string, json: unknown, decode: (value: unknown) => T, accessToken?: string) {
  return apiJson('/api/v1/auth' + path, decode, {
    method: 'POST',
    json,
    accessToken,
    signal: AbortSignal.timeout(15000),
  });
}

function message(value: unknown) {
  if (!isRecord(value) || typeof value.message !== 'string')
    throw new TypeError('Invalid message.');
}

export const authApi = {
  register: (identity: { full_name: string; email: string; phone_number: string }) =>
    post('/register/start', identity, (value) => credential(value, 'registration_token')),
  sendRegistrationCode: (token: string, channel: Channel) =>
    post(
      '/register/otp/request',
      { channel },
      (value): Challenge => {
        if (
          !isRecord(value) ||
          typeof value.challenge_id !== 'string' ||
          value.channel !== channel
        ) {
          throw new TypeError('Invalid challenge.');
        }
        return { id: value.challenge_id, expiresAt: deadline(value.expires_at) };
      },
      token,
    ),
  verifyRegistrationCode: (token: string, channel: Channel, challengeId: string, code: string) =>
    post(
      '/register/otp/verify',
      { channel, challenge_id: challengeId, code },
      (value) => {
        if (
          !isRecord(value) ||
          typeof value.verified !== 'boolean' ||
          typeof value.remaining_attempts !== 'number'
        ) {
          throw new TypeError('Invalid verification.');
        }
        return { verified: value.verified, remaining: value.remaining_attempts };
      },
      token,
    ),
  completeRegistration: (token: string, password: string) =>
    post(
      '/register/complete',
      { password },
      (value) => {
        if (!isRecord(value) || typeof value.user_id !== 'string' || value.is_active !== true) {
          throw new TypeError('Account was not created.');
        }
      },
      token,
    ),
  requestRecovery: (email: string) => post('/password/recovery/request', { email }, message),
  verifyRecovery: (email: string, code: string) =>
    post('/password/recovery/verify', { email, code }, (value) => credential(value, 'reset_token')),
  resetPassword: (token: string, password: string) =>
    post('/password/reset', { reset_token: token, new_password: password }, message),
};
