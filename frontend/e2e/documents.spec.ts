import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

type Account = { email: string; password: string };
const fixture = process.env.DOCUFLOW_DOCUMENT_FIXTURE;
const filename = 'scanned_balanced_invoice.pdf';
const pdf = resolve('..', 'tests', 'fixtures', 'scanned_invoices', filename);

async function signIn(page: Page, account: Account) {
  await page.goto('/sign-in');
  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  const response = page.waitForResponse(
    (candidate) =>
      candidate.url().endsWith('/auth/login') && candidate.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  const result = await response;
  expect(result.status()).toBe(200);
  return (await result.json()).access_token as string;
}

test('live PDF management, English OCR, indexing and account isolation', async ({
  page,
  browser,
  request,
}) => {
  test.skip(!fixture, 'Run the local harness with --documents.');
  test.setTimeout(210000);
  if (!fixture) throw new Error('Missing fixture.');
  const [owner, other] = JSON.parse(await readFile(fixture, 'utf8')) as [Account, Account];
  const access = await signIn(page, owner);
  await expect(page.getByRole('heading', { name: 'Welcome, Library' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Your workspace is ready' })).toBeVisible();
  await page.getByRole('link', { name: 'Upload PDFs', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Documents', exact: true })).toBeVisible();

  const chooser = page.getByLabel('PDF files');
  await chooser.setInputFiles([
    { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('invalid') },
    {
      name: 'too-large.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.alloc(10 * 1024 * 1024 + 1),
    },
  ]);
  await expect(page.getByText('Only PDF files are supported.')).toBeVisible();
  await expect(page.getByText('This PDF exceeds the 10 MiB limit.')).toBeVisible();

  const data = await readFile(pdf);
  await chooser.setInputFiles([
    { name: filename, mimeType: 'application/pdf', buffer: data },
    { name: 'corrupt.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\ninvalid') },
  ]);
  await expect(page.getByRole('status').filter({ hasText: '2 documents' })).toBeVisible();
  const search = page.getByRole('searchbox', { name: 'Search document names' });
  await search.fill('scanned');
  await expect(page.getByRole('status').filter({ hasText: '1 document' })).toBeVisible();
  await page.getByRole('button', { name: 'Grid view' }).click();
  await page.setViewportSize({ width: 375, height: 812 });
  await search.focus();
  await expect(search).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.getByRole('link', { name: new RegExp(filename) }).click();
  await expect(page.getByRole('heading', { name: filename })).toBeVisible();
  const detailUrl = page.url();
  const id = new URL(detailUrl).pathname.split('/').at(-1)!;
  const apiUrl = `/api/v1/documents/${id}`;
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download PDF' }).click();
  const saved = await download;
  expect(saved.suggestedFilename()).toBe(filename);
  expect((await readFile((await saved.path())!)).equals(data)).toBe(true);
  await expect(page.getByLabel('OCR language')).toHaveValue('eng');
  await page.getByRole('button', { name: 'Process PDF', exact: true }).click();
  await expect(page.getByText('ocr', { exact: true })).toBeVisible({ timeout: 110000 });
  await page.getByRole('button', { name: 'Build index' }).click();
  await expect(page.getByRole('link', { name: 'Open document workspace' })).toBeVisible({
    timeout: 95000,
  });

  const headers = { Authorization: `Bearer ${access}`, Origin: 'http://127.0.0.1:5173' };
  const conversation = await request.post(apiUrl + '/conversations', {
    headers,
    data: { title: 'Synthetic source discussion' },
  });
  expect(conversation.status()).toBe(201);
  await page.getByRole('link', { name: 'Open document workspace' }).click();
  const workspaceTabs = page.getByRole('group', { name: 'Choose workspace view' });
  await expect(workspaceTabs).toBeVisible();
  await workspaceTabs.getByRole('button', { name: 'Assistant', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Synthetic source discussion' })).toBeVisible();

  const separate = await browser.newContext();
  try {
    const visitor = await separate.newPage();
    const token = await signIn(visitor, other);
    const foreign = await request.get(apiUrl + '/download', {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(foreign.status()).toBe(404);
    await visitor.goto('/documents');
    await expect(visitor.getByRole('heading', { name: 'No documents yet' })).toBeVisible();
    await visitor.goto(detailUrl);
    await expect(
      visitor.getByText('This document is unavailable or you no longer have access.'),
    ).toBeVisible();
  } finally {
    await separate.close();
  }

  await page.getByRole('link', { name: 'Back to document details' }).click();
  await page.getByRole('button', { name: 'Delete document' }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete this document?' });
  await expect(dialog.getByText(/deletes all associated conversations/)).toBeVisible();
  await dialog.getByRole('button', { name: 'Confirm deletion' }).click();
  await expect(page).toHaveURL(/\/documents$/);
  expect((await request.get(apiUrl + '/conversations', { headers })).status()).toBe(404);

  await page.getByRole('link', { name: /corrupt.pdf/ }).click();
  await page.getByRole('button', { name: 'Process PDF', exact: true }).click();
  await expect(
    page.getByText('The last processing attempt failed.', { exact: false }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Retry processing' })).toBeVisible();
  // Revoke the real cookie while leaving the tab mounted to simulate session invalidation.
  expect(
    await page.evaluate(
      async () => (await fetch('/api/v1/auth/logout', { method: 'POST' })).status,
    ),
  ).toBe(200);
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
});
