import { readFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { expect, test } from '@playwright/test';

const fixture = process.env.DOCUFLOW_DOCUMENT_FIXTURE;

test('parallel private uploads through Vite remain isolated and registered', async ({
  request,
}) => {
  test.skip(!fixture, 'Run the document harness.');
  if (!fixture) throw new Error('Missing fixture.');
  const [, account] = JSON.parse(await readFile(fixture, 'utf8')) as {
    email: string;
    password: string;
  }[];
  if (!account) throw new Error('Missing synthetic upload account.');
  const origin = { Origin: 'http://127.0.0.1:5173' };
  const login = await request.post('/api/v1/auth/login', {
    headers: origin,
    data: { email: account.email, password: account.password, remember_me: false },
  });
  expect(login.status()).toBe(200);
  const headers = {
    ...origin,
    Authorization: `Bearer ${(await login.json()).access_token as string}`,
  };
  const content = await readFile(join(dirname(fixture), 'workspace.pdf'));
  const ids = new Set<string>();
  for (let batch = 0; batch < 3; batch++) {
    const responses = await Promise.all(
      Array.from({ length: 4 }, (_, index) =>
        request.post('/api/v1/documents/upload', {
          multipart: {
            file: {
              name: `parallel-${batch}-${index}.pdf`,
              mimeType: 'application/pdf',
              buffer: content,
            },
          },
          headers,
        }),
      ),
    );
    expect(responses.map((response) => response.status())).toEqual([201, 201, 201, 201]);
    for (const response of responses) ids.add((await response.json()).document_id as string);
  }
  expect(ids.size).toBe(12);
  const listed = await request.get('/api/v1/documents?limit=100', { headers });
  expect(listed.ok()).toBe(true);
  const items = (await listed.json()).items as { document_id: string }[];
  expect(items.filter((item) => ids.has(item.document_id))).toHaveLength(12);
});
