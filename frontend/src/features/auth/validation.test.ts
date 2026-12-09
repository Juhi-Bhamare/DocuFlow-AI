import { expect, it } from 'vitest';
import { passwordIssue, redirectAfterLogin, verificationCode } from './validation';
import { retryDelay, secondsLeft } from './use-auth-action';

it('enforces the backend password length and requires matching entries', () => {
  expect(passwordIssue('short', 'short')).toBe('Use 15 to 128 characters.');
  expect(passwordIssue('a'.repeat(15), 'b'.repeat(15))).toBe('The passwords do not match.');
  expect(passwordIssue('a'.repeat(15), 'a'.repeat(15))).toBe('');
});

it('preserves leading zeros and rejects nonnumeric OTP input', () => {
  const form = new FormData();
  form.set('code', '012345');
  expect(verificationCode(form)).toBe('012345');
  form.set('code', '12a456');
  expect(() => verificationCode(form)).toThrow('six-digit');
});

it('uses server retry delays and clamps expired countdowns', () => {
  expect(retryDelay('30')).toBe(30);
  expect(retryDelay('Wed, 01 Jan 2025 00:00:07 GMT', Date.UTC(2025, 0, 1))).toBe(7);
  expect(secondsLeft(1000, 1500)).toBe(0);
});

it('keeps post-login navigation inside the workspace', () => {
  expect(redirectAfterLogin({ from: '//example.com' })).toBe('/workspace');
  expect(redirectAfterLogin({ from: '/workspace' })).toBe('/workspace');
});
