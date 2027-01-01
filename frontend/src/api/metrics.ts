export type Host = {
  id: number
  name: string
  ip: string
  os: string
  lifecycle: string
  environment: string
  paired: boolean
  last_seen: string | null
  fresh: boolean
}
export type HostSample = {
  sampled_at: string
  cpu: number
  cores: number
  memory_total: number
  memory_available: number
  disk_total: number
  disk_free: number
  interface: string
  rx: number | null
  tx: number | null
}
export type Dashboard = { hosts: Host[]; samples: HostSample[]; now: string }
export type Metric = 'cpu' | 'memory' | 'disk' | 'traffic'
export function reading(sample: HostSample) {
  return {
    ...sample, time: Date.parse(sample.sampled_at),
    memory: 100 * (1 - sample.memory_available / sample.memory_total),
    disk: 100 * (1 - sample.disk_free / sample.disk_total),
  }
}
export type Reading = ReturnType<typeof reading>
export function volume(bytes: number) {
  const i = Math.max(0, Math.min(5, Math.floor(Math.log2(bytes || 1)/10)))
  return Number((bytes / 1024 ** i).toFixed(1)) + ' ' + ['B','KiB','MiB','GiB','TiB','PiB'][i]
}
export function clock(time: number) {
  return new Date(time).toTimeString().slice(0,8)
}
