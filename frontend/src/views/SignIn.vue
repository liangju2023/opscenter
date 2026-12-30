<script setup lang="ts">
import { ref } from 'vue'
import { request, usernamePattern, type User } from '../api/accounts'
import PasswordInput from '../components/PasswordInput.vue'
import Landscape from '../components/Landscape.vue'
import Icon from '../components/Icon.vue'

const props = defineProps<{ setup: boolean; message: string }>()
const emit = defineEmits<{ signedIn: [user: User] }>()
const username = ref('')
const password = ref('')
const confirm = ref('')
const code = ref('')
const error = ref('')
const busy = ref(false)
const copied = ref(false)
const command = 'docker compose exec api python -m app.bootstrap'

async function copy() {
  try {
    await navigator.clipboard.writeText(command)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch { error.value = '无法自动复制，请选中命令手动复制。' }
}
async function submit() {
  if (busy.value) return
  if (props.setup && password.value !== confirm.value) {
    error.value = '两次密码输入不一致'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const body = { username: username.value, password: password.value }
    const user = props.setup
      ? await request<User>('auth/setup', { ...body, code: code.value.trim() })
      : await request<User>('auth/login', body)
    emit('signedIn', user)
  } catch (e) {
    error.value = (e as Error).message
  } finally { busy.value = false }
}
</script>

<template>
  <main class="gate">
    <Landscape/>
    <form class="panel auth-form" @submit.prevent="submit">
      <div class="auth-title">
        <h1>{{ setup ? '创建首位管理员' : '登录运维中心' }}</h1>
        <p>{{ setup ? '首次使用，请在部署主机的项目目录运行下方命令。' : '使用你的 OpsCenter 账号继续。' }}</p>
      </div>
      <template v-if="setup">
        <div class="bootstrap-command">
          <code>{{ command }}</code>
          <button class="icon-btn" type="button" :aria-label="copied ? '已复制' : '复制命令'" @click="copy">
            <Icon :name="copied ? 'check' : 'copy'" :size="16"/>
          </button>
        </div>
        <label class="field">初始化码<input v-model.trim="code" required maxlength="128" autocomplete="one-time-code" placeholder="输入终端生成的初始化码，10 分钟内有效" /></label>
      </template>
      <label class="field">用户名
        <input v-model.trim="username" required maxlength="32" :pattern="usernamePattern" autocomplete="username" autocapitalize="none"
          title="3–32 位，字母、数字或下划线开头，可含点和短横线" :placeholder="setup ? '3–32 位字母、数字、下划线等' : '请输入用户名'"/>
      </label>
      <PasswordInput :label="setup ? '设置密码' : '密码'" v-model="password" :current="!setup"/>
      <PasswordInput v-if="setup" label="确认密码" v-model="confirm"/>
      <p v-if="error || message" role="status" :class="error ? 'form-error' : 'notice'">{{ error || message }}</p>
      <button class="primary" :disabled="busy">{{ busy ? '请稍候…' : setup ? '创建并进入运维中心' : '登录' }}<Icon name="arrow" :size="17"/></button>
    </form>
  </main>
</template>
