export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || '/backend'
).replace(/\/+$/, '');

export function getApiUrl(path: string): string {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${cleanPath}`;
}

export async function readApiResponse(response: Response) {
  // A failed proxy can return HTML or plain text instead of FastAPI JSON.
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error(`RepoPilot could not reach the API (HTTP ${response.status}). Check the backend connection and retry.`);
  }
  const data = await response.json();
  if (!response.ok) {
    const message = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    throw new Error(message || `RepoPilot request failed (HTTP ${response.status}).`);
  }
  return data;
}

export async function readAnswerStream(response: Response, progress: (text: string, status: string) => void) {
  if (!response.ok || !response.headers.get('content-type')?.includes('text/event-stream')) {
    return readApiResponse(response);
  }
  if (!response.body) throw new Error('The response stream is missing.');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '', draft = '', status = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error('The answer was interrupted. Please retry.');
      pending += value;
      const lines = pending.split('\n');
      pending = lines.pop() || '';
      for (const line of lines) {
        if (!line.startsWith('data:')) continue;
        const event = JSON.parse(line.slice(5));
        if (event.type === 'error') throw new Error(event.message);
        if (event.type === 'done' && event.answer) return event;
        if (event.type === 'status') status = event.message;
        if (event.type === 'token') draft += event.text;
        progress(draft, status);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
