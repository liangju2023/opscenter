export type Summary = {
  admins:number; sessions:number; failures:number; grants:number; expiring:number
  warnings:{target:string; failures:number; latest:string}[]
}
export const categories = {
  all:'全部类型',login:'登录与退出',account:'账号管理',asset:'资产变更',
  ssh:'SSH 操作',grant:'终端授权',alert:'告警处理',release:'应用发版',analysis:'AI 分析',
}
export type SecurityEvents = {
  items:{
    id:string; created_at:string; category:keyof typeof categories; actor:string; action:string; target:string
    reason:string|null; environment:string|null; group_name:string|null; login_name:string|null; expires_at:string|null
  }[]
  page:number; pages:number; total:number
}
type Scope = { asset_id:number; environment:string; group_name:string; name:string; login_name:string }
export type TerminalAccess = {
  grant_id:number; revision:string; login_name:string; port:number; expires_at:string
}
export type AccessList = {
  operators:{id:number;username:string}[]
  assets:(Scope & {ip:string;version:number;revision:string;port:number})[]
  items:(Scope & {id:number;username:string;issuer:string;reason:string;expires_at:string;expiring:boolean})[]
}
