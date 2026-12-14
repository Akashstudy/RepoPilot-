import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getApiUrl, readApiResponse, readAnswerStream } from './src/lib/api.ts';

test('browser calls use a relative proxy path by default', () => {
  assert.equal(getApiUrl('ask'), '/backend/ask');
  assert.equal(getApiUrl('/api/status'), '/backend/api/status');
});

test('proxy failures show an HTTP status instead of a JSON parse error', async () => {
  await assert.rejects(readApiResponse(new Response('Bad gateway', { status: 502 })), /HTTP 502/);
});

test('FastAPI validation details reach the user', async () => {
  const response = Response.json({ detail: [{ msg: 'Enter a valid URL' }] }, { status: 422 });
  await assert.rejects(readApiResponse(response), /Enter a valid URL/);
});

test('successful JSON responses retain the answer and citations', async () => {
  const data = { answer: 'Hello', citations: [] };
  assert.deepEqual(await readApiResponse(Response.json(data)), data);
});

test('SSE updates survive split lines and multibyte characters', async () => {
  const stream = new ReadableStream({
    start(controller) {
      const data = 'data: {"type":"token","text":"✓"}\n\ndata: {"type":"done","answer":"✓"}\n\n';
      for (const byte of new TextEncoder().encode(data)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    }
  });
  const drafts = [];
  const result = await readAnswerStream(new Response(stream, {headers: {'Content-Type':'text/event-stream'}}),
    text => drafts.push(text));
  assert.equal(result.answer, '✓');
  assert.deepEqual(drafts, ['✓']);
});

test('truncated drafts are never accepted as completed answers', async () => {
  const response = new Response('data: {"type":"token","text":"draft"}\n\n',
    {headers: {'Content-Type':'text/event-stream'}});
  await assert.rejects(readAnswerStream(response, () => {}), /interrupted/);
});
