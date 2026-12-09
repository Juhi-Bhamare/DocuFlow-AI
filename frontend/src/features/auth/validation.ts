export function field(data: FormData, name: string) {
  const result = data.get(name);
  return typeof result === 'string' ? result : '';
}

export function passwordIssue(password: string, confirmation: string) {
  const size = Array.from(password.normalize('NFC')).length;
  if (size < 15 || Array.from(password).length > 128) return 'Use 15 to 128 characters.';
  if (password !== confirmation) return 'The passwords do not match.';
  return '';
}

export function verificationCode(data: FormData) {
  const code = field(data, 'code').trim();
  if (!/^\d{6}$/.test(code)) throw new Error('Enter the six-digit code.');
  return code;
}

export function redirectAfterLogin(state: unknown) {
  // Only the currently supported private route is a valid return destination.
  return typeof state === 'object' &&
    state !== null &&
    'from' in state &&
    state.from === '/workspace'
    ? state.from
    : '/workspace';
}
