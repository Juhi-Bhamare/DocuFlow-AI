import { expect, it } from 'vitest';
import { readEvents } from './stream';

function chunks(text: string) {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
}

it('decodes split Unicode and CRLF frames through a terminal event', async () => {
  const output = [];
  for await (const event of readEvents(
    chunks(
      'event: preview\r\ndata: {"answer":"Café","provisional":true}\r\n\r\n' +
        'event: error\ndata: {"message":"Unavailable","status_code":503}\n\n',
    ),
  ))
    output.push(event);
  expect(output).toEqual([
    { event: 'preview', data: { answer: 'Café', provisional: true } },
    { event: 'error', data: { message: 'Unavailable', status_code: 503 } },
  ]);
});

it('rejects EOF without a final or error event', async () => {
  const stream = readEvents(chunks('event: phase\ndata: {"stage":"retrieving"}\n\n'));
  expect((await stream.next()).value).toEqual({ event: 'phase', data: { stage: 'retrieving' } });
  await expect(stream.next()).rejects.toMatchObject({ code: 'invalid_stream' });
});

it('cancels the upstream reader when the consumer stops', async () => {
  let cancelled = false;
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(
        new TextEncoder().encode('event: phase\ndata: {"stage":"generating"}\n\n'),
      );
    },
    cancel() {
      cancelled = true;
    },
  });
  const stream = readEvents(body);
  await stream.next();
  await stream.return(undefined);
  expect(cancelled).toBe(true);
});
