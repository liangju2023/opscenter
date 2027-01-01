<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import type { AssetDetail } from '../api/assets'
import { request } from '../api/accounts'
import Icon from './Icon.vue'

const WebTerminal = defineAsyncComponent(() => import('./WebTerminal.vue'))
interface Check {
  verified_at: string | null
  checked_at: string | null
  last_result: string | null
}
interface Profile extends Check {
  revision: string
  username: string
  port: number
  host_key: string
  fingerprint: string
  public_key: string
  address_changed: boolean
}
const props = defineProps<{ asset: AssetDetail }>()
const emit = defineEmits<{back: []; busy: [value:boolean]; terminal: [value:boolean]}>()
const endpoint = 'assets/' + props.asset.id + '/ssh'
const profile = ref<Profile | null>(null)
const configured = ref(false)
const loaded = ref(false)
const editing = ref(false)
const busy = ref(false)
const terminal = ref(false)
const copied = ref(false)
const issue = ref('')
const username = ref('')
const port = ref(22)
const hostKey = ref('')
const rotate = ref(false)
const offline = computed(() => props.asset.lifecycle === '已下线')
watch(busy, value => emit('busy',value), {flush:'sync'})
watch(terminal, value => emit('terminal',value), {flush:'sync'})

function edit() {
  username.value = profile.value?.username ?? ''
  port.value = profile.value?.port ?? 22
  hostKey.value = profile.value?.address_changed ? '' : profile.value?.host_key ?? ''
  rotate.value = false
  issue.value = ''
  editing.value = true
}
async function run(action: () => Promise<void>) {
  if (busy.value) return
  issue.value = ''
  busy.value = true
  try { await action() }
  catch (err) { issue.value = (err as Error).message }
  finally { busy.value = false }
}
onMounted(() => run(async () => {
  const data = await request<{configured: boolean; profile: Profile | null}>(endpoint)
  configured.value = data.configured
  profile.value = data.profile
  loaded.value = true
  if (!data.profile) edit()
}))
function save() {
  if (rotate.value && !window.confirm('轮换后旧私钥将无法恢复。请在服务器上移除旧公钥，再授权新公钥。确认继续？')) return
  run(async () => {
    profile.value = await request<Profile>(endpoint, {
      username:username.value, port:port.value, host_key:hostKey.value,
      revision:profile.value?.revision ?? null, version:props.asset.version, rotate:rotate.value,
    }, 'PUT')
    editing.value = false
  })
}
function test() {
  const item = profile.value
  if (!item) return
  run(async () => {
    const result = await request<Check>(endpoint + '/test?revision=' + item.revision,{})
    Object.assign(item,result)
  })
}
function remove() {
  const item = profile.value
  if (!item || !window.confirm('移除本机保存的 SSH 配置和私钥？请同时在服务器端撤销对应的登录公钥。')) return
  run(async () => {
    await request(endpoint + '?revision=' + item.revision, undefined, 'DELETE')
    profile.value = null
    edit()
  })
}
async function copyKey() {
  if (!profile.value) return
  try {
    await navigator.clipboard.writeText(profile.value.public_key)
    copied.value = true
    setTimeout(()=>{copied.value=false},2000)
  } catch { issue.value = '无法自动复制，请选中下方登录公钥手动复制。' }
}
</script>

<template>
  <section class="ssh-panel">
    <div class="ssh-header">
      <span class="tile"><Icon name="terminal" :size="23"/></span>
      <div><h2>{{ asset.name }}</h2><small>{{ asset.environment }} · {{ asset.ip }}</small></div>
      <button class="text-action" :disabled="busy" @click="terminal ? terminal=false : emit('back')">
        <Icon name="left" :size="14"/>{{ terminal ? '退出终端' : '资产详情' }}
      </button>
    </div>
    <p v-if="issue" class="form-error" role="alert">{{ issue }}</p>
    <p v-if="!loaded && !issue">正在读取 SSH 配置…</p>
    <p v-else-if="loaded && !configured" class="notice">未配置 SSH 主密钥。请按部署文档初始化或恢复密钥。</p>
    <p v-if="offline" class="notice">服务器已下线，禁止发起新连接。</p>
    <WebTerminal v-if="terminal && profile" :endpoint="endpoint" :revision="profile.revision"
      :label="profile.username+'@'+asset.ip+' · '+profile.port" @leave="terminal=false"/>
    <form v-else-if="loaded && configured && editing && !offline" class="ssh-config" @submit.prevent="save">
      <div class="asset-fields">
        <label class="field">登录用户<input v-model.trim="username" required maxlength="64" pattern="[A-Za-z_][A-Za-z0-9_.\-]{0,63}" autocomplete="off" placeholder="例如 ops"/></label>
        <label class="field">SSH 端口<input type="number" min="1" max="65535" step="1" v-model.number="port" required/></label>
        <label class="field notes">服务器主机公钥
          <textarea v-model.trim="hostKey" rows="3" required maxlength="2048" spellcheck="false" placeholder="ssh-ed25519 AAAA…"></textarea>
        </label>
      </div>
      <p class="ssh-help">通过可信控制台读取目标服务器的 <code>/etc/ssh/ssh_host_ed25519_key.pub</code>，将完整公钥粘贴到上方。不要粘贴私钥或密码。</p>
      <label v-if="profile" class="rotate"><input type="checkbox" v-model="rotate"/>同时轮换登录密钥，需重新授权</label>
      <div class="asset-footer">
        <button v-if="profile" type="button" :disabled="busy" class="secondary" @click="editing=false;issue=''">取消</button>
        <button class="primary" :disabled="busy">{{ profile ? '保存配置' : '保存并生成登录密钥' }}</button>
      </div>
    </form>
    <template v-else-if="profile">
      <dl>
        <dt>登录用户</dt><dd>{{ profile.username }}</dd>
        <dt>SSH 端口</dt><dd>{{ profile.port }}</dd>
        <dt>主机指纹</dt><dd><code>{{ profile.fingerprint }}</code></dd>
      </dl>
      <div class="public-key">
        <div><strong>登录公钥</strong>
          <button class="text-action" @click="copyKey"><Icon :name="copied?'check':'copy'" :size="15"/>{{ copied?'已复制':'复制公钥' }}</button>
        </div>
        <code>{{ profile.public_key }}</code>
        <small>由服务器管理员把此公钥加入目标用户的 <code>~/.ssh/authorized_keys</code>，然后测试连接。</small>
      </div>
      <div v-if="profile.address_changed" class="notice">资产 IP 已变化，请编辑配置并重新核对主机公钥。</div>
      <div v-else class="check-result" role="status">
        <span :class="profile.checked_at && !profile.verified_at ? 'form-error' : ''">{{ profile.last_result || '尚未测试连接' }}</span>
        <small v-if="profile.checked_at">{{ new Date(profile.checked_at).toLocaleString('zh-CN') }}</small>
      </div>
      <div class="ssh-actions">
        <button class="text-action" @click="edit" :disabled="busy || offline || !configured">编辑配置</button>
        <button class="remove-ssh" :disabled="busy" @click="remove">移除</button>
        <button class="secondary" :disabled="busy || offline || !configured || profile.address_changed" @click="test">
          {{ busy ? '处理中…' : '测试连接' }}
        </button>
        <button class="primary" :disabled="busy || offline || !configured || !profile.verified_at || profile.address_changed" @click="terminal=true">
          <Icon name="terminal" :size="16"/>打开终端
        </button>
      </div>
    </template>
  </section>
</template>

<style>
.ssh-entry { width: 100%; justify-content: start; padding: 13px; margin-bottom: 20px; border-radius: 10px; color: var(--accent); background: var(--pale); font-weight: 600 }
.ssh-entry svg:last-child { margin-left:auto }
.asset-dialog.terminal-open { width: min(1110px,96vw) }
.ssh-header, .public-key>div, .ssh-actions, .check-result, .rotate { display: flex; align-items: center; gap: 12px }
.ssh-header { margin-bottom: 20px; overflow-wrap: anywhere }
.ssh-header button { margin-left:auto; flex:none }
.ssh-panel { overflow-wrap: anywhere }
.ssh-panel p { margin-bottom: 14px }
.asset-dialog .ssh-config { padding: 0 }
.ssh-help, .rotate { color:var(--text); font-size:13px; margin-top:12px }
.rotate { accent-color:var(--hot); gap:5px }
.ssh-panel dd code { font-size: 12px }
.public-key { background:var(--subtle); border-radius:12px; padding:16px; margin:18px 0 }
.public-key>div { justify-content:space-between }
.public-key>code { display:block; user-select:all; margin:12px 0; font-size:12px }
.public-key small code { font-size:12px }
.check-result { flex-wrap:wrap; gap:6px 12px; color:var(--text) }
.ssh-actions { margin-top:22px; flex-wrap:wrap; gap:12px }
.remove-ssh { margin-right:auto; color:var(--error) }
@media(max-width:560px) {
  .ssh-actions { display:grid; grid-template-columns:1fr 1fr }
  .ssh-actions button { width:100%; justify-content:center }
  .ssh-header .tile { display:none }
  .ssh-panel dd { min-width:0 }
}
</style>
