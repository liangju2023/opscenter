<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { request } from '../api/accounts'
import { blank, environments, lifecycles, type Inventory, type AssetDetail } from '../api/assets'
import Icon from '../components/Icon.vue'
import AssetSsh from '../components/AssetSsh.vue'
import AssetImport from '../components/AssetImport.vue'
import '../assets.css'

const WebTerminal = defineAsyncComponent(() => import('../components/WebTerminal.vue'))
defineProps<{admin: boolean}>()
const q = ref('')
const group = ref('')
const env = ref('')
const state = ref('')
const data = ref<Inventory>({groups:[],items:[],total:0,page:1,size:15})
const pages = computed(() => Math.max(1, Math.ceil(data.value.total/data.value.size)))
const total = computed(() => data.value.groups.reduce((sum,g)=>sum+g.count,0))
const filtered = computed(() => !!(q.value || group.value || env.value || state.value))
const loading = ref(true)
const notice = ref('')
const error = ref('')
const dialog = ref<HTMLDialogElement>()
const terminalOpen = ref(false)
const titles = { terminal:'临时终端', ssh:'SSH 连接管理', create:'添加服务器', edit:'编辑资产', detail:'资产详情', group:'新建分组', import:'批量导入' }
const mode = ref<keyof typeof titles>('create')
const record = ref<AssetDetail>()
const draft = ref(blank('',''))
const newGroup = ref('')
const busy = ref(false)
const issue = ref('')
let ticket = 0
let timer: number
let detailTicket = 0

async function reload(page = 1) {
  clearTimeout(timer)
  const current = ++ticket
  error.value = ''
  loading.value = true
  const query = new URLSearchParams({ page: String(page), q: q.value.trim(), group: group.value })
  if (env.value) query.set('environment',env.value)
  if (state.value) query.set('lifecycle',state.value)
  try {
    const next = await request<Inventory>('assets?' + query)
    if (ticket === current) data.value = next
  } catch (e) {
    if (ticket === current) error.value = (e as Error).message
  } finally {
    if (ticket === current) loading.value = false
  }
}
watch([q,group,env,state], () => {
  ++ticket
  notice.value = ''
  clearTimeout(timer)
  timer = window.setTimeout(() => reload(),180)
}, {flush:'sync'})
onMounted(() => reload())
onUnmounted(() => clearTimeout(timer))

function reset() {
  q.value = group.value = env.value = state.value = ''
}
function open(action: typeof mode.value) {
  terminalOpen.value = action==='terminal'
  issue.value = notice.value = ''
  mode.value = action
  if (action === 'create') draft.value = blank(group.value,env.value)
  if (action === 'group') newGroup.value = ''
  if (action === 'edit' && record.value) {
    const {name,ip,environment,group_name,owner,service,lifecycle,os,notes} = record.value
    draft.value = {name,ip,environment,group_name,owner,service,lifecycle,os,notes}
  }
  if (!dialog.value?.open) dialog.value?.showModal()
}
async function inspect(id: number) {
  const current = ++detailTicket
  record.value = undefined
  open('detail')
  try {
    const result = await request<AssetDetail>('assets/' + id)
    if (detailTicket === current) record.value = result
  } catch (e) {
    if (detailTicket === current) issue.value = (e as Error).message
  }
}
function close() {
  if (!busy.value) dialog.value?.close()
}
function finish(message: string, targetGroup = '') {
  dialog.value?.close()
  reset()
  group.value = targetGroup
  notice.value = message
  reload()
}
async function save() {
  if (busy.value) return
  busy.value = true
  issue.value = ''
  try {
    if (mode.value === 'group') {
      const added = await request<{name:string}>('assets/groups',{group_name:newGroup.value})
      finish('已创建分组「' + added.name + '」',added.name)
    } else {
      const body = {...draft.value, group_name:draft.value.group_name.trim() || '未分组'}
      if (mode.value === 'edit' && record.value) {
        await request('assets/'+record.value.id,{...body,version:record.value.version},'PUT')
        finish('已更新「' + body.name + '」')
      } else {
        await request('assets',body)
        finish('已添加「' + body.name + '」',group.value === body.group_name ? group.value : '')
      }
    }
  } catch (e) { issue.value = (e as Error).message }
  finally { busy.value = false }
}
function time(value: string) {
  return new Date(value).toLocaleString('zh-CN',{ hour12:false })
}
</script>

<template>
  <main class="wrap inventory">
    <div class="page-top">
      <div class="page-title"><h1>资产中心</h1><p>共 {{ total }} 台服务器 · {{ data.groups.length }} 个分组</p></div>
      <div v-if="admin" class="actions">
        <button class="secondary" @click="open('import')"><Icon name="upload" :size="16"/>批量导入</button>
        <button class="primary" @click="open('create')"><Icon name="plus" :size="17"/>添加服务器</button>
      </div>
    </div>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div class="inventory-grid">
      <aside class="panel group-list">
        <div class="section-head"><h2>资产分组</h2>
          <button class="icon-btn" v-if="admin" aria-label="新建分组" title="新建分组" @click="open('group')"><Icon name="plus"/></button>
        </div>
        <div class="group-choices">
          <button :aria-pressed="!group" @click="group=''"><Icon name="layers" :size="17"/>全部资产 <span>{{ total }}</span></button>
          <button v-for="g in data.groups" :key="g.name" :aria-pressed="group===g.name" @click="group=g.name">
            <Icon name="folder" :size="17"/><span :title="g.name">{{ g.name }}</span><span>{{ g.count }}</span>
          </button>
        </div>
      </aside>
      <section class="panel asset-list" :aria-busy="loading">
        <div class="filters">
          <label class="asset-search"><Icon name="search"/>
            <input type="search" v-model="q" maxlength="96" placeholder="搜索名称、IP、所属服务、负责人" aria-label="搜索资产"/>
          </label>
          <label class="control">
            <select v-model="env" aria-label="筛选环境"><option value="">全部环境</option>
              <option v-for="item in environments" :key="item">{{ item }}</option>
            </select><Icon name="down" :size="14"/>
          </label>
          <label class="control">
            <select v-model="state" aria-label="筛选资产状态"><option value="">全部状态</option>
              <option v-for="item in lifecycles" :key="item">{{ item }}</option>
            </select><Icon name="down" :size="14"/>
          </label>
          <button class="icon-btn" title="刷新列表" aria-label="刷新列表" @click="reload(data.page)"><Icon name="refresh" :size="16" :class="{spinning:loading}"/></button>
        </div>
        <div v-if="error" class="inventory-empty"><p role="alert">{{ error }}</p><button class="secondary" @click="reload()">重新加载</button></div>
        <template v-else>
          <table>
            <thead><tr><th>服务器 / IP 地址</th><th class="asset-extra">分组</th><th>环境</th><th class="asset-extra">所属服务</th><th class="asset-owner">负责人</th><th>资产状态</th><th aria-label="详情"></th></tr></thead>
            <tbody>
              <tr v-for="asset in data.items" :key="asset.id" @click="inspect(asset.id)">
                <td><button class="asset-name" :title="asset.name + ' · ' + asset.ip">
                  <span class="tile"><Icon name="server" :size="18"/></span>
                  <span>{{ asset.name }}<small>{{ asset.ip }}</small></span>
                </button></td>
                <td class="asset-extra" :title="asset.group_name">{{ asset.group_name }}</td>
                <td>{{ asset.environment }}</td>
                <td class="asset-extra" :title="asset.service">{{ asset.service || '—' }}</td>
                <td class="asset-owner" :title="asset.owner">{{ asset.owner || '—' }}</td>
                <td><span :class="['badge',{'ok':asset.lifecycle==='使用中','maintenance':asset.lifecycle==='维护中'}]">{{ asset.lifecycle }}</span></td>
                <td><Icon name="right" :size="15"/></td>
              </tr>
            </tbody>
          </table>
          <div v-if="!data.items.length" class="inventory-empty">
            <span class="rack"><Icon :name="filtered ? 'search':'server'" :size="32"/></span>
            <h2>{{ loading ? '正在读取资产…' : filtered ? '没有符合条件的服务器' : '还没有服务器' }}</h2>
            <template v-if="!loading">
              <p v-if="!filtered">{{ admin ? '逐台录入服务器，或通过 CSV 文件批量导入。' : '管理员添加服务器后，资产会显示在这里。' }}</p>
              <button class="text-action" v-if="filtered" @click="reset">清除筛选</button>
              <button v-else-if="admin" class="text-action" @click="open('create')">添加第一台服务器 <Icon name="arrow" :size="16"/></button>
            </template>
          </div>
          <div class="pager">
            <span>共 {{ data.total }} 条</span>
            <button class="text-action" v-if="filtered" @click="reset">重置筛选</button>
            <button class="icon-btn" :disabled="data.page<=1 || loading" aria-label="上一页" @click="reload(data.page-1)"><Icon name="left"/></button>
            {{ data.page }} / {{ pages }}
            <button class="icon-btn" :disabled="data.page>=pages || loading" aria-label="下一页" @click="reload(data.page+1)"><Icon name="right"/></button>
          </div>
        </template>
      </section>
    </div>
    <p class="asset-footnote">资产状态由管理员维护，不代表服务器实时在线情况。</p>
  </main>

  <dialog ref="dialog" :class="['asset-dialog',mode,{ 'terminal-open':terminalOpen }]" aria-labelledby="asset-title"
    @cancel="(busy || terminalOpen) && $event.preventDefault()" @close="detailTicket++;terminalOpen=false;mode='create'">
    <div class="section-head">
      <h2 id="asset-title">{{ titles[mode] }}</h2>
      <button class="icon-btn" :disabled="busy" aria-label="关闭" @click="close"><Icon name="close"/></button>
    </div>
    <AssetImport v-if="mode==='import'" @busy="value=>busy=value" @close="close" @done="n=>finish('成功导入 '+n+' 台服务器')"/>
    <AssetSsh v-else-if="mode==='ssh' && record && admin" :asset="record"
      @back="inspect(record.id)" @terminal="value=>terminalOpen=value" @busy="value=>busy=value"/>
    <section v-else-if="mode==='terminal' && record?.terminal">
      <WebTerminal :endpoint="'assets/'+record.id+'/ssh'" :revision="record.terminal.revision" :grant-id="record.terminal.grant_id"
        :label="record.terminal.login_name+'@'+record.ip+' · 授权至 '+time(record.terminal.expires_at)" @leave="inspect(record.id)"/>
    </section>
    <section class="asset-detail" v-else-if="mode==='detail'">
      <template v-if="record">
        <div class="detail-profile">
          <span class="tile"><Icon name="server" :size="22"/></span>
          <div><h2>{{ record.name }}</h2><small>{{ record.ip }}</small></div>
          <button v-if="admin" class="secondary" @click="open('edit')"><Icon name="pencil" :size="15"/>编辑</button>
        </div>
        <div class="host-links">
        <a class="ssh-entry" :href="'#hosts/'+record.id">
          <Icon name="monitor" :size="19"/>主机监控 <Icon name="right" :size="16"/>
        </a>
        <button v-if="admin" class="ssh-entry" @click="open('ssh')">
          <Icon name="terminal" :size="19"/>SSH 连接管理 <Icon name="right" :size="16"/>
        </button>
        <button v-else-if="record.terminal" class="ssh-entry" @click="open('terminal')">
          <Icon name="terminal" :size="19"/>打开临时终端 <Icon name="right" :size="16"/>
        </button>
        </div>
        <dl>
          <template v-if="record.terminal">
            <dt>远端用户</dt><dd>{{ record.terminal.login_name }}</dd>
            <dt>授权到期</dt><dd>{{ time(record.terminal.expires_at) }}</dd>
          </template>
          <dt>资产编号</dt><dd>#{{ record.id }}</dd>
          <dt>资产状态</dt><dd>{{ record.lifecycle }}</dd>
          <dt>资产分组</dt><dd>{{ record.group_name }}</dd>
          <dt>环境</dt><dd>{{ record.environment }}</dd>
          <dt>所属服务</dt><dd>{{ record.service || '—' }}</dd>
          <dt>负责人</dt><dd>{{ record.owner || '—' }}</dd>
          <dt>操作系统</dt><dd>{{ record.os || '—' }}</dd>
          <dt>备注</dt><dd>{{ record.notes || '—' }}</dd>
          <dt>录入时间</dt><dd>{{ time(record.created_at) }}</dd>
        </dl>
        <h3>变更记录</h3>
        <div v-for="event in record.events" :key="event.id" class="asset-event">
          <Icon name="history" :size="15"/><span>{{ event.actor }} · {{ event.action }}</span><small>{{ time(event.created_at) }}</small>
        </div>
      </template>
      <p v-else>{{ issue || '正在读取资产…' }}</p>
    </section>
    <form v-else @submit.prevent="save">
      <label v-if="mode==='group'" class="field">分组名称<input v-model.trim="newGroup" required maxlength="48" placeholder="例如 华东机房"/></label>
      <div v-else class="asset-fields">
        <label class="field">资产名称 *<input v-model.trim="draft.name" required maxlength="96" placeholder="例如 web-01"/></label>
        <label class="field">IP 地址 *<input v-model.trim="draft.ip" required maxlength="45" placeholder="IPv4 或 IPv6 地址"/></label>
        <label class="field">环境 *<select v-model="draft.environment"><option v-for="e in environments" :key="e">{{ e }}</option></select></label>
        <label class="field">资产分组<input v-model.trim="draft.group_name" maxlength="48" list="asset-groups" placeholder="选择或输入新分组"/>
          <datalist id="asset-groups"><option v-for="g in data.groups" :key="g.name" :value="g.name"/></datalist>
        </label>
        <label class="field">所属服务<input v-model.trim="draft.service" maxlength="96" placeholder="例如 订单服务"/></label>
        <label class="field">负责人<input v-model.trim="draft.owner" maxlength="64" placeholder="姓名或团队"/></label>
        <label class="field">操作系统<input v-model.trim="draft.os" maxlength="96" placeholder="例如 Ubuntu 24.04"/></label>
        <label class="field">资产状态<select v-model="draft.lifecycle"><option v-for="s in lifecycles" :key="s">{{ s }}</option></select></label>
        <label class="field notes">备注<textarea v-model.trim="draft.notes" maxlength="500" rows="3" placeholder="选填，请勿填写账号密码或密钥"></textarea></label>
      </div>
      <p v-if="issue" role="alert" class="form-error">{{ issue }}</p>
      <div class="asset-footer">
        <button type="button" class="secondary" :disabled="busy" @click="close">取消</button>
        <button class="primary" :disabled="busy">{{ mode==='group' ? '创建分组' : mode==='edit' ? '保存修改' : '保存资产' }}</button>
      </div>
    </form>
  </dialog>
</template>
