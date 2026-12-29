export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

/** FastAPI sends either a sentence or a list of field problems. */
function explain(body: any, status: number): string {
  const d = body?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map(e => `${(e.loc || []).filter((x: any) => x !== 'body').join('.')}: ${e.msg}`).join('; ')
  return `The request failed (HTTP ${status}).`
}

export async function request<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let r: Response
  try {
    r = await fetch(path, {
      method,
      headers: body !== undefined && !form ? { 'Content-Type': 'application/json' } : undefined,
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('Cannot reach the backend. Check that it is running.', 0)
  }
  const data = await r.json().catch(() => null)
  if (r.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event('ytai:signed-out'))
  if (!r.ok) throw new ApiError(explain(data, r.status), r.status)
  return data as T
}

async function picture(path: string, body: unknown): Promise<Blob> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new ApiError(explain(await r.json().catch(() => null), r.status), r.status)
  return r.blob()
}

export const api = {
  picture,
  get: <T = any>(path: string) => request<T>('GET', path),
  post: <T = any>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T = any>(path: string, body?: unknown) => request<T>('PUT', path, body),
  patch: <T = any>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  del: <T = any>(path: string) => request<T>('DELETE', path),
}
