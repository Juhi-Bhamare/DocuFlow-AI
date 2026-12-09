import { readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

type Account = { email: string; password: string };
const fixture = process.env.DOCUFLOW_DOCUMENT_FIXTURE;
const question = 'What is the launch date of the Orion community garden project?';

async function signIn(page: Page, account: Account) {
  await page.goto('/sign-in');
  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  const pending = page.waitForResponse((res) => res.url().endsWith('/auth/login'));
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  const login = await pending;
  expect(login.status()).toBe(200);
  await expect(page).toHaveURL(/\/workspace$/);
  return {
    Authorization: `Bearer ${(await login.json()).access_token as string}`,
    Origin: 'http://127.0.0.1:5173',
  };
}

test('authenticated PDF, live Qwen3, validated citations and conversation lifecycle', async ({
  page,
  browser,
  request,
}) => {
  test.skip(!fixture, 'Run the document harness.');
  test.setTimeout(240000);
  if (!fixture) throw new Error('Missing fixture.');
  const [owner, other] = JSON.parse(await readFile(fixture, 'utf8')) as [Account, Account];
  const headers = await signIn(page, owner);
  const root = '/api/v1/documents';
  const bytes = await readFile(join(dirname(fixture), 'workspace.pdf'));
  const uploaded = await request.post(root + '/upload', {
    headers,
    multipart: {
      file: { name: 'orion-workspace.pdf', mimeType: 'application/pdf', buffer: bytes },
    },
  });
  expect(uploaded.status()).toBe(201);
  const id = (await uploaded.json()).document_id as string;
  const base = `${root}/${id}`;
  expect((await request.post(base + '/process?language=eng', { headers })).ok()).toBe(true);
  expect((await request.post(base + '/index', { headers })).ok()).toBe(true);
  await page.getByRole('link', { name: 'Documents', exact: true }).click();
  await page.getByRole('link', { name: /orion-workspace.pdf/ }).click();
  await page.getByRole('link', { name: 'Open document workspace' }).click();
  await expect(page.getByRole('img', { name: 'Rendered PDF page 1' })).toBeVisible({
    timeout: 20000,
  });
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByRole('img', { name: 'Rendered PDF page 2' })).toBeVisible();
  await page.getByRole('button', { name: 'Zoom in' }).click();
  await expect(page.getByText('125%', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Previous page' }).click();
  await expect(page.getByRole('img', { name: 'Rendered PDF page 1' })).toBeVisible();

  await page.getByRole('button', { name: 'New conversation' }).click();
  await expect(page.getByRole('heading', { name: 'New conversation', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Rename', exact: true }).click();
  await page.getByLabel('Conversation title').fill('Garden planning');
  await page.getByRole('button', { name: 'Save title' }).click();
  await expect(page.getByRole('heading', { name: 'Garden planning' })).toBeVisible();
  const chatId = new URL(page.url()).searchParams.get('chat');
  expect(chatId).toBeTruthy();
  const chatPath = `${base}/conversations/${chatId}`;
  const input = page.getByRole('textbox', { name: 'Ask a question' });
  async function ask(text: string) {
    await input.fill(text);
    await input.press('Enter');
  }

  async function count() {
    const response = await request.get(chatPath, { headers });
    expect(response.status()).toBe(200);
    return (await response.json()).turn_count as number;
  }

  const provider = join(dirname(fixture), 'workspace-provider');
  await writeFile(provider, 'fail');
  try {
    await ask(question);
    await expect(page.getByText(/Local AI is unavailable or busy/)).toBeVisible();
    expect(await count()).toBe(0);
  } finally {
    await rm(provider, { force: true });
  }

  await page.evaluate(() => {
    const observed = new MutationObserver(() => {
      if (document.querySelector('.chat-preview')) {
        document.documentElement.dataset.sawWorkspacePreview = 'yes';
        observed.disconnect();
      }
    });
    observed.observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await page.getByRole('button', { name: 'Retry question' }).click();
  await expect(page.getByRole('button', { name: 'Copy answer 1' })).toBeVisible({ timeout: 95000 });
  await expect(page.locator('html')).toHaveAttribute('data-saw-workspace-preview', 'yes');
  await expect(page.getByText(/2031/).first()).toBeVisible();
  const citation = page.getByRole('button', { name: /^S[0-9]+ .* Page 2$/i }).first();
  await citation.click();
  await expect(page.getByRole('img', { name: 'Rendered PDF page 2' })).toBeVisible();
  expect(await count()).toBe(1);

  const external = await request.post(chatPath + '/turns', {
    headers,
    data: { question: 'Which committee coordinates seed distribution?', expected_turn_count: 1 },
  });
  expect(external.status()).toBe(201);
  await ask('What is the source for that detail?');
  await expect(page.getByText(/latest saved messages/)).toBeVisible({ timeout: 25000 });
  await expect(page.getByRole('button', { name: 'Copy answer 2' })).toBeVisible();
  expect(await count()).toBe(2);

  const separate = await browser.newContext();
  try {
    const visitor = await separate.newPage();
    const otherHeaders = await signIn(visitor, other);
    expect((await request.get(chatPath, { headers: otherHeaders })).status()).toBe(404);
    await visitor.goto(`/documents/${id}/workspace?chat=${chatId}`);
    await expect(
      visitor.getByText('This document is unavailable or you no longer have access.'),
    ).toBeVisible();
  } finally {
    await separate.close();
  }

  await page.getByRole('button', { name: 'New conversation' }).click();
  await expect(page.getByRole('heading', { name: 'New conversation', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Copy answer 1' })).toHaveCount(0);
  const cancelledId = new URL(page.url()).searchParams.get('chat');
  expect(cancelledId).toBeTruthy();
  await writeFile(provider, 'hold');
  try {
    await ask(question);
    const reached = join(dirname(fixture), 'workspace-hold-reached');
    await expect.poll(async () => readFile(reached, 'utf8').catch(() => '')).toBe('yes');
    await expect(page.getByRole('button', { name: 'Send', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: 'Stop', exact: true }).click();
    await expect(page.getByText('Generation stopped.')).toBeVisible();
    const returned = join(dirname(fixture), 'workspace-hold-returned');
    await expect.poll(async () => readFile(returned, 'utf8').catch(() => '')).toBe('yes');
    const cancelled = await request.get(`${base}/conversations/${cancelledId}`, { headers });
    expect(cancelled.status()).toBe(200);
    expect((await cancelled.json()).turn_count).toBe(0);
  } finally {
    await rm(provider, { force: true });
  }
  await page.getByRole('button', { name: 'Delete conversation', exact: true }).click();
  await page.getByRole('button', { name: 'Confirm conversation deletion' }).click();
  await expect(page.getByRole('heading', { name: 'Garden planning' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Copy answer 2' })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Copy answer 2' })).toBeVisible();
  await expect(page.getByRole('button', { name: /^S[0-9]+ .* Page 2$/i }).first()).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.getByRole('button', { name: 'Assistant', exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page
    .getByRole('button', { name: /^S[0-9]+ .* Page 2$/i })
    .first()
    .click();
  await expect(page.getByRole('img', { name: 'Rendered PDF page 2' })).toBeVisible();
  expect(
    await page.evaluate(
      async () => (await fetch('/api/v1/auth/logout', { method: 'POST' })).status,
    ),
  ).toBe(200);
  await page.reload();
  await expect(page).toHaveURL(/\/sign-in$/);
});
