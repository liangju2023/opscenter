<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import { request } from '../api/accounts'
import { categories, type AccessList, type SecurityEvents, type Summary } from '../api/security'
import '../security.css'

defineProps<{summary?:Summary; unavailable:boolean}>()
const emit=defineEmits<{refresh:[]}>()
const tab=ref<'events'|'grants'>('events')
const category=ref<keyof typeof categories>('all')
const q=ref('')
const days=ref(7)
const events=ref<SecurityEvents>()
const access=ref<AccessList>()
const loading=ref(false)
const error=ref('')
const notice=ref('')
const dialog=ref<HTMLDialogElement>()
const busy=ref(false)
const issue=ref('')
const account=ref(0)
const environment=ref('')
const group=ref('')
const asset=ref(0)
const minutes=ref(60)
const reason=ref('')
const environments=computed(()=>[...new Set(access.value?.assets.map(a=>a.environment))])
const groups=computed(()=>[...new Set(access.value?.assets.filter(a=>a.environment===environment.value).map(a=>a.group_name))])
const targets=computed(()=>access.value?.assets.filter(a=>a.environment===environment.value && a.group_name===group.value) ?? [])
const selected=computed(()=>targets.value.find(a=>a.asset_id===asset.value))
const ready=computed(()=>access.value?.operators.length && access.value?.assets.length)
let sequence=0
let timer:number
let debounce:number

async function load(page=1) {
  const seq=++sequence
  loading.value=true
  try {
    if (tab.value==='events') {
      const params=new URLSearchParams({category:category.value,q:q.value.trim(),days:String(days.value),page:String(page)})
      const data=await request<SecurityEvents>('security/events?'+params)
      if (seq===sequence) events.value=data
    } else {
      const data=await request<AccessList>('security/grants')
      if (seq===sequence && !dialog.value?.open) access.value=data
    }
    if (seq===sequence) error.value=''
  } catch(e) {
    if (seq===sequence) error.value=(e as Error).message
  } finally { if (seq===sequence) loading.value=false }
}
function refresh() {
  if (document.hidden || busy.value || dialog.value?.open) return
  emit('refresh')
  load(tab.value==='events'?events.value?.page:1)
}
watch([tab,category,q,days],()=>{
  sequence++
  clearTimeout(debounce)
  notice.value=''
  debounce=window.setTimeout(()=>load(),150)
})
function loginHistory() {
  tab.value='events'
  category.value='login'
  days.value=1
  q.value='登录失败'
}
function open() {
  account.value=asset.value=0
  reason.value=environment.value=group.value=issue.value=notice.value=''
  minutes.value=60
  dialog.value?.showModal()
}
async function save() {
  if (!selected.value || busy.value) return
  const {asset_id,environment,group_name,version,revision}=selected.value
  busy.value=true
  issue.value=''
  try {
    const granted=await request<{expires_at:string}>('security/grants',{
      account_id:account.value,asset_id,environment,group_name,version,revision,
      minutes:minutes.value,reason:reason.value.trim(),
    })
    dialog.value?.close()
    tab.value='grants'
    notice.value='临时授权已生效，将于 '+time(granted.expires_at)+' 到期。'
    emit('refresh')
    await load()
  } catch(e) { issue.value=(e as Error).message }
  finally { busy.value=false }
}
async function revoke(item:AccessList['items'][number]) {
  if (busy.value || !window.confirm('撤销 '+item.username+' 对 '+item.name+' 的终端权限？已打开的终端也将断开。')) return
  busy.value=true
  notice.value=''
  try {
    await request('security/grants/'+item.id,undefined,'DELETE')
    notice.value='已撤销终端授权。'
    emit('refresh')
    await load()
  } catch(e) { error.value=(e as Error).message }
  finally { busy.value=false }
}
function time(s:string) { return new Date(s).toLocaleString('zh-CN',{hour12:false}) }
onMounted(()=>{
  refresh()
  timer=window.setInterval(()=>{if (!document.hidden && !dialog.value?.open && !busy.value) load(events.value?.page)},30000)
  document.addEventListener('visibilitychange',refresh)
})
onUnmounted(()=>{
  clearInterval(timer)
  clearTimeout(debounce)
  document.removeEventListener('visibilitychange',refresh)
})
</script>

<template>
  <main class="wrap security">
    <div class="page-top">
      <div class="page-title"><h1>安全中心</h1><p>登录风险、操作审计与临时终端授权 · 每 30 秒刷新</p></div>
      <div class="actions">
        <button class="secondary" :disabled="loading || busy" @click="refresh"><Icon name="refresh" :size="16" :class="{spinning:loading}"/>刷新</button>
        <a class="secondary" href="#account"><Icon name="user" :size="16"/>账号与权限</a>
      </div>
    </div>
    <p v-if="error || unavailable || notice" class="notice" role="status">{{ error || (unavailable?'安全概览暂时无法更新。':notice) }}</p>
    <section class="panel security-totals" aria-label="安全概览">
      <div><span class="tile"><Icon name="shield" :size="22"/></span><div><small>启用的管理员</small><strong>{{ summary?.admins ?? '—' }}</strong></div></div>
      <div><span class="tile"><Icon name="monitor" :size="21"/></span><div><small>有效登录会话</small><strong>{{ summary?.sessions ?? '—' }}</strong></div></div>
      <button @click="loginHistory"><span :class="['tile',{failed:summary?.failures}]"><Icon name="key" :size="21"/></span>
        <span><small>24 小时登录失败</small><strong>{{ summary?.failures ?? '—' }}</strong></span><Icon name="right" :size="15"/></button>
      <button @click="tab='grants'"><span class="tile"><Icon name="terminal" :size="21"/></span>
        <span><small>有效终端授权</small><strong>{{ summary?.grants ?? '—' }}</strong></span><Icon name="right" :size="15"/></button>
    </section>
    <div v-if="summary?.warnings.length" class="security-warning" role="status">
      <Icon name="shield"/><div><strong>近 15 分钟多次登录失败</strong>
        <p v-for="w in summary.warnings" :key="w.target">{{ w.target }} · {{ w.failures }} 次 · 最近一次 {{ time(w.latest) }}</p>
      </div><button @click="loginHistory">查看记录 <Icon name="right" :size="15"/></button>
    </div>
    <button class="notice" v-if="summary?.expiring" @click="tab='grants'"><Icon name="clock"/>{{ summary.expiring }} 条终端授权将在 15 分钟内到期 <Icon name="right" :size="15"/></button>
    <section class="panel security-log">
      <div class="section-head">
        <div class="team-tabs">
          <button :aria-pressed="tab==='events'" @click="tab='events'">操作审计</button>
          <button :aria-pressed="tab==='grants'" @click="tab='grants'">终端授权</button>
        </div>
        <button v-if="tab==='grants'" class="primary" @click="open" :disabled="busy || loading || !ready"><Icon name="plus" :size="16"/>临时授权</button>
      </div>
      <template v-if="tab==='events'">
        <div class="filters">
          <label class="asset-search"><Icon name="search" :size="16"/>
            <input type="search" v-model="q" maxlength="96" placeholder="搜索操作人、操作或目标" aria-label="搜索审计"/>
          </label>
          <label class="control"><select v-model="category" aria-label="审计类型">
            <option v-for="(name,key) in categories" :key="key" :value="key">{{ name }}</option>
          </select><Icon name="down" :size="14"/></label>
          <label class="control"><select v-model="days" aria-label="审计时间范围">
            <option :value="1">近 24 小时</option>
            <option v-for="n in [7,30,90,365]" :key="n" :value="n">近 {{ n }} 天</option>
          </select><Icon name="down" :size="14"/></label>
        </div>
        <table v-if="events?.items.length" class="audit-table">
          <thead><tr><th>时间</th><th>类型</th><th>操作人</th><th>操作</th><th>目标</th></tr></thead>
          <tbody><tr v-for="entry in events.items" :key="entry.id">
            <td>{{ time(entry.created_at) }}</td>
            <td><span class="badge" :class="{failed:entry.action.includes('失败')}">{{ categories[entry.category] }}</span></td>
            <td>{{ entry.actor }}</td><td>{{ entry.action }}</td>
            <td>{{ entry.target }}
              <small v-if="entry.expires_at">{{ entry.environment }} · {{ entry.group_name }} · {{ entry.login_name }}<br/>
                原定到期 {{ time(entry.expires_at) }}<br/>用途 · {{ entry.reason }}
              </small>
            </td>
          </tr></tbody>
        </table>
        <div v-else class="inventory-empty"><Icon name="history" :size="30"/><h2>{{ loading?'正在读取审计记录…':'暂无匹配记录' }}</h2>
          <button v-if="q || category!=='all' || days!==7" class="text-action" @click="q='';category='all';days=7">重置筛选</button>
        </div>
        <div v-if="events?.items.length" class="pager">
          <span>共 {{ events.total }} 条</span>
          <button class="icon-btn" aria-label="上一页" :disabled="events.page<=1" @click="load(events.page-1)"><Icon name="left"/></button>
          {{ events.page }} / {{ events.pages }}
          <button class="icon-btn" aria-label="下一页" :disabled="events.page>=events.pages" @click="load(events.page+1)"><Icon name="right"/></button>
        </div>
      </template>
      <template v-else-if="access">
        <div v-if="!access.items.length" class="inventory-empty">
          <span class="rack"><Icon name="key" :size="29"/></span><h2>暂无有效的临时授权</h2>
          <p>仅可向已启用的运维员授权使用中且通过 SSH 验证的主机。</p>
          <div class="actions">
            <a class="text-action" v-if="!access.operators.length" href="#account">添加运维员 <Icon name="arrow" :size="16"/></a>
            <a class="text-action" v-if="!access.assets.length" href="#assets">配置 SSH <Icon name="arrow" :size="16"/></a>
          </div>
        </div>
        <div v-for="item in access.items" class="grant-line" :key="item.id">
          <div><strong>{{ item.username }} → {{ item.login_name }}@{{ item.name }}</strong>
            <small>{{ item.environment }} · {{ item.group_name }} · 资产 #{{ item.asset_id }}</small>
            <small>{{ item.issuer }} 授权 · {{ item.reason }}</small>
          </div>
          <span :class="['badge',item.expiring?'failed':'ok']">{{ time(item.expires_at) }} 到期</span>
          <button class="text-action" @click="revoke(item)" :disabled="busy">撤销授权</button>
        </div>
      </template>
      <p v-else-if="loading" class="inventory-empty">读取中…</p>
    </section>
    <p class="asset-footnote">登录失败按账号统计，未识别账号合并计数。审计不记录密码、密钥或终端内容。</p>
  </main>
  <dialog ref="dialog" class="grant-dialog" aria-labelledby="grant-title" @cancel="busy && $event.preventDefault()">
    <form class="account-form" @submit.prevent="save">
      <div class="section-head"><h2 id="grant-title">临时终端授权</h2>
        <button class="icon-btn" type="button" aria-label="关闭" :disabled="busy" @click="dialog?.close()"><Icon name="close"/></button>
      </div>
      <div class="asset-fields">
        <label class="field">运维员<select v-model="account" required>
          <option disabled :value="0">选择运维员</option>
          <option v-for="o in access?.operators" :key="o.id" :value="o.id">{{ o.username }}</option>
        </select></label>
        <label class="field">有效期<select v-model="minutes">
          <option :value="15">15 分钟</option><option v-for="h in [1,4,8]" :key="h" :value="h*60">{{ h }} 小时</option>
        </select></label>
        <label class="field">环境<select v-model="environment" required @change="group='';asset=0">
          <option disabled value="">选择环境</option><option v-for="e in environments" :key="e">{{ e }}</option>
        </select></label>
        <label class="field">分组<select v-model="group" :disabled="!environment" required @change="asset=0">
          <option disabled value="">选择分组</option><option v-for="g in groups" :key="g">{{ g }}</option>
        </select></label>
        <label class="field notes">主机<select v-model="asset" :disabled="!group" required>
          <option disabled :value="0">选择一台已验证主机</option>
          <option v-for="a in targets" :key="a.asset_id" :value="a.asset_id">{{ a.name }} · {{ a.ip }}</option>
        </select></label>
        <label class="field notes">授权说明<input v-model.trim="reason" required maxlength="200" placeholder="填写用途，避免包含敏感信息"/></label>
      </div>
      <p class="notice" v-if="selected">运维员将以 {{ selected.login_name }} 登录 {{ selected.name }}，可执行该远端账号允许的操作。到期或撤销后终端将断开。</p>
      <p v-if="issue" role="alert" class="form-error">{{ issue }}</p>
      <button class="primary" :disabled="busy || !selected || !account || !reason">确认授权</button>
    </form>
  </dialog>
</template>
