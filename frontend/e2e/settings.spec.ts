import { randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

const fixture = process.env.DOCUFLOW_SETTINGS_FIXTURE;
const origin = { Origin: 'http://127.0.0.1:5173' };

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/sign-in');
  await page.getByLabel('Email address').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  const response = page.waitForResponse((candidate) => candidate.url().endsWith('/auth/login'));
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  const result = await response;
  expect(result.status()).toBe(200);
  await expect(page).toHaveURL(/\/(?:workspace|settings(?:\/security)?)$/);
  return { ...origin, Authorization: `Bearer ${(await result.json()).access_token as string}` };
}

async function otp(purpose: string) {
  if (!fixture) throw new Error('Settings fixture unavailable.');
  let code = '';
  await expect
    .poll(async () => {
      code = await readFile(join(dirname(fixture), purpose), 'utf8').catch(() => '');
      return /^\d{6}$/.test(code);
    })
    .toBe(true);
  return code;
}

type Account = { email: string; phone: string; password: string };

async function settingsFixture() {
  if (!fixture) throw new Error('Missing settings fixture.');
  return JSON.parse(await readFile(fixture, 'utf8')) as {
    profile: Account;
    contact: Account & { newEmail: string; newPhone: string };
    security: Account;
  };
}

test('live settings: profile, preferences and sessions', async ({ page, browser }) => {
  test.skip(!fixture, 'Run the local browser harness with --settings.');
  const { profile: account } = await settingsFixture();
  await signIn(page, account.email, account.password);
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(page.getByText(account.email, { exact: true })).toBeVisible();
  await expect(page.getByText(account.phone, { exact: true })).toBeVisible();
  await expect(page.getByText('Verified', { exact: true })).toHaveCount(2);
  await page.getByRole('textbox', { name: 'Display name' }).fill('Updated Library User');
  await page.getByRole('button', { name: 'Save display name' }).click();
  await expect(page.getByText('Display name saved.')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('textbox', { name: 'Display name' })).toHaveValue(
    'Updated Library User',
  );

  await page.getByRole('link', { name: 'Preferences', exact: true }).click();
  await page.getByRole('combobox', { name: 'Theme', exact: true }).selectOption('dark');
  await page.getByRole('combobox', { name: 'AI answer language', exact: true }).selectOption('hi');
  await page.getByRole('button', { name: 'Save preferences' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.reload();
  await expect(page.getByRole('combobox', { name: 'AI answer language', exact: true })).toHaveValue(
    'hi',
  );
  await expect(page.getByRole('combobox', { name: 'Theme', exact: true })).toHaveValue('dark');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('combobox', { name: 'Theme', exact: true }).focus();
  await expect(page.getByRole('combobox', { name: 'Theme', exact: true })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  const other = await browser.newContext();
  try {
    const second = await other.newPage();
    await signIn(second, account.email, account.password);
    await expect(second.locator('html')).toHaveAttribute('data-theme', 'dark');
    await page.getByRole('link', { name: 'Security', exact: true }).click();
    await expect(page.getByText('Current session', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Revoke session', exact: true }).click();
    await page.getByRole('button', { name: 'Confirm sign out' }).click();
    await expect(
      page.getByRole('button', { name: 'Sign out of all other sessions' }),
    ).toBeDisabled();
    await second.reload();
    await expect(second).toHaveURL(/\/sign-in$/);
    await signIn(second, account.email, account.password);
    await page.getByRole('button', { name: 'Refresh sessions' }).click();
    await page.getByRole('button', { name: 'Sign out of all other sessions' }).click();
    await page.getByRole('button', { name: 'Confirm sign out' }).click();
    await expect(
      page.getByRole('button', { name: 'Sign out of all other sessions' }),
    ).toBeDisabled();
    await second.reload();
    await expect(second).toHaveURL(/\/sign-in$/);
  } finally {
    await other.close();
  }
});

test('live settings: verified email and mobile changes', async ({ page }) => {
  test.skip(!fixture, 'Run the local browser harness with --settings.');
  const { contact: account } = await settingsFixture();
  await signIn(page, account.email, account.password);
  async function changeContact(kind: 'email' | 'mobile', destination: string, purpose: string) {
    await page.goto('/settings');
    await page.getByRole('button', { name: `Change ${kind}`, exact: true }).click();
    await page
      .getByLabel(kind === 'email' ? 'New email address' : 'New mobile number')
      .fill(destination);
    await page.getByLabel('Current password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Send verification code' }).click();
    await page.getByLabel('Verification code').fill(await otp(purpose));
    await expect(page.getByRole('button', { name: /Resend in/ })).toBeDisabled();
    await page.getByLabel('Current password', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: 'Verify new contact' }).click();
    await expect(page).toHaveURL(/\/sign-in$/);
    expect(
      (await page.context().cookies()).some((cookie) => cookie.name === 'docuflow_refresh_token'),
    ).toBe(false);
  }

  await changeContact('email', account.newEmail, 'email_change');
  await signIn(page, account.newEmail, account.password);
  await changeContact('mobile', account.newPhone, 'phone_change');
  await signIn(page, account.newEmail, account.password);
  await page.goto('/settings');
  await expect(page.getByText(account.newEmail, { exact: true })).toBeVisible();
  await expect(page.getByText(account.newPhone, { exact: true })).toBeVisible();
  await expect(page.getByText('Verified', { exact: true })).toHaveCount(2);
});

test('live settings: password change and guarded account deletion', async ({ page, request }) => {
  test.skip(!fixture, 'Run the local browser harness with --settings.');
  const { security: account } = await settingsFixture();
  await signIn(page, account.email, account.password);
  await page.goto('/settings/security');
  const replacementPassword = `Reset-${randomUUID()}`;
  await page.getByLabel('Current password', { exact: true }).fill(account.password);
  await page.getByLabel('New password', { exact: true }).fill(replacementPassword);
  await page.getByLabel('Confirm new password', { exact: true }).fill(replacementPassword);
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  const headers = await signIn(page, account.email, replacementPassword);

  const attachment = await request.post('/api/v1/documents/upload', {
    headers,
    multipart: {
      file: {
        name: 'delete-prerequisite.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('%PDF-1.7 synthetic test'),
      },
    },
  });
  expect(attachment.status()).toBe(201);
  const documentId = (await attachment.json()).document_id as string;

  async function confirmDeletion() {
    await page.goto('/settings/account');
    await page.getByRole('button', { name: 'Delete account', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Permanently delete your account?' });
    await expect(dialog.getByRole('link', { name: 'Manage documents' })).toBeVisible();
    await dialog.getByLabel('Current password', { exact: true }).fill(replacementPassword);
    await dialog.getByLabel('Type DELETE MY ACCOUNT').fill('DELETE MY ACCOUNT');
    await dialog.getByRole('button', { name: 'Permanently delete account' }).click();
    return dialog;
  }

  const blocked = await confirmDeletion();
  await expect(blocked.getByRole('alert')).toHaveText(/Delete your documents and resolve/);
  const refreshed = await page.request.post('/api/v1/auth/refresh', { headers: origin });
  expect(refreshed.status()).toBe(200);
  const deletion = await request.delete(`/api/v1/documents/${documentId}`, {
    headers: {
      ...origin,
      Authorization: `Bearer ${(await refreshed.json()).access_token as string}`,
    },
  });
  expect(deletion.status()).toBe(200);
  await confirmDeletion();
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(
    (await page.context().cookies()).some((cookie) => cookie.name === 'docuflow_refresh_token'),
  ).toBe(false);
  await page.goto('/settings');
  await expect(page).toHaveURL(/\/sign-in$/);
});
