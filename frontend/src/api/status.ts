import { computed, onMounted, onUnmounted, ref } from 'vue'

export const services = [
  { id: 'web', name: '前端页面', tech: 'Vue 3', icon: 'monitor', path: '/', test: '检查首页能否加载，并确认应用挂载点存在。' },
  { id: 'api', name: '后端接口', tech: 'FastAPI', icon: 'server', path: '/api/v1/health', test: '请求健康检查接口，确认 API 进程能够正常响应。' },
  { id: 'db', name: '数据库', tech: 'PostgreSQL', icon: 'database', path: '/api/v1/ready', test: '通过后端执行 SELECT 1，检查数据库是否接受查询。' },
] as const

export type Service = typeof services[number]
export type Result = 'ok' | 'failed' | 'unknown'
export type Reading = { status: Result; ms: number; code: number }
export type Sample = { time: number; manual: boolean; readings: Record<Service['id'], Reading> }
export const labels = { ok: '正常', failed: '异常', unknown: '未知' }

async function probe(service: Service): Promise<Reading> {
  const start = performance.now()
  let status: Result = service.id === 'db' ? 'unknown' : 'failed'
  let code = 0
  try {
    const response = await fetch(service.path, { cache: 'no-store', signal: AbortSignal.timeout(8000) })
    code = response.status
    if (service.id === 'web') {
      if (response.ok && (await response.text()).includes('id="app"')) status = 'ok'
    } else {
      const data = await response.json()
      if (service.id === 'api') {
        if (response.ok && data.status === 'ok') status = 'ok'
      } else if (response.ok && data.database === true) {
        status = 'ok'
      } else if (code === 503 && data.database === false) {
        status = 'failed'
      }
    }
  } catch {
    // A network error does not establish whether PostgreSQL is down.
  }
  return { status, ms: Math.round(performance.now() - start), code }
}

export function save(key: string, data: unknown) {
  try { localStorage.setItem('opscenter:' + key, JSON.stringify(data)) } catch { /* Private mode */ }
}

export function load<T>(key: string, fallback: T): T {
  try { return JSON.parse(localStorage.getItem('opscenter:' + key) ?? 'null') ?? fallback }
  catch { return fallback }
}

export const intervals = [10, 30, 60, 0]
export const historyLimit = 720

function initialHistory(key: string): Sample[] {
  const items = load<Sample[]>(key, [])
  if (!Array.isArray(items)) return []
  return items.filter(item => Number.isFinite(item?.time) && services.every(({ id }) => {
    const row = item.readings?.[id]
    return row && Object.hasOwn(labels, row.status) && Number.isFinite(row.ms)
  })).slice(0, historyLimit)
}

export function useMonitor(userId: number) {
  const key = 'samples:v2:' + userId
  const history = ref(initialHistory(key))
  const interval = ref(load<number>('interval', 30))
  if (!intervals.includes(interval.value)) interval.value = 30
  const checking = ref(false)
  const current = ref<Sample>()
  const total = computed(() => services.filter(({id}) => current.value?.readings[id].status === 'ok').length)
  let timer: number | undefined
  let active = true

  function schedule() {
    clearTimeout(timer)
    if (active && !document.hidden && interval.value && !checking.value) {
      timer = window.setTimeout(() => refresh(), interval.value * 1000)
    }
  }
  async function refresh(manual = false) {
    if (checking.value) return
    checking.value = true
    clearTimeout(timer)
    const [web, api, db] = await Promise.all(services.map(probe))
    const sample = { time: Date.now(), manual, readings: { web, api, db } }
    current.value = sample
    history.value = [sample, ...history.value].slice(0, historyLimit)
    save(key, history.value)
    checking.value = false
    schedule()
  }
  function setIntervalSeconds(value: number) {
    interval.value = value
    save('interval', value)
    schedule()
  }
  function visibility() {
    if (!document.hidden && interval.value && Date.now() - (current.value?.time ?? 0) >= interval.value * 1000) {
      refresh()
    } else schedule()
  }
  onMounted(() => {
    refresh()
    document.addEventListener('visibilitychange', visibility)
  })
  onUnmounted(() => {
    active = false
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', visibility)
  })
  return { history, interval, checking, current, total, refresh, setIntervalSeconds }
}

export function clock(ms: number) {
  return new Date(ms).toLocaleTimeString('zh-CN', { hour12: false })
}

export function date(ms: number) {
  return new Date(ms).toLocaleDateString('sv-SE')
}
