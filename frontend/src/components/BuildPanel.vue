<script setup lang="ts">
import { computed, ref } from 'vue'
import { request } from '../api/accounts'
import { buildStates, stamp, type App, type Build, type Source } from '../api/releases'
import Icon from './Icon.vue'

const props = defineProps<{app:App; admin:boolean; source:Source|null; builds:Build[]}>()
const emit = defineEmits<{ refresh:[]; setup:[] }>()
const latest = computed(()=>props.builds[0])
const expanded = ref(false)
const error = ref('')
const saving = ref(false)

async function change(cancel=false) {
  if (!props.source || saving.value) return
  saving.value=true
  error.value=''
  try {
    if (cancel) await request('releases/builds/'+latest.value.id+'/cancel',{})
    else await request('releases/apps/'+props.app.id+'/builds',{revision:props.source.revision})
    emit('refresh')
  } catch(e) { error.value=(e as Error).message }
  finally { saving.value=false }
}
</script>

<template>
  <section v-if="source || admin" class="panel build-panel">
    <div class="build-row">
      <div class="build-label">
        <h2><Icon name="branch" :size="17"/>Git 构建</h2>
        <template v-if="source">
          <strong>{{ source.branch }}</strong>
          <span class="badge">{{ source.local_only?'本地分支':'远程分支' }} · {{ source.auto_build?'自动':'手动' }}</span>
        </template>
        <span v-else>绑定分支后，可将新提交自动构建为候选版本</span>
      </div>
      <div class="actions">
        <button v-if="builds.length" class="text-action" :aria-expanded="expanded" @click="expanded=!expanded">
          {{ expanded?'收起记录':'构建记录' }}<Icon name="down" :size="14"/>
        </button>
        <button v-if="!source" class="secondary" @click="emit('setup')">接入 Git</button>
        <button v-else-if="admin && latest?.status==='queued'" class="secondary" :disabled="saving" @click="change(true)">取消排队</button>
        <button v-else-if="admin" class="secondary" :disabled="saving || latest?.status==='running'" @click="change()">
          {{ latest?.status==='running'?'正在构建':'发起构建' }}
        </button>
      </div>
    </div>
    <p v-if="error || source?.issue" class="notice" role="alert">{{ error || source?.issue }}</p>
    <div v-if="source" class="build-line">
      <template v-if="latest">
        <span :class="['badge',latest.status]">{{ buildStates[latest.status] }}</span>
        <span>#{{ latest.id }}　{{ latest.message }}</span>
      </template>
      <span v-else>尚无构建记录</span>
      <small v-if="source.last_check">上次检查 {{ stamp(source.last_check) }}</small>
    </div>
    <p v-if="admin && latest?.status==='queued'" class="build-hint">
      等待执行器处理。也可在宿主机执行 <code>python3 scripts/release.py build {{ app.slug }}</code>
    </p>
    <ol v-if="expanded" aria-label="最近 10 次构建">
      <li v-for="item in builds" :key="item.id">
        <span>#{{ item.id }}</span>
        <div><strong>{{ item.branch }}</strong> · {{ item.git_sha?.slice(0,12) || '未锁定提交' }}
          <small>{{ stamp(item.updated_at) }} · {{ item.requester || '宿主机执行器' }}</small>
        </div>
        <span>{{ item.message }}</span>
        <span :class="['badge',item.status]">{{ buildStates[item.status] }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.build-panel { margin-top:18px; padding:14px var(--inset); font-size:13px; color:var(--text) }
.build-row,.build-label,.build-line,h2 { display:flex; align-items:center; flex-wrap:wrap; gap:10px }
.build-row { justify-content:space-between }
h2 { font-size:15px; color:var(--ink); gap:7px }
h2 svg { color:var(--accent) }
.build-label strong { color:var(--ink); font-family:ui-monospace,monospace }
.build-line,.build-hint { margin-top:10px }
.build-line small { margin-left:auto }
.build-hint { color:var(--muted) }
.build-hint code { user-select:all }
.build-panel .notice { margin:10px 0 0 }
ol { margin:14px 0 0; padding:0; list-style:none }
li { display:grid; grid-template-columns:40px minmax(0,1fr) minmax(0,1.1fr) auto; align-items:center; gap:12px; border-top:1px solid var(--line); padding:12px 0 }
@media(max-width:700px) {
  .build-line small { width:100% }
  .actions { width:100%; justify-content:space-between }
  .build-label { gap:6px }
  li { grid-template-columns:auto 1fr auto; gap:6px }
  li > :nth-child(3) { grid-column:2/-1; grid-row:2 }
}
</style>
