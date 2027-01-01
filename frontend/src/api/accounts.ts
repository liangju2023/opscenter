export type Role = 'admin' | 'viewer' | 'operator'
export type User = { id: number; username: string; role: Role }
export type Session = { setup: boolean; user: User | null }
export type Member = User & { enabled: boolean; created_at: string; last_login: string | null }
export type Audit = { id: number; actor: string; target: string; action: string; created_at: string }
export const roleName = { admin: '管理员', viewer: '查看者', operator: '运维员' }
export const usernamePattern = '[A-Za-z0-9_][A-Za-z0-9_.\\-]{2,31}'

export async function request<T>(path: string, body?: object, method = body ? 'POST' : 'GET'): Promise<T> {
  let res: Response
  try {
    res = await fetch('/api/v1/' + path, {
      method, credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-OpsCenter': '1' },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(15000),
    })
  } catch {
    throw new Error('连接失败，请检查网络后重试')
  }
  if (res.status === 401 && path !== 'auth/login') window.dispatchEvent(new Event('session-expired'))
  if (res.status === 429) throw new Error('操作过于频繁，请稍后再试')
  const data = await res.json().catch(() => null)
  if (!res.ok || !data) throw new Error(data?.detail || '服务暂时不可用，请稍后重试')
  return data
}
