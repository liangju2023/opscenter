export const environments = {dev:'开发',test:'测试',stage:'预发',prod:'生产'}
export type Env = keyof typeof environments
export const states = {
  pending:'待审批', approved:'待执行', running:'执行中', succeeded:'已成功',
  rejected:'已驳回', cancelled:'已取消', failed:'已失败', blocked:'待核查',
}
export type Status = keyof typeof states
export type App = {id:number; name:string; slug:string; repository:string}
export type Artifact = {id:number; version:string; git_sha:string; image_id:string}
export type Target = {
  id:number; environment:Env; config_hash:string; docker_context:string; current_id:number|null; artifact_id:number|null
  version:string|null; git_sha:string|null; rollback_id:number|null; rollback_version:string|null
  open_id:number|null; open_status:Status|null
}
export type Release = Artifact & {
  environment:Env; docker_context:string; status:Status; previous_version:string|null; name:string; slug:string
  requester:string; requester_id:number; reviewer:string|null; note:string; rollback:boolean
  created_at:string; updated_at:string; config_hash:string; repository:string
}
export type Details = Release & {
  logs:{id:number; actor:string|null; message:string; created_at:string}[]
}
export const buildStates = {queued:'排队中',running:'构建中',succeeded:'已成功',failed:'已失败',cancelled:'已取消'}
export type Build = {
  id:number; branch:string; status:keyof typeof buildStates; git_sha:string|null; message:string
  requester:string|null; version:string|null; created_at:string; updated_at:string
}
export type Source = {
  branch:string; revision:number; auto_build:boolean; local_only:boolean; last_check:string|null; issue:string|null
}
export type Dashboard = {
  source:Source|null; builds:Build[]
  apps:App[]; targets:Target[]; artifacts:Artifact[]; items:Release[]
  page:number;pages:number;total:number
}
export const stamp = (value:string)=>new Date(value).toLocaleString('zh-CN',{hour12:false})
