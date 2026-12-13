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
