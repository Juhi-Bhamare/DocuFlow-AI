import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { AnswerMarkdown } from './answer-markdown';
import { retryStatus } from './chat-state';
import type { Turn } from './stream';

it('reconciles an interrupted submission using the authoritative turn position', () => {
  const first: Turn = {
    turn_number: 1,
    question: 'Question?',
    answer: 'Local answer',
    status: 'answered',
    sources: [],
    created_at: '2026-01-01T00:00:00Z',
  };
  expect(retryStatus([], { question: 'Question?', expected: 0 })).toBe('retry');
  expect(retryStatus([first], { question: 'Question?', expected: 0 })).toBe('saved');
  expect(retryStatus([first], { question: 'Different question?', expected: 0 })).toBe('changed');
});

it('renders tables and code while blocking model HTML, links and remote images', () => {
  const source = [
    '| Name | Value |',
    '| --- | --- |',
    '| One | Two |',
    '',
    '```html',
    '<script>alert("code")</script>',
    '```',
    '',
    '<script>alert("raw")</script>',
    '',
    '![tracking](https://example.com/pixel)',
    '',
    '[link](javascript:alert%281%29) https://example.com',
  ].join('\n');
  const html = renderToStaticMarkup(createElement(AnswerMarkdown, { text: source }));
  expect(html).toContain('<table>');
  expect(html).toContain('&lt;script&gt;');
  expect(html).not.toMatch(/<script|<img|href=|src=/);
});
