<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { probe, type Result } from '../api/status'
import StatusRow from '../components/StatusRow.vue'

const api = ref<Result>('checking')
const db = ref<Result>('checking')
const lastCheck = ref('')

async function refresh() {
  api.value = db.value = 'checking'
  const [health, readiness] = await Promise.all([probe('health'), probe('ready')])
  api.value = health
  db.value = readiness
  lastCheck.value = new Date().toLocaleTimeString('zh-CN')
}

onMounted(refresh)
</script>

<template>
  <main>
    <section>
      <div>
        <h1>服务状态</h1>
        <p>{{ api === 'checking' ? '正在检查服务连接…' : '最近检查于 ' + lastCheck }}</p>
      </div>
      <button :disabled="api === 'checking'" @click="refresh">重新检查</button>
    </section>
    <ul aria-live="polite">
      <StatusRow name="前端页面" detail="Vue" status="ok" />
      <StatusRow name="后端接口" detail="FastAPI" :status="api" />
      <StatusRow name="数据库" detail="PostgreSQL" :status="db" />
    </ul>
    <a href="/api/docs">查看接口文档 ↗</a>
  </main>
</template>
