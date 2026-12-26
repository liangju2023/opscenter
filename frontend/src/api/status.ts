export type Result = 'ok' | 'failed' | 'unknown' | 'checking'

export async function probe(path: 'health' | 'ready'): Promise<Result> {
  try {
    const response = await fetch('/api/v1/' + path, {
      cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    })
    const data = await response.json()
    if (path === 'health') return response.ok && data.status === 'ok' ? 'ok' : 'failed'
    if (response.ok && data.database === true) return 'ok'
    if (response.status === 503 && data.database === false) return 'failed'
  } catch {
    // A failed proxy request gives no information about PostgreSQL itself.
  }
  return path === 'ready' ? 'unknown' : 'failed'
}
