import type { TerminalAccess } from './security'

export const environments = ['生产','预发','测试','开发','其他'] as const
export const lifecycles = ['使用中','维护中','已下线'] as const
export type Entry = {
  name: string
  ip: string
  environment: typeof environments[number]
  lifecycle: typeof lifecycles[number]
  group_name: string
  service: string
  owner: string
  os: string
  notes: string
}
export type AssetRow = Omit<Entry,'notes'> & { id: number }
export type AssetDetail = Entry & {
  id: number
  terminal?: TerminalAccess | null
  version: number
  created_at: string
  updated_at: string
  events: { id: number; action: string; created_at: string; actor: string }[]
}
export type Inventory = {
  groups: { name: string; count: number }[]
  items: AssetRow[]
  total: number
  page: number
  size: number
}
export type ImportResult = { errors: string[]; count: number; preview: Entry[]; imported: boolean }

export function blank(group: string, env: string): Entry {
  return {
    name: '', ip: '', group_name: group || '未分组', service: '', owner: '', os: '', notes: '',
    environment: environments.find(e => e === env) ?? '生产', lifecycle: '使用中',
  }
}

export function template() {
  const csv = '\uFEFF资产名称,IP 地址,环境,分组,所属服务,负责人,操作系统,状态,备注\r\n'
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}))
  link.download = '服务器资产导入模板.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
