import { randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const inbox = process.env.DOCUFLOW_AUTH_FIXTURE;
const password = `Test-${randomUUID()}`;
const nextPassword = `Reset-${randomUUID()}`;

async function fixture() {
  if (!inbox) throw new Error('Run the Python authentication browser harness.');
  return JSON.parse(await readFile(join(inbox, 'identity.json'), 'utf8')) as {
    email: string;
    phone: string;
  };
}

async function codeFor(purpose: string) {
  let result = '';
  await expect
    .poll(async () => {
      if (!inbox) return false;
      result = await readFile(join(inbox, purpose), 'utf8').catch(() => '');
      return /^\d{6}$/.test(result);
    })
    .toBe(true);
  return result;
}

test('authentication forms work with keyboard and mobile layouts', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/sign-in');
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByLabel('Password', { exact: true }).focus();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Show password' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text');
  await page.keyboard.press('Enter');
  await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'password');
  await page.getByRole('link', { name: 'Create an account' }).click();
  await expect(page.getByRole('heading', { name: 'Create an account' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test('live account lifecycle through the Vite proxy', async ({ page, context, request }) => {
  test.skip(!inbox, 'Requires the local delivery fixture harness.');
  test.setTimeout(60000);
  const account = await fixture();
  await page.goto('/register');
  await page.getByLabel('Full name').fill('Synthetic Browser Test');
  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Mobile number').fill(account.phone);
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  for (const [heading, channel] of [
    ['Verify your email', 'registration'],
    ['Verify your mobile number', 'sms'],
  ] as const) {
    await expect(page.getByRole('heading', { name: heading })).toBeVisible();
    await page.getByRole('button', { name: 'Send code' }).click();
    await expect(page.getByRole('button', { name: /Resend in/ })).toBeDisabled();
    await expect(page.getByText(/Code expires in/)).toBeVisible();
    await page.getByLabel('Verification code').fill(await codeFor(channel));
    await page.getByRole('button', { name: 'Verify code' }).click();
  }
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByLabel('Confirm password', { exact: true }).fill(nextPassword);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('alert')).toHaveText('The passwords do not match.');
  await page.getByLabel('Confirm password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await page.getByRole('link', { name: 'Continue to sign in' }).click();

  async function signIn(candidate: string, remember: boolean) {
    await page.getByLabel('Email address').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill(candidate);
    await page.getByLabel('Remember me').setChecked(remember);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  }

  async function cookie() {
    return (await context.cookies()).find((item) => item.name === 'docuflow_refresh_token');
  }

  await signIn(password, true);
  await expect(page.getByRole('heading', { name: 'Welcome, Synthetic' })).toBeVisible();
  const remembered = await cookie();
  expect(
    Boolean(
      remembered?.httpOnly &&
      remembered.sameSite === 'Strict' &&
      remembered.path === '/api/v1/auth' &&
      remembered.expires > 0,
    ),
  ).toBe(true);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Welcome, Synthetic' })).toBeVisible();
  const rotated = await cookie();
  expect(Boolean(rotated && remembered && rotated.value !== remembered.value)).toBe(true);
  expect(
    await page.evaluate(() => Object.keys(localStorage).every((key) => key === 'docuflow-theme')),
  ).toBe(true);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(Boolean(await cookie())).toBe(false);
  const revoked = await request.post('/api/v1/auth/refresh', {
    headers: {
      Origin: 'http://127.0.0.1:5173',
      Cookie: `docuflow_refresh_token=${rotated?.value ?? ''}`,
    },
  });
  expect(revoked.status()).toBe(401);
  await page.goto('/workspace');
  await expect(page).toHaveURL(/\/sign-in$/);

  const absent = await request.post('/api/v1/auth/password/recovery/request', {
    headers: { Origin: 'http://127.0.0.1:5173' },
    data: { email: `missing-${randomUUID()}@example.com` },
  });
  expect(absent.status()).toBe(200);
  const generic = (await absent.json()).message as string;
  await page.getByRole('link', { name: 'Forgot password?' }).click();
  await expect(page.getByRole('heading', { name: 'Forgot password?', exact: true })).toBeVisible();
  await page.getByLabel('Email address').fill(account.email);
  await expect(page.getByLabel('Email address')).toHaveValue(account.email);
  const recoveryResponse = page.waitForResponse((response) =>
    response.url().endsWith('/password/recovery/request'),
  );
  await page.getByRole('button', { name: 'Send recovery code' }).click();
  expect((await (await recoveryResponse).json()).message).toBe(generic);
  await expect(page.getByText(generic, { exact: false })).toBeVisible();
  await page.getByLabel('Verification code').fill(await codeFor('password_reset'));
  await page.getByRole('button', { name: 'Verify recovery code' }).click();
  await page.getByLabel('New password', { exact: true }).fill(nextPassword);
  await page.getByLabel('Confirm password', { exact: true }).fill(nextPassword);
  await page.getByRole('button', { name: 'Reset password', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Password updated' })).toBeVisible();
  await page.getByRole('link', { name: 'Back to sign in' }).click();
  await signIn(password, false);
  await expect(page.getByRole('alert')).toHaveText('Check your email and password and try again.');
  await signIn(nextPassword, false);
  await expect(page.getByRole('heading', { name: 'Welcome, Synthetic' })).toBeVisible();
  expect((await cookie())?.expires).toBe(-1);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
});
