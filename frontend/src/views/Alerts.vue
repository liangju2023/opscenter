<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { request, type User } from '../api/accounts'
import { labels, states, stamp, reading, type Detail, type Listing, type Metric, type Rules, type State } from '../api/alerts'
import AlertAnalysis from '../components/AlertAnalysis.vue'
import Icon from '../components/Icon.vue'
import '../alerts.css'

const props = defineProps<{user: User}>()
const admin = props.user.role==='admin'
const metrics:Metric[]=['cpu','memory','disk','timeout']
const data=ref<Listing>()
const state=ref<State>('all')
const search=ref('')
const error=ref('')
const notice=ref('')
const loading=ref(false)
const dialog=ref<HTMLDialogElement>()
const draft=ref<Rules>()
const detail=ref<Detail>()
const note=ref('')
const issue=ref('')
const busy=ref(false)
let generation=0
let timer:number
let debounce:number

async function load(page=1) {
  const seq=++generation
  loading.value=true
  const params=new URLSearchParams({state:state.value,q:search.value.trim(),page:String(page)})
  try {
    const next=await request<Listing>('alerts?'+params)
    if (seq===generation) {
      data.value=next
      error.value=''
    }
  } catch(e) {
    if (seq===generation) error.value=(e as Error).message
  } finally {
    if (seq===generation) loading.value=false
  }
}
function refresh() {
  if (document.hidden || busy.value || loading.value) return
  load(data.value?.page)
  if (dialog.value?.open && detail.value) inspect(detail.value.id,true)
}
watch([state,search],()=>{
  generation++
  notice.value=''
  clearTimeout(debounce)
  debounce=window.setTimeout(()=>load(),180)
})
onMounted(()=>{
  load()
  timer=window.setInterval(refresh,10000)
  document.addEventListener('visibilitychange',refresh)
})
onUnmounted(()=>{
  clearInterval(timer)
  clearTimeout(debounce)
  document.removeEventListener('visibilitychange',refresh)
})
function configure() {
  if (!data.value) return
  issue.value=notice.value=''
  detail.value=undefined
  draft.value={...data.value.rules}
  dialog.value?.showModal()
}
async function save() {
  if (!draft.value || busy.value) return
  const {version,cpu,memory,disk,consecutive,timeout}=draft.value
  busy.value=true
  issue.value=''
  try {
    await request('alerts/rules',{version,cpu,memory,disk,consecutive,timeout},'PUT')
    dialog.value?.close()
    notice.value='告警规则已保存，将用于后续采样和断采检查。'
    await load(data.value?.page)
  } catch(e) { issue.value=(e as Error).message }
  finally { busy.value=false }
}
let ticket=0
async function inspect(id:number, silent=false) {
  const seq=++ticket
  if (!silent) {
    note.value=issue.value=notice.value=''
    detail.value=draft.value=undefined
    dialog.value?.showModal()
  }
  try {
    const item=await request<Detail>('alerts/'+id)
    if (ticket===seq) detail.value=item
  } catch(e) {
    if (ticket===seq) issue.value=(e as Error).message
  }
}
async function act(action:'claim'|'close'|'note') {
  const item=detail.value
  if (!item || busy.value) return
  if (action==='claim' && item.owner && !window.confirm('确认从 '+item.owner+' 接手这条告警？')) return
  ticket++
  busy.value=true
  issue.value=''
  try {
    detail.value=await request<Detail>('alerts/'+item.id+'/actions',{
      action,version:item.version,note:action==='claim'?'':note.value.trim(),
    })
    if (action!=='claim') note.value=''
    await load(data.value?.page)
  } catch(e) {
    issue.value=(e as Error).message
    await inspect(item.id,true)
  } finally { busy.value=false }
}
</script>

<template>
  <main class="wrap alerts">
    <div class="page-top">
      <div class="page-title"><h1>告警中心</h1>
        <p>{{ data ? '监控 '+data.monitored+' 台主机 · 每 10 秒刷新' : '主机异常与处理记录' }}</p>
      </div>
      <div class="actions">
        <button class="secondary" :disabled="loading" @click="refresh"><Icon name="refresh" :size="16" :class="{spinning:loading}"/>刷新</button>
        <button v-if="admin" class="primary" :disabled="!data" @click="configure"><Icon name="rules" :size="17"/>告警规则</button>
      </div>
    </div>
    <p v-if="error" class="notice" role="alert">{{ error }}{{ data?'，保留上次刷新结果。':'' }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <template v-if="data">
      <section class="panel limits" aria-label="当前规则">
        <div v-for="key in metrics" :key="key">
          <span class="tile"><Icon :name="key==='timeout'?'clock':key" :size="21"/></span>
          <div><small>{{ labels[key] }}</small>
            <b>{{ key==='timeout'?data.rules.timeout+' 秒':'≥ '+data.rules[key]+'%' }}</b>
          </div>
        </div>
      </section>
      <p class="limits-note">资源指标连续 {{ data.rules.consecutive }} 次达到阈值时触发告警，维护中的主机暂停告警。</p>
      <section class="panel incidents" :aria-busy="loading">
        <div class="filters">
          <div class="state-tabs" role="group" aria-label="告警状态">
            <button v-for="(title,key) in states" :key="key" :aria-pressed="state===key" @click="state=key">
              {{ title }}<span>{{ data.counts[key] || 0 }}</span>
            </button>
          </div>
          <label class="asset-search"><Icon name="search" :size="17"/>
            <input type="search" v-model="search" placeholder="搜索主机、IP、环境或处理人" maxlength="96" aria-label="搜索告警"/>
          </label>
        </div>
        <table v-if="data.items.length">
          <thead><tr><th>告警 / 异常值</th><th>主机</th><th>状态</th>
            <th class="alert-extra">处理人</th><th class="alert-extra">触发时间</th><th aria-label="详情"></th></tr></thead>
          <tbody>
            <tr v-for="item in data.items" :key="item.id" @click="inspect(item.id)">
              <td><button class="alert-title"><span :class="['tile',item.state]"><Icon :name="item.metric==='timeout'?'clock':item.metric" :size="19"/></span>
                <span>{{ labels[item.metric] }}{{ item.metric==='timeout'?'':'过高' }}<small>{{ reading(item) }} · #{{ item.id }}</small></span>
              </button></td>
              <td :title="item.name">{{ item.name }}<small>{{ item.environment }} · {{ item.ip }}</small></td>
              <td><span :class="['badge',item.state]">{{ states[item.state] }}</span></td>
              <td class="alert-extra">{{ item.owner || '—' }}</td>
              <td class="alert-extra">{{ stamp(item.triggered_at) }}</td>
              <td><Icon name="right" :size="15"/></td>
            </tr>
          </tbody>
        </table>
        <div v-else class="inventory-empty">
          <span class="rack"><Icon :name="search?'search':'bell'" :size="32"/></span>
          <h2>{{ search?'没有匹配的告警':state==='all'?'暂无告警记录':'暂无'+states[state]+'告警' }}</h2>
          <p v-if="search">试试其他主机名称、地址或处理人。</p>
          <p v-else-if="state==='all'">{{ data.monitored?'当主机指标超限或采集中断时，告警会显示在这里。':'接入采集器后即可开始监控。' }}</p>
          <button v-if="search || state!=='all'" class="text-action" @click="state='all';search=''">查看全部</button>
          <a v-else href="#hosts" class="text-action">查看主机监控 <Icon name="arrow" :size="15"/></a>
        </div>
        <div v-if="data.items.length" class="pager">
          <span>共 {{ data.counts[state] }} 条</span>
          <button class="icon-btn" aria-label="上一页" :disabled="data.page<=1" @click="load(data.page-1)"><Icon name="left"/></button>
          {{ data.page }} / {{ data.pages }}
          <button class="icon-btn" aria-label="下一页" :disabled="data.page>=data.pages" @click="load(data.page+1)"><Icon name="right"/></button>
        </div>
      </section>
    </template>
    <p v-else-if="loading">正在读取告警…</p>
  </main>

  <dialog class="alert-dialog" ref="dialog" aria-labelledby="alert-heading" @cancel="busy && $event.preventDefault()" @close="ticket++">
    <div class="section-head">
      <h2 id="alert-heading">{{ draft?'告警规则':'告警详情' }}</h2>
      <button class="icon-btn" :disabled="busy" aria-label="关闭窗口" @click="dialog?.close()"><Icon name="close"/></button>
    </div>
    <p v-if="issue" class="form-error" role="alert">{{ issue }}</p>
    <form v-if="draft" @submit.prevent="save">
      <p>规则对所有使用中且已绑定采集器的资产生效。更新后重新累计连续次数。</p>
      <div class="rule-fields">
        <label v-for="key in metrics" :key="key" class="field">{{ labels[key] }}（{{ key==='timeout'?'秒':'%' }}）
          <input type="number" required :min="key==='timeout'?35:1" :max="key==='timeout'?3600:100" v-model.number="draft[key]"/>
        </label>
        <label class="field">连续次数（1–10 次）<input required type="number" min="1" max="10" v-model.number="draft.consecutive"/></label>
      </div>
      <small>采集中断独立计时，支持 35–3600 秒。</small>
      <small>上次更新 · {{ draft.editor || '系统默认' }} · {{ stamp(draft.changed_at) }}</small>
      <div class="asset-footer"><button class="secondary" type="button" :disabled="busy" @click="dialog?.close()">取消</button>
        <button class="primary" :disabled="busy">保存规则</button></div>
    </form>
    <section v-else-if="detail" class="case">
      <div class="case-title"><h2>{{ labels[detail.metric] }}{{ detail.metric==='timeout'?'':'过高' }} · #{{ detail.id }}</h2>
        <span :class="['badge',detail.state]">{{ states[detail.state] }}</span></div>
      <p>{{ detail.name }} · {{ detail.environment }} · {{ detail.ip }}</p>
      <a class="text-action" :href="'#hosts/'+detail.asset_id">查看主机监控 <Icon name="arrow" :size="15"/></a>
      <dl>
        <dt>触发阈值</dt><dd>{{ detail.threshold }}{{ detail.metric==='timeout'?' 秒':'%' }}</dd>
        <dt>{{ detail.metric==='timeout'?'触发时断采时长':'最近异常值' }}</dt><dd>{{ reading(detail) }}</dd>
        <template v-if="detail.metric!=='timeout'">
          <dt>命中次数</dt><dd>{{ detail.hits }} 次</dd><dt>最近异常</dt><dd>{{ stamp(detail.last_hit) }}</dd>
        </template>
        <dt>处理人</dt><dd>{{ detail.owner || '未认领' }}</dd>
      </dl>
      <AlertAnalysis :key="detail.id" :detail="detail" :admin="admin"/>
      <template v-if="admin && !detail.closed_at">
        <label class="field notes">处理记录
          <textarea v-model="note" rows="2" maxlength="500" placeholder="填写排查过程或关闭说明，请勿包含密码和密钥"></textarea>
        </label>
        <div class="asset-footer">
          <button class="secondary" :disabled="busy || !note.trim()" @click="act('note')">添加记录</button>
          <button v-if="detail.recovered_at" class="primary" :disabled="busy || !note.trim()" @click="act('close')">确认关闭</button>
          <button v-else-if="detail.owner_id!==user.id" class="primary" :disabled="busy" @click="act('claim')">
            {{ detail.owner?'接手处理':'认领告警' }}
          </button>
        </div>
      </template>
      <h3>处理时间线</h3>
      <div v-for="entry in detail.events" :key="entry.id" class="timeline-entry">
        <strong>{{ entry.action }} · {{ entry.actor || '系统' }}</strong>
        <small>{{ stamp(entry.created_at) }}</small>
        <p v-if="entry.note">{{ entry.note }}</p>
      </div>
    </section>
    <p v-else-if="!issue">读取中…</p>
  </dialog>
</template>
