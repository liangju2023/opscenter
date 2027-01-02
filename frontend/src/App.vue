<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Security from './views/Security.vue'
import type { Summary } from './api/security'
import Releases from './views/Releases.vue'
import Alerts from './views/Alerts.vue'
import AlertNotice from './components/AlertNotice.vue'
import Assets from './views/Assets.vue'
import Hosts from './views/Hosts.vue'
import Account from './views/Account.vue'
import SignIn from './views/SignIn.vue'
import { request, type Session, type User } from './api/accounts'
import ServiceStatus from './views/ServiceStatus.vue'
import Icon from './components/Icon.vue'
import { load, save } from './api/status'

const items = [
  { id: 'overview', icon: 'grid', title: '运行概览', short: '概览' },
  { id: 'assets', icon: 'layers', title: '资产中心', short: '资产' },
  { id: 'hosts', icon: 'monitor', title: '主机监控', short: '主机' },
  { id: 'services', icon: 'pulse', title: '服务监控', short: '服务' },
  { id: 'alerts', icon: 'bell', title: '告警中心', short: '告警' },
  { id: 'releases', icon: 'package', title: '发版中心', short: '发版' },
  { id: 'history', icon: 'history', title: '检查记录', short: '记录' },
]
const hash = ref(location.hash.slice(1))
const hostId = computed(() => Number(hash.value.match(/^hosts\/([1-9]\d*)$/)?.[1]) || undefined)
const active = computed(() => hash.value === 'security' && user.value?.role==='admin' ? {id:'security',title:'安全中心'} :
  hash.value === 'account' ? { id:'account', title:'账号与权限' } :
  items.find(item => item.id === (hostId.value ? 'hosts' : hash.value)) ?? items[0])
const session = ref<Session>()
const message = ref('')
const unavailable = ref(false)
const menu = ref<HTMLDetailsElement>()
const user = computed(() => session.value?.user)
const security = ref<Summary>()
const securityIssue = ref(false)
let revision = 0
async function checkSecurity() {
  const id = ++revision
  if (user.value?.role!=='admin' || document.hidden) return
  try {
    const totals = await request<Summary>('security/summary')
    if (id===revision) {
      security.value=totals
      securityIssue.value=false
    }
  } catch {
    if (id===revision) securityIssue.value=true
  }
}
watch(()=>user.value?.role==='admin'?user.value.id:null,()=>{
  security.value=undefined
  securityIssue.value=false
  checkSecurity()
})
let generation = 0
let timer: number

function closeMenu(event: Event) {
  if (menu.value && !menu.value.contains(event.target as Node)) menu.value.open = false
}
function signedOut(reason = '') {
  generation++
  session.value = { user: null, setup: false }
  message.value = reason
  location.hash = 'overview'
}
function expired() { signedOut('登录已失效，请重新登录。') }
async function sync() {
  if (document.hidden) return
  const ticket = ++generation
  try {
    const next = await request<Session>('auth/session')
    if (ticket !== generation) return
    if (user.value && !next.user) expired()
    session.value = next
    unavailable.value = false
  } catch {
    if (ticket === generation) unavailable.value = true
  }
}
function signedIn(account: User) {
  generation++
  message.value = ''
  unavailable.value = false
  session.value = { user: account, setup: false }
}
async function logout() {
  try {
    await request('auth/logout', {})
    signedOut()
  } catch (e) { message.value = (e as Error).message }
}
function visible() {
  if (!session.value || user.value || unavailable.value) sync()
  checkSecurity()
}
const dark = ref(load('dark', false))
function navigate() {
  if (menu.value) menu.value.open = false
  hash.value = location.hash.slice(1)
  window.scrollTo(0, 0)
}
watch([active,session], ([item,state]) => {
  document.title = (state?.user ? item.title : state?.setup ? '初始化' : '登录') + ' · OpsCenter'
}, { immediate: true })
watch(dark, value => {
  document.documentElement.classList.toggle('dark', value)
  save('dark', value)
}, { immediate: true })
onMounted(() => {
  sync()
  window.addEventListener('hashchange', navigate)
  window.addEventListener('session-expired', expired)
  document.addEventListener('visibilitychange', visible)
  document.addEventListener('click', closeMenu)
  timer = window.setInterval(visible, 30000)
})
onUnmounted(() => {
  clearInterval(timer)
  window.removeEventListener('hashchange', navigate)
  window.removeEventListener('session-expired', expired)
  document.removeEventListener('visibilitychange', visible)
  document.removeEventListener('click', closeMenu)
})
</script>

<template>
  <header>
    <div class="wrap bar">
      <a class="brand" href="#overview" aria-label="OpsCenter 运维中心">
        <svg width="34" height="36" viewBox="0 0 36 36" aria-hidden="true">
          <path fill="#fa8032" d="M2 11 18 2l16 9-16 9Z"/>
          <path fill="#eb5b19" d="m2 16 4-2.2 12 6.7 12-6.7 4 2.2v3l-16 9-16-9Z"/>
          <path fill="#bd431b" d="m2 23 4-2.2 12 6.7 12-6.7 4 2.2v3l-16 9-16-9Z"/>
          <path fill="white" d="m11 11 7-4 7 4-7 4Z"/>
        </svg>
        OpsCenter
      </a>
      <nav v-if="user" aria-label="主导航">
        <a v-for="item in items" :key="item.id" :href="'#' + item.id" :aria-label="item.title" :aria-current="active.id === item.id ? 'page' : undefined">
          <Icon :name="item.icon" :size="17"/><span>{{ item.title }}</span><span class="short-title">{{ item.short }}</span>
        </a>
      </nav>
      <div class="tools">
        <a v-if="user?.role==='admin'" href="#security" class="security-link"
          :aria-current="active.id==='security'?'page':undefined" aria-label="安全中心" title="安全中心">
          <Icon name="shield" :size="19"/><span>安全中心</span>
          <i v-if="security?.warnings.length || security?.expiring" aria-label="有待关注事项"></i>
        </a>
        <a v-if="user" class="docs-link" href="/api/docs" target="_blank" rel="noopener" aria-label="打开接口文档" title="接口文档">
          <Icon name="book"/><span>接口文档</span><Icon name="external" :size="14"/>
        </a>
        <button class="icon-btn" :aria-label="dark ? '切换到浅色' : '切换到深色'" @click="dark=!dark">
          <Icon :name="dark ? 'sun' : 'moon'" :size="20"/>
        </button>
        <details v-if="user" ref="menu" class="account-menu" @keydown.esc="menu!.open = false">
          <summary aria-label="账号菜单"><span class="avatar">{{ user.username[0].toUpperCase() }}</span><Icon name="down" :size="14"/></summary>
          <div class="panel">
            <strong>{{ user.username }}</strong>
            <a v-if="user.role==='admin'" href="#security" @click="menu!.open=false"><Icon name="shield" :size="16"/>安全中心</a>
            <a href="#account" @click="menu!.open=false"><Icon name="user" :size="16"/>账号与权限</a>
            <button @click="logout"><Icon name="logout" :size="16"/>退出登录</button>
          </div>
        </details>
      </div>
    </div>
  </header>
  <template v-if="user">
    <p v-if="message || unavailable" class="wrap notice" role="status">{{ message || '暂时无法确认登录状态，请检查服务连接。' }}</p>
    <AlertNotice v-if="active.id!=='alerts'" :key="user.id"/>
    <a v-if="user.role==='admin' && active.id!=='security' && security?.warnings.length" class="wrap risk-link" href="#security">
      <Icon name="shield" :size="17"/>近 15 分钟出现多次登录失败，查看安全中心 <Icon name="right" :size="15"/>
    </a>
    <Security v-if="active.id==='security' && user.role==='admin'" :key="user.id" :summary="security"
      :unavailable="securityIssue" @refresh="checkSecurity"/>
    <Releases v-else-if="active.id==='releases'" :key="user.id + user.role" :user="user"/>
    <Alerts v-else-if="active.id==='alerts'" :key="user.id + user.role" :user="user"/>
    <Account v-else-if="active.id==='account'" :key="user.id + user.role" :user="user" @signed-out="signedOut"/>
    <Assets v-else-if="active.id==='assets'" :key="user.id + user.role" :admin="user.role==='admin'"/>
    <Hosts v-else-if="active.id==='hosts'" :key="user.id + ':' + hostId" :asset-id="hostId" :admin="user.role==='admin'"/>
    <ServiceStatus v-else :key="user.id" :user-id="user.id" :page="active.id"/>
  </template>
  <SignIn v-else-if="session" :setup="session.setup" :message="message" @signed-in="signedIn"/>
  <main v-else class="wrap connecting">
    <p>{{ unavailable ? '暂时无法连接账号服务，请检查 API 和数据库。' : '正在连接运维中心…' }}</p>
    <button v-if="unavailable" class="secondary" @click="sync">重新连接</button>
  </main>
</template>
