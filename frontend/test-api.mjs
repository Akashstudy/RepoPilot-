import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getApiUrl, readApiResponse } from './src/lib/api.ts';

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
