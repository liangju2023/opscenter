<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request, roleName, usernamePattern, type User, type Member, type Audit, type Role } from '../api/accounts'
import PasswordInput from '../components/PasswordInput.vue'
import Icon from '../components/Icon.vue'

const props = defineProps<{ user: User }>()
const emit = defineEmits<{ signedOut: [message: string] }>()
const members = ref<Member[]>([])
const events = ref<Audit[]>([])
const isAdmin = computed(() => props.user.role === 'admin')
const tab = ref<'members' | 'events'>('members')
const error = ref('')
const feedback = ref('')
const busy = ref(false)
const formError = ref('')
const dialog = ref<HTMLDialogElement>()
const mode = ref<'create' | 'edit' | 'password'>('create')
const titles = { create: '添加成员', edit: '调整权限', password: '修改密码' }
const target = ref<Member>()
const name = ref('')
const password = ref('')
const current = ref('')
const confirm = ref('')
const role = ref<Role>('viewer')
const enabled = ref(true)

function time(value: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN',{hour12:false}) : '尚未登录'
}
async function reload() {
  if (!isAdmin.value) return
  error.value = ''
  try {
    const results = await Promise.all([request<Member[]>('accounts'), request<Audit[]>('account-events')])
    members.value = results[0]
    events.value = results[1]
  } catch (e) { error.value = (e as Error).message }
}
function clearPasswords() {
  password.value = current.value = confirm.value = ''
}
function open(action: typeof mode.value, member?: Member) {
  target.value = member
  name.value = member?.username ?? ''
  enabled.value = member?.enabled ?? true
  role.value = member?.role ?? 'viewer'
  mode.value = action
  clearPasswords()
  formError.value = feedback.value = ''
  dialog.value?.showModal()
}
async function submit() {
  if (busy.value) return
  busy.value = true
  formError.value = ''
  try {
    if (mode.value === 'password') {
      if (password.value !== confirm.value) throw new Error('两次密码输入不一致')
      await request('auth/password', {current_password: current.value, password: password.value})
      emit('signedOut','密码已修改，请重新登录。')
      return
    }
    if (mode.value === 'edit') {
      await request('accounts/' + target.value!.id, {enabled:enabled.value,role:role.value}, 'PATCH')
      feedback.value = '权限已更新，该成员的已有会话已失效。'
    } else {
      await request('accounts', {username:name.value,role:role.value,password:password.value})
      feedback.value = '已添加成员 ' + name.value.toLowerCase()
    }
    dialog.value?.close()
    await reload()
  } catch (e) { formError.value = (e as Error).message }
  finally { busy.value = false }
}
onMounted(reload)
</script>
<template>
  <main class="wrap account">
    <div class="page-top">
      <div class="page-title"><h1>账号与权限</h1><p>管理个人登录信息{{ isAdmin ? '和团队访问权限' : '' }}。</p></div>
      <button class="secondary" @click="open('password')"><Icon name="key" :size="16"/>修改密码</button>
    </div>
    <section class="panel profile">
      <span class="avatar">{{ user.username[0].toUpperCase() }}</span>
      <div><h2>{{ user.username }}</h2><small>{{ roleName[user.role] }} · {{ isAdmin ? '可维护资产、管理团队成员及查看操作记录' : user.role==='operator' ? '可查看资产，在授权时段内使用指定主机终端' : '可查看资产、服务状态和本地检查记录' }}</small></div>
    </section>
    <section v-if="isAdmin" class="panel team">
      <div class="section-head">
        <div class="team-tabs">
          <button :aria-pressed="tab==='members'" @click="tab='members';reload()">团队成员</button>
          <button :aria-pressed="tab==='events'" @click="tab='events';reload()">操作记录</button>
        </div>
        <button v-if="tab==='members'" class="primary" @click="open('create')"><Icon name="plus" :size="16"/>添加成员</button>
        <small v-else>最近 50 条</small>
      </div>
      <p class="notice" v-if="error || feedback" role="status">{{ error || feedback }}</p>
      <div class="account-table">
        <table v-if="tab==='members'">
          <thead><tr><th>用户名</th><th>角色</th><th>状态</th><th class="wide">上次登录</th><th>操作</th></tr></thead>
          <tbody><tr v-for="member in members" :key="member.id">
            <td>{{ member.username }}</td><td>{{ roleName[member.role] }}</td>
            <td><span :class="['badge',member.enabled?'ok':'failed']">{{ member.enabled?'启用':'停用' }}</span></td>
            <td class="wide">{{ time(member.last_login) }}</td>
            <td><span v-if="user.id===member.id">当前账号</span>
              <button v-else class="text-action" @click="open('edit',member)">调整权限</button>
            </td>
          </tr></tbody>
        </table>
        <table v-else>
          <thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>目标账号</th></tr></thead>
          <tbody><tr v-for="event in events" :key="event.id">
            <td>{{ time(event.created_at) }}</td><td>{{ event.actor }}</td><td>{{ event.action }}</td><td>{{ event.target }}</td>
          </tr></tbody>
        </table>
      </div>
    </section>
    <dialog ref="dialog" aria-labelledby="account-title" @close="clearPasswords">
      <form class="account-form" @submit.prevent="submit">
        <div class="service-top">
          <h2 id="account-title">{{ titles[mode] }}</h2>
          <button type="button" aria-label="关闭" class="icon-btn" @click="dialog?.close()"><Icon name="close"/></button>
        </div>
        <template v-if="mode==='password'">
          <PasswordInput v-model="current" label="当前密码" current/>
          <PasswordInput v-model="password" label="新密码"/>
          <PasswordInput v-model="confirm" label="确认新密码"/>
          <small>修改成功后，所有设备都需要重新登录。</small>
        </template>
        <template v-else>
          <label class="field">用户名<input v-model.trim="name" required autocomplete="off" :pattern="usernamePattern"
            title="3–32 位，字母、数字或下划线开头，可含点和短横线" maxlength="32" :disabled="mode==='edit'" placeholder="3–32 位字母、数字、下划线等"/></label>
          <PasswordInput v-if="mode==='create'" v-model="password" label="初始密码"/>
          <label class="field">角色<select v-model="role"><option value="viewer">查看者</option><option value="operator">运维员</option><option value="admin">管理员</option></select></label>
          <small v-if="role==='operator'">运维员默认只有查看权限。管理员可在安全中心为其临时授权单台主机终端。</small>
          <small v-if="role==='admin'">管理员可以创建账号、调整其他成员权限和查看操作记录。</small>
          <template v-if="mode==='edit'">
            <label class="field">账号状态<select v-model="enabled"><option :value="true">启用</option><option :value="false">停用</option></select></label>
            <small>保存后，该成员的已有会话和临时终端授权将失效。</small>
          </template>
        </template>
        <p class="form-error" role="alert" v-if="formError">{{ formError }}</p>
        <button class="primary" :disabled="busy || (mode==='edit' && target?.role===role && target?.enabled===enabled)">{{ mode==='create' ? '创建账号' : '保存修改' }}</button>
      </form>
    </dialog>
  </main>
</template>
