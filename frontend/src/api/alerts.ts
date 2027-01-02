export type Metric = 'cpu' | 'memory' | 'disk' | 'timeout'
export const labels = {cpu:'CPU 使用率', memory:'内存使用率', disk:'磁盘占用率', timeout:'采集中断'}
export const states = {all:'全部', pending:'待处理', claimed:'处理中', recovered:'已恢复', closed:'已关闭'}
export type State = keyof typeof states
export type Rules = Record<Metric, number> & {
  version:number; consecutive:number; changed_at:string; editor:string|null
}
export type Incident = {
  id:number; asset_id:number; name:string; ip:string; environment:string; metric:Metric
  threshold:number; observed:number; hits:number; triggered_at:string; last_hit:string
  recovered_at:string|null; closed_at:string|null; owner_id:number|null; owner:string|null
  state:Exclude<State,'all'>; version:number
}
export type Analysis = {
  request_id:string; summary:string; model:string; version:number; last_hit:string
  possible_causes:{reason:string; evidence:string[]}[]; suggested_checks:string[]; missing_information:string[]
}
export type Detail = Incident & {
  facts:Record<string,string>; check:string; analysis_enabled:boolean
  events:{id:number; action:string; note:string; actor:string|null; created_at:string}[]
}
export type Listing = {
  items:Incident[]; counts:Partial<Record<State,number>>; rules:Rules
  page:number; pages:number; monitored:number
}
export function stamp(value:string) {
  return new Date(value).toLocaleString('zh-CN',{hour12:false})
}
export function reading(item:Incident) {
  return item.metric==='timeout' ? item.observed+' 秒' : item.observed.toFixed(1)+'%'
}
